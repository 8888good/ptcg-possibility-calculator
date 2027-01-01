"""Isolated, lazy hypothetical paths with weighted hidden worlds.

Exact count enumeration is used when bounded; large beliefs explicitly become
weighted Monte Carlo beliefs. No hidden representative replaces unspecified cards.
"""
from collections import Counter,defaultdict
from copy import deepcopy
from dataclasses import dataclass,field
from enum import Enum
from fractions import Fraction
import hashlib,json,random
from time import monotonic
from pathlib import Path
from .models import GameState
from .probability import Target,validate_targets
from .conditional_probability import allocations,draw_probability,conditional_draws,known_draw
from .effect_probability import sample_world,wilson
from .typed_probability import Trial,GoalPolicy,run_turn,begin_next,tri,GOAL_METRIC,DEADLINES
from .rule_engine import RuleEngine
from .analysis_models import GameEvent
from .training import draw_into_hand,take_prize,eligible_targets
from .advanced_effects import field_slots,top_pokemon,ability_key
from .path_randomness import resolving
from .goal_progress import ensure,shuffle
from .relevant_cards import RelevantCardAnalyzer
from .analysis_progress import work
from .version import APP_VERSION
from .analysis_cache import AnalysisCache
from .analysis_horizon import AnalysisHorizon
from .analysis_runtime import calculation

class PathNodeType(Enum):
    DECISION='decision'
    CHANCE='chance'
    SELECTION='selection'
    TURN='turn'
    TERMINAL='terminal'
    COST_SELECTION='cost_selection'
    TARGET_SELECTION='target_selection'

@dataclass
class Particle:
    state:GameState
    trial:Trial
    weight:Fraction=Fraction(1)
    sample_id:int|None=None

@dataclass
class DrawOutcome:
    drawn_cards:dict
    unknown_card_count:int
    total_draw_count:int
    probability:float|None=None
    # All specified zero counts are retained, not just positive counts.
    constraints:dict=field(default_factory=dict)

@dataclass
class PathNode:
    node_id:str
    parent_id:str|None
    node_type:PathNodeType
    description:str
    particles:list
    branch_probability:Fraction|None=None
    cumulative_probability:Fraction=Fraction(1)
    operation:object=None
    random_kind:str=''
    draw_count:int=0
    children_ids:list=field(default_factory=list)
    outcome:dict=field(default_factory=dict)
    analysis:dict|None=None
    exact:bool=True
    graph_cursor:list|None=None
    effect_stage:dict=field(default_factory=dict)
    distribution_info:dict=field(default_factory=dict)
    pending_input_id:str|None=None

class PendingRandom(Exception):
    def __init__(self,state,count,kind):self.state=state.clone();self.count=count;self.kind=kind

def signature(action):return json.dumps(action,ensure_ascii=False,sort_keys=True)

def reorder(state,front,rng):
    """Move physical deck tokens together with their card identities."""
    p=ensure(state);pairs=list(zip(state.training['deck_order'],p['deck']));chosen=[]
    for cid in front:
        i=next((i for i,(k,_) in enumerate(pairs) if k==cid),None)
        if i is None:raise ValueError('此抽牌組合不在牌庫中。')
        chosen.append(pairs.pop(i))
    rng.shuffle(pairs);pairs=chosen+pairs
    state.training['deck_order']=[k for k,_ in pairs];p['deck']=[token for _,token in pairs]

def _normalise(particles):
    mass=sum((p.weight for p in particles),Fraction())
    if not mass:raise ValueError('目前條件沒有合法的未知牌局。')
    return [Particle(p.state,p.trial,p.weight/mass,p.sample_id) for p in particles]

def _initial_belief(state,targets,context,rng,cap,cancel=None):
    context={**state.rule_context,**(context or {})}
    base=sample_world(state,rng,context);public=RuleEngine.context(state);public.update(context or {});public.update(state.training or {})
    restrictions=('supporter_usage_count','supporter_usage_limit','supporter_locked','item_locked','ability_locked','bench_locked','evolution_locked','stadium_locked','tool_locked','search_locked','pokemon_entry_locked','energy_attachment_locked','allow_first_turn_supporter','tool_attachment_limit')
    base.training.update({k:deepcopy(public[k]) for k in restrictions if k in public})
    p=ensure(base);known={t for values in p['locations'].values() for t in values}
    unknown=set(p['cards'])-known;eligible=unknown-set(p.get('not_prize',p['used']))
    counts=Counter(p['cards'][token] for token in eligible)
    required={cid:state.pool()[cid]-q for cid,q in state.known_deck_counts.items()}
    try:
        rows=[]
        free={k:q for k,q in counts.items() if k not in required}
        remaining=state.unknown_prizes-sum(required.values())
        # Count joint allocations with bounded DP before materialising worlds.
        # This counts compositions, never independent per-card prize guesses.
        dp=[1]+[0]*remaining
        for quantity in free.values():
            dp=[min(cap+1,sum(dp[n-q] for q in range(min(quantity,n)+1))) for n in range(remaining+1)]
        if dp[remaining]>cap:raise OverflowError
        for rest in allocations(free,remaining,cap):
            if cancel and cancel():raise InterruptedError('建立可能牌況已取消。')
            row={**rest,**required}
            probability=draw_probability(free,state.unknown_prizes-sum(required.values()),{k:row.get(k,0) for k in free})
            world=base.clone();gp=ensure(world);prizes=[]
            for cid,q in row.items():prizes.extend(sorted(token for token in eligible if gp['cards'][token]==cid)[:q])
            if len(prizes)!=state.unknown_prizes:continue
            deck=list(unknown-set(prizes));rng.shuffle(deck)
            gp['prizes']=prizes;gp['deck']=deck
            world.training['prizes']=[gp['cards'][t] for t in prizes];world.training['deck_order']=[gp['cards'][t] for t in deck]
            world.validate();rows.append(Particle(world,Trial(world,targets),probability))
        return _normalise(rows),True
    except OverflowError:
        rows=[]
        for _ in range(cap):
            if cancel and cancel():raise InterruptedError('建立可能牌況已取消。')
            world=sample_world(state,rng,context);world.training.update({k:deepcopy(base.training[k]) for k in restrictions if k in base.training})
            rows.append(Particle(world,Trial(world,targets),Fraction(1,cap)))
        return rows,False

def _observe_selection(trial,before,after):
    source=before.training.get('_path_search_source','');token=before.training.get('_path_search_token','')
    pending=before.training.get('pending_search');key=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
    method='discard_recovery' if isinstance(pending,dict) and pending.get('zone')=='discard' else 'deck_search'
    start=len(trial.tracker.events)
    trial.observe(before,after,dict(kind='deck_search',source=source,acquisition_method=method))
    events=trial.tracker.events[start:];success=any(e.kind=='CardAcquired' or (e.kind=='CardMoved' and e.destination_zone=='board') for e in events)
    resolved=[e for e in events if e.kind=='CardEffectResolved' and e.card_id==source]
    for event in resolved:event.token=token
    if not resolved:trial.tracker._emit(after,'CardEffectResolved',token,source_card_id=source,card_id=source,details={'success':success})
    after.training.pop('_path_search_source',None);after.training.pop('_path_search_token',None)

