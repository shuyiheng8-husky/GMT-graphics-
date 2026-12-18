"""Compact editing widgets and the module browser."""
from PyQt5.QtWidgets import *
from PyQt5.QtCore import Qt, QSize, QEvent, QTimer, pyqtSignal, QPoint, QObject
from PyQt5.QtGui import QColor,QPainter,QPixmap,QIcon,QFont,QBrush,QPen,QImage
import re,html
from pathlib import Path
from functools import partial
import studio as st, cpt_colors as cpt
from studio import sem, MODULES, LABELS, ROOT

STYLE="""
QWidget {color:#23364b; font-family:"Microsoft YaHei UI","Noto Sans CJK SC","WenQuanYi Micro Hei",sans-serif;font-size:14px}
QWidget#surface,QDialog,QScrollArea,QWidget#form,QWidget#left,QWidget#tools {background:#ffffff}
QWidget#top {background:#132f43}
QWidget#top QLabel {color:#f6fbff}
QLabel#brand{font-family:"Segoe UI","DejaVu Sans";font-size:20px;font-weight:bold;color:white}
QLabel#head {font-weight:bold;font-size:16px;color:#123b51}
QLabel#title{font-size:17px;font-weight:bold;color:#173449}
QLabel#sub {font-size:12px;color:#627589}
QLabel#ok {font-size:13px;color:#07755f}
QLabel#muted {color:#a3b8cd;font-size:13px}
QLabel#error {background:#fff2df;color:#903c0e;padding:8px 12px}
QPushButton,QToolButton{background:white;border:1px solid #d3dfe7; border-radius:5px;padding:5px 10px;min-height:20px}
QPushButton:hover,QToolButton:hover{background:#eaf3f9;border-color:#91aebb}
QPushButton:pressed {background:#d9e6f3}
QPushButton:disabled{color:#a9b6c0;background:#f1f4f7;border-color:#e0e6ec}
QPushButton#plain{background:transparent;color:#405f78;border:1px solid transparent;padding:4px 7px}
QPushButton#plain:hover{background:#ebf3f8}
QPushButton#nav {background:transparent;border:1px solid transparent;color:#f3f8ff;padding:5px 9px}
QPushButton#nav:hover{background:#25485d}
QPushButton#nav:disabled{color:#859aa9}
QPushButton#nav::menu-indicator,QPushButton#plain::menu-indicator{width:0}
QPushButton#accent {background:#08776e;color:white;border:1px solid #08776e;font-weight:bold}
QPushButton#accent:hover{background:#055a55}
QPushButton#accent:disabled{background:#577582;border-color:#577582;color:#c1d0dc}
QPushButton#save{color:#dcf5fb;background:#21475c;border-color:#427285}
QPushButton#save:hover{background:#2d5e74}
QPushButton#save:disabled{color:#7f9baa}
QPushButton#tag {color:#21655e;background:#ecf8f4;padding:2px 5px;font-size:12px;min-height:18px;border:1px solid #d5eee6}
QPushButton#tag:hover{background:#cbeee6}
QPushButton#choice {border:0;border-radius:0;text-align:left;background:white;padding:6px;color:#365871}
QPushButton#choice:hover{background:#e9f6f4}
QLineEdit,QComboBox,QSpinBox,QTextEdit,QPlainTextEdit,QTextBrowser,QListWidget {background:white;selection-background-color:#117771;selection-color:white;border:1px solid #d4dfe7;border-radius:5px;padding:5px}
QLineEdit,QComboBox,QSpinBox {min-height:21px}
QLineEdit:focus,QComboBox:focus,QTextEdit:focus,QPlainTextEdit:focus{border:1px solid #188f87}
QComboBox:editable{padding:2px 6px}
QLineEdit:disabled{background:#f2f6fa;color:#95a4b0}
QListWidget {outline:none;padding:0}
QListWidget::item {padding:5px 6px;border-bottom:1px solid #f2f4f7}
QListWidget::item:selected{background:#dcf3ee;color:#075a56;border-left:3px solid #0b887b}
QListWidget::item:hover:!selected {background:#eef5fa}
QListWidget#steps{border:0px}
QListWidget#steps::item{padding:4px 12px}
QListWidget#steps::item:disabled{color:#93a2b0}
QFrame#rule {background:#dde5ec;max-height:1px;min-height:1px}
QSplitter::handle{background:#dbe5ed}
QTabBar::tab{padding:10px 12px;color:#5c7184;border-bottom:2px solid transparent}
QTabBar::tab:selected{color:#00756c;border-bottom:2px solid #00756c;font-weight:bold}
QTabBar::tab:hover{background:#f1f8fa}
QToolTip{color:#f5fafc;background:#223d51;padding:6px;border:none}
QMenu{padding:6px;background:white;border:1px solid #d0dce6}
QMenu::item{padding:7px 20px}
QMenu::item:selected{background:#e0f5f0;color:#006457}
QScrollBar:vertical{background:#f6f9fb;width:10px;margin:0}
QScrollBar::handle:vertical{background:#b7c7d2;border-radius:4px;min-height:26px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QGraphicsView {background:#e8eef3;border:none}
QTableWidget {gridline-color:#e1e8ef;alternate-background-color:#f1f7fa;border:0}
QHeaderView::section{color:#355467;background:#e8f0f6;border:0;padding:6px}
QCheckBox{spacing:6px}
QLabel#flag{font-size:12px;font-family:Consolas,"DejaVu Sans Mono";color:#147369;background:#e6f3f1;border-radius:3px;padding:1px 4px}
"""
def layout(parent,vertical=True,m=0,spacing=6):
    line=(QVBoxLayout if vertical else QHBoxLayout)(parent)
    line.setContentsMargins(*([m]*4 if isinstance(m,int) else m));line.setSpacing(spacing)
    return line

