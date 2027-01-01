"""Separate two-seat practice window backed by the offline full rules worker."""
from __future__ import annotations
import json
from pathlib import Path
from collections import Counter
from PySide6.QtCore import Qt,QMimeData
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,
    QListWidget,QListWidgetItem,QLineEdit,QSpinBox,QTextEdit,QTabWidget,QWidget,QSplitter,
    QMessageBox,QFileDialog,QDialogButtonBox,QAbstractItemView,QTableWidget,QTableWidgetItem,
    QFrame,QScrollArea,QSizePolicy)
from .native_duel import NativeDuel,engine_root

PHASES={'SETUP':'準備階段','PLAYER_TURN':'主要階段','ATTACK':'招式結算','AFTER_ATTACK':'招式後結算',
    'CHOOSE_PRIZES':'選擇獎賞','BETWEEN_TURNS':'寶可夢檢查','FINISHED':'對戰結束','DRAW':'抽牌階段'}
MESSAGES={'GO_FIRST':'是否選擇先攻？','CHOOSE_STARTING_POKEMONS':'選擇起手寶可夢：第一張放戰鬥場，其餘放備戰區。',
    'CHOOSE_CARD_TO_ATTACH':'選擇要附加的卡牌','CHOOSE_CARDS_TO_DISCARD':'選擇要丟棄的卡牌',
    'CHOOSE_CARDS_TO_HAND':'選擇加入手牌的卡牌','CHOOSE_PRIZES':'選擇獎賞卡','CHOOSE_NEW_ACTIVE_POKEMON':'選擇新的戰鬥寶可夢'}
TARGETS=[('戰鬥場',{'player':2,'slot':1,'index':0})]+[(f'備戰 {i+1}',{'player':2,'slot':2,'index':i}) for i in range(5)]
HAND_MIME='application/x-ptcg-native-hand'
ENERGY_LABELS=dict(zip(('GRASS','FIRE','WATER','LIGHTNING','PSYCHIC','FIGHTING','DARK','METAL'),'草火水雷超鬥惡鋼'))


def run_button(text,callback):
    b=QPushButton(text);b.clicked.connect(callback);return b


