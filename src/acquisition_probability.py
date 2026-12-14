"""Type-aware, separate draw/search procedures at the current end-hand checkpoint."""
from collections import Counter
import random
from .models import integer
from .probability import validate_targets
from .effect_probability import Policy, sample_world, reached, wilson
from .holding_probability import analyze_holding, CHECKPOINT
from .card_access import category, supporter_slot
from .advanced_effects import ability_key, top_pokemon, field_slots, blocked, validate_search_catalogue
from .training import effect_key
from .achievement import successful_route
from .sequence_probability import explicit_routes
from .version import APP_VERSION
from .analysis_progress import work

METHOD_VERSION = 'typed-held-or-used-orders-4'


class AcquisitionPolicy(Policy):
    def __init__(self,state,targets,route,meow=False):
        super().__init__(state,targets,'AND',allow_meow=meow,ordered=False)
        self.route = route
        self.option_filter = self.allowed_action

    def allowed_action(self,state,action):
        kind,source,_ = action
        from .zone_effects import spec
        zs=spec(state.deck.cards[source]) if source in state.deck.cards else None
        if zs and zs['zone']!='ability':
            return self.route==('draw' if zs['key']=='zone_stamp' else 'search') and zs['zone']!='discard'
        if kind=='goal_supporter':return True
        if kind=='recover':
            return False  # recovery is not a deck search or a random draw
        if kind=='search':
            return self.route=='search'
        if kind=='supporter':
            return self.route=='draw'
        if kind=='item_draw':return self.route=='draw'
        if kind=='ability':
            return self.route=='draw' if ability_key(state.deck.cards[top_pokemon(state,source)]) in {'moon_cycle','teal_dance','flip_script'} else self.allow_meow
        if kind=='place':
            return self.allow_meow if ability_key(state.deck.cards[source])=='meow_catch' else self.route=='draw'
        return False

    def value(self,state,cid):
        if self.route=='draw':
            return super().value(state,cid)
        score = self.missing_value(state,cid)
        if self.allow_meow and self.abilities[cid]=='meow_catch' and not state.training.get('abilities_used',{}).get('killer') and not blocked(state,cid):
            free = any(not top_pokemon(state,f'bench{i}') for i in range(1,6))
            already_in_hand = any(q and self.abilities[k]=='meow_catch' for k,q in state.zones['hand'].items())
            if free and not already_in_hand:
                score += 40  # a verified Ultra Ball -> Meow -> supporter chain
        if self.effects[cid] in {'ultra_ball','pokepad','gong'}:
            score += 10
        return score


def can_search_type(state,policy,ids,meow):
    keys = ('meow_catch',) if meow else ('ultra_ball','pokepad','gong')
    sources = []
    for key in keys:
        if not any(cid in policy.allowed[key] for cid in ids):
            continue
        if key=='meow_catch':
            sources += [c.name for c in state.deck.cards.values() if ability_key(c)=='meow_catch']
        else:
            sources += [c.name for c in state.deck.cards.values() if effect_key(c)==key]
    if not meow:
        from .zone_effects import spec,eligible
        for card in state.deck.cards.values():
            zs=spec(card)
            if zs and zs['key'] in {'zone_bug','zone_dawn'} and eligible(state,zs['key'],{cid:1 for cid in ids}):sources.append(card.name)
    return sorted(set(sources))


def meow_block(state,context):
    t = state.training or context or {}
    if t.get('abilities_used',{}).get('killer'):
        return '本回合已使用殺手鐧，不能再檢索。'
    ids = [cid for cid,c in state.deck.cards.items() if ability_key(c)=='meow_catch']
    if not ids:
        return '牌組沒有已支援的喵喵ex。'
    if all(blocked(state,cid) for cid in ids):
        return '監視塔使喵喵ex 的特性失效。'
    trigger = t.get('bench_trigger')
    if isinstance(trigger,dict) and trigger.get('slot') in state.battlefield and trigger.get('cid') in ids and trigger.get('turn')==t.get('turn') and trigger['slot'].startswith('bench') and top_pokemon(state,trigger['slot'])==trigger['cid']:
        return ''
    if not any(not top_pokemon(state,f'bench{i}') for i in range(1,6)):
        return '備戰區已滿，無法讓喵喵ex 從手牌入場。'
    pool = state.pool()
    if not any(state.zones['hand'].get(cid,0) or pool.get(cid,0) for cid in ids):
        return '喵喵ex 不在手牌或未確認卡池中；此檢索做法不包含棄牌回收。'
    return ''


