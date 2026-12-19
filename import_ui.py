"""Import controller and an editable inspection of the evidence behind a suggested plot."""
from pathlib import Path
from copy import deepcopy
from PyQt5.QtCore import Qt, QObject, QEvent, QThread, QTimer, QPoint, QRectF
from PyQt5.QtGui import QImageReader, QPixmap, QPainter, QPen, QColor
from PyQt5.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFormLayout,QHeaderView,
    QLabel,QLineEdit,QPlainTextEdit,QTableWidget,QTableWidgetItem,QAbstractItemView,QSizePolicy,QWidget,
    QHBoxLayout,QVBoxLayout,QMessageBox)
from widgets import label,btn,row,rule,box,layout
import studio as st
import ingest

class Reader(QThread):
    def __init__(self,paths,cache,options,revision):
        super().__init__()
        self.paths=paths;self.cache=cache;self.options=options
        self.revision=revision;self.doc=None;self.error=''
    def run(self):
        try:self.doc=ingest.load(self.paths,self.cache,self.options)
        except Exception as exc:self.error=str(exc) or '数据读取失败。'

class Review(QDialog):
    def __init__(self,win,info):
        super().__init__(win)
        self.info=info;self.opts=info.get('options',{})
        self.setWindowTitle('导入分析  ·  GMT Studio')
        self.resize(820,624)
        l=layout(self,True,(22,15,22,15),8)
        l.addWidget(label(info['summary'],'title'))
        src=label(info['path'],'sub');src.setWordWrap(True);l.addWidget(src)
        flow='  →  '.join(st.LABELS.get(s,s)+' '+s for s in info.get('pipeline',[]))
        plan=label('推荐流程　'+flow,'head');plan.setWordWrap(True)
        plan.setStyleSheet('background:#eaf7f3;color:#07675c;border-radius:6px;padding:10px;font-size:14px')
        l.addWidget(plan)
        self.editable=info['kind'] in ('table','image')
        if info['kind']=='table':self.table(l)
        elif info['kind']=='image':self.image(l)
        elif info['kind']=='script':
            l.addWidget(label('原文件内容　·　下方保留导入前的写法，应用后在代码预览中编辑。','sub'))
            code=QPlainTextEdit();code.setReadOnly(True);code.setPlainText(info['original']);l.addWidget(code,2)
        notes=QPlainTextEdit()
        notes.setReadOnly(True);notes.setPlainText('\n'.join('• '+s for s in info['notes']))
        notes.setStyleSheet('font-size:13px;background:#f5f8fb;border:0;padding:5px')
        notes.setMinimumHeight(75);l.addWidget(notes,1)
        self.error=label('','error');self.error.setWordWrap(True);self.error.hide();l.addWidget(self.error)
        bar=row(l);bar.addStretch()
        bar.addWidget(btn('返回',self.reject))
        if self.editable:bar.addWidget(btn('重新识别并绘图',self.apply,'accent'))
    def table(self,l):
        cols=self.info['columns'];rows=self.info['preview']
        grid=QTableWidget(len(rows),len(cols))
        grid.setHorizontalHeaderLabels(cols)
        grid.setEditTriggers(QAbstractItemView.NoEditTriggers);grid.setAlternatingRowColors(True)
        for r,items in enumerate(rows):
            for c,v in enumerate(items):grid.setItem(r,c,QTableWidgetItem(v[:320]))
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch if len(cols)<=6 else QHeaderView.ResizeToContents)
        grid.setMinimumHeight(130);l.addWidget(grid,2)
        bar=row(l);self.method=QComboBox()
        for key,title in ingest.MODES.items():self.method.addItem(title,key)
        self.method.setCurrentIndex(self.method.findData(self.opts['mode']))
        bar.addWidget(label('绘制方式'));bar.addWidget(self.method,1)
        self.geo=QComboBox();self.geo.addItems(['直角坐标','经度 / 纬度'])
        self.geo.setCurrentIndex(int(self.opts['geo']));bar.addWidget(self.geo,1)
        self.columns=[];bar=row(l)
        for title,v in zip(('X','Y','Z / 色值'),self.opts['columns']):
            cb=QComboBox();cb.addItem('不使用',None)
            for j,t in enumerate(cols):cb.addItem(f'{j+1}  {t}',j)
            cb.setCurrentIndex(0 if v is None else v+1);cb.setMinimumWidth(80)
            cb.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            bar.addWidget(label(title));bar.addWidget(cb,1);self.columns.append(cb)
        def switches():
            m=self.method.currentData()
            self.columns[1].setEnabled(m!='hist')
            self.columns[2].setEnabled(m not in ('points','line','hist'))
            self.geo.setEnabled(m!='hist')
        self.method.currentIndexChanged.connect(switches);switches()
    def image(self,l):
        line=row(l)
        self.pic=label();self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setFixedSize(350,235);self.pic.setStyleSheet('background:#e9eef4')
        line.addWidget(self.pic)
        form=QFormLayout();line.addLayout(form,1)
        self.method=QComboBox()
        for key,title in [('auto','自动分析'),('trace','提取曲线或散点'),('palette','根据色标估计网格'),('reference','原图配准与坐标轴')]:
            self.method.addItem(title,key)
        self.method.setCurrentIndex(self.method.findData(self.opts['method']))
        form.addRow('复绘方式',self.method)
        self.edits={}
        for key,title in [('box','图框像素'),('region','X / Y 范围'),('scale','色标范围')]:
            v=QLineEdit(ingest.series(self.opts[key]));self.edits[key]=v;form.addRow(title,v)
        note=label('图框按左 / 上 / 右 / 下填写，原点为左上角。\n坐标按 X 最小 / 最大 / Y 最小 / 最大填写。\n仅支持线性映射。未校准时为 0 到 1 的相对值。','sub')
        note.setWordWrap(True);form.addRow(note)
        reader=QImageReader(self.info['path']);reader.setAutoTransform(True)
        if reader.size().isValid():reader.setScaledSize(reader.size().scaled(350,235,Qt.KeepAspectRatio))
        image=reader.read()
        def refresh():
            if image.isNull():self.pic.setText('无法显示原图');return
            pm=QPixmap.fromImage(image)
            try:
                a,b,c,d=map(float,self.edits['box'].text().split('/'))
                w,h=self.info['size'];u=pm.width()/w;v=pm.height()/h
                box=QRectF(a*u,b*v,(c-a)*u,(d-b)*v)
            except (ValueError,OverflowError):return
            q=QPainter(pm);q.setPen(QPen(QColor('#ed7834'),2,Qt.DashLine));q.drawRect(box);q.end()
            self.pic.setPixmap(pm)
        refresh();self.edits['box'].textChanged.connect(refresh)
    def apply(self):
        try:
            if self.info['kind']=='table':
                self.options=dict(mode=self.method.currentData(),columns=[cb.currentData() for cb in self.columns],geo=bool(self.geo.currentIndex()))
            else:
                self.options=dict(method=self.method.currentData())
                for key,e in self.edits.items():
                    items=e.text().replace('，','/').replace(',','/').split('/')
                    self.options[key]=list(map(int if key=='box' else float,items))
                    if len(items)!=(2 if key=='scale' else 4):raise ValueError
            self.accept()
        except ValueError:
            self.error.setText('请使用斜杠分隔数字，图框需要四个整数，坐标需要四个数，色标需要两个数。');self.error.show()

