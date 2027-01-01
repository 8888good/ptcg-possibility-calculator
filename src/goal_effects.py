"""Verified direct placement/evolution effects used by the typed rule engine.

Source texts: official TW Nest Ball /2917/, Rare Candy /7720/ and Forest of
Vitality /18412/. Forest timing Q&A: official TW rules/search/?pageNo=54.
Imported text is compared in full; a familiar name never grants support.
"""
import unicodedata
from .advanced_effects import profile,top_pokemon,field_slots,play_hand_to_slot

NEST_TEXT='從自己的牌庫抽出1張【基礎】寶可夢，放置於備戰區。並且重洗牌庫。'
CANDY_TEXT='從自己的手牌選擇1張【2階進化】寶可夢卡，放置於自己的場上的可進化成那隻寶可夢的【基礎】寶可夢身上，跳過【1階進化】完成進化。（無法對自己的最初回合或剛使出的寶可夢使用。）'
FOREST_TEXT='雙方的所有【草】寶可夢就算在剛使出的回合（自己的最初回合除外）也可進化成【草】寶可夢。'
CHARM_TEXT='附有這張卡的【基礎】寶可夢的最大HP增加「50」。'


def normalize(text):
    return ''.join(unicodedata.normalize('NFKC',text).translate(str.maketrans({'〖':'【','〗':'】'})).split())


def new_effect_key(card):
    if card.kind!='trainer' or card.subtype!='物品卡':return None
    if card.name=='巢穴球' and normalize(card.effect_text)==normalize(NEST_TEXT):return 'nest_ball'
    if card.name in {'神奇糖果','稀有糖果'} and normalize(card.effect_text)==normalize(CANDY_TEXT):return 'rare_candy'
    return None


def verified_tool(card):
    # Effect application is deliberately separate from attachment. This one
    # ordinary printed Tool is verified; unknown special attachment text is N/A.
    return card.name=='勇氣護符' and card.subtype=='寶可夢道具' and normalize(card.effect_text)==normalize(CHARM_TEXT)

def verified_forest(card):
    return card.kind=='trainer' and card.subtype=='競技場卡' and card.name=='活力森林' and normalize(card.effect_text)==normalize(FOREST_TEXT)


def forest_override(state,evolution,slot):
    current=top_pokemon(state,slot)
    if not current or state._rule_value('turn',1)<=1:return False
    before,after=profile(state.deck.cards[current]),profile(state.deck.cards[evolution])
    return bool(before and after and state.deck.cards[current].name==after.get('evolves_from') and before.get('type')==after.get('type')=='Grass' and any(
        q and verified_forest(state.deck.cards[k])
        for k,q in state.battlefield['stadium'].items()))


def candy_pairs(state):
    """Known-hand evolution targets; never inspect the hidden deck."""
    t=state.training or {};turn=t.get('turn',1)
    if turn<=1:return []
    pairs=[]
    for slot in field_slots(state):
        basic=top_pokemon(state,slot);b=state.deck.cards[basic]
        if b.kind!='basic_pokemon' or slot not in t.get('entered_turn',{}) or t['entered_turn'][slot]>=turn:continue
        if t.get('evolved_turn',{}).get(slot)==turn:continue
        for cid,q in state.zones['hand'].items():
            p=profile(state.deck.cards[cid])
            if not q or not p or p.get('stage')!='2階進化':continue
            # Find the verified middle stage in the imported catalogue. Missing
            # ancestry is unknown, not a guessed species-name conversion.
            middle=[profile(card) for card in state.deck.cards.values() if card.name==p.get('evolves_from')]
            if any(m and m.get('stage')=='1階進化' and m.get('evolves_from')==b.name for m in middle):pairs.append((slot,cid))
    return pairs


def _consume(state,cid):
    from .goal_progress import move
    new=state.clone();move(new,cid,'hand','discard',used=True)
    new.zones['hand'][cid]-=1;new.zones['discard'][cid]=new.zones['discard'].get(cid,0)+1
    new.training.pop('bench_trigger',None)
    return new


def begin_nest_search(state,cid,slot):
    if new_effect_key(state.deck.cards[cid])!='nest_ball':raise ValueError('此印刷版本不是已核對的巢穴球。')
    if not slot.startswith('bench') or top_pokemon(state,slot):raise ValueError('請選擇空備戰席。')
    if state.deck_size()<1:raise ValueError('牌庫沒有卡。')
    new=_consume(state,cid)
    new.training['pending_search']={'key':'nest_ball','source_card_id':cid,'slot':slot}
    return new


def finish_direct_search(state,target=None,slot=None):
    from .goal_progress import move
    from . import training as core
    pending=(state.training or {}).get('pending_search',{})
    if not isinstance(pending,dict) or pending.get('key')!='nest_ball':raise ValueError('沒有待處理的巢穴球檢索。')
    slot=slot or pending['slot']
    if top_pokemon(state,slot):raise ValueError('該備戰席已有寶可夢。')
    if target is not None and (target not in state.training['deck_order'] or state.deck.cards[target].kind!='basic_pokemon'):raise ValueError('巢穴球只能將牌庫內的基礎寶可夢直接放入備戰區。')
    new=state.clone();new.training.pop('pending_search')
    if target is not None:
        tokens=move(new,target,'deck','board');new.training['deck_order'].remove(target)
        new.zones['board'][target]=new.zones['board'].get(target,0)+1;new.battlefield[slot][target]=1
        new.training.setdefault('entered_turn',{})[slot]=new.training['turn']
        new.training.setdefault('ability_source_tokens',{})[slot]=tokens[0]
        # Not played from hand: no Meow entry trigger and no acquired-to-hand event.
    from .deck_knowledge import observe_deck
    observe_deck(new);core.shuffle_deck(new);new.validate();return new


def use_candy(state,cid,slot,evolution):
    if new_effect_key(state.deck.cards[cid])!='rare_candy' or (slot,evolution) not in candy_pairs(state):raise ValueError('沒有符合神奇糖果的進化對象、手牌或進化時機。')
    new=_consume(state,cid)
    from .goal_progress import move
    move(new,evolution,'hand','board',used=True);new.zones['hand'][evolution]-=1
    new.zones['board'][evolution]=new.zones['board'].get(evolution,0)+1;new.battlefield[slot][evolution]=1
    new.training.setdefault('evolved_turn',{})[slot]=new.training['turn']
    new.validate();return new


def attach_tool(state,cid,slot):
    from .goal_progress import move
    new=state.clone();move(new,cid,'hand','board',used=True);new.zones['hand'][cid]-=1
    new.zones['board'][cid]=new.zones['board'].get(cid,0)+1;new.battlefield[slot][cid]=new.battlefield[slot].get(cid,0)+1
    new.training.pop('bench_trigger',None);new.validate();return new