class NativeHandList(QListWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setDragEnabled(True);self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFlow(QListWidget.Flow.LeftToRight);self.setWrapping(True);self.setSpacing(4)
    def startDrag(self,actions):
        item=self.currentItem()
        if item is None:return
        data=QMimeData();data.setData(HAND_MIME,str(item.data(Qt.ItemDataRole.UserRole)).encode('ascii'))
        drag=QDrag(self);drag.setMimeData(data);drag.exec(Qt.DropAction.CopyAction)


class NativeSlot(QFrame):
    def __init__(self,owner,title,board=None,target=None,trainer=False,enabled=False):
        super().__init__();self.owner=owner;self.target=target;self.trainer=trainer;self.enabled=enabled
        self.setFrameShape(QFrame.Shape.StyledPanel);self.setAcceptDrops(enabled)
        self.setMinimumWidth(112);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        layout=QVBoxLayout(self);layout.setContentsMargins(8,6,8,6)
        label=QLabel(title);label.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(label)
        if trainer:
            hint=QLabel('拖曳訓練家卡至此使用');hint.setAlignment(Qt.AlignmentFlag.AlignCenter);layout.addWidget(hint);return
        board=board or {}
        if board.get('hidden'):layout.addWidget(QLabel('蓋伏寶可夢'));return
        key=board.get('pokemon')
        if not key:layout.addWidget(QLabel('空位'));return
        card=owner.by_key[key];name=QLabel(owner.name(card));name.setWordWrap(True);name.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(name)
        layout.addWidget(QLabel(f"HP {board['hp']}　傷害 {board['damage']}"))
        if board.get('conditions'):layout.addWidget(QLabel('、'.join(board['conditions'])))
        energies=Counter(owner.name(c) for c in board.get('cards',[]) if c['category']=='ENERGY')
        if energies:
            energy=QLabel('／'.join(f'{k} ×{n}' for k,n in energies.items()));energy.setWordWrap(True);layout.addWidget(energy)
        if board.get('tools'):
            tools=QLabel('道具：'+'、'.join(owner.name(c) for c in board['tools']));tools.setWordWrap(True);layout.addWidget(tools)
        if sum(c['category']=='POKEMON' for c in board.get('cards',[]))>1:layout.addWidget(QLabel('含下方進化卡'))
        if target:
            for power in card['abilities']:
                if power.get('useWhenInPlay'):
                    button=run_button('特性：'+power['name'],lambda _=False,n=power['name'],t=target:owner.action('ability',name=n,target=t))
                    button.setEnabled(enabled);button.setToolTip(power['text']);layout.addWidget(button)
        self.setToolTip('\n'.join([owner.name(card)]+[a['name']+'：'+a['text'] for a in card['abilities']+card['attacks']]))
    def dragEnterEvent(self,event):
        if self.enabled and event.source() is self.owner.hand and event.mimeData().hasFormat(HAND_MIME):event.acceptProposedAction()
        else:event.ignore()
    def dropEvent(self,event):
        if not self.enabled or event.source() is not self.owner.hand:event.ignore();return
        try:
            index=int(bytes(event.mimeData().data(HAND_MIME)).decode('ascii'))
            hand=self.owner.current['players'][self.owner.viewer.currentIndex()].get('hand',[])
            if not 0<=index<len(hand):return
            if self.trainer and hand[index]['category']!='TRAINER':return
            self.owner.action('play',hand=index,target=self.target);event.acceptProposedAction()
        except (ValueError,UnicodeError,KeyError):event.ignore()


class NativeBoard(QScrollArea):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.setWidgetResizable(True)
    def render(self,view,seat):
        body=QWidget();layout=QVBoxLayout(body);owner=self.owner
        permitted=view['phase']=='PLAYER_TURN' and view['activeSeat']==seat and not view['waitingSeats']
        def resources(player):
            label=QLabel(f"{player['name']}　手牌 {player['handCount']}　牌庫 {player['deckCount']}　獎賞 {player['prizeCount']}　棄牌 {len(player['discard'])}")
            label.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(label)
        def bench(player,own):
            row=QHBoxLayout()
            for i,b in enumerate(player['bench']):
                target={'player':2,'slot':2,'index':i} if own else None
                row.addWidget(NativeSlot(owner,f'備戰 {i+1}',b,target,enabled=own and permitted))
            layout.addLayout(row)
        def active(player,own):
            row=QHBoxLayout();row.addStretch()
            slot=NativeSlot(owner,'戰鬥場',player['active'],{'player':2,'slot':1,'index':0} if own else None,enabled=own and permitted)
            slot.setMaximumWidth(420);row.addWidget(slot);row.addStretch();layout.addLayout(row)
        opponent=view['players'][seat^1];player=view['players'][seat]
        resources(opponent);bench(opponent,False);active(opponent,False)
        stadium=[c for p in view['players'] for c in p['stadium']]
        text=QLabel('競技場：'+('、'.join(owner.name(c) for c in stadium) or '無'))
        text.setTextFormat(Qt.TextFormat.PlainText);text.setAlignment(Qt.AlignmentFlag.AlignCenter);layout.addWidget(text)
        active(player,True);bench(player,True);resources(player)
        layout.addWidget(NativeSlot(owner,'使用區',target={'player':2,'slot':1,'index':0},trainer=True,enabled=permitted))
        old=self.takeWidget();self.setWidget(body)
        if old:old.deleteLater()


class NativePrompt(QDialog):
    def __init__(self,p,parent=None,labels=None):
        super().__init__(parent);self.p=p;self.labels=labels or {};self.mode=p['type'];self.rows=[]
        self.setWindowTitle('卡牌效果選擇');self.resize(750,540);layout=QVBoxLayout(self)
        title=MESSAGES.get(p.get('message'),p.get('message') or self.mode)
        if p.get('source'):title=self.name(p['source'])+'\n'+title
        header=QLabel(title);header.setWordWrap(True);layout.addWidget(header)
        self.items=QListWidget();self.items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.items)
        self.choice=QComboBox();layout.addWidget(self.choice);self.choice.hide()
        self.assign=QTableWidget(0,3);self.assign.setHorizontalHeaderLabels(['來源／卡牌','目標','數量'])
        layout.addWidget(self.assign);self.assign.hide()
        self.add=run_button('增加一項',self.add_assignment);layout.addWidget(self.add);self.add.hide()
        self.payload=[]
        if self.mode in ('Select','SelectOption','Confirm'):
            self.items.hide();self.choice.show()
            values=['是','否'] if self.mode=='Confirm' else p.get('values',[])
            for i,v in enumerate(values):self.choice.addItem(str(v),i)
            for i,disabled in enumerate(p.get('options',{}).get('disabled',[])):
                if disabled:self.choice.model().item(i).setEnabled(False)
        elif self.mode in ('Choose cards','Order cards'):
            for item in p.get('cards',[]):self.add_item(self.name(item['card']),item['index'],item.get('eligible',True))
            if self.mode=='Order cards':
                self.items.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
                layout.addWidget(QLabel('拖曳調整順序，最上方為第一張。'))
        elif self.mode=='Choose energy':
            for item in p.get('energy',[]):self.add_item(self.name(item['card'])+'（'+', '.join(item['provides'])+'）',item['index'])
        elif self.mode=='Choose pokemon':
            for item in p.get('targets',[]):self.add_item(self.target_name(item),item['target'])
        elif self.mode=='Choose prize':
            for item in p.get('prizes',[]):self.add_item('獎賞 '+str(item['index']+1)+('：'+', '.join(self.name(c) for c in item['cards']) if item.get('cards') else ''),item['index'])
        elif self.mode=='Choose attack':
            for item in p.get('cards',[]):
                for a in item['card']['attacks']:
                    value={'index':item['index'],'attack':a['name']}
                    self.add_item(self.name(item['card'])+'：'+a['name'],value,value not in p.get('options',{}).get('blocked',[]))
            self.items.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        elif self.mode in ('Attach energy','Discard energy','Move energy','Put damage','Move damage','Remove damage'):
            self.items.hide();self.assign.show();self.add.show();self.add_assignment()
            layout.addWidget(QLabel('只填寫實際要處理的項目；數量為 0 的項目不會送出。'))
        else:
            cards=[i['card'] for i in p.get('cards',[])]+[c for h in p.get('hands',[]) for c in h]
            for card in cards:self.add_item(self.name(card),None)
        self.details=QLabel();self.details.setWordWrap(True);layout.addWidget(self.details)
        opts=p.get('options',{});self.details.setText(f"選擇數量：{opts.get('min',opts.get('count','依效果'))}～{opts.get('max','依效果')}")
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.setToolTip('取消關閉視窗會保留待處理效果，不會跳過或支付代價。')

    def name(self,c):return self.labels.get(c['key'],c.get('name',c['key']))+' · '+c.get('set','')+' '+str(c.get('number',''))
    def target_name(self,item):
        mon=item.get('board',{}).get('pokemon');return item['label']+('：'+self.labels.get(mon,mon) if mon else '')
    def add_item(self,label,value,enabled=True):
        item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,value)
        if not enabled:item.setFlags(item.flags()&~Qt.ItemFlag.ItemIsEnabled&~Qt.ItemFlag.ItemIsSelectable)
        self.items.addItem(item)
    def add_assignment(self):
        p=self.p;row=self.assign.rowCount();self.assign.insertRow(row)
        source=QComboBox();dest=QComboBox();quantity=QSpinBox();quantity.setRange(0,10000);quantity.setValue(0)
        if self.mode=='Attach energy':
            for c in p.get('cards',[]):
                if c.get('eligible',True):source.addItem(self.name(c['card']),c['index'])
        elif self.mode in ('Discard energy','Move energy'):
            for t in p.get('targets',[]):
                for i,c in enumerate(t.get('board',{}).get('cards',[])):
                    if c.get('category')=='ENERGY':source.addItem(self.target_name(t)+'／'+self.name(c),{'from':t['target'],'index':i})
        else:
            for t in p.get('targets',[]):source.addItem(self.target_name(t),t['target'])
        for t in p.get('targets',[]):dest.addItem(self.target_name(t),t['target'])
        if self.mode in ('Put damage','Move damage','Remove damage'):quantity.setSingleStep(10 if self.mode=='Put damage' else 1)
        else:quantity.setRange(0,1)
        self.assign.setCellWidget(row,0,source);self.assign.setCellWidget(row,1,dest);self.assign.setCellWidget(row,2,quantity)
        self.rows.append((source,dest,quantity))
        self.assign.horizontalHeader().setStretchLastSection(True)
    def result_value(self):
        mode=self.mode
        if mode=='Confirm':return self.choice.currentIndex()==0
        if mode in ('Select','SelectOption'):return self.choice.currentData()
        if mode=='Order cards':return [self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count())]
        if mode=='Choose attack':return next((i.data(Qt.ItemDataRole.UserRole) for i in self.items.selectedItems()),None)
        if mode in ('Choose cards','Choose pokemon','Choose energy','Choose prize'):
            return [i.data(Qt.ItemDataRole.UserRole) for i in self.items.selectedItems()]
        if mode in ('Attach energy','Discard energy','Move energy','Put damage','Move damage','Remove damage'):
            result=[]
            for source,dest,quantity in self.rows:
                n=quantity.value()
                if not n:continue
                if source.currentData() is None:raise ValueError('沒有可用的來源卡牌或寶可夢。')
                if mode=='Attach energy':result.append({'index':source.currentData(),'to':dest.currentData()})
                elif mode=='Discard energy':result.append(source.currentData())
                elif mode=='Move energy':result.append({**source.currentData(),'to':dest.currentData()})
                elif mode=='Put damage':result.append({'target':source.currentData(),'damage':n})
                else:result.extend([{'from':source.currentData(),'to':dest.currentData()} for _ in range(n)])
            return result
        if mode in ('Show cards','Show mulligan','Confirm cards','Alert'):return True
        raise ValueError('此選擇介面尚未支援：'+mode)


