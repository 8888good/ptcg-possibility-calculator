"""Two-player physical-card state, independent of the legacy single-player board."""
from dataclasses import dataclass,field,asdict
from collections import Counter
from copy import deepcopy
import json,random,uuid

@dataclass(frozen=True)
class DuelCard:
    card_id:str
    name:str
    mark:str=''
    kind:str='trainer'
    subtype:str=''
    hp:int=0
    element:str=''
    stage:int=0
    evolves_from:str=''
    weakness:str=''
    weakness_multiplier:int=2
    resistance:str=''
    resistance_amount:int=30
    retreat:int=0
    prizes:int=1
    basic_energy:str=''
    ace_spec:bool=False
    attacks:tuple=()
    abilities:tuple=()
    program:tuple=()
    hooks:tuple=()
    bindings:tuple=()
    tags:tuple=()
    issues:tuple=()
    source:str=''
    source_hash:str=''

    @property
    def pokemon(self):return self.kind in {'basic_pokemon','pokemon'}

@dataclass
class DuelPokemon:
    uid:str
    stack:list
    energy:list=field(default_factory=list)
    tools:list=field(default_factory=list)
    damage:int=0
    conditions:set=field(default_factory=set)
    entered_turn:int=0
    evolved_turn:int=-1
    markers:dict=field(default_factory=dict)

    def tokens(self):return self.stack+self.energy+self.tools

@dataclass
class DuelPlayer:
    name:str
    deck:list=field(default_factory=list)
    hand:list=field(default_factory=list)
    discard:list=field(default_factory=list)
    prizes:list=field(default_factory=list)
    lost:list=field(default_factory=list)
    active:DuelPokemon|None=None
    bench:list=field(default_factory=list)
    turns:int=0
    mulligans:int=0
    setup_done:bool=False
    usage:dict=field(default_factory=dict)

    def board(self):return ([self.active] if self.active else [])+self.bench

@dataclass
class DuelState:
    catalog:dict
    cards:dict
    owners:dict
    players:list
    seed:int=1
    rng_step:int=0
    active_player:int=0
    first_player:int=0
    turn:int=0
    phase:str='setup'
    stadium:str|None=None
    pending:dict|None=None
    resolution:dict|None=None
    winner:int|None=None
    result:str=''
    events:list=field(default_factory=list)
    markers:dict=field(default_factory=dict)

    def clone(self):return deepcopy(self,{id(self.catalog):self.catalog})
    def card(self,token):return self.catalog[self.cards[token]]
    def pokemon(self,uid):
        for side,player in enumerate(self.players):
            for pokemon in player.board():
                if pokemon.uid==uid:return side,pokemon
        raise ValueError('找不到指定的場上寶可夢。')
    def shuffle(self,cards):
        self.rng_step+=1;random.Random(f'{self.seed}:{self.rng_step}').shuffle(cards)
    def coin(self):
        self.rng_step+=1;return random.Random(f'{self.seed}:{self.rng_step}').randrange(2)==1
    def record(self,kind,**fields):self.events.append({'kind':kind,'turn':self.turn,**fields})

    def validate(self):
        if len(self.players)!=2 or self.active_player not in {0,1}:raise ValueError('雙方牌局格式不正確。')
        seen=[]
        for side,player in enumerate(self.players):
            if len(player.prizes)>6:raise ValueError('獎賞不得超過6張。')
            for zone in ('deck','hand','discard','prizes','lost'):
                for token in getattr(player,zone):
                    if self.owners.get(token)!=side:raise ValueError('卡牌所屬玩家不符。')
                    seen.append(token)
            for pokemon in player.board():
                if not pokemon.stack or not self.card(pokemon.stack[-1]).pokemon:raise ValueError('場上位置缺少寶可夢。')
                if pokemon.damage<0 or pokemon.damage%10:raise ValueError('傷害必須為非負且為10的倍數。')
                if not pokemon.conditions<={'poisoned','burned','asleep','paralyzed','confused'}:raise ValueError('未知特殊狀態。')
                if len(pokemon.conditions&{'asleep','paralyzed','confused'})>1:raise ValueError('睡眠、麻痺、混亂不可同時存在。')
                if any(self.owners.get(token)!=side for token in pokemon.tokens()):raise ValueError('場上卡牌所屬玩家不符。')
                seen.extend(pokemon.tokens())
        if self.stadium:seen.append(self.stadium)
        if set(self.cards)!=set(self.owners) or any(cid not in self.catalog for cid in self.cards.values()):raise ValueError('卡牌目錄或所屬玩家資料不完整。')
        if any(self.catalog[cid].issues for cid in set(self.cards.values())):raise ValueError('此牌局包含尚未完成對戰效果的卡牌。')
        if self.phase not in {'setup','main','checkup','finished','draw'}:raise ValueError('未知對戰階段。')
        if Counter(self.owners.values())!={0:60,1:60}:raise ValueError('雙方原始牌組須各有60張實體卡。')
        if Counter(seen)!=Counter(self.cards.keys()):raise ValueError('雙方牌局的實體卡牌不守恆。')

    def to_dict(self):
        data=asdict(self)
        for player in data['players']:
            for pokemon in ([player['active']] if player['active'] else [])+player['bench']:pokemon['conditions']=sorted(pokemon['conditions'])
        return {'schema_version':'duel-1',**data}

    @classmethod
    def from_dict(cls,data):
        if data.get('schema_version')!='duel-1':raise ValueError('不支援的雙方牌局版本。')
        raw=deepcopy(data);raw.pop('schema_version')
        raw['catalog']={cid:DuelCard(**{**card,**{k:tuple(card.get(k,())) for k in ('attacks','abilities','program','hooks','bindings','tags','issues')}}) for cid,card in raw['catalog'].items()}
        for player in raw['players']:
            if player.get('active'):player['active']=DuelPokemon(**{**player['active'],'conditions':set(player['active']['conditions'])})
            player['bench']=[DuelPokemon(**{**pokemon,'conditions':set(pokemon['conditions'])}) for pokemon in player['bench']]
        raw['players']=[DuelPlayer(**player) for player in raw['players']]
        state=cls(**raw);state.validate();return state

    def public_view(self,viewer):
        data=self.to_dict();data.pop('seed');data.pop('rng_step');data.pop('cards');data.pop('owners');data.pop('resolution')
        visible=set()
        for side,player in enumerate(data['players']):
            for zone in ('deck','prizes'):player[zone]={'count':len(player[zone])}
            if side!=viewer:player['hand']={'count':len(player['hand'])}
            else:
                player['hand']=[{'token':token,'card_id':self.cards[token]} for token in self.players[side].hand]
                visible.update(self.cards[token] for token in self.players[side].hand)
            for zone in ('discard','lost'):player[zone]=[{'token':token,'card_id':self.cards[token]} for token in getattr(self.players[side],zone)]
            for zone in ('discard','lost'):visible.update(self.cards[token] for token in getattr(self.players[side],zone))
            for pokemon in ([player['active']] if player['active'] else [])+player['bench']:
                if self.phase!='setup' or side==viewer:visible.update(self.cards[token] for zone in ('stack','energy','tools') for token in pokemon[zone])
                for zone in ('stack','energy','tools'):pokemon[zone]=[{'token':token,'card_id':self.cards[token]} for token in pokemon[zone]]
            if self.phase=='setup' and side!=viewer:
                if player['active']:player['active']={'face_down':True}
                player['bench']=[{'face_down':True} for _ in player['bench']]
        if data['pending'] and data['pending'].get('player')!=viewer:
            data['pending']={k:v for k,v in data['pending'].items() if k not in {'options','cards','private'}}
        elif data['pending'] and data['pending']['type']=='cards':
            tokens=data['pending']['options'];visible.update(self.cards[token] for token in tokens)
            data['pending']['options']=[{'token':token,'card_id':self.cards[token]} for token in tokens]
        if self.stadium:
            visible.add(self.cards[self.stadium]);data['stadium']={'token':self.stadium,'card_id':self.cards[self.stadium]}
        # Private choice logs and raw RNG facts cannot be opponent observations.
        data['events']=[event for event in self.events if event.get('private_to') in {None,viewer}]
        for event in data['events']:
            if event.get('card_id'):visible.add(event['card_id'])
            visible.update(event.get('card_ids',[]))
        data['catalog']={cid:asdict(self.catalog[cid]) for cid in visible}
        return data

