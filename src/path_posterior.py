"""Recover conditional path support from the original joint hidden-card model.

Rejection is against observations, never goal success. The current draw is then
integrated with its conditional kernel, rather than waiting for a rare natural
draw to appear. A bounded unsuccessful attempt stays incomplete, not zero.
"""
from collections import Counter
from fractions import Fraction
from time import monotonic

def possible(state,node,specified):
    pool=state.pool();n=node.draw_count;prizes=state.unknown_prizes;size=sum(pool.values())-prizes
    order={} if node.random_kind=='prize' else (state.training or {}).get('_path_order',{})
    if node.random_kind=='prize':
        # Only an upper support bound is required; recovery validates the joint posterior.
        return sum(specified.values())<=n and all(q<=pool.get(cid,0) for cid,q in specified.items())
    top=order.get('top',[]);bottom=order.get('bottom',[]);reserved=Counter(top+bottom)
    fixed=Counter(top[:n]);fixed.update(bottom[:max(0,n-(size-len(bottom)))])
    random_n=min(max(0,n-len(top)),max(0,size-len(top)-len(bottom)))
    wanted={cid:q-fixed[cid] for cid,q in specified.items()}
    if any(q<0 for q in wanted.values()) or sum(wanted.values())>random_n:return False
    # DP retains prize correlations, plus how much unlisted middle capacity is removed.
    states={(0,0)}
    for cid,quantity in pool.items():
        maximum=quantity-reserved[cid]-wanted.get(cid,0)
        if maximum<0:return False
        choices=([quantity-state.known_deck_counts[cid]] if cid in state.known_deck_counts else range(min(prizes,maximum)+1))
        states={(used+q,other+(q if cid not in specified else 0)) for used,other in states for q in choices if 0<=q<=maximum and used+q<=prizes}
    capacity=sum(q-reserved[cid] for cid,q in pool.items() if cid not in specified)
    return any(used==prizes and capacity-other>=random_n-sum(wanted.values()) for used,other in states)

def replenish(session,node,specified,attempt_limit=2048,time_limit=12):
    from .interactive_path import Particle,_operate,_initial_belief
    from .models import GameState
    from .typed_probability import Trial
    from .effect_probability import sample_world
    from .goal_progress import ensure
    from .conditional_probability import known_draw
    from .rule_engine import RuleEngine
    start=monotonic();original=GameState.from_dict(session.original)
    parent=session.nodes[node.pending_input_id] if node.pending_input_id else node
    chain=[parent];cursor=parent
    while cursor.parent_id:cursor=session.nodes[cursor.parent_id];chain.append(cursor)
    chain.reverse();accepted=[];attempts=0
    restrictions=('supporter_usage_count','supporter_usage_limit','supporter_locked','item_locked','ability_locked','bench_locked','evolution_locked','stadium_locked','tool_locked','search_locked','pokemon_entry_locked','energy_attachment_locked','allow_first_turn_supporter','tool_attachment_limit')
    context=RuleEngine.context(original);context.update(session.context or {});context.update(original.training or {})
    while attempts<attempt_limit and monotonic()-start<time_limit and len(accepted)<session.cap:
        attempts+=1;world=sample_world(original,session.rng,session.context)
        world.training.update({k:context[k] for k in restrictions if k in context})
        particle=Particle(world,Trial(world,session.targets));pending=None
        try:
            # Known order is an observation: reject incompatible orders, never force
            # an impossible prize composition or forget its likelihood.
            top=original.rule_context.get('known_deck_top',[]);bottom=original.rule_context.get('known_deck_bottom',[])
            order=world.training['deck_order']
            if top and order[:len(top)]!=top:continue
            if bottom and order[-len(bottom):]!=bottom:continue
            if top or bottom:world.training['_path_order']={'top':top,'bottom':bottom}
            for step in chain[1:]:
                if step.effect_stage:continue
                if step.pending_input_id:
                    pending=step;continue
                if 'constraints' in step.outcome:
                    if pending is None:raise ValueError('缺少抽牌前狀態')
                    prepared=session._prepared(particle,pending).state
                    counts=Counter((prepared.training['prizes'] if pending.random_kind=='prize' else prepared.training['deck_order'])[:pending.draw_count])
                    if any(counts[cid]!=q for cid,q in step.outcome['constraints'].items()):raise ValueError('觀察不符')
                    particle=_operate(particle,pending.operation,session.opponent);pending=None
                elif step.operation:particle=_operate(particle,step.operation,session.opponent)
                if 'observed' in step.outcome:
                    state=particle.state;search=state.training['pending_search'];key=search.get('key','ultra_ball')
                    counts=search['visible_top'] if key=='zone_bug' else state.zones['discard'] if key in {'zone_energy','zone_lana'} else Counter(state.training['deck_order'])
                    if +Counter(counts)!=+Counter(step.outcome['observed']):raise ValueError('查看內容不符')
                    if key not in {'zone_bug','zone_energy','zone_lana'}:
                        from .deck_knowledge import observe_deck
                        observe_deck(state)
                if 'confirmed_hand' in step.outcome and +Counter(particle.state.zones['hand'])!=Counter(step.outcome['confirmed_hand']):raise ValueError('手牌不符')
            accepted.append(particle)
        except (ValueError,KeyError,StopIteration):continue
    if not accepted:return [],dict(attempts=attempts,accepted=0,complete=False)
    rows=[];probability=Fraction()
    for p in accepted:
        prepared=session._prepared(p,node).state;counts=Counter(prepared.training['prizes'] if node.random_kind=='prize' else prepared.training['deck_order'])
        order={} if node.random_kind=='prize' else prepared.training.get('_path_order',{})
        mass=known_draw(counts,node.draw_count,specified,order.get('top',()),order.get('bottom',()))[0]
        probability+=mass/len(accepted)
        if mass:p.weight=Fraction(1,len(accepted));rows.append(p)
    return rows,dict(attempts=attempts,accepted=len(accepted),support=len(rows),probability=probability,complete=False)
