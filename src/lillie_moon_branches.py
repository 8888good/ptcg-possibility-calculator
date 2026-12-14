"""Two complete strategies, with two mutually exclusive success stages each."""
from collections import Counter,deque
from itertools import combinations_with_replacement
import random
from .training import effect_key,apply_effect,finish_ultra_search,eligible_targets
from .advanced_effects import ability_key,field_slots,top_pokemon,play_hand_to_slot,use_ability
from .effect_probability import Policy,sample_world
from .goal_progress import fulfilled
from .achievement import action_step
from .order_comparison import stats,record,finish
from .models import BOARD_SLOTS


def applicable(state,target):
    return (all(state.deck.cards[cid].kind=='pokemon' for cid in target.ids)
            and any(effect_key(card)=='lillie' for card in state.deck.cards.values())
            and any(ability_key(card)=='moon_cycle' for card in state.deck.cards.values()))


def public_pool(state,observed=False):
    if observed:return Counter(state.training['deck_order'])
    pool=Counter(state.pool())
    pool.update({cid:q-pool[cid] for cid,q in state.known_deck_counts.items()})
    return pool


def components(state):
    return {cid:('moon' if ability_key(card)=='moon_cycle' else 'sun' if card.name=='太陽岩' else 'energy')
            for cid,card in state.deck.cards.items() if ability_key(card)=='moon_cycle' or card.name=='太陽岩'
            or(card.kind=='basic_energy' and card.basic_energy_type=='鬥')}


def setup_plan(state,policy,observed=False,cancel=None):
    """Search public setup recipes; never inspect a deck before paying a search."""
    t=state.training
    if t.get('abilities_used',{}).get('moon_cycle') or not state.deck_size():return None,False
    types=components(state)
    field=[top_pokemon(state,slot) for slot in field_slots(state)]
    moon=any(policy.abilities[cid]=='moon_cycle' for cid in field)
    sun=any(state.deck.cards[cid].name=='太陽岩' for cid in field)
    free=sum(not top_pokemon(state,f'bench{i}') for i in range(1,6))
    pool=public_pool(state,observed)
    pool=Counter({cid:q for cid,q in pool.items() if cid in types and q})
    start=(Counter(state.zones['hand']),Counter(state.zones['discard']),pool,moon,sun,free,[])
    queue=deque([start]);seen=set();limited=False
    def key(hand,discard,pool,moon,sun,free):
        return (tuple(sorted((cid,q) for cid,q in hand.items() if q)),
                tuple(sorted((cid,q) for cid,q in discard.items() if q and cid in types)),
                tuple(sorted((cid,q) for cid,q in pool.items() if q)),moon,sun,free)
    while queue:
        if cancel and cancel():raise InterruptedError('分析已取消。')
        hand,discard,pool,moon,sun,free,path=queue.popleft()
        signature=key(hand,discard,pool,moon,sun,free)
        if signature in seen:continue
        seen.add(signature)
        if moon and sun and any(q and types.get(cid)=='energy' for cid,q in hand.items()):return path,limited
        # No setup action creates energy from nothing: without a Gong, only
        # an already discarded energy plus a Stretcher can supply it.
        if not any(q and types.get(cid)=='energy' for cid,q in hand.items()):
            gong=any(q and policy.effects[cid]=='gong' for cid,q in hand.items())
            recover=any(q and policy.effects[cid]=='stretcher' for cid,q in hand.items()) and any(q and types.get(cid)=='energy' for cid,q in discard.items())
            if not gong and not recover:continue
        if (not moon or not sun) and not free:continue
        if len(seen)>=1200:limited=True;break
        if len(path)>=8:limited=True;continue
        missing={'moon':not moon,'sun':not sun,'energy':not any(q and types.get(cid)=='energy' for cid,q in hand.items())}
        for cid,q in sorted(hand.items()):
            if not q:continue
            part=types.get(cid)
            if free and part in {'moon','sun'} and missing[part]:
                h=hand.copy();h[cid]-=1
                queue.append((h,discard.copy(),pool.copy(),moon or part=='moon',sun or part=='sun',free-1,path+[('place',cid,None)]))
            effect=policy.effects[cid]
            if effect=='stretcher':
                for target,quantity in sorted(discard.items()):
                    if quantity and target in types and missing[types[target]]:
                        h,d=hand.copy(),discard.copy();h[cid]-=1;d[cid]+=1;d[target]-=1;h[target]+=1
                        queue.append((h,d,pool.copy(),moon,sun,free,path+[('recover',cid,target)]))
            if effect not in {'pokepad','gong','ultra_ball'}:continue
            candidates=[target for target,q in sorted(pool.items()) if q and missing[types[target]] and target in policy.allowed[effect]
                        and not any(quantity and types.get(held)==types[target] for held,quantity in hand.items())]
            if not candidates:continue
            costs=[{}]
            if effect=='ultra_ball':
                remaining=hand.copy();remaining[cid]-=1
                # Preserve a held Lillie for the second stage of Moon-first.
                eligible=[k for k,q in remaining.items() if q and (t.get('supporter_used') or policy.effects[k]!='lillie') and not any(k in target.ids for target in policy.targets)]
                costs=[]
                for a,b in combinations_with_replacement(sorted(eligible),2):
                    cost=Counter([a,b])
                    if all(remaining[k]>=q for k,q in cost.items()):costs.append(dict(cost))
                costs.sort(key=lambda cost:sum((30 if k in types else 0)*q for k,q in cost.items()))
            for cost in costs:
                for target in candidates:
                    h,d,p=hand.copy(),discard.copy(),pool.copy();h[cid]-=1;d[cid]+=1
                    for k,q in cost.items():h[k]-=q;d[k]+=q
                    p[target]-=1;h[target]+=1
                    queue.append((h,d,p,moon,sun,free,path+[('search',cid,(target,cost))]))
        if len(queue)>5000:queue=deque(list(queue)[:5000]);limited=True
    return None,limited


