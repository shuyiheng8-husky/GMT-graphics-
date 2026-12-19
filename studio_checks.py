"""Regression tests that run inside the actual desktop application, including the frozen EXE."""
import hashlib, json, traceback, time, sys, shutil
from PyQt5.QtGui import QContextMenuEvent, QImage
from PyQt5.QtCore import QPoint
import studio as st

def check(app, Studio):
    out=st.ROOT/'work'/'studio-checks'
    out.mkdir(parents=True,exist_ok=True)
    report={'frozen':bool(getattr(sys,'frozen',False)), 'tests':[], 'success':False}
    win=None
    def test(name, condition, **details):
        report['tests'].append(dict(name=name,passed=bool(condition),**details))
        if not condition:raise AssertionError(name+' '+str(details))
    def settle(success=True):
        limit=time.monotonic()+100
        while True:
            app.processEvents()
            if not win.timer.isActive() and not win.worker:break
            if time.monotonic()>limit:raise TimeoutError(win.status.text())
            time.sleep(.01)
        for _ in range(5):app.processEvents()
        if success and (win.ready!=win.revision or not win.result or not win.result.ok):
            raise AssertionError(win.status.text()+' '+win.alert.text()+' '+win.log.toPlainText()[-1800:])
    def png():
        path=win.result.outputs['figure.png']
        image=QImage(str(path))
        if image.isNull() or min(image.width(),image.height())<150:raise AssertionError("PNG")
        if not win.result.outputs['figure.pdf'].read_bytes().startswith(b'%PDF-'):raise AssertionError("PDF")
        return hashlib.sha256(path.read_bytes()).hexdigest()
    def snap(name):
        app.processEvents()
        if not win.grab().save(str(out/(name+'.png'))):raise IOError(name)
    try:
        win=Studio(st.ROOT/'work'/('test-'+st.uid()))
        win.resize(1390,875);win.show();settle()
        a=png();snap('studio')
        test('初次预览与图件',win.exportbtn.isEnabled() and len(win.tiles)==3,sha256=a,gmt=win.result.version)
        # Real widget events. An insertion preview must leave the document untouched.
        from PyQt5.QtCore import Qt, QEvent
        from PyQt5.QtTest import QTest
        from PyQt5.QtGui import QMouseEvent
        from blocks import TOP,PITCH
        from widgets import brief
        from PyQt5.QtWidgets import QLabel
        panel=win.assembly
        def drag(piece,y,mode='drop',picture=None):
            board=panel.board
            app.processEvents()
            start=piece.rect().center()
            end=board.mapToGlobal(QPoint(48,y))
            QTest.mousePress(piece,Qt.LeftButton,pos=start)
            def send(g):
                app.sendEvent(piece,QMouseEvent(QEvent.MouseMove,piece.mapFromGlobal(g),g,
                                                Qt.NoButton,Qt.LeftButton,Qt.NoModifier))
            send(end)
            if not panel.dragging:raise AssertionError('drag did not start')
            if picture:snap(picture)
            if mode=='cancel':QTest.keyClick(piece,Qt.Key_Escape)
            if mode=='outside':
                end=win.canvas.mapToGlobal(win.canvas.rect().center())
                send(end)
            QTest.mouseRelease(piece,Qt.LeftButton,pos=piece.mapFromGlobal(end))
            app.processEvents()
            if panel.dragging or panel.ghost.isVisible():raise AssertionError('drag did not finish')
        def names():return [s['module'] for s in win.doc['steps']]
        def field_tip(obj):
            win.tips.dismiss()
            app.sendEvent(obj,QEvent(QEvent.Enter))
            QTest.qWait(475)
            return win.tips.tip.isVisible()
        test('悬停输入框显示色带含义',field_tip(win.fields['-C'].editor) and '颜色' in win.tips.tip.text())
        snap('hover')
        app.sendEvent(win.fields['-C'].editor,QEvent(QEvent.Leave))
        test('指针移走收起说明',not win.tips.tip.isVisible())
        rev=win.revision
        drag(win.tiles[0],TOP+PITCH+23,'cancel')
        drag(win.tiles[1],TOP+20,'outside')
        test('取消和区外放手不修改工程',rev==win.revision and win.exportbtn.isEnabled() and names()==['grdimage','coast','colorbar'])
        panel.query.setText('grdcontour');app.processEvents()
        test('积木库模块检索','grdcontour' in panel.matches and not panel.parts['coast'].isVisible())
        panel.query.clear();app.processEvents()
        panel.library.verticalScrollBar().setValue(0)
        drag(panel.parts['grdcontour'],TOP+PITCH,picture='insertion')
        settle();snap('connected')
        test('从库中拖入等值线并自动成图',names()==['grdimage','grdcontour','coast','colorbar'] and png()!=a and
             win.current()['values']['infile_path']==win.doc['steps'][0]['values']['infile_path'])
        ident=win.current()['id']
        win.show_code(True)
        drag(win.tiles[1],TOP+2*PITCH+28)
        settle()
        script=win.editor.toPlainText()
        test('向下拖动后命令顺序同步',names()[2]=='grdcontour' and win.current()['id']==ident and
             script.index('gmt coast ')<script.index('gmt grdcontour '))
        drag(win.tiles[2],TOP+PITCH+20);settle()
        test('向上拼接且参数未丢失',names()[1]=='grdcontour' and win.current()['values']['-C']=='1000')
        win.back();settle()
        test('撤销拖动',names()[2]=='grdcontour')
        win.forward();settle()
        test('重做拖动',names()[1]=='grdcontour')
        win.show_code(False)
        win.replace_doc(st.new('空白'));app.processEvents()
        drag(panel.parts['coast'],TOP+18);settle()
        test('空白拼接区拖入第一块可绘图',names()==['coast'] and bool(png()))
        win.replace_doc(st.templates()[4]);settle()
        rev=win.revision
        drag(win.tiles[0],TOP+PITCH+26)
        test('采样积木不能移到输入测线之前',win.revision==rev and names()==['project','grdtrack'])
        win.replace_doc(st.templates()[0]);settle()
        win.tiles[1].click();test('点击海岸线积木',win.current()['module']=='coast' and '-W' in win.fields)
        win.tiles[0].click();win.show_code(True)
        win.editor.setPlainText(win.editor.toPlainText().replace('-Cgeo','-Cturbo'))
        test('代码草稿禁止导出',win.draft and not win.exportbtn.isEnabled())
        win.apply_code();settle();b=png();snap('code')
        test('代码调色后同步积木和预览',a!=b and win.fields['-C'].value=='turbo',sha256=b)
        saved=win.archive('色带试验')
        manifest=json.loads((saved/'manifest.json').read_text(encoding='utf8'))
        test('方案保留预览原件和工程',manifest['files']['figure.png']==b and all(hashlib.sha256((saved/k).read_bytes()).hexdigest()==v for k,v in manifest['files'].items()))
        win.show_code(False)
        win.fields['-C'].put('gray');win.launch()
        win.fields['-C'].put('rainbow');win.fields['-C'].put('geo')
        test('快速修改使旧图失效',not win.exportbtn.isEnabled())
        settle();test('连续改参只采用末次结果',png()==a and win.ready==win.revision)
        win.fields['infile_path'].put('missing_grid_404.nc');settle(False)
        test('缺失网格禁止导出旧图',not win.exportbtn.isEnabled() and win.ready!=win.revision and win.alert.isVisible(),message=win.alert.text())
        win.replace_doc(st.validate(json.loads((saved/'project.gmtstudio.json').read_text(encoding='utf8'))));settle()
        test('从工程恢复',png()==b)
        for i,doc in enumerate(st.templates()[:-1]):
            code=st.program(doc)
            test(doc['name']+' 模块与代码双向转换',st.program(st.recompile(doc,code))==code)
            if i==0:continue
            win.replace_doc(doc);settle()
            files=list(win.result.outputs)
            if i==4:
                data=win.result.rows['02_grdtrack.txt'].strip().splitlines()
                test('测线采样记录及距离',len(data)==118 and 1160<float(data[-1].split()[2])<1170,rows=len(data),last=data[-1])
            else:
                test(doc['name']+' 实际成图',bool(png()),outputs=files)
            if i==2:
                snap('mechanisms');win.toggle_more()
                f=win.fields['-T']
                for obj in (f,f.editor or f.check):
                    app.sendEvent(obj,QContextMenuEvent(QContextMenuEvent.Mouse,QPoint(3,3)))
                    test('右击节面帮助 '+type(obj).__name__,win.help.isVisible() and '节面' in win.help.toPlainText())
                    win.help.hide()
        from import_checks import verify
        verify(win,app,test,settle,snap,png,out)
        win.auto.setChecked(False);win.replace_doc(st.new('空白'))
        win.add('coast');win.add('basemap');win.move_by(-1);win.duplicate();win.toggle();win.delete()
        test('添加、移位、复制、停用和删除',[s['module'] for s in win.doc['steps']]==['basemap','coast'])
        win.back();test('撤销删除',len(win.tiles)==3 and not win.current()['enabled'])
        win.forward();test('重做删除',len(win.tiles)==2)
        coverage={};hovers=0
        for m in st.MODULES:
            win.doc=st.new('参数检查',st.step(m));win.extra=False;win.build()
            common=list(win.fields);win.toggle_more()
            missing=set('-'+f for f in st.flags(m))-set(win.fields)
            if missing:raise AssertionError((m,missing))
            for k,f in win.fields.items():
                name=next(x for x in f.findChildren(QLabel) if x.objectName()!='flag')
                flag=next(x for x in f.findChildren(QLabel) if x.objectName()=='flag')
                match=brief(m,k)
                if '右击' not in match or not f.entry.get('zh') or not f.entry.get('fill'):
                    raise AssertionError((m,k,match))
                for obj in (name,flag,f.editor or f.check):
                    win.tips.dismiss()
                    app.sendEvent(obj,QEvent(QEvent.Enter))
                    if not (win.tips.delay.isActive() and win.tips.anchor is f and win.tips.k==k and win.tips.m==m):
                        raise AssertionError((m,k,'hover'))
                    app.sendEvent(obj,QEvent(QEvent.Leave))
                    hovers+=1
            coverage[m]={'common':common,'advanced':list(win.fields)}
            app.processEvents()
        test('逐个创建模块表单与高级选项',len(coverage)==158,modules=len(coverage),fields=sum(len(x['advanced']) for x in coverage.values()))
        test('参数名、选项字母和输入控件的悬停关联',hovers==7827,targets=hovers)
        st.save_json(out/'fields.json',coverage)
        report['success']=True
    except BaseException:
        report['traceback']=traceback.format_exc()
        if win:snap('error')
    finally:
        st.save_json(out/'desktop.json',report)
        if win:
            win.dirty=win.draft=False;win.close()
            if win.worker:win.worker.wait(10000)
            shutil.rmtree(win.home,ignore_errors=True)
    return int(not report['success'])
