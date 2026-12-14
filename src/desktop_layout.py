"""Responsive desktop shell and controls around the existing application."""
import json
from dataclasses import replace
from PySide6.QtCore import Qt,QObject,QEvent
from PySide6.QtGui import QAction,QActionGroup
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QBoxLayout,QScrollArea,QSplitter,QSizePolicy,
    QComboBox,QCheckBox,QLabel,QPushButton,QDialog,QTextEdit,QDialogButtonBox,QTableWidget,QTableWidgetItem,
    QHeaderView,QMessageBox,QMenu,QToolButton)
from . import compact_presentation as present
from .display_formatters import percent,resource_text,error_text

from .design_tokens import DARK,LIGHT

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
        for index,title in enumerate(('牌組管理','牌局設定','機率分析')):w.tabs.setTabText(index,title)
        self.strategy_page=QWidget();layout=QVBoxLayout(self.strategy_page)
        self.strategy_conditions=QLabel();self.strategy_conditions.setWordWrap(True);self.strategy_conditions.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.strategy_conditions)
        self.strategy_table=QTableWidget(0,3);self.strategy_table.setHorizontalHeaderLabels(['策略','指定目標達成','預期資源消耗'])
        self.strategy_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.strategy_table.setWordWrap(True);self.strategy_table.setMaximumHeight(200);layout.addWidget(self.strategy_table)
        self.strategy_steps=QTextEdit();self.strategy_steps.setReadOnly(True);layout.addWidget(self.strategy_steps,1)
        self.more_button=QPushButton('顯示更多策略');self.more_button.setCheckable(True);self.more_button.toggled.connect(self.set_more);layout.addWidget(self.more_button)
        w.tabs.addTab(self.strategy_page,'推薦策略')
        self.restructure_analysis();self.menus();self.simplify_toolbars();self.set_theme(False)
        self.chrome=[w.centralWidget().layout().itemAt(i).widget() for i in (0,1,2)]
        w.tabs.currentChanged.connect(self.adapt)
        w.installEventFilter(self);self.adapt();self.refresh_labels()
        w.analysis_settings_toggle.setChecked(True)
        w.tabs.setCurrentIndex(w.deck_tab)

    def restructure_analysis(self):
        from .analysis_widgets import Fold,ConditionHeader,StatisticsView
        from .progress_widget import AnalysisProgressWidget
        from .interactive_path_ui import InteractivePathPage
        from PySide6.QtWidgets import QTabWidget
        w=self.w;old=w.analysis_content.layout();left=old.takeAt(0).layout();right=old.takeAt(0).layout()
        self.left=QWidget();self.left.setLayout(left);self.analysis_controls=QWidget();self.analysis_controls.setLayout(right)
        self.goal_section=Fold('關鍵卡與目標條件',self.left,True)
        self.parameter_section=Fold('分析參數與回合使用權',self.analysis_controls)
        setup=w.battle_page.layout();setup.addWidget(self.goal_section);setup.addWidget(self.parameter_section)
        self.left.setMinimumWidth(0);self.analysis_controls.setMinimumWidth(0)
        w.available.setMinimumHeight(90);w.available.setMaximumHeight(150);w.target_list.setMinimumHeight(95)
        w.goal_form.setRowWrapPolicy(w.goal_form.RowWrapPolicy.WrapLongRows)
        w.analysis_page.layout().removeWidget(w.analysis_content);w.analysis_content.setParent(None)
        self.statistics=StatisticsView();self.right_scroll=scroll(self.statistics)
        # The only result widgets are the real folded views, with no legacy tabs.
        w.results=self.statistics.detail;w.combined_view=self.statistics.related;w.analysis_rules_view=self.statistics.rules
        self.conditions=ConditionHeader();page=w.analysis_page.layout();page.insertWidget(0,self.conditions)
        w.analysis_page.layout().removeWidget(w.cancel)
        self.progress_panel=AnalysisProgressWidget(w.cancel,w.analysis_page);w.progress_panel=self.progress_panel
        page.insertWidget(1,self.progress_panel);w.cancel.setText('取消分析')
        self.path_page=InteractivePathPage(w);self.analysis_pages=QTabWidget()
        self.analysis_pages.addTab(self.right_scroll,'機率統計');self.analysis_pages.addTab(self.path_page,'互動式路徑');page.insertWidget(2,self.analysis_pages,1)
        # Keep progress and the primary action outside all scroll containers.
        self.analysis_footer=QWidget();controls=QHBoxLayout(self.analysis_footer);controls.setContentsMargins(0,0,0,0);self.warning=QLabel('修改條件請至「牌局設定」。');self.warning.setWordWrap(True);controls.addWidget(self.warning,1)
        self.config_button=QPushButton('編輯牌局與條件');self.config_button.clicked.connect(lambda:self.configure(True));controls.addWidget(self.config_button)
        self.start_button=QPushButton('開始／重新分析');self.start_button.setObjectName('primary');self.start_button.clicked.connect(w.start_analysis);controls.addWidget(self.start_button)
        page.addWidget(self.analysis_footer)
        self.zero=QCheckBox('顯示零機率途徑');self.zero.toggled.connect(self.render)
        self.precision=QComboBox();self.precision.addItem('小數1位',1);self.precision.addItem('小數2位',2);self.precision.currentIndexChanged.connect(self.render)
        # Low-frequency display controls live in the analysis parameters section.
        right.addWidget(self.precision);right.addWidget(self.zero)
        self.notes_button=self.statistics.rules_fold.button;self.notes=self.statistics.rules
        w.status.setWordWrap(True)
        self.analysis_pages.currentChanged.connect(self.analysis_view_changed)

    def analysis_view_changed(self,index):
        self.statistics.refresh_advanced(getattr(self.w,'analysis_result',None))
        self.analysis_footer.setVisible(index==0);self.w.status.setVisible(index==0)
        self.progress_panel.setVisible(index==0 and self.progress_panel.has_run)
        artifact=getattr(self.w,'analysis_result',None);session=self.path_page.session
        if index==1 and session and getattr(session,'input_snapshot',None) and (artifact is None or getattr(session,'analysis_id',None)!=artifact.analysis_id):
            self.conditions.bind(session.input_snapshot,self.path_page.stale)
            self.conditions.heading.setText('載入路徑的分析條件（與原統計分開）'+(' · 過期' if self.path_page.stale else ''))
        elif artifact:self.conditions.bind(artifact.input_snapshot,getattr(self.w,'analysis_stale',False))
        elif self.w.report and self.w.report.get('input_snapshot'):
            from .analysis_snapshot import AnalysisInputSnapshot
            self.conditions.bind(AnalysisInputSnapshot(json.dumps(self.w.report['input_snapshot'],ensure_ascii=False)),getattr(self.w,'analysis_stale',False))

    def action(self,menu,title,callback,shortcut=None,check=False):
        action=QAction(title,self.w);action.setCheckable(check)
        if check:action.triggered.connect(lambda checked=False:callback(checked))
        else:action.triggered.connect(callback)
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
        # These commands already live in File / Analysis / Edit menus.
        # Keep one real cancel control, outside the disabled analysis settings.
        self.cancel_action=w.cancel

    def simplify_toolbars(self):
        from .analysis_widgets import Fold
        w=self.w
        management=w.table.parentWidget().layout();position=management.indexOf(w.table);management.removeWidget(w.table)
        self.deck_list=QTableWidget(0,4);self.deck_list.setHorizontalHeaderLabels(['卡牌','種類','張數','標記'])
        self.deck_list.setSelectionBehavior(self.deck_list.SelectionBehavior.SelectRows);self.deck_list.setEditTriggers(self.deck_list.EditTrigger.NoEditTriggers)
        self.deck_list.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.deck_list.setMinimumHeight(210);management.insertWidget(position,self.deck_list,1)
        self.deck_detail=QTextEdit();self.deck_detail.setReadOnly(True);self.deck_detail.setMaximumHeight(140);management.insertWidget(position+1,self.deck_detail)
        self.deck_totals=QLabel();self.deck_totals.setWordWrap(True);management.insertWidget(position,self.deck_totals)
        self.zone_section=Fold('完整區域張數編輯（進階）',w.table);w.battle_page.layout().addWidget(self.zone_section)
        self.deck_list.itemSelectionChanged.connect(self.deck_selected);w.search.textChanged.connect(self.filter_deck)
        w.battle_deck_name.setMaximumWidth(260);w.ko_button.setText('昏厥條件');w.ko_button.setMaximumWidth(210)
        # Known wide practice rows wrap through a vertical panel in a scroll.
        for page in (w.deck_page,w.battle_page):
            index=w.tabs.indexOf(page);title=w.tabs.tabText(index)
            w.tabs.removeTab(index)
            wrapper=QWidget();wrapper_layout=QVBoxLayout(wrapper);wrapper_layout.setContentsMargins(0,0,0,0)
            area=scroll(page);wrapper_layout.addWidget(area,1)
            if page is w.battle_page:
                self.setup_scroll=area
                navigation=QPushButton('前往機率分析 →');navigation.clicked.connect(lambda:w.tabs.setCurrentIndex(w.analysis_tab));wrapper_layout.addWidget(navigation)
            w.tabs.insertTab(index,wrapper,title)
        w.table.setHorizontalScrollMode(w.table.ScrollMode.ScrollPerPixel)
        w.table.setWordWrap(True)
        self.wrap_rows=[]
        w.battlefield_view.opening_label.setWordWrap(True)
        board_scroll=next((a for a in w.battlefield_view.findChildren(QScrollArea) if a.widget() and a.widget().objectName()=='playmat'),None)
        if board_scroll:
            mat=board_scroll.takeWidget();outer=w.battlefield_view.layout();idx=outer.indexOf(board_scroll)
            outer.removeWidget(board_scroll);board_scroll.hide();board_scroll.deleteLater();outer.insertWidget(idx,mat,1)
            grid=mat.layout()
            bench=grid.itemAtPosition(1,1).layout()
            self.wrap_rows.append(bench)
            prize=grid.itemAtPosition(0,0).widget();grid.removeWidget(prize)
            self.prize_section=Fold('獎賞卡',prize)
            outer.insertWidget(idx+1,self.prize_section)
            right=grid.itemAtPosition(0,2).layout();grid.removeItem(right)
            resource=QWidget();resource.setLayout(right);self.resource_section=Fold('牌庫／棄牌／放逐',resource)
            outer.insertWidget(idx+2,self.resource_section)
            grid.setColumnStretch(0,0);grid.setColumnStretch(1,1);grid.setColumnStretch(2,0)
            outer.removeWidget(mat);self.field_section=Fold('戰鬥場與備戰區',mat,True);outer.insertWidget(idx,self.field_section)
            hand=next(frame for frame in w.battlefield_view.findChildren(QWidget) if frame.objectName()=='handArea')
            hand_index=outer.indexOf(hand);outer.removeWidget(hand);self.hand_section=Fold('手牌',hand,True);outer.insertWidget(hand_index,self.hand_section)
            # Reuse the two real action rows inside distinct collapsible sections.
            for index,title in [(1,'回合設定'),(0,'手牌與卡牌操作')]:
                item=outer.takeAt(index);container=QWidget();container.setLayout(item.layout());outer.insertWidget(index,Fold(title,container,True))
        self.adapt()

    def eventFilter(self,obj,event):
        if obj is self.w and event.type()==QEvent.Type.Resize:self.adapt()
        return super().eventFilter(obj,event)

    def adapt(self,*_):
        narrow=self.w.width()<1150
        compact=self.w.tabs.currentIndex()==self.w.analysis_tab
        for widget in getattr(self,'chrome',[]):widget.setVisible(not compact)
        self.conditions.body_scroll.setMaximumHeight(82 if self.w.height()<650 else 130)
        for row in getattr(self,'wrap_rows',[]):row.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        if hasattr(self,'path_page'):self.path_page.adapt()

    def configure(self,shown=True):
        self.w.tabs.setCurrentIndex(self.w.battle_tab);self.goal_section.button.setChecked(True)
        if hasattr(self,'setup_scroll'):self.setup_scroll.ensureWidgetVisible(self.goal_section)

    def analysis_ready(self):self.render()

    def details_mode(self,value):
        self.detailed=value;self.statistics.detail_fold.button.setChecked(value);self.render()

    def render(self,*_):
        w=self.w;report=w.report
        if not report:return
        self.statistics.show_zero=self.zero.isChecked();self.statistics.bind(report,getattr(w,'analysis_result',None),self.precision.currentData())
        result=report['result'];state=report.get('state',{})
        cards=state.get('deck',{}).get('cards',[])
        names={c['card_id']:c['name'] for c in cards}
        snapshot=getattr(getattr(w,'analysis_result',None),'input_snapshot',None)
        if snapshot:
            self.conditions.bind(snapshot,getattr(w,'analysis_stale',False));self.strategy_conditions.setText(snapshot.public_summary()+('\n結果過期，請重新分析。' if getattr(w,'analysis_stale',False) else ''))
        if not result.get('typed_analysis'):
            from .models import GameState
            from .probability import Target
            from .acquisition_presentation import summary,instructions,rules,details
            from .order_presentation import summary as order_summary
            from .sequence_presentation import summary as sequence_summary
            from html import escape
            old=GameState.from_dict(state);targets=[Target.from_dict(t) for t in report['targets']]
            self.statistics.detail.setHtml(summary(old,targets,result));self.statistics.detail_fold.button.setChecked(True)
            self.statistics.rules.setPlainText(rules(result));self.strategy_steps.setHtml(order_summary(result)+'<pre>'+escape(instructions(result))+'</pre>'+sequence_summary(result));self.statistics.table.setRowCount(0)
            intervals=[]
            for target in result.get('targets',[]):
                for method in target.get('methods',[]):
                    if method.get('available') and method.get('confidence'):
                        low,high=method['confidence'];intervals.append(target['name']+' · '+method.get('title','取得方式')+'：95% 抽樣區間 '+percent(low)+'～'+percent(high))
            self.statistics.advanced.setPlainText('\n'.join(intervals) or '此模式未提供逐節點運算資訊。')
            self.strategy_table.setRowCount(0);return
        self.strategy_steps.setPlainText(present.steps(result,names,self.more))
        reasons=present.notes(result);self.warning.setText('分析含未支援或未確認效果；請展開說明與限制。' if reasons else '模擬估計；不代表比賽勝率。')
        entries=[i for i in present.ordered(result) if i.get('goal_probability')!=0]
        entries=entries if self.more else entries[:3];self.strategy_table.setRowCount(len(entries))
        for row,item in enumerate(entries):
            values=[item.get('title','策略'),percent(item.get('goal_probability'),self.precision.currentData()),resource_text(item.get('resource_cost',{}))]
            for col,value in enumerate(values):
                cell=RateItem(value);cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable);self.strategy_table.setItem(row,col,cell)
        self.strategy_table.resizeRowsToContents()

    def refresh_labels(self):
        w=self.w
        if hasattr(self,'deck_list'):
            from .card_access import category
            self.deck_list.setRowCount(len(w.ids));totals={}
            for row,cid in enumerate(w.ids):
                card=w.state.deck.cards[cid];kind=category(card);q=w.state.deck.counts[cid];totals[kind]=totals.get(kind,0)+q
                for col,value in enumerate((card.name,kind,str(q),card.mark or '基本能量')):self.deck_list.setItem(row,col,QTableWidgetItem(value))
            self.deck_totals.setText(f'牌組 {sum(w.state.deck.counts.values())}／60 張　'+ '　'.join(k+' '+str(q) for k,q in totals.items()))
            self.filter_deck()
        if hasattr(self,'hand_section'):
            self.hand_section.set_title('手牌 · '+str(sum(w.state.zones['hand'].values()))+' 張')
            self.prize_section.set_title('獎賞卡 · '+str(sum(w.state.zones['prize'].values())+w.state.unknown_prizes)+' 張')
            self.resource_section.set_title('牌庫／棄牌／放逐 · 棄牌 '+str(sum(w.state.zones['discard'].values()))+' 張')
        for row,cid in enumerate(w.ids):
            if row<w.available.count():w.available.item(row).setText(w.state.deck.cards[cid].name)
            if w.table.item(row,0):w.table.item(row,0).setText(w.state.deck.cards[cid].name)
        for button in (w.ko_button,w.analysis_ko_button):
            button.setToolTip(button.text());button.setText('上回合己方昏厥：'+('是' if button.isChecked() else '否'))

    def filter_deck(self,*_):
        query=self.w.search.text().strip().casefold()
        for row,cid in enumerate(self.w.ids):
            c=self.w.state.deck.cards[cid];self.deck_list.setRowHidden(row,query not in f'{c.name} {cid} {c.mark}'.casefold())

    def deck_selected(self):
        row=self.deck_list.currentRow()
        if not 0<=row<len(self.w.ids):return
        self.w.table.selectRow(row);c=self.w.state.deck.cards[self.w.ids[row]]
        self.deck_detail.setPlainText(c.name+'\n'+(c.effect_text or '沒有提供效果卡文。')+'\n'+('已附官方來源' if c.source else '使用者提供資料；請確認實體卡文與範圍。'))

    def set_more(self,value):
        self.more=value;self.more_button.setText('收合更多策略' if value else '顯示更多策略')
        self.render()
    def set_charts(self,value):self.charts=value;self.statistics.chart.setVisible(value);self.render()
    def set_routes(self,value):self.routes=value;self.statistics.show_routes=value;self.render()
    def images(self,value):self.show_images=value;self.w.target_preview.setVisible(value)
    def set_theme(self,light):self.w.setStyleSheet(LIGHT if light else DARK)
    def settings(self):self.configure();self.parameter_section.button.setChecked(True);self.w.analysis_settings_toggle.setChecked(True)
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
    def debug(self):self.dialog('原始分析資料（除錯）',json.dumps(dict(last_error=getattr(self.w,'last_debug_error',None),report=self.w.report),ensure_ascii=False,indent=2))
    def help(self):self.dialog('使用說明',self.w.help_text)
    def dialog(self,title,content):
        dialog=QDialog(self.w);dialog.setWindowTitle(title);dialog.resize(850,650);layout=QVBoxLayout(dialog)
        edit=QTextEdit();edit.setReadOnly(True);edit.setPlainText(content);layout.addWidget(edit)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()


def install(window):window.desktop_layout=DesktopLayout(window)
