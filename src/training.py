"""Persistent training worlds and the first three interactive card effects.

Hidden information is used to resolve real draws, never by the probability
solver to choose a strategy. Saving a training session includes its private
world so future draws remain consistent after reopening.
"""
from collections import Counter
from datetime import datetime, timezone
import copy
import random
import secrets
from .models import GameState, integer

EFFECTS = {
    'ultra_ball': ('高級球', '這張卡必須將自己的2張手牌丟棄才可使用。 從自己的牌庫選擇1張寶可夢卡，在給對手看過後加入手牌。並且重洗牌庫。'),
    'lillie': ('莉莉艾的決意', '將自己的手牌全部放回牌庫並重洗。然後，從牌庫抽出6張卡。若自己剩餘獎賞卡的張數為6張，則改為抽出8張卡。'),
    'stretcher': ('夜間擔架', '從自己的棄牌區選擇1張寶可夢卡或者基本能量卡，在給對手看過後加入手牌。'),
}


def effect_key(card):
    from .current_turn_effects import effect_key as current_key
    known=current_key(card)
    if known:return known
    if card.kind=='trainer' and card.name=='老大的指令' and ''.join(card.effect_text.split())=='選擇1隻對手的備戰寶可夢，與戰鬥寶可夢互換。':return 'boss'
    for key, (name, text) in EFFECTS.items():
        if card.kind == 'trainer' and card.name == name and ''.join(card.effect_text.split()) == ''.join(text.split()):
            return key
    from .advanced_effects import extra_effect_key
    known=extra_effect_key(card)
    if known:return known
    from .auto_support import auto_key
    return auto_key(card)


def pokemon(card):
    return card.kind in {'basic_pokemon', 'pokemon'}


def require_training(state, allow_pending=False, allow_ended=False):
    state.validate()
    if state.training is None:
        raise ValueError('請先按「測起手」建立隨機測試牌局。手動修改牌庫／獎賞後，也需要重新測起手。')
    if state.training.get('game_over'):
        raise ValueError('此測試牌局已因回合開始無牌可抽而結束，請重新測起手。')
    if state.training.get('_path_ended') and not allow_ended:raise ValueError('本回合已結束，請開始下個回合。')
    if state.training.get('pending_search') and not allow_pending:
        raise ValueError('請先在紫色使用區繼續並完成待處理的檢索。')


def log(state, message):
    state.training.setdefault('log', []).append(message)


def shuffle_deck(state):
    state.training.pop('_path_order',None)
    state.training['rng_step'] += 1
    rng = random.Random(f'{state.training["seed"]}:{state.training["rng_step"]}')
    from .goal_progress import shuffle
    shuffle(state,rng)


def deal_opening(state, seed=None, first_player=True):
    state.deck.validate()
    if seed is None:
        seed = secrets.randbits(64)
    integer(seed, '隨機種子')
    rng = random.Random(seed)
    original = [cid for cid, count in state.deck.counts.items() for _ in range(count)]
    mulligans = 0
    while True:
        cards = original.copy()
        rng.shuffle(cards)
        hand = cards[:7]
        if any(state.deck.cards[cid].kind == 'basic_pokemon' for cid in hand):
            break
        mulligans += 1
        if mulligans >= 10000:
            raise ValueError('重抽次數達到安全上限，請檢查基礎寶可夢資料。')
    remaining = cards[7:]
    rng.shuffle(remaining)
    new = GameState(copy.deepcopy(state.deck), unknown_prizes=6)
    new.zones['hand'] = dict(Counter(hand))
    new.training = {'seed': seed, 'mulligans': mulligans, 'deck_order': remaining[6:], 'prizes': remaining[:6],
                    'rng_step': 0, 'turn': 0, 'first_player': bool(first_player), 'supporter_used': False,
                    'log': [f'起手完成：7 張手牌、6 張隱藏獎賞，重抽 {mulligans} 次。']}
    new.opening_history = copy.deepcopy(state.opening_history) + [
        {'seed': seed, 'mulligans': mulligans, 'created_at': datetime.now(timezone.utc).isoformat()}]
    new.note = '測起手練習牌局；獎賞預設隱藏，手動修改隱藏區域會結束固定牌庫測試。'
    new.validate()
    return new


def draw_into_hand(state, count):
    integer(count)
    from .path_randomness import prepare
    prepare(state,count)
    from .goal_progress import ensure,move
    ensure(state)
    cards = state.training['deck_order'][:count]
    for cid in cards:move(state,cid,'deck','hand')
    del state.training['deck_order'][:len(cards)]
    for cid in cards:
        state.zones['hand'][cid] = state.zones['hand'].get(cid, 0)+1
    return cards


def draw_one(state):
    require_training(state)
    if not state.training['deck_order']:
        raise ValueError('牌庫已空，無法再抽牌。')
    new = state.clone()
    new.training.pop('bench_trigger', None)
    drawn = draw_into_hand(new, 1)
    log(new, '手動測試抽牌：' + new.deck.cards[drawn[0]].name)
    new.validate()
    return new


