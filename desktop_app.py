"""GMT Studio desktop. Each edit invalidates the previous result immediately."""
from __future__ import annotations
import sys,os,threading,json,time,shutil,traceback
from pathlib import Path
from copy import deepcopy
from functools import partial
from PyQt5.QtWidgets import *
from PyQt5.QtCore import Qt,QStandardPaths,QTimer,QThread,QSize,QUrl,QPoint
from PyQt5.QtGui import QFont,QKeySequence,QIcon,QDesktopServices,QPixmap,QColor,QImageReader
import studio as st
from widgets import (label,btn,box,layout,rule,row,scroll,Field,Canvas,TipController,Browser,NoWheel,
                     STYLE,glyph,opt_label,helphtml)
from studio import ROOT, MODULES,LABELS,sem
from blocks import Assembly
from import_ui import ImportController

APP_VERSION="1.2"
def msg(parent,title,body):
    a=QMessageBox(QMessageBox.Information,title,'',parent=parent)
    a.setTextFormat(Qt.PlainText);a.setText(str(body));a.exec_()

class Worker(QThread):
    def __init__(self,doc,rev):
        super().__init__();self.doc=deepcopy(doc);self.rev=rev;self.cancel=threading.Event();self.result=None;self.problem=''
    def run(self):
        try:self.result=st.run(self.doc,self.cancel)
        except Exception as exc:self.problem=str(exc)

