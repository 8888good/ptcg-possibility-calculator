"""Verified current-turn effects and public conditional battle facts.

Opponent identities and future attacks are never invented. Public zone counts
can be supplied; unknown opponent counts remain unknown. Briar's bonus requires
an explicit conditional knockout and finishes this turn after taking the prize.
"""
from collections import Counter
import unicodedata

RED_TEXT='這張卡只有在對手剩餘獎賞卡的張數為3張以下時才可使用。 對手將對手自己的手牌全部翻回反面並重洗，放回牌庫下方。然後，對手從牌庫抽出3張卡。'
BRIAR_TEXT='這張卡只有在對手剩餘獎賞卡的張數為2張時才可使用。 在這個回合，若對手的戰鬥寶可夢因自己的「太晶」寶可夢使用的招式的傷害而【昏厥】了，則多獲得1張獎賞卡。'
OVERGROWTH_TEXT='只要這隻寶可夢在場上，自己的所有寶可夢身上附加的「基本【草】能量」卡，視為各提供2個【草】能量。這個特性的效果不會重複。'
SPECS={'red_card':('特殊紅牌','物品卡',RED_TEXT),'briar':('白蕾雅','支援者卡',BRIAR_TEXT)}
PUBLIC_KEYS=('opponent_prizes_remaining','opponent_hand_count','opponent_deck_count','opponent_effects','damage_by_slot','briar_bonus','tera_knockout_assumed','passive_abilities_suppressed','_path_ended')

def normalize(text):return ''.join(unicodedata.normalize('NFKC',text).translate(str.maketrans({'〖':'【','〗':'】'})).split())

def effect_key(card):
    return next((key for key,(name,subtype,text) in SPECS.items() if card.kind=='trainer' and card.name==name and card.subtype==subtype and normalize(card.effect_text)==normalize(text)),None)

def passive_key(card):
    return 'overgrowth' if card.kind=='pokemon' and card.name=='大竺葵' and normalize(card.effect_text)==normalize(OVERGROWTH_TEXT) else None

def context(state):
    return {**state.rule_context,**state.turn_conditions,**(state.training or {})}

def use_condition(state,key):
    t=context(state);remaining=t.get('opponent_prizes_remaining')
    # Earlier user instruction: assume opponent-dependent use conditions when
    # unspecified. An explicit supplied count always overrides that assumption.
    if remaining is not None:
        if key=='red_card' and remaining>3:return False,'特殊紅牌需要對手剩餘獎賞3張以下。'
        if key=='briar' and remaining!=2:return False,'白蕾雅需要對手剩餘獎賞恰好2張。'
    if key=='red_card' and t.get('opponent_hand_count')==0:return False,'對手沒有手牌可放回牌庫，不能使用特殊紅牌。'
    return True,''

def apply(state,cid):
    from . import training as core
    from .goal_progress import ensure,move
    core.require_training(state);key=effect_key(state.deck.cards[cid]);t=context(state)
    if key is None:raise ValueError('此版本不是已核對的本回合效果。')
    allowed,reason=use_condition(state,key)
    if not allowed:raise ValueError(reason)
    if t.get('turn',0)<1 or not state.zones['hand'].get(cid):raise ValueError('請在自己回合使用手牌中的卡。')
    if key=='red_card' and t.get('item_locked'):raise ValueError('本回合禁止使用物品。')
    if key=='briar':
        from .rule_engine import RuleEngine
        allowed,reason=RuleEngine.supporter_status(state)
        if not allowed:raise ValueError(reason)
    new=state.clone();ensure(new);new.training.pop('bench_trigger',None)
    move(new,cid,'hand','discard',used=True);new.zones['hand'][cid]-=1;new.zones['discard'][cid]=new.zones['discard'].get(cid,0)+1
    if key=='briar':
        new.training['supporter_used']=True
        new.training['briar_bonus']=dict(source=cid,turn=t['turn'],claimed=False)
        core.log(new,'使用白蕾雅：啟用本回合太晶招式擊倒戰鬥寶可夢時的額外1張獎賞；尚未發生擊倒或取獎。')
    else:
        hand=t.get('opponent_hand_count');deck=t.get('opponent_deck_count')
        event=dict(effect=key,turn=t['turn'],hand_to_bottom=hand,draw_limit=3,shuffled_returned_hand_only=True)
        # The old deck stays above the shuffled returned hand. This is not a
        # whole-deck shuffle and never moves any of our own deck's cards.
        total=hand+deck if hand is not None and deck is not None else None
        drawn=min(3,total) if total is not None else 3 if (deck or 0)>=3 or (hand or 0)>=3 else None
        new.training['opponent_hand_count']=drawn
        new.training['opponent_deck_count']=total-drawn if total is not None else None
        event.update(drawn=drawn,draw_bounds=[drawn,drawn] if drawn is not None else [0,3])
        new.training.setdefault('opponent_effects',[]).append(event)
        core.log(new,'使用特殊紅牌：對手手牌洗勻置於牌庫底，再抽最多3張；'+('對手手牌／牌庫張數已更新。' if total is not None else '未提供的對手張數保持未知。'))
    if t.get('opponent_prizes_remaining') is None:core.log(new,'未指定對手獎賞張數，依設定假設此卡使用條件成立。')
    new.validate();return new