def new_method(state,target,route,meow,context):
    policy = AcquisitionPolicy(state,[target],route,meow)
    ident = 'draw_only' if route=='draw' else ('search_meow' if meow else 'search_without_meow')
    title = '靠抽牌（不檢索）' if route=='draw' else ('靠檢索（使用喵喵ex）' if meow else '靠檢索（不使用喵喵ex）')
    sources = can_search_type(state,policy,target.ids,meow) if route=='search' else sorted({c.name for c in state.deck.cards.values() if effect_key(c) in {'lillie','auto_draw','auto_shuffle_draw','zone_stamp'} or ability_key(c) in {'moon_cycle','teal_dance','flip_script'}})
    available,reason = True,''
    if route=='search' and not sources:
        available,reason = False,'目前牌組沒有已支援、符合此目標種類的檢索效果；不代表其他實體卡也不能檢索。'
    if route=='search' and meow and available:
        reason = meow_block(state,context)
        available = not reason
    if route=='draw':
        instructions = ['只使用目前可發動的抽牌特性與已支援抽牌卡；可由手牌補齊相關場面。',
                        '不使用任何牌庫檢索、喵喵ex 或棄牌回收。每次後檢查目標，湊齊就停手保留。']
    elif meow:
        instructions = ['可用高級球先檢索喵喵ex（須另外棄兩張），或使用手牌／仍有效入場觸發的喵喵ex。',
                        '放到空備戰席後立即使用殺手鐧捕捉，優先取得目標支援者。',
                        '取得目標前不抽牌、不使用回收；取得後可依法使用目標，或保留在手牌。']
    else:
        instructions = ['僅使用目前可用的高級球、寶可平板及戰鬥鑼，依各卡範圍取得目標。',
                        '不使用抽牌效果、喵喵ex 或棄牌回收。高級球先另棄兩張；湊齊就停手保留。']
    instructions.insert(0,'操作不是固定順序：每次抽牌、檢索或放置後，依當下手牌、場面、代價及已用次數重新選擇；目標湊齊就停止。')
    instructions.append('上述途徑限制適用於取得目標之前；取得後可實際使用目標卡，成功使用也計入達成。')
    method = {'id':ident,'title':title,'sources':sources,'available':available,'reason':reason,
              'instructions':instructions,'successes':0,'denominator':0,'meow_uses':0,'examples':[],
              'slot_successes':0,'supporter_blockers':{},'limited_trials':0}
    return policy,method


def assess_supporter(state,target):
    is_supporter = all(category(state.deck.cards[cid])=='支援者' for cid in target.ids)
    has_supporter = any(category(state.deck.cards[cid])=='支援者' for cid in target.ids)
    return is_supporter,has_supporter


