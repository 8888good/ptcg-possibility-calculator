"""Single typography, spacing, colour and control hierarchy for the application."""
DARK = '''
QWidget {font-family: "Microsoft JhengHei", "Segoe UI"; font-size: 14px; color: #dfebf8; background: #111b2b;}
QMainWindow, QDialog {background: #111b2b;}
QLabel#title {font-size: 24px; font-weight: bold; color: #ffffff;}
QLabel#sub {color: #9fb3cc;}
QLabel#metrics {background: #1c3049; padding: 10px; border-radius: 8px; font-size: 16px; color: #8ee4db;}
QPushButton {background: #243b56; border: 1px solid #37516c; border-radius: 5px; padding: 8px 13px;}
QPushButton:hover {background: #365571;}
QPushButton:disabled {color: #6a7c90;}
QPushButton#primary {background: #197d79; color: white; border: 0; font-weight: bold;}
QLineEdit, QTextEdit, QSpinBox, QComboBox, QListWidget, QTableWidget {background: #17263a; border: 1px solid #34465e; padding: 5px; selection-background-color: #246965;}
QHeaderView::section {background: #243950; padding: 7px; border: 0; color: #b8cce1;}
QTabBar::tab {padding: 12px 22px; background: #17263a;}
QTabBar::tab:selected {background: #245251; color: #a7f5e6;}
QTabWidget::pane {border: 0;}
QGroupBox {border: 1px solid #34465e; border-radius: 6px; margin-top: 18px; padding-top: 18px;}
QGroupBox::title {subcontrol-origin: margin; padding: 0 6px;}
QWidget#playmat {background: #102f36; border-radius: 12px;}
QFrame#playArea {background: #153a43; border: 1px solid #34747b; border-radius: 9px;}
QFrame#prizeArea {background: #263447; border: 1px solid #66658c; border-radius: 9px;}
QFrame#handArea {background: #1a3047; border: 1px solid #3b6688; border-radius: 9px;}
QFrame#handCard {background: #213f55; border: 1px solid #52778d; border-radius: 7px;}
QLabel#areaTitle {background: transparent; color: #a4e8df; font-size: 15px; font-weight: bold;}
QLabel#emptyArea {background: transparent; color: #6e9b9e;}
QLabel#handTotal {color: #a3f3de; font-size: 19px; font-weight: bold;}
QLabel#deckStack {background: #234d68; border: 2px solid #6a95ad; border-radius: 8px; font-size: 18px; font-weight: bold; padding: 8px;}
QLabel#prizeFaces {background: transparent; color: #b6b0e4; font-size: 17px;}
QFrame#prizeArea QLabel {background: transparent;}
QLabel#cardVersion {background: transparent; color: #99b9cf; font-size: 11px;}
QPushButton#fieldCard {background: #235361; border: 0; padding: 6px; font-size: 13px;}
QPushButton#handCardName {background: transparent; border: 0; font-weight: bold; padding: 1px;}
QPushButton#emptyHand {background: #243e56; border: 1px dashed #60859e; padding: 24px; color: #bfd6e9;}
QFrame#useZone {background: #3b3652; border: 2px dashed #8d7bb2; border-radius: 9px;}
QFrame#useZone QLabel {background: transparent; color: #d5c7ed; font-size: 12px;}
QFrame[dropActive="true"] {border: 2px solid #9ef5ce; background: #285c58;}
'''
DARK+='\nQWidget{font-size:14px;} QLabel#title{font-size:21px;} QLabel#sectionTitle{font-size:15px;font-weight:bold;color:#a7f5e6;}\nQLabel#probability{font-size:26px;font-weight:bold;padding:14px;background:#1c3049;border-radius:8px;}\nQPushButton,QToolButton,QComboBox,QSpinBox,QLineEdit{padding:5px 8px;min-height:24px;}\nQTabBar::tab{padding:7px 10px;} QMenu::item{padding:7px 18px;}\nQTableWidget::item:selected,QListWidget::item:selected,QTreeWidget::item:selected{background:#296e6a;color:white;}\nQTableWidget::item{padding:5px;} QTreeWidget{background:#17263a;border:1px solid #34465e;}\nQToolButton{border:1px solid #37516c;border-radius:4px;text-align:left;} QToolButton:checked{background:#245251;}\nQSplitter::handle{background:#37516c;}\n'
LIGHT=DARK+'QWidget{color:#17263a;background:#f3f6fa;} QTableWidget,QTextEdit,QListWidget,QTreeWidget,QLineEdit,QComboBox,QSpinBox{background:white;color:#17263a;}\nQPushButton,QToolButton,QMenu,QTabBar::tab{background:#e0e8f2;color:#17263a;} QTabBar::tab:selected{background:#b4dad4;}\nQLabel#title,QLabel#sectionTitle{color:#153a43;} QLabel#metrics,QLabel#probability,QHeaderView::section{background:#dce8f1;color:#17263a;}\nQPushButton#primary{background:#197d79;color:white;} QFrame#playArea,QFrame#prizeArea,QFrame#handArea{background:#e7f1f2;}\nQFrame#handCard{background:#d6e9eb;} QFrame#handCard QLabel,QFrame#playArea QLabel,QFrame#prizeArea QLabel,QLabel#areaTitle{color:#17383d;}\n'
