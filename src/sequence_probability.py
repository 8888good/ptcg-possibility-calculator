"""Exact probabilities for explicit, paid search/setup/draw sequences.

Integrate the joint hidden-prize allocation; do not multiply independent
estimates for prerequisites and the goal card. All inputs are public counts.
"""
from collections import Counter
from fractions import Fraction
from math import comb
from .models import BOARD_SLOTS
from .advanced_effects import ability_key, top_pokemon, field_slots, blocked, profile, validate_search_catalogue
from .training import effect_key
from .card_access import category, supporter_slot
from .holding_probability import CHECKPOINT


def choose(n,k):
    return comb(n,k) if 0<=k<=n else 0


def prize_pairs(total,resource,keys,prizes,cancel=None):
    denominator = choose(total,prizes)
    other = total-resource-keys
    for r in range(min(resource,prizes)+1):
        for k in range(min(keys,prizes-r)+1):
            if cancel and cancel(): raise InterruptedError('分析已取消。')
            weight = choose(resource,r)*choose(keys,k)*choose(other,prizes-r-k)
            if weight:
                yield r,k,Fraction(weight,denominator)


def ultra_cost(state,ball,target):
    hand = Counter(state.zones['hand'])
    hand[ball] -= 1
    cost = Counter()
    for _ in range(2):
        choices = [cid for cid,q in hand.items() if q and cid not in target.ids]
        if not choices: return None
        def rank(cid):
            card = state.deck.cards[cid]
            if card.kind=='trainer' and effect_key(card) is None: score=0
            elif card.kind=='trainer' and hand[cid]>1: score=1
            elif card.kind=='basic_energy' and hand[cid]>1: score=2
            elif card.kind=='trainer': score=3
            elif card.kind=='basic_energy': score=5
            else: score=4
            return score,cid
        selected = min(choices,key=rank)
        cost[selected] += 1
        hand[selected] -= 1
    return dict(cost)


def card_names(state,counts):
    return '、'.join(f'{state.deck.cards[cid].name} ×{q}' for cid,q in counts.items() if q)


def route_base(ident,title):
    return {'id':ident,'title':title,'available':False,'reason':'','instructions':[],
            'probability':None,'supporter_slot_probability':None,'playable_probability':None,
            'exact_fraction':None,'method':'精確聯合獎賞分配＋超幾何計算','checkpoint':CHECKPOINT}


def finalize(route,state,target,t,probability,resources,final_hand_size,final_deck_size):
    allowed,reason = supporter_slot(state,t)
    keys={effect_key(state.deck.cards[cid]) for cid in target.ids}
    verified = keys<={'lillie','boss','auto_draw','auto_shuffle_draw'}
    from .shared_effects import program
    # This shortcut has only hand/deck sizes, not the future conditional state.
    if any((p:=program(state.deck.cards[cid],'trainer')) and (p['draw']['mode']!='fixed' or p['hand']=='discard' or p.get('first_turn')) for cid in target.ids):verified=False
    can_play = allowed and (not(keys & {'lillie','auto_shuffle_draw'}) or final_deck_size>0 or final_hand_size>1)
    if 'auto_draw' in keys and not final_deck_size:can_play=False
    if not verified:
        note = reason+'；卡文與對手場面條件仍須另外確認。'
    elif can_play:
        note = '成功上手時，支援者次數仍可用；對手場面等外部使用條件依設定視為成立。'
    else:
        note = reason if not allowed else '支援者次數雖可用，但沒有其餘手牌及牌庫可供莉莉艾抽牌。'
    route.update(available=True,probability=float(probability),exact_fraction=str(probability),
                 prerequisites_probability=float(resources),supporter_slot_probability=float(probability) if allowed else 0.,
                 playable_probability=float(probability) if verified and can_play else (0. if verified else None),
                 playability_verified=verified,supporter_status=reason,
                 supporter_note=note,
                 final_hand_size=final_hand_size,final_deck_size=final_deck_size)
    return route