def passive_active(state,cid):
    from .advanced_effects import field_slots,top_pokemon
    return bool(not context(state).get('passive_abilities_suppressed') and any(top_pokemon(state,slot)==cid for slot in field_slots(state)))

def energy_provision(state,slot):
    from .advanced_effects import field_slots,top_pokemon
    boosted=any(passive_key(state.deck.cards[top_pokemon(state,s)]) and passive_active(state,top_pokemon(state,s)) for s in field_slots(state))
    units=Counter();physical=Counter()
    for cid,q in state.battlefield[slot].items():
        c=state.deck.cards[cid]
        if c.kind=='basic_energy':
            physical[c.basic_energy_type]+=q
            units[c.basic_energy_type]+=q*(2 if boosted and c.basic_energy_type=='草' else 1)
    return dict(physical=dict(physical),units=dict(units),grass_doubled=bool(boosted))

def heal(state,slot,amount):
    damage=context(state).get('damage_by_slot',{}).get(slot,0)
    restored=min(damage,amount)
    table=dict(context(state).get('damage_by_slot',{}));table[slot]=damage-restored
    state.training['damage_by_slot']=table
    return restored

def bonus_source(state):
    t=context(state);bonus=t.get('briar_bonus') or {}
    return bonus.get('source','') if (bonus.get('turn')==t.get('turn') and not bonus.get('claimed') and not t.get('_path_ended') and t.get('tera_knockout_assumed') and state.unknown_prizes+sum(state.zones['prize'].values())>0) else ''

def claim_bonus(state,target=None):
    from .training import take_prize,log
    if not bonus_source(state):raise ValueError('尚未啟用白蕾雅、未指定太晶擊倒情境，或沒有額外獎賞可取。')
    if target is not None:
        if not state.zones['prize'].get(target,0):raise ValueError('此卡不是已公開且尚未取得的獎賞。')
        from .goal_progress import ensure,move
        new=state.clone();ensure(new);move(new,target,'prize','hand');new.zones['prize'][target]-=1;new.zones['hand'][target]=new.zones['hand'].get(target,0)+1
    else:new=take_prize(state)
    new.training['briar_bonus']['claimed']=True;new.training['_path_ended']=True
    log(new,'依指定太晶招式擊倒情境，取得白蕾雅額外1張獎賞並結束本回合；一般擊倒獎賞須另計，沒有自動預測攻擊。')
    new.validate();return new

def bonus_actions(state):
    source=bonus_source(state)
    if not source:return []
    return ([('briar_bonus',source,{})] if state.unknown_prizes else [])+[('briar_bonus',source,{'known_prize':cid}) for cid,q in state.zones['prize'].items() if q]

def reset_turn(state):
    if state.training:
        state.training.pop('briar_bonus',None);state.training.pop('_path_ended',None)
        state.training['tera_knockout_assumed']=False
    state.rule_context.pop('briar_bonus',None);state.rule_context['tera_knockout_assumed']=False
