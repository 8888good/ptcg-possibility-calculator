"""Lazy interactive paths; all expensive belief/rollout work stays off GUI."""
from copy import deepcopy
import json,threading,uuid
from pathlib import Path
from PySide6.QtCore import Qt,QObject,QThread,Signal,QEvent,Slot,QSignalBlocker
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QTreeWidget,QTreeWidgetItem,
    QListWidget,QListWidgetItem,QLabel,QPushButton,QToolButton,QMenu,QSpinBox,QCheckBox,QTableWidget,
    QTableWidgetItem,QHeaderView,QTextEdit,QFileDialog,QMessageBox,QDialog,QDialogButtonBox,QAbstractItemView,QScrollArea,QComboBox,QSizePolicy)
from .interactive_path import PathSession,PathNodeType,signature
from .display_formatters import percent,resource_text
from .progress_widget import AnalysisProgressWidget
from .analysis_progress import reporting,ProgressReporter

class PathWorker(QObject):
    done=Signal(str,object)
    error=Signal(str,str)
    progress=Signal(object)
    def __init__(self,job_id,task):
        super().__init__();self.job_id=job_id;self.task=task;self.cancel=threading.Event()
    @Slot()
    def run(self):
        try:
            with reporting(ProgressReporter(self.job_id,self.progress.emit)):
                result=self.task(self.cancel.is_set)
                if self.cancel.is_set():raise InterruptedError('分支分析已取消。')
                # Prepare the lazy current-node controls before returning to Qt.
                result.legal_actions()
                result.state_summary()
                if result.current.node_type==PathNodeType.COST_SELECTION:result.cost_options()
                if result.current.random_kind=='inspection':result.observations()
                if result.current.random_kind in {'draw','peek','prize'}:result.draw_options()
            self.done.emit(self.job_id,result)
        except Exception as exc:self.error.emit(self.job_id,str(exc))