def _operate(particle,action,opponent):
    world=particle.state;trial=deepcopy(particle.trial)
    kind=action[0]
    if kind in {'next_turn','next_turn_start'}:
        if world.training['turn']>trial.initial_turn:raise ValueError('目前期限最多分析至下回合結束。')
        trial.snapshot(world,'current_turn');new=begin_next(world,trial,opponent);new.training.pop('_path_ended',None);trial.snapshot(new,'next_turn_start')
        if kind=='next_turn':
            before=new;new=new.clone()
            if new.training['deck_order']:draw_into_hand(new,1)
            else:new.training['game_over']=True
            trial.observe(before,new,('natural_draw','',None))
    elif kind=='end_turn':
        new=world.clone();trial.tracker.turn_ended(new)
        trial.snapshot(new,'current_turn' if new.training['turn']==trial.initial_turn else 'next_turn_end')
        new.training['_path_ended']=True
    elif kind=='prize':
        new=take_prize(world);trial.observe(world,new,action)
        new.training['_path_prizes_taken']=world.training.get('_path_prizes_taken',0)+1
    elif kind=='briar_bonus':
        from .current_turn_effects import claim_bonus
        new=claim_bonus(world,action[2].get('known_prize'));trial.observe(world,new,action);trial.tracker.turn_ended(new)
        trial.snapshot(new,'current_turn' if new.training['turn']==trial.initial_turn else 'next_turn_end')
    elif kind=='known_prize':
        from .goal_progress import move
        new=world.clone();cid=action[1];move(new,cid,'prize','hand');new.zones['prize'][cid]-=1;new.zones['hand'][cid]=new.zones['hand'].get(cid,0)+1
        new.training['_path_prizes_taken']=world.training.get('_path_prizes_taken',0)+1;new.validate();trial.observe(world,new,('prize',cid,{}))
    elif kind=='finish_search':
        picks=iter(action[2]);source=world.training.get('_path_search_source','')
        new=RuleEngine.resolve_pending(world,lambda paid,ids:next(picks,None))
        _observe_selection(trial,world,new)
    else:
        new=RuleEngine.execute(world,action)
        trial.observe(world,new,action)
        if new.training.get('pending_search'):
            new.training['_path_search_source']=action[1]
            new.training['_path_search_token']=next((e.token for e in reversed(trial.tracker.events) if e.card_id==action[1] and e.kind in {'CardPlayed','AbilityUsed'}),'')
    return Particle(new,trial,particle.weight,particle.sample_id)

def _paid_preview(choice,particle,action):
    """The executor's pre-random snapshot already contains paid card costs.

Only display pending use limits here. Resolution restarts from the immutable
input, so costs and random-number steps are never applied twice.
"""
    state=choice.state;kind,cid,arg=action
    if cid in state.deck.cards and state.deck.cards[cid].subtype=='支援者卡':
        count=particle.state.supporter_usage_count+1
        state.training['supporter_usage_count']=count;state.training['supporter_used']=count>=state.supporter_usage_limit
    if kind=='use_ability' and ability_key(state.deck.cards[cid])=='moon_cycle':state.training.setdefault('abilities_used',{})['moon_cycle']=True
    return Particle(state,particle.trial,particle.weight,particle.sample_id)

