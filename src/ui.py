import json
import copy
import threading
import os
from dataclasses import asdict
from pathlib import Path
from PySide6.QtCore import Qt, QObject, QThread, Signal, QSize
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem, QSpinBox, QComboBox,
    QLineEdit, QTextEdit, QFileDialog, QMessageBox, QDialog, QFormLayout, QDialogButtonBox,
    QListWidget, QListWidgetItem, QAbstractItemView, QCheckBox, QInputDialog, QHeaderView, QGroupBox)
from .models import Card, Deck, GameState, ZONES, BASIC_ENERGIES
from .auto_support import support_rows,summary_text,support_html
from .importers import import_text, export_csv
from .probability import Target
from .acquisition_probability import analyze_acquisition
from .acquisition_presentation import summary as holding_summary, instructions as holding_instructions, details as holding_details, rules as analysis_rules
from .holding_presentation import summary as combined_summary
from .sequence_presentation import summary as sequence_summary, text as sequence_text
from .order_presentation import summary as order_summary
from .deck_counts_ui import DeckCountsDialog
from .version import APP_VERSION
from .storage import Repository
from .website import import_website
from .battlefield_ui import BattlefieldView, CountDialog, TransferDialog, EffectDialog
from .training import deal_opening, draw_one, begin_turn, take_prize, reveal_prizes, require_training, effect_key, eligible_targets, finish_ultra_search
from .advanced_effects import ability_key, ability_sources, use_ability as resolve_ability, play_hand_to_slot, top_pokemon, tower
from .models import BOARD_SLOTS

