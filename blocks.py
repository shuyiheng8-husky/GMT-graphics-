"""Interlocking module stack. A drag is a local preview until the mouse is released."""
from functools import partial

from PyQt5.QtCore import Qt, QPoint, QRectF, QEvent, QTimer
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QToolTip, QVBoxLayout, QWidget)
import studio as st

PITCH, TAB, TOP = 48, 8, 9
POPULAR = "basemap coast grdimage grdcontour plot meca text colorbar makecpt grdview coupe project grdtrack surface".split()


def shade(m):
    if m in {'colorbar', 'makecpt', 'grd2cpt'}:
        return '#b65a18'
    if m in {'meca', 'coupe', 'segy', 'segyz', 'sac', 'polar', 'segy2grd'}:
        return '#9d4679'
    if m in {'grdcontour','contour'}:
        return '#117193'
    if m in {'grdimage', 'grdview'} or m in st.GRIDS:
        return '#078078'
    if m in {'begin','end','figure','subplot','inset','gmtset','clear'}:
        return '#52657e'
    return '#326aba' if m in st.PLOTS else '#7253aa'


def shape(w, h):
    """Both edges use one connector profile so any two pieces fit."""
    p = QPainterPath()
    p.moveTo(7, 0)
    p.lineTo(20, 0)
    p.cubicTo(24, 0, 24, TAB, 29, TAB)
    p.lineTo(44, TAB)
    p.cubicTo(49, TAB, 49, 0, 53, 0)
    p.lineTo(w-7, 0)
    p.quadTo(w, 0, w, 7)
    p.lineTo(w, h-7)
    p.quadTo(w, h, w-7, h)
    p.lineTo(53, h)
    p.cubicTo(49, h, 49, h+TAB, 44, h+TAB)
    p.lineTo(29, h+TAB)
    p.cubicTo(24, h+TAB, 24, h, 20, h)
    p.lineTo(7, h)
    p.quadTo(0, h, 0, h-7)
    p.lineTo(0, 7)
    p.quadTo(0, 0, 7, 0)
    p.closeSubpath()
    return p


def draw_piece(p, width, m, index, chosen=False, enabled=True, hover=False):
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(2, 2)
    small = index is None
    h, w = (32 if small else PITCH), width-4
    path = shape(w, h)
    c = QColor(shade(m) if enabled else '#768597')
    if hover:
        c = c.lighter(109)
    p.fillPath(path.translated(0, 1.3), c.darker(140))
    p.setBrush(c)
    p.setPen(QPen(c.darker(125), 1))
    p.drawPath(path)
    if chosen:
        p.setClipPath(path)
        p.setPen(QPen(QColor('#ffda71'), 5))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setClipping(False)
    f = p.font()
    def write(x, y, length, height, txt, size, bold=False, color='#ffffff', align=Qt.AlignLeft):
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        text = p.fontMetrics().elidedText(txt, Qt.ElideRight, max(5, int(length)))
        p.drawText(QRectF(x, y, length, height), Qt.AlignVCenter | align, text)
    if small:
        write(9, 3, w-17, h-3, st.LABELS[m], 13, True, align=Qt.AlignHCenter)
        return
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 176))
    for x in (11, 16):
        for y in (18, 23, 28):
            p.drawEllipse(x, y, 2, 2)
    p.setBrush(QColor(0, 0, 0, 38))
    p.drawRoundedRect(QRectF(25, 14, 26, 23), 6, 6)
    write(25, 14, 26, 23, f'{index+1:02d}', 12, True, align=Qt.AlignCenter)
    write(60, 4, w-96, 22, st.LABELS[m], 15, True)
    write(60, 25, w-88, 18, m if enabled else m+'   ·   已停用', 12, color='#f2f8ff')
    p.setBrush(QColor(255, 255, 255, 215))
    p.setPen(Qt.NoPen)
    for x in (w-24, w-18, w-12):
        p.drawEllipse(x, 23, 3, 3)


class Piece(QPushButton):
    def __init__(self, panel, parent, m, index=None, step=None):
        super().__init__(parent)
        self.panel, self.module, self.index, self.step = panel, m, index, step
        self.chosen = self.lifted = False
        self.slot = index
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.TabFocus)
        if index is None:
            self.setStyleSheet("QPushButton{border:none;padding:0;min-height:45px;max-height:45px}")
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName(('添加 ' if index is None else str(index+1)+' ')+st.LABELS[m]+' '+m)
        self.setToolTip(st.LABELS[m]+'   '+m+'\n'+st.sem.module_help(m)['brief']+'\n'+
            ('拖到右边的接缝处，或单击添加到末尾。' if index is None else '拖动调整顺序，单击修改参数，右击打开菜单。'))
        if index is None:
            self.setFixedHeight(32+TAB+5)
            self.clicked.connect(lambda: panel.main.add(m))
        else:
            self.clicked.connect(partial(panel.main.select, index))
            self.setContextMenuPolicy(Qt.CustomContextMenu)
            self.customContextMenuRequested.connect(partial(panel.main.blockmenu, index, self))

    def mousePressEvent(self, e):
        if e.button()==Qt.LeftButton:
            if self.index is not None and e.pos().x() > self.width()-34:
                self.customContextMenuRequested.emit(e.pos())
                return
            self.panel.arm(self, e.globalPos())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        # Keep Qt's implicit mouse grab and suppress button repeat while lifted.
        if not self.panel.dragging:
            super().mouseMoveEvent(e)

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()

    def paintEvent(self, event):
        if self.lifted:
            return
        p = QPainter(self)
        if not self.isEnabled():
            p.setOpacity(.56)
        draw_piece(p, self.width(), self.module, self.slot, self.chosen or (self.index is None and self.hasFocus()),
                   not self.step or self.step['enabled'], self.underMouse())
        p.end()


