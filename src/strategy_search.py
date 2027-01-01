"""Two information-set searches, lexicographic probability/physical cost.

Uses PathSession's existing staged rule transitions and joint hidden beliefs.
Decisions are shared across indistinguishable worlds. Only observations split
the policy. Search limits produce feasible lower-bound policies, never a proof.
"""
from collections import Counter,defaultdict,OrderedDict
from copy import deepcopy
from dataclasses import dataclass,replace
from fractions import Fraction as F
from itertools import chain
from time import monotonic
import random,json
from types import SimpleNamespace
from .resource_ledger import ledger,summarize,CONSUMPTION_VERSION
from .analysis_progress import work

# Presentation-only first/ever switches reuse the very same completed search.
# Keys include public/hidden joint belief, rules, targets, horizon and budgets.
SEARCH_RESULT_CACHE=OrderedDict()

@dataclass
class Value:
    probability:F
    cost:F
    leaves:list
    tree:dict
    complete:bool=True
    unknown:F=F()

def rank(value):return value.probability,-value.cost
def better(a,b):return rank(a)>rank(b)

def same_policy(a,b,session):
    from .advanced_effects import ability_key
    no_meow=not any(ability_key(c)=='meow_catch' for c in session.current.particles[0].state.deck.cards.values())
    def clean(v):
        if isinstance(v,dict):return {k:clean(x) for k,x in v.items() if not(no_meow and k=='forbidden_meow')}
        if isinstance(v,list):return [clean(x) for x in v]
        return v
    return clean(a)==clean(b)

