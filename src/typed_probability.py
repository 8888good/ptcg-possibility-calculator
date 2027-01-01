"""Event-based, type-aware paired Monte Carlo under declared public policies.

Every column of a strategy is measured along that strategy's complete paths.
Unknown card effects stay unknown; this is not a global optimality oracle.
"""
from collections import Counter,defaultdict
from copy import deepcopy
import random
from .analysis_models import AcquisitionMethod as AM,TargetGoal as TG,DRAW_METHODS,ProbabilityBreakdown,TurnProbabilityReport
from .analysis_events import EventTracker
from .probability import validate_targets
from .effect_probability import Policy,sample_world,wilson
from .advanced_effects import top_pokemon,field_slots,play_hand_to_slot,use_ability,ability_key
from .training import apply_effect,draw_into_hand,take_prize
from .rule_engine import RuleEngine
from .card_access import category
from .version import APP_VERSION
from .analysis_progress import work
from .analysis_runtime import calculation

DEADLINES=('current_turn','next_turn_start','next_turn_end','cumulative')
GOAL_METRIC={TG.ACQUIRE:'total_acquisition',TG.HOLD_AT_END_OF_TURN:'held_at_end_of_turn',
 TG.LEGALLY_USABLE:'legally_usable',TG.SUCCESSFULLY_PLAYED:'successfully_played',
 TG.DIRECT_TO_FIELD:'direct_to_field',TG.EVOLVE:'successfully_evolved',TG.ATTACH:'successfully_attached',
 TG.ACTIVATE_ABILITY:'ability_used',TG.RESOLVE_EFFECT:'effect_resolved',TG.COMPLETE_COMBO:'combo_completed'}


def tri(values,mode):
    if mode=='AND':return False if False in values else (None if None in values else True)
    return True if True in values else (None if None in values else False)


def status(state,target,goal):
    answers=[RuleEngine.support_status(state,cid,goal.value if isinstance(goal,TG) else goal) for cid in target.ids]
    normalized=[(a if isinstance(a,tuple) else (a,'')) for a in answers]
    if all(a[0] is True for a in normalized):return True,''
    return None,'；'.join(dict.fromkeys(a[1] for a in normalized if a[0] is not True)) or '此效果或特殊條件尚未支援。'


def _event_tokens(events,target,kinds,turn=None,destination=''):
    return {e.token for e in events if e.kind in kinds and e.card_id in target.ids and e.token and
            (turn is None or e.turn==turn) and (not destination or e.details.get('destination_slot',e.details.get('destination',e.details.get('slot','')))==destination)}