def box(name='surface'):
    w=QWidget();w.setObjectName(name);w.setAttribute(Qt.WA_StyledBackground);return w

def row(parent=None,margin=0,gap=6,name='surface'):
    w=box(name);l=layout(w,False,margin,gap)
    if parent is not None:parent.addWidget(w)
    return l

def label(text='',name=''):
    w=QLabel(str(text));w.setTextFormat(Qt.PlainText);w.setObjectName(name)
    return w

def btn(text,callback=None,style='',hint=''):
    b=QPushButton(text);b.setObjectName(style);b.setAutoDefault(False)
    if callback:b.clicked.connect(lambda checked=False:callback())
    if hint:b.setToolTip(hint)
    return b

def rule(parent):
    w=QFrame();w.setObjectName('rule');parent.addWidget(w)

def scroll(parent):
    a=QScrollArea();a.setFrameShape(QFrame.NoFrame);a.setWidgetResizable(True);a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    parent.addWidget(a,1)
    return a

def strip(colors,w=112,h=14):
    img=QPixmap(w,h);img.fill(Qt.transparent)
    if colors:
        p=QPainter(img)
        for i in range(w):
            p.setPen(QColor(*colors[round(i*(len(colors)-1)/(w-1))]));p.drawLine(i,0,i,h)
        p.end()
    return img

def tone(item):
    return QIcon(strip(item['samples']))

def opt_label(m,f):
    titles={'R':'绘图范围','J':'地图投影','B':'坐标轴','W':'画笔','C':'色带','I':'光照','G':'填色'}
    special={'coast':dict(W="海岸线",D="岸线精度",S="水域颜色",G="陆地颜色"),
        'grdimage':dict(C="地形色带",I="地形光照"),'colorbar':dict(B="刻度与单位",D="色标位置"),
        'makecpt':dict(T="分级范围",I="反转色带",Z="连续过渡"),'meca':dict(S="格式与大小",T="节面显示",G="压缩象限",L="外圈画笔"),
        'coupe':dict(A="剖面测线",S="格式与大小",G="压缩象限",T="节面显示"),
        'project':dict(C="起点",E="终点",G="采样间距",Q="使用千米"),
        'grdcontour':dict(C="等值距",A="标注间隔",W="线条画笔"),'plot':dict(S="点的形状",W="线条画笔",G="填色"),
        'surface':dict(T="张力系数"),'grdgradient':dict(A="光照方位",N="归一化")}
    if f in special.get(m,{}):return special[m][f]
    if f=="C" and m in sem.CPT_CARD:return '色带'
    if f in 'RJB' and m in st.PLOTS:return titles[f]
    if f=='I' and m in ('surface','grdsample','blockmean','blockmedian','xyz2grd'):return '网格间距'
    if f=='G' and m in st.GRIDS:return '输出网格'
    e=sem.param_help(m,f) or {}
    raw=e.get('title') or re.split('[，。；：]',e.get('zh',''))[0]
    return raw[:14] or '参数'