class Search:
    def __init__(self,forbidden=False,max_nodes=96,max_depth=6,chance_limit=32,time_limit=4,cancel=None):
        self.forbidden=forbidden;self.max_nodes=max_nodes;self.max_depth=max_depth;self.chance_limit=chance_limit
        self.deadline=monotonic()+time_limit if time_limit is not None else None;self.cancel=cancel;self.nodes=0;self.hits=0;self.cache={};self.path_cache={};self.reasons=set();self.active=set();self.restriction_irrelevant=False
    def check(self):
        if self.cancel and self.cancel():raise InterruptedError('分析已取消。')
    def limited(self):return self.nodes>=self.max_nodes or (self.deadline is not None and monotonic()>self.deadline)
    def forbidden_action(self,s,a):
        from .advanced_effects import ability_key
        return self.forbidden and a[0]=='use_ability' and a[1] in s.current.particles[0].state.deck.cards and ability_key(s.current.particles[0].state.deck.cards[a[1]])=='meow_catch'
    def terminal(self,s):
        from .typed_probability import tri
        node=s.current;leaves=[];good=F();unknown=F();cost=F()
        for original in node.particles:
            p=replace(original,state=original.state.clone(),trial=deepcopy(original.trial));t=p.trial;state=p.state
            if state.training['turn']==t.initial_turn:t.snapshot(state,'current_turn')
            elif s.horizon.value!='next_turn_start':t.snapshot(state,'next_turn_end');t.snapshot(state,'cumulative')
            if s.horizon.value=='next_turn_start':t.snapshot(state,'next_turn_start')
            chosen=tri([t.snapshots[x.horizon.value][i]['goal_success'] if x.horizon.value in t.snapshots else None for i,x in enumerate(s.targets)],s.mode)
            good+=p.weight*(chosen is True);unknown+=p.weight*(chosen is None)
            record=ledger(t.tracker.events,state.deck.cards,target_ids={cid for x in s.targets for cid in x.ids},final_deck=state.training['deck_order'])
            cost+=p.weight*record['cumulative_cards_consumed'];leaves.append((p.weight,p))
        return Value(good,cost,leaves,dict(kind='terminal',label='依指定期限判定目標'),unknown=unknown)
    def outcomes(self,s):
        """All full public draw multisets, or a joint weighted sample (not top-N)."""
        from .conditional_probability import allocations,known_draw
        rows={};node=s.current
        try:
            for counts,order,weight in s._random_belief():
                for draw in allocations(counts,min(node.draw_count,sum(counts.values())),self.chance_limit):
                    specified={cid:draw.get(cid,0) for cid in counts}
                    mass=known_draw(counts,node.draw_count,specified,order.get('top',()),order.get('bottom',()))[0]
                    if mass:
                        key=json.dumps(draw,sort_keys=True);entry=rows.setdefault(key,[draw,F()]);entry[1]+=weight*mass
                    if len(rows)>self.chance_limit:raise OverflowError
            return list(rows.values()),True
        except OverflowError:
            self.reasons.add('抽牌結果採聯合條件抽樣；非完整列舉。');rows={};rng=random.Random(s.seed+int(node.node_id))
            beliefs=s._random_belief()
            for _ in range(self.chance_limit):
                counts,order,_=rng.choices(beliefs,[float(x[2]) for x in beliefs])[0];top=order.get('top',[]);bottom=order.get('bottom',[])
                middle=Counter(counts);middle.subtract(top);middle.subtract(bottom);middle=list((+middle).elements());rng.shuffle(middle)
                draw=dict(Counter((list(top)+middle+list(bottom))[:node.draw_count]));key=json.dumps(draw,sort_keys=True)
                rows.setdefault(key,[draw,F()])[1]+=F(1,self.chance_limit)
            return list(rows.values()),False
    def choices(self,s):
        from .interactive_path import PathNodeType as NT
        from .conditional_probability import allocations
        n=s.current
        if n.node_type==NT.SELECTION:
            counts,maximum=s.selections()
            for amount in range(maximum+1):
                for row in allocations(counts,amount):yield ('select',[k for k,q in row.items() for _ in range(q)])
        elif n.node_type==NT.COST_SELECTION:
            counts,required=s.cost_options()
            for row in allocations(counts,required):yield ('cost',row)
        elif n.node_type==NT.TARGET_SELECTION:
            for option in s.stage_options():yield ('target',option)
        else:
            require_prize=any(p.state.training['turn']==p.trial.initial_turn and p.state.training.get('_path_prizes_taken',0)<s.prize_allowance for p in n.particles)
            for action in s._concrete_actions():
                if require_prize and action[0] not in {'prize','known_prize'}:continue
                if not self.forbidden_action(s,action):yield ('act',action)
    def apply(self,s,choice):
        kind,arg=choice
        return {'act':s.act,'select':s.select,'cost':s.choose_cost,'target':s.choose_target}[kind](arg)
    def label(self,s,choice):
        kind,arg=choice;cards=s.current.particles[0].state.deck.cards
        if kind=='act':return s.action_text(arg)
        if kind=='cost':return '支付代價：'+'、'.join(cards[k].name+f' ×{q}' for k,q in arg.items())
        if kind=='select':return '檢索／回收 '+('、'.join(cards[k].name+f' ×{q}' for k,q in Counter(arg).items()) if arg else '零張（結束檢索）')
        return '選擇效果目標：'+(arg if isinstance(arg,str) else s.action_text(arg))
    def stop(self,s):return self.walk(s,0,True)
    def rollout(self,s,count=4):
        """Feasible public-information continuation at a search boundary.

        This is a declared MC fallback, never evidence of global optimality.
        It does not inspect hidden order/prizes to choose an action.
        """
        from .typed_probability import GoalPolicy,finish_horizon,tri
        from .interactive_path import Particle
        from .goal_progress import ensure,shuffle
        from .advanced_effects import ability_key
        if len({json.dumps(s._public_state(p.state),sort_keys=True) for p in s.current.particles})>1:return self.stop(s)
        rng=random.Random(s.seed);leaves=[];good=cost=unknown=F();examples={}
        class Continuation(GoalPolicy):
            def action(policy,state):
                action=super().action(state)
                if action and self.forbidden and action[0] in {'ability','use_ability'}:
                    cid=action[1]
                    if cid in state.battlefield:
                        from .advanced_effects import top_pokemon
                        cid=top_pokemon(state,cid)
                    if cid in state.deck.cards and ability_key(state.deck.cards[cid])=='meow_catch':return None
                return action
        for _ in range(count):
            self.check();original=rng.choices(s.current.particles,[float(p.weight) for p in s.current.particles])[0]
            state=original.state.clone();trial=deepcopy(original.trial);state.training['seed']=rng.getrandbits(64);state.training['rng_step']=0
            gp=ensure(state);order=state.training.get('_path_order',{});pairs=list(zip(state.training['deck_order'],gp['deck']))
            a=len(order.get('top',[]));b=len(pairs)-len(order.get('bottom',[]));middle=pairs[a:b];rng.shuffle(middle);pairs=pairs[:a]+middle+pairs[b:]
            state.training['deck_order']=[k for k,_ in pairs];gp['deck']=[t for _,t in pairs]
            policy=Continuation(state,s.targets,s.mode,trial,not self.forbidden)
            state,capped=finish_horizon(state,policy,s.horizon,s.opponent,self.cancel)
            p=Particle(state,trial,F(1,count));v=tri([trial.snapshots[t.horizon.value][i]['goal_success'] for i,t in enumerate(s.targets)],s.mode)
            good+=p.weight*(v is True);unknown+=p.weight*(v is None)
            cost+=p.weight*ledger(trial.tracker.events,state.deck.cards)['cumulative_cards_consumed'];leaves.append((p.weight,p))
            from .typed_presentation import event_steps
            events=trial.tracker.events[len(original.trial.tracker.events):]
            steps=event_steps([e.to_dict() for e in events],{k:c.name for k,c in state.deck.cards.items()},{k for t in s.targets for k in t.ids})
            record=ledger(events,state.deck.cards,final_deck=state.training['deck_order'])
            identity=json.dumps(steps,ensure_ascii=False);entry=examples.setdefault(identity,dict(steps=steps,probability=0.,resource_events=record['events']))
            entry['probability']+=1/count
        return Value(good,cost,leaves,dict(kind='fallback',label='搜尋邊界的公開資訊後續（抽樣，非完整條件樹）',forbidden_meow=self.forbidden,samples=count,examples=list(examples.values())),False,unknown)
    def walk(self,s,depth=None,stop=False):
        from .interactive_path import PathNodeType as NT,signature
        self.check();depth=self.max_depth if depth is None else depth;n=s.current
        if n.node_type==NT.TERMINAL:return self.terminal(s)
        restriction=False if self.restriction_irrelevant else self.forbidden
        key=(s.fingerprint(),restriction,CONSUMPTION_VERSION,depth,stop,self.chance_limit)
        if key in self.cache:self.hits+=1;return self.cache[key]
        if not stop and (depth<=0 or self.limited()):
            self.reasons.add('搜尋深度、節點或時間預算已達上限；尚未證明全域最優。')
            value=self.stop(s);value=replace(value,complete=False);return value
        if not stop:self.nodes+=1;work('搜尋不使用喵喵ex策略' if self.forbidden else '搜尋不限制喵喵ex策略',nodes=self.nodes)
        # Random information is observed before a subsequent player decision.
        if n.random_kind in {'draw','peek','prize','inspection'}:
            if n.random_kind=='inspection':outcomes=[(r['key'],r['probability']) for r in s.observations()];exact=n.exact
            else:outcomes,exact=self.outcomes(s)
            branches=[];leaves=[];good=cost=unknown=F();complete=exact
            for outcome,mass in outcomes:
                self.check();child=s.fork()
                if n.random_kind=='inspection':child.observe(outcome);label='查看牌庫／公開範圍：'+'、'.join(child.current.particles[0].state.deck.cards[k].name+f' ×{q}' for k,q in child.current.outcome.get('observed',{}).items())
                else:
                    full={cid:outcome.get(cid,0) for cid in s.draw_options(True)};child.draw(full,complete=True)
                    label='抽牌結果：'+('、'.join(child.current.particles[0].state.deck.cards[k].name+f' ×{q}' for k,q in outcome.items()) or '無牌可抽')
                v=self.walk(child,depth,stop);good+=mass*v.probability;cost+=mass*v.cost;unknown+=mass*v.unknown;complete=complete and v.complete
                leaves.extend((mass*w,p) for w,p in v.leaves);branches.append(dict(label=label,probability=float(mass),next=v.tree))
            value=Value(good,cost,leaves,dict(kind='chance',label='依實際觀察結果決定後續',branches=branches),complete,unknown)
            self.cache[key]=value
            if not stop:self.path_cache[s.fingerprint()]=path_rates(value,s)
            return value
        if stop:
            choices=list(self.choices(s))
            if n.node_type==NT.SELECTION:choice=('select',[])
            elif n.node_type in {NT.COST_SELECTION,NT.TARGET_SELECTION}:
                if not choices:return self.terminal(s)
                choice=choices[0]  # legal completion of an already-started effect, explicitly a search bound
            else:
                mandatory_prize=[c for c in choices if c[0]=='act' and c[1][0] in {'prize','known_prize'}]
                actions=mandatory_prize or [c for c in choices if c[0]=='act' and c[1][0] in {'next_turn','next_turn_start','end_turn'}]
                future=[c for c in actions if c[1][0] in {'next_turn','next_turn_start'}]
                if not actions:return self.terminal(s)
                choice=(future or actions)[0]
            child=s.fork();self.apply(child,choice);v=self.walk(child,0,True)
            return replace(v,tree=dict(kind='decision',label=self.label(s,choice),choice=choice,next=v.tree))
        best=self.stop(s);ties=[];all_complete=True;progressed=False
        choices=list(self.choices(s))
        for index,choice in enumerate(choices):
            self.check()
            if self.limited():all_complete=False;self.reasons.add('合法候選尚未全部搜尋。');break
            child=s.fork()
            try:self.apply(child,choice)
            except ValueError as exc:self.reasons.add(str(exc));all_complete=False;continue
            marker=(child.fingerprint(),self.forbidden)
            if marker in self.active:all_complete=False;self.reasons.add('已略過重複循環；未宣稱完整搜尋。');continue
            self.active.add(marker)
            old_limit=self.max_nodes;old_deadline=self.deadline
            # Give every root/legal alternative a chance; the first DFS branch
            # must not consume the entire comparison budget.
            if len(choices)>1:
                self.max_nodes=self.nodes+max(1,(old_limit-self.nodes)//(len(choices)-index))
                if old_deadline:self.deadline=monotonic()+max(0,old_deadline-monotonic())/(len(choices)-index)
            try:v=self.walk(child,depth-1)
            finally:self.active.discard(marker);self.max_nodes=old_limit;self.deadline=old_deadline
            progressed=True;all_complete=all_complete and v.complete
            tree=dict(kind='decision',label=self.label(s,choice),choice=choice,next=v.tree)
            candidate=replace(v,tree=tree)
            if better(candidate,best):best=candidate;ties=[]
            elif rank(candidate)==rank(best) and tree!=best.tree:ties.append(tree)
        if not all_complete and depth==self.max_depth:
            candidate=self.rollout(s,getattr(self,'rollout_limit',128))
            if better(candidate,best):best=candidate;ties=[]
        tree={**best.tree}
        if ties:tree['tied_alternatives']=ties
        value=replace(best,tree=tree,complete=best.complete and all_complete and n.exact)
        self.cache[key]=value;self.path_cache[s.fingerprint()]=path_rates(value,s);return value

def search_pair(session,*,max_nodes=96,max_depth=6,time_limit=4,chance_limit=32,rollout_limit=128,cancel=None):
    from .advanced_effects import ability_key
    # The original engine has no transition out of the public lost zone. If all
    # copies are there (or absent), forbidding the effect changes no legal state
    # transition at any deadline. Both tasks can reuse exactly these entries;
    # reachable Meow sources must retain distinct caches and searches.
    initial=session.current.particles[0].state
    sources=[cid for cid,c in initial.deck.cards.items() if ability_key(c)=='meow_catch']
    irrelevant=all(initial.zones['lost'].get(cid,0)==initial.deck.counts[cid] for cid in sources)
    if any(any(word in c.effect_text for word in ('失落區','放逐')) for c in initial.deck.cards.values()):irrelevant=False
    results=[];engines=[]
    for forbidden in (True,False):
        engine=Search(forbidden,max_nodes,max_depth,chance_limit,time_limit,cancel);engine.rollout_limit=rollout_limit
        engine.restriction_irrelevant=irrelevant
        if irrelevant and engines:
            engine.cache=engines[0].cache;engine.path_cache=engines[0].path_cache
            engine.reasons.update(engines[0].reasons)
        value=engine.walk(session.fork());engines.append(engine);results.append(value)
    restricted,unrestricted=results
    # The unrestricted feasible set includes the *whole independently searched*
    # restricted policy. A legal incumbent prevents approximation reversing inclusion.
    if better(restricted,unrestricted):unrestricted=replace(restricted,complete=False)
    elif rank(restricted)==rank(unrestricted) and not same_policy(restricted.tree,unrestricted.tree,session):
        unrestricted=replace(unrestricted,tree={**unrestricted.tree,'tied_alternatives':[*unrestricted.tree.get('tied_alternatives',[]),restricted.tree]})
    return unrestricted,restricted,engines

def report_value(value,session,statistics_mode,prizes,identifier,engine):
    from .typed_probability import Accumulator
    from .analysis_models import AcquisitionMethod as AM,DRAW_METHODS
    accumulator=Accumulator(session.targets);cards=session.current.particles[0].state.deck.cards;resources=[];meow=F()
    for weight,p in value.leaves:
        for rows in p.trial.snapshots.values():
            for row in rows:
                ever=row['ever_methods']
                row.update(ever_direct_draw=any(ever[m.value] for m in DRAW_METHODS),ever_deck_search=ever[AM.DECK_SEARCH.value],
                    ever_discard_recovery=ever[AM.DISCARD_RECOVERY.value],ever_prize_acquisition=ever[AM.PRIZE_ACQUISITION.value],ever_other_acquisition=ever[AM.OTHER.value],ever_already_in_hand=ever[AM.ALREADY_IN_HAND.value])
        accumulator.add_weighted(p.trial,p.state,session.mode,not value.complete,weight)
        record=ledger(p.trial.tracker.events,cards,target_ids={k for t in session.targets for k in t.ids},final_deck=p.state.training['deck_order']);resources.append((weight,record))
        if any(e.kind=='AbilityUsed' and e.details.get('ability')=='meow_catch' for e in p.trial.tracker.events):meow+=weight
    result=accumulator.report(session.current.particles[0].state,1,statistics_mode,prizes)
    for target in result['targets']:
        deck_counts=Counter();prize_counts=Counter()
        for p in session.current.particles:
            deck_counts[sum(p.state.training['deck_order'].count(cid) for cid in target['ids'])]+=p.weight
            prize_counts[sum(p.state.training['prizes'].count(cid)+p.state.zones['prize'].get(cid,0) for cid in target['ids'])]+=p.weight
        target.update(deck_count_distribution={str(k):float(v) for k,v in deck_counts.items()},prize_count_distribution={str(k):float(v) for k,v in prize_counts.items()})
    resource=summarize(resources,cards);usage='not_used' if meow==0 else 'used' if meow==1 else 'conditional'
    suffix={'not_used':'不使用喵喵 ex','used':'使用喵喵 ex','conditional':'視結果使用喵喵 ex'}[usage]
    title=('全域最優解' if value.complete and not value.unknown else '目前搜尋到的最佳策略') if identifier=='unrestricted' else ('不使用喵喵 ex 的最優解' if value.complete and not value.unknown else '不使用喵喵 ex：目前搜尋到的最佳策略')
    if identifier=='unrestricted':title+='（'+suffix+'）'
    first=value.tree.get('label','不需要額外行動')
    if value.tree.get('kind')=='fallback':
        first=next((line for ex in value.tree.get('examples',[]) for line in ex['steps']), '不需要額外行動，目標已達成或沒有其他可用動作。')
    result.update(id=identifier,title=title,goal_probability=float(value.probability) if not value.unknown else None,goal_bounds=[float(value.probability),float(value.probability+value.unknown)],
        confidence=None,is_exact=value.complete and not value.unknown,optimality_status='proven_optimal' if value.complete and not value.unknown else 'best_found',
        search_bounds=[float(value.probability),float(value.probability)] if value.complete else [0.,1.],first_action=first,
        policy_graph=value.tree,resource_consumption=resource,expected_cards_consumed=resource['expected_cards_consumed'],
        minimum_cards_consumed=resource['minimum_cards_consumed'],maximum_cards_consumed=resource['maximum_cards_consumed'],
        meowth_usage_mode=usage,meowth_usage_probability=float(meow),analysis_horizon=session.horizon.value,
        limitations=list(dict.fromkeys(result['limitations']+sorted(engine.reasons))),search_nodes=engine.nodes,cache_hits=engine.hits,samples=None)
    result['resource_cost']['cards_consumed']=resource['expected_cards_consumed']
    from .advanced_effects import ability_key
    from .rule_engine import RuleEngine
    initial=session.current.particles[0].state
    sources=[dict(card_id=cid,name=c.name,mark=c.mark,ability='meow_catch') for cid,c in cards.items() if ability_key(c)=='meow_catch']
    legal=any(RuleEngine.legality(initial,row['card_id'],'activate_ability')[0] is True for row in sources)
    result.update(meowth_sources=sources,meowth_current_availability='absent' if not sources else 'currently_legal' if legal else 'currently_unavailable')
    return result

def analyze(state,targets,mode='AND',samples=1000,seed=20261127,context=None,cancel=None,statistics_mode='first',opponent_scenario='none',prize_draws=0,collector=None,analysis_horizon=None,
            particle_limit=256,search_node_limit=96,search_depth=6,search_time_limit=4):
    from .interactive_path import PathSession
    from .analysis_horizon import AnalysisHorizon
    from .version import APP_VERSION,RULES_REVISION
    from .probability import validate_targets
    from .deck_knowledge import analysis_state
    state=analysis_state(state);state.validate();validate_targets(state,targets,mode)
    for name,value,maximum in [('搜尋節點預算',search_node_limit,100000),('搜尋深度',search_depth,24),('搜尋秒數預算',search_time_limit,120)]:
        if type(value) is not int or not 1<=value<=maximum:raise ValueError(name+f'須為1至{maximum}的整數。')
    if type(samples) is not int or not 1<=samples<=20000:raise ValueError('試算次數須為1至20000。')
    if statistics_mode not in {'first','ever'}:raise ValueError('未知取得統計方式。')
    if not 0<=prize_draws<=state.unknown_prizes+sum(state.zones['prize'].values()):raise ValueError('假設取獎張數超出剩餘獎賞。')
    root=PathSession(state,targets,mode,context,seed,particle_limit,opponent_scenario,prize_allowance=prize_draws,cancel=cancel)
    root.horizon=AnalysisHorizon.for_targets(targets,analysis_horizon)
    key=(root.fingerprint(),CONSUMPTION_VERSION,samples,search_node_limit,search_depth,search_time_limit)
    if key in SEARCH_RESULT_CACHE:
        global_value,forbidden_value,engines=deepcopy(SEARCH_RESULT_CACHE[key]);SEARCH_RESULT_CACHE.move_to_end(key)
        work('重用相同條件及限制的策略搜尋快取')
    else:
        global_value,forbidden_value,engines=search_pair(root,max_nodes=search_node_limit,max_depth=search_depth,time_limit=search_time_limit,chance_limit=min(particle_limit,samples,32),rollout_limit=min(samples,256),cancel=cancel)
        summaries=[SimpleNamespace(nodes=e.nodes,hits=e.hits,reasons=e.reasons,path_cache=e.path_cache) for e in engines]
        SEARCH_RESULT_CACHE[key]=deepcopy((global_value,forbidden_value,summaries))
        while len(SEARCH_RESULT_CACHE)>4:SEARCH_RESULT_CACHE.popitem(last=False)
    from .rule_engine import RuleEngine
    unsupported=[]
    for cid,card in state.deck.cards.items():
        if card.kind=='trainer' and card.effect_text and any(zone in card.effect_text for zone in ('牌庫','手牌','棄牌')):
            status,reason=RuleEngine.support_status(state,cid,'resolve_effect')
            if status is None:unsupported.append(card.name+'：'+reason+' 不能證明全部合法卡文策略均已比較。')
    if unsupported:
        global_value=replace(global_value,complete=False);forbidden_value=replace(forbidden_value,complete=False)
        for e in engines:e.reasons.update(unsupported)
    a=report_value(global_value,root,statistics_mode,prize_draws,'unrestricted',engines[1]);b=report_value(forbidden_value,root,statistics_mode,prize_draws,'meow_forbidden',engines[0])
    identical=same_policy(global_value.tree,forbidden_value.tree,root) and a['meowth_usage_probability']==0
    b['same_steps_as_unrestricted']=identical
    comparison=dict(unrestricted_best=a,meowth_forbidden_best=b,probability_difference=float(global_value.probability-forbidden_value.probability),resource_difference=float(global_value.cost-forbidden_value.cost),
        search_tasks=2,restrictions=['unrestricted','meow_forbidden'],shared_initial_distribution=True)
    if not (a['is_exact'] and b['is_exact']):comparison['uncertainty_note']='這是候選策略的近似估計；差距很小或估計相同時，不宣稱真實成功率相同。請提高兩種限制的共同搜尋／抽樣精度後再比較。'
    raw=dict(typed_analysis=True,app_version=APP_VERSION,rules_revision=RULES_REVISION,method='information-set-lexicographic-search-1',effects=True,mode=mode,statistics_mode=statistics_mode,seed=seed,samples=samples,
        analysis_accuracy=dict(requested_samples=samples,chance_sample_limit=min(particle_limit,samples,32),root_fallback_sample_limit=min(samples,256),search_node_limit=search_node_limit,search_depth=search_depth,search_time_limit=search_time_limit,policy_evaluation='exact_when_complete_else_adaptive_conditional_samples'),
        initial_turn=root.current.particles[0].trial.initial_turn,analysis_horizon=root.horizon.value,analyzed_deadlines=list(root.horizon.deadlines),opponent_scenario=opponent_scenario,prize_draws=prize_draws,
        strategies=[a,b],strategy_comparison=comparison,targets=a['targets'],recommended_strategy='unrestricted',goal_probability=a['goal_probability'],conditional_next_success=a['conditional_next_success'],
        optimization=dict(search_tasks=2,search_nodes=sum(x.nodes for x in engines),cache_hits=sum(x.hits for x in engines)),assumptions=['僅兩種限制下的條件式策略搜尋；不強制使用喵喵ex。','先比較未四捨五入成功率，再比較累積棄置／失落卡牌消耗；場上投入和使用權分開。','預算或未知效果限制時是目前最佳可行策略，不是全域最優證明。','未指定對手獎賞／手牌條件時，依既有設定假設卡牌可使用；指定實際張數後依條件限制。','白蕾雅不預測擊倒；只有指定太晶擊倒情境後可額外取1張獎賞，取完結束本回合。'])
    allowed,reason=RuleEngine.supporter_status(root.current.particles[0].state);raw['initial_supporter_slot']=dict(allowed=allowed,reason=reason)
    root.current.analysis=path_rates(global_value,root);root.strategy_comparison=comparison
    root.search_settings=dict(search_node_limit=search_node_limit,search_depth=search_depth,search_time_limit=search_time_limit)
    for fingerprint,rates in engines[1].path_cache.items():root.cache[('optimized_path',fingerprint,False,CONSUMPTION_VERSION)]=rates
    if collector is not None:collector.search_session=root
    return raw

def path_rates(value,session):
    from .typed_probability import tri,DEADLINES
    rates={}
    for h in DEADLINES:
        if h not in session.horizon.deadlines:rates[h]=None;continue
        good=F();unknown=False
        for weight,p in value.leaves:
            v=tri([x['goal_success'] for x in p.trial.snapshots[h]],session.mode) if h in p.trial.snapshots else None
            good+=weight*(v is True);unknown=unknown or v is None
        rates[h]=None if unknown else float(good)
    rates.update(selected=None if value.unknown else float(value.probability),source='strategy_search',resources={'cards_consumed':float(value.cost)},is_exact=value.complete,analyzed_deadlines=list(session.horizon.deadlines),
        limitations=[] if value.complete else ['目前搜尋到的最佳策略；仍有未展開合法操作。'],note='沿用目前節點與既有規則轉移補算，不重跑初始牌局。')
    return rates