def execute(state,action,trace):
    before=state;kind,cid,arg=action
    if kind=='place':
        slot=next((f'bench{i}' for i in range(1,6) if not top_pokemon(state,f'bench{i}')),None)
        state=play_hand_to_slot(state,cid,slot);logged=('place',cid,slot)
    elif kind=='search':
        target,cost=arg
        state=apply_effect(state,cid,discard=cost,defer_search=True)
        key=effect_key(before.deck.cards[cid])
        state=finish_ultra_search(state,target if target in eligible_targets(state,key) else None)
        logged=('search',cid,cost)
    elif kind=='ability':state=use_ability(state,cid,arg);logged=action
    else:state=apply_effect(state,cid,target=arg);logged=action
    trace.append(action_step(before,state,logged,'current'))
    return state


def obtain(state,target,policy,trace,cancel=None):
    if fulfilled(state,[target]):return state,True
    for _ in range(target.count):
        if cancel and cancel():raise InterruptedError('分析已取消。')
        ball=next((cid for cid,q in state.zones['hand'].items() if q and policy.effects[cid]=='ultra_ball'),None)
        if not ball:return state,False
        hand=Counter(state.zones['hand']);hand[ball]-=1;cost=Counter()
        for _ in range(2):
            choices=[cid for cid,q in hand.items() if q and cid not in target.ids]
            if not choices:return state,False
            chosen=min(sorted(choices),key=lambda cid:policy.value(state,cid));cost[chosen]+=1;hand[chosen]-=1
        if not state.deck_size():return state,False
        before=state;state=apply_effect(state,ball,discard=dict(cost),defer_search=True)
        actual=eligible_targets(state,'ultra_ball')
        wanted=next((cid for cid in sorted(target.ids) if actual.get(cid,0)),None)
        state=finish_ultra_search(state,wanted)
        trace.append(action_step(before,state,('search',ball,dict(cost)),'current'))
        if fulfilled(state,[target]):return state,True
        if wanted is None:return state,False
    return state,fulfilled(state,[target])


def moon(state,target,policy,trace,cancel=None,diagnostics=None):
    observed=bool(state.training.get('search_observed'));limited=False
    for _ in range(12):
        path,cap=setup_plan(state,policy,observed,cancel);limited|=cap
        if path is None:return state,False,limited
        if not path:
            slot=next(slot for slot in field_slots(state) if policy.abilities[top_pokemon(state,slot)]=='moon_cycle')
            energy=next(cid for cid,q in state.zones['hand'].items() if q and components(state).get(cid)=='energy')
            return execute(state,('ability',slot,energy),trace),True,limited
        if diagnostics is not None:diagnostics['setup_required']=True
        state=execute(state,path[0],trace)
        observed|=path[0][0]=='search'
    return state,False,True


