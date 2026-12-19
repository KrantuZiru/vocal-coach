"""Two looks: the Krantu app family look (grey + orange, bevelled, like Binaural Beats and
Krantu Macro) and the first version's dark-blue look ("Old look")."""
from PySide6.QtGui import QColor, QPalette


class _Theme:
    pass


T = _Theme()

KRANTU = dict(
    WINDOW='#3f3f3f', FIELD='#262626', FG='#f2f2f2', DIMC='#b9b9b9', BTN='#4d4d4d', BTN_HOT='#5e5e5e',
    LIGHT='#7a7a7a', SHADOW='#242424', EDGE='#151515', ACC='#ff9a1a', SELECT='#c85a00', ACC2='#ffb04a',
    GRAD=('#9a3600', '#ffa31a'),
    # graphs
    BG='#262626', PANEL='#363636', GRID='#323232', GRID_STRONG='#4a4a4a', ROW_BLACK='#202020',
    GUTTER='#2e2e2e', TEXT='#f2f2f2', DIM='#b9b9b9', TARGET=(180, 184, 252), NOW=(255, 255, 255),
    KEY_WHITE='#eeeeee', KEY_BLACK='#2a2a2a', KEY_EDGE='#151515', KEY_LABEL='#6a6a6a', BRACKET='#9a9a9a',
    CARD_RADIUS=0,
)

OLD = dict(
    WINDOW='#12141a', FIELD='#1f232c', FG='#e5e7eb', DIMC='#9aa3b5', BTN='#262a35', BTN_HOT='#2f3442',
    LIGHT='#323745', SHADOW='#323745', EDGE='#0d0f14', ACC='#2563eb', SELECT='#2563eb', ACC2='#60a5fa',
    GRAD=None,
    BG='#12141a', PANEL='#1b1e27', GRID='#262a35', GRID_STRONG='#3a4050', ROW_BLACK='#171a22',
    GUTTER='#171a21', TEXT='#e5e7eb', DIM='#8b93a7', TARGET=(96, 165, 250), NOW=(255, 255, 255),
    KEY_WHITE='#eef0f3', KEY_BLACK='#23262e', KEY_EDGE='#0d0f14', KEY_LABEL='#5b6170', BRACKET='#64748b',
    CARD_RADIUS=12,
)


def _set(look, segoe):
    for k, v in look.items():
        setattr(T, k, QColor(v) if isinstance(v, str) and v.startswith('#') else v)
    T.hex = look
    T.old = look is OLD
    T.FAMILY = 'Segoe UI' if segoe else 'Microsoft Sans Serif'


_set(KRANTU, False)


