"""Card-table view sharing the same state and history as deck management."""
import json
import uuid
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QScrollArea, QDialog, QFormLayout, QComboBox, QSpinBox, QDialogButtonBox,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,QToolButton,QMenu)
from .models import BOARD_SLOTS
from .training import effect_key, eligible_targets, apply_effect
from .advanced_effects import SEARCH_KEYS, top_pokemon, ability_key, field_slots, blocked
from .dragdrop_ui import DragCardButton, CardDropFrame

AREAS = {'deck': '牌庫', 'hand': '手牌', **BOARD_SLOTS, 'discard': '棄牌堆',
         'prize': '已知獎賞', 'lost': '放逐／其他', 'unassigned': '未定位的場上卡'}


class CountDialog(QDialog):
    def __init__(self, parent, state, area='hand'):
        super().__init__(parent)
        self.state, self.area = state, area
        self.setWindowTitle('設定手牌' if area == 'hand' else '設定剩餘獎賞卡')
        self.resize(660, 580)
        layout = QVBoxLayout(self)
        hint = QLabel('填入目前持有的總張數。確認後一次更新，取消不會改動牌局。')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜尋卡名或版本')
        self.search.textChanged.connect(self.filter)
        layout.addWidget(self.search)
        self.ids = list(state.deck.cards)
        self.table = QTableWidget(len(self.ids), 3)
        self.table.setHorizontalHeaderLabels(['卡牌／版本', '可分配上限', '目前張數'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.spins = {}
        for row, cid in enumerate(self.ids):
            c = state.deck.cards[cid]
            limit = state.deck.counts[cid]-sum(z.get(cid, 0) for key, z in state.zones.items() if key != area)
            self.table.setItem(row, 0, QTableWidgetItem(f'{c.name}  [{cid}]'))
            self.table.setItem(row, 1, QTableWidgetItem(str(limit)))
            spin = QSpinBox()
            spin.setRange(0, limit)
            spin.setValue(state.zones[area].get(cid, 0))
            spin.valueChanged.connect(self.update_total)
            self.spins[cid] = spin
            self.table.setCellWidget(row, 2, spin)
            self.table.setRowHeight(row, 36)
        layout.addWidget(self.table, 1)
        self.unknown = None
        if area == 'prize':
            row = QHBoxLayout()
            row.addWidget(QLabel('尚不知道內容的獎賞卡'))
            self.unknown = QSpinBox()
            self.unknown.setRange(0, 6)
            self.unknown.setValue(state.unknown_prizes)
            self.unknown.valueChanged.connect(self.update_total)
            row.addWidget(self.unknown)
            row.addStretch()
            layout.addLayout(row)
        self.total = QLabel()
        self.total.setObjectName('handTotal')
        layout.addWidget(self.total)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.update_total()

    def filter(self, query):
        for row, cid in enumerate(self.ids):
            self.table.setRowHidden(row, query.casefold() not in f'{self.state.deck.cards[cid].name} {cid}'.casefold())

    def update_total(self, *_):
        count = sum(spin.value() for spin in self.spins.values())
        if self.area == 'hand':
            self.total.setText(f'手牌合計  {count} 張')
        else:
            hidden = self.unknown.value() if self.unknown else 0
            self.total.setText(f'已知 {count} 張 ＋ 未知 {hidden} 張 ＝ 剩餘獎賞 {count+hidden} 張')

    def value(self):
        candidate = self.state.clone()
        candidate.zones[self.area] = {cid: spin.value() for cid, spin in self.spins.items() if spin.value()}
        if self.area=='hand':
            for cid in candidate.known_deck_counts:
                candidate.known_deck_counts[cid]-=candidate.zones['hand'].get(cid,0)-self.state.zones['hand'].get(cid,0)
        if self.unknown:
            candidate.unknown_prizes = self.unknown.value()
        candidate.clear_stale_training()
        candidate.validate(False)
        return candidate


class TransferDialog(QDialog):
    def __init__(self, parent, state, source='deck', destination='hand', cid=None):
        super().__init__(parent)
        self.state = state
        self.setWindowTitle('移動卡牌／更新實際牌局')
        self.resize(530, 280)
        form = QFormLayout(self)
        self.source, self.destination, self.card = QComboBox(), QComboBox(), QComboBox()
        for key, name in AREAS.items():
            self.source.addItem(name, key)
            self.destination.addItem(name, key)
        self.source.setCurrentIndex(self.source.findData(source))
        self.destination.setCurrentIndex(self.destination.findData(destination))
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 60)
        form.addRow('從哪裡', self.source)
        form.addRow('移到哪裡', self.destination)
        form.addRow('卡牌', self.card)
        form.addRow('張數', self.quantity)
        hint = QLabel('用來記錄已發生的抽牌、出牌或更正輸入；不會自動判斷行動是否合法。')
        hint.setWordWrap(True)
        form.addRow(hint)
        self.source.currentIndexChanged.connect(self.update_cards)
        self.card.currentIndexChanged.connect(self.update_limit)
        self.destination.currentIndexChanged.connect(self.update_limit)
        self.update_cards()
        if cid:
            self.card.setCurrentIndex(self.card.findData(cid))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_cards(self, *_):
        self.card.clear()
        for cid, count in self.state.area_counts(self.source.currentData()).items():
            if count:
                self.card.addItem(f'{self.state.deck.cards[cid].name}  [{cid}]  ×{count}', cid)
        self.update_limit()

    def update_limit(self, *_):
        count = self.state.area_counts(self.source.currentData()).get(self.card.currentData(), 0)
        if self.source.currentData() == 'deck':
            count = min(count, self.state.deck_size())
        cid = self.card.currentData()
        if cid and self.destination.currentData() in BOARD_SLOTS and self.destination.currentData() != 'stadium' and self.state.deck.cards[cid].kind in {'basic_pokemon', 'pokemon'}:
            count = min(count, 1)
        self.quantity.setRange(1, max(1, count))

    def value(self):
        return self.state.transfer(self.card.currentData(), self.source.currentData(), self.destination.currentData(), self.quantity.value())


class AreaFrame(CardDropFrame):
    def __init__(self, title, callback, compact=False):
        super().__init__()
        self.setObjectName('playArea')
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 8, 10, 8)
        row = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName('areaTitle')
        row.addWidget(self.title, 1)
        add = QPushButton('＋')
        add.setFixedWidth(34)
        add.setToolTip('把卡牌移到此處')
        add.clicked.connect(callback)
        row.addWidget(add)
        self.layout.addLayout(row)
        self.content = QVBoxLayout()
        self.content.setSpacing(3)
        self.layout.addLayout(self.content, 1)
        self.setMinimumHeight(80 if compact else 105)

    def render(self, state, counts, on_card, area=None, token=None, on_ability=None):
        while self.content.count():
            item = self.content.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not any(counts.values()):
            empty = QLabel('空位')
            empty.setObjectName('emptyArea')
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.content.addWidget(empty)
        stack = state.pokemon_stack(area) if area in BOARD_SLOTS and area != 'stadium' else []
        for cid, count in counts.items():
            if count:
                card = state.deck.cards[cid]
                if cid in stack[:-1]:
                    continue
                b = DragCardButton(f'{card.name}  ×{count}', cid, area, token) if token else QPushButton(f'{card.name}  ×{count}')
                b.setObjectName('fieldCard')
                b.setToolTip(f'{cid}\n拖到使用區發動特性；拖動最上層寶可夢可整組調整場面，不會自動支付撤退代價\n{card.effect_text}')
                b.clicked.connect(lambda _, key=cid: on_card(key))
                key = ability_key(card)
                if key and area in BOARD_SLOTS and area != 'stadium' and top_pokemon(state,area) == cid and on_ability:
                    row_widget = QWidget()
                    row_layout = QHBoxLayout(row_widget)
                    row_layout.setContentsMargins(0,0,0,0)
                    row_layout.setSpacing(4)
                    row_layout.addWidget(b,1)
                    ability = QPushButton('特性')
                    ability.setObjectName(f'ability_{area}_{cid}')
                    ability.setFixedWidth(54)
                    title = {'moon_cycle':'月光循環','teal_dance':'碧草之舞','flip_script':'扭轉乾坤','syrup_supply':'熟成充能（附能並恢復HP）','meow_catch':'殺手鐧捕捉'}[key]
                    reason = ''
                    t = state.training
                    if not t or not t['turn']: reason = '請先測起手並開始回合。'
                    elif t.get('game_over'): reason = '此測試牌局已結束。'
                    elif t.get('_path_ended'): reason = '本回合已結束，請開始下個回合。'
                    elif t.get('pending_search'): reason = '請先完成待處理的檢索。'
                    elif blocked(state,cid): reason = '火箭隊的監視塔使此特性失效。'
                    elif key in {'teal_dance','flip_script','syrup_supply'}:
                        from .zone_effects import ability_status
                        reason=ability_status(state,area)
                    elif t.get('abilities_used',{}).get('moon_cycle' if key == 'moon_cycle' else 'killer'):
                        reason = '本回合的共享特性次數已使用。'
                        ability.setText('已用')
                    elif key == 'meow_catch' and t.get('bench_trigger') != {'cid':cid,'slot':area,'turn':t['turn']}:
                        reason = '只能在自己回合從手牌放入備戰區的當下使用。'
                    elif key == 'moon_cycle':
                        if not any(state.deck.cards[top_pokemon(state,s)].name == '太陽岩' for s in field_slots(state)):
                            reason = '場上需要太陽岩。'
                        elif not any(q and state.deck.cards[k].kind == 'basic_energy' and state.deck.cards[k].basic_energy_type == '鬥' for k,q in state.zones['hand'].items()):
                            reason = '手牌需要一張基本鬥能量。'
                        elif state.deck_size() == 0: reason = '牌庫沒有卡可抽。'
                    ability.setEnabled(not reason)
                    ability.setToolTip(title+'\n'+(reason or '點此使用這隻寶可夢的特性。'))
                    ability.clicked.connect(lambda _, card_id=cid: on_ability(card_id))
                    row_layout.addWidget(ability)
                    self.content.addWidget(row_widget)
                else:
                    self.content.addWidget(b)
                if len(stack) > 1 and cid == stack[-1]:
                    label = QLabel('進化前：'+' → '.join(state.deck.cards[k].name for k in stack[:-1]))
                    label.setWordWrap(True)
                    label.setObjectName('cardVersion')
                    self.content.addWidget(label)