def explicit_routes(state,target,context=None,cancel=None):
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    if not all(category(state.deck.cards[cid])=='支援者' for cid in target.ids): return []
    state.validate()
    t = state.training or context or {}
    first = route_base('ultra_meow_supporter','高級球 → 喵喵ex → 目標支援者')
    second = route_base('gong_moon_draw','戰鬥鑼 → 月石入場 → 月光循環抽牌')
    routes = [first,second]
    if state.known_deck_counts:
        for route in routes:route['reason']='已設定牌庫／卡獎條件，這兩條舊版限定精確公式暫不適用；請看套用條件後的模擬結果。'
        return routes
    held = sum(state.zones['hand'].get(cid,0) for cid in target.ids)
    need = max(0,target.count-held)
    pool = state.pool()
    n,p,d = sum(pool.values()),state.unknown_prizes,state.deck_size()
    key_count = sum(pool.get(cid,0) for cid in target.ids)
    slot = next((f'bench{i}' for i in range(1,6) if not top_pokemon(state,f'bench{i}')),None)
    for route in routes:
        if need==0: route['reason']='目標已在手上，不必執行取得路線。'
        elif t.get('turn',1)<1 or t.get('game_over'): route['reason']='尚未開始回合或牌局已結束。'
        elif t.get('pending_search'): route['reason']='請先完成待處理的檢索。'
        elif not slot: route['reason']='沒有空備戰席。'
        elif d<2: route['reason']='牌庫不足以完成檢索後續操作。'
    key_label = '／'.join(dict.fromkeys(state.deck.cards[cid].name for cid in sorted(target.ids)))
    balls = sorted(cid for cid,q in state.zones['hand'].items() if q and effect_key(state.deck.cards[cid])=='ultra_ball')
    cats = sorted(cid for cid,c in state.deck.cards.items() if ability_key(c)=='meow_catch')
    if not first['reason']:
        if not balls: first['reason']='手牌沒有已支援的高級球。'
        elif not cats or not sum(pool.get(cid,0) for cid in cats): first['reason']='未確認卡池中沒有可供高級球檢索的喵喵ex。'
        elif t.get('abilities_used',{}).get('killer'): first['reason']='本回合已使用殺手鐧。'
        elif any(blocked(state,cid) for cid in cats): first['reason']='監視塔使喵喵ex 的特性失效。'
        else:
            try: validate_search_catalogue(state,'meow_catch')
            except ValueError as exc: first['reason']=str(exc)
    if not first['reason']:
        ball = balls[0]
        cost = ultra_cost(state,ball,target)
        if cost is None: first['reason']='無法另外棄兩張手牌且保留原有目標卡。'
        else:
            m = sum(pool.get(cid,0) for cid in cats)
            success=resources=Fraction()
            for rm,rk,weight in prize_pairs(n,m,key_count,p,cancel):
                if m-rm>=1:
                    resources += weight
                    if key_count-rk>=1 and need<=1: success += weight
            first.update(card_id=ball,cost=cost,resource_ids=cats,slot=slot,
                         instructions=['使用高級球，另棄2張非關鍵卡。',
                                       '從牌庫找1張喵喵ex，重洗牌庫；若沒有，這條路線失敗，代價仍保留。',
                                       f'將喵喵ex 放到{BOARD_SLOTS[slot]}，立即使用殺手鐧捕捉。',
                                       f'從牌庫取得1張「{key_label}」，重洗並將支援者留在手上；不再追加其他效果。'])
            finalize(first,state,target,t,success,resources,sum(state.zones['hand'].values())-2,d-2)
    gongs = sorted(cid for cid,q in state.zones['hand'].items() if q and effect_key(state.deck.cards[cid])=='gong')
    energy = sorted(cid for cid,q in state.zones['hand'].items() if q and state.deck.cards[cid].kind=='basic_energy' and state.deck.cards[cid].basic_energy_type=='鬥')
    moons=[]
    if not second['reason']:
        if not gongs: second['reason']='手牌沒有已支援的戰鬥鑼。'
        elif not energy: second['reason']='手牌沒有可支付月光循環代價的基本鬥能量。'
        elif t.get('abilities_used',{}).get('moon_cycle'): second['reason']='本回合已使用月光循環，不能再發動。'
        elif not any(state.deck.cards[top_pokemon(state,s)].name=='太陽岩' for s in field_slots(state)): second['reason']='場上沒有太陽岩，月光循環不能使用。'
        else:
            try:
                validate_search_catalogue(state,'gong')
                moons = sorted(cid for cid,c in state.deck.cards.items() if ability_key(c)=='moon_cycle' and c.kind=='basic_pokemon' and profile(c)['type']=='Fighting')
            except ValueError as exc: second['reason']=str(exc)
            if not second['reason'] and not sum(pool.get(cid,0) for cid in moons): second['reason']='未確認卡池中沒有可供戰鬥鑼檢索的月石。'
    if not second['reason']:
        m = sum(pool.get(cid,0) for cid in moons)
        draws = min(3,d-1)
        success=resources=Fraction()
        for rm,rk,weight in prize_pairs(n,m,key_count,p,cancel):
            if m-rm<1: continue
            resources += weight
            remaining_keys = key_count-rk
            ways = sum(choose(remaining_keys,take)*choose(d-1-remaining_keys,draws-take)
                       for take in range(need,min(remaining_keys,draws)+1))
            success += weight*Fraction(ways,choose(d-1,draws))
        second.update(card_id=gongs[0],energy_id=energy[0],resource_ids=moons,slot=slot,draws=draws,
                      instructions=['使用1張戰鬥鑼，從牌庫找1張月石並重洗；若沒有月石，路線失敗。',
                                    f'把月石放到{BOARD_SLOTS[slot]}；太陽岩已在場上。',
                                    f'棄掉1張{state.deck.cards[energy[0]].name}，使用月光循環抽{draws}張。',
                                    f'檢查手牌是否補足「{key_label}」；不使用裁判或其他洗手抽牌，也不再追加第二張戰鬥鑼。'])
        finalize(second,state,target,t,success,resources,sum(state.zones['hand'].values())-2+draws,d-1-draws)
    return routes