class NativeDuelDialog(QDialog):
    def __init__(self,parent=None,state=None):
        super().__init__(parent);self.setWindowTitle('H／I／J 雙方對戰（測試中）');self.resize(1200,800)
        self.engine=NativeDuel();self.cards=self.engine.catalog()['cards'];self.by_key={c['key']:c for c in self.cards}
        self.aliases={};self.labels={};self.chinese={};self.decks=[Counter(),Counter()];self.started=False
        path=engine_root()/'data'/'traditional_aliases.json'
        if path.is_file():
            for row in json.loads(path.read_text(encoding='utf-8')).get('printings',[]):
                if row.get('key'):
                    self.aliases[row['card_id']]=row['key'];self.labels.setdefault(row['key'],row['name'])
        texts=engine_root()/'data'/'traditional_text.json'
        if texts.is_file():self.chinese=json.loads(texts.read_text(encoding='utf-8'))
        for c in self.cards:
            if c.get('energyType')=='BASIC' and c.get('provides'):
                label=ENERGY_LABELS.get(c['provides'][0])
                if label:self.labels[c['key']]='基本'+label+'能量'
        layout=QVBoxLayout(self)
        note=QLabel('雙方對戰使用獨立牌局；卡牌原文可查看。繁中對照與完整規則仍在驗證，不能視為所有卡牌已完整支援。原機率分析另有支援範圍。')
        note.setWordWrap(True);layout.addWidget(note)
        self.tabs=QTabWidget();layout.addWidget(self.tabs)
        compose=QWidget();box=QVBoxLayout(compose);self.tabs.addTab(compose,'雙方牌組')
        filters=QHBoxLayout();self.seat=QComboBox();self.seat.addItems(['玩家 1','玩家 2']);filters.addWidget(self.seat)
        self.search=QLineEdit();self.search.setPlaceholderText('搜尋繁中／英文卡名、系列、效果文字');filters.addWidget(self.search)
        self.quantity=QSpinBox();self.quantity.setRange(1,60);filters.addWidget(self.quantity)
        filters.addWidget(run_button('加入牌組',self.add_card));filters.addWidget(run_button('移除選取卡',self.remove_card));box.addLayout(filters)
        split=QSplitter();self.library=QListWidget();self.deck_list=QListWidget();split.addWidget(self.library);split.addWidget(self.deck_list);box.addWidget(split)
        self.text=QTextEdit();self.text.setReadOnly(True);self.text.setMaximumHeight(150);box.addWidget(self.text)
        self.total=QLabel();box.addWidget(self.total)
        row=QHBoxLayout();row.addWidget(run_button('以同一副牌練習',self.copy_deck));row.addWidget(run_button('開始雙方對戰',self.start));box.addLayout(row)
        play=QWidget();body=QVBoxLayout(play);self.tabs.addTab(play,'對戰桌面')
        row=QHBoxLayout();self.viewer=QComboBox();self.viewer.addItems(['查看玩家 1','查看玩家 2']);row.addWidget(self.viewer)
        row.addWidget(run_button('切換到待操作玩家',self.switch_to_action));row.addWidget(run_button('處理卡牌效果／準備選擇',self.resolve));body.addLayout(row)
        self.status=QLabel('尚未開始');body.addWidget(self.status)
        self.board=NativeBoard(self);body.addWidget(self.board,1)
        body.addWidget(QLabel('拖曳手牌到己方戰鬥場／備戰區；訓練家卡拖到使用區。'))
        self.hand=NativeHandList();self.hand.setMaximumHeight(115);body.addWidget(self.hand)
        row=QHBoxLayout();self.destination=QComboBox()
        for label,target in TARGETS:self.destination.addItem(label,target)
        row.addWidget(QLabel('撤退目標：'));row.addWidget(self.destination)
        self.power=QComboBox();row.addWidget(self.power);row.addWidget(run_button('發動特性／效果',self.use_power));body.addLayout(row)
        row=QHBoxLayout();self.attack=QComboBox();row.addWidget(self.attack);row.addWidget(run_button('使用招式',self.use_attack))
        row.addWidget(run_button('撤退至所選備戰區',self.retreat));row.addWidget(run_button('使用競技場',lambda:self.action('stadium')))
        row.addWidget(run_button('結束回合',lambda:self.action('pass')));body.addLayout(row)
        row.addWidget(run_button('認輸',lambda:self.action('concede')))
        row=QHBoxLayout();row.addWidget(run_button('儲存完整對戰',self.save));row.addWidget(run_button('載入完整對戰',self.load));layout.addLayout(row)
        self.search.textChanged.connect(self.filter_cards);self.library.currentItemChanged.connect(self.show_card)
        self.seat.currentIndexChanged.connect(self.refresh_deck);self.viewer.currentIndexChanged.connect(self.refresh_view)
        self.filter_cards();self.refresh_deck()
        if state:
            missing=[]
            for cid,n in state.deck.counts.items():
                card=state.deck.cards[cid];key=self.aliases.get(cid)
                if not key and card.kind=='basic_energy':
                    kind={'草':'GRASS','火':'FIRE','水':'WATER','雷':'LIGHTNING','超':'PSYCHIC','鬥':'FIGHTING','惡':'DARK','鋼':'METAL'}.get(card.basic_energy_type)
                    key=next((c['key'] for c in self.cards if c.get('energyType')=='BASIC' and kind in c.get('provides',[])),None)
                if key:self.decks[0][key]+=n
                else:missing.append(f'{card.name} ×{n}')
            self.refresh_deck()
            if missing:self.total.setText(self.total.text()+'\n目前牌組尚未對應：'+'、'.join(missing))
    def name(self,c):return self.labels.get(c['key'],c['name'])
    def guard(self,fn):
        try:return fn()
        except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:QMessageBox.warning(self,'尚未完成操作',str(exc))
    def filter_cards(self):
        self.library.clear();q=self.search.text().strip().casefold()
        for c in self.cards:
            mark='基本能量' if c.get('energyType')=='BASIC' else c.get('mark','')
            label=f"{self.name(c)} · {c['set']} {c['number']} · {mark}"
            if q and q not in (label+' '+json.dumps(c,ensure_ascii=False)).casefold():continue
            if c['implementation'].get('needsAudit'):label+='［資料待核對，不能加入對戰］'
            item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,c['key']);self.library.addItem(item)
    def show_card(self,item,*_):
        if not item:return
        c=self.by_key[item.data(Qt.ItemDataRole.UserRole)]
        translated=self.chinese.get(c['key']);lines=[self.name(c)]
        if translated:
            lines.append(translated.get('text',''))
            for a in translated.get('abilities',[]):lines.append(a['name']+'：'+(a.get('effect') or ''))
            for a in translated.get('attacks',[]):lines.append(a['name']+'／'+str(a.get('damage') or '')+'：'+(a.get('effect') or ''))
        else:
            lines.append(c.get('text',''))
            for a in c['abilities']:lines.append(a['name']+'：'+a['text'])
            for a in c['attacks']:lines.append(a['name']+'／'+str(a['damage'])+'／'+', '.join(a['cost'])+'：'+a['text'])
        self.text.setPlainText('\n'.join(lines))
    def add_card(self):
        item=self.library.currentItem()
        if item:
            key=item.data(Qt.ItemDataRole.UserRole)
            if self.by_key[key]['implementation'].get('needsAudit'):
                QMessageBox.information(self,'此卡尚待核對','卡牌數值或效果與資料來源有差異，先完成核對後才能加入完整對戰。');return
            self.decks[self.seat.currentIndex()][key]+=self.quantity.value();self.refresh_deck()
    def remove_card(self):
        item=self.deck_list.currentItem()
        if item:self.decks[self.seat.currentIndex()].pop(item.data(Qt.ItemDataRole.UserRole),None);self.refresh_deck()
    def copy_deck(self):self.decks[1]=self.decks[0].copy();self.refresh_deck()
    def refresh_deck(self,*_):
        self.deck_list.clear()
        for key,n in self.decks[self.seat.currentIndex()].items():
            item=QListWidgetItem(f'{self.name(self.by_key[key])} ×{n} · {key}');item.setData(Qt.ItemDataRole.UserRole,key);self.deck_list.addItem(item)
        self.total.setText(f'玩家 1：{sum(self.decks[0].values())}／60 張　玩家 2：{sum(self.decks[1].values())}／60 張')
    def start(self):
        def run():
            self.engine.create([[k for k,n in d.items() for _ in range(n)] for d in self.decks]);self.started=True
            self.tabs.setCurrentIndex(1);self.refresh_view();self.switch_to_action()
        self.guard(run)
    def refresh_view(self,*_):
        if not self.started:return
        self.guard(self._refresh_view)
    def _refresh_view(self):
        seat=self.viewer.currentIndex();v=self.engine.view(seat);self.current=v
        self.status.setText(f"第 {v['turn']} 回合 · 玩家 {v['activeSeat']+1} · {PHASES.get(v['phase'],v['phase'])}"+
            (' · '+{'PLAYER_1':'玩家 1 勝利','PLAYER_2':'玩家 2 勝利','DRAW':'平手'}.get(v['winner'],v['winner']) if v['winner']!='NONE' else '')+(' · 有待處理效果' if v['waitingSeats'] else ''))
        lines=[];self.power.clear()
        for p in v['players']:
            lines.append(f"{p['name']}　牌庫 {p['deckCount']}／手牌 {p['handCount']}／獎賞 {p['prizeCount']}／棄牌 {len(p['discard'])}")
            for label,b,target in [('戰鬥場',p['active'],{'player':2,'slot':1,'index':0})]+[(f'備戰 {i+1}',b,{'player':2,'slot':2,'index':i}) for i,b in enumerate(p['bench'])]:
                if b.get('hidden'):lines.append(label+'：蓋伏');continue
                key=b.get('pokemon')
                if not key:lines.append(label+'：空位');continue
                lines.append(f"{label}：{self.name(self.by_key[key])}　傷害 {b['damage']}／HP {b['hp']}　{'、'.join(b['conditions'])}")
            if p['stadium']:lines.append('競技場：'+'、'.join(self.name(c) for c in p['stadium']))
            lines.append('棄牌：'+'、'.join(self.name(c) for c in p['discard']))
            lines.append('')
        self.board.render(v,seat);self.hand.clear();self.attack.clear()
        current_target=self.destination.currentData();self.destination.clear()
        self.destination.addItem('戰鬥場',{'player':2,'slot':1,'index':0})
        for i in range(len(v['players'][seat]['bench'])):self.destination.addItem(f'備戰 {i+1}',{'player':2,'slot':2,'index':i})
        for i in range(self.destination.count()):
            if self.destination.itemData(i)==current_target:self.destination.setCurrentIndex(i);break
        for i,c in enumerate(v['players'][seat].get('hand',[])):
            item=QListWidgetItem(self.name(c));item.setData(Qt.ItemDataRole.UserRole,i);self.hand.addItem(item)
            for a in c['abilities']:
                if a.get('useFromHand'):
                    kind='ability' if c['category']=='POKEMON' else 'trainer_ability' if c['category']=='TRAINER' else 'energy_ability'
                    self.power.addItem('手牌／'+self.name(c)+'／'+a['name'],{'kind':kind,'name':a['name'],'target':{'player':2,'slot':3,'index':i}})
        for i,c in enumerate(v['players'][seat]['discard']):
            for a in c['abilities']:
                if a.get('useFromDiscard'):
                    kind='ability' if c['category']=='POKEMON' else 'trainer_ability' if c['category']=='TRAINER' else 'energy_ability'
                    self.power.addItem('棄牌／'+self.name(c)+'／'+a['name'],{'kind':kind,'name':a['name'],'target':{'player':2,'slot':4,'index':i}})
        for a in v.get('availableAttacks',[]):self.attack.addItem(a['name']+'／'+str(a['damage']),a['name'])
    def switch_to_action(self):
        if not self.started:return
        v=self.engine.view(self.viewer.currentIndex());seat=v['waitingSeats'][0] if v['waitingSeats'] else v['activeSeat']
        self.viewer.setCurrentIndex(seat);self.refresh_view()
    def action(self,kind,**fields):
        if not self.started:return
        self.guard(lambda:self.engine.act(kind,self.viewer.currentIndex(),**fields));self.refresh_view()
    def play_card(self):
        item=self.hand.currentItem()
        if item:self.action('play',hand=item.data(Qt.ItemDataRole.UserRole),target=self.destination.currentData())
    def use_power(self):
        value=self.power.currentData()
        if value:self.action(**value)
    def use_attack(self):
        if self.attack.currentData():self.action('attack',name=self.attack.currentData())
    def retreat(self):
        target=self.destination.currentData()
        if target['slot']==2:self.action('retreat',bench=target['index'])
    def resolve(self):
        if not self.started:return
        def run():
            v=self.engine.view(self.viewer.currentIndex())
            if not v['prompts']:return
            p=v['prompts'][0];dialog=NativePrompt(p,self,self.labels)
            if dialog.exec()==QDialog.DialogCode.Accepted:self.engine.act('resolve',self.viewer.currentIndex(),prompt=p['id'],result=dialog.result_value())
            self.refresh_view()
        self.guard(run)
    def save(self):
        if not self.started:return
        path,_=QFileDialog.getSaveFileName(self,'儲存完整對戰（含雙方隱藏牌與重播資料）','','JSON (*.json)')
        if path:self.guard(lambda:Path(path).write_text(json.dumps(self.engine.export(),ensure_ascii=False,indent=2),encoding='utf-8'))
    def load(self):
        path,_=QFileDialog.getOpenFileName(self,'載入完整對戰','','JSON (*.json)')
        if not path:return
        def run():
            self.engine.load(json.loads(Path(path).read_text(encoding='utf-8-sig')));self.started=True;self.tabs.setCurrentIndex(1);self.refresh_view()
        self.guard(run)
    def closeEvent(self,event):self.engine.close();super().closeEvent(event)
    def done(self,result):self.engine.close();super().done(result)


def open_duel(parent):
    try:
        dialog=NativeDuelDialog(parent,getattr(parent,'state',None));dialog.exec()
    except (ValueError,RuntimeError,OSError) as exc:QMessageBox.warning(parent,'完整對戰尚未就緒',str(exc))