SPECIAL = {
    'comp2_path':('第二分量','给出向量场的另一分量。两张网格的范围、间距和配准方式需要匹配。','点击“…”选择第二张网格。默认输入两个直角分量，使用极坐标模式时请核对方向约定。','第二张网格可使用 north.nc。'),
    'extra':('附加参数','在此模块的已有选项后继续添加 GMT 选项，适用于需要重复指定的参数。','写出完整选项及参数。多个选项用空格分隔，含空格的内容用引号括起。','如底图边框附加 -BWSne。'),
    'before':('位置参数或子命令','这些内容排在模块名之后、其他选项之前。部分模块用子命令指定操作。','只填模块需要的位置参数，不要重复输入 gmt 和模块名。','例如 subplot 开始一行两列布局时填 begin 1x2。'),
    'raw':('原始参数','保留该条命令中的参数顺序，适合有重复选项或表达式的命令。','从模块名之后开始填写，每个参数之间用空格分隔。也可以展开代码预览编辑。','例如 gmtmath 计算 2 加 3 时填 -Q 2 3 ADD =。')
}

def help_entry(m,k):
    if k in SPECIAL:
        title,zh,fill,example=SPECIAL[k]
        return title,dict(zh=zh,fill=fill,example=example)
    if k.startswith('-'):
        return opt_label(m,k[1:]),sem.param_help(m,k[1:]) or {}
    return pos_title(m,k),sem.positional_help(m,k.removesuffix('_path')) or {}


def brief(m,k):
    title,e=help_entry(m,k)
    def short(value,n=100):
        value=str(value).replace('\n',' ').strip()
        if len(value)>n:
            cut=value.rfind('。',0,n)
            value=value[:cut+1] if cut>16 else value[:n]+'…'
        return html.escape(value)
    flag='  '+k if k.startswith('-') else ''
    body='<b style="color:#8fe7d4">'+html.escape(title+flag)+'</b>　'+html.escape(m)
    body+='<br>'+short(e.get('zh',''))
    if e.get('fill'):body+='<br><span style="color:#c7e5f5">'+short(e['fill'],84)+'</span>'
    return body+'<br><span style="color:#a8c4d5;font-size:12px">右击或按 F1 查看完整说明</span>'


class TipController(QObject):
    """A single delayed, non-interactive hint anchored to the parameter row."""
    def __init__(self,main):
        super().__init__(main)
        self.main=main
        self.anchor=None
        self.tip=QLabel(main)
        self.tip.setTextFormat(Qt.RichText)
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet('QLabel{background:#163447;color:#ffffff;border:1px solid #244a60;border-radius:7px;padding:10px;font-size:14px}')
        self.tip.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.tip.hide()
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.show_tip)
        self.timeout=QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.dismiss)
        main.installEventFilter(self)

    def attach(self,w,anchor,m,k):
        w._param=(anchor,m,k)
        w.installEventFilter(self)
        w.setAccessibleDescription(str(help_entry(m,k)[1].get('zh','')))

    def dismiss(self):
        self.delay.stop()
        self.timeout.stop()
        self.tip.hide()
        self.anchor=None

    def show_tip(self):
        if self.anchor is None or self.main.draft or self.main.assembly.dragging:return
        try:
            if not self.anchor.isVisible():return
            top=self.anchor.mapTo(self.main,QPoint(0,0))
        except RuntimeError:
            self.dismiss()
            return
        width=min(369,self.main.form.viewport().width()-12)
        self.tip.setFixedWidth(max(width,230))
        self.tip.setText(brief(self.m,self.k))
        self.tip.setFixedHeight(self.tip.heightForWidth(self.tip.width())+4)
        y=top.y()+self.anchor.height()+4
        if y+self.tip.height()>self.main.height()-10:
            y=top.y()-self.tip.height()-4
        self.tip.move(max(8,top.x()),max(8,y))
        self.tip.raise_()
        self.tip.show()
        self.timeout.start(12000)

    def eventFilter(self,w,event):
        t=event.type()
        if w is self.main:
            if t in (QEvent.WindowDeactivate,QEvent.Resize,QEvent.Hide):self.dismiss()
            return False
        if t==QEvent.ToolTip:
            return True
        if t==QEvent.Enter:
            a,m,k=w._param
            if a is not self.anchor:
                self.dismiss()
                self.anchor,self.m,self.k=a,m,k
                self.delay.start(370)
        elif t in (QEvent.MouseButtonPress,QEvent.KeyPress,QEvent.Wheel,QEvent.Hide,QEvent.Leave):
            if self.anchor is not None and w._param[0] is self.anchor:self.dismiss()
            if t==QEvent.KeyPress and event.key()==Qt.Key_F1:
                self.main.showhelp(*w._param[1:])
                return True
        return False