STYLE = '''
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


def button(text, callback, primary=False):
    b = QPushButton(text)
    b.clicked.connect(callback)
    if primary:
        b.setObjectName('primary')
    return b


class CardDialog(QDialog):
    def __init__(self, parent, card=None, quantity=1):
        super().__init__(parent)
        self.setWindowTitle('卡牌版本資料（手動提供，尚未官方核驗）')
        self.resize(560, 530)
        form = QFormLayout(self)
        self.fields = {}
        for key, label in [('card_id', '唯一版本 ID'), ('name', '繁體中文卡名'), ('set_id', '系列'),
                           ('number', '卡牌編號'), ('source', '官方資料來源網址'), ('effect_text', '完整效果文字（自動辨識）')]:
            widget = QLineEdit(getattr(card, key, '') if card else '')
            form.addRow(label, widget)
            self.fields[key] = widget
        self.mark = QComboBox()
        self.mark.addItems(['H', 'I', 'J', '無標記（手動基本能量）'])
        if card:
            self.mark.setCurrentIndex(['H', 'I', 'J', ''].index(card.mark))
        form.addRow('賽制標記', self.mark)
        self.kind = QComboBox()
        self.kinds = ['basic_pokemon', 'pokemon', 'trainer', 'special_energy', 'basic_energy']
        self.kind.addItems(['基礎寶可夢', '其他寶可夢', '訓練家', '特殊能量', '手動基本能量'])
        if card:
            self.kind.setCurrentIndex(self.kinds.index(card.kind))
        form.addRow('種類', self.kind)
        self.subtype = QComboBox()
        self.subtype.addItems(['','物品卡','支援者卡','競技場卡','寶可夢道具','基本能量卡','特殊能量卡'])
        if card: self.subtype.setCurrentText(card.subtype)
        form.addRow('卡牌子種類', self.subtype)
        self.energy = QComboBox()
        self.energy.addItems([''] + sorted(BASIC_ENERGIES))
        if card:
            self.energy.setCurrentText(card.basic_energy_type)
        form.addRow('基本能量種類', self.energy)
        self.qty = QSpinBox()
        self.qty.setRange(1, 60)
        self.qty.setValue(quantity)
        form.addRow('牌組張數', self.qty)
        self.ace = QCheckBox('此卡為 ACE SPEC')
        self.ace.setChecked(card.ace_spec if card else False)
        form.addRow(self.ace)
        form.addRow(QLabel('H／I／J 是收錄範圍；不代表已通過指定賽事合法性檢查。'))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def value(self):
        values = {k: w.text().strip() for k, w in self.fields.items()}
        values.update(mark=['H', 'I', 'J', ''][self.mark.currentIndex()], kind=self.kinds[self.kind.currentIndex()],
                      ace_spec=self.ace.isChecked(), basic_energy_type=self.energy.currentText(), subtype=self.subtype.currentText())
        card = Card(**values)
        card.validate()
        return card, self.qty.value()


class Worker(QObject):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, state, targets, current, extra, mode, effects=False, samples=1000, context=None):
        super().__init__()
        self.args = (state, targets, current, extra, mode)
        self.effects, self.samples, self.context = effects, samples, context
        self.cancel_event = threading.Event()

    def run(self):
        try:
            state, targets, _, _, mode = self.args
            self.done.emit(analyze_acquisition(state, targets, mode=mode, effects=self.effects,
                                          samples=self.samples, context=self.context, cancel=self.cancel_event.is_set))
        except Exception as exc:
            self.error.emit(str(exc))


class ImportWorker(QObject):
    done = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    def __init__(self, value, cache_dir):
        super().__init__()
        self.value, self.cache_dir = value, cache_dir
        self.cancel_event = threading.Event()

    def run(self):
        try:
            self.done.emit(import_website(self.value, self.cache_dir, self.cancel_event, self.progress.emit))
        except Exception as exc:
            self.error.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, data_path):
        super().__init__()
        # Qt's offscreen plugin has no system font discovery on Windows.
        # Load installed fonts when needed; never redistribute Windows fonts.
        if os.name == 'nt' and 'Microsoft JhengHei' not in QFontDatabase.families():
            font_dir = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
            for filename in ('msjh.ttc', 'msjhbd.ttc', 'segoeui.ttf'):
                if (font_dir / filename).exists():
                    QFontDatabase.addApplicationFont(str(font_dir / filename))
        self.repo = Repository(data_path)
        self.cache_dir = Path(data_path).parent / 'official-card-cache'
        self.state = GameState(unknown_prizes=0)
        self.undo_stack, self.redo_stack, self.targets = [], [], []
        self.thread = None
        self.report = None
        self.refreshing = False
        self.busy = False
        self.status = QLabel('準備就緒。')
        self.status.setWordWrap(True)
        self.cancel = button('取消目前工作', self.cancel_analysis)
        self.cancel.setEnabled(False)
        self.setWindowTitle(f'PTCG Strategy Assistant {APP_VERSION} · H / I / J')
        self.resize(1280, 840)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 14)
        title = QLabel(f'PTCG 牌組機率研究室 {APP_VERSION}')
        title.setObjectName('title')
        layout.addWidget(title)
        subtitle = QLabel('H / I / J 實體卡範圍  ·  賽前練習與賽後分析  ·  第一階段 MVP')
        subtitle.setObjectName('sub')
        layout.addWidget(subtitle)
        self.metrics = QLabel()
        self.metrics.setObjectName('metrics')
        layout.addWidget(self.metrics)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.build_deck_tab()
        self.build_battle_tab()
        self.build_analysis_tab()
        self.build_help_tab()
        self.refresh()

    def show_error(self, exc):
        QMessageBox.warning(self, '請檢查資料', str(exc))

    def commit(self, candidate):
        from .deck_knowledge import analysis_state
        candidate=analysis_state(candidate)
        candidate.clear_stale_training()
        candidate.validate(False)
        self.undo_stack.append(self.state.clone())
        self.undo_stack = self.undo_stack[-100:]
        self.redo_stack.clear()
        self.state = candidate
        self.invalidate()
        self.refresh()

    def invalidate(self):
        self.report = None
        self.results.setPlainText('狀態或目標已變更，請重新計算。')
        self.paths_view.setPlainText('狀態或目標已變更，請重新計算達成方式。')
        self.details_view.clear()
        self.combined_view.setPlainText('狀態或目標已變更，請重新計算。')
        self.sequence_view.setPlainText('狀態或目標已變更，請重新計算具體路線。')
        self.analysis_rules_view.clear()
        self.order_view.clear()

    def build_battle_tab(self):
        self.battle_page = QWidget()
        layout = QVBoxLayout(self.battle_page)
        self.battle_tab = self.tabs.addTab(self.battle_page, '02  對戰桌面')
        toolbar = QHBoxLayout()
        self.battle_deck_name = QLabel()
        self.battle_deck_name.setTextFormat(Qt.TextFormat.PlainText)
        self.battle_deck_name.setWordWrap(True)
        toolbar.addWidget(self.battle_deck_name, 1)
        for text, callback in [('儲存牌局',self.save_session),('載入牌局',self.load_session),
                               ('匯出牌局',self.export_state),('復原',self.undo),('重做',self.redo)]:
            toolbar.addWidget(button(text,callback))
        layout.addLayout(toolbar)
        self.battlefield_view = BattlefieldView()
        self.battlefield_view.move_requested.connect(self.move_card_dialog)
        self.battlefield_view.edit_requested.connect(self.edit_area_dialog)
        self.battlefield_view.hand_delta_requested.connect(self.adjust_hand)
        self.battlefield_view.opening_requested.connect(self.test_opening)
        self.battlefield_view.training_action.connect(self.training_action)
        self.battlefield_view.effects_requested.connect(self.use_effect)
        self.battlefield_view.ability_requested.connect(self.activate_ability)
        self.battlefield_view.card_dropped.connect(self.drop_card)
        layout.addWidget(self.battlefield_view, 1)

    def go_to_battle(self):
        try:
            self.state.deck.validate()
            self.tabs.setCurrentIndex(self.battle_tab)
        except ValueError as exc:
            self.show_error(exc)

    def build_deck_tab(self):
        page = QWidget()
        self.deck_page = page
        layout = QVBoxLayout(page)
        self.deck_tab = self.tabs.addTab(page, '01  牌組匯入與管理')
        toolbar = QHBoxLayout()
        for text, fn in [('開啟牌組／牌局檔', self.open_file), ('貼上牌組資料', self.paste_data),
                         ('匯出牌組 CSV', self.export_deck), ('檢查完整牌組', self.check_deck)]:
            toolbar.addWidget(button(text, fn))
        toolbar.addStretch()
        toolbar.addWidget(button('使用此牌組 → 對戰桌面', self.go_to_battle, True))
        layout.addLayout(toolbar)
        self.deck_settings = QWidget()
        settings_layout = QVBoxLayout(self.deck_settings)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.deck_settings)
        network = QHBoxLayout()
        self.website_input = QLineEdit()
        self.website_input.setPlaceholderText('台灣官方訓練家分享網址，或三段式牌組代碼')
        network.addWidget(self.website_input, 1)
        network.addWidget(button('從官方網站匯入', self.import_from_website, True))
        settings_layout.addLayout(network)
        support_row=QHBoxLayout()
        self.support_summary=QLabel();self.support_summary.setWordWrap(True)
        support_row.addWidget(self.support_summary,1)
        support_row.addWidget(button('自動辨識結果',self.show_support_report))
        settings_layout.addLayout(support_row)
        row = QHBoxLayout()
        row.addWidget(QLabel('牌組名稱'))
        self.deck_name = QLineEdit()
        self.deck_name.editingFinished.connect(self.rename_deck)
        row.addWidget(self.deck_name, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜尋名稱、版本 ID 或標記')
        self.search.textChanged.connect(self.filter_table)
        row.addWidget(self.search, 2)
        settings_layout.addLayout(row)
        management = QWidget()
        management_layout = QVBoxLayout(management)
        management_layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(management, 1)
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(['卡牌／版本 ID', '標記', '牌組', *ZONES.values(), '未知池', '效果', '來源'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setWordWrap(False)
        self.table.setAlternatingRowColors(False)
        self.table.cellChanged.connect(self.zone_changed)
        management_layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in [('新增卡牌', self.add_card), ('編輯版本／張數', self.edit_card),
                         ('移除卡牌', self.remove_card), ('復原', self.undo), ('重做', self.redo)]:
            row.addWidget(button(text, fn))
        row.addStretch()
        management_layout.addLayout(row)
        hint = QLabel('直接修改區域欄位張數；未知池 = 牌庫 + 未知獎賞。場上欄須包含附加能量、道具及進化堆疊。\n匯入時依完整卡文自動辨識；點「自動辨識結果」查看已支援、部分支援與未支援項目。手動改牌庫／獎賞會結束固定牌庫測試。')
        hint.setWordWrap(True)
        hint.setObjectName('sub')
        management_layout.addWidget(hint)

    def edit_area_dialog(self, area):
        dialog = CountDialog(self, self.state, area)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.commit(dialog.value())
                self.status.setText('已更新手牌張數。' if area == 'hand' else '已更新剩餘獎賞。')
            except ValueError as exc:
                self.show_error(exc)

    def test_opening(self):
        try:
            candidate = deal_opening(self.state, first_player=self.battlefield_view.first_player.currentIndex() == 0)
            self.commit(candidate)
            self.status.setText(candidate.training['log'][-1] + ' 請先配置戰鬥場，再開始回合。')
        except ValueError as exc:
            self.show_error(exc)

    def training_action(self, action):
        handlers = {'turn': begin_turn, 'draw': draw_one, 'prize': take_prize, 'reveal': reveal_prizes}
        try:
            candidate = handlers[action](self.state)
            self.commit(candidate)
            self.status.setText(candidate.training['log'][-1])
        except ValueError as exc:
            self.show_error(exc)

    def complete_search(self):
        pending = self.state.training.get('pending_search')
        if not pending: return
        key = pending.get('key', 'ultra_ball') if isinstance(pending, dict) else 'ultra_ball'
        name = pending.get('name', '高級球') if isinstance(pending, dict) else '高級球'
        targets = eligible_targets(self.state, key)
        ids = [None] + list(targets)
        labels = ['不取得卡牌，重洗牌庫'] + [f'{self.state.deck.cards[cid].name} ×{targets[cid]} [{cid}]' for cid in targets]
        selected, ok = QInputDialog.getItem(self, name+'：選擇目標', '使用已確認；取消會保留代價／使用次數並重洗牌庫。', labels, 0, False)
        target = ids[labels.index(selected)] if ok else None
        self.commit(finish_ultra_search(self.state, target))

    def use_effect(self, selected_card=None):
        try:
            require_training(self.state, allow_pending=True)
            if not self.state.training.get('pending_search'):
                dialog = EffectDialog(self, self.state, selected_card if isinstance(selected_card, str) else None)
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                self.commit(dialog.value())
            self.complete_search()
            self.status.setText(self.state.training['log'][-1])
        except ValueError as exc:
            self.show_error(exc)

    def activate_ability(self, slot=None, cid=None):
        try:
            require_training(self.state)
            if slot is None:
                options = ability_sources(self.state)
                if not options: raise ValueError('場上沒有已支援特性的寶可夢。')
                labels = [f'{BOARD_SLOTS[s]}：{self.state.deck.cards[k].name}' for s,k in options]
                selected, ok = QInputDialog.getItem(self, '使用特性', '選擇場上寶可夢', labels, 0, False)
                if not ok: return
                slot, cid = options[labels.index(selected)]
            if top_pokemon(self.state, slot) != cid:
                raise ValueError('請使用該位置最上層寶可夢的特性。')
            energy = None
            if ability_key(self.state.deck.cards[cid]) == 'moon_cycle':
                ids = [k for k,q in self.state.zones['hand'].items() if q and self.state.deck.cards[k].kind == 'basic_energy' and self.state.deck.cards[k].basic_energy_type == '鬥']
                if not ids: raise ValueError('手牌沒有可丟棄的基本鬥能量。')
                labels = [self.state.deck.cards[k].name+' ['+k+']' for k in ids]
                if len(ids) == 1:
                    energy = ids[0]
                else:
                    selected, ok = QInputDialog.getItem(self, '月光循環', '選擇要棄掉的一張基本鬥能量', labels, 0, False)
                    if not ok: return
                    energy = ids[labels.index(selected)]
            self.commit(resolve_ability(self.state, slot, energy))
            self.complete_search()
        except ValueError as exc:
            self.show_error(exc)

    def drop_card(self, source, destination, cid):
        try:
            if self.busy: raise ValueError('目前正在處理背景工作。')
            if source == destination: raise ValueError('請拖到不同區域。')
            card = self.state.deck.cards[cid]
            if destination == 'use':
                if source == 'hand' and card.subtype == '競技場卡':
                    self.drop_card(source, 'stadium', cid)
                elif source == 'hand':
                    if not effect_key(card): raise ValueError('此卡尚無可操作效果；寶可夢請放到場上，特性則從場上拖到使用區。')
                    self.use_effect(cid)
                else:
                    if source == 'stadium' and tower(card):
                        QMessageBox.information(self, '持續效果', '火箭隊的監視塔已自動使場上無屬性寶可夢失去特性，不需要另行發動。')
                    else:
                        self.activate_ability(source, cid)
                return
            if source == 'hand':
                self.commit(play_hand_to_slot(self.state, cid, destination))
            elif source in BOARD_SLOTS and destination in BOARD_SLOTS:
                if source == 'stadium' or destination == 'stadium': raise ValueError('競技場不能移入寶可夢位置。')
                if card.kind in {'basic_pokemon','pokemon'}:
                    if top_pokemon(self.state, source) != cid: raise ValueError('請拖最上層寶可夢，會連同附加卡整組移動。')
                    new = self.state.clone()
                    new.battlefield[source], new.battlefield[destination] = new.battlefield[destination], new.battlefield[source]
                    if new.training:
                        new.training.pop('bench_trigger', None)
                        for field in ('entered_turn','evolved_turn'):
                            table = new.training.setdefault(field, {})
                            a,b = table.pop(source,None),table.pop(destination,None)
                            if a is not None: table[destination] = a
                            if b is not None: table[source] = b
                        new.training.setdefault('log', []).append('拖曳調整場面位置（未自動支付撤退代價）。')
                    self.commit(new)
                else:
                    if not top_pokemon(self.state, destination): raise ValueError('附加卡請放在有寶可夢的位置。')
                    self.commit(self.state.transfer(cid, source, destination))
            else:
                raise ValueError('無法拖曳到此區域。')
        except (ValueError, KeyError) as exc:
            self.show_error(exc)

    def move_card_dialog(self, source='deck', destination='hand', cid=None):
        dialog = TransferDialog(self, self.state, source, destination, cid)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                if dialog.source.currentData() == 'hand' and dialog.destination.currentData() in BOARD_SLOTS:
                    if dialog.quantity.value() != 1: raise ValueError('請逐張放置場上的卡牌。')
                    self.commit(play_hand_to_slot(self.state, dialog.card.currentData(), dialog.destination.currentData()))
                else:
                    self.commit(dialog.value())
                self.status.setText('已移動卡牌並更新手牌與牌庫張數。')
            except ValueError as exc:
                self.show_error(exc)

    def adjust_hand(self, cid, delta):
        try:
            self.commit(self.state.transfer(cid, 'deck' if delta > 0 else 'hand', 'hand' if delta > 0 else 'deck'))
        except ValueError as exc:
            self.show_error(exc)

    def refresh(self):
        self.refreshing = True
        self.deck_name.setText(self.state.deck.name)
        self.battle_deck_name.setText('目前牌組：'+self.state.deck.name)
        self.ids = list(self.state.deck.cards)
        self.table.setRowCount(len(self.ids))
        pool = self.state.pool()
        audit={row['card_id']:row for row in support_rows(self.state)}
        self.support_summary.setText(summary_text(self.state))
        for row, cid in enumerate(self.ids):
            c = self.state.deck.cards[cid]
            vals = [f'{c.name}\n{cid}', c.mark or '手動能量', self.state.deck.counts[cid],
                    *[self.state.zones[z].get(cid, 0) for z in ZONES], pool[cid], audit[cid]['status'],
                    {'user_provided': '使用者提供', 'official_page': '官方頁面', 'normalized_energy': '能量種類'}[c.data_origin]]
            for col, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if not 3 <= col <= 7:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(f'{c.source}\n{c.retrieved_at}\n{c.effect_text}' if c.source else '未提供官方來源；尚未核驗')
                if col==9:item.setToolTip(audit[cid]['reason'])
                self.table.setItem(row, col, item)
        for row in range(len(self.ids)):
            self.table.setRowHeight(row, 58)
        self.metrics.setText(f'原始牌組  {sum(self.state.deck.counts.values())}   ｜   牌庫  {self.state.deck_size()}   ｜   手牌  {sum(self.state.zones["hand"].values())}   ｜   棄牌  {sum(self.state.zones["discard"].values())}   ｜   獎賞  {sum(self.state.zones["prize"].values()) + self.state.unknown_prizes}')
        self.battlefield_view.refresh(self.state)
        self.effect_context.setEnabled(self.state.training is None)
        self.effect_context.setVisible(self.state.training is None and self.analysis_model.currentIndex() == 0)
        if self.state.training:
            t = self.state.training
            supporter = '已用支援者' if t['supporter_used'] else ('首回合禁用支援者' if t['turn'] == 1 and t['first_player'] else '支援者未用')
            used = t.get('abilities_used', {})
            self.context_hint.setText(f'依目前練習牌局：自己的第 {t["turn"]} 回合，'+('先攻' if t['first_player'] else '後攻')+'；'+supporter+'；月光循環'+('已用' if used.get('moon_cycle') else '未用')+'，殺手鐧'+('已用' if used.get('killer') else '未用')+'。')
        else:
            self.context_hint.setText('手動牌局：請在下方確認回合及已用次數。')
        self.available.clear()
        for cid in self.ids:
            c = self.state.deck.cards[cid]
            self.available.addItem(f'{c.name}  [{cid}]')
        self.targets = [t for t in self.targets if t.ids <= self.state.deck.cards.keys()]
        self.refresh_targets()
        self.filter_table()
        self.refreshing = False

    def filter_table(self):
        query = self.search.text().strip().casefold()
        for row, cid in enumerate(self.ids):
            c = self.state.deck.cards[cid]
            self.table.setRowHidden(row, query not in f'{c.name} {cid} {c.mark}'.casefold())

    def selected_id(self):
        row = self.table.currentRow()
        if row < 0:
            raise ValueError('請先選取卡牌。')
        return self.ids[row]

    def add_card(self):
        self.card_dialog()

    def show_support_report(self):
        dialog=QDialog(self);dialog.setWindowTitle('匯入自動辨識結果');dialog.resize(880,580)
        layout=QVBoxLayout(dialog);view=QTextEdit();view.setReadOnly(True);view.setHtml(support_html(self.state));layout.addWidget(view)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);close.rejected.connect(dialog.reject);layout.addWidget(close)
        dialog.exec()

    def edit_card(self):
        try:
            self.card_dialog(self.selected_id())
        except ValueError as exc:
            self.show_error(exc)

    def card_dialog(self, cid=None):
        d = CardDialog(self, self.state.deck.cards.get(cid), self.state.deck.counts.get(cid, 1))
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            card, qty = d.value()
            new = self.state.clone()
            if card.card_id != cid and card.card_id in new.deck.cards:
                raise ValueError('此版本 ID 已存在，請改用編輯。')
            if cid and cid != card.card_id:
                raise ValueError('已有卡牌的版本 ID 不可更改；請移除後新增。')
            new.deck.cards[card.card_id], new.deck.counts[card.card_id] = card, qty
            self.commit(new)
        except (ValueError, TypeError) as exc:
            self.show_error(exc)

    def remove_card(self):
        try:
            cid = self.selected_id()
            if any(self.state.zones[z].get(cid, 0) for z in ZONES):
                raise ValueError('請先將此卡各區域張數歸零。')
            new = self.state.clone()
            del new.deck.cards[cid]
            del new.deck.counts[cid]
            for zone in new.zones.values():
                zone.pop(cid, None)
            for slot in new.battlefield.values():
                slot.pop(cid, None)
            self.commit(new)
        except ValueError as exc:
            self.show_error(exc)

    def zone_changed(self, row, col):
        if self.refreshing or not 3 <= col <= 7:
            return
        try:
            value = self.table.item(row, col).text()
            if not value.isdecimal():
                raise ValueError('張數須為非負整數。')
            new = self.state.clone()
            new.zones[list(ZONES)[col-3]][self.ids[row]] = int(value)
            self.commit(new)
        except ValueError as exc:
            self.show_error(exc)
            self.refresh()

    def update_prizes(self, value):
        if self.refreshing:
            return
        try:
            new = self.state.clone()
            new.unknown_prizes = value
            self.commit(new)
        except ValueError as exc:
            self.show_error(exc)
            self.refresh()

    def rename_deck(self):
        if self.deck_name.text() != self.state.deck.name:
            new = self.state.clone()
            new.deck.name = self.deck_name.text().strip() or '未命名牌組'
            self.commit(new)

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.state.clone())
            self.state = self.undo_stack.pop()
            self.invalidate()
            self.refresh()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.state.clone())
            self.state = self.redo_stack.pop()
            self.invalidate()
            self.refresh()

    def check_deck(self):
        try:
            self.state.validate()
            QMessageBox.information(self, '基礎驗證通過', '60 張、同名四張、ACE SPEC、基礎寶可夢、H／I／J 範圍與區域守恆檢查通過。\n尚未核對官方卡文、特殊同名限制例外、地區及賽事合法性。')
        except ValueError as exc:
            self.show_error(exc)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '匯入牌組或牌局', '', '牌組資料 (*.json *.csv *.txt);;所有檔案 (*)')
        if path:
            try:
                candidate = import_text(Path(path).read_text(encoding='utf-8-sig'))
                self.commit(candidate)
                self.status.setText('已匯入；請設定區域、未知獎賞與分析目標。')
            except Exception as exc:
                self.show_error(exc)

    def import_from_website(self):
        try:
            from .website import deck_url
            value = deck_url(self.website_input.text())
            self.worker = ImportWorker(value, self.cache_dir)
            self.thread = QThread(self)
            self.worker.moveToThread(self.thread)
            self.thread.started.connect(self.worker.run)
            self.worker.progress.connect(self.status.setText)
            self.worker.done.connect(self.website_done)
            self.worker.error.connect(self.website_error)
            self.worker.done.connect(self.thread.quit)
            self.worker.error.connect(self.thread.quit)
            self.worker.done.connect(self.worker.deleteLater)
            self.worker.error.connect(self.worker.deleteLater)
            self.thread.finished.connect(self.analysis_finished)
            self.set_busy(True)
            self.cancel.setEnabled(True)
            self.status.setText('讀取官方牌組與卡牌標記中…')
            self.thread.start()
        except ValueError as exc:
            self.show_error(exc)

    def website_done(self, state):
        if self.worker.cancel_event.is_set():
            self.website_error('匯入已取消，原牌局未變更。')
            return
        self.commit(state)
        self.status.setText(f'已匯入官方 60 張牌組，{len(state.deck.cards)} 個版本／能量種類。')

    def website_error(self, message):
        self.status.setText('網路匯入未完成，原牌局保持不變。')
        self.show_error(message + '\n可使用 JSON／CSV／文字匯入；不會忽略範圍外卡牌。')

    def paste_data(self):
        d = QDialog(self)
        d.setWindowTitle('貼上 JSON 或含欄位標題的 CSV／Tab 分隔文字')
        d.resize(750, 500)
        box = QVBoxLayout(d)
        edit = QTextEdit()
        edit.setPlaceholderText('card_id,name,quantity,mark,kind\n請提供具體版本資料，格式見使用說明。')
        box.addWidget(edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        box.addWidget(buttons)
        if d.exec() == QDialog.DialogCode.Accepted:
            try:
                self.commit(import_text(edit.toPlainText()))
            except Exception as exc:
                self.show_error(exc)

    def export_state(self):
        self.write_file('匯出完整牌局', 'JSON (*.json)', json.dumps(self.state.to_dict(), ensure_ascii=False, indent=2))

    def export_deck(self):
        self.write_file('匯出牌組（不含區域）', 'CSV (*.csv)', export_csv(self.state.deck))

    def write_file(self, title, file_filter, text):
        path, _ = QFileDialog.getSaveFileName(self, title, '', file_filter)
        if path:
            try:
                Path(path).write_text(text, encoding='utf-8-sig')
                self.status.setText('已儲存：' + path)
            except OSError as exc:
                self.show_error(exc)

    def save_session(self):
        try:
            sid = self.repo.save(self.state)
            self.status.setText(f'牌局已儲存至本地資料庫，紀錄 #{sid}。')
        except Exception as exc:
            self.show_error(exc)

    def load_session(self):
        rows = self.repo.list_sessions()
        if not rows:
            self.show_error('尚無儲存紀錄。')
            return
        choices = [f'#{sid}  {name}  {date}' for sid, name, date in rows]
        selection, ok = QInputDialog.getItem(self, '載入牌局', '選擇紀錄（時間為 UTC）', choices, 0, False)
        if ok:
            try:
                self.commit(self.repo.load(rows[choices.index(selection)][0]))
            except Exception as exc:
                self.show_error(exc)

    def build_analysis_tab(self):
        page = QWidget()
        self.analysis_page = page
        page_layout = QVBoxLayout(page)
        self.analysis_content = QWidget()
        page_layout.addWidget(self.analysis_content, 1)
        layout = QHBoxLayout(self.analysis_content)
        page_layout.addWidget(self.status)
        page_layout.addWidget(self.cancel)
        self.analysis_tab = self.tabs.addTab(page, '03  關鍵牌機率分析')
        left = QVBoxLayout()
        layout.addLayout(left, 1)
        left.addWidget(QLabel('選取一張或多張卡，建立一個條件\n同一條件內多版本／替代卡合併計數。'))
        self.available = QListWidget()
        self.available.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        left.addWidget(self.available, 1)
        form = QFormLayout()
        self.minimum = QSpinBox()
        self.minimum.setRange(1, 60)
        form.addRow('此條件至少需要', self.minimum)
        left.addLayout(form)
        left.addWidget(button('加入目標條件（最多四個）', self.add_target))
        self.target_list = QListWidget()
        self.target_list.setMaximumHeight(215)
        self.target_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        left.addWidget(self.target_list)
        left.addWidget(QLabel('按條件右側的「刪除」即可移除。'))
        right = QVBoxLayout()
        layout.addLayout(right, 2)
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem('全部條件都要達成', 'AND')
        self.mode.addItem('任一條件達成即可', 'OR')
        self.analysis_model = QComboBox()
        self.analysis_model.addItems(['依卡牌種類分開計算抽牌／檢索', '不使用卡牌效果，保留手牌'])
        self.samples = QSpinBox()
        self.samples.setRange(100, 20000)
        self.samples.setSingleStep(500)
        self.samples.setValue(1000)
        model_row = QHBoxLayout()
        model_row.addWidget(self.analysis_model, 1)
        model_row.addWidget(QLabel('試算次數'))
        model_row.addWidget(self.samples)
        form.addRow('分析方式', model_row)
        form.addRow('各條件的關係', self.mode)
        self.mode.currentTextChanged.connect(lambda _: self.invalidate())
        right.addLayout(form)
        self.context_hint = QLabel()
        self.context_hint.setWordWrap(True)
        right.addWidget(self.context_hint)
        self.effect_context = QWidget()
        context_layout = QVBoxLayout(self.effect_context)
        context_layout.setContentsMargins(0, 0, 0, 0)
        context_row = QHBoxLayout()
        context_row.addWidget(QLabel('自己的第幾回合'))
        self.context_turn = QSpinBox()
        self.context_turn.setRange(1, 99)
        context_row.addWidget(self.context_turn)
        self.context_first = QComboBox()
        self.context_first.addItems(['後攻', '先攻'])
        context_row.addWidget(self.context_first)
        self.context_supporter = QCheckBox('已用支援者')
        self.context_moon = QCheckBox('已用月光循環')
        self.context_killer = QCheckBox('已用殺手鐧')
        for widget in (self.context_supporter, self.context_moon, self.context_killer):
            context_row.addWidget(widget)
            widget.toggled.connect(lambda _: self.invalidate())
        context_layout.addLayout(context_row)
        right.addWidget(self.effect_context)
        self.context_turn.valueChanged.connect(lambda _: self.invalidate())
        self.context_first.currentIndexChanged.connect(lambda _: self.invalidate())
        self.samples.valueChanged.connect(lambda _: self.invalidate())
        self.analysis_model.currentIndexChanged.connect(self.analysis_model_changed)
        description = QLabel('設定完成後開始計算；計算規則請查看最後一個「規則說明」頁籤。')
        description.setWordWrap(True)
        description.setObjectName('sub')
        self.analysis_description = description
        right.addWidget(description)
        right.addWidget(button('計算達成機率並比較操作順序', self.start_analysis, True))
        self.results = QTextEdit()
        self.results.setReadOnly(True)
        self.results.setPlainText('匯入完整 60 張牌組、設定牌局及關鍵卡後，即可分析。')
        self.result_tabs = QTabWidget()
        self.result_tabs.addTab(self.results, '機率結果')
        self.combined_view = QTextEdit()
        self.combined_view.setReadOnly(True)
        self.combined_view.setPlainText('完成分析後，可在此查看抽牌、檢索及回收搭配使用的整體結果。')
        self.result_tabs.addTab(self.combined_view, '搭配使用')
        self.paths_view = QTextEdit()
        self.paths_view.setReadOnly(True)
        self.paths_view.setPlainText('完成分析後，這裡會列出達成方式與代表性步驟。')
        self.result_tabs.addTab(self.paths_view, '操作步驟')
        self.details_view = QTextEdit()
        self.details_view.setReadOnly(True)
        self.result_tabs.addTab(self.details_view, '詳細數據')
        self.sequence_view = QTextEdit()
        self.sequence_view.setReadOnly(True)
        self.result_tabs.addTab(self.sequence_view, '具體路線')
        self.analysis_rules_view = QTextEdit()
        self.analysis_rules_view.setReadOnly(True)
        self.order_view = QTextEdit()
        self.order_view.setReadOnly(True)
        self.result_tabs.addTab(self.order_view,'順序比較')
        self.result_tabs.addTab(self.analysis_rules_view, '規則說明')
        right.addWidget(self.result_tabs, 1)
        right.addWidget(button('匯出分析報告 JSON', self.export_report))

    def analysis_model_changed(self, *_):
        effects = self.analysis_model.currentIndex() == 0
        self.samples.setEnabled(effects)
        self.effect_context.setVisible(effects and self.state.training is None)
        self.context_hint.setVisible(effects)
        self.analysis_description.setText('設定完成後開始計算；計算規則請查看最後一個「規則說明」頁籤。')
        self.invalidate()

    def add_target(self):
        rows = [self.available.row(i) for i in self.available.selectedItems()]
        if not rows:
            self.show_error('請先從左方選取卡牌，可按 Ctrl 選取多張。')
        elif len(self.targets) >= 4:
            self.show_error('最多四個條件。')
        else:
            self.targets.append(Target(frozenset(self.ids[i] for i in rows), self.minimum.value()))
            self.refresh_targets(len(self.targets)-1)
            self.invalidate()

    def refresh_targets(self, selected_row=None):
        if selected_row is None:
            selected_row = self.target_list.currentRow()
        self.target_list.clear()
        for index, t in enumerate(self.targets):
            names = '／'.join(self.state.deck.cards[cid].name for cid in sorted(t.ids))
            text = f'{names}：合計至少 {t.count} 張'
            if all(cid in self.state.known_deck_counts for cid in t.ids):
                deck=sum(self.state.known_deck_counts[cid] for cid in t.ids)
                prize=sum(self.state.pool()[cid]-self.state.known_deck_counts[cid]+self.state.zones['prize'].get(cid,0) for cid in t.ids)
                text+=f'｜牌庫 {deck} 張／卡獎 {prize} 張'
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.AccessibleTextRole,text)
            item.setToolTip(text)
            item.setSizeHint(QSize(0,48))
            self.target_list.addItem(item)
            row_widget = QWidget()
            row_widget.setObjectName('targetRow')
            row_widget.setStyleSheet('QWidget#targetRow, QWidget#targetRow QLabel {background:transparent;}')
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(6,2,6,2)
            label = QLabel(text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setToolTip(text)
            row_layout.addWidget(label,1)
            known=QPushButton('牌庫／卡獎')
            known.setObjectName(f'deck_counts_target_{index}')
            known.clicked.connect(lambda _,position=index:self.edit_target_deck_counts(position))
            row_layout.addWidget(known)
            delete = QPushButton('刪除')
            delete.setObjectName(f'delete_target_{index}')
            delete.clicked.connect(lambda _, position=index: self.remove_target(position))
            row_layout.addWidget(delete)
            self.target_list.setItemWidget(item,row_widget)
        if self.targets:
            self.target_list.setCurrentRow(min(max(0,selected_row),len(self.targets)-1))

    def edit_target_deck_counts(self,index):
        if self.busy or not 0<=index<len(self.targets):return
        dialog=DeckCountsDialog(self,self.state,self.targets[index].ids)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.commit(dialog.candidate)
            self.refresh_targets(index)

    def remove_target(self, row=None):
        if row is None:
            row = self.target_list.currentRow()
            if row < 0 and self.targets: row = 0
        if type(row) is int and 0 <= row < len(self.targets):
            self.targets.pop(row)
            self.refresh_targets(min(row,len(self.targets)-1))
            self.invalidate()

    def start_analysis(self):
        try:
            self.state.validate()
            if not self.targets:
                raise ValueError('請先加入目標條件。')
            self.snapshot = self.state.to_dict()
            self.target_snapshot = [{'ids': sorted(t.ids), 'count': t.count} for t in self.targets]
            context = {'turn': self.context_turn.value(), 'first_player': self.context_first.currentIndex() == 1,
                       'supporter_used': self.context_supporter.isChecked(),
                       'abilities_used': {'moon_cycle': self.context_moon.isChecked(), 'killer': self.context_killer.isChecked()}}
            effective_context = context
            if self.state.training is not None:
                effective_context={key:self.state.training.get(key,{} if key=='abilities_used' else False)
                                   for key in ('turn','first_player','supporter_used','abilities_used')}
                context=None
            self.worker = Worker(self.state.clone(), list(self.targets), 0, 0, self.mode.currentData(),
                                 effects=self.analysis_model.currentIndex() == 0, samples=self.samples.value(), context=context)
            self.analysis_context_snapshot = context
            self.analysis_effective_context_snapshot = copy.deepcopy(effective_context)
            self.analysis_context_source_snapshot = 'training' if self.state.training is not None else 'manual'
            self.thread = QThread(self)
            self.worker.moveToThread(self.thread)
            self.thread.started.connect(self.worker.run)
            self.worker.done.connect(self.analysis_done)
            self.worker.error.connect(self.analysis_error)
            self.worker.done.connect(self.thread.quit)
            self.worker.error.connect(self.thread.quit)
            self.worker.done.connect(self.worker.deleteLater)
            self.worker.error.connect(self.worker.deleteLater)
            self.thread.finished.connect(self.analysis_finished)
            self.set_busy(True)
            self.cancel.setEnabled(True)
            self.status.setText('背景機率分析中，可取消…')
            self.thread.start()
        except ValueError as exc:
            self.show_error(exc)

    def cancel_analysis(self):
        if self.thread and self.thread.isRunning():
            self.worker.cancel_event.set()
            self.status.setText('正在取消…')

    def analysis_done(self, result):
        if self.worker.cancel_event.is_set():
            self.analysis_error('分析已取消。')
            return
        self.report = {'app_version':APP_VERSION, 'rules_version':'mvp-basic-validation-1',
                       'state':self.snapshot, 'targets':self.target_snapshot, 'result':result,
                       'manual_context':getattr(self,'analysis_context_snapshot',None),
                       'effective_context':getattr(self,'analysis_effective_context_snapshot',None),
                       'context_source':getattr(self,'analysis_context_source_snapshot',None),
                       'effect_support':result['method'], 'official_data_verified':all(
                           c.data_origin in {'official_page','normalized_energy'} for c in self.state.deck.cards.values())}
        self.results.setHtml(holding_summary(self.state,self.targets,result))
        self.combined_view.setHtml(combined_summary(self.state,self.targets,result['overall']))
        self.result_tabs.setTabVisible(1,result['effects'])
        has_route = any(r['available'] for target in result.get('targets',[]) for r in target.get('explicit_routes',[]))
        steps = holding_instructions(result)
        self.paths_view.setPlainText(steps)
        self.analysis_rules_view.setPlainText(analysis_rules(result))
        self.order_view.setHtml(order_summary(result))
        self.details_view.setPlainText(holding_details(result))
        self.details_view.setPlainText(self.details_view.toPlainText()+'\n\n'+sequence_text(result))
        self.sequence_view.setHtml(sequence_summary(result))
        self.result_tabs.setTabVisible(4,result['effects'])
        self.result_tabs.setCurrentIndex(self.result_tabs.indexOf(self.order_view) if result['effects'] else 0)
        self.status.setText('已依卡牌種類分開計算；支援者使用次數與上手機率分別顯示。')
        try:
            self.repo.save_analysis(self.report)
        except Exception as exc:
            self.status.setText(f'計算完成，但歷史儲存失敗：{exc}')

    def analysis_error(self, message):
        self.report = None
        self.results.setPlainText(message)
        self.paths_view.setPlainText('本次分析未完成，沒有可用的達成方式。\n'+message)
        self.details_view.clear()
        self.combined_view.clear()
        self.sequence_view.clear()
        self.analysis_rules_view.clear()
        self.order_view.clear()
        self.status.setText(message)

    def analysis_finished(self):
        self.set_busy(False)
        self.cancel.setEnabled(False)
        self.thread.deleteLater()
        self.thread = None

    def set_busy(self, busy):
        if busy:
            if not self.busy: self.previous_tab = self.tabs.currentIndex()
            self.busy = True
            self.tabs.setCurrentIndex(self.analysis_tab)
            for i in range(self.tabs.count()): self.tabs.setTabEnabled(i, i == self.analysis_tab)
            self.analysis_content.setEnabled(False)
        else:
            self.busy = False
            for i in range(self.tabs.count()): self.tabs.setTabEnabled(i, True)
            self.analysis_content.setEnabled(True)
            self.tabs.setCurrentIndex(getattr(self, 'previous_tab', 0))

    def export_report(self):
        if self.report is None:
            self.show_error('請先完成分析。')
            return
        self.write_file('匯出分析與可重現狀態', 'JSON (*.json)', json.dumps(self.report, ensure_ascii=False, indent=2))

    def build_help_tab(self):
        page = QTextEdit()
        page.setReadOnly(True)
        page.setPlainText('''使用流程