class BattlefieldView(QWidget):
    move_requested = Signal(str, str, object)
    edit_requested = Signal(str)
    hand_delta_requested = Signal(str, int)
    opening_requested = Signal()
    training_action = Signal(str)
    effects_requested = Signal()
    ability_requested = Signal(str,str)
    card_dropped = Signal(str, str, str)

    def __init__(self):
        super().__init__()
        self.state = None
        self.drag_token = uuid.uuid4().hex
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 0)
        actions = QHBoxLayout()
        self.hand_badge = QLabel('手牌 0 張')
        self.hand_badge.setObjectName('handTotal')
        actions.addWidget(self.hand_badge)
        self.use_zone = CardDropFrame()
        self.use_zone.setObjectName('useZone')
        self.use_zone.setMinimumWidth(300)
        self.use_zone.setMaximumHeight(38)
        use_layout = QVBoxLayout(self.use_zone)
        use_layout.setContentsMargins(8,4,8,4)
        self.use_label = QLabel('拖訓練家卡到此處使用')
        self.use_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        use_layout.addWidget(self.use_label)
        self.pending_search_button = QPushButton('繼續尚未完成的檢索')
        self.pending_search_button.setStyleSheet('padding: 2px 8px;')
        self.pending_search_button.clicked.connect(lambda _: self.effects_requested.emit())
        self.pending_search_button.hide()
        use_layout.addWidget(self.pending_search_button)
        self.configure_drop(self.use_zone, 'use')
        actions.addWidget(self.use_zone)
        actions.addStretch()
        hand_menu=QToolButton();hand_menu.setText('手牌／獎賞');hand_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        hand_choices=QMenu(hand_menu);hand_menu.setMenu(hand_choices)
        hand_choices.addAction('設定手牌',lambda:self.edit_requested.emit('hand'))
        hand_choices.addAction('設定獎賞',lambda:self.edit_requested.emit('prize'))
        actions.addWidget(hand_menu)
        self.unassigned = QPushButton()
        self.unassigned.clicked.connect(lambda: self.move_requested.emit('unassigned', 'active', None))
        actions.addWidget(self.unassigned)
        outer.addLayout(actions)
        practice = QHBoxLayout()
        self.first_player = QComboBox()
        self.first_player.addItems(['先攻', '後攻'])
        practice.addWidget(self.first_player)
        turn_menu=QToolButton();turn_menu.setText('回合與抽牌');turn_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        turn_choices=QMenu(turn_menu);turn_menu.setMenu(turn_choices)
        turn_choices.addAction('測起手',lambda:self.opening_requested.emit())
        for text, action in [('開始／下個回合', 'turn'), ('抽 1 張', 'draw'), ('取 1 張獎賞', 'prize'), ('查看獎賞', 'reveal')]:
            command=turn_choices.addAction(text)
            command.triggered.connect(lambda checked=False,key=action:self.training_action.emit(key))
        command=turn_choices.addAction('白蕾雅額外取獎並結束回合（條件式）');command.triggered.connect(lambda checked=False:self.training_action.emit('briar_bonus'))
        practice.addWidget(turn_menu)
        self.opening_label = QLabel('尚未測起手')
        self.opening_label.setObjectName('cardVersion')
        practice.addWidget(self.opening_label, 1)
        outer.addLayout(practice)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)
        mat = QWidget()
        mat.setObjectName('playmat')
        scroll.setWidget(mat)
        grid = QGridLayout(mat)
        grid.setSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 5)
        grid.setColumnStretch(2, 1)
        prize = QFrame()
        prize.setObjectName('prizeArea')
        p = QVBoxLayout(prize)
        self.prize_title = QLabel('獎賞卡 0 張')
        self.prize_title.setObjectName('areaTitle')
        p.addWidget(self.prize_title)
        self.prize_faces = QLabel('')
        self.prize_faces.setWordWrap(True)
        self.prize_faces.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prize_faces.setObjectName('prizeFaces')
        p.addWidget(self.prize_faces, 1)
        self.prize_info = QLabel()
        self.prize_info.setWordWrap(True)
        p.addWidget(self.prize_info)
        b = QPushButton('編輯獎賞')
        b.clicked.connect(lambda: self.edit_requested.emit('prize'))
        p.addWidget(b)
        grid.addWidget(prize, 0, 0, 2, 1)
        self.frames = {}
        top = QHBoxLayout()
        for area in ['active', 'stadium']:
            frame = AreaFrame(BOARD_SLOTS[area], lambda _, key=area: self.move_requested.emit('hand', key, None))
            self.frames[area] = frame
            self.configure_drop(frame, area)
            top.addWidget(frame, 2 if area == 'active' else 1)
        grid.addLayout(top, 0, 1)
        bench = QHBoxLayout()
        for i in range(1, 6):
            area = f'bench{i}'
            frame = AreaFrame(BOARD_SLOTS[area], lambda _, key=area: self.move_requested.emit('hand', key, None), True)
            self.frames[area] = frame
            self.configure_drop(frame, area)
            bench.addWidget(frame, 1)
        grid.addLayout(bench, 1, 1)
        right = QVBoxLayout()
        self.deck_label = QLabel()
        self.deck_label.setObjectName('deckStack')
        self.deck_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self.deck_label)
        draw = QPushButton('記錄抽牌')
        draw.clicked.connect(self.record_draw)
        right.addWidget(draw)
        for area in ['discard', 'lost']:
            b = QPushButton()
            b.clicked.connect(lambda _, key=area: self.move_requested.emit(key, 'hand', None))
            setattr(self, f'{area}_button', b)
            right.addWidget(b)
        grid.addLayout(right, 0, 2, 2, 1)
        hand = QFrame()
        hand.setObjectName('handArea')
        h = QVBoxLayout(hand)
        self.hand_title = QLabel()
        self.hand_title.setObjectName('areaTitle')
        h.addWidget(self.hand_title)
        hand_scroll = QScrollArea()
        hand_scroll.setWidgetResizable(True)
        hand_scroll.setMinimumHeight(110)
        hand_scroll.setMaximumHeight(140)
        hand_scroll.setFrameShape(QFrame.Shape.NoFrame)
        hand_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hand_container = QWidget()
        self.hand_row = QHBoxLayout(self.hand_container)
        self.hand_row.setContentsMargins(0, 0, 0, 2)
        self.hand_row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        hand_scroll.setWidget(self.hand_container)
        h.addWidget(hand_scroll)
        outer.addWidget(hand)

    def refresh(self, state):
        self.state = state
        self.drag_token = uuid.uuid4().hex
        total = sum(state.zones['hand'].values())
        self.hand_badge.setText(f'手牌 {total} 張')
        pending = bool(state.training and state.training.get('pending_search'))
        self.use_label.setVisible(not pending)
        self.pending_search_button.setVisible(pending)
        if state.training:
            t = state.training
            self.first_player.setCurrentIndex(0 if t['first_player'] else 1)
            stage = '準備階段' if not t['turn'] else f'自己的第 {t["turn"]} 回合'
            accumulated = sum(entry['mulligans'] for entry in state.opening_history)
            self.opening_label.setText(f'第 {len(state.opening_history)} 次 · 本次重抽 {t["mulligans"]} 次（累計 {accumulated} 次）\n{stage} · ' + ('先攻' if t['first_player'] else '後攻'))
            self.opening_label.setToolTip('\n'.join(t.get('log', [])[-20:]))
        else:
            self.opening_label.setText('尚未測起手' if not state.opening_history else '固定牌庫測試已結束\n可重新測起手')
        self.hand_title.setText(f'我的手牌  ·  {total} 張  ·  {sum(q > 0 for q in state.zones["hand"].values())} 種版本')
        self.deck_label.setText(f'牌庫\n{state.deck_size()} 張')
        known = sum(state.zones['prize'].values())
        self.prize_title.setText(f'獎賞卡 {known+state.unknown_prizes} 張')
        faces = ['已知']*known + ['?']*state.unknown_prizes
        self.prize_faces.setText('\n'.join('  '.join(f'[{face}]' for face in faces[i:i+2]) for i in range(0, len(faces), 2)) if faces else '已取完')
        self.prize_info.setText(f'已知 {known} 張\n未知 {state.unknown_prizes} 張')
        self.discard_button.setText(f'棄牌堆  {sum(state.zones["discard"].values())} 張')
        self.lost_button.setText(f'放逐／其他 {sum(state.zones["lost"].values())} 張')
        pending = sum(state.unassigned_board().values())
        self.unassigned.setText(f'未定位場上卡 {pending} 張')
        self.unassigned.setVisible(pending > 0)
        for area, frame in self.frames.items():
            frame.render(state, state.battlefield[area], lambda cid, key=area: self.move_requested.emit(key, 'discard', cid), area, self.drag_token,
                         lambda cid, key=area: self.ability_requested.emit(key,cid))
        while self.hand_row.count():
            item = self.hand_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not total:
            b = QPushButton('＋ 設定目前手牌\n選擇卡牌並填入張數')
            b.setObjectName('emptyHand')
            b.clicked.connect(lambda: self.edit_requested.emit('hand'))
            self.hand_row.addWidget(b)
        for cid, count in state.zones['hand'].items():
            if not count:
                continue
            c = state.deck.cards[cid]
            tile = QFrame()
            tile.setObjectName('handCard')
            tile.setFixedWidth(152)
            column = QVBoxLayout(tile)
            column.setContentsMargins(9, 7, 9, 7)
            name = DragCardButton(f'{c.name}\n× {count} 張', cid, 'hand', self.drag_token)
            name.setObjectName('handCardName')
            name.setToolTip(f'{cid}\n可拖曳一張到戰鬥場／備戰席；訓練家卡拖到使用區。點一下仍可開啟移動選單。')
            name.clicked.connect(lambda _, key=cid: self.move_requested.emit('hand', 'discard', key))
            column.addWidget(name)
            label = QLabel(c.mark + '  ·  ' + (c.number or cid))
            label.setObjectName('cardVersion')
            column.addWidget(label)
            controls = QHBoxLayout()
            for text, delta, tip in ([] if state.training is not None else [('−', -1, '更正：將一張移回牌庫'), ('＋', 1, '記錄：再抽到一張此卡')]):
                b = QPushButton(text)
                b.setToolTip(tip)
                if state.training is not None:
                    b.setEnabled(False)
                    b.setToolTip('固定牌庫測試請使用「抽 1 張」；手動指定卡牌會改變隱藏牌庫。')
                b.clicked.connect(lambda _, key=cid, change=delta: self.hand_delta_requested.emit(key, change))
                controls.addWidget(b)
            column.addLayout(controls)
            if state.training is not None:
                hint = QLabel('拖曳放置／使用')
                hint.setObjectName('cardVersion')
                column.addWidget(hint)
            self.hand_row.addWidget(tile)

    def record_draw(self):
        if self.state is not None and self.state.training is not None:
            self.training_action.emit('draw')
        else:
            self.move_requested.emit('deck', 'hand', None)

    def decode_card(self, raw):
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get('token') != self.drag_token or self.state is None:
                return None
            if data.get('source') not in {'hand', *BOARD_SLOTS} or data.get('card_id') not in self.state.deck.cards:
                return None
            if self.state.area_counts(data['source']).get(data['card_id'], 0) < 1:
                return None
            return data
        except (ValueError, TypeError, KeyError):
            return None

    def configure_drop(self, frame, destination):
        frame.decode_drop = self.decode_card
        frame.on_drop = lambda source, cid: self.card_dropped.emit(source, destination, cid)