def qss():
    h = T.hex
    fam = T.FAMILY
    if T.old:
        return f"""
QWidget {{ color:{h['FG']}; font-family:'{fam}'; font-size:10pt; }}
QMainWindow, QTabWidget::pane, QDialog {{ background:{h['WINDOW']}; }}
QTabWidget::pane {{ border:none; }}
QTabBar::tab {{ background:transparent; color:#8b93a7; padding:10px 22px; font-size:11pt; border:none;
               border-bottom:2px solid transparent; }}
QTabBar::tab:selected {{ color:#f3f4f6; border-bottom:2px solid #60a5fa; }}
QFrame#card {{ background:{h['PANEL']}; border-radius:12px; }}
QWidget#devicebar {{ background:{h['PANEL']}; }}
QLabel#caption {{ color:#8b93a7; font-size:8pt; font-weight:600; }}
QLabel#big {{ font-size:19pt; font-weight:600; }}
QLabel#h2 {{ font-size:14pt; font-weight:600; }}
QLabel#dim {{ color:{h['DIMC']}; }}
QPushButton {{ background:#262a35; border:1px solid #323745; border-radius:7px; padding:6px 14px; }}
QPushButton:hover {{ background:#2f3442; }}
QPushButton:disabled {{ color:#5b6170; }}
QPushButton#primary {{ background:#2563eb; border-color:#2563eb; color:white; font-weight:600; }}
QPushButton#primary:hover {{ background:#3b82f6; }}
QComboBox {{ background:#1f232c; border:1px solid #323745; border-radius:6px; padding:4px 8px; }}
QComboBox QAbstractItemView {{ background:#1f232c; selection-background-color:#2563eb; }}
QProgressBar {{ background:#262a35; border:none; border-radius:6px; text-align:center; height:16px; }}
QProgressBar::chunk {{ background:#60a5fa; border-radius:6px; }}
QSlider::groove:horizontal {{ height:6px; background:#262a35; border-radius:3px; }}
QSlider::sub-page:horizontal {{ background:#60a5fa; border-radius:3px; }}
QSlider::handle:horizontal {{ background:#e5e7eb; width:14px; margin:-5px 0; border-radius:7px; }}
QListWidget, QTreeWidget {{ background:#161920; border:1px solid #262a35; border-radius:8px; }}
QHeaderView::section {{ background:#1b1e27; border:none; padding:5px; color:#9aa3b5; }}
QTextBrowser#guide {{ background:{h['WINDOW']}; border:none; padding:18px 40px; font-size:11pt; }}
QStatusBar {{ background:#0e1015; color:#9aa3b5; }}
QToolTip {{ background:#1f232c; color:#e5e7eb; border:1px solid #323745; padding:6px; }}
"""
    raised = f"border:2px solid; border-color:{h['LIGHT']} {h['SHADOW']} {h['SHADOW']} {h['LIGHT']};"
    sunken = f"border:2px solid; border-color:{h['SHADOW']} {h['LIGHT']} {h['LIGHT']} {h['SHADOW']};"
    return f"""
QWidget {{ color:{h['FG']}; font-family:'{fam}'; font-size:10pt; }}
QMainWindow, QDialog, QTabWidget::pane {{ background:{h['WINDOW']}; }}
QTabWidget::pane {{ border:none; border-top:2px solid {h['SHADOW']}; }}
QTabBar::tab {{ background:{h['BTN']}; color:{h['DIMC']}; padding:7px 18px; margin:6px 2px 0 0; {raised} }}
QTabBar::tab:hover {{ background:{h['BTN_HOT']}; color:{h['FG']}; }}
QTabBar::tab:selected {{ background:{h['WINDOW']}; color:{h['ACC']}; font-weight:bold;
                        border-bottom:2px solid {h['WINDOW']}; }}
QFrame#card {{ background:{h['WINDOW']}; border:2px groove {h['SHADOW']}; }}
QWidget#devicebar {{ background:{h['WINDOW']}; border-bottom:1px solid {h['EDGE']}; }}
QLabel#caption {{ color:{h['ACC']}; font-size:10pt; }}
QLabel#big {{ font-size:17pt; font-weight:bold; }}
QLabel#h2 {{ font-size:13pt; font-weight:bold; }}
QLabel#dim {{ color:{h['DIMC']}; }}
QPushButton {{ background:{h['BTN']}; color:{h['FG']}; padding:5px 14px; {raised} }}
QPushButton:hover {{ background:{h['BTN_HOT']}; }}
QPushButton:pressed {{ {sunken} }}
QPushButton:disabled {{ color:#8a8a8a; background:#474747; }}
QPushButton#primary {{ background:{h['ACC']}; color:#1b1b1b; font-weight:bold;
                      border:2px solid; border-color:#ffc47a {h['SELECT']} {h['SELECT']} #ffc47a; }}
QPushButton#primary:hover {{ background:{h['ACC2']}; }}
QComboBox {{ background:{h['FIELD']}; padding:3px 8px; {sunken} }}
QComboBox QAbstractItemView {{ background:{h['FIELD']}; selection-background-color:{h['SELECT']}; }}
QProgressBar {{ background:{h['FIELD']}; text-align:center; color:{h['FG']}; height:16px; {sunken} }}
QProgressBar::chunk {{ background:{h['ACC']}; }}
QSlider::groove:horizontal {{ height:6px; background:{h['FIELD']}; border:1px solid {h['SHADOW']}; }}
QSlider::sub-page:horizontal {{ background:{h['SELECT']}; }}
QSlider::handle:horizontal {{ background:{h['BTN_HOT']}; width:10px; margin:-6px 0; {raised} }}
QCheckBox::indicator {{ width:14px; height:14px; background:{h['FIELD']}; {sunken} }}
QCheckBox::indicator:checked {{ background:{h['ACC']}; }}
QListWidget, QTreeWidget {{ background:{h['FIELD']}; {sunken} }}
QHeaderView::section {{ background:{h['BTN']}; padding:4px; {raised} }}
QTextBrowser#guide {{ background:{h['FIELD']}; padding:14px 34px; font-size:11pt; {sunken} }}
QStatusBar {{ background:{h['WINDOW']}; color:{h['DIMC']}; border-top:1px solid {h['SHADOW']}; }}
QStatusBar::item {{ border:none; }}
QToolTip {{ background:{h['FIELD']}; color:{h['FG']}; border:1px solid {h['EDGE']}; padding:5px; }}
"""


def palette():
    h = T.hex
    pal = QPalette()
    for role, col in ((QPalette.Window, h['WINDOW']), (QPalette.Base, h['FIELD']), (QPalette.Text, h['FG']),
                      (QPalette.WindowText, h['FG']), (QPalette.Button, h['BTN']),
                      (QPalette.ButtonText, h['FG']), (QPalette.Highlight, h['SELECT']),
                      (QPalette.ToolTipBase, h['FIELD']), (QPalette.ToolTipText, h['FG']),
                      (QPalette.AlternateBase, h['PANEL'])):
        pal.setColor(role, QColor(col))
    return pal


def apply(app, old_look, segoe):
    _set(OLD if old_look else KRANTU, segoe)
    app.setPalette(palette())
    app.setStyleSheet(qss())
    for w in app.allWidgets():
        w.update()
