"""Responsive desktop shell and controls around the existing application."""
import json
from dataclasses import replace
from PySide6.QtCore import Qt,QObject,QEvent
from PySide6.QtGui import QAction,QActionGroup
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QBoxLayout,QScrollArea,QSplitter,QSizePolicy,QToolBar,
    QComboBox,QCheckBox,QLabel,QPushButton,QDialog,QTextEdit,QDialogButtonBox,QTableWidget,QTableWidgetItem,
    QHeaderView,QMessageBox,QMenu,QToolButton)
from . import compact_presentation as present
from .display_formatters import percent,resource_text,error_text

DARK='''QWidget{font-family:"Microsoft JhengHei";font-size:14px;color:#dfebf8;background:#111b2b;}
QPushButton,QToolButton,QComboBox,QSpinBox,QLineEdit{padding:5px 8px;min-height:24px;}
QTabBar::tab{padding:7px 10px;} QMenu::item{padding:7px 18px;} QTableWidget,QTextEdit,QListWidget{background:#17263a;}
QToolBar{spacing:8px;} QSplitter::handle{background:#37516c;} QHeaderView::section{padding:7px;background:#243b56;}
QLabel#title{font-size:21px;font-weight:bold;} QLabel#metrics{padding:6px;background:#1c3049;}
QToolButton:checked,QPushButton#primary{background:#197d79;color:white;}'''
DARK+='''QFrame#playArea,QFrame#prizeArea,QFrame#handArea{border:1px solid #52778d;border-radius:6px;}
QFrame#useZone{border:2px dashed #8d7bb2;border-radius:6px;background:#3b3652;} QFrame#useZone QLabel{color:#dfebf8;background:transparent;}'''
LIGHT=DARK+'''QWidget{color:#17263a;background:#f3f6fa;} QTableWidget,QTextEdit,QListWidget,QLineEdit,QComboBox,QSpinBox{background:white;color:#17263a;}
QPushButton,QToolButton,QMenu,QTabBar::tab{background:#e0e8f2;color:#17263a;} QTabBar::tab:selected{background:#b4dad4;}
QLabel#metrics,QHeaderView::section{background:#dce8f1;color:#17263a;}'''

class RateItem(QTableWidgetItem):
    def __lt__(self,other):
        left=self.data(Qt.ItemDataRole.UserRole);right=other.data(Qt.ItemDataRole.UserRole)
        return left<right if isinstance(left,(int,float)) and isinstance(right,(int,float)) else self.text()<other.text()

def scroll(widget):
    area=QScrollArea();area.setWidgetResizable(True);area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);area.setWidget(widget)
    widget.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);return area