class Archive(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.main=parent;self.setWindowTitle("保留的方案");self.resize(920,560)
        l=layout(self,True,18,12);t=row(l);t.addWidget(label('保留的方案','title'));t.addStretch();t.addWidget(label("勾选多组可一次导出。双击恢复参数。",'sub'))
        body=row(l);self.list=QListWidget();self.list.setFixedWidth(322);self.list.setIconSize(QSize(88,56));body.addWidget(self.list)
        self.viewer=Canvas();body.addWidget(self.viewer,1)
        self.info=label('','sub');self.info.setWordWrap(True);l.addWidget(self.info)
        bar=row(l);bar.addWidget(btn("移除",self.remove));bar.addStretch();bar.addWidget(btn("恢复所选参数",self.restore));bar.addWidget(btn("导出勾选方案",self.batch,'accent'))
        self.list.currentItemChanged.connect(self.show_item);self.list.itemDoubleClicked.connect(self.restore);self.fill()
    def fill(self):
        self.list.clear()
        for d in self.main.saved():
            try:
                md=json.loads((d/"manifest.json").read_text(encoding='utf8'))
                item=QListWidgetItem(md['title']+'\n'+md['created'])
                item.setData(Qt.UserRole,str(d));item.setCheckState(Qt.Unchecked);item.setSizeHint(QSize(272,76))
                pic=next(d.glob("*.png"),None)
                if pic:
                    img=QImageReader(str(pic));img.setScaledSize(img.size().scaled(QSize(88,56),Qt.KeepAspectRatio))
                    item.setIcon(QIcon(QPixmap.fromImage(img.read())))
                self.list.addItem(item)
            except (OSError,ValueError,KeyError):continue
        if self.list.count():self.list.setCurrentRow(0)
        else:self.info.setText("当前没有方案。预览完成后点“保留方案”，可在这里随时找回。")
    def show_item(self,item):
        self.viewer.scene().clear()
        if item:
            path=Path(item.data(Qt.UserRole));pic=next(path.glob("*.png"),None)
            if pic:self.viewer.picture(pic)
            self.info.setText(str(path)+'　·　'+', '.join(p.name for p in path.iterdir() if p.suffix in ('.png','.pdf','.txt','.nc')))
    def restore(self,*a):
        item=self.list.currentItem()
        if item and self.main.load_file(Path(item.data(Qt.UserRole))/"project.gmtstudio.json",True):self.accept()
    def remove(self):
        item=self.list.currentItem()
        if not item:return
        if QMessageBox.question(self,"移除方案","移到本地的已移除文件夹？原始数据不会改变。")!=QMessageBox.Yes:return
        p=Path(item.data(Qt.UserRole));dst=self.main.home/'removed';dst.mkdir(exist_ok=True)
        try:p.rename(dst/p.name);self.fill();self.main.update_actions()
        except OSError as e:msg(self,"无法移除",e)
    def batch(self):
        selected=[Path(self.list.item(i).data(Qt.UserRole)) for i in range(self.list.count()) if self.list.item(i).checkState()==Qt.Checked]
        if not selected:return msg(self,"导出方案","请先勾选需要的方案。")
        folder=QFileDialog.getExistingDirectory(self,'选择导出目录')
        if not folder:return
        try:
            out=Path(folder)/('GMT-Sets-'+st.uid());out.mkdir()
            for p in selected:shutil.copytree(p,out/p.name)
            self.info.setText(f"已导出 {len(selected)} 组　"+str(out))
        except OSError as exc:msg(self,"导出未完成",exc)

class Studio(QMainWindow):
    def __init__(self,home=None):
        super().__init__()
        self.setWindowTitle("GMT Studio   ·   模块化绘图");self.setWindowIcon(QIcon(glyph('grdimage',48)))
        self.setMinimumSize(990,660);self.resize(1430,895)
        self.home=Path(home) if home else Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        self.store=self.home/"sets";self.store.mkdir(parents=True,exist_ok=True)
        self.doc=st.templates()[0];self.worker=None;self.result=None;self.revision=0;self.ready=-1;self.pending=False
        self.lastdir='';self.path=None;self.dirty=False;self.undo=[];self.redo=[];self.external=False;self.draft=False
        self.before=deepcopy(self.doc);self.lastedit=0;self.closing=False;self.extra=False
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.auto_run)
        self.codesync=QTimer(self);self.codesync.setSingleShot(True);self.codesync.timeout.connect(self.sync_code)
        center=box();self.setCentralWidget(center);root=layout(center,True,0,0)
        top=row(root,(16,10,16,10),9,'top')
        logo=label();logo.setPixmap(glyph('grdimage',32));top.addWidget(logo);top.addWidget(label("GMT Studio","brand"));top.addSpacing(16)
        self.menuNew=QMenu(self)
        self.menuNew.addAction("新建空白工程",lambda:self.use_template(6));self.menuNew.addSeparator()
        for i,d in enumerate(st.templates()[:-1]):self.menuNew.addAction(d["name"],partial(self.use_template,i))
        b=btn("新建 / 示例  ▾",style='nav');b.setMenu(self.menuNew);top.addWidget(b)
        top.addWidget(btn("打开",self.open_file,"nav"));self.importBtn=btn("导入",lambda:self.imports.choose(),"nav","拖入数据、图片或 GMT 脚本   Ctrl+I")
        top.addWidget(self.importBtn);top.addWidget(btn("保存",self.save,"nav"));top.addStretch()
        self.keepbutton=btn("＋  保留方案",self.keep,"save");top.addWidget(self.keepbutton)
        self.sets=btn("方案库",self.gallery,"nav");top.addWidget(self.sets)
        self.exportbtn=btn("导出图件",self.export,"accent");top.addWidget(self.exportbtn)
        top.addWidget(btn("帮助",self.guide,"nav"))
        self.split=QSplitter(Qt.Horizontal);self.split.setHandleWidth(2);self.split.setChildrenCollapsible(False);root.addWidget(self.split,1)
        left=box('left');self.split.addWidget(left);left.setMinimumWidth(375);left.setMaximumWidth(600);ll=layout(left,True,0,0)
        header=row(ll,(15,10,13,8),6)
        header.addWidget(label('积木编程','title'));header.addStretch()
        self.undoBtn=btn('撤销',self.back,'plain','Ctrl+Z');self.redoBtn=btn('重做',self.forward,'plain','Ctrl+Y')
        header.addWidget(self.undoBtn);header.addWidget(self.redoBtn)
        self.addBtn=btn("＋ 添加模块",self.choose,"accent","搜索全部 158 个 GMT 模块  Ctrl+K");header.addWidget(self.addBtn)
        self.tips=TipController(self)
        self.panes=QSplitter(Qt.Vertical);self.panes.setHandleWidth(5);self.panes.setChildrenCollapsible(False)
        ll.addWidget(self.panes,1)
        self.assembly=Assembly(self)
        self.panes.addWidget(self.assembly);self.blocks=self.assembly.view
        options=box();options.setMinimumHeight(185);self.panes.addWidget(options)
        ol=layout(options,True,0,0)
        hd=row(ol,(15,7,12,5),4);self.act=label('','head');hd.addWidget(self.act,1)
        self.more=btn("更多参数",self.toggle_more,'plain');hd.addWidget(self.more)
        self.form=scroll(ol)
        self.panes.setSizes([280,408])
        self.right=box();self.split.addWidget(self.right);rl=layout(self.right,True,0,0)
        toolbar=row(rl,(15,4,12,4),4);self.tab=QTabBar();self.tab.setDrawBase(False)
        for s in ("图像","数据","日志"):self.tab.addTab(s)
        toolbar.addWidget(self.tab);toolbar.addStretch()
        self.auto=QCheckBox("即时预览");self.auto.setChecked(True);self.auto.toggled.connect(self.auto_changed);toolbar.addWidget(self.auto)
        toolbar.addSpacing(5);self.runbutton=btn("运行",self.run_now,'accent','Ctrl+Enter 运行当前内容');toolbar.addWidget(self.runbutton)
        self.stopBtn=btn("停止",self.stop);toolbar.addWidget(self.stopBtn)
        rule(rl)
        self.imports=ImportController(self,rl)
        self.preview=QSplitter(Qt.Vertical);self.preview.setChildrenCollapsible(False);self.preview.setHandleWidth(3);rl.addWidget(self.preview,1)
        view=box();self.preview.addWidget(view);vl=layout(view,True,0,0)
        self.alert=label('','error');self.alert.setWordWrap(True);self.alert.hide();vl.addWidget(self.alert)
        self.stack=QStackedWidget();self.stack.setMinimumHeight(125);vl.addWidget(self.stack,1)
        self.canvas=Canvas();self.stack.addWidget(self.canvas)
        self.table=QTableWidget();self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.table.setAlternatingRowColors(True);self.stack.addWidget(self.table)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.stack.addWidget(self.log)
        self.tab.currentChanged.connect(self.tabchange)
        bot=row(vl,(11,5,10,5),5)
        self.outputs=NoWheel();self.outputs.setMinimumWidth(115);self.outputs.setMaximumWidth(200);self.outputs.activated[str].connect(self.pick_output)
        bot.addWidget(self.outputs);self.outputPopup=btn("另存",self.save_output,"plain","保存当前文件");bot.addWidget(self.outputPopup)
        bot.addStretch()
        self.dpi=NoWheel();self.dpi.addItems([f'{i} dpi' for i in (96,120,150,200,300,600)]);self.dpi.setCurrentText('150 dpi')
        self.dpi.activated[str].connect(self.set_dpi);bot.addWidget(self.dpi)
        bot.addWidget(btn("−",lambda:self.canvas.zoom(1/1.25),'plain'));bot.addWidget(btn("适应",self.canvas.fit,'plain'));bot.addWidget(btn("＋",lambda:self.canvas.zoom(1.25),'plain'))
        self.codeBtn=btn("〈〉 代码预览",self.show_code);bot.addWidget(self.codeBtn)
        self.codebox=box();self.preview.addWidget(self.codebox);cl=layout(self.codebox,True,(12,6,12,9),4)
        title=row(cl);title.addWidget(label("GMT 代码","head"));title.addWidget(label("每行一个 GMT 模块","sub"));title.addStretch()
        title.addWidget(btn("复制",lambda:QApplication.clipboard().setText(self.editor.toPlainText()),'plain'))
        title.addWidget(btn("还原",self.discard,'plain'));title.addWidget(btn("应用并运行",self.apply_code,"accent","Ctrl+Enter"))
        self.editor=QPlainTextEdit();self.editor.setMinimumHeight(68);self.editor.setStyleSheet("font:14px Consolas,'DejaVu Sans Mono';background:#f6f9fb;color:#153f58")
        self.editor.setTabChangesFocus(False);self.editor.textChanged.connect(self.code_edited);cl.addWidget(self.editor,1)
        self.codebox.hide()
        rule(root)
        stat=row(root,(15,5,15,5));self.filename=label('','sub');stat.addWidget(self.filename);stat.addStretch()
        self.status=label("","ok");stat.addWidget(self.status)
        self.split.setSizes([446,984]);self.split.setStretchFactor(0,0);self.split.setStretchFactor(1,1)
        self.help=QTextBrowser();self.help.setWindowFlags(Qt.Tool);self.help.setWindowTitle("参数说明  ·  GMT Studio")
        self.help.resize(485,535);self.help.setStyleSheet("padding:16px;color:#203950;background:white;font-size:15px")
        for seq,fn in [('Ctrl+O',self.open_file),('Ctrl+I',self.imports.choose),('Ctrl+N',lambda:self.use_template(6)),('Ctrl+S',self.save),('Ctrl+Shift+S',lambda:self.save(True)),
                       ('Ctrl+K',self.choose),('Ctrl+Return',self.run_now),('Ctrl+Enter',self.run_now),('Ctrl+E',self.export),
                       ('Ctrl+Z',self.back),('Ctrl+Y',self.forward),('Ctrl+D',self.duplicate)]:
            sc=QShortcut(QKeySequence(seq),self);sc.activated.connect(fn)
        self.build();self.invalidate(40)
    def saved(self):
        return sorted((d for d in self.store.iterdir() if d.is_dir() and (d/'manifest.json').exists()),reverse=True)
    def update_actions(self):
        ready=bool(self.result and self.result.ok and self.ready==self.revision and not self.draft and self.worker is None)
        self.keepbutton.setEnabled(ready);self.exportbtn.setEnabled(ready);self.outputPopup.setEnabled(ready and self.outputs.count()>0)
        self.exportbtn.setText("导出图件" if not ready or any(n.endswith(('.png','.pdf')) for n in self.result.outputs) else "导出数据")
        self.sets.setText(f"方案库  {len(self.saved())}")
        self.stopBtn.setEnabled(bool(self.worker or self.pending));self.undoBtn.setEnabled(bool(self.undo));self.redoBtn.setEnabled(bool(self.redo))
        self.filename.setText(('●  ' if self.dirty else '')+self.doc['name']+f'   /   {len(self.doc["steps"])} 个模块')
        if self.draft:self.assembly.cancel();self.tips.dismiss()
        self.split.widget(0).setEnabled(not self.draft);self.dpi.setEnabled(not self.draft)
        self.runbutton.setText("运行代码" if self.draft else "运行")
    def showhelp(self,m,k):
        self.tips.dismiss()
        self.help.setHtml(helphtml(m,k))
        self.help.setWindowTitle(f"{LABELS[m]}   {k if k.startswith('-') else ''}   ·   参数说明")
        point=self.form.mapToGlobal(self.form.rect().topRight())+QPoint(7,0)
        area=self.screen().availableGeometry()
        self.help.move(max(area.left(),min(area.right()-self.help.width(),point.x())),
                       max(area.top()+36,min(point.y(),area.bottom()-self.help.height()-12)))
        self.help.show();self.help.raise_()
    def guide(self):
        self.tips.dismiss()
        self.help.setWindowTitle('使用帮助  ·  GMT Studio')
        self.help.setHtml("""<h2>拼出第一张图</h2>
        <p>从左侧库把积木拖到右边的拼接区。绿色轮廓指示插入位置，松开即可拼上。单击库里的积木也能追加。按住积木上下拖动可换顺序，拖到上下边缘可以滚动。松在区外或按 Esc 取消，Ctrl+Z 撤销。点击积木调参数，右击或点右侧三点可以复制、停用或移除。</p>
        <p>在参数名、选项字母或输入框上停留，直接看作用和填法。右击或按 F1 看完整示例。点输入框旁的 … 选择文件、前一步结果或预设。选项值只填字母后的部分。取消勾选即可关闭。点“更多参数”按名称或 -T 搜索，区分大小写。</p>
        <p>打开即时预览，停止输入片刻后自动重绘。运行时旧图仅供参考。需要明确确认的操作或外部工程，请先检查参数再点运行。滚轮缩放，按住拖动，双击适应。</p>
        <h3>拖入数据、脚本或图件　Ctrl+I</h3>
        <p>直接拖文件到主窗口。表格可以在“数据与列设置”中检查行数、选择列和绘法。地理数据请写 lon、lat 表头。规则 XYZ 直接装网格，散点仅按值着色，选择插值才推算连续值。可同时拖入一张网格和多张点线表。</p>
        <p>拖入 GMT 脚本时，数据路径相对脚本解析。可将配套文件一起拖入。不会启动 Shell 或执行循环。遇到高级选项先核对代码，再按运行。</p>
        <p>普通图片只提供估计复绘。点“原图与校准”核对图框、线性坐标和色标，不能从截图唯一恢复原始数据、单位或投影。保留导出目录中的工程和校验清单，可从匹配的图片恢复积木。</p>
        <h3>编辑代码</h3><p>点击右下方“代码预览”，直接编辑 GMT 命令。按 Ctrl+Enter 应用并运行，积木会同步更新。每行一条命令。可以写 &gt; result.txt，不运行管道或其他 Shell 命令。不能无损拆分的命令保留在积木的原始参数框中。</p>
        <h3>保存与导出</h3><p>Ctrl+S 保存工程。Ctrl+Shift+S 另存。选定分辨率并预览后，点“保留方案”。可从方案库勾选多组一起导出。外部输入按路径引用，移动文件后需要重新选择。</p>
        <p>只运行来源可信的工程。batch、movie 等模块会运行脚本，修改数据前请备份。地震示例为合成数据。详细结果见日志。</p>""")
        self.help.show();self.help.raise_()
    def current(self):
        return self.doc["steps"][self.doc["selected"]] if self.doc['steps'] else None
    def build(self):
        self.imports.refresh()
        self.tiles=self.assembly.rebuild()
        if self.tiles:QTimer.singleShot(0,self.scroll_current)
        self.render_fields();self.update_actions()
    def blockmenu(self,i,b,pos):
        self.select(i);menu=QMenu(self);menu.setAttribute(Qt.WA_DeleteOnClose)
        for text,callback in [('前移',lambda:self.move_by(-1)),('后移',lambda:self.move_by(1)),('复制',self.duplicate),('启用 / 停用',self.toggle),('删除',self.delete)]:
            menu.addAction(text,callback)
        menu.popup(b.mapToGlobal(pos))
    def scroll_current(self):
        if self.tiles:self.blocks.ensureWidgetVisible(self.tiles[self.doc['selected']],0,3)
    def select(self,i,*a):
        self.doc['selected']=i;self.before['selected']=i;self.extra=False
        for j,b in enumerate(self.tiles):b.chosen=j==i;b.update()
        self.render_fields()
    def choose(self):
        if self.draft:return
        dialog=Browser(self)
        if dialog.exec_():self.add(dialog.choice)
    def add(self,m):
        self.insert_piece(m,len(self.doc['steps']))
    def insert_piece(self,m,at):
        # Pick defaults and upstream data from earlier pieces only.
        if self.draft:return
        st.add_step(self.doc,m,at)
        self.extra=False;self.structure()
    def relocate(self,old,at):
        items=self.doc['steps']
        if self.draft or old==at or not 0<=at<len(items):return
        order=items.copy()
        order.insert(at,order.pop(old))
        # A producer must precede its consumers. Keep links by ID, never by index.
        moved=items[old]
        crossed=items[at:old] if at<old else items[old+1:at+1]
        for other in crossed:
            producer,consumer=(other,moved) if at<old else (moved,other)
            if st.ref(producer) in consumer['values'].values():
                self.status.setText(f"未移动　·　{LABELS[consumer['module']]} 要用到 {LABELS[producer['module']]} 的结果")
                return
        self.doc['steps']=order;self.doc['selected']=at;self.extra=False;self.structure()
    def move_by(self,delta):
        old=self.doc['selected'];self.relocate(old,old+delta)
    def duplicate(self):
        if not self.current() or self.draft:return
        item=deepcopy(self.current());item['id']=st.uid();item.pop('stdout',None);self.doc['selected']+=1
        self.doc['steps'].insert(self.doc['selected'],item);self.structure()
    def toggle(self):
        s=self.current();s['enabled']=not s['enabled'];self.structure()
    def delete(self):
        self.doc['steps'].pop(self.doc['selected']);self.doc['selected']=max(0,min(self.doc['selected'],len(self.doc['steps'])-1));self.extra=False;self.structure()
    def structure(self):
        self.changed(True);self.build()
    def toggle_more(self):self.extra=not self.extra;self.render_fields()
    def render_fields(self):
        self.tips.dismiss()
        container=box('form');l=layout(container,True,(15,5,14,13),8);s=self.current();self.fields={}
        self.more.setVisible(bool(s))
        if not s:
            self.act.setText("从示例开始")
            for i,d in enumerate(st.templates()[:-1]):l.addWidget(btn(d['name'],partial(self.use_template,i),'choice'))
            l.addStretch();self.form.setWidget(container);return
        m=s['module'];self.act.setText(LABELS[m]+'   ·   '+m)
        self.more.setText("返回常用" if self.extra else "更多参数  ›")
        self.more.setVisible(not s['manual'])
        first=not any(x['enabled'] and x['module'] in st.PLOTS for x in self.doc['steps'][:self.doc['selected']])
        def add(k):
            w=Field(self,s,k);self.fields[k]=w;l.addWidget(w)
        def input_field(k,title,hint):
            name=label(title,'sub');l.addWidget(name);e=QLineEdit(s[k]);e.setPlaceholderText(hint)
            for obj in (name,e):
                self.tips.attach(obj,e,m,k)
                obj.setContextMenuPolicy(Qt.CustomContextMenu)
                obj.customContextMenuRequested.connect(lambda pos:self.showhelp(m,k))
            def change(t):s[k]=t;self.changed()
            e.textEdited.connect(change);l.addWidget(e)
        if s['manual']:
            text=label('此命令按原有参数顺序运行。可在这里编辑参数，也可在代码区修改整条命令。','sub');text.setWordWrap(True);l.addWidget(text)
            input_field('raw','原始参数（不含 gmt 和模块名）','按 GMT 原始顺序填写')
            l.addWidget(btn('编辑整段代码',lambda:self.show_code(True)))
        elif self.extra:
            search=QLineEdit();search.setClearButtonEnabled(True);search.setPlaceholderText('查找参数，例如 -T、透明度、偏移')
            l.addWidget(search);self.query=search
            allrows=[]
            for f in st.flags(m):
                e=sem.param_help(m,f) or {};add('-'+f)
                allrows.append((self.fields['-'+f],'-'+f,opt_label(m,f)+e.get('zh','')))
            def filter_rows(text):
                q=text.strip()
                for w,f,t in allrows:w.setVisible(not q or (q==f if q.startswith('-') else q in t or q==f[1:]))
            search.textChanged.connect(filter_rows)
            rule(l);input_field('before','位置参数或子命令','例如 subplot 的 begin 1x2')
            input_field('extra','附加参数','例如 -BWSne，或重复使用同一选项')
            l.addWidget(btn('编辑整段代码',lambda:self.show_code(True),'plain'))
            search.setFocus()
        else:
            if m in ('begin','figure','inset','subplot','nswing','clear'):
                input_field("before","名称 / 子命令与参数","如 begin 1x2、end 或文件名")
            for pos in MODULES[m]["positionals"]:
                if pos["id"]=="table" and m in ("project","makecpt") and not s["values"].get('table_path'):continue
                add(st.positional_key(pos))
            if m in ('grdvector','grdbarb'):add('comp2_path')
            for f in st.common(s,first):add('-'+f)
            extras=[k for k in s['values'] if k.startswith('-') and k not in self.fields]
            if extras:
                link=btn("其他已启用选项　"+'  '.join(extras[:7]),self.toggle_more,'plain');l.addWidget(link)
            note={"grdimage":"选色带或改变光照，查看地形起伏。悬停看用途，右击看填法与示例。","meca":"七列示例依次为经度、纬度、深度、走向、倾角、滑动角和震级。-T 只画节面，-t 设置透明度。",
                  "project":"已设起点、终点和间距时，可直接沿测线生成采样点。","colorbar":"色标沿用前一图层的色带。刻度和单位应与数据列一致。",
                  "coast":"分辨率从粗到细为 c、l、i、h、f。使用 a 可按图幅自动选择。"}.get(m,sem.module_help(m)['brief'])
            tip=label(note,'sub');tip.setWordWrap(True);l.addWidget(tip)
            if m in ('project','makecpt') and 'table_path' not in self.fields:
                def reveal():s['values']['table_path']='';self.render_fields()
                l.addWidget(btn('＋ 指定可选输入表',reveal,'plain'))
        l.addStretch();self.form.setWidget(container)
    def set_dpi(self,text):
        self.doc['dpi']=int(text.split()[0]);self.changed(True)
    def changed(self,structural=False):
        now=time.monotonic()
        if structural or now-self.lastedit>.75:
            self.undo=(self.undo+[deepcopy(self.before)])[-65:]
        self.lastedit=0 if structural else now
        self.redo.clear();self.before=deepcopy(self.doc);self.dirty=True
        self.invalidate()
    def back(self):
        if self.draft or self.editor.hasFocus():self.editor.undo();return
        if self.undo:self.redo.append(deepcopy(self.doc));self.go(self.undo.pop())
    def forward(self):
        if self.draft or self.editor.hasFocus():self.editor.redo();return
        if self.redo:self.undo.append(deepcopy(self.doc));self.go(self.redo.pop())
    def go(self,doc):
        self.doc=doc;self.before=deepcopy(doc);self.dirty=True;self.lastedit=0
        self.dpi.setCurrentText(str(doc['dpi'])+' dpi');self.build();self.invalidate()
    def invalidate(self,delay=430):
        self.revision+=1;self.ready=-1;self.timer.stop();self.pending=False
        if self.worker:self.worker.cancel.set()
        self.alert.hide()
        self.codesync.start(160)
        self.update_actions()
        if not any(s['enabled'] for s in self.doc['steps']):
            self.canvas.scene().clear();self.canvas.pix=None;self.outputs.clear();self.table.setRowCount(0)
            self.canvas.scene().addText('添加一个绘图模块，或从“新建 / 示例”中选择工程。')
            self.status.setText('等待添加模块');return
        if not self.auto.isChecked() or self.external or st.risk(self.doc):
            self.status.setText('参数已修改，按运行刷新。当前图不可导出。' if self.result else '检查参数后点击运行')
            self.warn('尚未运行　·　保留上次预览供参考' if self.result else '请核对外部工程或高级参数，点击运行。')
        else:
            self.status.setText("等待预览…");self.timer.start(delay)
    def warn(self,text):
        self.alert.setText(text[:205]);self.alert.show();self.alert.setToolTip(text)
    def auto_changed(self,on):
        if not on:self.timer.stop()
        elif self.ready!=self.revision and not self.draft:self.invalidate(50)
    def auto_run(self):
        if not self.draft and self.auto.isChecked() and not st.risk(self.doc) and not self.external:self.launch()
    def run_now(self):
        if self.draft:return self.apply_code()
        self.timer.stop()
        risky=[s['module'] for s in self.doc['steps'] if s['enabled'] and s['module'] in st.SIDE_EFFECT]
        if risky and QMessageBox.question(self,'确认执行','以下模块可能启动外部程序、运行脚本或修改文件。请只运行可信的工程。\n'+'、'.join(risky)+'\n继续运行？')!=QMessageBox.Yes:return
        self.external=False
        self.launch()
    def launch(self):
        if self.worker:
            self.pending=True;self.worker.cancel.set();return
        self.timer.stop();self.pending=False;self.alert.hide();self.ready=-1
        self.worker=Worker(self.doc,self.revision);self.worker.finished.connect(self.completed)
        self.status.setText('GMT 正在计算…');self.update_actions();self.worker.start()
    def completed(self):
        w=self.worker;self.worker=None;res=w.result;w.deleteLater()
        if self.closing or w.cancel.is_set() or self.revision!=w.rev:
            if res:res.clean()
            if self.closing:self.close();return
            if self.pending:self.launch()
            else:self.update_actions()
            return
        if res:
            self.log.setPlainText('GMT '+res.version+'\n'+res.code()+'\n\n'+'\n'.join(res.messages))
            if 'inbound' in self.doc:
                self.log.appendPlainText('\n导入说明\n'+'\n'.join(self.doc['inbound']['notes']))
        if not res or not res.ok:
            problem=w.problem or res.error
            self.warn(('未更新，仍显示上次结果　' if self.result else '运行失败　')+problem)
            self.status.setText('请检查参数，详情见日志')
            if res:res.clean()
        else:
            if self.result:self.result.clean()
            self.result=res;self.ready=w.rev
            self.alert.hide()
            self.outputs.clear();self.table.setRowCount(0)
            imgs=[n for n in res.outputs if n.lower().endswith(('.png','.jpg','.tif','.jpeg','.tiff'))]
            rows=list(res.rows)
            if not imgs:
                self.canvas.scene().clear();self.canvas.pix=None;self.canvas.scene().addText("此工程未生成可显示的图像，请查看数据或日志。")
            self.outputs.addItems(list(dict.fromkeys(imgs+rows[::-1]+list(res.outputs))))
            if self.outputs.count():self.pick_output(self.outputs.currentText())
            else:self.tab.setCurrentIndex(2)
            self.status.setText(f"GMT {res.version}    ·    已更新  {res.seconds:.2f} s    ·    {len(res.outputs)} 个文件")
        self.update_actions()
    def tabchange(self,n):
        self.stack.setCurrentIndex(n)
        if not self.result:return
        if n==1:
            if self.result.rows:
                key=next(reversed(self.result.rows));self.display_data(key);self.outputs.setCurrentText(key)
            else:self.table.setColumnCount(1);self.table.setHorizontalHeaderLabels(['没有表格结果']);self.table.horizontalHeader().setStretchLastSection(True)
        elif n==0:
            key=next((k for k in self.result.outputs if k.lower().endswith(('.png','.jpg','.jpeg','.tif','.tiff'))),None)
            if key:self.outputs.setCurrentText(key);self.canvas.picture(self.result.outputs[key])
    def pick_output(self,name):
        if not self.result or name not in self.result.outputs:return
        if name in self.result.rows:
            self.tab.setCurrentIndex(1);self.display_data(name)
        elif name.lower().endswith(('.png','.jpeg','.jpg','.tif','.tiff')):
            self.tab.setCurrentIndex(0);self.canvas.picture(self.result.outputs[name])
        else:self.status.setText(name+'　·　可用“另存”保存该文件')
        self.outputs.setCurrentText(name)
    def display_data(self,name):
        lines=[s.split() for s in self.result.rows[name].splitlines()[:500] if s.strip()]
        count=min(64,max([len(r) for r in lines]+[1]))
        self.table.clear();self.table.setColumnCount(count);self.table.setRowCount(len(lines))
        self.table.setHorizontalHeaderLabels([f'第 {i+1} 列' for i in range(count)])
        for i,line in enumerate(lines):
            for j,x in enumerate(line[:count]):self.table.setItem(i,j,QTableWidgetItem(x))
        self.table.resizeColumnsToContents()
        for i in range(count):self.table.setColumnWidth(i,min(330,max(110,self.table.columnWidth(i))))
        self.table.setToolTip('最多预览 500 行、64 列或前 96 KB，另存会保留完整文件。')
    def stop(self):
        self.timer.stop();self.pending=False
        if self.worker:self.worker.cancel.set()
        self.status.setText('已停止');self.warn('已取消这次计算。请重新运行后再导出。')
        self.update_actions()
    def show_code(self,on=None):
        on=self.codebox.isHidden() if on is None else on
        if not on and self.draft:
            if QMessageBox.question(self,"未应用的代码","关闭并放弃未应用的代码修改？")!=QMessageBox.Yes:return
            self.discard()
        self.codebox.setVisible(on)
        self.codeBtn.setText("收起代码" if on else "〈〉 代码预览")
        if on:
            self.sync_code();self.preview.setSizes([max(250,self.preview.height()-235),235])
    def sync_code(self):
        if not self.draft and not self.codebox.isHidden():
            self.editor.blockSignals(True)
            try:self.editor.setPlainText(st.program(self.doc))
            except Exception as exc:self.editor.setPlainText('# '+str(exc))
            finally:self.editor.blockSignals(False)
    def code_edited(self):
        if not self.draft:
            self.draft=True;self.timer.stop();self.pending=False
            if self.worker:self.worker.cancel.set()
            self.status.setText("代码未应用　·　Ctrl+Enter 运行，或点还原")
            self.update_actions()
    def discard(self):
        self.draft=False;self.sync_code()
        if self.ready!=self.revision:self.invalidate()
        else:self.status.setText("已还原代码");self.alert.hide();self.update_actions()
    def apply_code(self):
        try:doc=st.recompile(self.doc,self.editor.toPlainText())
        except Exception as exc:self.warn(str(exc));return
        self.draft=False;self.editor.clearFocus();self.doc=doc;self.extra=False;self.structure();self.run_now()
    def confirm_leave(self):
        if self.draft:
            if QMessageBox.question(self,'未应用的代码','有未运行的代码。放弃这部分修改？')!=QMessageBox.Yes:return False
            self.discard()
        if not self.dirty:return True
        v=QMessageBox.question(self,'保存工程','是否保存当前工程的修改？',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        return self.save() if v==QMessageBox.Save else v==QMessageBox.Discard
    def replace_doc(self,d,path=None,foreign=False):
        if self.result:self.result.clean()
        self.result=None;self.ready=-1
        self.log.clear();self.canvas.scene().clear();self.canvas.pix=None;self.canvas.auto=True;self.outputs.clear();self.table.clear()
        self.table.setRowCount(0);self.tab.setCurrentIndex(0)
        self.path=path;self.external=foreign;self.doc=d;self.draft=False
        self.dpi.setCurrentText(str(d['dpi'])+' dpi');self.before=deepcopy(d);self.lastedit=0
        self.extra=False;self.undo=[];self.redo=[];self.dirty=False;self.build();self.invalidate(10)
    def use_template(self,i,*args):
        if self.confirm_leave():self.replace_doc(st.templates()[i])
    def open_file(self):
        self.imports.choose()
    def load_file(self,path,archive=False):
        try:
            if not archive and path.suffix.lower()!='.json':return self.imports.start([path])
            d=st.read_project(path)
            if not self.confirm_leave():return False
            self.replace_doc(d,None if archive else path,not archive)
            return True
        except Exception as e:msg(self,"无法打开工程",e);return False
    def save(self,asnew=False):
        if self.draft:msg(self,"代码未应用","请先应用代码或还原，然后保存工程。");return False
        p=self.path
        if asnew or not p:
            name=QFileDialog.getSaveFileName(self,'保存工程',self.doc['name']+'.gmtstudio.json','GMT Studio (*.gmtstudio.json)')[0]
            if not name:return False
            p=Path(name)
        try:st.save_json(p,self.doc);self.path=p;self.dirty=False;self.update_actions();self.status.setText("工程已保存");return True
        except OSError as e:msg(self,'保存失败',e);return False
    def set_dpi_value(self,n):
        self.doc['dpi']=n;self.dpi.setCurrentText(f'{n} dpi')
    def archive(self,title):
        if self.ready!=self.revision or self.draft or self.worker:raise ValueError("当前结果仍未更新。")
        path=self.store/(time.strftime('%Y%m%d-%H%M%S')+'-'+st.uid())
        st.write_set(path,self.doc,self.result,title);self.update_actions();self.status.setText("已保留　"+title)
        return path
    def keep(self):
        if not self.keepbutton.isEnabled():return
        title,ok=QInputDialog.getText(self,"保留当前方案","名称",text=self.doc['name']+' '+time.strftime('%H%M%S'))
        if ok and title.strip():
            try:self.archive(title.strip())
            except Exception as e:msg(self,"保存失败",e)
    def gallery(self):
        Archive(self).exec_()
    def save_output(self):
        if not self.outputPopup.isEnabled():return
        name=self.outputs.currentText()
        p=QFileDialog.getSaveFileName(self,"另存完整文件",name)[0]
        if p:
            try:shutil.copy2(self.result.outputs[name],p);self.status.setText("已保存　"+Path(p).name)
            except OSError as e:msg(self,"另存失败",e)
    def export(self):
        if not self.exportbtn.isEnabled():return
        base=QFileDialog.getExistingDirectory(self,'选择目录，保存图件、数据、工程和代码')
        if not base:return
        target=Path(base)/('GMT-'+time.strftime('%Y%m%d-%H%M%S')+'-'+st.uid()[:4])
        try:
            st.write_set(target,self.doc,self.result,self.doc['name']);self.status.setText("已导出　"+target.name)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        except Exception as e:msg(self,"导出失败",e)
    def closeEvent(self,e):
        if not self.closing and not self.confirm_leave():e.ignore();return
        self.assembly.cancel();self.tips.dismiss()
        self.closing=True;self.timer.stop();self.codesync.stop()
        if self.worker:self.worker.cancel.set();e.ignore();return
        if self.imports.reader:e.ignore();return
        self.help.close()
        if self.result:self.result.clean()
        e.accept()

def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling,True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps,True)
    app=QApplication(sys.argv[:1]);app.setApplicationName('GMT Studio');app.setStyle('Fusion');app.setStyleSheet(STYLE)
    if '--selftest' in sys.argv:
        from studio_checks import check
        return check(app,Studio)
    if '--census' in sys.argv:
        sys.path.insert(0,str(ROOT/'packaging'))
        import census316
        out=ROOT/'work';out.mkdir(exist_ok=True)
        with (out/'census.log').open('w',encoding='utf8') as log:
            import contextlib
            with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):return census316.main([])
    win=Studio()
    screen=app.primaryScreen().availableGeometry()
    win.resize(min(1440,screen.width()-24),min(920,screen.height()-55))
    win.show()
    return app.exec_()
if __name__=='__main__':sys.exit(main())