def begin_turn(state):
    require_training(state,allow_ended=True)
    if not any(state.deck.cards[cid].kind in {'basic_pokemon', 'pokemon'} and q for cid, q in state.battlefield['active'].items()):
        raise ValueError('請先把起手的基礎寶可夢放入戰鬥場，再開始回合。')
    if state.training['turn'] == 0:
        for slot, cards in state.battlefield.items():
            if slot == 'stadium' and any(cards.values()):
                raise ValueError('準備階段不能放置競技場。')
            if sum(cards.values()) > 1 or any(q and state.deck.cards[cid].kind != 'basic_pokemon' for cid, q in cards.items()):
                raise ValueError('準備階段每個戰鬥／備戰席只能放置一張基礎寶可夢。')
        if state.unassigned_board():
            raise ValueError('請先安排未定位的場上卡。')
    if not state.training['deck_order']:
        new = state.clone()
        new.training['game_over'] = True
        log(new, '回合開始時牌庫無卡可抽，本次測試牌局敗北。')
        return new
    new = state.clone()
    from .current_turn_effects import reset_turn
    reset_turn(new)
    new.training['turn'] += 1
    new.training['supporter_used'] = False
    from .goal_progress import ensure
    ensure(new)['used']=[]
    new.training['abilities_used'] = {}
    new.training['own_knocked_out_last_turn']=False
    new.turn_conditions['own_knocked_out_last_turn']=False
    new.training['energy_attached'] = False
    new.training['stadium_played'] = False
    new.training.pop('bench_trigger', None)
    drawn = draw_into_hand(new, 1)
    log(new, f'自己的第 {new.training["turn"]} 回合，自然抽牌：' + new.deck.cards[drawn[0]].name + '（不模擬對手回合）')
    new.validate()
    return new


def take_prize(state):
    require_training(state)
    new = state.clone()
    if new.training['prizes']:
        from .path_randomness import prepare
        prepare(new,1,'prize')
    new.training.pop('bench_trigger', None)
    from .goal_progress import ensure,move
    ensure(new)
    if new.training['prizes']:
        move(new,new.training['prizes'][0],'prizes','hand')
        cid = new.training['prizes'].pop(0)
        new.unknown_prizes -= 1
    elif any(new.zones['prize'].values()):
        # Revealed prizes have known contents, not a user-chosen hidden result.
        cid = next(cid for cid, q in new.zones['prize'].items() if q)
        move(new,cid,'prize','hand')
        new.zones['prize'][cid] -= 1
    else:
        raise ValueError('已沒有剩餘獎賞卡。')
    new.zones['hand'][cid] = new.zones['hand'].get(cid, 0)+1
    log(new, '記錄取得獎賞：' + new.deck.cards[cid].name)
    new.validate()
    return new


def reveal_prizes(state):
    require_training(state)
    new = state.clone()
    from .goal_progress import ensure,move
    ensure(new)
    for cid in new.training['prizes']:
        move(new,cid,'prizes','prize')
        new.zones['prize'][cid] = new.zones['prize'].get(cid, 0)+1
    new.training['prizes'] = []
    new.unknown_prizes = 0
    log(new, '練習模式：公開剩餘獎賞，之後機率分析會採已知獎賞。')
    new.validate()
    return new


def eligible_targets(state, key):
    require_training(state, allow_pending=True)
    from .zone_effects import MULTI,choices
    if key in MULTI:return choices(state,key)
    if key == 'ultra_ball':
        return {cid: q for cid, q in Counter(state.training['deck_order']).items() if pokemon(state.deck.cards[cid])}
    if key == 'stretcher':
        return {cid: q for cid, q in state.zones['discard'].items() if q and (pokemon(state.deck.cards[cid]) or state.deck.cards[cid].kind == 'basic_energy')}
    from .advanced_effects import search_targets
    return search_targets(state, key)


