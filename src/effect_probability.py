"""Public-information Monte Carlo rollouts under an explicit greedy policy.

Every trial resamples hidden prizes AND a shuffled deck. Decisions before a
search depend only on visible zones and the original catalogue. Only after
paying for a search may its selection inspect the sampled deck's contents.
This estimates this policy, never an optimal or oracle win probability.
"""
from collections import Counter
import math
import random
from .models import integer, BOARD_SLOTS
from .probability import validate_targets, analyze
from .training import effect_key, eligible_targets, apply_effect, finish_ultra_search, draw_into_hand
from .advanced_effects import (ability_key, top_pokemon, field_slots, blocked, profile, tower,
                               validate_search_catalogue, play_hand_to_slot, use_ability)
from .achievement import RouteCollector, action_step, draw_step, successful_route
from .auto_support import template

POLICY_VERSION = 'public-greedy-3'


def wilson(successes, trials):
    if not trials:
        return None
    z = 1.959963984540054
    p = successes / trials
    denominator = 1 + z*z/trials
    center = (p + z*z/(2*trials))/denominator
    radius = z*math.sqrt(p*(1-p)/trials + z*z/(4*trials*trials))/denominator
    return [0. if successes == 0 else max(0., center-radius),
            1. if successes == trials else min(1., center+radius)]


def reached(state, targets, mode):
    values = [sum(state.zones['hand'].get(cid, 0) for cid in t.ids) >= t.count for t in targets]
    return all(values) if mode == 'AND' else any(values)


def sample_world(state, rng, context=None):
    """Never copy a saved trial's deck order, prize identities or random seed."""
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    new = state.clone()
    unknown = [cid for cid, count in state.pool().items() for _ in range(count)]
    rng.shuffle(unknown)
    public_keys = ('turn', 'first_player', 'supporter_used', 'abilities_used', 'energy_attached',
                   'stadium_played', 'entered_turn', 'evolved_turn', 'bench_trigger')
    old = dict(state.rule_context)
    old.update(state.turn_conditions);old.update(context or {})
    old.update(state.training or {})
    if state.training is not None:old['own_knocked_out_last_turn']=state.training.get('own_knocked_out_last_turn',False)
    public_keys+=('own_knocked_out_last_turn','ability_source_tokens')
    from .current_turn_effects import PUBLIC_KEYS
    public_keys+=PUBLIC_KEYS
    from copy import deepcopy
    public = {key: deepcopy(old[key]) for key in public_keys if key in old}
    if old.get('full_deck_observed'):
        public.update(search_observed=True,full_deck_observed=True,deck_knowledge_source=old.get('deck_knowledge_source','deck_search'))
    new.training = dict(public, seed=rng.getrandbits(64), mulligans=0, rng_step=0,
                        turn=old.get('turn', 1), first_player=old.get('first_player', False),
                        supporter_used=old.get('supporter_used', False),
                        prizes=unknown[:state.unknown_prizes], deck_order=unknown[state.unknown_prizes:], log=[])
    new.training['opponent_bench_available']=True
    from .goal_progress import resample
    resample(state,new,rng)
    return new


