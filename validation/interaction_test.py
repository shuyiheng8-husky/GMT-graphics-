import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop_app import *
from PyQt5.QtTest import QTest as qt
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QContextMenuEvent
app=QApplication([]);app.setStyle("Fusion");app.setStyleSheet(STYLE)
w=Studio(st.ROOT/'work'/('gui-'+st.uid()));w.resize(1280,760);w.show();w.activateWindow()
def wait():
 for i in range(1700):
  app.processEvents();time.sleep(.01)
  if not w.worker and not w.timer.isActive():break
 for j in range(5):app.processEvents()
 print(w.status.text(),w.alert.text(),flush=True)
def click(obj):
 qt.mouseClick(obj,Qt.LeftButton);app.processEvents()
def confirm():
 b=app.activeModalWidget()
 b.query.setText('coast');qt.keyClick(b.query,Qt.Key_Return)
try:
 wait()
 w.replace_doc(st.templates()[-1])
 QTimer.singleShot(100,confirm);click(w.addBtn)
 print('selected:',w.current()['module'],flush=True)
 wait()
 click(w.codeBtn);assert not w.codebox.isHidden()
 w.activateWindow(); w.editor.setFocus();qt.qWait(200);print("focus",w.isActiveWindow(),w.editor.hasFocus(),flush=True)
 w.editor.selectAll();w.editor.insertPlainText(w.editor.toPlainText().replace('-JM16c','-JM13c'))
 qt.keyClick(w.editor,Qt.Key_Return,Qt.ControlModifier)
 wait()
 print('Ctrl+Enter:',w.draft,w.current()['values'].get('-J'),flush=True)
 assert not w.draft and w.fields['-J'].value=='M13c'
 p1=w.archive('测试一')
 w.fields['-W'].editor.selectAll()
 qt.keyClicks(w.fields['-W'].editor,'1p,red')
 wait()
 assert '-W1p,red' in w.editor.toPlainText()
 p2=w.archive('测试二')
 a=Archive(w)
 assert a.list.count()==2
 a.list.item(0).setCheckState(Qt.Checked);a.list.item(1).setCheckState(Qt.Checked)
 QFileDialog.getExistingDirectory=lambda *a:str(w.home)
 a.batch()
 print('方案',a.info.text(),flush=True)
 assert len(list(w.home.glob("GMT-Sets-*/*/figure.png")))==2
 w.dirty=False;w.load_file(p1/'project.gmtstudio.json',True);wait()
 assert w.current()['values']['-W']!='1p,red'
 w.show_code(False);w.replace_doc(st.templates()[2]);wait()
 click(w.more);w.query.setText('-T')
 f=w.fields['-T'];f.put('1')
 wait();print('T1',w.log.toPlainText()[-250:])
 app.sendEvent(f.editor,QContextMenuEvent(QContextMenuEvent.Mouse,QPoint(3,3)))
 app.processEvents()
 assert w.help.grab().save(str(w.home/'help.png'))
 w.help.hide()
 w.replace_doc(st.templates()[0]);wait()
 w.fields['infile_path'].put(str((st.ROOT/'sample/wpac_120_160_10m.grd').resolve()))
 w.show_code(True);wait()
 w.editor.setPlainText(w.editor.toPlainText().replace('gmt coast','gmt grdcontour '+str((st.ROOT/'sample/wpac_120_160_10m.grd').resolve())+' -C1000 -W0.2p,white\ngmt coast'))
 w.apply_code();wait();assert len(w.tiles)==4 and w.ready==w.revision
 print("PASS")
finally:
 w.dirty=w.draft=False;w.close()