def analyze_acquisition(state,targets,mode='AND',cancel=None,samples=1000,seed=20261127,context=None,effects=True):
    if state.rule_context.get('known_deck_top') or state.rule_context.get('known_deck_bottom'):
        raise ValueError('目前有已知牌庫順序，請使用「依種類、目標與期限分析」或互動式路徑；舊分析模式尚未支援此條件。')
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    # Keep the prior two combined procedures for explicit mixed-action plans;
    # their rates are NOT used as the draw/search breakdown below.
    overall = analyze_holding(state,targets,mode,cancel,samples,seed,context,effects)
    work('建立卡種、限定路線及分支')
    result = {'app_version':APP_VERSION,'method':METHOD_VERSION,'mode':mode,'checkpoint':CHECKPOINT,'event':'held_or_used',
              'next_turn_draws':0,'next_turn_actions':False,'effects':effects,'samples':samples if effects else 0,
              'seed':seed,'targets':[],'overall':overall,'warnings':[],
              'note':'每個條件獨立試算抽牌與檢索做法，不能相加或相乘。搭配使用的整體AND／OR結果另列；仍只檢查本回合操作後的手牌。回收不混作檢索。'}
    result['known_deck_counts']=[dict(card_id=cid,name=state.deck.cards[cid].name,deck_count=q,
        prize_count=state.pool()[cid]-q+state.zones['prize'].get(cid,0)) for cid,q in sorted(state.known_deck_counts.items())]
    from .auto_support import support_rows
    result['support_audit']=support_rows(state)
    actual_context=state.training if state.training is not None else {**state.turn_conditions,**(context or {})}
    result['turn_conditions']={'own_knocked_out_last_turn':bool(actual_context.get('own_knocked_out_last_turn',False))}
    result['deck_knowledge_source']=(state.training or {}).get('deck_knowledge_source','manual_constraints' if state.known_deck_counts else 'unknown')
    allowed,slot_reason = supporter_slot(state,context)
    result['initial_supporter_slot'] = {'allowed':allowed,'reason':slot_reason}
    if not effects:
        return result
    jobs = []
    for target in targets:
        from .goal_progress import target_counts
        is_supporter,has_supporter = assess_supporter(state,target)
        types = sorted({category(state.deck.cards[cid]) for cid in target.ids})
        held = sum(state.zones['hand'].get(cid,0) for cid in target.ids)
        report = {'ids':sorted(target.ids),'name':'／'.join(dict.fromkeys(state.deck.cards[cid].name for cid in sorted(target.ids))),
                  'required':target.count,'held':held,'types':types,'supporter_target':is_supporter,
                  'has_supporters':has_supporter,'already_satisfied':target_counts(state,[target])[0]>=target.count,'methods':[]}
        report['explicit_routes'] = explicit_routes(state,target,context,cancel) if is_supporter else []
        from .lillie_moon_branches import applicable,analyze_branches
        if applicable(state,target):
            report['four_branches']=analyze_branches(state,target,samples,seed,context,cancel)
            specialized=report['four_branches']['strategy_result']
            if len(targets)==1 and specialized and effects:
                overall['plans'][0].update(specialized)
                overall['plans'][0]['title']='莉莉艾／月光循環：兩種順序與四分支'
        configs = [('draw',False),('search',False)] + ([('search',True)] if is_supporter else [])
        for route,meow in configs:
            policy,method = new_method(state,target,route,meow,context)
            if report['already_satisfied']:
                method.update(available=False,reason='目標已在手上，無需再使用抽牌或檢索。')
            report['methods'].append(method)
            if method['available']:
                jobs.append((target,policy,method,is_supporter))
            result['warnings'] += policy.warnings
        result['targets'].append(report)
    rng = random.Random(seed)
    from .order_comparison import ORDERS,stats,record,finish
    reports={id(method):[stats(order,title) for order,title in ORDERS] for _,_,method,_ in jobs}
    differences={id(method):[] for _,_,method,_ in jobs}
    for sample_index in range(samples):
        work('舊模式：抽牌與檢索模擬',sample_index,samples)
        if cancel and cancel(): raise InterruptedError('分析已取消。')
        sampled = sample_world(state,rng,context)
        for target,policy,method,is_supporter in jobs:
            outcomes=[]
            for report in reports[id(method)]:
                trace=[];policy.order=report['order']
                world,_,cap=policy.run(sampled.clone(),cancel,trace)
                outcomes.append(record(report,sampled,world,trace,cap,[target],'AND'))
            differences[id(method)].append(outcomes[0]-outcomes[1])
    for report in result['targets']:
        for method in report['methods']:
            if id(method) in reports:
                selected,_=finish(reports[id(method)],differences[id(method)])
                method.update(selected)
            else:method.update(probability=None,confidence=None,supporter_slot_probability=None,orders=[])
            method['supporter_note']='外部使用條件一律視為成立；仍檢查先後攻、支援者次數與自身代價。' if report['supporter_target'] else ''
    result['warnings'] = list(dict.fromkeys(result['warnings']))
    return result