class Board(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.tiles = []
        self.gap = self.origin = None
        self.setMinimumWidth(155)
        self.setAccessibleName('积木执行区，自上向下依次执行')

    def rebuild(self):
        for b in self.tiles:
            b.hide()
            b.deleteLater()
        doc = self.panel.main.doc
        self.tiles = []
        for i, step in enumerate(doc['steps']):
            b = Piece(self.panel, self, step['module'], i, step)
            b.chosen = doc['selected']==i
            self.tiles.append(b)
            b.show()
        for b in reversed(self.tiles):
            b.raise_()
        self.arrange()

    def arrange(self, gap=None, origin=None):
        self.gap = gap
        self.origin = origin
        j = 0
        for i, b in enumerate(self.tiles):
            b.lifted = i==origin
            if not b.lifted:
                if gap==j:
                    j += 1
                b.slot = j
                b.setGeometry(9, TOP+j*PITCH, self.width()-18, PITCH+TAB+5)
                j += 1
            b.update()
        n = len(self.tiles)+(gap is not None and origin is None)
        self.setMinimumHeight(n*PITCH+TOP+TAB+13)
        self.update()

    def resizeEvent(self, e):
        self.arrange(self.gap, getattr(self, 'origin', None))

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#eff4f8'))
        p.setPen(QColor('#cddbe6'))
        for x in range(7,self.width(),13):
            for y in range(6+(e.rect().top()//13)*13,e.rect().bottom()+1,13):
                p.drawPoint(x,y)
        if self.gap is not None:
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(11, TOP+2+self.gap*PITCH)
            p.setPen(QPen(QColor('#038879'), 2, Qt.DashLine))
            p.setBrush(QColor('#c1eee1'))
            p.drawPath(shape(self.width()-22, PITCH))
        elif not self.tiles:
            p.setPen(QColor('#386679'))
            p.drawText(self.rect(), Qt.AlignCenter, '从左侧拖入第一块积木\n也可以单击添加')
        p.end()


def scroll_area(parent):
    view = QScrollArea()
    view.setWidgetResizable(True)
    view.setFrameShape(QFrame.NoFrame)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    parent.addWidget(view, 1)
    return view


class Assembly(QWidget):
    """Library and program share pointer capture. No project writes during a drag."""
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.source = self.target = None
        self.dragging = False
        self.ghost = QLabel(main)
        self.ghost.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.ghost.setStyleSheet('background:transparent')
        self.ghost.hide()
        self.scroller = QTimer(self)
        self.scroller.setInterval(36)
        self.scroller.timeout.connect(self.auto_scroll)
        self.setMinimumHeight(167)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        l = QVBoxLayout()
        outer.addLayout(l, 1)
        l.setSpacing(4)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText('搜索积木')
        self.query.setAccessibleName('按中文或 GMT 名称查找积木')
        self.query.setMinimumWidth(103)
        self.query.setFixedHeight(32)
        l.setContentsMargins(8,1,4,3)
        l.addWidget(self.query)
        self.library = scroll_area(l)
        self.library.setMinimumWidth(108)
        pool = QWidget()
        pool.setObjectName('surface')
        col = QVBoxLayout(pool)
        col.setContentsMargins(0,0,3,0)
        col.setSpacing(2)
        self.parts = {}
        for m in dict.fromkeys(POPULAR+sorted(st.MODULES)):
            b = Piece(self, pool, m)
            col.addWidget(b)
            self.parts[m] = b
        self.none = QLabel('没有匹配的积木')
        self.none.setObjectName('sub')
        col.addWidget(self.none)
        col.addStretch()
        self.library.setWidget(pool)
        self.query.textChanged.connect(self.filter)
        self.query.returnPressed.connect(self.add_first)
        self.filter('')
        right = QVBoxLayout()
        right.setContentsMargins(0,0,0,0)
        right.setSpacing(3)
        outer.addLayout(right, 2)
        self.heading = QLabel()
        self.heading.setObjectName('sub')
        self.heading.setFixedHeight(33)
        self.heading.setContentsMargins(9,0,0,0)
        right.addWidget(self.heading)
        self.view = scroll_area(right)
        self.board = Board(self)
        self.view.setWidget(self.board)
        self.hint()

    def filter(self, text):
        q = text.strip().lower()
        self.matches = []
        for m,b in self.parts.items():
            show = q in (m+' '+st.LABELS[m]+' '+st.sem.module_help(m)['brief']).lower()
            b.setVisible(show)
            if show:
                self.matches.append(m)
        self.none.setVisible(not self.matches)
        self.library.verticalScrollBar().setValue(0)

    def add_first(self):
        if self.matches:
            q = self.query.text().strip().lower()
            self.main.add(next((m for m in self.matches if q in (m,st.LABELS[m].lower())),self.matches[0]))

    def hint(self, text=None):
        self.heading.setText(text or '从上到下执行   ·   拖动积木拼接')

    def rebuild(self):
        self.cancel()
        self.board.rebuild()
        return self.board.tiles

    def arm(self, b, pos):
        self.cancel()
        self.source, self.anchor = b, pos
        self.grip = b.mapFromGlobal(pos)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, e):
        if not self.source:
            return False
        t = e.type()
        if t==QEvent.KeyPress and e.key()==Qt.Key_Escape:
            self.cancel()
            return True
        if t==QEvent.ApplicationDeactivate or (t==QEvent.WindowDeactivate and obj is self.main):
            self.cancel()
        elif t==QEvent.MouseMove:
            if not self.dragging and (e.globalPos()-self.anchor).manhattanLength()>=QApplication.startDragDistance():
                self.begin()
            if self.dragging:
                self.track(e.globalPos())
                return True
        elif t==QEvent.MouseButtonRelease and e.button()==Qt.LeftButton:
            if self.dragging:
                self.track(e.globalPos())
                self.drop()
                return True
            self.disarm()
        return False

    def begin(self):
        self.dragging = True
        self.source.setDown(False)
        QToolTip.hideText()
        self.main.tips.dismiss()
        QApplication.setOverrideCursor(Qt.ClosedHandCursor)
        self.scroller.start()

    def track(self, pos):
        self.last = pos
        local = self.view.viewport().mapFromGlobal(pos)
        inside = self.view.viewport().rect().adjusted(-4,-6,4,6).contains(local)
        source = self.source
        old = source.index
        n = len(self.board.tiles) - (old is not None)
        if inside:
            y = self.board.mapFromGlobal(pos).y()-TOP
            if old is not None:
                y += PITCH//2-min(self.grip.y(),PITCH-1)
            slot = max(0,min(n,y//PITCH))
            if old is None:
                slot = max(0,min(n,(y+PITCH//2)//PITCH))
            self.hint('松开插入第 %d 位' % (slot+1) if old is None else '松开移到第 %d 位' % (slot+1))
        else:
            slot = None
            self.hint('拖到拼接区，松开其他位置取消')
        if self.board.gap!=slot or self.board.origin!=old:
            self.board.arrange(slot, old)
        self.target = slot
        width = self.board.width()-18
        key = (width,slot)
        if getattr(self,'ghost_key',None)!=key:
            self.ghost_key = key
            pm=QPixmap(width,PITCH+TAB+5)
            pm.fill(Qt.transparent)
            p=QPainter(pm)
            p.setOpacity(.87)
            draw_piece(p,width,source.module,slot if slot is not None else (old or 0),True,
                       not source.step or source.step['enabled'])
            p.end()
            self.ghost.setPixmap(pm)
            self.ghost.resize(pm.size())
        delta = self.grip if old is not None else QPoint(min(width//2,self.grip.x()),PITCH//2)
        at = self.main.mapFromGlobal(pos)-delta
        if slot is not None:
            # Snap vertically while staying slightly offset from the outline.
            at.setY(self.board.mapTo(self.main,QPoint(0,TOP+slot*PITCH)).y())
            left=self.board.mapTo(self.main,QPoint(9,0)).x()
            at.setX(max(left-48,min(at.x(),left+24)))
        self.ghost.move(at+QPoint(10,0))
        self.ghost.raise_()
        self.ghost.show()

    def auto_scroll(self):
        pt = self.view.viewport().mapFromGlobal(self.last)
        rect = self.view.viewport().rect()
        if rect.contains(pt):
            dy = -10 if pt.y()<21 else 10 if pt.y()>rect.height()-21 else 0
            if dy:
                bar = self.view.verticalScrollBar()
                old = bar.value()
                bar.setValue(old+dy)
                if old!=bar.value():
                    self.track(self.last)

    def disarm(self):
        QApplication.instance().removeEventFilter(self)
        self.source = None

    def cancel(self):
        if self.source:
            self.source.setDown(False)
            self.disarm()
        if self.dragging:
            self.dragging = False
            self.scroller.stop()
            self.ghost.hide()
            self.ghost_key = None
            self.target = None
            QApplication.restoreOverrideCursor()
            self.board.arrange()
            self.hint()

    def drop(self):
        m, old, target = self.source.module, self.source.index, self.target
        self.cancel()
        if target is None or self.main.draft:
            return
        if old is None:
            self.main.insert_piece(m, target)
        elif old!=target:
            self.main.relocate(old, target)
        else:
            self.main.select(old)
