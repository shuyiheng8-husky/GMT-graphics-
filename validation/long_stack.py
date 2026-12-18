"""Exercise long stacks, insertion geometry, reference stability and input focus."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import Qt, QEvent, QPoint
from PyQt5.QtGui import QMouseEvent, QContextMenuEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel
from blocks import PITCH, TOP
from desktop_app import Studio, STYLE
import studio as st

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet(STYLE)
work=st.ROOT/'work'/'long-stack'
win=Studio(work)
win.resize(1028,748)
win.show()
win.activateWindow()
win.auto.setChecked(False)
panel=win.assembly
bar=panel.view.verticalScrollBar()
events=[]
def test(name,condition,**info):
    events.append(dict(test=name,passed=bool(condition),**info))
    if not condition:raise AssertionError(name)
def mouse(b,p,kind):
    pt=panel.view.viewport().mapToGlobal(p)
    local=b.mapFromGlobal(pt)
    if kind=='move':
        app.sendEvent(b,QMouseEvent(QEvent.MouseMove,local,pt,Qt.NoButton,Qt.LeftButton,Qt.NoModifier))
    else:
        QTest.mouseRelease(b,Qt.LeftButton,pos=local)
    app.processEvents()
def dragtoend(b,down):
    y=panel.view.viewport().height()-4 if down else 4
    point=QPoint(60,y)
    QTest.mousePress(b,Qt.LeftButton)
    mouse(b,point,'move')
    for i in range(240):
        panel.auto_scroll()
        app.processEvents()
        if bar.value()==(bar.maximum() if down else 0):break
    test('edge scroll '+str(down),bar.maximum()>0 and bar.value()==(bar.maximum() if down else 0),scroll=bar.value())
    mouse(b,point,'release')
try:
    win.replace_doc(st.new('stack',*[st.step('coast',W=str(i)+'p') for i in range(18)]))
    QTest.qWait(120)
    seq=[s['id'] for s in win.doc['steps']]
    dragtoend(win.tiles[0],True)
    test('drag first to last',[s['id'] for s in win.doc['steps']]==seq[1:]+seq[:1])
    dragtoend(win.tiles[-1],False)
    test('drag last to first',[s['id'] for s in win.doc['steps']]==seq)
    st.save_json(work/'test.gmtstudio.json',win.doc)
    doc=st.validate(json.loads((work/'test.gmtstudio.json').read_text(encoding='utf8')))
    test('project preserves all repeated blocks',doc==win.doc)
    win.replace_doc(st.templates()[2])
    QTest.qWait(100)
    target=win.fields['-T']
    name=next(x for x in target.findChildren(QLabel) if x.objectName()!='flag')
    target.editor.setFocus()
    app.sendEvent(name,QEvent(QEvent.Enter))
    QTest.qWait(470)
    test('hover stays non-modal',win.tips.tip.isVisible() and '节面' in win.tips.tip.text() and target.editor.hasFocus())
    QTest.keyClick(target.editor,Qt.Key_F1)
    test('F1 opens full help',win.help.isVisible() and '节面' in win.help.toPlainText())
    win.help.hide()
    win.toggle_more()
    low=win.fields['-t'].editor
    app.sendEvent(low,QContextMenuEvent(QContextMenuEvent.Mouse,QPoint(2,3)))
    test('lowercase t is transparency','透明度' in win.help.toPlainText() and '节面' not in win.help.toPlainText())
    win.help.hide()
    win.replace_doc(st.templates()[0])
    win.show_code(True)
    win.editor.setPlainText(win.editor.toPlainText().replace('geo','turbo'))
    test('draft locks both areas',win.draft and not win.tiles[0].isEnabled() and not panel.parts['plot'].isEnabled())
    win.discard()
    test('discard unlocks both areas',win.tiles[0].isEnabled() and panel.parts['plot'].isEnabled())
    # Inserting a consumer above a producer must not create a forward reference.
    d=st.new('insert',st.step('grdgradient'),st.step('surface'))
    s=st.add_step(d,'grdimage',1)
    test('only preceding results become inputs',s['values']['-I']==st.ref(d['steps'][0]) and 'infile_path' not in s['values'])
    print('PASS',len(events))
finally:
    st.save_json(work/'scroll.json',events)
    win.draft=win.dirty=False
    win.close()