class Trial:
    def __init__(self,state,targets):
        self.targets=targets;self.initial_turn=state.training['turn'];self.tracker=EventTracker(state)
        self.usable=defaultdict(lambda:defaultdict(set));self.snapshots={};self.resources=Counter();self.limitations=set()
        self.carry=[];self.see(state)

    def see(self,state):
        turn=state.training['turn'];progress=state.training['goal_progress']
        from .current_turn_effects import passive_key,passive_active
        from .advanced_effects import field_slots,top_pokemon
        for slot in field_slots(state):
            cid=top_pokemon(state,slot)
            if not passive_key(state.deck.cards[cid]) or not passive_active(state,cid):continue
            from .zone_effects import source_token
            token=source_token(state,slot)
            marker=(turn,(cid,),0,'passive','',slot,token)
            if marker not in self.tracker._completed:
                self.tracker._completed.add(marker)
                self.tracker._emit(state,'CardEffectResolved',token,source_card_id=cid,details={'success':True,'passive':'overgrowth','slot':slot})
        for i,target in enumerate(self.targets):
            goal=target.goal if target.goal in {TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT} else TG.SUCCESSFULLY_PLAYED
            locations=(progress['locations']['board']+progress['locations']['hand']) if goal in {TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT} else progress['locations']['hand']
            for token in locations:
                cid=progress['cards'][token]
                if cid not in target.ids:continue
                ok,reason=RuleEngine.legality(state,cid,goal.value,destination=target.destination,ability=target.ability)
                if ok is True:self.usable[turn][i].add(token)
                elif ok is None and reason:self.limitations.add(reason)

    def observe(self,before,after,action):
        self.tracker.observe(before,after,action);self.see(after)
        kind=action[0] if isinstance(action,tuple) else action['kind']
        if kind not in {'turn_start','turn_end','natural_draw','prize'}:self.resources['actions']+=1
        old=before.training['goal_progress'];new=after.training['goal_progress']
        self.resources['cards_used']+=len(set(new['used'])-set(old['used']))
        self.resources['cards_discarded']+=len(set(new['locations']['discard'])-set(old['locations']['discard']))

    def metrics(self,state,target,index,deadline):
        events=self.tracker.events;turn=state.training['turn'];count=target.count
        period=None if deadline in {'current_turn','cumulative'} else turn
        acquisitions=[e for e in events if e.kind=='CardAcquired' and e.card_id in target.ids and
                      (period is None or e.turn==period)]
        records=[(e.token,e.acquisition_method,e) for e in acquisitions if e.destination_zone=='hand']
        if deadline in {'next_turn_start','next_turn_end'}:
            p=state.training['goal_progress']
            carry=([(token,p['cards'][token]) for token in p['locations']['hand']] if deadline=='next_turn_start' else self.carry)
            records=[(token,AM.ALREADY_IN_HAND,None) for token,cid in carry if cid in target.ids]+records
        unique=[];seen=set()
        for record in records:
            if record[0] not in seen:unique.append(record);seen.add(record[0])
        acquired=len(seen)>=count
        first=records[0][1] if records else None
        completion=unique[count-1][1] if acquired else None
        methods={method for _,method,_ in records if method is not None}
        ever={method.value:method in methods for method in AM}
        firsts={method.value:method==first for method in AM}
        completed={method.value:method==completion for method in AM}
        route_methods=completed if count>1 else firsts
        def grouped(allowed):return any(route_methods[m.value] for m in allowed)
        p=state.training['goal_progress'];held=sum(state.zones['hand'].get(cid,0) for cid in target.ids)>=count
        used=_event_tokens(events,target,{'CardPlayed'},period)
        entered=_event_tokens(events,target,{'CardMoved'},period)
        entered={e.token for e in events if e.token in entered and e.destination_zone=='board' and e.source_zone in {'hand','deck'} and (period is None or e.turn==period)}
        evolved=_event_tokens(events,target,{'PokemonEvolved'},period)
        attached=_event_tokens(events,target,{'EnergyAttached','ToolAttached'},period,target.destination)
        abilities=_event_tokens(events,target,{'AbilityUsed'},period,target.destination)
        if target.ability:
            from .rule_engine import ability_matches,matches_ability
            def requested_power(e):
                return matches_ability(state.deck.cards[e.card_id],target.ability) if e.details.get('ability')=='shared_draw' else ability_matches(e.details.get('ability') or e.details.get('passive'),target.ability)
            abilities={e.token for e in events if e.token in abilities and requested_power(e)}
        resolved={e.token for e in events if e.card_id in target.ids and e.kind=='CardEffectResolved' and
                  e.details.get('success',True) and (period is None or e.turn==period) and e.token}
        if target.ability:
            resolved={e.token for e in events if e.token in resolved and e.kind=='CardEffectResolved' and requested_power(e)}
        direct={e.token for e in events if e.card_id in target.ids and e.kind=='CardMoved' and e.source_zone=='deck' and
                e.destination_zone=='board' and (period is None or e.turn==period)}
        usable=set()
        for when,table in self.usable.items():
            if period is None or when==period:usable.update(table[index])
        if deadline=='next_turn_start':usable=set(self.usable[turn][index])
        result=dict(already_in_hand=grouped({AM.ALREADY_IN_HAND}),direct_draw=grouped(DRAW_METHODS),
            deck_search=grouped({AM.DECK_SEARCH}),discard_recovery=grouped({AM.DISCARD_RECOVERY}),
            prize_acquisition=grouped({AM.PRIZE_ACQUISITION}),other_acquisition=grouped({AM.OTHER}),
            total_acquisition=acquired,held_at_end_of_turn=held,
            direct_to_field=len(direct)>=count,legally_usable=len(usable)>=count,
            successfully_played=len(used)>=count,effect_resolved=len(resolved)>=count,
            successfully_entered=len(entered)>=count,successfully_evolved=len(evolved)>=count,
            successfully_attached=len(attached)>=count,ability_used=len(abilities)>=count,
            acquisition_with_supporter_available=None,acquisition_with_supporter_unavailable=None,
            acquired_but_never_usable=acquired and len(usable)<count,
            normal_energy_attached=False,effect_energy_attached=False,designated_energy_attached=None,
            tool_effect_applied=None,energy_requirement_satisfied=None,
            first_methods=firsts,ever_methods=ever,completion_methods=completed,
            per_card_acquisitions=[dict(token=token,method=method.value if method else 'other',turn=e.turn if e else turn) for token,method,e in unique])
        cats={category(state.deck.cards[cid]) for cid in target.ids}
        use_status,_=status(state,target,target.goal if target.goal in {TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT} else TG.SUCCESSFULLY_PLAYED)
        if use_status is None:
            for key in ('legally_usable','successfully_played','acquired_but_never_usable'):result[key]=None
        effect_status,_=status(state,target,TG.RESOLVE_EFFECT)
        if effect_status is None:result['effect_resolved']=None
        for key,goal in (('successfully_evolved',TG.EVOLVE),('successfully_attached',TG.ATTACH)):
            if status(state,target,goal)[0] is None:result[key]=None
        if cats=={'支援者'}:
            from .supporter_analysis import acquisition_allowance
            result['acquisition_with_supporter_available'],result['acquisition_with_supporter_unavailable']=acquisition_allowance(state,records,count)
        if cats!={'寶可夢'}:
            for key in ('direct_to_field','successfully_entered','successfully_evolved','ability_used'):result[key]=None
        else:
            from .advanced_effects import profile
            if all(state.deck.cards[cid].kind=='basic_pokemon' for cid in target.ids):result['successfully_evolved']=None
            if status(state,target,TG.ACTIVATE_ABILITY)[0] is None:result['ability_used']=None
            if use_status is None:result['successfully_entered']=None
        if not cats & {'能量','道具'}:result['successfully_attached']=None
        if cats=={'能量'}:
            for label,effect in (('normal_energy_attached',False),('effect_energy_attached',True)):
                tokens={e.token for e in events if e.kind=='EnergyAttached' and e.card_id in target.ids and
                        (period is None or e.turn==period) and (not e.details.get('normal_attachment',True))==effect and
                        (not target.destination or e.details.get('destination_slot',e.details.get('destination',e.details.get('slot','')))==target.destination)}
                result[label]=len(tokens)>=count
            if target.destination:result['designated_energy_attached']=len(attached)>=count
        else:result['normal_energy_attached']=result['effect_energy_attached']=None
        if cats=={'寶可夢'}:result['successfully_played']=len(used|direct)>=count
        result['goal_success']=result.get(GOAL_METRIC[target.goal])
        return result

    def snapshot(self,state,deadline):
        self.see(state)
        rows=[self.metrics(state,t,i,deadline) for i,t in enumerate(self.targets)]
        self.snapshots[deadline]=rows
        if deadline=='next_turn_start':
            p=state.training['goal_progress'];self.carry=[(token,p['cards'][token]) for token in p['locations']['hand']]
        return rows