def lillie(state,policy,trace):
    t=state.training
    cid=next((cid for cid,q in state.zones['hand'].items() if q and policy.effects[cid]=='lillie'),None)
    if not cid or t['supporter_used'] or(t['turn']==1 and t['first_player']) or(not state.deck_size() and sum(state.zones['hand'].values())<=1):return state,False
    return execute(state,('supporter',cid,None),trace),True


def analyze_branches(state,target,samples=1000,seed=20261127,context=None,cancel=None):
    policy=Policy(state,[target],'AND',allow_meow=False)
    reports=[stats('supporter_first','莉莉艾先用：分支1＋2'),stats('ability_first','月光循環先用：分支3＋4')]
    probe=sample_world(state,random.Random(seed),context)
    setup,limited=setup_plan(probe,policy,cancel=cancel)
    t=probe.training
    reports[0]['available']=bool(any(q and policy.effects[cid]=='lillie' for cid,q in state.zones['hand'].items())
                                  and not t['supporter_used'] and not(t['turn']==1 and t['first_player']))
    reports[1]['available']=setup is not None
    counts=[0]*4;setup_counts=[0]*4;initial=[0,0];examples=[None]*4;deltas=[];rng=random.Random(seed)
    for _ in range(samples):
        if cancel and cancel():raise InterruptedError('分析已取消。')
        sampled=sample_world(state,rng,context);outcomes=[]
        for index,report in enumerate(reports):
            world=sampled.clone();trace=[];branch=None;limited=False;diagnostics={}
            if fulfilled(world,[target]):initial[index]+=1
            elif index==0:
                world,started=lillie(world,policy,trace)
                if started:
                    world,success=obtain(world,target,policy,trace,cancel)
                    if success:branch=0
                    else:
                        world,used,limited=moon(world,target,policy,trace,cancel,diagnostics)
                        if used:
                            world,success=obtain(world,target,policy,trace,cancel)
                            if success:branch=1
            else:
                world,used,limited=moon(world,target,policy,trace,cancel,diagnostics)
                if used:
                    world,success=obtain(world,target,policy,trace,cancel)
                    if success:branch=2
                    else:
                        world,started=lillie(world,policy,trace)
                        if started:
                            world,success=obtain(world,target,policy,trace,cancel)
                            if success:branch=3
            if branch is not None:
                counts[branch]+=1
                setup_counts[branch]+=bool(diagnostics.get('setup_required'))
                if examples[branch] is None:examples[branch]=[{k:v for k,v in step.items() if k!='group'} for step in trace]
            outcomes.append(record(report,sampled,world,trace,limited,[target],'AND'))
        # Reports are supporter-first, ability-first; difference is A - B.
        deltas.append(outcomes[1]-outcomes[0])
    # Shared order-comparison convention is ability-first minus supporter-first.
    selected,comparison=finish([reports[1],reports[0]],deltas)
    titles=['莉莉艾抽牌後直接取得（含合法高級球檢索）','莉莉艾未取得 → 補齊月光循環 → 抽牌／檢索取得',
            '先補齊月光循環 → 抽牌／檢索取得','月光循環未取得 → 莉莉艾抽牌／檢索取得']
    return dict(strategy_result=selected,orders=[reports[1],reports[0]],order_comparison=comparison,samples=samples,
                branches=[dict(id=i+1,title=title,successes=counts[i],denominator=samples,
                               setup_required_successes=setup_counts[i],
                               probability=counts[i]/samples,example=examples[i] or []) for i,title in enumerate(titles)],
                initial_successes=initial[0],moon_first_setup_possible=setup is not None,moon_first_setup_limited=limited,
                moon_first_reason='' if setup is not None else ('準備路線搜尋已達上限，尚未確認可行，並未證明不可行。' if limited else '目前無法在使用莉莉艾之前補齊月石、太陽岩與手牌基本鬥能量；或本回合月光循環已用。'),
                note='分支1與2互斥，合計莉莉艾先用；分支3與4互斥，合計月光循環先用。兩套不同策略不能直接相加。高級球必須付得起兩張代價且真的檢索到目標，才算成功。')