1. 在「牌組匯入與管理」開啟 JSON／CSV／TXT、貼上網站代碼或新增卡牌。完成後按「使用此牌組 → 對戰桌面」。
2. 在「對戰桌面」按「設定手牌」，逐張調整張數後確認；手牌區會顯示總數、卡名及各卡張數。
   戰鬥場與每格備戰限一隻寶可夢，已核對的進化鏈視為同一隻，可附能量。競技場另放。各區可按＋加入卡牌；點卡名可移動至其他區域。
   抽到新卡可按「記錄抽牌」，或使用手牌卡塊的＋；−代表更正並移回牌庫。
   輸入獎賞請按「設定獎賞」，已知及未知張數可一次修改。
   舊檔中的場上卡會保留在「未定位場上卡」，可再分配到戰鬥場或備戰席。
   原表格移到獨立的「牌組匯入與管理」頁面。
3. 已知獎賞直接排除；未知獎賞與牌庫共同建模，不能當作已知牌庫。
4. 在分析頁選擇卡牌、加入至少一個條件。單一條件內卡牌可互相替代；條件之間可選 AND／OR。
5. 選「依卡牌種類分開計算抽牌／檢索」，確認回合、先後攻與已用次數，再計算。
6. 時間是本回合操作結束後／下回合開始尚未抽牌。不加入下回合抽牌或效果。
   結束時仍持有，或本回合已合法使用目標卡，都算成功；只曾拿到、用作棄牌代價或洗回未再取得，不算成功。