class GoalPolicy(Policy):
    def __init__(self,state,targets,mode,trial,allow_meow=True,order='ability_first',entry='draw_first'):
        super().__init__(state,targets,mode,allow_meow=allow_meow,order=order)
        self.trial=trial;self.entry_priority=entry
        self.option_filter=self.permitted
        self._evolution_goals=[t for t in self.targets if t.goal in {TG.EVOLVE,TG.SUCCESSFULLY_PLAYED,TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT} and any(state.deck.cards[k].kind=='pokemon' for k in t.ids)]
        self._evolution_setup_cache={}

    def permitted(self,state,action):
        kind,source,_=action
        if state.training['turn']==self.trial.initial_turn:
            for target in self.targets:
                if target.horizon.value in {'next_turn_start','next_turn_end'} and source in target.ids and target.goal not in {TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT}:
                    return False
        if kind in {'supporter','goal_supporter'}:
            if state.supporter_locked:return False
            for target in self.targets:
                if target.horizon.value=='current_turn' and target.goal in {TG.LEGALLY_USABLE,TG.SUCCESSFULLY_PLAYED,TG.RESOLVE_EFFECT} and any(category(state.deck.cards[cid])=='支援者' for cid in target.ids):
                    if source not in target.ids and state.supporter_usage_limit-state.supporter_usage_count<=1:return False
        if kind=='ability' and state.training.get('ability_locked'):return False
        if kind in {'search','recover','zone_action','item_draw'} and state.training.get('item_locked'):return False
        if kind=='search' and state.training.get('search_locked'):return False
        if kind=='place' and (state.training.get('bench_locked') or state.training.get('pokemon_entry_locked')):return False
        if source in state.deck.cards:
            if RuleEngine.legality(state,source,'successfully_played')[0] is not True:return False
        elif source in state.battlefield:
            cid=top_pokemon(state,source)
            if not cid or RuleEngine.legality(state,cid,'activate_ability',source)[0] is not True:return False
        return True

    def evolution_setup_names(self,state):
        """Verified ancestors needed by field goals, using public zones only."""
        if not self._evolution_goals:return set()
        from .advanced_effects import profile
        key=tuple(sorted(top_pokemon(state,slot) for slot in field_slots(state)))
        if key in self._evolution_setup_cache:return self._evolution_setup_cache[key]
        field={state.deck.cards[top_pokemon(state,slot)].name for slot in field_slots(state)}
        needed=set()
        for target in self._evolution_goals:
            if sum(1 for slot in field_slots(state) if top_pokemon(state,slot) in target.ids)>=target.count:continue
            frontier=[profile(state.deck.cards[cid]).get('evolves_from') for cid in target.ids if profile(state.deck.cards[cid])]
            seen=set()
            while frontier:
                name=frontier.pop()
                if not name or name in seen or name in field:continue
                seen.add(name)
                parents=[c for c in state.deck.cards.values() if c.name==name and profile(c)]
                if not parents:continue
                needed.add(name);frontier.extend(profile(c).get('evolves_from') for c in parents)
        self._evolution_setup_cache[key]=needed;return needed

    def value(self,state,cid):
        score=super().value(state,cid);names=self.evolution_setup_names(state)
        card=state.deck.cards[cid]
        if card.name in names and sum(q for k,q in state.zones['hand'].items() if state.deck.cards[k].name==card.name)<1:score+=60
        from .goal_effects import verified_forest
        if names and verified_forest(card) and not any(q and verified_forest(state.deck.cards[k]) for k,q in state.battlefield['stadium'].items()):score+=40
        return score

    def action(self,state):
        # Respect the entry trigger before any other action closes it.
        if state.training.get('bench_trigger'):
            action=super().action(state)
            if action and action[0]=='ability':return action
        protected=set().union(*(target.ids for target in self.targets))
        for target in self.targets:
            if state.training['turn']==self.trial.initial_turn and target.horizon.value in {'next_turn_start','next_turn_end'}:continue
            phase='current_turn' if state.training['turn']==self.trial.initial_turn else ('cumulative' if target.horizon.value=='cumulative' else 'next_turn_end')
            metric=self.trial.metrics(state,target,self.targets.index(target),phase)
            if metric.get(GOAL_METRIC[target.goal]) is True:continue
            if target.goal in {TG.ACQUIRE,TG.HOLD_AT_END_OF_TURN,TG.LEGALLY_USABLE,TG.DIRECT_TO_FIELD,TG.COMPLETE_COMBO}:continue
            for cid in sorted(target.ids):
                actions=RuleEngine.legal_actions(state,cid,target.goal.value,destination=target.destination,ability=target.ability,protected_ids=protected)
                if actions:return actions[0]
                if target.goal in {TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT} and state.zones['hand'].get(cid,0) and (state.deck.cards[cid].kind in {'basic_pokemon','pokemon'} or state.deck.cards[cid].subtype=='競技場卡'):
                    actions=RuleEngine.legal_actions(state,cid,'successfully_played',protected_ids=protected)
                    if actions:return actions[0]
            # Establish a known evolution ancestor without assuming an
            # unverified species name or bypassing evolution timing.
            if target.goal in {TG.EVOLVE,TG.SUCCESSFULLY_PLAYED,TG.ACTIVATE_ABILITY,TG.RESOLVE_EFFECT}:
                parents=self.evolution_setup_names(state)
                from .goal_effects import verified_forest
                if parents:
                    for cid,q in state.zones['hand'].items():
                        if q and verified_forest(state.deck.cards[cid]):
                            actions=RuleEngine.legal_actions(state,cid,'successfully_played')
                            if actions:return actions[0]
                for cid,q in state.zones['hand'].items():
                    if q and state.deck.cards[cid].name in parents:
                        actions=RuleEngine.legal_actions(state,cid,'successfully_played',protected_ids=protected)
                        if actions:return actions[0]
        # New verified effects can supply field goals without being mistaken
        # for hand acquisition. The selector sees the real deck only after pay.
        from .goal_effects import new_effect_key as goal_effect_key
        for cid,q in sorted(state.zones['hand'].items()):
            if not q:continue
            key=goal_effect_key(state.deck.cards[cid])
            if key not in {'nest_ball','rare_candy'}:continue
            if key=='nest_ball':
                pool=Counter(state.pool())+Counter(state.known_deck_counts)
                if not any(q and state.deck.cards[k].kind=='basic_pokemon' and self.value(state,k)>0 for k,q in pool.items()):continue
            actions=RuleEngine.legal_actions(state,cid,'successfully_played',protected_ids=protected)
            if key=='rare_candy':actions=[a for a in actions if any(a[2]['evolution'] in t.ids and t.goal in {TG.EVOLVE,TG.SUCCESSFULLY_PLAYED} for t in self.targets)]
            if actions:return actions[0]
        action=super().action(state)
        if action:return action
        from .current_turn_effects import bonus_actions
        options=bonus_actions(state)
        if options:
            options.sort(key=lambda a: -(self.value(state,a[2]['known_prize']) if a[2].get('known_prize') else 0))
            return options[0]
        return None

    def selected(self,state):
        values=[]
        for i,target in enumerate(self.targets):
            phase='current_turn' if state.training['turn']==self.trial.initial_turn else ('cumulative' if target.horizon.value=='cumulative' else 'next_turn_end')
            row=self.trial.metrics(state,target,i,phase)
            if row.get(GOAL_METRIC[target.goal]) is True:self.trial.tracker.target_completed(state,target)
            if state.training['turn']==self.trial.initial_turn and target.horizon.value in {'next_turn_start','next_turn_end'}:
                values.append(row['held_at_end_of_turn'])
            else:values.append(row.get(GOAL_METRIC[target.goal]))
        return tri(values,self.mode) is True


