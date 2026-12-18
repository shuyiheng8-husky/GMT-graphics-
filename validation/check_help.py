"""Replay context menu events on labels and inputs of every advanced option."""
import sys,json,time,pathlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop_app import Studio, QApplication, QLabel, Qt, st, STYLE
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtCore import QPoint
app=QApplication([]);app.setStyle("Fusion");app.setStyleSheet(STYLE)
w=Studio(st.ROOT/'work'/'verify-help');w.auto.setChecked(False);w.resize(1360,900);w.show();app.processEvents()
rows=[];errors=[]
try:
 for m in st.MODULES:
  w.doc=st.new('参数帮助',st.step(m));w.extra=True;w.build();app.processEvents()
  for k,f in w.fields.items():
   labs=f.findChildren(QLabel)
   name=next(l for l in labs if l.objectName()!='flag')
   hit=0
   for target in (name,f.editor or f.check,next(x for x in labs if x.objectName()=='flag')):
    w.help.clear()
    app.sendEvent(target,QContextMenuEvent(QContextMenuEvent.Mouse,QPoint(2,2)))
    t=w.help.toPlainText()
    if k in t and m in t and "作用与影响" in t and "怎么填" in t and not any(x in t for x in ['尚未逐条核对','目前没有这个参数的说明','上位核验']):hit+=1
    else:errors.append([m,k,type(target).__name__,t[:130]])
   rows.append([m,k,hit])
 print(len(rows),sum(r[-1] for r in rows),len(errors),errors[:2],flush=True)
finally:
 st.save_json(st.ROOT/'work'/'verify-help'/'rightclick.json',dict(platform=sys.platform,modules=len(set(x[0] for x in rows)),parameters=len(rows),targets=['参数名','输入框或开关','选项字母'],hits=sum(x[2] for x in rows),rows=rows,errors=errors))
 w.dirty=False;w.close()
assert len(rows)==2609 and not errors