def helphtml(m,k):
    title,e=help_entry(m,k)
    head=html.escape(f"{LABELS[m]}　{m}   {k if k.startswith('-') else ''}")
    text=[f'<span style="color:#537285">{head}</span><h2 style="color:#076b62">{html.escape(title)}</h2>']
    for key,name in [('zh','作用与影响'),('fill','怎么填'),('example','示例'),('unit','单位'),('range','范围'),('unset','关闭时'),('depends','相关条件'),('errors','注意事项'),('syntax','GMT 写法')]:
        v=e.get(key)
        if v and v not in ('与同一节点的数据格式和运行模式一起核对。','以本选项列出的格式和输入数据的有效范围为准。'):
            text.append(f'<p><b style="color:#145878">{name}</b><br>{html.escape(str(v))}</p>')
    return ''.join(text)

def pos_title(m,k):
    if m in ('segy','segyz','segy2grd'):return 'SEG-Y 文件'
    if m=='sac':return 'SAC 文件'
    if m=='image':return '图像文件'
    if m in ('meca','coupe'):return '震源目录'
    if k=='table_path':return '输入表格'
    if k=='infile_path':
        return '输入网格' if st.input_kind(m,k)=='grid' else '输入文件'
    return {'infile2_path':'第二文件','infile3_path':'第三文件','comp2_path':'第二分量','extra_pos':'表达式 / 参数','mainscript_path':'主脚本','cruises':'航次','tracks':'航迹','tag':'标识名'}.get(k,k.replace('_path',''))