def canonical_action(state,action):
    kind,source,argument=action
    if kind in {'play_card','use_card','use_ability','attach_tool','nest_ball','rare_candy','use_stadium','briar_bonus'}:
        return action
    if kind=='place':return ('play_card',source,argument)
    if kind=='ability':
        cid=top_pokemon(state,source)
        if ability_key(state.deck.cards[cid])=='shared_draw':
            return ('use_ability',cid,dict(slot=source,**({'discard':argument} if argument else {})))
        if isinstance(argument,dict):return ('use_ability',cid,dict(slot=source,attachment_cost=argument))
        return ('use_ability',cid,dict(slot=source,energy=argument))
    if kind in {'supporter','item_draw'}:
        from .shared_effects import program
        if program(state.deck.cards[source],'trainer'):return ('use_card',source,{'discard':argument} if argument else {})
    options=dict(discard=argument) if kind=='search' else dict(target=argument)
    return ('use_card',source,options)

def execute_action(state,action,policy):
    action=canonical_action(state,action)
    from .analysis_trace import record
    record('action',action)
    if action[0]=='briar_bonus':
        from .current_turn_effects import claim_bonus
        return claim_bonus(state,action[2].get('known_prize'))
    return RuleEngine.execute(state,action,selector=lambda paid,ids:policy.best(paid,ids))


