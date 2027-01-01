"""Shared condition header and compact, read-only result views."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QToolButton,QLabel,QTextEdit,
    QTableWidget,QTableWidgetItem,QHeaderView,QSizePolicy,QProgressBar,QScrollArea)
from .display_formatters import percent,resource_text,GOALS,HORIZONS
from . import compact_presentation as present

class Fold(QWidget):
    def __init__(self,title,content,opened=False,parent=None):
        super().__init__(parent);layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        self.button=QToolButton();self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.button.setText(title);self.button.setCheckable(True);self.button.setChecked(opened)
        self.content=content;layout.addWidget(self.button);layout.addWidget(content)
        self.button.toggled.connect(self.set_open);self.set_open(opened)
    def set_open(self,value):
        self.content.setVisible(value);self.button.setArrowType(Qt.ArrowType.DownArrow if value else Qt.ArrowType.RightArrow)
    def set_title(self,title):self.button.setText(title)

def readonly(height=None):
    edit=QTextEdit();edit.setReadOnly(True);edit.setMinimumWidth(0)
    if height:edit.setMaximumHeight(height)
    return edit

class ConditionHeader(QWidget):
    def __init__(self):
        super().__init__();layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        heading_row=QHBoxLayout();self.heading=QLabel('本次分析條件');self.heading.setWordWrap(True);self.heading.setObjectName('sectionTitle');heading_row.addWidget(self.heading,1);layout.addLayout(heading_row)
        body=QWidget();body_layout=QVBoxLayout(body);body_layout.setContentsMargins(0,0,0,0)
        self.summary=QLabel('尚未分析。請在「牌局設定」加入實際卡牌及目標。');self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText);body_layout.addWidget(self.summary)
        self.details=readonly(160);self.fold=Fold('完整牌局條件',self.details);body_layout.addWidget(self.fold)
        self.fold.layout().removeWidget(self.fold.button);heading_row.addWidget(self.fold.button)
        self.body_scroll=QScrollArea();self.body_scroll.setWidgetResizable(True);self.body_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.body_scroll.setWidget(body);self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_scroll.setMinimumHeight(65);self.body_scroll.setMaximumHeight(130);layout.addWidget(self.body_scroll)
        body.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.snapshot=None
    def bind(self,snapshot,stale=False):
        self.snapshot=snapshot;self.heading.setText('本次分析條件'+(' · 過期（輸入已變更，請重新分析）' if stale else ''))
        if snapshot:self.summary.setText(snapshot.public_summary());self.details.setPlainText(snapshot.public_details())
    def stale(self):self.bind(self.snapshot,True)

class StatisticsView(QWidget):
    def __init__(self):
        super().__init__();layout=QVBoxLayout(self);layout.setContentsMargins(6,6,6,6);layout.setSpacing(12)
        self.joint=QLabel('尚未分析');self.joint.setObjectName('probability');self.joint.setWordWrap(True);layout.addWidget(self.joint)
        self.chart=QProgressBar();self.chart.setRange(0,10000);self.chart.setTextVisible(False);self.chart.hide();layout.addWidget(self.chart)
        self.basis=QLabel();self.basis.setWordWrap(True);layout.addWidget(self.basis)
        layout.addWidget(QLabel('個別卡牌機率（選取一列查看詳細取得方式）'))
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(['關鍵卡／目標','數量','靠抽','檢索','綜合上手','指定目標','本回合可用／已用'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(self.table.SelectionBehavior.SelectRows);self.table.setEditTriggers(self.table.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(155);self.table.setMaximumHeight(260);self.table.itemSelectionChanged.connect(self.selected);layout.addWidget(self.table)
        self.detail=readonly(250);self.detail_fold=Fold('詳細取得方式',self.detail);layout.addWidget(self.detail_fold)
        self.related=readonly(190);layout.addWidget(Fold('搭配使用的卡牌',self.related))
        self.rules=readonly(220);self.rules_fold=Fold('分析說明與限制',self.rules);layout.addWidget(self.rules_fold)
        self.advanced=readonly(210);self.advanced_fold=Fold('進階運算資訊',self.advanced);layout.addWidget(self.advanced_fold)
        layout.addStretch();self.result=None;self.precision=1;self.show_zero=False;self.show_routes=True

    def bind(self,report,artifact=None,precision=1):
        self.result=report['result'];self.precision=precision;result=self.result
        if not result.get('typed_analysis'):
            self.joint.setText('相容分析結果');self.basis.setText('舊版取得／持有模型；互動式路徑請使用依種類、目標與期限分析。')
            return
        p=result.get('goal_probability');mode=result.get('mode','AND')
        joint_rate=percent(p,precision) if p is not None else '未確認（含未支援效果）' if present.notes(result) else '尚未分析'
        self.joint.setText(('全部條件達成' if mode=='AND' else '任一條件達成')+'　'+joint_rate)
        self.chart.setValue(round(p*10000) if isinstance(p,(int,float)) else 0)
        comparison=result.get('strategy_comparison',{});best=comparison.get('unrestricted_best',{})
        accuracy='已支援規則內完整搜尋' if best.get('is_exact') else '有界策略搜尋／條件式抽樣，目前最佳，尚未證明全域最優'
        self.basis.setText(accuracy+'；各卡牌機率不可相加。期限依每個條件；切換路徑不改變原統計。')
        targets=result.get('targets',[]);self.table.setRowCount(len(targets))
        supporters=any(t.get('category')=='支援者' for t in targets);self.table.setColumnHidden(6,not supporters)
        for row,t in enumerate(targets):
            h=t.get('horizon','current_turn');d=t.get('deadlines',{}).get(h,{})
            def rate(key):
                if d.get('analyzed') is False:return '未分析'
                v=d.get(key)
                return '未確認（含未支援效果）' if v is None and t.get('limitations') else '—' if v is None else percent(v,precision)
            current=t.get('deadlines',{}).get('current_turn',{})
            supporter_rate=lambda key: '未分析' if current.get('analyzed') is False else '未確認' if current.get(key) is None else percent(current[key],precision)
            values=[t.get('name','未確認卡牌')+'\n'+GOALS.get(t.get('goal'),'指定目標')+' · '+HORIZONS.get(h,'指定期限'),
                str(t.get('count',1)),rate('direct_draw'),rate('deck_search'),rate('total_acquisition'),rate('goal_success'),
                supporter_rate('legally_usable')+'／'+supporter_rate('successfully_played') if t.get('category')=='支援者' else '—']
            for col,value in enumerate(values):self.table.setItem(row,col,QTableWidgetItem(value))
        self.table.resizeRowsToContents()
        names={c['card_id']:c['name'] for c in report.get('state',{}).get('deck',{}).get('cards',[])}
        self.related.setHtml(present.useful_cards(result,names,True))
        from .typed_presentation import rules
        self.rules.setPlainText(rules(result))
        self.refresh_advanced(artifact)
        if targets:self.table.selectRow(0)

    def refresh_advanced(self,artifact):
        if not artifact:self.advanced.setPlainText('運算統計未提供。');return
        session=artifact.path_session;nodes=list(session.nodes.values()) if session else []
        info=[n.distribution_info for n in nodes]
        count=lambda k:sum(d.get(k,0) for d in info)
        cache=session.cache.statistics() if session and hasattr(session.cache,'statistics') else {}
        raw=count('input_count');merged=count('merged_count');kept=count('retained_count')
        elapsed=artifact.analysis_metadata.get('elapsed_seconds')
        lines=[f'候選卡況：{raw}；正規化／等價合併後：{merged}；各節點保留合計：{kept}',
            f'最大單節點卡況：{session.max_node_states if session else "未提供"}；超出上限節點：{sum(bool(d.get("resampled")) for d in info)}',
            '合併壓縮率：'+(percent(1-merged/raw) if raw else '未提供'),
            f'快取命中／未命中：{cache.get("hits","未提供")}／{cache.get("misses","未提供")}；命中率：'+(percent(cache.get('hit_rate')) if cache.get('hit_rate') is not None else '未提供'),
            '計算方式：'+(('蒙地卡羅估計；含上限壓縮' if any(d.get('resampled') for d in info) else '蒙地卡羅估計；沒有因上限壓縮') if any(not n.exact for n in nodes) else '可精確列舉的條件分布'),
            '各節點未保留原始質量（不可跨節點相加）：'+('、'.join(percent(d.get('discarded_mass',0)) for d in info if d.get('resampled')) or '無壓縮遺漏'),
            '原始分析耗時：'+(f'{elapsed:.2f} 秒' if elapsed is not None else '未提供')]
        self.advanced.setPlainText('\n'.join(lines))
        accuracy=artifact.probability_report.get('analysis_accuracy',{})
        if accuracy:self.advanced.append(f"策略搜尋只有兩種限制；每種節點預算 {accuracy.get('search_node_limit')}、深度 {accuracy.get('search_depth')}、搜尋秒數 {accuracy.get('search_time_limit')}；分支抽樣最多 {accuracy.get('chance_sample_limit')} 種，邊界備援最多 {accuracy.get('root_fallback_sample_limit')} 次。")

    def selected(self):
        row=self.table.currentRow()
        if self.result and 0<=row<len(self.result.get('targets',[])):
            t=self.result['targets'][row]
            self.detail.setHtml(present.summary({**self.result,'targets':[t]},horizon=t.get('horizon','current_turn'),detailed=True,show_zero=self.show_zero,precision=self.precision,show_routes=self.show_routes))

class StrategyRecommendations(QWidget):
    def __init__(self):
        super().__init__();layout=QVBoxLayout(self);self.panels=[]
        for _ in range(2):
            container=QWidget();box=QVBoxLayout(container);title=QLabel();title.setWordWrap(True);title.setObjectName('sectionTitle')
            probability=QLabel();probability.setObjectName('probability');first=QLabel();first.setWordWrap(True);first.setTextFormat(Qt.TextFormat.PlainText)
            detail=readonly();detail.setMinimumHeight(280)
            for widget in (title,probability,first):box.addWidget(widget)
            box.addWidget(Fold('具體步驟、條件式操作與資源消耗',detail,True));layout.addWidget(container)
            self.panels.append((container,title,probability,first,detail))
        self.comparison=QLabel();self.comparison.setWordWrap(True);layout.addWidget(self.comparison)
        self.rules=readonly(190);layout.addWidget(Fold('分析說明與限制',self.rules))
        self.legacy=readonly();self.legacy.setMinimumHeight(330);self.legacy.hide();layout.addWidget(self.legacy);layout.addStretch()
    def bind(self,result,names):
        from .strategy_presentation import text
        comparison=result.get('strategy_comparison')
        if not comparison:
            for panel,*_ in self.panels:panel.hide()
            self.legacy.show();self.comparison.clear();self.rules.clear();return
        self.legacy.hide()
        for row,key in zip(self.panels,('unrestricted_best','meowth_forbidden_best')):
            container,title,probability,first,detail=row;strategy=comparison[key];container.show()
            title.setText(strategy['title']);probability.setText('目標成功率：'+percent(strategy.get('goal_probability')))
            first.setText('優先行動：'+strategy.get('first_action','尚未確認')+'\n期限：'+HORIZONS.get(strategy.get('analysis_horizon'),'指定期限')+'；'+('精確、已證明最優' if strategy.get('is_exact') else '近似、目前搜尋到的最佳；未證明全域最優'))
            detail.setPlainText(text(strategy,names))
        self.comparison.setText(f"成功率差異：{comparison['probability_difference']*100:+.3f} 個百分點\n預期卡牌消耗差異：{comparison['resource_difference']:+.3f} 張（不限制 − 禁止喵喵ex）"+'\n'+comparison.get('uncertainty_note',''))
        self.rules.setPlainText('\n'.join(result.get('assumptions',[]))+ '\n近似值接近不代表真實機率相同；未因信賴區間重疊宣稱並列。搜尋截斷及抽樣的保守範圍為0–100%，不提供虛假的精確信賴區間。')