class Browser(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.resize(585,620);self.setWindowTitle('添加模块')
        l=layout(self,True,20,10)
        t=row(l);t.addWidget(label('添加模块','title'));t.addStretch();self.total=label('','sub');t.addWidget(self.total)
        q=row(l);self.query=QLineEdit();self.query.setClearButtonEnabled(True);self.query.setPlaceholderText('输入中文或 GMT 名称，例如 海岸线、meca')
        q.addWidget(self.query,1)
        self.group=QComboBox();q.addWidget(self.group);self.group.addItem('全部类别')
        self.group.addItems(sorted({sem.module_help(m)['category'] for m in MODULES}))
        self.list=QListWidget();l.addWidget(self.list)
        self.preview=label();self.preview.setWordWrap(True);self.preview.setMinimumHeight(54);l.addWidget(self.preview)
        bar=row(l);bar.addWidget(label("双击或回车添加到列表末尾",'sub'));bar.addStretch();bar.addWidget(btn('取消',self.reject));bar.addWidget(btn('添加模块',self.choose,'accent'))
        self.list.currentItemChanged.connect(self.describe);self.list.itemDoubleClicked.connect(self.choose)
        self.query.textChanged.connect(self.refresh);self.group.currentIndexChanged.connect(self.refresh);self.query.returnPressed.connect(self.choose)
        self.refresh();self.query.setFocus()
    def describe(self,item):
        self.preview.setText(sem.module_help(item.data(Qt.UserRole))["brief"] if item else '')
    def choose(self,*a):
        if self.list.currentItem():self.choice=self.list.currentItem().data(Qt.UserRole);self.accept()
    def refresh(self,*a):
        self.list.clear();q=self.query.text().strip().lower()
        top='grdimage coast basemap plot meca coupe text grdcontour makecpt colorbar project grdtrack surface'.split()
        def rank(m):return (m!=q and LABELS[m]!=q,not m.startswith(q),top.index(m) if m in top else 100,m)
        for m in sorted(MODULES,key=rank):
            e=sem.module_help(m)
            if self.group.currentIndex() and e['category']!=self.group.currentText():continue
            if q and q not in (m+' '+LABELS[m]+' '+e['brief']+' '+e['category']).lower():continue
            item=QListWidgetItem(f'{LABELS[m]}     {m}       ·    {e["category"]}')
            item.setData(Qt.UserRole,m);item.setSizeHint(QSize(300,34));self.list.addItem(item)
        self.total.setText(f"{self.list.count()} / {len(MODULES)} 个模块")
        self.list.setCurrentRow(0)

class Canvas(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self));self.setDragMode(self.ScrollHandDrag)
        self.setTransformationAnchor(self.AnchorUnderMouse)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.auto=True;self.pix=None
    def picture(self,path):
        self.scene().clear();pix=QPixmap(str(path));self.pix=pix
        if pix.isNull():return False
        w,h=pix.width(),pix.height();border=max(15,round(w*.035))
        r=pix.rect().adjusted(-border,-border,border,border)
        self.scene().addRect(r.left()+3,r.top()+5,r.width(),r.height(),QPen(Qt.NoPen),QColor(206,218,227))
        self.scene().addRect(r.left(),r.top(),r.width(),r.height(),QPen(Qt.NoPen),QColor('white'))
        self.scene().addPixmap(pix).setTransformationMode(Qt.SmoothTransformation)
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-17,-17,17,17))
        if self.auto:self.fit()
        return True
    def fit(self):
        self.auto=True
        if self.pix:self.fitInView(self.scene().sceneRect(),Qt.KeepAspectRatio)
    def zoom(self,x):
        if self.pix and .025 < self.transform().m11()*x < 12:
            self.auto=False;self.scale(x,x)
    def wheelEvent(self,e):
        self.zoom(1.15 if e.angleDelta().y()>0 else 1/1.15);e.accept()
    def resizeEvent(self,e):
        super().resizeEvent(e)
        if self.auto:self.fit()
    def mouseDoubleClickEvent(self,e):self.fit()

class NoWheel(QComboBox):
    def wheelEvent(self,e):e.ignore()