def run_turn(state,policy,cancel=None):
    failures=set()
    for _ in range(96):
        if state.training.get('_path_ended'):return state,False
        if cancel and cancel():raise InterruptedError('分析已取消。')
        policy.trial.see(state)
        if policy.selected(state):return state,False
        action=policy.action(state)
        if action is None:return state,False
        signature=repr(action)
        if signature in failures:return state,False
        before=state
        try:state=execute_action(state,action,policy)
        except ValueError as exc:
            policy.trial.limitations.add(str(exc));failures.add(signature);return state,False
        # Legacy effects store a bool. Normalize the richer allowance after
        # each real play, not when acquiring a supporter.
        state.training['supporter_used']=state.supporter_usage_count>=state.supporter_usage_limit
        policy.trial.observe(before,state,action)
    return state,True


def begin_next(state,trial,opponent):
    from .analysis_trace import record
    record('action',('next_turn','',None))
    before=state;new=state.clone();t=new.training
    trial.tracker.observe(before,new,('turn_end','',None))
    from .current_turn_effects import reset_turn
    reset_turn(new)
    t['turn']+=1;t['supporter_used']=False;t['supporter_usage_count']=0;t['abilities_used']={}
    t['energy_attached']=False;t['stadium_played']=False;t['own_knocked_out_last_turn']=False
    t['goal_progress']['used']=[];t.pop('bench_trigger',None)
    if opponent=='supporter_locked_next':t['supporter_locked']=True
    trial.observe(before,new,('turn_start','',None));return new

