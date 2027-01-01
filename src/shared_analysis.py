"""One sampled analysis, with two views and a bounded recorded decision graph.

Recorded branches retain the original policy and sample IDs. New player choices
are evaluated lazily by PathSession, never by regenerating the root analysis.
"""
from dataclasses import dataclass,field
from copy import deepcopy
import json,uuid
from .analysis_trace import tracing
from .analysis_progress import work

def event_key(kind,value):
    def clean(v):
        if isinstance(v,dict):return {k:clean(q) for k,q in v.items() if q is not None and q!={}}
        if isinstance(v,(list,tuple)):return [clean(q) for q in v]
        return v
    if kind=='action' and value[0]=='next_turn_start':value=['next_turn',value[1],{}]
    if kind=='action' and value[0] in {'next_turn','prize','end_turn'}:value=[value[0],value[1],{}]
    return json.dumps([kind,clean(value)],sort_keys=True,ensure_ascii=False)

class DecisionGraph:
    def __init__(self,limit=50000):
        self.nodes=[];self.limit=limit;self.truncated=False
        self.roots=[self.new() for _ in range(2)]
    def new(self):
        self.nodes.append(dict(count=0,good={},unknown={},resources={},ids=[],children={}))
        return len(self.nodes)-1
    def add(self,policy,events,metrics,resources,sample):
        cursor=self.roots[policy]
        for event in [None,*events]:
            if event is not None:
                key=event_key(*event);children=self.nodes[cursor]['children']
                if key not in children:
                    if len(self.nodes)>=self.limit:self.truncated=True;break
                    children[key]=self.new()
                cursor=children[key]
            node=self.nodes[cursor];node['count']+=1;node['ids'].append(sample)
            for key,value in metrics.items():
                node['good'][key]=node['good'].get(key,0)+(value is True)
                node['unknown'][key]=node['unknown'].get(key,0)+(value is None)
            for key,value in resources.items():node['resources'][key]=node['resources'].get(key,0)+value
    def count(self,cursors):return sum(self.nodes[i]['count'] for i in cursors)
    def advance(self,cursors,kind,value,observation=False):
        if not cursors:return None
        children=[(json.loads(k),child) for i in cursors for k,child in self.nodes[i]['children'].items()]
        # Missing sampled successors (graph budget) must not masquerade as zero.
        if sum(self.nodes[i]['count'] for _,i in children)!=self.count(cursors):return None
        if kind=='random':
            random_kind,specified=value
            selected=[i for (k,v),i in children if k==kind and v[0]==random_kind and all(v[1].get(cid,0)==q for cid,q in specified.items())]
        else:
            key=event_key(kind,value)
            selected=[i for (k,v),i in children if event_key(k,v)==key]
        if not selected:return None
        if not observation and self.count(selected)!=self.count(cursors):return None
        return selected
    def ids(self,cursors):return {n for i in cursors for n in self.nodes[i]['ids']}
    def rates(self,cursors,policy):
        count=self.count(cursors);keys=('current_turn','next_turn_start','next_turn_end','cumulative','selected')
        result={k:None if any(self.nodes[i]['unknown'].get(k) for i in cursors) else sum(self.nodes[i]['good'].get(k,0) for i in cursors)/count for k in keys}
        resource_keys={k for i in cursors for k in self.nodes[i]['resources']}
        result.update(samples=count,policy=policy,source='shared_trials',resources={k:sum(self.nodes[i]['resources'].get(k,0) for i in cursors)/count for k in resource_keys},
            limitations=[],note='沿用原分析的同一策略與樣本；分支發生率及條件成功率由同一批試驗計數。')
        return result

class Collector:
    def __init__(self,targets,deck):self.targets=targets;self.deck=deck;self.worlds=[];self.graph=DecisionGraph();self.events=[]
    def world(self,state):
        # Card catalogue is immutable during analysis; do not retain N copies
        # of the same official card text and metadata.
        state.deck=self.deck;self.worlds.append(state)
    def begin(self):self.events=[]
    def record(self,event):self.events.append(deepcopy(event))
    def finish(self,policy,trial,mode):
        from .typed_probability import tri,DEADLINES
        metrics={h:tri([r['goal_success'] for r in trial.snapshots[h]],mode) if h in trial.snapshots else None for h in DEADLINES}
        metrics['selected']=tri([trial.snapshots[t.horizon.value][i]['goal_success'] for i,t in enumerate(self.targets)],mode)
        self.graph.add(policy,self.events,metrics,trial.resources,len(self.worlds)-1)