7. 機率頁依目標卡種分開抽牌及檢索。支援者另看牌在手上且仍有支援者次數的比例。
   莉莉艾與老大會使用支援者次數；喵喵ex及月石特性不佔支援者次數，依各自條件與已用次數判斷。
   對手場面等外部條件依設定一律假設成立，自身先後攻、次數及代價仍檢查。
   「搭配使用」另算整體AND／OR做法，不能把獨立條件或抽牌／檢索機率直接相加／相乘。
   「操作步驟」依目前手牌與場面詳細列出條件分支；每次抽牌或檢索後重新選擇下一步。
   目標湊齊就停手保留。喵喵做法不合法時標示原因，不會混入沒用喵喵的試驗。
   「詳細數據」顯示成功數、全部試驗數、實際使用喵喵次數及前兩次試驗，不只挑成功例子。
8. 完成後先看「順序比較」的特性優先／支援者優先兩套機率，再到「操作步驟」查看各自路線。
   「具體路線」保留高級球找喵喵再抓支援者，或戰鬥鑼找月石再抽牌的限定步驟比較。
   這兩條包含未知獎賞的精確風險，不假設檢索一定成功，也不追加裁判。
9. 實際操作後先更新手牌再算。可儲存牌局或匯出JSON報告；CSV只包含牌組。