def finish_horizon(state,policy,boundary,opponent='none',cancel=None):
    """Run only within the requested boundary, including lazy continuations."""
    from .analysis_horizon import AnalysisHorizon
    trial=policy.trial;capped=False
    if state.training['turn']==trial.initial_turn:
        if not state.training.get('_path_ended'):state,capped=run_turn(state,policy,cancel)
        trial.snapshot(state,'current_turn')
        if boundary is AnalysisHorizon.CURRENT_TURN_END:
            trial.tracker.turn_ended(state);return state,capped
        state=begin_next(state,trial,opponent);state.training.pop('_path_ended',None)
        trial.snapshot(state,'next_turn_start')
        if boundary is AnalysisHorizon.NEXT_TURN_START:return state,capped
        if state.training['deck_order']:
            before=state;state=state.clone();draw_into_hand(state,1);trial.observe(before,state,('natural_draw','',None))
        else:state.training['game_over']=True
    if boundary is AnalysisHorizon.NEXT_TURN_START:return state,capped
    if not state.training.get('game_over') and not state.training.get('_path_ended'):
        state,cap2=run_turn(state,policy,cancel);capped=capped or cap2
    trial.snapshot(state,'next_turn_end');trial.snapshot(state,'cumulative');trial.tracker.turn_ended(state)
    return state,capped