class Policy:
    def __init__(self, state, targets, mode, allow_meow=True, ordered=False, goal_mode='held_or_used', order='ability_first'):
        self.targets, self.mode = targets, mode
        self.allow_meow, self.ordered = allow_meow, ordered
        self.goal_mode,self.order=goal_mode,order
        self.require_meow=False
        self.entry_priority='meow_first'
        self.effects = {cid: effect_key(card) for cid, card in state.deck.cards.items()}
        self.abilities = {cid: ability_key(card) for cid, card in state.deck.cards.items()}
        self.allowed = {}
        self.warnings = []
        for key in ('ultra_ball', 'pokepad', 'gong', 'meow_catch'):
            try:
                validate_search_catalogue(state, key)
            except ValueError as exc:
                self.allowed[key] = set()
                self.warnings.append(str(exc))
                continue
            self.allowed[key] = {cid for cid, card in state.deck.cards.items() if
                (key == 'ultra_ball' and card.kind in {'pokemon', 'basic_pokemon'}) or
                (key == 'pokepad' and card.kind in {'pokemon', 'basic_pokemon'} and not profile(card)['has_rule_box']) or
                (key == 'gong' and ((card.kind == 'basic_energy' and card.basic_energy_type == '鬥') or
                                   (card.kind == 'basic_pokemon' and profile(card)['type'] == 'Fighting'))) or
                (key == 'meow_catch' and card.subtype == '支援者卡')}

    def missing_value(self, state, cid):
        if self.goal_mode=='held_or_used':
            from .goal_progress import target_counts
            return sum(100 for target,count in zip(self.targets,target_counts(state,self.targets)) if cid in target.ids and count<target.count)
        return sum(100 for t in self.targets if cid in t.ids and
                   sum(state.zones['hand'].get(k, 0) for k in t.ids) < t.count)

    def teal_resources(self,state):
        """Visible grass energy and sources which can still use it this turn."""
        hand,t=state.zones['hand'],state.training
        grass=sum(q for k,q in hand.items() if state.deck.cards[k].kind=='basic_energy' and state.deck.cards[k].basic_energy_type=='草')
        tokens=t.get('ability_source_tokens',{});used=t.get('abilities_used',{})
        sources=sum(1 for slot in field_slots(state) if self.abilities[top_pokemon(state,slot)]=='teal_dance' and
                    not blocked(state,top_pokemon(state,slot)) and not used.get('teal:'+tokens.get(slot,'')))
        if any(not top_pokemon(state,f'bench{i}') for i in range(1,6)):
            sources+=sum(q for k,q in hand.items() if self.abilities[k]=='teal_dance' and not blocked(state,k))
        return grass,sources

    def value(self, state, cid):
        """Score visible utility. No deck order or hidden prize access here."""
        card, t = state.deck.cards[cid], state.training
        score = self.missing_value(state, cid)
        field = [top_pokemon(state, slot) for slot in field_slots(state)]
        moon = any(self.abilities[k] == 'moon_cycle' for k in field)
        sun = any(state.deck.cards[k].name == '太陽岩' for k in field)
        free = any(not top_pokemon(state, f'bench{i}') for i in range(1, 6))
        if free and ((self.abilities[cid] == 'moon_cycle' and not moon) or (card.name == '太陽岩' and not sun)):
            score += 25
        if card.kind == 'basic_energy' and card.basic_energy_type == '鬥' and not t.get('abilities_used', {}).get('moon_cycle') and moon:
            score += 24
        if self.allow_meow and self.abilities[cid] == 'meow_catch' and free and not t.get('abilities_used', {}).get('killer') and not blocked(state, cid):
            # A route explicitly requiring Meow must acquire its entry source,
            # rather than spend the only search on one of several other goals.
            score += 230 if self.require_meow and self.entry_priority=='meow_first' else 30
        key = self.effects[cid]
        if self.abilities[cid]=='shared_draw' and free and card.kind=='basic_pokemon':score+=35
        if self.abilities[cid] in {'teal_dance','flip_script'} and free:
            if self.abilities[cid]=='teal_dance' or(t.get('own_knocked_out_last_turn') and not t.get('abilities_used',{}).get('flip_script')):score+=35
        if self.abilities[cid]=='teal_dance' and free and self.mode=='AND':
            from .goal_progress import target_counts
            counts=(target_counts(state,self.targets) if self.goal_mode=='held_or_used' else
                    [sum(state.zones['hand'].get(k,0) for k in goal.ids) for goal in self.targets])
            missing=sum(max(0,goal.count-count) for goal,count in zip(self.targets,counts))
            grass,reserved=self.teal_resources(state)
            # When one direct search cannot complete all goals, value another
            # usable draw source. Reserve energy for sources already available.
            if missing>1 and grass>reserved and not blocked(state,cid):score+=140
        if card.kind=='basic_energy' and card.basic_energy_type=='草' and self.teal_resources(state)[1]:score+=24
        if key and key.startswith('zone_') and (card.subtype!='支援者卡' or(not t['supporter_used'] and not(t['turn']==1 and t['first_player']))):score+=15
        spec=template(card)
        from .rule_engine import RuleEngine
        if key in {'auto_draw','auto_shuffle_draw'} and (not spec['supporter'] or RuleEngine.supporter_status(state,card)[0] is True):score+=20
        if key == 'lillie' and not t['supporter_used'] and not (t['turn'] == 1 and t['first_player']):
            score += 20
        if key in {'ultra_ball', 'pokepad', 'gong', 'stretcher'}:
            score += 10
        return score

    def best(self, state, ids):
        # A setup piece already in hand need not be searched for again.
        # Keep its value for discard decisions, but avoid acquiring duplicates.
        hand = state.zones['hand']
        def useful(cid):
            if self.missing_value(state,cid): return True
            card = state.deck.cards[cid]
            if self.abilities[cid] in {'moon_cycle','meow_catch'}:
                return not any(q and self.abilities[k]==self.abilities[cid] for k,q in hand.items())
            if card.name=='太陽岩':
                return not any(q and state.deck.cards[k].name=='太陽岩' for k,q in hand.items())
            if card.kind=='basic_energy' and card.basic_energy_type=='鬥':
                return not any(q and state.deck.cards[k].kind=='basic_energy' and state.deck.cards[k].basic_energy_type=='鬥' for k,q in hand.items())
            if card.kind=='basic_energy' and card.basic_energy_type=='草':
                grass,sources=self.teal_resources(state)
                return grass<sources
            return True
        choices = sorted(cid for cid in ids if useful(cid) and self.value(state,cid)>0)
        if self.require_meow and self.entry_priority=='meow_first':
            entry=[cid for cid in choices if self.abilities[cid]=='meow_catch']
            if entry:return max(entry,key=lambda cid:self.value(state,cid))
        return max(choices, key=lambda cid: self.value(state, cid)) if choices else None

    def search(self, state):
        pending = state.training['pending_search']
        key = pending.get('key', 'ultra_ball') if isinstance(pending, dict) else 'ultra_ball'
        # Legal information: the card has been used and costs already paid.
        targets = eligible_targets(state, key)
        return finish_ultra_search(state, self.best(state, targets))

    def action(self, state):
        t, hand = state.training, state.zones['hand']
        if not t['turn'] or t.get('game_over'):
            return None
        options = []
        # Act on the entry trigger before another action closes its window.
        trigger = t.get('bench_trigger')
        if self.allow_meow and trigger and not t.get('abilities_used', {}).get('killer') and not blocked(state, trigger['cid']) and self.allowed['meow_catch'] and state.deck_size():
            return ('ability', trigger['slot'], None)
        field = [top_pokemon(state, slot) for slot in field_slots(state)]
        moon = any(self.abilities[k] == 'moon_cycle' for k in field)
        sun = any(state.deck.cards[k].name == '太陽岩' for k in field)
        used = t.get('abilities_used', {})
        from .zone_effects import ability_status,spec as zone_spec,eligible as zone_eligible
        for slot in field_slots(state):
            cid=top_pokemon(state,slot)
            if self.abilities[cid]=='shared_draw':
                from .shared_effects import ability_status as shared_status,cost_options
                if shared_status(state,slot)[0] is True:
                    costs=cost_options(state,cid)
                    if costs:
                        cost=min(costs,key=lambda row:sum(q*self.value(state,k) for k,q in row.items()))
                        options.append((70,('ability',slot,cost)))
            if self.abilities[cid] in {'teal_dance','flip_script'} and not ability_status(state,slot):
                energy=None
                if self.abilities[cid]=='teal_dance':
                    from .zone_effects import energy_options
                    cost=min(energy_options(state,zone_spec(state.deck.cards[cid])),key=lambda row:sum(q*self.value(state,k) for k,q in row.items()))
                    energy=next(iter(cost)) if sum(cost.values())==1 else cost
                options.append((70,('ability',slot,energy)))
        if moon and sun and not used.get('moon_cycle') and state.deck_size():
            energy = [cid for cid, q in hand.items() if q and state.deck.cards[cid].kind == 'basic_energy' and state.deck.cards[cid].basic_energy_type == '鬥']
            if energy:
                cost = min(sorted(energy), key=lambda cid: self.missing_value(state, cid))
                slot = next(slot for slot in field_slots(state) if self.abilities[top_pokemon(state, slot)] == 'moon_cycle')
                options.append((70, ('ability', slot, cost)))
        free = next((f'bench{i}' for i in range(1, 6) if not top_pokemon(state, f'bench{i}')), None)
        # Public remaining pool includes hidden prizes; it is NOT the true deck.
        pool = state.pool()
        pool.update(state.known_deck_counts)
        for cid in sorted(hand):
            if not hand[cid]:
                continue
            card, key = state.deck.cards[cid], self.effects[cid]
            zs=zone_spec(card)
            if zs and zs['zone']!='ability':
                if key in {'zone_bug','zone_dawn','zone_lana'}:
                    try:validate_search_catalogue(state,'pokepad' if key=='zone_lana' else 'gong')
                    except ValueError:continue
                allowed=not zs['supporter'] or(not t['supporter_used'] and not(t['turn']==1 and t['first_player']))
                if key=='zone_stamp':allowed=allowed and t.get('own_knocked_out_last_turn',False)
                source=state.zones['discard'] if zs['zone']=='discard' else pool
                candidates=zone_eligible(state,key,source) if key!='zone_stamp' else {}
                if allowed and ((key=='zone_stamp' and (state.deck_size() or sum(hand.values())>1)) or
                     (candidates and any(self.value(state,k)>0 for k in candidates))):
                    options.append((85 if not zs['supporter'] else 25,('supporter' if zs['supporter'] else 'zone_action',cid,None)))
            if free and not self.missing_value(state, cid):
                setup = ((self.abilities[cid] == 'moon_cycle' and not moon) or
                         (card.name == '太陽岩' and not sun))
                if setup:
                    options.append((45, ('place', cid, free)))
                if self.abilities[cid] in {'teal_dance','flip_script','shared_draw'} and card.kind=='basic_pokemon' and self.value(state,cid)>0:
                    options.append((45,('place',cid,free)))
                if self.allow_meow and self.abilities[cid] == 'meow_catch' and not used.get('killer') and not blocked(state, cid) and self.allowed['meow_catch'] and state.deck_size():
                    options.append((200 if self.require_meow else 55, ('place', cid, free)))
            if key in {'ultra_ball', 'pokepad', 'gong'} and state.deck_size():
                candidates = [k for k in self.allowed[key] if pool.get(k, 0)]
                best = self.best(state, candidates)
                if best and self.value(state, best) > 0:
                    cost = Counter()
                    if key == 'ultra_ball':
                        remaining = Counter(hand)
                        remaining[cid] -= 1
                        for _ in range(2):
                            choices = [k for k, q in remaining.items() if q and not any(k in target.ids for target in self.targets)]
                            if not choices:
                                break
                            # All goal cards are protected, including extra copies.
                            selected = min(sorted(choices),key=lambda k:self.value(state,k))
                            cost[selected] += 1
                            remaining[selected] -= 1
                        if sum(cost.values()) != 2:
                            continue
                    # Prefer an inexpensive setup, and a direct missing goal,
                    # rather than consuming two useful cards for the same setup.
                    priority = (80 + min(30,self.value(state,best)/10)
                                - 20*sum(cost.values())
                                + (60 if self.missing_value(state,best) else 0))
                    options.append((priority, ('search', cid, dict(cost))))
            elif key == 'stretcher':
                candidates = [k for k, q in state.zones['discard'].items() if q and state.deck.cards[k].kind in {'basic_pokemon', 'pokemon', 'basic_energy'}]
                best = self.best(state, candidates)
                if best and self.value(state, best) > 0:
                    options.append((90 + min(30, self.value(state, best)/10), ('recover', cid, best)))
            elif key in {'auto_draw','auto_shuffle_draw'}:
                spec=template(card)
                from .rule_engine import RuleEngine
                from .shared_effects import draw_count
                if RuleEngine.legality(state,cid)[0] is True:
                    count=draw_count(state,cid) if spec.get('shared_template') else spec['count']
                    from .shared_effects import cost_options
                    costs=cost_options(state,cid) if spec.get('shared_template') else [{}]
                    if costs:
                        cost=min(costs,key=lambda row:sum(q*self.value(state,k) for k,q in row.items()))
                        options.append((20+count,('supporter' if spec['supporter'] else 'item_draw',cid,cost or None)))
            elif key == 'lillie' and not t['supporter_used'] and not (t['turn'] == 1 and t['first_player']) and (state.deck_size() or sum(hand.values()) > 1):
                options.append((20, ('supporter', cid, None)))
            elif key=='boss' and any(cid in target.ids for target in self.targets) and not t['supporter_used'] and not (t['turn']==1 and t['first_player']) and t.get('opponent_bench_available',True):
                options.append((1000,('goal_supporter',cid,None)))
        option_filter = getattr(self, 'option_filter', None)
        if option_filter:
            options = [option for option in options if option_filter(state, option[1])]
        preferred={'ability'} if self.order=='ability_first' else {'supporter','goal_supporter'}
        ordered_options=[option for option in options if option[1][0] in preferred]
        if ordered_options:return max(ordered_options,key=lambda x:x[0])[1]
        if self.ordered:
            rank = {'recover':5, 'search':4, 'ability':3, 'place':2, 'supporter':1}
            return max(options, key=lambda x: (rank[x[1][0]], x[0]))[1] if options else None
        return max(options, key=lambda x: x[0])[1] if options else None

    def run(self, state, cancel=None, trace=None, phase='current'):
        from .goal_progress import fulfilled
        goal=lambda s:((fulfilled(s,self.targets,self.mode) if self.goal_mode=='held_or_used' else reached(s,self.targets,self.mode)) and (not self.require_meow or s.training.get('abilities_used',{}).get('killer',False)))
        for _ in range(128):
            if cancel and cancel():
                raise InterruptedError('分析已取消。')
            action = self.action(state)
            if goal(state):
                from .goal_progress import use_alone_finishes
                from .rule_engine import RuleEngine
                from .shared_effects import program
                automatic=next((cid for cid,q in state.zones['hand'].items() if q and
                    self.effects[cid] in {'auto_draw','auto_shuffle_draw'} and use_alone_finishes(state,cid,self.targets,self.mode)
                    and not (program(state.deck.cards[cid]) or {}).get('cost',{}).get('discard_hand',0)
                    and RuleEngine.legality(state,cid)[0] is True),None)
                if automatic:
                    before=state;spec=template(state.deck.cards[automatic])
                    state=apply_effect(state,automatic)
                    if trace is not None:trace.append(action_step(before,state,('supporter' if spec['supporter'] else 'item_draw',automatic,None),phase))
                    continue
                # Boss can be played without washing away another held goal.
                # Resolve that actual use instead of merely reporting it held.
                boss=next((cid for cid,q in state.zones['hand'].items() if q and self.effects[cid]=='boss' and any(cid in target.ids for target in self.targets)),None)
                t=state.training
                if self.goal_mode=='held_or_used' and boss and not t['supporter_used'] and not(t['turn']==1 and t['first_player']) and t.get('opponent_bench_available',True):
                    action=('goal_supporter',boss,None)
                else:
                    from .goal_progress import use_alone_finishes
                    lillie=next((cid for cid,q in state.zones['hand'].items() if q and self.effects[cid]=='lillie' and use_alone_finishes(state,cid,self.targets,self.mode)),None)
                    if self.goal_mode=='held_or_used' and lillie and not t['supporter_used'] and not(t['turn']==1 and t['first_player']) and (state.deck_size() or sum(state.zones['hand'].values())>1):
                        action=('supporter',lillie,None)
                    else:return state, True, False
            if action is None:
                return state, False, False
            kind, source, argument = action
            before = state
            if kind in {'supporter','zone_action'} and self.effects[source] and self.effects[source].startswith('zone_'):
                from .zone_effects import resolve_for_policy
                state=resolve_for_policy(state,source,self)
            elif kind == 'place':
                state = play_hand_to_slot(state, source, argument)
            elif kind == 'ability':
                state = use_ability(state, source, argument)
                if state.training.get('pending_search'):
                    state = self.search(state)
            elif kind == 'search':
                state = apply_effect(state, source, discard=argument, defer_search=True)
                state = self.search(state)
            else:
                state = apply_effect(state, source, discard=argument if isinstance(argument,dict) else None,target=argument if not isinstance(argument,dict) else None)
            if trace is not None:
                from .adaptive_presentation import visible_condition, explain_action, describe_next, outcome_condition
                step = action_step(before, state, action, phase)
                if trace and trace[-1].get('outcome_gate'):step['entry_gate']=trace[-1]['outcome_gate']
                next_action=None if goal(state) else self.action(state)
                step['outcome_gate'],step['outcome_reason']=outcome_condition(state,self.targets,self.mode,
                    next_action,goal(state),self.require_meow,self.goal_mode)
                step.update(condition=visible_condition(before),reason=explain_action(before,action),
                            decision=str(action),after_hand=dict(state.zones['hand']),
                            next_action='目標已持有或成功使用，停止操作。' if goal(state)
                            else describe_next(state,next_action))
                trace.append(step)
        return state, goal(state), True