class ImportController(QObject):
    def __init__(self,main,layout_):
        super().__init__(main)
        self.main=main;self.reader=None
        self.banner=box();self.banner.setStyleSheet('QWidget#surface{background:#edf7f6;}')
        l=layout(self.banner,False,(12,4,10,4),6)
        self.title=label('','sub');self.title.setStyleSheet('font-size:13px;color:#145956;')
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        l.addWidget(self.title,1)
        self.review=btn('查看识别',self.inspect,'tag')
        l.addWidget(self.review);layout_.addWidget(self.banner)
        self.banner.hide()
        main.setAcceptDrops(True)
        QApplication.instance().installEventFilter(self)
    def eventFilter(self,obj,e):
        if e.type() not in (QEvent.DragEnter,QEvent.DragMove,QEvent.Drop):return False
        if not isinstance(obj,QWidget) or obj.window() is not self.main:return False
        mime=e.mimeData()
        if not mime or not mime.hasUrls():return False
        paths=[Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]
        if not paths:e.ignore();return True
        e.setDropAction(Qt.CopyAction);e.accept()
        if e.type()==QEvent.Drop:QTimer.singleShot(0,lambda:self.start(paths))
        return True
    def choose(self):
        paths,_=QFileDialog.getOpenFileNames(self.main,'导入数据、图片或 GMT 命令',self.main.lastdir,
            '支持的文件 (*.csv *.tsv *.dat *.xy *.xyz *.txt *.xlsx *.nc *.nc4 *.grd *.asc *.img *.bil *.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff *.gmt *.sh *.gmtsh *.bash *.cmd *.bat *.ps1 *.json);;所有文件 (*)')
        if paths:self.start([Path(p) for p in paths])
    def refresh(self):
        info=self.main.doc.get('inbound')
        if self.reader:
            self.title.setText('正在读取文件并分析绘图方式…')
            self.review.hide();self.banner.show()
        elif info:
            self.title.setText(info['summary']);self.title.setToolTip(info['path']+'\n'+'\n'.join(info['notes']))
            self.review.setText(dict(table='数据与列设置',image='原图与校准',script='查看原脚本').get(info['kind'],'查看识别'))
            self.review.show();self.banner.show()
        else:self.banner.hide()
    def inspect(self):
        data=self.main.doc.get('inbound')
        if not data:return
        try:d=Review(self.main,data)
        except (KeyError,TypeError,IndexError,ValueError,OverflowError):
            return self.main.warn('工程中的识别记录无效，请重新拖入原始文件。')
        if d.exec_():self.start([Path(data['path'])],d.options)
        d.deleteLater()
    def start(self,paths,options=None):
        w=self.main
        if self.reader:return w.warn('正在读取上一个文件，完成后再导入。')
        if w.draft:return w.warn('代码有未应用的修改。先应用或还原代码，再导入文件。')
        if len(paths)==1 and paths[0].suffix.lower()=='.json':
            return w.load_file(paths[0])
        w.lastdir=str(paths[0].parent)
        self.reader=Reader(paths,w.home/'sources',options,w.revision)
        self.reader.finished.connect(self.done)
        self.refresh();w.status.setText('正在分析  '+paths[0].name)
        self.reader.start()
    def done(self):
        w=self.main;r=self.reader;self.reader=None;r.deleteLater()
        self.refresh()
        if w.closing:
            if not w.worker:w.close()
            return
        if r.error:
            w.warn('导入失败，保留原工程　'+r.error);w.status.setText('文件未导入');return
        if w.draft or w.revision!=r.revision:
            w.warn('读取期间工程发生变化，已保留当前编辑。请再拖入一次。');return
        d=r.doc;info=d['inbound']
        if r.options is not None:
            d['dpi']=w.doc['dpi']
            w.doc=d;w.extra=False;w.structure()
        else:
            if not w.confirm_leave():return
            w.replace_doc(d,foreign=info['kind']=='recipe' or bool(info.get('missing')))
        self.refresh()
        if info['kind'] in ('image','script','recipe'):w.show_code(True)
        elif not w.codebox.isHidden():w.sync_code()
        if info.get('missing'):w.warn('缺少 '+Path(info['missing'][0]).name+'，请在积木里重新选择文件。')