測起手與卡牌效果

選先攻／後攻後按「測起手」，程式會重新洗完整牌組抽七張；沒有基礎寶可夢就整手洗回並重抽，顯示本次重抽次數。成功後再從剩餘牌庫隨機放六張隱藏獎賞。
先把基礎寶可夢放入戰鬥場／備戰區，再按「開始／下個回合」，會自然抽一張。訓練家卡拖到紫色使用區；場上特性直接點寶可夢旁的「特性」。每次按此按鈕代表進入下一個自己的回合，不模擬對手。
「抽 1 張」為額外的手動練習抽牌，不會替你確認抽牌來源是否合法。取獎賞也用來記錄已發生的取獎，不代表程式判定擊倒。
可操作卡牌：高級球、莉莉艾的決意、夜間擔架、寶可平板、戰鬥鑼、寶可夢交替。月石與喵喵ex 的特性已支援。卡文須和已核對版本相符。先攻第一回合禁用支援者，每回合限一張支援者。
高級球先確認支付兩張代價，再顯示牌庫寶可夢；取消檢索仍保留代價並重洗牌庫。
獎賞預設隱藏；「查看獎賞」是練習專用，公開後會改成已知獎賞，機率結果也會跟著改變。
手動改動牌庫或獎賞組成會結束固定牌庫測試；場上移動、受支援的卡牌效果、儲存載入及復原重做會保留同一個隨機世界。
完整牌局 JSON 含隱藏牌序與獎賞，以便重現測試。分析不預知牌序；合法檢索後會記錄已查看的完整牌庫張數，並在之後抽牌或洗回時更新，獎賞可保持蓋牌。尚未查看的牌庫不會自動填入完整張數。