def validate_duel_deck(catalog,counts):
    if sum(counts.values())!=60 or any(type(q) is not int or q<1 for q in counts.values()):raise ValueError('牌組必須由60張卡組成。')
    names=Counter();ace=basics=0
    for cid,q in counts.items():
        if cid not in catalog:raise ValueError('牌組包含尚無對戰資料的印刷版本：'+cid)
        card=catalog[cid]
        if card.issues:raise ValueError(card.name+'尚未完成對戰效果：'+'；'.join(card.issues))
        if card.card_id!=cid or (card.pokemon and (type(card.hp) is not int or card.hp<1)):raise ValueError('卡牌版本或HP資料不正確。')
        if card.kind=='special_energy' or card.subtype in {'競技場卡','寶可夢道具'} or card.hooks:raise ValueError(card.name+'的持續／特殊規則尚未接入雙方引擎。')
        if card.basic_energy and card.basic_energy not in {'Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal'}:raise ValueError('基本能量種類不正確。')
        if card.kind!='basic_energy' and card.mark not in {'H','I','J'}:raise ValueError('只接受H／I／J卡牌與基本能量。')
        if card.kind!='basic_energy':names[card.name]+=q
        ace+=q if card.ace_spec else 0;basics+=q if card.kind=='basic_pokemon' else 0
    if any(q>4 for q in names.values()) or ace>1 or not basics:raise ValueError('同名上限、ACE SPEC或基礎寶可夢數量不合法。')

def new_duel(catalog,decks,seed=1,first_player=0,names=('玩家1','玩家2')):
    if len(decks)!=2 or first_player not in {0,1}:raise ValueError('需要雙方牌組及正確先攻玩家。')
    cards={};owners={};players=[]
    for side,counts in enumerate(decks):
        validate_duel_deck(catalog,counts);tokens=[]
        for cid,q in counts.items():
            for index in range(q):
                token=f'p{side}-{uuid.uuid4().hex}';cards[token]=cid;owners[token]=side;tokens.append(token)
        players.append(DuelPlayer(names[side],deck=tokens))
    state=DuelState(catalog,cards,owners,players,seed=seed,active_player=first_player,first_player=first_player)
    for side,player in enumerate(players):
        while True:
            state.shuffle(player.deck);player.hand=player.deck[:7];del player.deck[:7]
            if any(state.card(token).kind=='basic_pokemon' for token in player.hand):break
            player.mulligans+=1;player.deck.extend(player.hand);player.hand=[]
            if player.mulligans>10000:raise ValueError('起手重抽次數超過上限。')
        player.prizes=player.deck[:6];del player.deck[:6]
    state.record('setup',mulligans=[p.mulligans for p in players]);state.validate();return state