class Field(QWidget):
    """One row is the single source of its switch, editable value, presets & help."""
    def __init__(self,owner,s,k):
        super().__init__();self.owner=owner;self.s=s;self.k=k;self.m=m=s['module'];self.value=s['values'].get(k,'');self.isopt=k.startswith('-')
        _,e=help_entry(m,k)
        e=e or {};self.entry=e;self.primary=k in s['values']
        head=layout(self,False,0,6);self.check=None;self.editor=None
        title=opt_label(m,k[1:]) if self.isopt else pos_title(m,k)
        titlebox=box();tl=layout(titlebox,False,0,4);titlebox.setFixedWidth(138);head.addWidget(titlebox)
        if self.isopt:
            self.check=QCheckBox();self.check.setChecked(self.primary);self.check.setToolTip('勾选发送此项，取消勾选即停用')
            self.check.toggled.connect(self.switch);tl.addWidget(self.check);tl.addWidget(label(k,'flag'))
        name=label(title);name.setToolTip(title+'\n'+e.get('zh','')+'\n右击查看填法与示例');name.setWordWrap(True);tl.addWidget(name,1)
        self.setMinimumHeight(34)
        toggle=e.get('toggle') or (self.isopt and any(o['flag']==k[1:] and o['type']=='checkbox' for o in MODULES[m]['options']))
        toggle=toggle or (m,k) in {('project','-Q'),('coupe','-Q'),('makecpt','-Z')}
        self.picks=list(e.get('picks',[]))
        if k=='-J' and m in st.PLOTS:
            self.picks=[('墨卡托 16 cm','M16c'),('等距圆柱','Q16c'),('全球罗宾森','N16c'),('兰勃特圆锥','L115/30/25/35/16c'),('线性坐标','X16c/9c'),('深度向下','X16c/-7c')]
        if k=='-B' and m in st.PLOTS:self.picks=[('自动刻度','af'),('刻度与网格','afg'),('每 5 个单位','a5f1'),('只留边框','0')]
        if (m,k)==('grdimage','-I'):self.picks=[('自动阴影','+d'),('西北光照','+a315+nt0.65'),('东北光照','+a45+nt0.65')]
        if k=='-C' and m in sem.CPT_CARD:self.picks=[]
        self.isfile=k.endswith('_path') or (k=='-C' and m in sem.CPT_CARD) or (k=='-I' and m in ('grdimage','grdview'))
        if toggle and not self.value:
            head.addWidget(label('勾选即可启用','sub'),1)
        else:
            if k=='-C' and m in sem.CPT_CARD:
                cb=NoWheel();cb.setEditable(True);cb.setInsertPolicy(QComboBox.NoInsert);cb.setIconSize(QSize(82,15))
                cb.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
                for item in sorted(cpt.library(ROOT),key=lambda c:(c['value'] not in ('geo','turbo','relief','viridis','polar','batlow','gray'),c['value'])):
                    cb.addItem(tone(item),item['value'])
                ix=cb.findText(self.value);cb.setCurrentIndex(ix)
                self.editor=cb.lineEdit();cb.activated[str].connect(self.put);self.combo=cb
                head.addWidget(cb,1)
            else:
                self.editor=QLineEdit();self.editor.setMinimumWidth(40);head.addWidget(self.editor,1)
            self.present()
            self.editor.textEdited.connect(self.edit)
            hint=e.get('hint','')
            if self.isfile:hint=hint or '选择文件或前一步结果'
            if k=='-R':hint='西/东/南/北'
            if k=='-J':hint='投影和图宽，如 M16c'
            if k=='-G' and m in st.GRIDS:hint='自动生成'
            if len(hint)>32:hint=hint[:30]+'…'
            self.editor.setPlaceholderText(hint or '点击填写')
            if self.isfile or self.picks or k=='-R' or k in ('-W','-G','-S','-L','-E') and m in st.PLOTS:
                b=btn('…',self.menu,'','选择文件、常用值或更多填法');b.setFixedWidth(34);head.addWidget(b);self.b=b
        for w in [self,*self.findChildren(QWidget)]:
            w.setContextMenuPolicy(Qt.CustomContextMenu)
            w.customContextMenuRequested.connect(self.showhelp)
            self.owner.tips.attach(w,self,m,k)
    def showhelp(self,*a):self.owner.showhelp(self.m,self.k)
    def present(self):
        text=self.value
        if text.startswith('inline:'):text='已粘贴 '+str(len(text[7:].splitlines()))+' 行数据'
        if text.startswith('@{'):
            text=next((f'取第 {i} 步 · {LABELS[s["module"]]}' for i,s in enumerate(self.owner.doc["steps"],1) if st.ref(s)==self.value),'引用的模块已删除')
        if text.startswith('sample/'):text=text[7:]
        self.editor.setText(text);self.editor.setToolTip(self.value[:300]+'\n'+self.entry.get('zh',''))
        self.editor.setCursorPosition(0)
    def edit(self,text):
        self.value=text;self.apply(bool(text.strip()))
    def switch(self,on):self.apply(on)
    def apply(self,on):
        if self.check is not None:
            self.check.blockSignals(True);self.check.setChecked(on);self.check.blockSignals(False)
        if on:self.s["values"][self.k]=self.value
        else:self.s["values"].pop(self.k,None)
        self.owner.changed()
    def put(self,value):
        self.value=value
        if hasattr(self,"combo"):
            self.combo.setCurrentIndex(self.combo.findText(value))
        self.present();self.apply(True)
    def select_file(self):
        path=QFileDialog.getOpenFileName(self,"选择输入文件",str(ROOT/"sample") if not self.owner.lastdir else self.owner.lastdir)[0]
        if path:
            self.owner.lastdir=str(Path(path).parent);self.put(path)
    def paste_data(self):
        s,ok=QInputDialog.getMultiLineText(self,"输入表格","每行一条记录，列之间用空格或制表符分隔。",self.value[7:] if self.value.startswith('inline:') else '')
        if ok and s.strip():self.put("inline:"+s.strip())
    def choose_color(self):
        c=QColorDialog.getColor(parent=self)
        if c.isValid():self.put(f"{c.red()}/{c.green()}/{c.blue()}")
    def region(self):
        d=QDialog(self);d.setWindowTitle("设置绘图或计算范围");l=layout(d,True,18);form=QFormLayout();l.addLayout(form)
        vs=self.value.split('/') if len(self.value.split('/'))==4 else ['']*4
        edits=[]
        for v,txt in zip(vs,['西界 / 横轴最小值','东界 / 横轴最大值','南界 / 纵轴最小值','北界 / 纵轴最大值']):
            x=QLineEdit(v);edits.append(x);form.addRow(txt,x)
        l.addWidget(btn('确定',d.accept,'accent'))
        if d.exec_():self.put('/'.join(e.text().strip() for e in edits))
    def menu(self):
        menu=QMenu(self)
        if self.isfile:
            menu.addAction('浏览文件…',self.select_file)
            if self.k=='table_path':menu.addAction('粘贴表格…',self.paste_data)
            steps=self.owner.doc['steps'];idx=steps.index(self.s)
            for s in st.previous(steps[:idx],self.m,self.k):
                menu.addAction(f"使用第 {steps.index(s)+1} 步 · {LABELS[s['module']]}",partial(self.put,st.ref(s)))
        if self.k=='-R':menu.addAction('分别填写四界…',self.region)
        if self.m in ('coast','meca','coupe','plot','plot3d','text') and (self.k=='-G' or self.k=='-S' and self.m=='coast' or self.k=='-E' and self.m in ('meca','coupe')):
            menu.addAction('选取颜色…',self.choose_color)
        for name,v in self.picks:
            menu.addAction(name+('　'+v if v else ''),partial(self.put,v))
        menu.addSeparator();menu.addAction('查看参数说明',self.showhelp)
        menu.exec_(self.b.mapToGlobal(QPoint(0,self.b.height())))