匯入文字格式（逗號或 Tab 分隔，UTF-8）
card_id,name,quantity,mark,kind,set_id,number,source,ace_spec,basic_energy_type,effect_text

kind 可為 basic_pokemon／pokemon／trainer／special_energy／basic_energy。
H／I／J 須由卡面確認。基本能量使用 basic_energy，mark 留空，basic_energy_type 填能量種類。
不含版本及標記的普通卡名清單暫時不能自動解析。不得臆測版本或建立不存在的卡。

範圍與限制

可貼上台灣官方訓練家網址或三段牌組代碼。程式只抓取該副牌組所需版本，讀取官方卡文與 H／I／J 標記。
官方資料保留來源與讀取時間，合格卡牌快取七日。基本能量轉為種類／張數資料，不收錄舊版能量印刷資訊。
JSON／CSV／手動資料可由使用者提供；其來源欄不代表自動核驗。修改卡牌資料會重設為使用者提供。
H／I／J 是產品收錄白名單，不保證符合指定日期／地區的正式賽制。
基本驗證僅涵蓋一般同名四張限制、手動標記的 ACE SPEC、基礎寶可夢、60 張與數量守恆；特殊卡文例外尚未支援。
對戰桌面支援位置與各席位卡牌數量；同一席位可記錄寶可夢、進化堆疊、能量與道具。
尚未建模傷害、進化合法性及各張卡的附加關係；場面移動是手動記錄，不代表行動已通過規則引擎。
未知獎賞採均勻分配模型。若已透過檢索獲得完整牌庫組成，請把確認的獎賞內容輸入已知獎賞後再分析。
手牌可拖到場上；訓練家卡或場上特性可拖到紫色使用區。底部狀態列已移除，背景工作狀態與取消按鈕放在分析頁。火箭隊的監視塔會阻止已支援的無屬性特性。其餘卡牌效果、招式傷害、全排列最佳策略、對手模擬與已知牌頂／底等部分資訊模型仍未支援。
目前僅支援台灣官方訓練家牌組頁，不支援日本或其他網站的牌組代碼。
結果是指定假設下的上手機率，不是獲勝機率。正式賽事使用須依主辦方規定。
''')
        self.tabs.addTab(page, '04  使用說明與支援範圍')

    def closeEvent(self, event):
        if self.thread and self.thread.isRunning():
            self.cancel_analysis()
            self.status.setText('請等待分析取消後再關閉。')
            event.ignore()
            return
        self.repo.close()
        event.accept()
