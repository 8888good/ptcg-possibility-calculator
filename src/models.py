"""Domain models. All zone counts refer to physical print IDs."""
from dataclasses import dataclass, field, asdict
from collections import Counter
import copy
import json
import sys
from pathlib import Path

CONFIG_ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
RULES = json.loads((CONFIG_ROOT / 'config' / 'rulesets.json').read_text(encoding='utf-8'))
MARKS = frozenset(RULES['collection_scope']['allowed_regulation_marks'])
if not MARKS or not MARKS <= {'H', 'I', 'J'}:
    raise ValueError('目前版本的卡牌白名單僅能設定 H、I、J 或其子集。')
ZONES = {"hand": "手牌", "discard": "棄牌堆", "prize": "已知獎賞", "board": "場上（含附加／進化）", "lost": "放逐／其他區域"}
BASIC_ENERGIES = frozenset({"草", "火", "水", "雷", "超", "鬥", "惡", "鋼"})
BOARD_SLOTS = {'active': '戰鬥場', **{f'bench{i}': f'備戰 {i}' for i in range(1, 6)}, 'stadium': '競技場'}


@dataclass(frozen=True)
class Card:
    card_id: str
    name: str
    mark: str = ""
    kind: str = "trainer"
    set_id: str = ""
    number: str = ""
    source: str = ""
    effect_text: str = ""
    ace_spec: bool = False
    basic_energy_type: str = ""
    implementation_status: str = "unsupported"
    data_origin: str = "user_provided"
    retrieved_at: str = ""
    subtype: str = ""
    image_url: str = ""
    profile_json: str = ""

    def __deepcopy__(self, memo):
        # All fields are immutable; simulation snapshots can share definitions.
        return self

    def validate(self):
        if not self.card_id.strip() or not self.name.strip():
            raise ValueError("每張卡必須有唯一版本 ID 與名稱。")
        if self.card_id != self.card_id.strip() or self.name != self.name.strip():
            raise ValueError("卡牌 ID 與名稱前後不得有空白。")
        if self.kind not in {"basic_pokemon", "pokemon", "trainer", "special_energy", "basic_energy"}:
            raise ValueError(f"{self.name}：未知卡牌種類。")
        if type(self.ace_spec) is not bool:
            raise ValueError("ace_spec 必須為布林值。")
        if self.kind == "basic_energy":
            if self.basic_energy_type not in BASIC_ENERGIES:
                raise ValueError("基本能量種類須為草／火／水／雷／超／鬥／惡／鋼。")
            if self.mark:
                raise ValueError("基本能量請使用不含印刷版本的手動能量資料，標記留空。")
        elif self.mark not in MARKS:
            raise ValueError(f"{self.name}：僅接受 H、I、J 標記，此版本標記為 {self.mark or '未知'}。")
        if self.implementation_status != "unsupported":
            raise ValueError("implementation_status為相容欄位，請保留unsupported；實際支援狀態由卡文自動辨識。")
        if self.data_origin not in {'user_provided', 'official_page', 'normalized_energy'}:
            raise ValueError("未知卡牌資料來源類型。")
        if not isinstance(self.profile_json,str):raise ValueError('寶可夢資料須為JSON文字。')
        if self.profile_json:
            from .auto_support import validated_profile
            if validated_profile(self) is None:raise ValueError('自動寶可夢資料與卡牌內容不符。')


def integer(value, label="張數"):
    if type(value) is not int or value < 0:
        raise ValueError(f"{label}須為非負整數。")
    return value


