"""Public discard selection before confirming a recovery card's real play."""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QSpinBox,QHeaderView,QDialogButtonBox
from .training import effect_key,eligible_targets
from .rule_engine import RuleEngine

class RecoveryDialog(QDialog):
    def __init__(self,parent,state,cid):
        super().__init__(parent);self.state=state;self.cid=cid;self.key=effect_key(state.deck.cards[cid]);self.maximum=1 if self.key=='stretcher' else 3
        if self.key not in {'stretcher','zone_lana'}:raise ValueError('這張卡不是已核對的夜間擔架或水蓮的照顧。')
        self.setWindowTitle(state.deck.cards[cid].name+'：選擇棄牌區回收卡');self.resize(620,510)
        layout=QVBoxLayout(self);self.hint=QLabel('回收1張寶可夢（包含規則寶可夢）或基本能量。' if self.key=='stretcher' else '回收合計最多3張非規則寶可夢與基本能量。確認後消耗本回合支援者使用權。');self.hint.setWordWrap(True);layout.addWidget(self.hint)
        legal,reason=RuleEngine.legality(state,cid)
        try:choices=eligible_targets(state,self.key) if legal is True else {}
        except ValueError as exc:choices={};reason=str(exc)
        self.choices=choices;self.table=QTableWidget(len(choices),3);self.table.setHorizontalHeaderLabels(['棄牌區卡牌','可回收','選擇張數']);self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.spins={}
        self.table.setEditTriggers(self.table.EditTrigger.NoEditTriggers)
        for row,(key,q) in enumerate(sorted(choices.items(),key=lambda kv:state.deck.cards[kv[0]].name)):
            self.table.setItem(row,0,QTableWidgetItem(state.deck.cards[key].name));self.table.setItem(row,1,QTableWidgetItem(str(q)))
            spin=QSpinBox();spin.setRange(0,min(q,self.maximum));self.table.setCellWidget(row,2,spin);self.spins[key]=spin;spin.valueChanged.connect(self.refresh)
        layout.addWidget(self.table);self.total=QLabel();layout.addWidget(self.total)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);layout.addWidget(self.buttons)
        self.reason=reason if legal is not True else '';self.refresh()
    def refresh(self):
        count=sum(s.value() for s in self.spins.values());valid=bool(self.choices) and count<=self.maximum and (self.key!='stretcher' or count==1)
        self.total.setText(f'已選 {count}／{self.maximum} 張'+('；夜間擔架須選1張。' if self.key=='stretcher' else '')+('\n'+self.reason if self.reason else ''))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
    def value(self):
        picks=[k for k,s in self.spins.items() for _ in range(s.value())]
        if self.key=='stretcher':
            if len(picks)!=1:raise ValueError('夜間擔架須回收恰好1張。')
            return RuleEngine.execute(self.state,('use_card',self.cid,{'target':picks[0]}))
        new=RuleEngine.execute(self.state,('use_card',self.cid,{}))
        from .zone_effects import finish
        return finish(new,picks)