def glyph(m,size=32):
    """Vector glyphs for blocks, drawn at display scale."""
    from PyQt5.QtCore import QPointF,QRectF
    from PyQt5.QtGui import QPainterPath
    pm=QPixmap(2*size,2*size);pm.setDevicePixelRatio(2);pm.fill(Qt.transparent)
    p=QPainter(pm);p.scale(size/32,size/32);p.setRenderHint(QPainter.Antialiasing)
    dark=QColor('#14746f');ink=QColor('#20516f')
    def pen(c=dark,w=1.7):p.setPen(QPen(c,w,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    pen()
    if m in ('grdimage','grdview','coast','grdcontour','contour','grdcut','basemap','grdgradient','grdsample'):
        p.setBrush(QColor('#d9eeef'));p.drawRoundedRect(QRectF(3,4,26,24),4,4)
        p.setClipRect(4,5,24,22)
        line=QPainterPath(QPointF(1,22));line.cubicTo(7,8,13,24,16,12);line.cubicTo(21,6,26,14,32,1)
        for y in [-6,0,6,12]:
            p.setBrush(Qt.NoBrush);pen(dark if y in (-6,6) else ink,1.7);p.drawPath(line.translated(0,y))
    elif m in ('makecpt','grd2cpt','colorbar'):
        p.setPen(Qt.NoPen)
        for i,c in enumerate(['#24447e','#227ab1','#32b6b0','#f1c756','#ea7750']):
            p.setBrush(QColor(c));p.drawRect(2+i*6,7,5,14)
        pen(ink,1.4)
        for x in (3,16,29):p.drawLine(x,23,x,26)
    elif m in ('meca','coupe','polar'):
        pen(ink);p.setBrush(QColor('#fff'));p.drawEllipse(3,3,26,26)
        p.translate(16,16);p.rotate(-32)
        q=QPainterPath(QPointF(-13,0));q.cubicTo(-7,-10,7,-10,13,0);q.cubicTo(7,10,-7,10,-13,0)
        p.setBrush(dark);p.drawPath(q)
    elif st.kind({'module':m})=='table':
        pen(ink);p.drawRoundedRect(QRectF(3,4,26,24),3,3);pen()
        for y in (10,16,22):p.drawLine(4,y,28,y)
        p.drawLine(12,5,12,28)
    else:
        pen(ink);p.drawLine(3,4,3,28);p.drawLine(3,28,29,28);pen()
        pts=[(7,20),(14,11),(21,16),(28,5)]
        for a,b in zip(pts,pts[1:]):p.drawLine(*a,*b)
        p.setBrush(QColor('white'))
        for x,y in pts:p.drawEllipse(x-2,y-2,4,4)
    p.end();return pm

