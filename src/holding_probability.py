"""Evaluate predeclared procedures separately at the CURRENT turn's end.

No next-turn draw, reset or action is simulated. The event is final hand
contents, not a past success or the frequency of a successful trace group.
"""
import random
from collections import Counter
from .models import integer, BOARD_SLOTS
from .probability import validate_targets, exact_draw
from .effect_probability import Policy, sample_world, reached, wilson
from .advanced_effects import ability_key, top_pokemon, blocked, play_hand_to_slot, use_ability
from .training import eligible_targets, finish_ultra_search
from .achievement import action_step, successful_route
from .card_access import category, supporter_slot

METHOD_VERSION = 'held-or-used-paired-orders-4'
CHECKPOINT = '本回合操作結束後／下回合開始、尚未抽牌'
COMMON_INSTRUCTIONS = [
    '每次操作後檢查手牌：目標已全部符合（或任一符合，依左側設定）就停止，保留手牌。',
    '未達成時重新評估目前合法的回收、檢索、特性、補場與支援者操作；依目標缺口與可用元件評分選擇，沒有固定卡牌順序。',
    '回收或檢索優先取得缺少的目標，其次取得可用的抽牌／檢索元件；沒有合適目標就跳過。',
    '高級球須另棄2張非關鍵卡，不棄任何目標條件中的卡；月光循環須棄一張基本鬥能量。代價不足就跳過。',
    '每次操作後重新判斷；已實際使用的目標保留成功紀錄，未使用的目標若被棄掉或洗回，必須重新取得。',
]


def meow_source(state, context):
    t = state.training or context or {}
    if t.get('abilities_used', {}).get('killer'):
        return None, '本回合已使用名稱含「殺手鐧」的特性。'
    candidates = sorted(cid for cid, c in state.deck.cards.items() if ability_key(c) == 'meow_catch')
    if not candidates:
        return None, '這副牌組沒有已支援的喵喵ex。'
    if all(blocked(state, cid) for cid in candidates):
        return None, '火箭隊的監視塔使喵喵ex 的特性失效。'
    if not state.deck_size():
        return None, '牌庫已空，不能使用喵喵ex 檢索。'
    trigger = t.get('bench_trigger')
    if isinstance(trigger,dict) and trigger.get('cid') in candidates and trigger.get('turn') == t.get('turn') and trigger.get('slot') in BOARD_SLOTS and trigger['slot'].startswith('bench') and top_pokemon(state, trigger['slot']) == trigger['cid']:
        return (trigger['cid'], trigger['slot'], False), ''
    slot = next((f'bench{i}' for i in range(1,6) if not top_pokemon(state,f'bench{i}')), None)
    if not slot:
        return None, '備戰區已滿，無法從手牌放置喵喵ex。'
    cid = next((cid for cid in candidates if state.zones['hand'].get(cid,0)), None)
    if cid:
        return (cid, slot, True), ''
    return None, '目前手牌沒有喵喵ex，場上也沒有剛入場的有效觸發。本做法不假設一定抽到喵喵ex；取得後可重新計算。'


def supporter_preferences(state, policy):
    critical = sorted({cid for t in policy.targets for cid in t.ids if state.deck.cards[cid].subtype == '支援者卡'},
                      key=lambda cid:(-policy.missing_value(state,cid),cid))
    draw = sorted(cid for cid in state.deck.cards if policy.effects[cid] in {'lillie','auto_draw','auto_shuffle_draw'} and state.deck.cards[cid].subtype=='支援者卡' and cid not in critical)
    return critical+draw


def execute_meow(state, source, preferences, trace):
    cid, slot, place = source
    if place:
        before = state
        state = play_hand_to_slot(state,cid,slot)
        trace.append(action_step(before,state,('place',cid,slot),'current'))
    before = state
    pending = use_ability(state,slot)
    # Contents may only be inspected after the ability has been activated.
    available = eligible_targets(pending,'meow_catch')
    target = next((cid for cid in preferences if cid in available),None)
    state = finish_ultra_search(pending,target)
    trace.append(action_step(before,state,('ability',slot,None),'current'))
    return state