class PathSession:
    @classmethod
    def from_analysis(cls,artifact,collector,targets,cap,context):
        session=object.__new__(cls);report=artifact.probability_report
        session.original=deepcopy(artifact.initial_state.to_dict());session.targets=deepcopy(targets)
        session.mode=report['mode'];session.context=deepcopy(context);session.seed=report['seed'];session.cap=cap
        session.opponent=report['opponent_scenario'];session.prize_allowance=report['prize_draws']
        session.nodes={};session.cache=AnalysisCache();session.sequence=0;session.rng=random.Random(session.seed)
        session.analysis_id=artifact.analysis_id;session.shared_graph=collector.graph
        session.input_snapshot=artifact.input_snapshot
        session.horizon=AnalysisHorizon.for_targets(targets,report.get('analysis_horizon'))
        session.sample_worlds=collector.worlds;session.processed_states=0;session.max_node_states=0
        session.shared_policy=int(report['recommended_strategy'].split('_')[-1])
        particles=[Particle(s,Trial(s,targets),Fraction(1,len(collector.worlds)),i) for i,s in enumerate(collector.worlds)]
        node=session._add(None,PathNodeType.DECISION,'原分析起點（共用統計樣本）',particles,exact=False)
        node.graph_cursor=[collector.graph.roots[session.shared_policy]]
        node.analysis=collector.graph.rates(node.graph_cursor,session.shared_policy)
        best=next(r for r in report['strategies'] if r['id']==report['recommended_strategy'])
        node.analysis.update(selected=report['goal_probability'],confidence=best['confidence'],limitations=best['limitations'],analysis_horizon=session.horizon.value,analyzed_deadlines=list(session.horizon.deadlines))
        return session

    def fork(self):
        # Completed states/graphs are immutable. Branch operations clone before
        # changing cards; share that large history, copy only mutable node headers.
        from copy import copy
        result=copy(self);result.nodes={}
        for key,node in self.nodes.items():
            new=copy(node);new.children_ids=list(node.children_ids);result.nodes[key]=new
        result.cache=self.cache.fork() if isinstance(self.cache,AnalysisCache) else AnalysisCache(self.cache);result.rng=random.Random();result.rng.setstate(self.rng.getstate())
        return result

    def _shared(self,parent,node,kind,value,observation=False):
        graph=getattr(self,'shared_graph',None)
        if not graph or not parent.graph_cursor:return self._reuse_optimized(node)
        node.graph_cursor=graph.advance(parent.graph_cursor,kind,value,observation)
        if node.graph_cursor:
            if observation:
                node.branch_probability=Fraction(graph.count(node.graph_cursor),graph.count(parent.graph_cursor))
                node.cumulative_probability=parent.cumulative_probability*node.branch_probability
            node.analysis=graph.rates(node.graph_cursor,self.shared_policy)
            node.analysis.update(analysis_horizon=self.horizon.value,analyzed_deadlines=list(self.horizon.deadlines))
        return node

    def _reuse_optimized(self,node):
        from .resource_ledger import CONSUMPTION_VERSION
        key=('optimized_path',self.fingerprint(node),False,CONSUMPTION_VERSION)
        if key in self.cache:node.analysis=deepcopy(self.cache[key])
        return node

    def __init__(self,state,targets,mode='AND',context=None,seed=20261203,particle_limit=256,opponent='none',known_top=(),known_bottom=(),prize_allowance=0,cancel=None):
        from .deck_knowledge import analysis_state
        state=analysis_state(state).clone();state.validate();validate_targets(state,targets,mode)
        if (state.training or {}).get('pending_search'):raise ValueError('請先完成實際牌局待處理的檢索。')
        if not 1<=particle_limit<=100000:raise ValueError('單節點卡況上限須為1至100000。')
        if opponent not in {'none','supporter_locked_next'}:raise ValueError('未知對手條件。')
        self.original=state.to_dict();self.targets=deepcopy(targets);self.mode=mode;self.context=deepcopy(context)
        self.seed=seed;self.cap=particle_limit;self.opponent=opponent;self.nodes={};self.cache=AnalysisCache();self.sequence=0
        self.horizon=AnalysisHorizon.for_targets(targets);self.processed_states=0;self.max_node_states=0
        if type(prize_allowance) is not int or not 0<=prize_allowance<=6:raise ValueError('假設可取獎張數須為0至6。')
        self.prize_allowance=prize_allowance
        work('建立未知牌庫與獎賞可能牌況')
        if (state.training or {}).get('turn',1)<1:raise ValueError('請先完成準備並開始自己的回合，再建立互動式路徑。')
        known_top=known_top or state.rule_context.get('known_deck_top',())
        known_bottom=known_bottom or state.rule_context.get('known_deck_bottom',())
        self.rng=random.Random(seed);particles,exact=_initial_belief(state,targets,context,self.rng,self.cap,cancel)
        if known_top or known_bottom:
            kept=[]
            for p in particles:
                counts=Counter(p.state.training['deck_order']);mass=Fraction(1);total=sum(counts.values())
                for cid in list(known_top)+list(known_bottom):
                    if counts[cid]<=0:mass=Fraction();break
                    mass*=Fraction(counts[cid],total);counts[cid]-=1;total-=1
                if mass:
                    p.weight*=mass;reorder(p.state,list(known_top),self.rng)
                    self._set_order(p.state,known_top,known_bottom);kept.append(p)
            particles=_normalise(kept)
        node=self._add(None,PathNodeType.DECISION,'初始假設狀態',particles,exact=exact)
        self.current_id=node.node_id

    @property
    def current(self):return self.nodes[self.current_id]

    def _add(self,parent,kind,text,particles,probability=None,operation=None,random_kind='',draw_count=0,outcome=None,exact=None):
        from .node_distribution import bounded
        particles,info=bounded(particles,self.cap,self.rng,self._particle_key)
        self.processed_states=getattr(self,'processed_states',0)+info['input_count']
        self.max_node_states=max(getattr(self,'max_node_states',0),len(particles))
        info['inherited_approximation']=bool(parent and not parent.exact)
        is_exact=(parent.exact if exact is None and parent else bool(exact)) and not info['resampled'] and not info['inherited_approximation']
        self.sequence+=1;node_id=str(self.sequence)
        cumulative=parent.cumulative_probability if parent else Fraction(1)
        if probability is not None:cumulative*=probability
        node=PathNode(node_id,parent.node_id if parent else None,kind,text,_normalise(particles),probability,cumulative,
            operation,random_kind,draw_count,outcome=outcome or {},exact=is_exact,distribution_info=info)
        self.nodes[node_id]=node
        if parent:parent.children_ids.append(node_id)
        self.current_id=node_id;return node

    @staticmethod
    def _particle_key(p):
        from .canonical_state import state_key
        return state_key(p)

    def _node_particles(self,node=None):
        node=node or self.current
        if not getattr(self,'sample_worlds',None) or not node.graph_cursor:
            yield from node.particles;return
        # Original MC inputs are an immutable trial ledger, not live per-node
        # distributions. Replay lazily instead of retaining unbounded worlds in
        # each node. Only node.particles consumes the node's own allowance.
        chain=[];cursor=node
        while cursor.parent_id:chain.append(cursor);cursor=self.nodes[cursor.parent_id]
        chain.reverse();ids=self.shared_graph.ids(node.graph_cursor)
        for index in ids:
            state=self.sample_worlds[index];p=Particle(state,Trial(state,self.targets),Fraction(1,len(ids)),index);deferred=None
            for step in chain:
                if step.effect_stage:continue
                if step.operation and step.random_kind in {'draw','peek','prize'}:deferred=step.operation;continue
                if 'constraints' in step.outcome:
                    if deferred:p=_operate(p,deferred,self.opponent);deferred=None
                elif step.operation:p=_operate(p,step.operation,self.opponent)
                if 'observed' in step.outcome:
                    pending=p.state.training.get('pending_search');key=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
                    if not isinstance(pending,dict) or pending.get('zone','deck')=='deck':
                        from .deck_knowledge import observe_deck
                        p.state=p.state.clone();observe_deck(p.state)
            if deferred and node.pending_input_id:
                def probe(state,count,kind):raise PendingRandom(state,count,kind)
                try:
                    with resolving(probe):_operate(p,deferred,self.opponent)
                except PendingRandom as choice:p=_paid_preview(choice,p,deferred)
            yield p

    def _operation_particles(self,node):
        return self._node_particles(self.nodes[node.pending_input_id]) if node.pending_input_id else self._node_particles(node)

    def go(self,node_id):
        if node_id not in self.nodes:raise ValueError('找不到歷史節點。')
        self.current_id=node_id;return self.current

    def reset(self):return self.go('1')

    def _bound(self,particles):
        from .node_distribution import bounded
        rows,info=bounded(particles,self.cap,self.rng,self._particle_key)
        return rows,not info['resampled']

    def state_summary(self,node=None):
        node=node or self.current
        cache_key=('state_summary',node.node_id)
        if cache_key in self.cache:return self.cache[cache_key]
        particles=list(self._node_particles(node))
        common={}
        for cid in self.targets[0].ids|frozenset(node.particles[0].state.deck.cards):
            q=min(p.state.zones['hand'].get(cid,0) for p in particles)
            if q:common[cid]=q
        sizes={sum(p.state.zones['hand'].values()) for p in particles}
        result=dict(known_hand=common,hand_sizes=sorted(sizes),unknown_hand=max(sizes)-sum(common.values()),
            deck_sizes=sorted({p.state.deck_size() for p in particles}),
            supporter_available=all(RuleEngine.supporter_status(p.state)[0] is True for p in particles),
            turn=node.particles[0].state.training['turn'],exact=node.exact,
            prizes={cid:float(sum((p.weight*p.state.training['prizes'].count(cid) for p in particles),Fraction())) for cid in node.particles[0].state.deck.cards})
        from .current_turn_effects import energy_provision,context
        result['provided_energy']={slot:energy_provision(particles[0].state,slot) for slot in field_slots(particles[0].state)}
        result['damage_by_slot']=context(particles[0].state).get('damage_by_slot',{})
        self.cache[cache_key]=result;return result

    def legal_actions(self):
        from .staged_effects import group_actions
        return group_actions(self._concrete_actions())

    def _concrete_actions(self):
        node=self.current
        cache_key=('concrete_actions',node.node_id)
        if cache_key in self.cache:return self.cache[cache_key]
        if node.node_type in {PathNodeType.CHANCE,PathNodeType.SELECTION,PathNodeType.TERMINAL,PathNodeType.COST_SELECTION,PathNodeType.TARGET_SELECTION}:return []
        sets=[];all_actions={};seen=set()
        for p in self._node_particles(node):
            state=p.state;found={}
            visible=signature(self._public_state(state))
            if visible in seen:continue
            seen.add(visible)
            if state.training.get('game_over'):sets.append(set());continue
            if not state.training.get('_path_ended'):
                from .current_turn_effects import bonus_actions
                for action in bonus_actions(state):found[signature(action)]=action
                for cid in sorted(state.deck.cards):
                    for goal in ('successfully_played','activate_ability','resolve_effect'):
                        for action in RuleEngine.legal_actions(state,cid,goal):found[signature(action)]=action
                if state.training.get('_path_prizes_taken',0)<self.prize_allowance:
                    if state.unknown_prizes:found[signature(('prize','',{}))]=('prize','',{})
                    for cid,q in state.zones['prize'].items():
                        if q:found[signature(('known_prize',cid,{}))]=('known_prize',cid,{})
            if state.training['turn']==p.trial.initial_turn:
                if self.horizon is AnalysisHorizon.NEXT_TURN_END:found[signature(('next_turn','',{}))]=('next_turn','',{})
                elif self.horizon is AnalysisHorizon.NEXT_TURN_START:found[signature(('next_turn_start','',{}))]=('next_turn_start','',{})
            if not state.training.get('_path_ended'):found[signature(('end_turn','',{}))]=('end_turn','',{})
            sets.append(set(found));all_actions.update(found)
        common=set.intersection(*sets) if sets else set()
        result=[all_actions[key] for key in sorted(common)];self.cache[cache_key]=result;return result

    def action_text(self,action):
        kind,cid,arg=action;cards=self.current.particles[0].state.deck.cards
        if kind=='next_turn':return '結束本回合，進入下回合並自然抽1張'
        if kind=='next_turn_start':return '結束本回合，抵達下回合開始（尚未抽牌，本次分析結束）'
        if kind=='end_turn':return '結束本回合'+('（本次分析結束）' if self.horizon is AnalysisHorizon.CURRENT_TURN_END else '（暫不進入下回合）')
        if kind=='prize':return '假設已可取獎：取得1張未知獎賞（不預測攻擊或昏厥）'
        if kind=='known_prize':return '假設已可取獎：選擇已公開獎賞「'+cards[cid].name+'」'
        if kind=='briar_bonus':return '依指定太晶擊倒情境，取得白蕾雅額外1張'+('已公開獎賞「'+cards[arg['known_prize']].name+'」' if arg.get('known_prize') else '未知獎賞')+'並結束本回合'
        names={'use_card':'使用','use_ability':'發動特性','play_card':'放置／附加','attach_tool':'附加道具','nest_ball':'使用並直接進場','rare_candy':'使用並進化','use_stadium':'使用競技場效果'}
        label=names.get(kind,'選擇')+'「'+cards[cid].name+'」'
        if kind=='use_ability':
            from .rule_engine import ABILITY_NAMES
            from .shared_effects import binding
            key=ability_key(cards[cid]);name=binding(cards[cid])['ability_name'] if key=='shared_draw' else ABILITY_NAMES.get(key,'指定特性')
            label+='的「'+name+'」'+('（使用喵喵 ex）' if key=='meow_catch' else '')
        from .models import BOARD_SLOTS
        slot=arg if isinstance(arg,str) else arg.get('slot','')
        if slot:label+=' → '+BOARD_SLOTS.get(slot,slot)
        if isinstance(arg,dict):
            cost=arg.get('discard',{})
            if cost:label+='；棄 '+ '、'.join(cards[k].name+f' ×{q}' for k,q in cost.items())
            attached=arg.get('attachment_cost',{})
            if attached:label+='；附加 '+ '、'.join(cards[k].name+f' ×{q}' for k,q in attached.items())
            for key in ('energy','evolution','target'):
                selected=arg.get(key)
                if selected in cards:
                    from .training import effect_key
                    label+='；'+('從棄牌區回收 ' if kind=='use_card' and effect_key(cards[cid])=='stretcher' and key=='target' else '')+cards[selected].name
        return label

    def act(self,action):
        if signature(action) not in {signature(a) for a in self.legal_actions()+self._concrete_actions()}:raise ValueError('此行動不在目前已確認資訊的合法清單；請先確認必要的手牌身分。')
        if isinstance(action[2],dict) and action[2].get('_staged'):
            from .staged_effects import next_stage
            choices=[a for a in self._concrete_actions() if a[:2]==action[:2]]
            return self._stage(next_stage(choices),self.current)
        return self._execute(action)

    def _stage(self,stage,parent):
        cid=stage['actions'][0][1];name=parent.particles[0].state.deck.cards[cid].name
        node=self._add(parent,PathNodeType.COST_SELECTION if stage['kind']=='cost' else PathNodeType.TARGET_SELECTION,
            name+'｜'+stage['title'],parent.particles)
        node.effect_stage=stage;node.graph_cursor=parent.graph_cursor
        return node

    def cost_options(self):
        from .staged_effects import cost_options
        if self.current.node_type!=PathNodeType.COST_SELECTION:return {},0
        key=('cost_options',self.current_id)
        if key in self.cache:return self.cache[key]
        options=None
        for p in self._node_particles():
            row=cost_options(self.current.effect_stage,p.state)
            options=row if options is None else {k:min(q,row.get(k,0)) for k,q in options.items() if row.get(k,0)}
        self.cache[key]=(options or {},self.current.effect_stage['required']);return self.cache[key]

    def choose_cost(self,counts):
        from .staged_effects import choose_cost
        if self.current.node_type!=PathNodeType.COST_SELECTION:raise ValueError('目前不是代價選擇節點。')
        options,_=self.cost_options()
        if any(q>options.get(k,0) for k,q in counts.items()):raise ValueError('代價超出目前可確認的手牌數量。')
        choices=choose_cost(self.current.effect_stage,counts)
        if not choices:raise ValueError('此代價組合不合法。')
        return self._continue_stage(choices)

    def stage_options(self):
        stage=self.current.effect_stage
        if self.current.node_type!=PathNodeType.TARGET_SELECTION:return []
        if stage['field']=='slot':return sorted({a[2]['slot'] for a in stage['actions']})
        return stage['actions']

    def choose_target(self,selected):
        if signature(selected) not in {signature(a) for a in self.stage_options()}:raise ValueError('效果目標不合法。')
        stage=self.current.effect_stage
        if stage['field']=='slot':return self._continue_stage([a for a in stage['actions'] if a[2]['slot']==selected])
        return self._execute(tuple(selected))

    def _continue_stage(self,choices):
        from .staged_effects import next_stage
        parent=self.current;done=parent.effect_stage.get('completed',[])+[parent.effect_stage['field']]
        if len(choices)==1:
            # An ability source choice may still require the cost confirmation.
            stage=next_stage(choices,done)
            if stage['kind']!='cost':return self._execute(choices[0])
        else:stage=next_stage(choices,done)
        stage['completed']=done;return self._stage(stage,parent)

    def _execute(self,action):
        parent=self.current;results=[];pending=[]
        def probe(state,n,kind):raise PendingRandom(state,n,kind)
        for p in self._node_particles(parent):
            try:
                with resolving(probe):results.append(_operate(p,action,self.opponent))
            except PendingRandom as choice:pending.append((choice,p))
        if pending:
            if results or len({(choice.count,choice.kind) for choice,_ in pending})!=1:raise ValueError('此行動的抽牌張數仍依未確認資訊而不同，請先確認手牌。')
            node=self._add(parent,PathNodeType.CHANCE,self.action_text(action)+'；代價已支付，請指定隨機結果',[_paid_preview(choice,p,action) for choice,p in pending],
                operation=action,random_kind=pending[0][0].kind,draw_count=pending[0][0].count)
            node.pending_input_id=parent.node_id
            return self._shared(parent,node,'action',action)
        is_search=any(p.state.training.get('pending_search') for p in results)
        terminal=action[0]=='next_turn_start' or (action[0] in {'end_turn','briar_bonus'} and (self.horizon is AnalysisHorizon.CURRENT_TURN_END or results[0].state.training['turn']>results[0].trial.initial_turn))
        node=self._add(parent,PathNodeType.CHANCE if is_search else (PathNodeType.TERMINAL if terminal else PathNodeType.TURN if action[0] in {'end_turn','briar_bonus'} else PathNodeType.DECISION),
            self.action_text(action),results,operation=action,random_kind='inspection' if is_search else '')
        return self._shared(parent,node,'action',action)

    def _prepared(self,p,node):
        def probe(state,n,kind):raise PendingRandom(state,n,kind)
        try:
            with resolving(probe):_operate(p,node.operation,self.opponent)
        except PendingRandom as choice:
            choice.state=_paid_preview(choice,p,node.operation).state
            return choice
        raise ValueError('目前不是待選擇的抽牌節點。')

    def draw_options(self,full=False):
        node=self.current
        if node.random_kind not in {'draw','peek','prize'}:return {}
        state=self._prepared(next(iter(self._operation_particles(node))),node).state;roles=RelevantCardAnalyzer().analyze(state,self.targets,self.mode);maximum=Counter()
        for counts,order,_ in self._random_belief():
            for cid,q in counts.items():
                for amount in range(min(q,node.draw_count),maximum[cid],-1):
                    if known_draw(counts,node.draw_count,{cid:amount},order.get('top',()),order.get('bottom',()))[0]:maximum[cid]=amount;break
        if not node.exact:
            from .path_posterior import possible
            for cid,q in state.pool().items():
                if not (full or cid in roles):continue
                for amount in range(min(q,node.draw_count),maximum[cid],-1):
                    if possible(state,node,{cid:amount}):maximum[cid]=amount;break
        return {cid:dict(name=state.deck.cards[cid].name,maximum=q,roles=roles.get(cid,['未指定身分，仍保留其代價與後續影響']))
            for cid,q in maximum.items() if q>0 and (full or cid in roles)}

    def outcome_probability(self,specified):
        node=self.current;total=Fraction()
        graph=getattr(self,'shared_graph',None)
        if graph and node.graph_cursor and graph.advance(node.graph_cursor,'random',[node.random_kind,{}],True):
            cursor=graph.advance(node.graph_cursor,'random',[node.random_kind,specified],True)
            return Fraction(graph.count(cursor),graph.count(node.graph_cursor)) if cursor else Fraction()
        return self._conditional_probability(specified)

    def draw_card_probability(self,cid):
        """Chance of at least one copy, conditional only on the current node."""
        if self.current.random_kind not in {'draw','peek','prize'}:
            raise ValueError('目前沒有待確認的抽牌或查看結果。')
        cards=self.original['deck']['cards']
        known=cid in cards if isinstance(cards,dict) else any(card['card_id']==cid for card in cards)
        if not known:
            raise ValueError('請選擇牌組中的卡牌。')
        return Fraction(1)-self.outcome_probability({cid:0})

    def _conditional_probability(self,specified):
        node=self.current;total=Fraction()
        for counts,order,weight in self._random_belief():
            mass,_,_=known_draw(counts,node.draw_count,specified,order.get('top',()),order.get('bottom',()))
            total+=weight*mass
        return total

    def combination_possible(self,specified):
        if any(known_draw(c,self.current.draw_count,specified,o.get('top',()),o.get('bottom',()))[0] for c,o,_ in self._random_belief()):return True
        if self.current.exact:return False
        from .path_posterior import possible
        return any(possible(self._prepared(p,self.current).state,self.current,specified) for p in self._operation_particles(self.current))

    def quantity_limit(self,cid,selected,maximum):
        # Zero rows stay free while editing; confirmation still treats all
        # displayed zero counts as exact observed zeros.
        rest={k:q for k,q in selected.items() if k!=cid and q>0}
        for q in range(min(maximum,self.current.draw_count-sum(rest.values())),-1,-1):
            if self.combination_possible({**rest,cid:q}):return q
        return 0

    def _random_belief(self):
        node=self.current;key=('random_belief',node.node_id)
        if key not in self.cache:
            groups={}
            for p in self._operation_particles(node):
                prepared=self._prepared(p,node).state;counts=Counter(prepared.training['prizes'] if node.random_kind=='prize' else prepared.training['deck_order']);order={} if node.random_kind=='prize' else prepared.training.get('_path_order',{})
                identity=signature((dict(counts),order))
                if identity not in groups:groups[identity]=[counts,order,Fraction()]
                groups[identity][2]+=p.weight
            self.cache[key]=list(groups.values())
        return self.cache[key]

    def _set_order(self,state,top,bottom):
        # Bottom positions are held apart when randomising the unobserved middle.
        p=ensure(state);pairs=list(zip(state.training['deck_order'],p['deck']));front=[];back=[]
        for cid,target in [(k,front) for k in top]+[(k,back) for k in bottom]:
            i=next((i for i,(k,_) in enumerate(pairs) if k==cid),None)
            if i is None:raise ValueError('已知頂端／底端與牌庫內容矛盾。')
            target.append(pairs.pop(i))
        self.rng.shuffle(pairs);pairs=front+pairs+back
        state.training['deck_order']=[k for k,_ in pairs];p['deck']=[token for _,token in pairs]
        state.training['_path_order']={'top':list(top),'bottom':list(bottom)}

    def draw(self,specified,complete=False):
        node=self.current
        if node.random_kind not in {'draw','peek','prize'}:raise ValueError('目前沒有待選擇的隨機抽牌。')
        if any(cid not in node.particles[0].state.deck.cards or type(q) is not int or q<0 for cid,q in specified.items()):raise ValueError('抽牌卡名或張數不合法。')
        if sum(specified.values())>node.draw_count or (complete and sum(specified.values())!=node.draw_count):raise ValueError('指定張數須符合本次抽牌總數。')
        specified=dict(specified)
        if complete:
            specified.update({cid:specified.get(cid,0) for cid in node.particles[0].state.deck.cards})
        graph=getattr(self,'shared_graph',None)
        cursor=graph.advance(node.graph_cursor,'random',[node.random_kind,specified],True) if graph and node.graph_cursor else None
        if cursor:
            ids=graph.ids(cursor);results=[]
            for p in self._operation_particles(node):
                if p.sample_id in ids:results.append(_operate(p,node.operation,self.opponent))
            if results:
                mass=Fraction(graph.count(cursor),graph.count(node.graph_cursor));search=any(p.state.training.get('pending_search') for p in results)
                unknown=node.draw_count-sum(specified.values())
                names=node.particles[0].state.deck.cards
                label='、'.join(names[k].name+f' ×{q}' for k,q in specified.items() if q) or '全部為其他卡牌'
                child=self._add(node,PathNodeType.CHANCE if search else PathNodeType.DECISION,label,results,mass,random_kind='inspection' if search else '',
                    outcome=DrawOutcome({k:q for k,q in specified.items() if q},unknown,node.draw_count,float(mass),specified).__dict__,exact=False)
                return self._shared(node,child,'random',[node.random_kind,specified],True)
        probability=self._conditional_probability(specified)
        recovery=None;recovered=None
        if not probability:
            if node.exact:raise ValueError('此組合不可能發生。')
            from .path_posterior import replenish
            work('從原始條件分布補充未涵蓋的觀察結果')
            recovered,recovery=replenish(self,node,specified)
            probability=recovery.get('probability',Fraction())
            if not probability:raise ValueError('已從原始條件分布嘗試補算，但尚未取得足夠相容卡況。此分支分析未完成，不表示機率為零；保留目前節點。')
        results=[];exact=node.exact
        for p in (recovered if recovered is not None else self._operation_particles(node)):
            prepared=self._prepared(p,node).state;counts=Counter(prepared.training['prizes'] if node.random_kind=='prize' else prepared.training['deck_order']);order={} if node.random_kind=='prize' else prepared.training.get('_path_order',{})
            top=order.get('top',[]);bottom=order.get('bottom',[])
            mass,fixed,random_n=known_draw(counts,node.draw_count,specified,top,bottom)
            if not mass:continue
            pool=counts.copy();pool.subtract(top);pool.subtract(bottom);pool=+pool
            wanted={k:q-fixed[k] for k,q in specified.items()}
            try:outcomes=conditional_draws(pool,random_n,wanted,limit=max(32,self.cap//max(1,len(node.particles))))
            except OverflowError:
                exact=False;outcomes=[]
                other=[k for k,q in pool.items() if k not in wanted for _ in range(q)]
                for _ in range(16):
                    remaining=self.rng.sample(other,random_n-sum(wanted.values()))
                    full=Counter({k:q for k,q in wanted.items() if q});full.update(remaining)
                    outcomes.append((dict(full),Fraction(1,16)))
            for picked,conditional in outcomes:
                cards=list((Counter(picked)+fixed).elements());self.rng.shuffle(cards)
                # Respect ordered observations; only the unobserved part is shuffled.
                if top or bottom:
                    prefix=top[:node.draw_count];suffix=bottom[:max(0,node.draw_count-len(top)-sum(pool.values()))]
                    remaining=Counter(cards);remaining.subtract(prefix);remaining.subtract(suffix)
                    mid=list((+remaining).elements());self.rng.shuffle(mid);cards=prefix+mid+suffix
                def force(state,n,kind,cards=cards):
                    if n!=node.draw_count:raise ValueError('抽牌張數發生變更。')
                    if kind=='prize':
                        gp=ensure(state);pairs=list(zip(state.training['prizes'],gp['prizes']));chosen=[]
                        for cid in cards:
                            i=next(i for i,(k,_) in enumerate(pairs) if k==cid);chosen.append(pairs.pop(i))
                        self.rng.shuffle(pairs);pairs=chosen+pairs;state.training['prizes']=[k for k,_ in pairs];gp['prizes']=[t for _,t in pairs];return
                    reorder(state,cards,self.rng)
                    previous=state.training.get('_path_order',{})
                    if kind=='draw':
                        new_top=previous.get('top',[])[n:];bottom_used=max(0,n-(len(state.training['deck_order'])-len(previous.get('bottom',[]))))
                        state.training['_path_order']={'top':new_top,'bottom':previous.get('bottom',[])[bottom_used:]}
                        if new_top or previous.get('bottom'):
                            # Reorder the still-unobserved suffix after the imminent draw.
                            gp=ensure(state);head=state.training['deck_order'][:n];tail=state.training['deck_order'][n:]
                            head_tokens=gp['deck'][:n];tail_tokens=gp['deck'][n:]
                            front=[];back=[]
                            for cid in new_top:
                                idx=tail.index(cid);front.append((tail.pop(idx),tail_tokens.pop(idx)))
                            for cid in previous['bottom'][bottom_used:]:
                                idx=tail.index(cid);back.append((tail.pop(idx),tail_tokens.pop(idx)))
                            state.training['deck_order']=head+[k for k,_ in front]+tail+[k for k,_ in back]
                            gp['deck']=head_tokens+[t for _,t in front]+tail_tokens+[t for _,t in back]
                with resolving(force):new=_operate(p,node.operation,self.opponent)
                new.weight=p.weight*mass*conditional/probability;results.append(new)
        # _add performs the independent merge/compression for this node.
        search=any(p.state.training.get('pending_search') for p in results)
        label='查看上方' if node.random_kind=='peek' else '取得獎賞：' if node.random_kind=='prize' else '抽到'
        names=node.particles[0].state.deck.cards
        label+='、'.join(names[k].name+f' ×{q}' for k,q in specified.items() if q) or '未指定重要卡牌'
        unknown=node.draw_count-sum(specified.values())
        if unknown:label+=f'；其餘 {unknown} 張保持未知'
        ended=all(p.state.training.get('_path_ended') for p in results)
        terminal=ended and (self.horizon is AnalysisHorizon.CURRENT_TURN_END or results[0].state.training['turn']>results[0].trial.initial_turn)
        child=self._add(node,PathNodeType.CHANCE if search else PathNodeType.TERMINAL if terminal else PathNodeType.TURN if ended else PathNodeType.DECISION,label,results,probability,
            random_kind='inspection' if search else '',outcome=DrawOutcome({k:q for k,q in specified.items() if q},unknown,node.draw_count,float(probability),specified).__dict__,exact=exact)
        if recovery:child.distribution_info['posterior_recovery']={k:float(v) if isinstance(v,Fraction) else v for k,v in recovery.items()}
        return self._reuse_optimized(child)

    def observations(self):
        node=self.current
        if node.random_kind!='inspection':return []
        cache_key=('observations',node.node_id)
        if cache_key in self.cache:return self.cache[cache_key]
        groups={}
        for p in self._node_particles(node):
            pending=p.state.training['pending_search'];key=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
            counts=(pending['visible_top'] if isinstance(pending,dict) and pending.get('zone')=='deck_top' else (p.state.zones['discard'] if isinstance(pending,dict) and pending.get('zone')=='discard' else Counter(p.state.training['deck_order'])))
            key=signature({k:q for k,q in counts.items() if q});groups.setdefault(key,[]).append(p)
        result=sorted([dict(key=key,counts=json.loads(key),probability=sum((p.weight for p in rows),Fraction())) for key,rows in groups.items()],key=lambda r:r['probability'],reverse=True)
        self.cache[cache_key]=result;return result

    def observe(self,key):
        parent=self.current;entry=next((r for r in self.observations() if r['key']==key),None)
        if entry is None:raise ValueError('觀察結果不在目前合法分支中。')
        rows=[]
        for p in self._node_particles(parent):
            pending=p.state.training['pending_search'];kind=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
            counts=pending['visible_top'] if isinstance(pending,dict) and pending.get('zone')=='deck_top' else (p.state.zones['discard'] if isinstance(pending,dict) and pending.get('zone')=='discard' else Counter(p.state.training['deck_order']))
            if {k:q for k,q in counts.items() if q}==entry['counts']:
                copy=deepcopy(p)
                if not isinstance(pending,dict) or pending.get('zone','deck')=='deck':
                    from .deck_knowledge import observe_deck
                    observe_deck(copy.state)
                rows.append(copy)
        node=self._add(parent,PathNodeType.SELECTION,'已查看合法選擇範圍，請選擇要取得的卡',rows,entry['probability'],outcome={'observed':entry['counts']})
        return self._shared(parent,node,'inspection',entry['counts'],True)

    def selections(self):
        if self.current.node_type!=PathNodeType.SELECTION:return {},0
        state=self.current.particles[0].state;pending=state.training['pending_search']
        key=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
        if key=='nest_ball':choices={cid:q for cid,q in Counter(state.training['deck_order']).items() if state.deck.cards[cid].kind=='basic_pokemon'}
        else:choices=eligible_targets(state,key)
        return choices,pending.get('count',1) if isinstance(pending,dict) else 1

    def select(self,picks):
        choices,maximum=self.selections()
        if not self.current.node_type==PathNodeType.SELECTION:raise ValueError('目前不是卡牌選擇節點。')
        if len(picks)>maximum or any(q>choices.get(cid,0) for cid,q in Counter(picks).items()):raise ValueError('檢索／回收選擇不合法。')
        parent=self.current;action=('finish_search','',list(picks));rows=[_operate(p,action,self.opponent) for p in self._node_particles(parent)]
        cards=rows[0].state.deck.cards;text='取得 '+('、'.join(cards[k].name for k in picks) if picks else '零張（結束檢索）')
        node=self._add(parent,PathNodeType.DECISION,text,rows,operation=action)
        return self._shared(parent,node,'selection',list(picks))

    def relevant(self):return RelevantCardAnalyzer().analyze(self.current.particles[0].state,self.targets,self.mode)

    def refine_hand(self,counts):
        parent=self.current
        if parent.node_type in {PathNodeType.CHANCE,PathNodeType.SELECTION,PathNodeType.COST_SELECTION,PathNodeType.TARGET_SELECTION}:raise ValueError('請先完成目前待處理的選擇。')
        if any(type(q) is not int or q<0 for q in counts.values()):raise ValueError('手牌張數不合法。')
        desired={k:q for k,q in counts.items() if q};rows=[deepcopy(p) for p in self._node_particles(parent) if {k:q for k,q in p.state.zones['hand'].items() if q}==desired]
        mass=sum((p.weight for p in rows),Fraction())
        if not mass:raise ValueError('指定手牌不符合目前分支。' if parent.exact else '此手牌不在目前近似牌況樣本內；請提高上限，或從抽牌節點以完整模式重新指定。')
        return self._add(parent,PathNodeType.DECISION,'確認剩餘手牌身分',rows,mass,outcome={'confirmed_hand':desired})

    def fingerprint(self,node=None):
        node=node or self.current
        distributions=defaultdict(Fraction)
        for p in node.particles:distributions[self._particle_key(p)]+=p.weight
        inputs=None
        if node.pending_input_id:
            inputs=sorted((self._particle_key(p),str(p.weight)) for p in self.nodes[node.pending_input_id].particles)
        payload=dict(version=APP_VERSION,seed=self.seed,horizon=self.horizon.value,cap=self.cap,stage=node.effect_stage,inputs=inputs,mode=self.mode,opponent=self.opponent,operation=node.operation,random_kind=node.random_kind,draw_count=node.draw_count,targets=[t.to_dict() for t in self.targets],
            beliefs=sorted((key,str(weight)) for key,weight in distributions.items()))
        return hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

    @calculation
    def evaluate(self,samples=100,cancel=None,node_id=None,time_limit=60):
        if time_limit is not None and time_limit<=0:raise TimeoutError('分支分析時間預算已用盡；未發布未完成機率。')
        from .strategy_search import Search,path_rates
        node=self.nodes[node_id or self.current_id]
        if node.effect_stage:
            node.analysis={**{h:None for h in (*DEADLINES,'selected')},'analyzed_deadlines':list(self.horizon.deadlines),'note':'請先完成公開的代價／效果目標選擇。'}
            return node.analysis
        if node.analysis and node.analysis.get('source') in {'shared_trials','strategy_search'}:return node.analysis
        from .resource_ledger import CONSUMPTION_VERSION
        optimized=('optimized_path',self.fingerprint(node),False,CONSUMPTION_VERSION)
        if optimized in self.cache:node.analysis=deepcopy(self.cache[optimized]);return node.analysis
        settings=getattr(self,'search_settings',{})
        key=('strategy-search-1',self.fingerprint(node),samples,tuple(sorted(settings.items())))
        if key in self.cache:node.analysis=deepcopy(self.cache[key]);return node.analysis
        work('補算目前條件節點，不重跑初始分析')
        session=self.fork();session.go(node.node_id)
        engine=Search(False,max_nodes=settings.get('search_node_limit',96),max_depth=settings.get('search_depth',6),
            chance_limit=min(self.cap,samples,32),time_limit=min(time_limit or 4,settings.get('search_time_limit',4)),cancel=cancel)
        value=engine.walk(session);result=path_rates(value,session)
        result.update(samples=samples,resources={'cards_consumed':float(value.cost)},limitations=sorted(engine.reasons))
        if cancel and cancel():raise InterruptedError('分支分析已取消。')
        self.cache[key]=deepcopy(result);node.analysis=result;return result

    def branch_catalog(self,limit=20,full=False,cancel=None):
        node=self.current;options=self.draw_options();ids=sorted(options)
        # Categories are disjoint card IDs; all remaining identities are marginalised.
        maxima={cid:options[cid]['maximum'] for cid in ids};maxima['__other__']=node.draw_count
        rows=[];tested=0;complete=True
        for combination in allocations(maxima,node.draw_count):
            if cancel and cancel():raise InterruptedError('分支列舉已取消。')
            tested+=1
            work('列舉互斥抽牌結果',nodes=tested)
            if tested>20000:complete=False;break
            specified={cid:combination.get(cid,0) for cid in ids}
            mass=self.outcome_probability(specified)
            if mass:rows.append(dict(specified=specified,other=combination.get('__other__',0),probability=mass))
        rows.sort(key=lambda r:r['probability'],reverse=True)
        visible=rows if full else rows[:limit]
        return dict(rows=visible,coverage=sum((r['probability'] for r in visible),Fraction()),complete=complete and (full or len(rows)<=limit),enumerated_count=len(rows))

    def can_apply(self):
        node=self.current
        if node.node_type in {PathNodeType.CHANCE,PathNodeType.SELECTION,PathNodeType.COST_SELECTION,PathNodeType.TARGET_SELECTION}:return False,'請先完成目前的隨機結果或卡牌選擇。'
        summary=self.state_summary()
        if summary['unknown_hand']:return False,'尚有未指定身分的手牌，不能套用至實際牌局。'
        public=[self._public_state(p.state) for p in self._node_particles(node)]
        if any(s!=public[0] for s in public[1:]):return False,'此假設仍包含不同的公開牌局狀態，請先確認必要資訊。'
        return True,''

    @staticmethod
    def _public_state(state):
        data=deepcopy(state.to_dict());t=data.get('training') or {}
        for key in ('deck_order','prizes','seed','rng_step','goal_progress','log','_path_order'):t.pop(key,None)
        return dict(zones=data['zones'],battlefield=data['battlefield'],training=t,known_deck_counts=data.get('known_deck_counts',{}),unknown_prizes=data['unknown_prizes'])

    def apply_state(self):
        ok,reason=self.can_apply()
        if not ok:raise ValueError(reason)
        # Discard all private hypothetical order/prizes; never make them real.
        state=self.current.particles[0].state.clone();context=RuleEngine.context(state)
        order=deepcopy(state.training.get('_path_order',{}))
        progress=deepcopy(ensure(state));progress.pop('deck',None);progress.pop('prizes',None)
        state.training=None;state.rule_context.update({k:v for k,v in context.items() if k in {'turn','first_player','supporter_usage_count','supporter_usage_limit','supporter_used','abilities_used','energy_attached','stadium_played','supporter_locked','own_knocked_out_last_turn'}})
        from .current_turn_effects import PUBLIC_KEYS
        state.rule_context.update({k:deepcopy(context[k]) for k in PUBLIC_KEYS if k in context})
        for key in ('entered_turn','evolved_turn','ability_source_tokens','bench_trigger'):
            if key in context:state.rule_context[key]=deepcopy(context[key])
        state.rule_context['public_goal_progress']=progress
        for key,part in (('known_deck_top','top'),('known_deck_bottom','bottom')):
            state.rule_context.pop(key,None)
            if order.get(part):state.rule_context[key]=order[part]
        state.validate();return state

    def to_dict(self):
        def trial_data(trial):return dict(initial_turn=trial.initial_turn,events=trial.tracker.to_dict(),action_index=trial.tracker.action_index,
            ended=sorted(trial.tracker._ended_turns),completed=sorted(trial.tracker._completed),usable={str(k):{str(i):sorted(tokens) for i,tokens in table.items()} for k,table in trial.usable.items()},
            snapshots=trial.snapshots,carry=trial.carry,resources=dict(trial.resources),limitations=sorted(trial.limitations))
        graph=getattr(self,'shared_graph',None)
        from .version import RULES_REVISION
        return dict(format='ptcg-path-1',version=APP_VERSION,rules_revision=RULES_REVISION,strategy_comparison=getattr(self,'strategy_comparison',None),search_settings=getattr(self,'search_settings',{}),input_snapshot=self.input_snapshot.to_dict() if getattr(self,'input_snapshot',None) else None,original=self.original,targets=[t.to_dict() for t in self.targets],mode=self.mode,
            analysis_horizon=self.horizon.value,processed_states=self.processed_states,max_node_states=self.max_node_states,
            sample_worlds=[s.to_dict() for s in getattr(self,'sample_worlds',[])],
            analysis_id=getattr(self,'analysis_id',None),shared_policy=getattr(self,'shared_policy',None),
            shared_graph=dict(nodes=graph.nodes,roots=graph.roots,limit=graph.limit,truncated=graph.truncated) if graph else None,
            context=self.context,seed=self.seed,rng_state=self.rng.getstate(),cap=self.cap,opponent=self.opponent,prize_allowance=self.prize_allowance,current_id=self.current_id,sequence=self.sequence,
            nodes=[dict(node_id=n.node_id,parent_id=n.parent_id,node_type=n.node_type.value,description=n.description,
                branch_probability=str(n.branch_probability) if n.branch_probability is not None else None,cumulative_probability=str(n.cumulative_probability),
                operation=n.operation,random_kind=n.random_kind,draw_count=n.draw_count,children_ids=n.children_ids,outcome=n.outcome,analysis=n.analysis,exact=n.exact,graph_cursor=n.graph_cursor,effect_stage=n.effect_stage,distribution_info=n.distribution_info,pending_input_id=n.pending_input_id,
                particles=[dict(state=p.state.to_dict(),trial=trial_data(p.trial),weight=str(p.weight),sample_id=p.sample_id) for p in n.particles]) for n in self.nodes.values()])

    @classmethod
    def from_dict(cls,data):
        compatible={APP_VERSION}
        # 3.2 changes menu wiring only; its path/rule model is identical to 3.1.
        # Future releases must explicitly review compatibility again.
        if APP_VERSION in {'3.2','3.3','3.4','3.5','3.6','3.7'}:compatible.update({'3.1','3.2','3.3','3.4','3.5','3.6'})
        if data.get('format')!='ptcg-path-1' or data.get('version') not in compatible:raise ValueError('路徑檔格式或規則版本不符；請以相同或明確相容版本開啟。')
        session=object.__new__(cls);session.original=deepcopy(data['original']);session.targets=[Target.from_dict(t) for t in data['targets']]
        session.strategy_comparison=deepcopy(data.get('strategy_comparison'));session.search_settings=deepcopy(data.get('search_settings',{}))
        from .analysis_snapshot import AnalysisInputSnapshot
        session.input_snapshot=AnalysisInputSnapshot(json.dumps(data['input_snapshot'],ensure_ascii=False)) if data.get('input_snapshot') else AnalysisInputSnapshot.capture(GameState.from_dict(session.original),session.targets,data['mode'],data.get('context'),samples='未提供',particle_limit=data['cap'],seed=data.get('seed','未提供'),opponent_scenario=data.get('opponent','none'),prize_draws=data.get('prize_allowance',0))
        for key in ('mode','context','seed','cap','opponent','current_id','sequence'):setattr(session,key,deepcopy(data[key]))
        session.prize_allowance=data.get('prize_allowance',0)
        if type(session.cap) is not int or not 1<=session.cap<=100000:raise ValueError('單節點卡況上限須為1至100000。')
        session.horizon=AnalysisHorizon.for_targets(session.targets,data.get('analysis_horizon'))
        session.processed_states=data.get('processed_states',0);session.max_node_states=data.get('max_node_states',0)
        session.sample_worlds=[GameState.from_dict(s) for s in data.get('sample_worlds',[])]
        session.nodes={};session.cache=AnalysisCache();session.rng=random.Random(session.seed)
        session.analysis_id=data.get('analysis_id');session.shared_policy=data.get('shared_policy')
        if data.get('shared_graph'):
            from .shared_analysis import DecisionGraph
            session.shared_graph=DecisionGraph()
            for key,value in data['shared_graph'].items():setattr(session.shared_graph,key,deepcopy(value))
        def freeze(value):return tuple(freeze(v) for v in value) if isinstance(value,list) else value
        if 'rng_state' in data:session.rng.setstate(freeze(data['rng_state']))
        for raw in data['nodes']:
            particles=[]
            for item in raw['particles']:
                state=GameState.from_dict(item['state']);state.validate();trial=Trial(state,session.targets);saved=item['trial']
                trial.initial_turn=saved['initial_turn'];trial.tracker.events=[GameEvent.from_dict(e) for e in saved['events']]
                trial.tracker.action_index=saved['action_index'];trial.tracker._ended_turns=set(saved['ended']);trial.tracker._completed={freeze(k) for k in saved['completed']}
                trial.usable=defaultdict(lambda:defaultdict(set),{int(k):defaultdict(set,{int(i):set(v) for i,v in table.items()}) for k,table in saved['usable'].items()})
                trial.snapshots=deepcopy(saved['snapshots']);trial.carry=saved['carry'];trial.resources=Counter(saved['resources']);trial.limitations=set(saved['limitations'])
                particles.append(Particle(state,trial,Fraction(item['weight']),item.get('sample_id')))
            fields={k:deepcopy(v) for k,v in raw.items() if k!='particles'};fields['node_type']=PathNodeType(fields['node_type'])
            fields['branch_probability']=Fraction(fields['branch_probability']) if fields['branch_probability'] is not None else None
            fields['cumulative_probability']=Fraction(fields['cumulative_probability']);fields['particles']=particles
            node=PathNode(**fields);session.nodes[node.node_id]=node
        if session.current_id not in session.nodes:raise ValueError('路徑歷史不完整。')
        if data['version']!=APP_VERSION:
            # Old caches ran past every deadline. Keep in-scope histories and
            # require recalculation with the corrected boundary.
            from .node_distribution import bounded
            session.shared_graph=None;session.sample_worlds=[];kept={}
            for key,node in session.nodes.items():
                if node.parent_id and node.parent_id not in kept:continue
                kind=node.operation[0] if node.operation else ''
                if session.horizon is AnalysisHorizon.CURRENT_TURN_END and (kind=='next_turn' or any(p.state.training['turn']>p.trial.initial_turn for p in node.particles)):continue
                if session.horizon is AnalysisHorizon.NEXT_TURN_START and kind=='next_turn':continue
                node.particles,info=bounded(node.particles,session.cap,session.rng,session._particle_key)
                info['inherited_approximation']=bool(node.parent_id and not kept[node.parent_id].exact)
                node.distribution_info=info;node.exact=node.exact and not info['resampled'] and not info['inherited_approximation'];node.analysis=None;node.graph_cursor=None
                for p in node.particles:p.trial.snapshots={h:v for h,v in p.trial.snapshots.items() if h in session.horizon.deadlines}
                if kind=='end_turn' and session.horizon is AnalysisHorizon.CURRENT_TURN_END:node.node_type=PathNodeType.TERMINAL
                kept[key]=node
            session.nodes=kept
            for node in kept.values():node.children_ids=[k for k in node.children_ids if k in kept]
            if session.current_id not in kept:session.current_id='1'
            session.max_node_states=max(len(n.particles) for n in kept.values())
            session.processed_states=sum(n.distribution_info['input_count'] for n in kept.values())
        from .version import RULES_REVISION
        if data.get('rules_revision')!=RULES_REVISION:
            session.strategy_comparison=None;session.shared_graph=None;session.shared_policy=None;session.sample_worlds=[]
            session.rule_update_note='卡牌規則已更新，舊機率已清除；操作歷史保留，請重新分析。'
            for node in session.nodes.values():node.analysis=None;node.graph_cursor=None
        return session