@dataclass
class Deck:
    name: str = "未命名牌組"
    cards: dict[str, Card] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def validate(self, complete=True):
        if set(self.cards) != set(self.counts):
            raise ValueError("卡牌目錄與數量表不一致。")
        names = Counter()
        ace = basics = 0
        for cid, card in self.cards.items():
            card.validate()
            if cid != card.card_id:
                raise ValueError("版本 ID 不一致。")
            q = integer(self.counts[cid])
            if q < 1:
                raise ValueError("牌組卡牌張數至少為一。")
            if card.kind != "basic_energy":
                names[card.name] += q
            basics += q if card.kind == "basic_pokemon" else 0
            ace += q if card.ace_spec else 0
        excess = [n for n, q in names.items() if q > 4]
        if excess:
            raise ValueError("同名卡超過四張：" + "、".join(excess))
        if ace > 1:
            raise ValueError("ACE SPEC 合計不得超過一張。")
        if complete and sum(self.counts.values()) != 60:
            raise ValueError(f"完整牌組須為 60 張，目前 {sum(self.counts.values())} 張。")
        if complete and not basics:
            raise ValueError("請至少包含一張標示為基礎寶可夢的卡牌。")


@dataclass
class GameState:
    deck: Deck = field(default_factory=Deck)
    zones: dict[str, dict[str, int]] = field(default_factory=lambda: {z: {} for z in ZONES})
    unknown_prizes: int = 6
    note: str = ""
    battlefield: dict[str, dict[str, int]] = field(default_factory=lambda: {s: {} for s in BOARD_SLOTS})
    training: dict | None = None
    opening_history: list[dict] = field(default_factory=list)
    known_deck_counts: dict[str,int] = field(default_factory=dict)
    turn_conditions: dict = field(default_factory=dict)
    rule_context: dict = field(default_factory=dict)

    def _rule_value(self,key,default=None):
        return (self.training or {}).get(key,self.rule_context.get(key,default))

    @property
    def supporter_used_this_turn(self):
        return bool(self._rule_value('supporter_used',False) or self.supporter_usage_count)

    @property
    def supporter_usage_count(self):
        return self._rule_value('supporter_usage_count',int(bool(self._rule_value('supporter_used',False))))

    @property
    def supporter_usage_limit(self):return self._rule_value('supporter_usage_limit',1)

    @property
    def is_first_turn(self):return self._rule_value('turn',1)==1

    @property
    def is_going_first(self):return bool(self._rule_value('first_player',False))

    @property
    def supporter_locked(self):return bool(self._rule_value('supporter_locked',False))

    def pool(self):
        from .analysis_runtime import validated_calculation
        if not validated_calculation.get():self.validate(False)
        return {cid: q - sum(self.zones[z].get(cid, 0) for z in ZONES)
                for cid, q in self.deck.counts.items()}

    def deck_size(self):
        return sum(self.pool().values()) - self.unknown_prizes

    def validate(self, complete=True):
        self.deck.validate(complete)
        if not isinstance(self.turn_conditions,dict) or any(type(value) is not bool for value in self.turn_conditions.values()):raise ValueError('回合條件須為布林值。')
        if not isinstance(self.rule_context,dict):raise ValueError('規則條件格式不正確。')
        for context in (self.rule_context,self.training or {}):
            for key in ('opponent_prizes_remaining','opponent_hand_count','opponent_deck_count'):
                if context.get(key) is not None:
                    integer(context[key],key)
                    if context[key]>(6 if key=='opponent_prizes_remaining' else 60):raise ValueError(key+'超出有效張數。')
            for key in ('tera_knockout_assumed','passive_abilities_suppressed'):
                if key in context and type(context[key]) is not bool:raise ValueError(key+'須為布林值。')
            if 'damage_by_slot' in context:
                if not isinstance(context['damage_by_slot'],dict):raise ValueError('傷害紀錄須依場上位置設定。')
                for slot,hp in context['damage_by_slot'].items():
                    if slot not in BOARD_SLOTS or slot=='stadium':raise ValueError('傷害位置不正確。')
                    integer(hp,'傷害')
                    if hp%10 or hp>990:raise ValueError('傷害須為0至990且為10的倍數。')
            for key in ('supporter_usage_count','supporter_usage_limit','tool_attachment_limit'):
                if key in context:integer(context[key],key)
            for key in ('supporter_locked','item_locked','search_locked','ability_locked','evolution_locked','stadium_locked','tool_locked','pokemon_entry_locked','bench_locked','allow_first_turn_supporter'):
                if key in context and type(context[key]) is not bool:raise ValueError(key+'須為布林值。')
        integer(self.unknown_prizes, "未知獎賞張數")
        if set(self.zones) != set(ZONES):
            raise ValueError("卡牌區域資料不完整。")
        for zone in self.zones.values():
            for cid, q in zone.items():
                integer(q)
                if cid not in self.deck.cards:
                    raise ValueError("區域內有不屬於原始牌組的版本 ID。")
        for cid, q in self.deck.counts.items():
            if sum(self.zones[z].get(cid, 0) for z in ZONES) > q:
                raise ValueError(f"{self.deck.cards[cid].name}：分配到各區域的張數超過牌組原數量。")
        if set(self.battlefield) != set(BOARD_SLOTS):
            raise ValueError('對戰場位置資料不完整。')
        assigned = Counter()
        for slot_name, slot in self.battlefield.items():
            for cid, count in slot.items():
                integer(count)
                if cid not in self.deck.cards:
                    raise ValueError('場上位置含有不屬於牌組的卡牌。')
                assigned[cid] += count
            if slot_name != 'stadium':
                self.pokemon_stack(slot_name)
        if any(q > self.zones['board'].get(cid, 0) for cid, q in assigned.items()):
            raise ValueError('場上位置張數超過場上卡牌總數。')
        known_prizes = sum(self.zones['prize'].values())
        if known_prizes + self.unknown_prizes > 6:
            raise ValueError("剩餘已知與未知獎賞合計不得超過六張。")
        remaining = sum(self.deck.counts.values()) - sum(sum(x.values()) for x in self.zones.values())
        if remaining < self.unknown_prizes:
            raise ValueError("未知獎賞張數超過尚未分配的卡牌。")
        if not isinstance(self.known_deck_counts,dict):raise ValueError('已知牌庫張數格式不正確。')
        forced_prizes=forced_deck=0
        for cid,q in self.known_deck_counts.items():
            integer(q,'已知牌庫張數')
            if cid not in self.deck.cards:raise ValueError('已知牌庫張數包含牌組外卡牌。')
            pool_q=self.deck.counts[cid]-sum(zone.get(cid,0) for zone in self.zones.values())
            if q>pool_q:raise ValueError(f'{self.deck.cards[cid].name}：已知牌庫張數超過尚未分配的卡牌。')
            forced_prizes+=pool_q-q;forced_deck+=q
        if forced_prizes>self.unknown_prizes:raise ValueError('設定的卡獎合計超過未知獎賞張數。')
        if forced_deck>remaining-self.unknown_prizes:raise ValueError('設定的牌庫張數合計超過牌庫大小。')
        if not isinstance(self.opening_history, list):
            raise ValueError('測起手紀錄格式不正確。')
        for entry in self.opening_history:
            if not isinstance(entry, dict):
                raise ValueError('測起手紀錄格式不正確。')
            integer(entry.get('mulligans'), '重抽次數')
            integer(entry.get('seed'), '隨機種子')
        if self.training is not None:
            private = self.training
            if not isinstance(private.get('deck_order'), list) or not isinstance(private.get('prizes'), list):
                raise ValueError('測試牌局缺少隱藏牌庫或獎賞。')
            pool = {cid: q-sum(z.get(cid, 0) for z in self.zones.values()) for cid, q in self.deck.counts.items()}
            hidden = Counter(private['deck_order']) + Counter(private['prizes'])
            if hidden != Counter({cid: q for cid, q in pool.items() if q}):
                raise ValueError('測試牌庫與目前各區域卡牌不一致。')
            if len(private['prizes']) != self.unknown_prizes:
                raise ValueError('測試獎賞與未知獎賞張數不一致。')
            for key in ('seed', 'mulligans', 'turn', 'rng_step'):
                integer(private.get(key), key)
            if type(private.get('first_player')) is not bool or type(private.get('supporter_used')) is not bool:
                raise ValueError('測試牌局先後攻或支援者狀態格式不正確。')

    def clone(self):
        # Flat count maps and physical-card arrays contain immutable scalars.
        # Copy their containers directly; retain deep isolation for unknown or
        # nested rule extensions. Deck/card catalogues remain independently editable.
        result=copy.copy(self)
        result.deck=Deck(self.deck.name,self.deck.cards.copy(),self.deck.counts.copy())
        result.zones={k:v.copy() for k,v in self.zones.items()}
        result.battlefield={k:v.copy() for k,v in self.battlefield.items()}
        result.known_deck_counts=self.known_deck_counts.copy()
        result.turn_conditions=copy.deepcopy(self.turn_conditions);result.rule_context=copy.deepcopy(self.rule_context)
        result.opening_history=copy.deepcopy(self.opening_history)
        if self.training is None:result.training=None
        else:
            result.training={}
            for key,value in self.training.items():
                if isinstance(value,list) and all(isinstance(x,(str,int,float,bool,type(None))) for x in value):result.training[key]=value.copy()
                elif key=='goal_progress' and isinstance(value,dict):
                    gp={}
                    for name,item in value.items():
                        if name=='locations':gp[name]={k:tokens.copy() for k,tokens in item.items()}
                        elif isinstance(item,list) and all(isinstance(x,(str,int,float,bool,type(None))) for x in item):gp[name]=item.copy()
                        elif isinstance(item,dict) and all(isinstance(x,(str,int,float,bool,type(None))) for x in item.values()):gp[name]=item.copy()
                        else:gp[name]=copy.deepcopy(item)
                    result.training[key]=gp
                elif isinstance(value,dict) and all(isinstance(x,(str,int,float,bool,type(None))) for x in value.values()):result.training[key]=value.copy()
                else:result.training[key]=copy.deepcopy(value)
        return result

    def pokemon_stack(self, slot):
        """One Pokemon per seat; verified evolution cards form one stack."""
        cards = self.battlefield[slot]
        ids = [cid for cid, q in cards.items() if q and self.deck.cards[cid].kind in {'basic_pokemon', 'pokemon'}]
        error = f'{BOARD_SLOTS[slot]}只能放一隻寶可夢；進化須疊在相符的寶可夢上，其他寶可夢請放到空位。'
        if any(cards[cid] != 1 for cid in ids):
            raise ValueError(error)
        if len(ids) <= 1:
            return ids
        from .advanced_effects import profile
        def follows(previous,cid):
            p=profile(self.deck.cards[cid])
            if not p:return False
            if p.get('evolves_from')==self.deck.cards[previous].name:return True
            if self.deck.cards[previous].kind!='basic_pokemon' or p.get('stage')!='2階進化':return False
            # A verified Stage 2 may legally skip Stage 1 (e.g. Rare Candy).
            return any(card.name==p.get('evolves_from') and (middle:=profile(card)) and
                       middle.get('stage')=='1階進化' and middle.get('evolves_from')==self.deck.cards[previous].name
                       for card in self.deck.cards.values())
        # Derive order from the verified evolution relation, not JSON key order.
        for first in ids:
            chain, remaining = [first], set(ids)-{first}
            while remaining:
                direct=[cid for cid in remaining if profile(self.deck.cards[cid]) and profile(self.deck.cards[cid]).get('evolves_from')==self.deck.cards[chain[-1]].name]
                options=direct or [cid for cid in remaining if follows(chain[-1],cid)]
                if len(options) != 1:
                    break
                chain.append(options[0])
                remaining.remove(options[0])
            if not remaining:
                return chain
        raise ValueError(error)

    def to_dict(self):
        return {"schema_version": 1, "deck": {"name": self.deck.name, "cards": [dict(asdict(c), quantity=self.deck.counts[cid]) for cid, c in self.deck.cards.items()]},
                "zones": self.zones, "unknown_prizes": self.unknown_prizes, "note": self.note,
                "battlefield": self.battlefield, "training": self.training,
                "opening_history": self.opening_history,"known_deck_counts":self.known_deck_counts,"turn_conditions":self.turn_conditions,
                **({'rule_context':self.rule_context} if self.rule_context else {})}

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != 1:
            raise ValueError("不支援的檔案版本。")
        d = data['deck']
        cards, counts = {}, {}
        for raw in d['cards']:
            row = dict(raw)
            q = row.pop('quantity')
            card = Card(**row)
            if card.card_id in cards:
                raise ValueError("版本 ID 重複。")
            cards[card.card_id], counts[card.card_id] = card, q
        state = cls(Deck(d['name'], cards, counts), data.get('zones', {z: {} for z in ZONES}), data.get('unknown_prizes', 6), data.get('note', ''))
        if 'battlefield' in data:
            state.battlefield = data['battlefield']
        state.training = data.get('training')
        state.opening_history = data.get('opening_history', [])
        state.known_deck_counts=data.get('known_deck_counts',{})
        state.turn_conditions=data.get('turn_conditions',{})
        state.rule_context=data.get('rule_context',{})
        state.validate(False)
        from .deck_knowledge import analysis_state
        state=analysis_state(state)
        state.validate(False)
        return state

    def clear_stale_training(self):
        if self.training is not None:
            pool = Counter({cid: q-sum(z.get(cid, 0) for z in self.zones.values()) for cid, q in self.deck.counts.items()})
            hidden = Counter(self.training['deck_order']) + Counter(self.training['prizes'])
            if +pool != hidden or len(self.training['prizes']) != self.unknown_prizes:
                self.training = None

    def unassigned_board(self):
        assigned = Counter()
        for slot in self.battlefield.values():
            assigned.update(slot)
        return {cid: q-assigned[cid] for cid, q in self.zones['board'].items() if q > assigned[cid]}

    def area_counts(self, area):
        if area == 'deck':
            pool=self.pool();pool.update(self.known_deck_counts);return pool
        if area == 'unassigned':
            return self.unassigned_board()
        if area in BOARD_SLOTS:
            return dict(self.battlefield[area])
        if area in ZONES and area != 'board':
            return dict(self.zones[area])
        raise ValueError('未知的移動區域。')

    def transfer(self, cid, source, destination, quantity=1):
        """Return a validated copy; input correction, not a rule-engine action."""
        integer(quantity)
        if quantity < 1 or source == destination or cid not in self.deck.cards:
            raise ValueError('請選擇不同區域與有效張數。')
        available = self.area_counts(source).get(cid, 0)
        self.area_counts(destination)
        if quantity > available or (source == 'deck' and quantity > self.deck_size()):
            raise ValueError('來源區域卡牌張數不足。')
        new = self.clone()
        if cid in new.known_deck_counts:
            if source=='deck':new.known_deck_counts[cid]-=quantity
            if destination=='deck':new.known_deck_counts[cid]+=quantity
        if new.training and source!='deck' and destination!='deck':
            from .goal_progress import move
            def zone(area):return 'board' if area in BOARD_SLOTS or area=='unassigned' else area
            new.training['last_moved_tokens']=move(new,cid,zone(source),zone(destination),quantity)
        if new.training:
            new.training.pop('bench_trigger', None)
        for area, change in ((source, -quantity), (destination, quantity)):
            if area == 'deck':
                continue
            if area in BOARD_SLOTS:
                new.battlefield[area][cid] = new.battlefield[area].get(cid, 0)+change
                zone = 'board'
            elif area == 'unassigned':
                zone = 'board'
            else:
                zone = area
            new.zones[zone][cid] = new.zones[zone].get(cid, 0)+change
        new.clear_stale_training()
        new.validate(False)
        return new