def analyze_effects(state, targets, current_draws=0, next_extra_draws=0, mode='AND',
                    cancel=None, samples=1000, seed=20261127, context=None):
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    state.validate()
    validate_targets(state, targets, mode)
    for value in (current_draws, next_extra_draws, samples, seed):
        integer(value)
    if not 1 <= samples <= 20000:
        raise ValueError('模擬次數須介於1與20000。')
    if current_draws > state.deck_size():
        raise ValueError('本回合額外抽牌數超過剩餘牌庫。')
    t = state.training or context or {}
    if t.get('pending_search'):
        raise ValueError('請先完成待處理的檢索。')
    if t.get('game_over') or t.get('turn', 1) < 1:
        raise ValueError('請先配置戰鬥場並開始自己的回合；已結束的牌局需重新測起手。')
    if not top_pokemon(state, 'active'):
        raise ValueError('含效果分析需要戰鬥寶可夢，請先將一隻寶可夢放入戰鬥場。')
    policy = Policy(state, targets, mode, goal_mode='hand')
    rng = random.Random(seed)
    totals = dict(current=0, next_start=0, next_end=0)
    failures = rescued = limited = shortfall = 0
    routes = RouteCollector()
    for _ in range(samples):
        if cancel and cancel():
            raise InterruptedError('分析已取消。')
        world = sample_world(state, rng, context)
        trace = []
        initial_route = successful_route(world, targets, []) if reached(world, targets, mode) else None
        drawn = draw_into_hand(world, current_draws)
        if current_draws:
            trace.append(draw_step(world, drawn, 'current'))
            world.training.pop('bench_trigger', None)
        world, now, cap = policy.run(world, cancel, trace)
        first_route = (initial_route or successful_route(world, targets, trace)) if now else None
        if now:
            routes.add('current', first_route)
        limited += int(cap)
        totals['current'] += now
        if world.training['deck_order']:
            world.training['turn'] += 1
            world.training['supporter_used'] = False
            world.training['abilities_used'] = {}
            world.training['energy_attached'] = False
            world.training['stadium_played'] = False
            world.training.pop('bench_trigger', None)
            drawn = draw_into_hand(world, 1)
            trace.append(draw_step(world, drawn, 'next_start', natural=True))
            start = now or reached(world, targets, mode)
            if start and first_route is None:
                first_route = successful_route(world, targets, trace)
            shortfall += len(world.training['deck_order']) < next_extra_draws
            drawn = draw_into_hand(world, next_extra_draws)
            if next_extra_draws:
                trace.append(draw_step(world, drawn, 'next_end'))
            if not start:
                world, end, cap = policy.run(world, cancel, trace, 'next_end')
                limited += int(cap)
                if end:
                    first_route = successful_route(world, targets, trace)
            else:
                end = True
        else:
            start = end = now
        totals['next_start'] += start
        totals['next_end'] += end
        if start:
            routes.add('next_start', first_route)
        if end:
            routes.add('next_end', first_route)
        if not now:
            failures += 1
            rescued += bool(end)
            if end:
                routes.add('next_given_failure', first_route)
    unsupported = sorted({card.name for cid, card in state.deck.cards.items() if
                          (card.kind == 'trainer' and not policy.effects[cid] and not tower(card)) or
                          (card.kind in {'pokemon', 'basic_pokemon'} and card.effect_text and not policy.abilities[cid])})
    return dict({key: count/samples for key, count in totals.items()},
                next_given_failure=rescued/failures if failures else None,
                confidence={**{key: wilson(count, samples) for key, count in totals.items()}, 'next_given_failure': wilson(rescued, failures)},
                samples=samples, seed=seed, policy=POLICY_VERSION, limited_samples=limited,
                draw_shortfall_samples=shortfall,
                routes=routes.report(samples, failures),
                routes_note='依成功試驗的實際行動順序分組，每個時點最多列出三組及各組的一次成功例子。占比為此類成功樣本占全部試驗的比例，並非事先選定此路線的成功率；條件機率改以本回合失敗樣本為分母。抽牌內容是模擬例子，不保證實際會抽到，也不表示最佳行動。',
                baseline=analyze(state, targets, current_draws, next_extra_draws, mode, cancel),
                current_draws=current_draws, next_extra_draws=next_extra_draws, mode=mode,
                deck_size=state.deck_size(), unknown_pool=sum(state.pool().values()), prizes=[],
                method='蒙地卡羅模擬／公開資訊貪婪策略',
                included=['高級球', '寶可平板', '戰鬥鑼', '夜間擔架', '莉莉艾的決意', '月光循環', '殺手鐧捕捉'],
                unsupported=unsupported, warnings=list(dict.fromkeys(policy.warnings)),
                assumptions='目標為截至指定時點曾同時滿足手牌條件；已達成便計為成功。每次重新抽樣未知獎賞及牌庫，不讀練習局隱藏結果。優先回收／檢索缺少的關鍵卡，其次建立抽牌特性，最後使用洗手抽牌支援者；非最佳策略搜尋。額外抽牌先於效果執行，不能重複填入已模擬效果的抽牌數。下回合重置支援者及特性次數並自然抽一張；無牌可抽不繼續行動。未知卡文、對手干擾、攻擊、取獎賞不模擬。95%區間僅表示抽樣誤差，不包含策略或未支援效果偏差。')