class Accumulator:
    def __init__(self,targets):
        self.targets=targets;self.analyzed=set();self.rows=[{h:defaultdict(float) for h in DEADLINES} for _ in targets]
        self.null=[{h:set() for h in DEADLINES} for _ in targets];self.methods=[{h:{k:Counter() for k in ('first_methods','ever_methods','completion_methods')} for h in DEADLINES} for _ in targets]
        self.good=0;self.unknown=0;self.fail_current=0;self.rescue=0;self.rescue_unknown=0;self.resources=Counter();self.limits=set();self.examples=[];self.caps=0;self.sup_used=0
        self.target_fail=[0]*len(targets);self.target_rescue=[0]*len(targets)
        self.target_rescue_unknown=[0]*len(targets)

    def add(self,trial,state,mode,capped):
        self.analyzed.update(trial.snapshots)
        chosen=[]
        for i,target in enumerate(self.targets):
            chosen.append(trial.snapshots[target.horizon.value][i]['goal_success'])
            if trial.snapshots['current_turn'][i]['goal_success'] is False:
                self.target_fail[i]+=1
                future=trial.snapshots.get('next_turn_end')
                self.target_rescue[i]+=bool(future) and future[i]['goal_success'] is True
                self.target_rescue_unknown[i]+=not future or future[i]['goal_success'] is None
            for horizon in DEADLINES:
                if horizon not in trial.snapshots:continue
                metrics=trial.snapshots[horizon][i]
                for key,value in metrics.items():
                    if key in self.methods[i][horizon]:
                        self.methods[i][horizon][key].update({k:int(v) for k,v in value.items()});continue
                    if isinstance(value,list):continue
                    if value is None:self.null[i][horizon].add(key)
                    else:self.rows[i][horizon][key]+=bool(value)
        success=tri(chosen,mode);self.good+=success is True;self.unknown+=success is None
        current=tri([r['goal_success'] for r in trial.snapshots['current_turn']],mode)
        future=tri([r['goal_success'] for r in trial.snapshots['next_turn_end']],mode) if 'next_turn_end' in trial.snapshots else None
        if current is False:self.fail_current+=1;self.rescue+=future is True;self.rescue_unknown+=future is None
        self.resources.update(trial.resources);self.limits.update(trial.limitations);self.caps+=capped
        self.sup_used+=any(e.kind=='SupporterUsageConsumed' for e in trial.tracker.events)
        if len(self.examples)<2 or (success is True and not any(e['success'] for e in self.examples)):
            example=dict(success=success,events=[e.to_dict() for e in trial.tracker.events])
            if len(self.examples)>=3:self.examples[-1]=example
            else:self.examples.append(example)

    def report(self,state,samples,statistics_mode,prizes):
        def rate(value):
            value=float(value)/samples
            # Weighted exact branches can sum to 1+2e-16; this corrects only
            # arithmetic drift, never rounds strategy objectives for ranking.
            if abs(value-1)<1e-12:return 1.
            if -1e-12<value<0:return 0.
            return value
        result=[]
        for i,target in enumerate(self.targets):
            deadlines={}
            for horizon in DEADLINES:
                if horizon not in self.analyzed:
                    from .analysis_horizon import unavailable_breakdown
                    template={**dict(self.rows[i]['current_turn']),**{k:None for k in self.null[i]['current_turn']},**{k:dict(v) for k,v in self.methods[i]['current_turn'].items()}}
                    deadlines[horizon]=unavailable_breakdown(template)
                    continue
                row={key:None if key in self.null[i][horizon] else rate(value) for key,value in self.rows[i][horizon].items()}
                for key in self.null[i][horizon]:row[key]=None
                for key,counter in self.methods[i][horizon].items():row[key]={m.value:rate(counter[m.value]) for m in AM}
                for route in row['first_methods']:
                    if route in {'attack_draw','stadium_draw','direct_to_bench','direct_to_field'} or (route=='prize_acquisition' and not prizes):
                        for key in ('first_methods','ever_methods','completion_methods'):row[key][route]=None
                if statistics_mode=='ever':
                    # Union events within each route category are accumulated
                    # separately below; do not add supporter/item/ability draws.
                    for key in ('direct_draw','deck_search','discard_recovery','other_acquisition','already_in_hand','prize_acquisition'):
                        row[key]=rate(self.rows[i][horizon].get('ever_'+key,0))
                if not prizes:row['prize_acquisition']=None
                deadlines[horizon]=row
            cats={category(state.deck.cards[cid]) for cid in target.ids}
            limits=[]
            for goal in (target.goal,TG.SUCCESSFULLY_PLAYED,TG.RESOLVE_EFFECT):
                ok,reason=status(state,target,goal)
                if ok is None and reason:limits.append(reason)
            if target.goal==TG.COMPLETE_COMBO:limits.append('戰術請以多個明確目標組合並選擇AND；單卡未指定戰術動作時為N/A。')
            conditional=self.target_rescue[i]/self.target_fail[i] if self.target_fail[i] and not self.target_rescue_unknown[i] else None
            turn_report=TurnProbabilityReport(current_turn=ProbabilityBreakdown.from_dict(deadlines['current_turn']),
                next_turn_start=ProbabilityBreakdown.from_dict(deadlines['next_turn_start']),next_turn=ProbabilityBreakdown.from_dict(deadlines['next_turn_end']),
                cumulative=ProbabilityBreakdown.from_dict(deadlines['cumulative']),next_turn_given_current_failure=conditional)
            result.append(dict(ids=sorted(target.ids),name='／'.join(dict.fromkeys(state.deck.cards[cid].name for cid in sorted(target.ids))),category='／'.join(sorted(cats)),count=target.count,goal=target.goal.value,horizon=target.horizon.value,
                deadlines=deadlines,first_methods=deadlines[target.horizon.value]['first_methods'],ever_methods=deadlines[target.horizon.value]['ever_methods'],completion_methods=deadlines[target.horizon.value]['completion_methods'],
                goal_probability=deadlines[target.horizon.value]['goal_success'],limitations=list(dict.fromkeys(limits)),conditional_next_success=conditional,turn_report=turn_report.to_dict(),
                held=sum(state.zones['hand'].get(cid,0) for cid in target.ids),known_deck_count=sum(state.known_deck_counts[cid] for cid in target.ids) if all(cid in state.known_deck_counts for cid in target.ids) else None))
        return dict(goal_probability=None if self.unknown else self.good/samples,goal_bounds=[self.good/samples,(self.good+self.unknown)/samples],unknown_probability=self.unknown/samples,
            targets=result,resource_cost={key:value/samples for key,value in self.resources.items()},supporter_consumed_probability=self.sup_used/samples,
            examples=self.examples,limitations=sorted(self.limits),limited_trials=self.caps,
            conditional_next_success=self.rescue/self.fail_current if self.fail_current and not self.rescue_unknown else None)

    def add_weighted(self,trial,state,mode,capped,weight):
        """Aggregate a complete policy's joint leaves, including failed outcomes."""
        weight=float(weight)
        row=Accumulator(self.targets);row.add(trial,state,mode,capped)
        self.analyzed.update(row.analyzed);self.limits.update(row.limits)
        for key in ('good','unknown','fail_current','rescue','rescue_unknown','caps','sup_used'):setattr(self,key,getattr(self,key)+weight*getattr(row,key))
        for key in ('target_fail','target_rescue','target_rescue_unknown'):
            for i,value in enumerate(getattr(row,key)):getattr(self,key)[i]+=weight*value
        for key,value in row.resources.items():self.resources[key]+=weight*value
        for i in range(len(self.targets)):
            for h in DEADLINES:
                self.null[i][h].update(row.null[i][h])
                for key,value in row.rows[i][h].items():self.rows[i][h][key]+=weight*value
                for group,counter in row.methods[i][h].items():
                    for key,value in counter.items():self.methods[i][h][group][key]+=weight*value
        if row.examples and (len(self.examples)<2 or (row.examples[0]['success'] is True and not any(x['success'] is True for x in self.examples))):
            example={**row.examples[0],'branch_probability':float(weight)}
            if len(self.examples)>=3:self.examples[-1]=example
            else:self.examples.append(example)


@calculation
def analyze_typed(state,targets,mode='AND',samples=1000,seed=20261127,context=None,cancel=None,
                  statistics_mode='first',opponent_scenario='none',prize_draws=0,collector=None,analysis_horizon=None,
                  particle_limit=256,search_node_limit=96,search_depth=6,search_time_limit=4):
    from .strategy_search import analyze
    return analyze(state,targets,mode,samples,seed,context,cancel,statistics_mode,opponent_scenario,prize_draws,collector,analysis_horizon,
                   particle_limit,search_node_limit,search_depth,search_time_limit)