def analyze_holding(state, targets, mode='AND', cancel=None, samples=1000,
                    seed=20261127, context=None, effects=True):
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    state.validate()
    validate_targets(state,targets,mode)
    integer(samples)
    integer(seed)
    if not 1 <= samples <= 20000:
        raise ValueError('試算次數須介於1與20000。')
    t = state.training or context or {}
    if t.get('pending_search'):
        raise ValueError('請先完成待處理的檢索。')
    if effects and (t.get('turn',1)<1 or t.get('game_over')):
        raise ValueError('請先開始自己的回合；已結束的練習局請重新測起手。')
    if effects and not top_pokemon(state,'active'):
        raise ValueError('請先配置戰鬥寶可夢。')
    if not effects:
        from .goal_progress import fulfilled
        probability = float(fulfilled(state,targets,mode))
        return {'method':METHOD_VERSION,'mode':mode,'checkpoint':CHECKPOINT,'effects':False,
                'event':'held_or_used','next_turn_draws':0,'next_turn_actions':False,
                'plans':[{'id':'hold','title':'不使用卡牌效果，原樣保留手牌',
                          'instructions':['保留目前手牌，不使用卡牌效果。','不加入下回合的正常抽牌。'],
                          'available':True,'reason':'','probability':probability,'confidence':None,
                          'denominator':1,'successes':int(probability),'meow_uses':0,'examples':[]}],
                'warnings':[], 'unsupported':[], 'samples':0, 'seed':seed}
    policy = Policy(state,targets,mode,allow_meow=False,ordered=False)
    source, reason = meow_source(state,t)
    preferences = supporter_preferences(state,policy)
    try:
        from .advanced_effects import validate_search_catalogue
        validate_search_catalogue(state,'meow_catch')
    except ValueError as exc:
        source, reason = None,str(exc)
    # This is a whole-turn strategy, including draw/setup before acquiring Meow.
    # Only rule-level impossibility may prune it; no initial Ultra Ball is needed.
    recoverable=any(q and policy.effects[cid]=='stretcher' for cid,q in
                    (Counter(state.zones['hand'])+Counter(state.pool())).items())
    future_meow=(not t.get('abilities_used',{}).get('killer') and bool(policy.allowed['meow_catch'])
        and any(not top_pokemon(state,f'bench{i}') for i in range(1,6))
        and any(policy.abilities[cid]=='meow_catch' and not blocked(state,cid)
                and (state.pool().get(cid,0) or (recoverable and state.zones['discard'].get(cid,0)))
                for cid in state.deck.cards))
    find = ' → '.join(dict.fromkeys(state.deck.cards[cid].name for cid in preferences)) or '沒有已確認可檢索的關鍵或抽牌支援者'
    no = {'id':'without_meow','title':'不使用喵喵ex 檢索','instructions':['本做法完全不使用喵喵ex 的殺手鐧捕捉。',*COMMON_INSTRUCTIONS]}
    entry = '可先補齊條件抽牌或回收，再從手牌放置喵喵ex，或用高級球取得；放入備戰區後須立即使用特性。'
    yes = {'id':'with_meow','title':'使用喵喵ex 檢索支援者的策略','entry':entry,'search_order':find,'instructions':[
        entry,
        '檢索優先順序：'+find+'。依序找第一張仍在牌庫的卡；都沒有則不拿牌並重洗。',
        '兩種順序各自模擬；成功亦要求實際用到喵喵。若先用支援者後未能讓喵喵發動，該次算本策略失敗，不混作未用喵喵的成功。',*COMMON_INSTRUCTIONS]}
    for plan in (no,yes):
        available=plan is no or source is not None or future_meow
        plan.update(available=available,reason='' if available else reason,
                    successes=0,denominator=samples,meow_uses=0,limited_trials=0,examples=[],action_counts={})
    plans = [no,yes]
    supporter_goals = any(all(category(state.deck.cards[cid])=='支援者' for cid in target.ids) for target in targets)
    for plan in plans:
        plan.update(slot_successes=0,supporter_blockers={})
    rng = random.Random(seed)
    from .order_comparison import ORDERS,stats,record,finish
    reports={plan['id']:[stats(order,title) for order,title in ORDERS] for plan in plans}
    reports[yes['id']]=[]
    for entry,entry_title in (('meow_first','先取得喵喵ex'),('draw_first','先建立抽牌來源')):
        for order,title in ORDERS:
            report=stats(entry+':'+order,entry_title+'；'+title)
            report.update(action_order=order,entry_priority=entry)
            reports[yes['id']].append(report)
    differences={plan['id']:[] for plan in plans}
    for sample_index in range(samples):
        from .analysis_progress import work
        work('舊模式：搭配策略模擬',sample_index,samples)
        if cancel and cancel():
            raise InterruptedError('分析已取消。')
        sampled = sample_world(state,rng,context)
        for plan in plans:
            if not plan['available']:
                continue
            outcomes=[]
            for report in reports[plan['id']]:
                world,trace=sampled.clone(),[]
                policy.allow_meow=plan is yes
                policy.require_meow=plan is yes
                policy.order=report.get('action_order',report['order'])
                policy.entry_priority=report.get('entry_priority','draw_first')
                world,_,cap=policy.run(world,cancel,trace)
                outcomes.append(record(report,sampled,world,trace,cap,targets,mode,require_meow=plan is yes))
            differences[plan['id']].append(outcomes if plan is yes else outcomes[0]-outcomes[1])
    for plan in plans:
        selected,_=finish(reports[plan['id']],differences[plan['id']])
        plan.update(selected)
        if not plan['available']:plan.update(denominator=0,probability=None,confidence=None,supporter_slot_probability=None,orders=[])
    unsupported = sorted({c.name for cid,c in state.deck.cards.items() if c.kind=='trainer' and not policy.effects[cid] and c.subtype!='競技場卡'})
    return {'method':METHOD_VERSION,'mode':mode,'checkpoint':CHECKPOINT,'effects':True,
            'event':'held_or_used','next_turn_draws':0,'next_turn_actions':False,
            'plans':plans,'samples':samples,'seed':seed,'warnings':list(dict.fromkeys(policy.warnings)),
            'supporter_goals':supporter_goals,
            'unsupported':unsupported,
            'assumptions':'成功為結束時仍持有或本回合已合法打出目標卡，以實體副本去重；只曾拿到、支付棄牌代價或洗回未再取得不算。分別模擬特性優先與支援者優先；使用喵喵時再比較先取得喵喵及先建立抽牌來源。每種做法從同一抽樣牌局開始，完整試算全部試驗後才選估計較高者，不逐次挑成功結果；重複操作以執行紀錄合併。對手場面等外部使用條件依使用者要求一律視為成立，自身回合、次數與代價仍檢查。不加入下回合抽牌、效果或對手行動。仍非所有操作排列的最佳策略搜尋。'}
