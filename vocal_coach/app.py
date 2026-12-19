"""Main window and entry point."""
import ctypes
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel, QMainWindow, QProgressBar,
                               QPushButton, QStyleFactory, QTabWidget, QVBoxLayout, QWidget)

from . import theme
from .engine import PitchEngine
from .store import Store
from .theme import T
from .ui_live import LiveTab
from .ui_match import MatchTab
from .ui_misc import guide_html, guide_widget
from .ui_settings import SettingsTab
from .ui_practice import ExercisesTab, SingAlongTab
from .ui_range import RangeTab
from .widgets import font


def make_icon():
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, 256, 256)
    g.setColorAt(0, QColor('#9a3600'))
    g.setColorAt(1, QColor('#ffa31a'))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 40, 40)
    path = QPainterPath()
    pts = [(40, 150), (70, 150), (95, 95), (125, 185), (155, 70), (185, 140), (216, 140)]
    path.moveTo(*pts[0])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    p.setPen(QPen(QColor('#3a1500'), 26, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)
    p.setPen(QPen(QColor('#ffffff'), 16, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)
    p.end()
    return QIcon(pm), pm


def dark_caption(win):
    """Dark Windows title bar, like the other Krantu apps (Windows 10/11; ignored elsewhere)."""
    try:
        hwnd = int(win.winId())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), 4)
    except Exception:
        pass


class TitleBar(QWidget):
    """The orange gradient strip across the top (hidden in the old look)."""

    def __init__(self, title, note, parent=None):
        super().__init__(parent)
        self.title, self.note = title, note
        self.setFixedHeight(44)

    def paintEvent(self, ev):
        p = QPainter(self)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, 0)
        g.setColorAt(0, QColor(T.GRAD[0]))
        g.setColorAt(1, QColor(T.GRAD[1]))
        p.fillRect(self.rect(), g)
        p.setFont(font(19, True))
        r = QRectF(12, 0, w * 0.6, h)
        p.setPen(QColor('#3a1500'))
        p.drawText(r.translated(1, 1), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(QColor('#ffffff'))
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(font(15, True))
        p.setPen(QColor('#1b1b1b'))
        p.drawText(QRectF(0, 0, w - 14, h), Qt.AlignRight | Qt.AlignVCenter, self.note)
        p.setPen(QColor(T.hex['EDGE']))
        p.drawLine(QPointF(0, h - 0.5), QPointF(w, h - 0.5))


class MainWindow(QMainWindow):
    def __init__(self, engine, store):
        super().__init__()
        self.engine, self.store = engine, store
        self.setWindowTitle('Vocal Coach')
        self.resize(1360, 880)
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        self.live = LiveTab(engine, store)
        self.match = MatchTab(engine, store)
        self.ex = ExercisesTab(engine, store)
        self.sing = SingAlongTab(engine, store)
        self.range = RangeTab(engine, store)
        tabs.addTab(self.live, 'Live pitch')
        tabs.addTab(self.match, 'Match a note')
        tabs.addTab(self.ex, 'Exercises')
        tabs.addTab(self.sing, 'Sing along')
        tabs.addTab(self.range, 'My range')
        self.guide = guide_widget()
        tabs.addTab(self.guide, 'Guide')
        self.settings_tab = SettingsTab(engine, store)
        self.settings_tab.look_changed.connect(self._set_look)
        tabs.addTab(self.settings_tab, 'Settings')
        tabs.currentChanged.connect(self._tab_changed)
        self.tabs = tabs

        central = QWidget()
        cv = QVBoxLayout(central)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        self.titlebar = TitleBar('Vocal Coach', 'Use headphones')
        cv.addWidget(self.titlebar)
        cv.addWidget(tabs, 1)
        self.setCentralWidget(central)

        sb = self.statusBar()
        sb.addWidget(QLabel('  Mic level'))
        self.meter = QProgressBar()
        self.meter.setRange(-70, 0)
        self.meter.setTextVisible(False)
        self.meter.setFixedSize(160, 12)
        sb.addWidget(self.meter)
        self.status = QLabel('')
        sb.addWidget(self.status, 1)
        engine.level.connect(lambda db: self.meter.setValue(int(max(-70, min(0, db)))))
        engine.status.connect(self.status.setText)
        self.titlebar.setVisible(not T.old)

        self.save_timer = QTimer(self)
        self.save_timer.timeout.connect(lambda: store.dirty and store.save())
        self.save_timer.start(15000)

    def _set_look(self):
        s = self.store.settings
        theme.apply(QApplication.instance(), s['old_look'], s['segoe_font'])
        self.titlebar.setVisible(not T.old)
        self.guide.setHtml(guide_html())

    def showEvent(self, ev):
        super().showEvent(ev)
        dark_caption(self)

    def _tab_changed(self, i):
        w = self.tabs.widget(i)
        if w is self.ex:
            self.ex.suggest_root()
        if w is self.match:
            self.match.refresh_range()
        else:
            self.match.stop()
        # pause practice playback that belongs to a tab you just left
        owner = self.engine.player.owner
        if owner is not None and self.engine.player.playing:
            if (owner is self.ex.view and w is not self.ex) or (owner is self.sing.view and w is not self.sing):
                self.engine.player.pause()

    def closeEvent(self, ev):
        self.engine.stop()
        self.store.save()
        super().closeEvent(ev)


def setup_app(store):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle(QStyleFactory.create('Fusion'))
    theme.apply(app, bool(store.settings.get('old_look')), bool(store.settings.get('segoe_font')))
    icon, _ = make_icon()
    app.setWindowIcon(icon)
    return app, icon


def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Krantu.VocalCoach')
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    QApplication(sys.argv)
    store = Store()
    app, icon = setup_app(store)
    engine = PitchEngine(store)
    win = MainWindow(engine, store)
    win.setWindowIcon(icon)
    win.show()
    engine.start()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
