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
        win.tiles[1].click();test('点击海岸线方块',win.current()['module']=='coast' and '-W' in win.fields)
        win.tiles[0].click();win.show_code(True)
        win.editor.setPlainText(win.editor.toPlainText().replace('-Cgeo','-Cturbo'))
        test('代码草稿禁止导出',win.draft and not win.exportbtn.isEnabled())
        win.apply_code();settle();b=png();snap('code')
        test('代码调色后同步方块和预览',a!=b and win.fields['-C'].value=='turbo',sha256=b)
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
        win.auto.setChecked(False);win.replace_doc(st.new('空白'))
        win.add('coast');win.add('basemap');win.move_by(-1);win.duplicate();win.toggle();win.delete()
        test('添加、移位、复制、停用和删除',[s['module'] for s in win.doc['steps']]==['basemap','coast'])
        win.back();test('撤销删除',len(win.tiles)==3 and not win.current()['enabled'])
        win.forward();test('重做删除',len(win.tiles)==2)
        coverage={}
        for m in st.MODULES:
            win.doc=st.new('参数检查',st.step(m));win.extra=False;win.build()
            common=list(win.fields);win.toggle_more()
            missing=set('-'+f for f in st.flags(m))-set(win.fields)
            if missing:raise AssertionError((m,missing))
            coverage[m]={'common':common,'advanced':list(win.fields)}
            app.processEvents()
        test('逐个创建模块表单与高级选项',len(coverage)==158,modules=len(coverage),fields=sum(len(x['advanced']) for x in coverage.values()))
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