class DesktopLayout(QObject):
    def __init__(self,w):
        super().__init__(w);self.w=w;self.detailed=False;self.more=False;self.show_images=True;self.charts=False
        self.saved_help=w.tabs.widget(3);w.tabs.removeTab(3)
        for index,title in enumerate(('牌組管理','牌局狀態','機率分析')):w.tabs.setTabText(index,title)
        self.strategy_page=QWidget();layout=QVBoxLayout(self.strategy_page)
        self.strategy_table=QTableWidget(0,4);self.strategy_table.setHorizontalHeaderLabels(['策略','指定目標達成','各條件累積','各條件可用'])
        self.strategy_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.strategy_table.setWordWrap(True);self.strategy_table.setSortingEnabled(True)
        self.strategy_table.setMinimumHeight(150);layout.addWidget(self.strategy_table,1)
        self.strategy_steps=QTextEdit();self.strategy_steps.setReadOnly(True);layout.addWidget(self.strategy_steps,2)
        self.more_button=QPushButton('顯示更多策略');self.more_button.setCheckable(True);self.more_button.toggled.connect(self.set_more);layout.addWidget(self.more_button)
        w.tabs.addTab(self.strategy_page,'推薦策略')
        self.restructure_analysis();self.menus();self.simplify_toolbars();self.set_theme(False)
        w.installEventFilter(self);self.adapt();self.refresh_labels()
        w.analysis_settings_toggle.setChecked(False)
        w.tabs.setCurrentIndex(w.deck_tab)

    def restructure_analysis(self):
        w=self.w;old=w.analysis_content.layout();left=old.takeAt(0).layout();right=old.takeAt(0).layout()
        self.left=QWidget();self.left.setLayout(left);self.right=QWidget();self.right.setLayout(right)
        self.splitter=QSplitter();self.splitter.setChildrenCollapsible(False)
        self.left_scroll=scroll(self.left);self.right_scroll=scroll(self.right)
        self.splitter.addWidget(self.left_scroll);self.splitter.addWidget(self.right_scroll);old.addWidget(self.splitter)
        self.left_scroll.setMinimumSize(0,100);self.right_scroll.setMinimumSize(0,240)
        w.available.setMinimumHeight(100);w.available.setMaximumHeight(190);w.target_list.setMinimumHeight(120)
        for form in (w.goal_form,):form.setRowWrapPolicy(form.RowWrapPolicy.WrapLongRows)
        # The result keeps its own scroll; controls use one scrollable settings region.
        w.result_tabs.setMinimumSize(0,280)
        self.analysis_controls=QWidget();settings=QVBoxLayout(self.analysis_controls);settings.setContentsMargins(0,0,0,0)
        while right.count() and right.itemAt(0).widget() is not w.result_tabs:
            item=right.takeAt(0)
            if item.widget():settings.addWidget(item.widget())
            elif item.layout():settings.addLayout(item.layout())
        self.config_button=QPushButton('設定關鍵卡／分析選項');self.config_button.setCheckable(True);self.config_button.setChecked(True)
        self.config_button.toggled.connect(self.configure)
        right.insertWidget(0,self.config_button);right.insertWidget(1,self.analysis_controls)
        self.period=QComboBox();self.period.addItem('本回合','current_turn');self.period.addItem('下回合開始（抽牌前）','next_turn_start')
        self.period.addItem('下回合','next_turn_end');self.period.addItem('截至下回合','cumulative')
        self.period.currentIndexChanged.connect(self.render)
        self.zero=QCheckBox('顯示零機率項目');self.zero.toggled.connect(self.render)
        self.precision=QComboBox();self.precision.addItem('小數1位',1);self.precision.addItem('小數2位',2);self.precision.currentIndexChanged.connect(self.render)
        controls=QWidget();row=QVBoxLayout(controls);row.setContentsMargins(0,0,0,0)
        top=QHBoxLayout();top.addWidget(self.period,1);top.addWidget(self.precision);row.addLayout(top);row.addWidget(self.zero)
        right.insertWidget(right.indexOf(w.result_tabs),controls)
        self.warning=QLabel();self.warning.setWordWrap(True);self.warning.setTextFormat(Qt.TextFormat.PlainText)
        right.insertWidget(right.indexOf(w.result_tabs),self.warning)
        self.notes_button=QPushButton('展開分析說明');self.notes_button.setCheckable(True)
        self.notes=QTextEdit();self.notes.setReadOnly(True);self.notes.setMaximumHeight(180);self.notes.hide()
        self.notes_button.toggled.connect(self.notes.setVisible);right.addWidget(self.notes_button);right.addWidget(self.notes)
        self.combined_more=QPushButton('顯示更多搭配');self.combined_more.clicked.connect(self.more_button.toggle)
        right.insertWidget(right.indexOf(w.result_tabs)+1,self.combined_more);self.combined_more.hide()
        w.result_tabs.currentChanged.connect(lambda index:self.combined_more.setVisible(index==1))
        w.cancel.hide();w.status.setWordWrap(True)
        for edit in (w.results,w.combined_view,w.order_view,w.paths_view,self.strategy_steps):edit.setMinimumWidth(0)
        self.details_mode(False)

    def action(self,menu,title,callback,shortcut=None,check=False):
        action=QAction(title,self.w);action.setCheckable(check)
        action.triggered.connect(callback)
        if shortcut:action.setShortcut(shortcut)
        menu.addAction(action);return action

    def menus(self):
        w=self.w;bar=w.menuBar();file=bar.addMenu('檔案');imports=file.addMenu('匯入')
        self.action(file,'新增牌組',self.new_deck)
        self.action(imports,'從官方訓練家網站匯入',lambda:self.go_import())
        self.action(imports,'貼上文字或牌組代碼',w.paste_data)
        self.action(imports,'JSON／CSV／文字檔',w.open_file,'Ctrl+O')
        exports=file.addMenu('匯出');self.action(exports,'牌組CSV',w.export_deck);self.action(exports,'牌局JSON／另存新檔',w.export_state)
        self.action(exports,'完整分析JSON',w.export_report)
        self.action(file,'儲存牌局',w.save_session,'Ctrl+S');self.action(file,'載入牌局',w.load_session)
        self.action(file,'結束程式',w.close,'Ctrl+Q')
        edit=bar.addMenu('編輯');self.action(edit,'復原',w.undo,'Ctrl+Z');self.action(edit,'重做',w.redo,'Ctrl+Y')
        self.action(edit,'清空目前牌局',self.clear_game);self.action(edit,'重置分析條件',self.reset_targets)
        self.action(edit,'編輯牌組',lambda:w.tabs.setCurrentIndex(w.deck_tab))
        analysis=bar.addMenu('分析');self.action(analysis,'開始／重新分析',w.start_analysis,'F5')
        for title,horizon in [('本回合分析','current_turn'),('下回合分析','next_turn_end'),('兩回合累積分析','cumulative')]:
            self.action(analysis,title,lambda _,h=horizon:self.set_deadline(h))
        self.action(analysis,'比較策略',lambda:w.tabs.setCurrentIndex(3));self.action(analysis,'進階分析設定',self.settings)
        view=bar.addMenu('檢視');self.action(view,'簡潔模式',lambda:self.details_mode(False));self.action(view,'詳細模式',lambda:self.details_mode(True))
        self.action(view,'顯示卡牌圖片',self.images,check=True).setChecked(True)
        self.action(view,'顯示機率圖表',self.set_charts,check=True)
        self.action(view,'顯示詳細取得途徑',self.set_routes,check=True)
        self.zero_action=self.action(view,'顯示零機率項目',self.zero.setChecked,check=True)
        self.zero.toggled.connect(self.zero_action.setChecked)
        self.action(view,'展開分析說明',self.notes_button.setChecked,check=True)
        self.action(view,'深色模式',lambda:self.set_theme(False));self.action(view,'淺色模式',lambda:self.set_theme(True))
        tools=bar.addMenu('工具');self.action(tools,'卡牌資料與辨識結果',w.show_support_report)
        self.action(tools,'檢查牌組合法性',w.check_deck);self.action(tools,'模擬參數設定',self.settings)
        self.action(tools,'原始資料／除錯視窗',self.debug)
        help_menu=bar.addMenu('說明');self.action(help_menu,'使用說明與支援範圍',self.help)
        toolbar=QToolBar('快捷操作',w);toolbar.setMovable(False);w.addToolBar(toolbar)
        menu=QMenu(toolbar)
        for source in imports.actions():menu.addAction(source)
        drop=QToolButton();drop.setText('匯入牌組');drop.setMenu(menu);drop.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup);toolbar.addWidget(drop)
        toolbar.addAction('開始／重新分析',w.start_analysis);toolbar.addAction('復原',w.undo)
        self.cancel_action=toolbar.addAction('取消分析',w.cancel_analysis);self.cancel_action.setEnabled(w.busy)
        self.toolbar=toolbar

    def simplify_toolbars(self):
        w=self.w
        hidden={'開啟牌組／牌局檔','貼上牌組資料','匯出牌組 CSV','復原','重做','儲存牌局','載入牌局','匯出牌局','匯出分析報告 JSON'}
        for button in w.findChildren(QPushButton):
            if button.text() in hidden:button.hide()
        w.battle_deck_name.setMaximumWidth(260);w.ko_button.setText('昏厥條件');w.ko_button.setMaximumWidth(210)
        # Known wide practice rows wrap through a vertical panel in a scroll.
        for page in (w.deck_page,w.battle_page):
            index=w.tabs.indexOf(page);title=w.tabs.tabText(index)
            w.tabs.removeTab(index);w.tabs.insertTab(index,scroll(page),title)
        w.table.setHorizontalScrollMode(w.table.ScrollMode.ScrollPerPixel)
        w.table.setWordWrap(True)
        region=QToolButton();region.setText('顯示／收合區域');region.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        region_menu=QMenu(region);region.setMenu(region_menu)
        areas=[(name,w.battlefield_view.frames[key]) for key,name in [('active','戰鬥場'),('stadium','競技場'),*[(f'bench{i}',f'備戰 {i}') for i in range(1,6)]]]
        areas += [(frame.objectName()=='handArea' and '手牌' or '獎賞卡',frame) for frame in w.battlefield_view.findChildren(QWidget) if frame.objectName() in {'handArea','prizeArea'}]
        for name,frame in areas:
            action=region_menu.addAction(name);action.setCheckable(True);action.setChecked(True);action.toggled.connect(frame.setVisible)
        w.battle_page.layout().insertWidget(1,region)
        self.wrap_rows=[]
        outer=w.battlefield_view.layout()
        for index,title in ((0,'手牌／獎賞'),(1,'回合與抽牌')):
            row=outer.itemAt(index).layout();drop=QToolButton();drop.setText(title)
            menu=QMenu(drop);drop.setMenu(menu);drop.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            for i in range(row.count()):
                b=row.itemAt(i).widget()
                if isinstance(b,QPushButton) and b is not w.battlefield_view.unassigned:
                    menu.addAction(b.text(),b.click);b.hide()
            row.addWidget(drop)
        w.battlefield_view.opening_label.setWordWrap(True)
        board_scroll=next((a for a in w.battlefield_view.findChildren(QScrollArea) if a.widget() and a.widget().objectName()=='playmat'),None)
        if board_scroll:
            mat=board_scroll.takeWidget();outer=w.battlefield_view.layout();idx=outer.indexOf(board_scroll)
            outer.removeWidget(board_scroll);board_scroll.hide();board_scroll.deleteLater();outer.insertWidget(idx,mat,1)
            grid=mat.layout()
            bench=grid.itemAtPosition(1,1).layout()
            self.wrap_rows.append(bench)
        self.adapt()

    def eventFilter(self,obj,event):
        if obj is self.w and event.type()==QEvent.Type.Resize:self.adapt()
        return super().eventFilter(obj,event)

    def adapt(self):
        narrow=self.w.width()<1150
        direction=Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal
        if self.splitter.orientation()!=direction:
            self.splitter.setOrientation(direction);self.splitter.setSizes([250,500] if narrow else [330,800])
        for row in getattr(self,'wrap_rows',[]):row.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)

    def configure(self,shown):
        self.left_scroll.setVisible(shown);self.analysis_controls.setVisible(shown)
        self.config_button.setText('收合條件設定' if shown else '設定關鍵卡／分析選項')

    def analysis_ready(self):
        if not self.detailed:self.config_button.setChecked(False)
        self.render()

    def details_mode(self,value):
        self.detailed=value
        for i in (2,4,5,6):self.w.result_tabs.setTabVisible(i,value)
        self.w.result_tabs.setTabVisible(3,False)  # raw data only lives in explicit debug dialog
        self.render()

    def render(self,*_):
        w=self.w;report=w.report
        self.cancel_action.setEnabled(w.busy) if hasattr(self,'cancel_action') else None
        if not report:return
        result=report['result']
        if not result.get('typed_analysis'):return
        options=dict(horizon=self.period.currentData(),detailed=self.detailed,show_zero=self.zero.isChecked(),precision=self.precision.currentData(),show_routes=getattr(self,'routes',False),charts=self.charts)
        w.results.setHtml(present.summary(result,**options))
        names={cid:c.name for cid,c in w.state.deck.cards.items()}
        w.combined_view.setHtml(present.useful_cards(result,names,self.more))
        steps=present.steps(result,names,self.more);w.paths_view.setPlainText(steps);self.strategy_steps.setPlainText(steps)
        reasons=present.notes(result);self.warning.setText('分析不完整：'+reasons[0] if reasons else '模擬估計；對手干擾依所選情境，不代表比賽勝率。')
        explanation=w.analysis_rules_view.toPlainText().replace('對手情境：none','對手情境：不加入對手干擾').replace('對手情境：supporter_locked_next','對手情境：下回合支援者受到限制')
        self.notes.setPlainText(explanation);w.analysis_rules_view.setPlainText(explanation);w.details_view.clear()
        entries=present.ordered(result);entries=entries if self.more else entries[:3]
        w.order_view.setPlainText('\n\n'.join(
            f"{item.get('title','策略')}\n指定目標達成：{percent(item.get('goal_probability'),self.precision.currentData())}\n預期資源消耗：{resource_text(item.get('resource_cost',{}))}"
            for item in entries))
        self.strategy_table.setSortingEnabled(False);self.strategy_table.setRowCount(len(entries))
        for row,item in enumerate(entries):
            targets=item.get('targets',[])
            # Per-card period rates remain separate; do not sum/multiply them.
            def rates(h,key):return '／'.join(percent(t.get('deadlines',{}).get(h,{}).get(key),self.precision.currentData()) for t in targets)
            values=[item.get('title','策略'),percent(item.get('goal_probability'),self.precision.currentData()),rates('cumulative','goal_success'),rates(self.period.currentData(),'legally_usable')]
            for col,value in enumerate(values):
                cell=RateItem(value);cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col==1:cell.setData(Qt.ItemDataRole.UserRole,item.get('goal_probability') if item.get('goal_probability') is not None else -1)
                cell.setToolTip(resource_text(item.get('resource_cost',{})) if col==0 else '多個條件的個別機率依順序並列，並非合計。')
                self.strategy_table.setItem(row,col,cell)
        self.strategy_table.resizeRowsToContents();self.strategy_table.setSortingEnabled(True)
        for i in (2,4,5,6):w.result_tabs.setTabVisible(i,self.detailed)
        w.result_tabs.setTabVisible(3,False)

    def refresh_labels(self):
        w=self.w
        for row,cid in enumerate(w.ids):
            if row<w.available.count():w.available.item(row).setText(w.state.deck.cards[cid].name)
            if w.table.item(row,0):w.table.item(row,0).setText(w.state.deck.cards[cid].name)
        for button in (w.ko_button,w.analysis_ko_button):
            button.setToolTip(button.text());button.setText('上回合己方昏厥：'+('是' if button.isChecked() else '否'))

    def set_more(self,value):
        self.more=value;self.more_button.setText('收合更多策略' if value else '顯示更多策略')
        self.combined_more.setText('收合更多搭配' if value else '顯示更多搭配');self.render()
    def set_charts(self,value):self.charts=value;self.render()
    def set_routes(self,value):self.routes=value;self.render()
    def images(self,value):self.show_images=value;self.w.target_preview.setVisible(value)
    def set_theme(self,light):self.w.setStyleSheet(LIGHT if light else DARK)
    def settings(self):self.w.tabs.setCurrentIndex(self.w.analysis_tab);self.config_button.setChecked(True);self.w.analysis_settings_toggle.setChecked(True)
    def go_import(self):self.w.tabs.setCurrentIndex(self.w.deck_tab);self.w.website_input.setFocus()
    def set_deadline(self,horizon):
        from .analysis_models import TargetHorizon
        self.w.targets=[replace(t,horizon=TargetHorizon(horizon)) for t in self.w.targets]
        self.w.refresh_targets();self.w.invalidate();self.w.tabs.setCurrentIndex(self.w.analysis_tab)
    def reset_targets(self):
        if self.confirm('清除目前所有分析條件？'):
            self.w.targets=[];self.w.refresh_targets();self.w.invalidate()
    def clear_game(self):
        if self.confirm('將所有牌移回牌庫並清空目前牌局？牌組及儲存紀錄仍保留。'):
            s=self.w.state.clone();s.zones={z:{} for z in s.zones};s.battlefield={z:{} for z in s.battlefield};s.training=None;s.unknown_prizes=0;s.known_deck_counts={};self.w.commit(s)
    def new_deck(self):
        if self.confirm('建立空白牌組？目前內容可復原，既有儲存紀錄仍保留。'):
            from .models import GameState
            self.w.commit(GameState(unknown_prizes=0));self.w.tabs.setCurrentIndex(self.w.deck_tab)
    def confirm(self,message):return QMessageBox.question(self.w,'確認清除',message)==QMessageBox.StandardButton.Yes
    def debug(self):self.dialog('原始分析資料（除錯）',json.dumps(self.w.report or {},ensure_ascii=False,indent=2))
    def help(self):self.dialog('使用說明',self.saved_help.toPlainText())
    def dialog(self,title,content):
        dialog=QDialog(self.w);dialog.setWindowTitle(title);dialog.resize(850,650);layout=QVBoxLayout(dialog)
        edit=QTextEdit();edit.setReadOnly(True);edit.setPlainText(content);layout.addWidget(edit)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()


def install(window):window.desktop_layout=DesktopLayout(window)
