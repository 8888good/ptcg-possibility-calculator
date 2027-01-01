"""Closed effect programs shared by the battle and probability engines.

Bindings require complete imported text; Pokemon metadata also pins identity. The
interpreter never runs code supplied by a card or a downloaded document.
"""
import hashlib,json,unicodedata
from functools import lru_cache
from .models import CONFIG_ROOT

def normalized(text):
    return ''.join(unicodedata.normalize('NFKC',text or '').replace('爲','為').split())

@lru_cache(maxsize=1)
def registry():
    path=CONFIG_ROOT/'config/shared_card_effects.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'schema_version':2,'bindings':{}}
    from .effect_templates import library
    return {**data,'templates':library()['templates']}

@lru_cache(maxsize=8192)
def binding(card):
    row=registry()['bindings'].get(card.card_id)
    if not row or (card.name,card.mark,card.kind,card.subtype)!=(row['name'],row['mark'],row['kind'],row['subtype']):return None
    if hashlib.sha256(normalized(card.effect_text).encode()).hexdigest()!=row['text_sha256']:return None
    return row

@lru_cache(maxsize=8192)
def effect_binding(card):
    row=binding(card)
    if row and row.get('template'):return row
    # Reprints and imported aliases with the same complete Trainer text use
    # the same closed program. This never borrows Pokemon metadata or powers.
    if card.kind=='trainer' and card.mark in {'H','I','J'}:
        digest=hashlib.sha256(normalized(card.effect_text).encode()).hexdigest()
        known=next((r for r in registry()['bindings'].values() if r.get('scope')=='trainer' and r['subtype']==card.subtype and r['text_sha256']==digest),None)
        if known:return known
        if card.subtype in {'物品卡','支援者卡'}:
            from .effect_compiler import compile_text
            from .effect_templates import encode_draw
            parsed=compile_text(card.effect_text,'tc')
            if parsed and not(parsed.get('first_turn') and card.subtype!='支援者卡'):return dict(scope='trainer',**encode_draw(parsed))
    return None

@lru_cache(maxsize=8192)
def program(card,scope=None):
    row=effect_binding(card)
    if not row or 'template' not in row or (scope and row.get('scope')!=scope):return None
    from .effect_templates import instantiate
    return instantiate(row)

def draw_count(state,cid):
    p=program(state.deck.cards[cid]);t={**state.rule_context,**state.turn_conditions,**(state.training or {})}
    if not p:raise ValueError('此版本沒有共用效果綁定。')
    count=p['draw']['count'];mode=p['draw']['mode']
    held=sum(state.zones['hand'].values())-(1 if p['scope']=='trainer' else 0)
    if p['hand'] in {'discard','shuffle'}:held=0
    if mode=='until':return max(0,count-held)
    def condition(n):
        threshold=p['draw']['threshold'];comparison=p['draw']['comparison']
        return n==threshold if comparison=='exact' else n<=threshold if comparison=='at_most' else n>=threshold
    if mode=='own_prizes':
        return p['draw']['alternative'] if condition(state.unknown_prizes+sum(state.zones['prize'].values())) else count
    if mode=='opponent_prizes':
        n=t.get('opponent_prizes_remaining')
        if type(n) is not int or not 0<=n<=6:raise ValueError('請先設定對手剩餘獎賞張數（0至6），才能計算這張卡的抽牌數。')
        return p['draw']['alternative'] if condition(n) else count
    if mode=='ancient':
        from .advanced_effects import field_slots,top_pokemon
        total=0
        for slot in field_slots(state):
            row=binding(state.deck.cards[top_pokemon(state,slot)])
            if not row or 'tags' not in row:raise ValueError('場上寶可夢的古代標記資料尚未核對。')
            total+=p['draw']['tag'] in row['tags']
        return total*count
    if mode!='fixed':raise ValueError('未知的抽牌模式。')
    return count

