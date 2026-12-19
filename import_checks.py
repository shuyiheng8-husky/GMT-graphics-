"""End-to-end checks. Exercise Qt drop events, the real import worker, GMT and exports."""
from pathlib import Path
import time, shutil
import numpy as np
from PyQt5.QtCore import QMimeData, QUrl, QPoint, QPointF, Qt
from PyQt5.QtGui import QDragEnterEvent, QDropEvent
from openpyxl import Workbook
from import_ui import Review
import studio as st
import ingest

def drop(app,win,paths):
    mime=QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    args=(Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
    for event in (QDragEnterEvent(QPoint(35,35),*args), QDropEvent(QPointF(35,35),*args)):
        app.sendEvent(win,event)
        if not event.isAccepted():raise AssertionError('Window refused drop')
    app.processEvents()

def verify(win,app,test,settle,snap,png,out):
    folder=win.home/'import-tests';folder.mkdir()
    def file(name,text):
        p=folder/name;p.write_text(text,encoding='utf8');return p
    def read(*paths,options=None,invalid=False):
        old=win.revision
        win.dirty=False
        if options is None:drop(app,win,paths)
        else:win.imports.start(paths,options)
        stop=time.monotonic()+60
        while win.imports.reader:
            app.processEvents()
            if time.monotonic()>stop:raise TimeoutError('Import')
            time.sleep(.01)
        if invalid:return win.revision==old and win.alert.isVisible()
        if old==win.revision:raise AssertionError(win.alert.text())
        settle()
        if not win.imports.banner.isVisible():raise AssertionError('Missing import controls')
        return win.doc['inbound']
    def review(name):
        d=Review(win,win.doc['inbound'])
        d.show();app.processEvents()
        if not d.grab().save(str(out/(name+'.png'))):raise IOError(name)
        return d
    def picture(name):
        p=folder/name;shutil.copy2(win.result.outputs['figure.png'],p);return p
    table=file('震源 目录.csv','台站,纬度,经度,深度(km)\nA,31.4,112,8\nB,30.2,113,21\nC,32,114.2,12\nD,31.5,112.6,14\nE,30.9,113.7,17\nF,30.1,112.9,10\n')
    a=read(table)
    test('拖入中文表格，按表头重排列并着色',a['options']['columns']==[2,1,3] and a['options']['geo'] and
         a['pipeline']==['makecpt','plot','colorbar'] and np.allclose(np.loadtxt(a['assets'][0])[0],[112,31.4,8]),sha256=png())
    snap('import-data');d=review('columns')
    d.method.setCurrentIndex(d.method.findData('points'));d.apply()
    info=read(table,options=d.options)
    test('切换为不着色的散点',info['pipeline']==['plot'] and '-C' not in win.current()['values'],sha256=png())
    xlsx=folder/'profile.xlsx'
    wb=Workbook();sheet=wb.active;sheet.append(['距离','幅值'])
    for n in range(25):sheet.append([n/2,float(np.sin(n/2))])
    wb.save(xlsx);wb.close()
    info=read(xlsx)
    test('Excel 数据与自动折线',info['options']['mode']=='line' and len(np.loadtxt(info['assets'][0]))==25,sha256=png())
    xyz=file('regular.xyz',''.join(f'{i} {j} {i+j}\n' for i in range(5) for j in range(4)))
    a=read(xyz)
    test('规则 XYZ 无插值装网格并绘制色标',a['pipeline']==['xyz2grd','grdimage','colorbar'],sha256=png())
    nc=folder/'layers.nc';shutil.copy2(win.result.outputs['01_xyz2grd.nc'],nc)
    a=read(nc)
    test('网格头与真实范围',a['kind']=='grid' and a['region']==[0,4,0,3] and not a['geo'],sha256=png())
    points=file('points data.txt','1 1\n2 1.5\n3 2\n')
    a=read(points,nc)
    test('同时拖入网格与测线',a['pipeline']==['grdimage','colorbar','plot'],sha256=png())
    script=file('test.gmt','gmt begin demo png\nR=0/4/0/3\ngmt basemap -R$R -JX13c/8c -Baf\ngmt plot "points data.txt" -Sc0.35c -Gred\ngmt end show\n')
    a=read(script)
    test('原生脚本相对路径、变量、积木与代码',a['pipeline']==['basemap','plot'] and len(win.tiles)==2 and
         'points data.txt' in win.editor.toPlainText() and '-Gred' in win.editor.toPlainText(),sha256=png())
    snap('import-script')
    old=png()
    win.editor.setPlainText(win.editor.toPlainText().replace('-Gred','-Gblue'))
    win.apply_code();settle()
    test('编辑导入的脚本后积木和成图一起改变',win.doc['steps'][1]['values']['-G']=='blue' and png()!=old)
    src=file('signal.sh','gmt begin trace png\ngmt plot -R0/10/-1.5/1.5 -JX14c/8c -Baf -W1.8p,34/86/184 << EOF\n'+
        ''.join(f'{x} {np.sin(x)}\n' for x in np.linspace(0,10,241))+'EOF\ngmt end\n')
    a=read(src)
    test('脚本中的内嵌数据可独立复绘',len(a['assets'])==1 and a['pipeline']==['plot'],sha256=png())
    p=picture('sine.png')
    a=read(p)
    test('孤立 PNG 识别曲线并标明估计',a['options']['method']=='trace' and '估计' in a['summary'] and
         a['pipeline']==['basemap','plot'],sha256=png())
    d=review('calibrate');d.edits['region'].setText('0/10/-1.5/1.5');d.apply()
    a=read(p,options=d.options)
    xy=np.loadtxt(a['assets'][0],comments='>')
    mae=float(np.mean(abs(xy[:,1]-np.sin(xy[:,0]))))
    test('校准后与生成图像的正弦函数逐点比较',len(xy)>250 and mae<.04,mean_abs_error=mae,points=len(xy))
    snap('import-image')
    export=win.archive('图件校准')
    restored=ingest.load([export/'figure.png'],folder/'cache')
    paths=restored['inbound']['assets']
    test('校验匹配图件并恢复随方案携带的提取数据',restored['inbound']['kind']=='recipe' and
         Path(paths[0]).parent==export and Path(paths[0]).read_bytes()==Path(a['assets'][0]).read_bytes())
    win.replace_doc(restored);settle()
    test('由恢复的积木重新成图',bool(png()))
    # Tampering with the extracted data must prevent a silent relink.
    Path(paths[0]).write_bytes(b'0 0')
    try:st.read_project(export/'project.gmtstudio.json')
    except ValueError:bad=True
    else:bad=False
    test('拒绝载入被修改的提取数据',bad)
    invalid=file('bad.sh','gmt begin x png\nfor x in 1 2 3\ngmt end')
    test('不执行 Shell 语句并保留原工程',read(invalid,invalid=True) and '第 2 行' in win.alert.text())
    win.show_code(False);win.dirty=False