class InteractivePathPage(QWidget):
    def __init__(self,window):
        super().__init__();self.w=window;self.session=None;self.thread=None;self.job_id=None;self.busy=False;self.catalog=None
        outer=QVBoxLayout(self)
        self.cancel=QPushButton('取消分支分析');self.cancel.clicked.connect(self.cancel_work);self.cancel.setEnabled(False)
        self.progress=AnalysisProgressWidget(self.cancel);outer.addWidget(self.progress)
        self.controls=QWidget();box=QVBoxLayout(self.controls);box.setContentsMargins(0,0,0,0);outer.addWidget(self.controls,1)
        row=QHBoxLayout();self.shared_label=QLabel('與機率統計共用同一次分析');row.addWidget(self.shared_label)
        menu_button=QToolButton();menu_button.setText('路徑操作');menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu=QMenu(menu_button);menu_button.setMenu(menu)
        for title,callback in [('返回初始節點',self.reset),('儲存假設路徑',self.save),('載入假設路徑',self.load),('比較選取節點',self.compare),('確認並套用至實際牌局',self.apply)]:menu.addAction(title,callback)
        menu.addAction('補充目前未知手牌身分',self.confirm_hand)
        menu.addAction('設定分析用的已知牌庫頂端／底端',self.known_order)
        menu.addAction('重新分析全部條件',window.start_analysis)
        self.known_top=[];self.known_bottom=[]
        row.addWidget(menu_button);box.addLayout(row)
        self.samples=window.samples;self.cap=window.possible_state_limit
        self.split=QSplitter();self.split.setChildrenCollapsible(False);box.addWidget(self.split,1)
        history_panel=QWidget();h=QVBoxLayout(history_panel);h.setContentsMargins(0,0,0,0)
        h.addWidget(QLabel('路徑歷史'));self.history=QTreeWidget();self.history.setHeaderHidden(True)
        self.history.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.history.itemClicked.connect(self.history_clicked);h.addWidget(self.history)
        self.split.addWidget(history_panel)
        self.main=QWidget();layout=QVBoxLayout(self.main);layout.setContentsMargins(6,6,6,6)
        self.title=QLabel('目前操作');self.title.setWordWrap(True);self.title.setObjectName('sectionTitle');layout.addWidget(self.title)
        self.actions=QListWidget();self.actions.setWordWrap(True);layout.addWidget(self.actions,1)
        self.full=QCheckBox('完整指定本次抽牌身分');self.full.toggled.connect(self.refresh_choices);layout.addWidget(self.full)
        self.counts=QTableWidget(0,2);self.counts.setHorizontalHeaderLabels(['卡牌','張數']);self.counts.verticalHeader().hide()
        self.counts.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.counts.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.counts.currentCellChanged.connect(self.update_draw_probability)
        self.counts.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.counts.setColumnWidth(1,145);layout.addWidget(self.counts,1)
        self.total=QLabel();self.total.setWordWrap(True);layout.addWidget(self.total)
        self.draw_probability=QLabel();self.draw_probability.setWordWrap(True);self.draw_probability.setTextFormat(Qt.TextFormat.PlainText)
        self.draw_probability.setToolTip('點選卡名查看：依目前節點計算，本次至少抽到1張此卡的機率，其他卡牌不限制。確認抽牌結果仍依張數欄記錄。')
        layout.addWidget(self.draw_probability);self.draw_probability.hide()
        self.main_scroll=QScrollArea();self.main_scroll.setWidgetResizable(True);self.main_scroll.setWidget(self.main);self.split.addWidget(self.main_scroll)
        from .analysis_widgets import Fold
        self.side=QWidget();side=QVBoxLayout(self.side);side.setContentsMargins(6,6,6,6)
        side.addWidget(QLabel('目前分支摘要'))
        self.summary=QTextEdit();self.summary.setReadOnly(True);self.summary.setMinimumHeight(100);self.summary.setMaximumHeight(185);side.addWidget(self.summary)
        self.target_status=QLabel();self.target_status.setWordWrap(True);self.target_status.setTextFormat(Qt.TextFormat.PlainText);side.addWidget(self.target_status)
        self.state_label=QLabel();self.state_label.setWordWrap(True);self.state_label.setTextFormat(Qt.TextFormat.PlainText)
        side.addWidget(Fold('目前手牌與使用權',self.state_label))
        self.distribution_label=QLabel();self.distribution_label.setWordWrap(True)
        distribution_fold=Fold('卡況運算資訊',self.distribution_label);self.distribution_toggle=distribution_fold.button;side.addWidget(distribution_fold)
        self.notes=QTextEdit();self.notes.setReadOnly(True);self.notes.setMaximumHeight(180);side.addWidget(Fold('路徑說明與限制',self.notes));side.addStretch()
        self.side_scroll=QScrollArea();self.side_scroll.setWidgetResizable(True);self.side_scroll.setWidget(self.side);self.split.addWidget(self.side_scroll)
        # Vertical layouts give the current stage priority; history and summary
        # can be opened independently without scrolling the fixed confirmation.
        self.split.widget(0).setParent(None);self.history_fold=Fold('路徑歷史',history_panel,True);self.split.insertWidget(0,self.history_fold)
        self.side_scroll.setParent(None);self.summary_fold=Fold('分支摘要與目標狀態',self.side_scroll,True);self.split.addWidget(self.summary_fold)
        for panel in (history_panel,self.main_scroll,self.side_scroll):
            panel.setMinimumSize(0,0);panel.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.footer=QWidget();footer=QHBoxLayout(self.footer);footer.setContentsMargins(0,0,0,0)
        self.reset_button=QPushButton('重置路徑');self.reset_button.clicked.connect(self.reset);footer.addWidget(self.reset_button)
        self.back=QPushButton('返回上一個分支');self.back.clicked.connect(self.previous);footer.addWidget(self.back);footer.addStretch()
        row.removeWidget(menu_button);footer.insertWidget(2,menu_button)
        row.removeWidget(self.shared_label);side.insertWidget(0,self.shared_label);self.shared_label.setWordWrap(True);box.removeItem(row);row.deleteLater()
        self.choose=QPushButton('確認選擇');self.choose.setObjectName('primary');self.choose.clicked.connect(self.confirm);footer.addWidget(self.choose);box.addWidget(self.footer)
        layout.removeWidget(self.total);box.insertWidget(box.indexOf(self.footer),self.total)
        layout.removeWidget(self.draw_probability);box.insertWidget(box.indexOf(self.footer),self.draw_probability)
        self.forward=menu.addAction('前往下一節點',self.next)
        self.recalculate=menu.addAction('補算目前節點',self.evaluate)
        self.evaluate_action=menu.addAction('預覽所選行動的後續',self.preview)
        self.catalog_button=menu.addAction('查看互斥抽牌分支',self.show_catalog)
        self.split.setSizes([210,490,300]);self.spins={};self.stale=False;self.installEventFilter(self);self.adapt();self.refresh()

    def eventFilter(self,obj,event):
        if obj is self and event.type()==QEvent.Type.Resize:self.adapt()
        return super().eventFilter(obj,event)
    def adapt(self):
        narrow=self.width()<1050
        direction=Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal
        if self.split.orientation()!=direction:
            self.split.setOrientation(direction);self.split.setSizes([55,240,110] if narrow else [210,490,300])
        compact=narrow and self.height()<500
        if getattr(self,'_compact',None)!=compact:
            self._compact=compact
            for fold in (self.history_fold,self.summary_fold):fold.button.setChecked(not compact)
            self.split.setSizes([35,400,35] if compact else [210,490,300])
    def cancel_work(self):
        if self.thread:self.worker.cancel.set()
    def invalidate(self,message='狀態、目標或設定已變更；請重新分析，統計與路徑會一起更新。'):
        self.cancel_work();self.job_id=None;self.stale=self.session is not None;self.refresh();self.shared_label.setText(('過期：' if self.stale else '')+message);self.choose.setEnabled(False)
    def bind(self,artifact):
        self.cancel_work();self.job_id=None;self.stale=False;self.artifact=artifact;self.session=artifact.path_session
        self.shared_label.setText('與上方條件共用同一次分析；假設操作不改變原牌局')
        self.refresh()
    def start(self,task,callback=None,allow_stale=False):
        if self.busy or self.w.busy or (self.stale and not allow_stale):return
        self.busy=True;self.controls.setEnabled(False);self.cancel.setEnabled(True)
        self.job_id=uuid.uuid4().hex;job=self.job_id;self.progress.begin(job)
        self._origin_analysis_id=getattr(getattr(self.w,'analysis_result',None),'analysis_id',None)
        self._origin_node_id=self.session.current_id if self.session else None
        self._completion=callback
        self.worker=PathWorker(job,task);self.thread=QThread(self);self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run);self.worker.progress.connect(self.progress.update_work)
        self.worker.done.connect(self.accept);self.worker.error.connect(self.failed)
        self.worker.done.connect(self.thread.quit);self.worker.error.connect(self.thread.quit)
        self.worker.done.connect(self.worker.deleteLater);self.worker.error.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.finished);self.thread.start()
    @Slot(str,object)
    def accept(self,job,value):
        if job!=self.job_id:return
        if self._origin_analysis_id!=getattr(getattr(self.w,'analysis_result',None),'analysis_id',None):return
        if self.session and self.session.current_id!=getattr(self,'_origin_node_id',self.session.current_id):
            self.failed(job,'目前節點已變更，已忽略先前操作的結果。');return
        if self.worker.cancel.is_set():self.failed(job,'分支分析已取消。');return
        self.session=value
        self.stale=False
        artifact=getattr(self.w,'analysis_result',None)
        if artifact and getattr(value,'analysis_id',None)==artifact.analysis_id:
            artifact.path_session=value;artifact.state_cache=value.cache
        else:
            self.shared_label.setText('已載入外部假設路徑；其分析來源與目前統計分開標示')
        self.refresh();warning=getattr(value,'_ui_warning','')
        self.progress.finish(not bool(warning),warning)
        if not warning:self.progress.hide()
        else:self.notes.setPlainText(warning)
        if hasattr(self.w,'desktop_layout'):self.w.desktop_layout.analysis_view_changed(self.w.desktop_layout.analysis_pages.currentIndex())
        if self._completion:self._completion()
    @Slot(str,str)
    def failed(self,job,message):
        if job!=self.job_id:return
        from .display_formatters import error_text
        self.w.last_debug_error=message;message=error_text(message)
        self.progress.finish(False,message);self.notes.setPlainText(message+'\n保留上一個完整的假設節點及分析。')
    @Slot()
    def finished(self):
        self.controls.setEnabled(not self.w.busy);self.cancel.setEnabled(False);self.thread.deleteLater();self.thread=None;self.job_id=None;self.busy=False
        self.refresh_choices()

    def create_session(self):
        # Compatibility entry for callers; there is only one analysis task.
        self.w.start_analysis()
    def transformed(self,transform,operation_key=None):
        if not self.session or self.stale:return
        if self.busy or self.w.busy:return
        session=self.session.fork();samples=self.samples.value()
        transitions=dict(getattr(session,'_ui_transitions',{}))
        if operation_key in transitions and transitions[operation_key] in session.nodes:
            session.go(transitions[operation_key]);self.session=session;self.refresh();return
        def task(cancel):
            transform(session)
            if cancel():raise InterruptedError('分支分析已取消。')
            # A legal transition has completed. A failed *subsequent estimate*
            # must not erase the action and make its execution look inert.
            session._ui_warning=''
            try:session.evaluate(samples,cancel)
            except (TimeoutError,ValueError) as exc:
                session.current.analysis={'selected':None,'limitations':[str(exc)],'note':'行動已完成；後續機率尚未完成，不表示失敗。'}
                session._ui_warning='行動已完成，後續機率未完成：'+str(exc)
            if operation_key is not None:transitions[operation_key]=session.current_id;session._ui_transitions=transitions
            return session
        self.start(task)
    def evaluate(self):self.transformed(lambda s:None)
    def previous(self):
        if self.session and self.session.current.parent_id:self.session.go(self.session.current.parent_id);self.refresh()
    def next(self):
        if self.session and self.session.current.children_ids:self.session.go(self.session.current.children_ids[0]);self.refresh()
    def reset(self):
        if self.session:self.session.reset();self.refresh()
    def history_clicked(self,item,column):
        if self.session:self.session.go(item.data(0,Qt.ItemDataRole.UserRole));self.refresh_summary();self.refresh_choices()

    def refresh(self):
        self.history.clear()
        if not self.session:
            self.summary.setPlainText('請設定關鍵卡並開始分析。統計結果與互動路徑會在同一次分析中一起產生。')
            self.refresh_choices();return
        items={}
        for node in self.session.nodes.values():
            item=QTreeWidgetItem([node.description]);item.setData(0,Qt.ItemDataRole.UserRole,node.node_id)
            item.setToolTip(0,'隨機分支' if node.branch_probability is not None else '玩家選擇／初始節點（不乘發生機率）')
            if node.parent_id:items[node.parent_id].addChild(item)
            else:self.history.addTopLevelItem(item)
            items[node.node_id]=item
        self.history.expandAll();self.history.setCurrentItem(items[self.session.current_id]);self.refresh_summary();self.refresh_choices()
    def refresh_summary(self):
        s=self.session;n=s.current;initial=s.nodes['1'].analysis or {};rates=n.analysis or {};parent=s.nodes.get(n.parent_id);old=(parent.analysis or {}) if parent else {}
        delta=rates.get('selected');previous=old.get('selected');change=f'{(delta-previous)*100:+.1f} 個百分點' if delta is not None and previous is not None else '尚未比較'
        self.summary.setPlainText('\n'.join([
            '初始成功率：'+percent(initial.get('selected')),
            '目前條件成功率：'+(percent(rates.get('selected')) if rates else '尚未分析'),
            '此分支發生率：'+(percent(float(n.branch_probability)) if n.branch_probability is not None else '玩家選擇'),
            '路徑累積機率：'+percent(float(n.cumulative_probability)),
            '相較上一節點：'+change]))
        info=s.state_summary();cards=n.particles[0].state.deck.cards
        from .display_formatters import GOALS
        statuses=[]
        for i,target in enumerate(s.targets):
            values=[p.trial.metrics(p.state,target,i,'current_turn')['goal_success'] for p in n.particles]
            status='已達成' if all(v is True for v in values) else '尚未達成' if all(v is False for v in values) else '部分卡況達成／尚未確認'
            statuses.append(' 或 '.join(cards[cid].name for cid in sorted(target.ids))+f' ×{target.count}\n'+GOALS.get(target.goal.value,'指定目標')+'：'+status)
        self.target_status.setText('\n\n'.join(statuses))
        distribution=n.distribution_info
        self.distribution_label.setText(f'目前節點保留 {len(n.particles)} 種／單節點卡況上限 {s.cap} 種；最大單節點保留 {s.max_node_states} 種；累積處理 {s.processed_states} 種。\n'
            +f"本節點候選 {distribution.get('input_count',len(n.particles))} 種，等價合併後 {distribution.get('merged_count',len(n.particles))} 種。\n"
            +('此分布曾近似處理；子節點會保留近似標記。' if not n.exact else '此分布可精確列舉。')
            +f"\n本節點壓縮未保留的原始機率質量：{distribution.get('discarded_mass',0):.2%}（不當作失敗機率）。")
        pending=('代價已支付，效果尚在結算中；確認隨機結果後完成效果，不會再次扣除代價。\n' if n.pending_input_id else '待確認隨機結果。\n') if n.random_kind in {'draw','peek','prize'} else ''
        self.state_label.setText(pending+'已確認手牌：'+('、'.join(cards[k].name+f' ×{q}' for k,q in info['known_hand'].items()) or '無')+
            f"\n其餘身分未確認 {info['unknown_hand']} 張；牌庫 "+'／'.join(map(str,info['deck_sizes']))+' 張；本回合支援者'+('仍可使用' if info['supporter_available'] else '目前不能使用'))
        doubled=[slot+'：'+str(row['physical'].get('草',0))+'張基本草能量提供'+str(row['units'].get('草',0))+'草' for slot,row in info.get('provided_energy',{}).items() if row['grass_doubled'] and row['physical'].get('草')]
        if doubled:self.state_label.setText(self.state_label.text()+'\n繁茂：'+'；'.join(doubled))
        warnings=['原始牌局與原機率統計均未變更。',rates.get('note',''),'抽牌分支為互斥張數條件；其他卡牌仍保留可能身分與後續影響。',
            '分支率：'+('沿用原分析樣本估計。' if rates.get('source')=='shared_trials' else '依目前可能牌況精確計算。' if n.exact else '採條件抽樣估計；零樣本不代表不可能。'),
            '後續成功率使用相同規則與公開資訊策略，屬蒙地卡羅估計，不代表全域最佳策略。',
            '尚未支援的招式、對手回合及擲硬幣效果不會推定成功；請查閱卡牌資料與辨識結果。']
        if rates.get('confidence'):warnings.append('本回合估計95%區間：'+percent(rates['confidence'][0])+'～'+percent(rates['confidence'][1]))
        if getattr(s,'rule_update_note',None):warnings.append(s.rule_update_note)
        warnings.extend(rates.get('limitations',[]));self.notes.setPlainText('\n'.join(warnings))
        recovery=n.distribution_info.get('posterior_recovery')
        if recovery:
            self.notes.append(f"原樣本未涵蓋此觀察，已從原始聯合分布補算：嘗試 {recovery.get('attempts',0)} 次，相容 {recovery.get('accepted',0)} 種；仍為近似後驗，不宣稱完整列舉。")
    def refresh_choices(self,*_):
        self.actions.clear()
        with QSignalBlocker(self.counts):self.counts.setRowCount(0)
        self.spins={};self.full.hide();self.counts.hide();self.catalog_button.setVisible(False);self.total.clear();self.total.hide();self.draw_probability.hide()
        if not self.session:
            self.choose.setEnabled(False);self.choose.setToolTip('請先完成分析，或載入一份假設路徑。');self.evaluate_action.setEnabled(False);return
        self.choose.setEnabled(not self.stale);self.evaluate_action.setEnabled(not self.stale);node=self.session.current;s=self.session
        if node.random_kind in {'draw','peek','prize'}:
            self.title.setText(f"本次{'查看' if node.random_kind=='peek' else '抽牌'} {node.draw_count} 張。點選卡名查看至少取得1張的機率；確認結果時，張數0表示沒取得，未列出的卡牌保持未知。")
            self.full.show();self.counts.show();self.catalog_button.setVisible(True);self.actions.hide()
            choices=s.draw_options(self.full.isChecked());self.fill_counts(choices,node.draw_count);self.choose.setText('確認抽牌結果')
        elif node.random_kind=='inspection':
            self.actions.show();self.title.setText('已支付使用代價。請選擇實際查看到的內容；此觀察是隨機分支，後續檢索選牌是玩家決定。')
            observations=s.observations();cards=node.particles[0].state.deck.cards
            for row in observations:
                label='、'.join(cards[k].name+f' ×{q}' for k,q in row['counts'].items())
                item=QListWidgetItem(percent(float(row['probability']))+'｜'+label);item.setData(Qt.ItemDataRole.UserRole,row['key']);self.actions.addItem(item)
            self.choose.setText('確認已查看內容')
        elif node.node_type==PathNodeType.COST_SELECTION:
            self.title.setText(node.effect_stage['title']+'；選滿指定張數後才會支付代價及處理效果。');self.actions.hide();self.counts.show()
            choices,maximum=s.cost_options();cards=node.particles[0].state.deck.cards
            self.fill_counts({k:dict(name=cards[k].name,maximum=q,roles=['目前手牌中合法的代價']) for k,q in choices.items()},maximum);self.choose.setText('確認棄牌／支付代價')
        elif node.node_type==PathNodeType.TARGET_SELECTION:
            self.title.setText(node.effect_stage['title']);self.actions.show()
            from .models import BOARD_SLOTS
            for option in s.stage_options():
                label=BOARD_SLOTS.get(option,option) if isinstance(option,str) else s.action_text(option)
                item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,option);self.actions.addItem(item)
            self.choose.setText('確認效果目標')
        elif node.node_type==PathNodeType.TERMINAL:
            self.actions.show();self.title.setText('已抵達指定期限，本次分析結束。修改關鍵卡期限並重新分析，才能繼續下一回合。');self.choose.setEnabled(False);self.evaluate_action.setEnabled(False)
        elif node.node_type==PathNodeType.SELECTION:
            self.title.setText('選擇本次要檢索／回收的卡牌；可以合法選擇零張。');self.actions.hide();self.counts.show()
            choices,maximum=s.selections();cards=node.particles[0].state.deck.cards
            self.fill_counts({k:dict(name=cards[k].name,maximum=q,roles=['合法選擇']) for k,q in choices.items()},maximum);self.choose.setText('確認檢索目標')
        else:
            self.actions.show();self.title.setText('選擇目前合法行動；已知身分不足的手牌不會被偷偷當作特定代價。可先評估行動後的整體成功率。')
            for action in s.legal_actions():
                expected=next((s.nodes[cid].analysis for cid in reversed(node.children_ids) if signature(s.nodes[cid].operation)==signature(action) and s.nodes[cid].analysis),None)
                label=s.action_text(action)+(('；預期指定目標成功率 '+percent(expected.get('selected'))) if expected else '')
                item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,action);self.actions.addItem(item)
            self.choose.setText('執行所選行動')
            if not self.actions.count():self.title.setText('目前沒有其他已支援的合法行動；未知效果表示分析不完整，不等同必然失敗。')
        if self.actions.count():self.actions.setCurrentRow(0)
        if self.stale:self.choose.setToolTip('分析已過期，請從路徑操作選單重新分析。')
        elif node.node_type==PathNodeType.TERMINAL:self.choose.setToolTip('已抵達指定分析期限。')
        else:self.choose.setToolTip('確認目前所選的合法行動或結果。')
    def fill_counts(self,choices,maximum):
        self.total.show()
        self.count_limit=maximum;self.choice_data=choices;self.counts.setRowCount(len(choices));self.plus_buttons={};self.minus_buttons={}
        for row,(cid,data) in enumerate(sorted(choices.items(),key=lambda x:x[1]['name'])):
            item=QTableWidgetItem(data['name']);item.setData(Qt.ItemDataRole.UserRole,cid);item.setToolTip('、'.join(data['roles']));self.counts.setItem(row,0,item)
            editor=QWidget();editor.setStyleSheet('QPushButton{padding:0px;min-height:24px;} QSpinBox{padding:0px 2px;min-height:24px;} QSpinBox::up-button,QSpinBox::down-button{width:0px;height:0px;border:none;}')
            row_layout=QHBoxLayout(editor);row_layout.setContentsMargins(2,1,2,1);row_layout.setSpacing(2)
            minus=QPushButton('−');plus=QPushButton('+');minus.setFixedWidth(28);plus.setFixedWidth(28)
            spin=QSpinBox();spin.setRange(0,min(maximum,data['maximum']));spin.setMinimumWidth(46)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for widget in (minus,spin,plus):widget.setFixedHeight(28)
            self.counts.setRowHeight(row,34)
            minus.clicked.connect(lambda _,s=spin,r=row:self.adjust_count(r,s,-1));plus.clicked.connect(lambda _,s=spin,r=row:self.adjust_count(r,s,1))
            for widget in (minus,spin,plus):row_layout.addWidget(widget)
            self.spins[cid]=spin;self.plus_buttons[cid]=plus;self.minus_buttons[cid]=minus;self.counts.setCellWidget(row,1,editor)
        for row in range(self.counts.rowCount()):
            cid=self.counts.item(row,0).data(Qt.ItemDataRole.UserRole)
            self.spins[cid].valueChanged.connect(lambda _,r=row:self.counts.setCurrentCell(r,0))
            self.spins[cid].valueChanged.connect(self.update_total)
        preferred=getattr(self,'_probability_cid',None)
        if preferred not in choices:
            preferred=next((cid for target in self.session.targets for cid in sorted(target.ids) if cid in choices),None)
        selected=next((r for r in range(self.counts.rowCount()) if self.counts.item(r,0).data(Qt.ItemDataRole.UserRole)==preferred),0)
        if self.counts.rowCount():self.counts.setCurrentCell(selected,0)
        self.update_total()
        self.update_draw_probability()
    def adjust_count(self,row,spin,delta):
        self.counts.setCurrentCell(row,0);spin.setValue(spin.value()+delta)
    def update_draw_probability(self,*_):
        if not hasattr(self,'draw_probability'):return
        self.draw_probability.hide()
        if not self.session or self.session.current.random_kind not in {'draw','peek','prize'}:return
        item=self.counts.item(self.counts.currentRow(),0)
        if item is None:return
        cid=item.data(Qt.ItemDataRole.UserRole)
        if cid is None:return
        self._probability_cid=cid
        probability=self.session.draw_card_probability(cid)
        verb='查看到' if self.session.current.random_kind=='peek' else '抽到'
        text=f'本次至少{verb}1張「{item.text()}」的機率：{percent(float(probability))}'
        if self.session.current.graph_cursor or not self.session.current.exact:text+='（估計）'
        self.draw_probability.setText(text)
        self.draw_probability.show()
    def update_total(self):
        if not self.session or getattr(self,'_updating_counts',False):return
        self._updating_counts=True
        values={cid:spin.value() for cid,spin in self.spins.items()};count=sum(values.values());n=self.session.current
        valid=count<=self.count_limit and (not self.full.isChecked() or n.node_type==PathNodeType.SELECTION or count==self.count_limit)
        if n.node_type==PathNodeType.COST_SELECTION:valid=count==self.count_limit
        random=n.random_kind in {'draw','peek','prize'}
        if random:
            valid=valid and self.session.combination_possible(values)
        for cid,spin in self.spins.items():
            limit=self.session.quantity_limit(cid,values,self.choice_data[cid]['maximum']) if random else min(self.choice_data[cid]['maximum'],self.count_limit-count+values[cid])
            spin.setMaximum(max(values[cid],limit));self.plus_buttons[cid].setEnabled(values[cid]<limit);self.minus_buttons[cid].setEnabled(values[cid]>0)
        text=f'已指定 {count}／{self.count_limit} 張'
        if random and count<=self.count_limit:text+=f'；其他卡牌 {self.count_limit-count} 張（保留未知身分）'
        if random and not self.spins:text='全部為其他卡牌'
        if not valid:text+='\n此組合不符合牌庫內容、已知順序或本次張數，請調整。'
        if n.node_type==PathNodeType.COST_SELECTION and count<self.count_limit:text+=f'\n尚需選擇 {self.count_limit-count} 張棄牌。'
        self.total.setText(text);self._updating_counts=False
        self.choose.setEnabled(valid and not self.stale);self.evaluate_action.setEnabled(valid and not self.stale)
    def transform_selection(self,session):
        n=self.session.current
        if n.random_kind in {'draw','peek','prize'}:
            values={cid:spin.value() for cid,spin in self.spins.items()};complete=self.full.isChecked();return lambda s:s.draw(values,complete)
        if n.node_type==PathNodeType.SELECTION:
            picks=[cid for cid,spin in self.spins.items() for _ in range(spin.value())];return lambda s:s.select(picks)
        if n.node_type==PathNodeType.COST_SELECTION:
            values={cid:spin.value() for cid,spin in self.spins.items()};return lambda s:s.choose_cost(values)
        item=self.actions.currentItem()
        if not item:raise ValueError('請先選擇行動或觀察結果。')
        selected=deepcopy(item.data(Qt.ItemDataRole.UserRole))
        if n.node_type==PathNodeType.TARGET_SELECTION:return lambda s:s.choose_target(selected)
        if n.random_kind=='inspection':return lambda s:s.observe(selected)
        return lambda s:s.act(selected)
    def confirm(self):
        if not self.session or self.busy or self.w.busy:return
        try:
            item=self.actions.currentItem();payload=item.data(Qt.ItemDataRole.UserRole) if item else None
            key=json.dumps([self.session.current_id,self.session.current.node_type.value,self.full.isChecked(),{k:v.value() for k,v in self.spins.items()},payload],sort_keys=True,ensure_ascii=False)
            self.transformed(self.transform_selection(self.session),key)
        except ValueError as exc:self.w.show_error(exc)
    def preview(self):
        if not self.session:return
        try:
            transform=self.transform_selection(self.session);session=self.session.fork();old=session.current_id;samples=self.samples.value()
            def task(cancel):
                transform(session);session.evaluate(samples,cancel);session.go(old);return session
            def finished():
                node=list(self.session.nodes.values())[-1];r=node.analysis or {}
                rate=lambda h:percent(r.get(h)) if h in self.session.horizon.deadlines else '未分析'
                self.notes.setPlainText('已評估所選行動／結果（未切換目前節點）。\n後續本回合：'+rate('current_turn')+'\n下回合：'+rate('next_turn_end')+'\n截至下回合：'+rate('cumulative')+'\n可由歷史節點查看；隨機結果不能當成可主動選擇的策略。')
            self.start(task,finished)
        except ValueError as exc:self.w.show_error(exc)

    def show_catalog(self):
        if not self.session or self.stale:return
        session=self.session.fork()
        def task(cancel):
            if cancel():raise InterruptedError('分支分析已取消。')
            session._ui_catalog=session.branch_catalog(limit=20,cancel=cancel);return session
        self.start(task,self.catalog_dialog)
    def catalog_dialog(self):
        catalog=self.session._ui_catalog;dialog=QDialog(self);dialog.setWindowTitle('互斥抽牌分支（未列出的身分仍保留不確定性）');dialog.resize(850,600);layout=QVBoxLayout(dialog)
        coverage=QLabel();coverage.setWordWrap(True);layout.addWidget(coverage)
        table=QTableWidget(0,3);table.setHorizontalHeaderLabels(['抽牌結果','發生機率','後續成功率']);table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);table.setWordWrap(True);layout.addWidget(table)
        def fill(data):
            from .desktop_layout import RateItem
            self.catalog=data;table.setSortingEnabled(False);table.setRowCount(len(data['rows']));cards=self.session.current.particles[0].state.deck.cards
            for i,row in enumerate(data['rows']):
                label='、'.join(cards[k].name+f' ×{q}' for k,q in row['specified'].items() if q) or '沒有列出的重要卡'
                label+=f"；其他未指定身分 {row['other']} 張"
                item=QTableWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,row['specified']);table.setItem(i,0,item)
                value=RateItem(percent(float(row['probability'])));value.setData(Qt.ItemDataRole.UserRole,float(row['probability']));table.setItem(i,1,value)
                analysis=next((self.session.nodes[k].analysis for k in reversed(self.session.current.children_ids) if self.session.nodes[k].outcome.get('constraints')==row['specified'] and self.session.nodes[k].analysis),None)
                rate=RateItem(percent(analysis.get('selected')) if analysis else '尚未評估');rate.setData(Qt.ItemDataRole.UserRole,analysis.get('selected') if analysis and analysis.get('selected') is not None else -1)
                table.setItem(i,2,rate)
            table.resizeRowsToContents();table.setSortingEnabled(True)
            coverage.setText('已列機率覆蓋：'+percent(float(data['coverage']))+('；已列完整分布。' if data['complete'] else '；目前僅列部分分支，剩餘機率未被刪除。')+'\n各列皆為列出卡牌的精確張數（含未顯示的零張條件），互不重疊。')
        fill(catalog)
        more=QPushButton('顯示更多／完整分支（上限20000組候選）');layout.addWidget(more)
        # Re-expansion also uses the background worker, never a blocking GUI loop.
        def expand():
            dialog.accept();session=self.session.fork()
            def task(cancel):
                session._ui_catalog=session.branch_catalog(full=True,cancel=cancel);return session
            self.start(task,self.catalog_dialog)
        more.clicked.connect(expand)
        evaluate=QPushButton('評估所選分支（保留目前節點）');layout.addWidget(evaluate)
        def evaluate_selected():
            if table.currentRow()<0:return
            values=table.item(table.currentRow(),0).data(Qt.ItemDataRole.UserRole);dialog.accept()
            session=self.session.fork();old=session.current_id;samples=self.samples.value()
            def task(cancel):session.draw(values);session.evaluate(samples,cancel);session.go(old);return session
            self.start(task,self.catalog_dialog)
        evaluate.clicked.connect(evaluate_selected)
        choose=QPushButton('選擇此結果並重算後續成功率');layout.addWidget(choose)
        def select():
            if table.currentRow()<0:return
            values=table.item(table.currentRow(),0).data(Qt.ItemDataRole.UserRole);dialog.accept();self.transformed(lambda s:s.draw(values))
        choose.clicked.connect(select);dialog.exec()
    def compare(self):
        if not self.session:return
        ids=[item.data(0,Qt.ItemDataRole.UserRole) for item in self.history.selectedItems()]
        if len(ids)<2:self.w.show_error('請在路徑歷史按住Ctrl選擇至少兩個節點。');return
        session=self.session.fork();samples=self.samples.value()
        def task(cancel):
            for node_id in ids:session.evaluate(samples,cancel,node_id)
            return session
        self.start(task,lambda:self.comparison_dialog(ids))
    def comparison_dialog(self,ids):
        dialog=QDialog(self);dialog.setWindowTitle('假設分支比較');dialog.resize(1000,520);layout=QVBoxLayout(dialog)
        note=QLabel('隨機抽牌結果不是玩家可主動選擇的策略；比較的是這些結果發生後的條件成功率。');note.setWordWrap(True);layout.addWidget(note)
        table=QTableWidget(len(ids),8);table.setHorizontalHeaderLabels(['節點','路徑率','本回合','下回合','累積','支援者可用','手牌／牌庫','預期資源消耗']);table.setWordWrap(True)
        for row,node_id in enumerate(ids):
            node=self.session.nodes[node_id];summary=self.session.state_summary(node);analysis=node.analysis or {}
            rate=lambda h:percent(analysis.get(h)) if h in self.session.horizon.deadlines else '未分析'
            values=[node.description,percent(float(node.cumulative_probability)),rate('current_turn'),rate('next_turn_end'),rate('cumulative'),
                '是' if summary['supporter_available'] else '否','／'.join(map(str,summary['hand_sizes']))+' 張手牌；'+'／'.join(map(str,summary['deck_sizes']))+' 張牌庫',resource_text(analysis.get('resources',{}))]
            for col,value in enumerate(values):table.setItem(row,col,QTableWidgetItem(value))
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);table.resizeRowsToContents();layout.addWidget(table);dialog.exec()
    def save(self):
        if self.session:self.w.write_file('儲存獨立假設路徑','JSON (*.json)',json.dumps(self.session.to_dict(),ensure_ascii=False,indent=2))
    def load(self):
        path,_=QFileDialog.getOpenFileName(self,'載入獨立假設路徑','','JSON (*.json)')
        if not path:return
        def task(cancel):return PathSession.from_dict(json.loads(Path(path).read_text(encoding='utf-8-sig')))
        self.start(task,allow_stale=True)
    def apply(self):
        if not self.session or self.stale:return
        if self.w.busy:self.w.show_error('請先完成或取消原機率分析，再套用公開牌局狀態。');return
        ok,reason=self.session.can_apply()
        if not ok:self.w.show_error(reason);return
        if self.w.state.to_dict()!=self.session.original:self.w.show_error('實際牌局已改變，請以目前牌局重新建立路徑。');return
        if QMessageBox.question(self,'套用已確認結果','將已確認的公開手牌、場面及使用狀態套用至實際牌局？隱藏牌序及未知獎賞不會被當作已知；可復原。')!=QMessageBox.StandardButton.Yes:return
        try:
            applied=self.session.apply_state();self.w.commit(applied)
            self.w.context_turn.setValue(applied.rule_context.get('turn',1));self.w.context_first.setCurrentIndex(int(applied.rule_context.get('first_player',False)))
            self.w.context_supporter.setChecked(applied.rule_context.get('supporter_used',False))
            self.notes.setPlainText('已套用確認的公開狀態，可由編輯→復原還原。')
        except ValueError as exc:self.w.show_error(exc)

    def confirm_hand(self):
        if not self.session:return
        if not self.session.state_summary()['unknown_hand']:self.w.show_error('目前手牌身分已完整確認。');return
        dialog=QDialog(self);dialog.setWindowTitle('確認目前完整手牌');dialog.resize(600,550);layout=QVBoxLayout(dialog)
        hint=QLabel('填入目前完整手牌張數。只會條件化目前可能牌況，不會任意新增卡牌或修改原牌局。');hint.setWordWrap(True);layout.addWidget(hint)
        table=QTableWidget(0,2);table.setHorizontalHeaderLabels(['卡牌','總張數']);table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);layout.addWidget(table)
        summary=self.session.state_summary();cards=self.session.current.particles[0].state.deck.cards;spins={}
        for cid in cards:
            maximum=max(p.state.zones['hand'].get(cid,0) for p in self.session.current.particles)
            if not maximum:continue
            row=table.rowCount();table.insertRow(row);table.setItem(row,0,QTableWidgetItem(cards[cid].name))
            spin=QSpinBox();spin.setRange(summary['known_hand'].get(cid,0),maximum);spins[cid]=spin;table.setCellWidget(row,1,spin)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            counts={k:spin.value() for k,spin in spins.items()};self.transformed(lambda s:s.refine_hand(counts))

    def known_order(self):
        dialog=QDialog(self);dialog.setWindowTitle('分析用的已知牌庫順序');dialog.resize(600,450);layout=QVBoxLayout(dialog)
        hint=QLabel('只輸入玩家已合法得知的順序。頂端由第一張開始；底端依靠近牌庫中段至最底張排列。設定會讓統計與路徑一同失效；重新分析時共用此順序，洗牌後失效。');hint.setWordWrap(True);layout.addWidget(hint)
        choose=QComboBox();cards=self.w.state.deck.cards
        for cid,c in cards.items():choose.addItem(c.name,cid)
        layout.addWidget(choose);top=list(self.w.state.rule_context.get('known_deck_top',[]));bottom=list(self.w.state.rule_context.get('known_deck_bottom',[]));preview=QLabel();preview.setWordWrap(True)
        def refresh():preview.setText('頂端：'+' → '.join(cards[cid].name for cid in top)+'\n底端：'+' → '.join(cards[cid].name for cid in bottom))
        for title,target in [('新增到頂端順序',top),('新增到底端順序',bottom)]:
            button=QPushButton(title);button.clicked.connect(lambda _,target=target:(target.append(choose.currentData()),refresh()));layout.addWidget(button)
        clear=QPushButton('清空順序');clear.clicked.connect(lambda:(top.clear(),bottom.clear(),refresh()));layout.addWidget(clear);layout.addWidget(preview);refresh()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            state=self.w.state.clone();state.rule_context['known_deck_top']=top;state.rule_context['known_deck_bottom']=bottom
            try:self.w.commit(state);self.known_top=top;self.known_bottom=bottom
            except ValueError as exc:self.w.show_error(exc)