def draw_status(state,cid):
    try:n=draw_count(state,cid)
    except ValueError as exc:return None,str(exc)
    p=program(state.deck.cards[cid]);available=state.deck_size()
    if sum(state.zones['hand'].values())-(p['scope']=='trainer')<p.get('cost',{}).get('discard_hand',0):return False,'手牌不足以支付棄牌代價。'
    if p['hand']=='shuffle':available+=sum(state.zones['hand'].values())-1
    return (True,'') if n>0 and available>0 else (False,'沒有可抽取的卡牌，或手牌已達此效果上限。')

def first_turn_allowed(card):
    p=program(card,'trainer')
    if p:return bool(p.get('first_turn'))
    from .zone_effects import spec
    p=spec(card);return bool(p and p.get('scope')=='trainer' and p.get('first_turn'))

def trainer_spec(card):
    p=program(card,'trainer')
    if not p:return None
    return {'key':'auto_shuffle_draw' if p['hand']=='shuffle' else 'auto_draw','count':p['draw']['count'],
        'supporter':card.subtype=='支援者卡','hand_action':p['hand'],'shared_template':effect_binding(card)['template'],
        'label':{'keep':'抽牌','shuffle':'手牌洗回後抽牌','discard':'棄掉其餘手牌後抽牌'}[p['hand']]}

def profile(card):
    row=binding(card)
    return row.get('profile') if row else None

def ability_status(state,slot):
    from .advanced_effects import top_pokemon,blocked
    from .zone_effects import source_token
    cid=top_pokemon(state,slot)
    if not cid:return False,'此位置沒有寶可夢。'
    p=program(state.deck.cards[cid],'ability')
    if not p:return None,'此特性沒有共用模板。'
    t={**state.rule_context,**state.turn_conditions,**(state.training or {})}
    if not t.get('turn') or t.get('game_over') or t.get('_path_ended'):return False,'目前不是可操作的自己回合。'
    if t.get('ability_locked') or t.get('pending_search') or blocked(state,cid):return False,'目前無法使用特性。'
    if p.get('active_only') and slot!='active':return False,'此特性僅能在戰鬥場使用。'
    if sum(state.zones['hand'].values())<p.get('cost',{}).get('discard_hand',0):return False,'手牌不足以支付此特性的棄牌代價。'
    key='shared-group:'+p['group'] if p.get('group') else 'shared:'+source_token(state.clone(),slot)
    if t.get('abilities_used',{}).get(key):return False,'本回合已使用此特性。'
    return draw_status(state,cid)

def cost_options(state,cid,protected_ids=()):
    from itertools import combinations_with_replacement
    from collections import Counter
    p=program(state.deck.cards[cid]);n=p.get('cost',{}).get('discard_hand',0) if p else 0
    if not n:return [{}]
    hand=Counter(state.zones['hand'])
    if p['scope']=='trainer':hand[cid]-=1
    ids=sorted(k for k,q in hand.items() if q and k not in protected_ids)
    options=[]
    for picks in combinations_with_replacement(ids,n):
        cost=Counter(picks)
        if all(q<=hand[k] for k,q in cost.items()):options.append(dict(cost))
    return options

def use_ability(state,slot,discard=None):
    from .advanced_effects import top_pokemon
    from .zone_effects import source_token
    from . import training as core
    cid=top_pokemon(state,slot);allowed,reason=ability_status(state,slot)
    if allowed is not True:raise ValueError(reason)
    new=state.clone();p=program(state.deck.cards[cid],'ability')
    from .goal_progress import ensure,move
    ensure(new);cost=discard or {}
    if cost not in cost_options(state,cid):raise ValueError('請選擇符合此特性棄牌張數的手牌。')
    for held,q in cost.items():
        move(new,held,'hand','discard',q)
        new.zones['hand'][held]-=q
        new.zones['discard'][held]=new.zones['discard'].get(held,0)+q
    token=source_token(new,slot)
    key='shared-group:'+p['group'] if p.get('group') else 'shared:'+token
    new.training.pop('bench_trigger',None)
    new.training.setdefault('abilities_used',{})[key]=True
    drawn=core.draw_into_hand(new,draw_count(state,cid))
    expense='棄掉'+str(sum(cost.values()))+'張手牌，' if cost else ''
    core.log(new,f'使用{binding(state.deck.cards[cid])["ability_name"]}：{expense}抽{len(drawn)}張。')
    new.validate();return new