class PolicyDecisionGraph:
    """Recorded winning information-set policies, separate from MC trace IDs."""
    def __init__(self,strategies):
        self.nodes=[];self.roots=[];self.truncated=False
        def visit(tree):
            index=len(self.nodes);self.nodes.append({k:v for k,v in tree.items() if k not in {'next','branches','tied_alternatives'}})
            if tree.get('next'):self.nodes[index]['next']=visit(tree['next'])
            if tree.get('branches'):self.nodes[index]['branches']=[dict(label=b['label'],probability=b['probability'],next=visit(b['next'])) for b in tree['branches']]
            if tree.get('tied_alternatives'):self.nodes[index]['ties']=[visit(t) for t in tree['tied_alternatives']]
            return index
        for strategy in strategies:self.roots.append(visit(strategy['policy_graph']))

@dataclass
class AnalysisResult:
    analysis_id:str
    initial_state:object
    probability_report:dict
    path_session:object=None
    decision_graph:object=None
    state_cache:dict=field(default_factory=dict)
    analysis_metadata:dict=field(default_factory=dict)
    input_snapshot:object=None

def analyze(state,targets,analysis_id=None,particle_limit=256,input_snapshot=None,**kwargs):
    import time
    started=time.perf_counter()
    from .analysis_snapshot import AnalysisInputSnapshot
    input_snapshot=input_snapshot or AnalysisInputSnapshot.capture(state,targets,particle_limit=particle_limit,**{k:v for k,v in kwargs.items() if k not in {'cancel','collector'}})
    if type(particle_limit) is not int or not 1<=particle_limit<=100000:raise ValueError('單節點卡況上限須為1至100000。')
    from .typed_probability import analyze_typed
    from .interactive_path import PathSession
    from .deck_knowledge import analysis_state
    initial=analysis_state(state).clone();collector=Collector(targets,initial.deck)
    with tracing(collector.record):report=analyze_typed(initial,targets,collector=collector,particle_limit=particle_limit,**kwargs)
    cancel=kwargs.get('cancel')
    if cancel and cancel():raise InterruptedError('分析已取消。')
    work('建立共用互動路徑與快取',nodes=len(collector.graph.nodes))
    artifact=AnalysisResult(analysis_id or uuid.uuid4().hex,initial,report)
    artifact.input_snapshot=input_snapshot
    if hasattr(collector,'search_session'):
        artifact.path_session=collector.search_session
        artifact.decision_graph=PolicyDecisionGraph(report['strategies']);artifact.path_session.policy_graph=artifact.decision_graph
        artifact.path_session.analysis_id=artifact.analysis_id;artifact.path_session.input_snapshot=input_snapshot
        artifact.path_session.legal_actions();artifact.path_session.state_summary()
        artifact.state_cache=artifact.path_session.cache
    elif collector.worlds:
        artifact.decision_graph=collector.graph
        artifact.path_session=PathSession.from_analysis(artifact,collector,targets,particle_limit,kwargs.get('context'))
        artifact.path_session.legal_actions()
        artifact.path_session.state_summary()
        artifact.state_cache=artifact.path_session.cache
    artifact.analysis_metadata=dict(seed=report.get('seed'),samples=report.get('samples'),
        analysis_horizon=report.get('analysis_horizon'),analyzed_deadlines=report.get('analyzed_deadlines'),
        graph_nodes=len(collector.graph.nodes),graph_truncated=collector.graph.truncated,possible_state_limit=particle_limit,
        policy=report.get('recommended_strategy'),root_source='same_strategy_search',search_tasks=2)
    artifact.analysis_metadata['elapsed_seconds']=time.perf_counter()-started
    if artifact.decision_graph:artifact.analysis_metadata['graph_nodes']=len(artifact.decision_graph.nodes)
    if report.get('strategy_comparison'):
        for strategy in report['strategies']:strategy['analysis_id']=artifact.analysis_id
    work('共用統計與互動路徑已就緒',nodes=len(collector.graph.nodes))
    return artifact