class EffectDialog(QDialog):
    def __init__(self, parent, state, selected_card=None):
        super().__init__(parent)
        self.state = state
        self.setWindowTitle('使用卡牌效果')
        self.resize(620, 560)
        layout = QVBoxLayout(self)
        self.card = QComboBox()
        for cid, q in state.zones['hand'].items():
            if q and effect_key(state.deck.cards[cid]):
                self.card.addItem(f'{state.deck.cards[cid].name} ×{q} [{cid}]', cid)
        layout.addWidget(self.card)
        self.text = QLabel()
        self.text.setWordWrap(True)
        layout.addWidget(self.text)
        self.target = QComboBox()
        layout.addWidget(QLabel('選擇檢索／回收目標（列表為效果能查看的區域）'))
        layout.addWidget(self.target)
        self.cost = QTableWidget(0, 2)
        self.cost.setHorizontalHeaderLabels(['高級球：另外丟棄兩張手牌', '棄牌張數'])
        self.cost.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.cost.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.cost, 1)
        self.cost_spins = {}
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.card.currentIndexChanged.connect(self.refresh_effect)
        if selected_card:
            self.card.setCurrentIndex(self.card.findData(selected_card))
            self.card.setEnabled(False)
        self.refresh_effect()

    def refresh_effect(self, *_):
        self.target.clear()
        self.cost.setRowCount(0)
        self.cost_spins = {}
        cid = self.card.currentData()
        if cid is None:
            self.text.setText('手牌中沒有目前支援效果的卡牌。')
            return
        card = self.state.deck.cards[cid]
        key = effect_key(card)
        self.text.setText(card.effect_text)
        targets = eligible_targets(self.state, key) if key in {'stretcher','switch'} else {}
        if key in SEARCH_KEYS:
            self.target.addItem('確認使用／支付代價後，再查看牌庫選擇目標。', None)
        for target_id, q in targets.items():
            if key == 'switch':
                self.target.addItem(f'{BOARD_SLOTS[target_id]}：{self.state.deck.cards[top_pokemon(self.state, target_id)].name}', target_id)
            else:
                self.target.addItem(f'{self.state.deck.cards[target_id].name} ×{q} [{target_id}]', target_id)
        self.target.setEnabled(key in {'stretcher','switch'})
        from .shared_effects import program
        p=program(card,'trainer');required=2 if key=='ultra_ball' else p.get('cost',{}).get('discard_hand',0) if p else 0
        self.cost.setVisible(bool(required))
        if required:
            self.cost.setHorizontalHeaderLabels([f'另外丟棄 {required} 張手牌','棄牌張數'])
            for hand_id, q in self.state.zones['hand'].items():
                available = q-(hand_id == cid)
                if available <= 0:
                    continue
                row = self.cost.rowCount()
                self.cost.insertRow(row)
                self.cost.setItem(row, 0, QTableWidgetItem(self.state.deck.cards[hand_id].name + f' [{hand_id}]'))
                spin = QSpinBox()
                spin.setRange(0, min(required, available))
                self.cost.setCellWidget(row, 1, spin)
                self.cost_spins[hand_id] = spin

    def value(self):
        cid=self.card.currentData()
        if cid:
            from .shared_effects import program
            if program(self.state.deck.cards[cid],'trainer'):
                from .rule_engine import RuleEngine
                cost={k:spin.value() for k,spin in self.cost_spins.items() if spin.value()}
                return RuleEngine.execute(self.state,('use_card',cid,{'discard':cost} if cost else {}))
        return apply_effect(self.state, self.card.currentData(),
                            {cid: spin.value() for cid, spin in self.cost_spins.items() if spin.value()},
                            self.target.currentData(),
                            defer_search=bool(self.card.currentData() and effect_key(self.state.deck.cards[self.card.currentData()]) in SEARCH_KEYS))
