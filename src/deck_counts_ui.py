import random,secrets
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QCheckBox,QSpinBox,QDialogButtonBox,QMessageBox


class DeckCountsDialog(QDialog):
    def __init__(self,parent,state,ids):
        super().__init__(parent);self.state=state
        self.setWindowTitle('設定牌庫張數／卡獎張數');self.resize(740,420)
        layout=QVBoxLayout(self)
        hint=QLabel('勾選已確認的卡。牌庫與卡獎張數會互相換算，已在手牌、場上、棄牌及已知獎賞的卡不重複計入。\n確認後會依條件重新配置隱藏牌庫／獎賞，保留公開場面、回合與已使用紀錄；可復原。')
        hint.setWordWrap(True);layout.addWidget(hint)
        self.reset_other=QCheckBox('其他卡牌改為未知（另試卡獎情境）')
        self.reset_other.setVisible(bool(set(state.known_deck_counts)-set(ids)))
        self.reset_other.setToolTip('保留本次勾選輸入，其他已查看或已輸入的張數不再作為條件；確認後可復原。')
        layout.addWidget(self.reset_other)
        self.ids=sorted(ids);self.rows={}
        table=QTableWidget(len(self.ids),4);table.setHorizontalHeaderLabels(['已確認／版本','尚未分配','牌庫內','卡獎（含已知）'])
        table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table=table;self.busy=False
        for row,cid in enumerate(self.ids):
            card=state.deck.cards[cid];remaining=state.pool()[cid]
            known_prize=state.zones['prize'].get(cid,0)
            check=QCheckBox(card.name+' ['+cid+']');check.setChecked(cid in state.known_deck_counts)
            deck=QSpinBox();prize=QSpinBox();deck.setRange(max(0,remaining-state.unknown_prizes),min(remaining,state.deck_size()));prize.setRange(known_prize+max(0,remaining-state.deck_size()),known_prize+min(remaining,state.unknown_prizes))
            deck.setValue(state.known_deck_counts.get(cid,remaining));prize.setValue(known_prize+remaining-deck.value())
            self.rows[cid]=(check,deck,prize,remaining)
            table.setCellWidget(row,0,check);table.setItem(row,1,QTableWidgetItem(str(remaining)))
            table.setCellWidget(row,2,deck);table.setCellWidget(row,3,prize)
            deck.valueChanged.connect(lambda value,key=cid:self.update_pair(key,True,value))
            prize.valueChanged.connect(lambda value,key=cid:self.update_pair(key,False,value))
            check.toggled.connect(lambda enabled,key=cid:self.enable_row(key,enabled))
            self.enable_row(cid,check.isChecked())
        layout.addWidget(table)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def enable_row(self,cid,enabled):
        check,deck,prize,_=self.rows[cid];deck.setEnabled(enabled);prize.setEnabled(enabled)

    def update_pair(self,cid,from_deck,value):
        if self.busy:return
        self.busy=True
        check,deck,prize,remaining=self.rows[cid]
        known=self.state.zones['prize'].get(cid,0)
        if from_deck:prize.setValue(known+remaining-value)
        else:deck.setValue(known+remaining-value)
        self.busy=False

    def value(self):
        if self.state.training and self.state.training.get('pending_search'):raise ValueError('請先完成待處理的檢索，再設定牌庫／卡獎張數。')
        candidate=self.state.clone()
        if self.reset_other.isChecked():candidate.known_deck_counts={}
        for cid,(check,deck,prize,remaining) in self.rows.items():
            if check.isChecked():
                if deck.value()+prize.value()-self.state.zones['prize'].get(cid,0)!=remaining:raise ValueError('牌庫與卡獎張數無法滿足尚未分配的數量。')
                candidate.known_deck_counts[cid]=deck.value()
            else:candidate.known_deck_counts.pop(cid,None)
        candidate.validate()
        if candidate.known_deck_counts==self.state.known_deck_counts:return candidate
        if candidate.training:
            from .effect_probability import sample_world
            old=candidate.training.copy()
            candidate.training.update(search_observed=False,full_deck_observed=False,
                                      deck_knowledge_source='manual_constraints' if candidate.known_deck_counts else 'unknown_reset')
            candidate=sample_world(candidate,random.Random(secrets.randbits(64)))
            candidate.training['mulligans']=old.get('mulligans',0)
            candidate.training['log']=old.get('log',[])+['依牌庫／卡獎已知張數重新配置隱藏牌庫。']
            candidate.training.update(search_observed=False,full_deck_observed=False,
                                      deck_knowledge_source='manual_constraints' if candidate.known_deck_counts else 'unknown_reset')
        return candidate

    def accept(self):
        try:self.candidate=self.value()
        except ValueError as exc:QMessageBox.warning(self,'張數設定不成立',str(exc));return
        super().accept()