def apply_effect(state, cid, discard=None, target=None, defer_search=False):
    require_training(state)
    key = effect_key(state.deck.cards[cid]) if cid in state.deck.cards else None
    if not key:
        raise ValueError('此印刷版本的效果尚未支援；不會僅依卡名猜測效果。')
    if state.zones['hand'].get(cid, 0) < 1:
        raise ValueError('此卡不在手牌。')
    if state.training['turn'] == 0:
        raise ValueError('請先配置戰鬥場並按「開始回合」，準備階段不能使用訓練家卡。')
    from .shared_effects import program
    if program(state.deck.cards[cid],'trainer'):
        from .auto_support import apply_draw_template
        return apply_draw_template(state,cid,discard)
    if key in {'red_card','briar'}:
        from .current_turn_effects import apply
        return apply(state,cid)
    if key.startswith('zone_'):
        from .zone_effects import begin
        return begin(state,cid)
    if key in {'auto_draw','auto_shuffle_draw'}:
        from .auto_support import apply_draw_template
        return apply_draw_template(state,cid)
    if key not in EFFECTS and key!='boss':
        from .advanced_effects import apply_extra_effect
        return apply_extra_effect(state, cid, target, defer_search)
    new = state.clone()
    new.training.pop('bench_trigger', None)
    from .goal_progress import ensure,move
    ensure(new)
    move(new,cid,'hand','discard',used=True)
    new.zones['hand'][cid] -= 1
    if key in {'lillie','boss'}:
        if new.training['supporter_used']:
            raise ValueError('本回合已經使用支援者。')
        if new.training['turn'] == 1 and new.training['first_player']:
            raise ValueError('先攻的第一回合不能使用支援者。')
        if key=='boss':
            if not new.training.get('opponent_bench_available',True):
                raise ValueError('請先確認對手有可選擇的備戰寶可夢，才能使用老大的指令。')
            new.zones['discard'][cid]=new.zones['discard'].get(cid,0)+1
            new.training['supporter_used']=True
            log(new,'使用老大的指令（已確認對手備戰條件；對手實際換位由玩家操作）。')
            new.validate()
            return new
        if not new.training['deck_order'] and sum(new.zones['hand'].values()) == 0:
            raise ValueError('沒有可洗回的手牌與可抽的牌，不能使用此效果。')
        new.zones['discard'][cid] = new.zones['discard'].get(cid, 0)+1
        for hand_id, q in new.zones['hand'].items():
            move(new,hand_id,'hand','deck',q)
            new.training['deck_order'].extend([hand_id]*q)
        new.zones['hand'] = {}
        shuffle_deck(new)
        count = 8 if new.unknown_prizes+sum(new.zones['prize'].values()) == 6 else 6
        drawn = draw_into_hand(new, count)
        new.training['supporter_used'] = True
        log(new, f'使用莉莉艾的決意：手牌洗回後抽 {len(drawn)} 張（效果要求 {count} 張）。')
    elif key == 'ultra_ball':
        if not new.training['deck_order']:
            raise ValueError('牌庫沒有卡，無法使用此檢索效果。')
        cost = discard or {}
        if sum(cost.values()) != 2:
            raise ValueError('高級球必須另外棄掉兩張手牌。')
        for cost_id, q in cost.items():
            integer(q)
            if q < 1 or cost_id not in new.deck.cards or q > new.zones['hand'].get(cost_id, 0):
                raise ValueError('棄牌代價不足，不能把正在使用的高級球算入代價。')
        if target is not None and target not in eligible_targets(state, key):
            raise ValueError('檢索目標不在實際牌庫或不是寶可夢。')
        for cost_id, q in cost.items():
            move(new,cost_id,'hand','discard',q)
            new.zones['hand'][cost_id] -= q
            new.zones['discard'][cost_id] = new.zones['discard'].get(cost_id, 0)+q
        new.zones['discard'][cid] = new.zones['discard'].get(cid, 0)+1
        if target is not None:
            move(new,target,'deck','hand')
            new.training['deck_order'].remove(target)
            new.zones['hand'][target] = new.zones['hand'].get(target, 0)+1
        if defer_search:
            if target is not None:
                raise ValueError('延後檢索時不得預選隱藏牌庫目標。')
            new.training['pending_search'] = True
            log(new, '已使用高級球並支付兩張棄牌，接著查看牌庫選擇寶可夢。')
        else:
            shuffle_deck(new)
            from .deck_knowledge import observe_deck
            observe_deck(new)
            log(new, '使用高級球：棄兩張手牌，' + ('取得 '+new.deck.cards[target].name if target else '未取得寶可夢') + '，重洗牌庫。')
    else:
        if target not in eligible_targets(state, key):
            raise ValueError('請選擇棄牌區內的一張寶可夢或基本能量。')
        new.zones['discard'][cid] = new.zones['discard'].get(cid, 0)+1
        move(new,target,'discard','hand')
        new.zones['discard'][target] -= 1
        new.zones['hand'][target] = new.zones['hand'].get(target, 0)+1
        log(new, '使用夜間擔架：回收 ' + new.deck.cards[target].name)
    new.validate()
    return new


def finish_ultra_search(state, target=None):
    require_training(state, allow_pending=True)
    if not state.training.get('pending_search'):
        raise ValueError('沒有待完成的高級球檢索。')
    pending = state.training['pending_search']
    if isinstance(pending,dict) and pending.get('key','').startswith('zone_'):
        from .zone_effects import finish
        return finish(state,target)
    key = pending.get('key', 'ultra_ball') if isinstance(pending, dict) else 'ultra_ball'
    name = pending.get('name', '高級球') if isinstance(pending, dict) else '高級球'
    if target is not None and target not in eligible_targets(state, key):
        raise ValueError('檢索目標不在實際牌庫或不是寶可夢。')
    new = state.clone()
    from .goal_progress import ensure,move
    ensure(new)
    if target is not None:
        move(new,target,'deck','hand')
        new.training['deck_order'].remove(target)
        new.zones['hand'][target] = new.zones['hand'].get(target, 0)+1
    new.training.pop('pending_search')
    from .deck_knowledge import observe_deck
    observe_deck(new)
    shuffle_deck(new)
    log(new, '完成'+name+'：' + ('取得 '+new.deck.cards[target].name if target else '未取得卡牌') + '，重洗牌庫。')
    new.validate()
    return new
