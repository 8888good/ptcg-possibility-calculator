"""Small editor for public facts used by verified current-turn effects."""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QLabel,QSpinBox,QCheckBox,QDialogButtonBox
from .models import BOARD_SLOTS
from .current_turn_effects import context

class EffectConditionsDialog(QDialog):
    def __init__(self,parent,state):
        super().__init__(parent);self.state=state;self.setWindowTitle('本回合效果條件');self.resize(540,560)
        outer=QVBoxLayout(self);hint=QLabel('未提供的對手使用條件，依既有設定假設成立。填入實際張數後會依條件限制卡牌；不模擬對手回合或預測招式擊倒。');hint.setWordWrap(True);outer.addWidget(hint)
        form=QFormLayout();outer.addLayout(form);t=context(state);self.values={}
        for key,label,maximum in [('opponent_prizes_remaining','對手剩餘獎賞',6),('opponent_hand_count','對手手牌張數',60),('opponent_deck_count','對手牌庫張數',60)]:
            spin=QSpinBox();spin.setObjectName(key);spin.setRange(-1,maximum);spin.setSpecialValueText('未指定');spin.setValue(t.get(key) if t.get(key) is not None else -1);self.values[key]=spin;form.addRow(label,spin)
        self.ko=QCheckBox('條件式：本回合太晶招式將擊倒對手戰鬥寶可夢');self.ko.setObjectName('tera_knockout_assumed');self.ko.setChecked(t.get('tera_knockout_assumed',False));outer.addWidget(self.ko)
        note=QLabel('白蕾雅須先合法使用。此條件只允許結束回合時額外取1張獎賞，不會額外送一般擊倒獎賞；取完後不能繼續操作。');note.setWordWrap(True);outer.addWidget(note)
        form=QFormLayout();outer.addLayout(form);self.damage={}
        for slot,label in BOARD_SLOTS.items():
            if slot=='stadium':continue
            spin=QSpinBox();spin.setObjectName('damage_'+slot);spin.setRange(0,990);spin.setSingleStep(10);spin.setSuffix(' 傷害');spin.setValue(t.get('damage_by_slot',{}).get(slot,0));self.damage[slot]=spin;form.addRow(label,spin)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);outer.addWidget(buttons)
    def value(self):
        s=self.state.clone();facts={k:spin.value() if spin.value()>=0 else None for k,spin in self.values.items()}
        facts.update(tera_knockout_assumed=self.ko.isChecked(),damage_by_slot={slot:spin.value() for slot,spin in self.damage.items() if spin.value()})
        for key,data in facts.items():
            s.rule_context[key]=data
            if s.training is not None:s.training[key]=data
        s.validate();return s
