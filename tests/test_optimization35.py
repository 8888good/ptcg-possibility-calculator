from copy import deepcopy
from fractions import Fraction
import json,random
import pytest
from src.interactive_path import PathSession,PathNodeType
from src.probability import Target
from src.canonical_state import state_key
from src.node_distribution import bounded
from src.analysis_snapshot import AnalysisInputSnapshot
from src.shared_analysis import analyze
from test_interactive_path import scenario,draw_action

def root():return PathSession(scenario(),[Target(frozenset({'g'}))]).current.particles[0]

def test_canonical_ignores_private_shuffle_rng_and_unrelated_logs():
    p=root();q=deepcopy(p);q.state.training['deck_order'].reverse();q.state.training['goal_progress']['deck'].reverse()
    q.state.training.update(seed=7,rng_step=9,log=['debug only']);q.state.note='GUI note'
    assert state_key(p)==state_key(q)
    rows,info=bounded([p,q],1,random.Random(3),state_key)
    assert len(rows)==1 and rows[0].weight==1 and not info['resampled']

@pytest.mark.parametrize('key,value',[('supporter_used',True),('supporter_locked',True),('turn',3),('energy_attached',True),('abilities_used',{'moon_cycle':True})])
def test_canonical_preserves_rights_and_time(key,value):
    p=root();q=deepcopy(p);q.state.training[key]=value
    assert state_key(p)!=state_key(q)

def test_canonical_preserves_known_order_and_goal_history():
    p=root();q=deepcopy(p);q.state.training['_path_order']={'top':[q.state.training['deck_order'][0]],'bottom':[]}
    assert state_key(p)!=state_key(q)
    q=deepcopy(p);q.trial.tracker.target_completed(q.state,q.trial.targets[0])
    assert state_key(p)!=state_key(q)

def test_clone_owns_nested_mutable_extensions_and_progress():
    p=root().state;p.rule_context['extension']={'a':[{'b':1}]};p.training['extension']={'a':[{'b':1}]}
    q=p.clone();q.rule_context['extension']['a'][0]['b']=9;q.training['extension']['a'][0]['b']=9
    q.training['goal_progress']['locations']['hand'].clear();q.zones['hand'].clear();q.deck.counts['g']=1
    assert p.rule_context['extension']['a'][0]['b']==1 and p.training['extension']['a'][0]['b']==1
    assert p.training['goal_progress']['locations']['hand'] and p.deck.counts['g']==2

def test_snapshot_deep_immutable_roundtrip_names_and_no_private_order():
    s=scenario();s.training=root().state.training
    t=[Target(frozenset({'g'}),count=2,goal='successfully_played',destination='bench1')]
    snap=AnalysisInputSnapshot.capture(s,t,samples=17,particle_limit=9)
    before=snap.to_dict();s.zones['hand'].clear();t.clear();copy=snap.to_dict();copy['state']['deck']['name']='changed'
    assert snap.to_dict()==before
    text=snap.public_summary()+snap.public_details()
    assert '路徑測試目標 ×2' in text and '備戰 1' in text and '17' in text
    assert 'deck_order' not in text and 'seed' not in text and 'goal_progress' not in text

def test_shared_ledger_survives_count_merge_and_cache_is_real():
    a=analyze(scenario(),[Target(frozenset({'g'}))],samples=8,particle_limit=2)
    p=a.path_session
    assert len(p.current.particles)==1 and sum(x.weight for x in p.current.particles)==1 and a.analysis_metadata['search_tasks']==2
    assert p.current.analysis['selected']==a.probability_report['goal_probability']
    p.state_summary();old=p.cache.statistics()['hits'];p.state_summary()
    assert p.cache.statistics()['hits']==old+1
    assert p.fork().cache.statistics()==p.cache.statistics()

def test_joint_prize_dp_samples_without_allocating_throwaway_worlds(monkeypatch):
    import src.interactive_path as module
    original=module.allocations
    def allocations(*args,**kwargs):pytest.fail('should preflight the joint composition count')
    monkeypatch.setattr(module,'allocations',allocations)
    s=PathSession(scenario(prizes=3),[Target(frozenset({'g'}))],particle_limit=1)
    assert not s.current.exact and len(s.current.particles)==1

def test_approximate_unseen_prize_support_is_replenished_from_original():
    # Hide both target copies in prizes in the retained approximation, then
    # request a target draw. Original joint prior can legally supply that draw.
    s=PathSession(scenario(prizes=2),[Target(frozenset({'g'}))],particle_limit=12)
    candidates=[p for p in s.current.particles if p.state.training['prizes'].count('g')==2]
    assert candidates;s.current.particles=candidates;s.current.particles[0].weight=Fraction(1);s.current.exact=False;s.cache.clear()
    s.act(draw_action(s));assert s.outcome_probability({'g':1})==0
    assert s.combination_possible({'g':1}) and 'g' in s.draw_options()
    s.draw({'g':1})
    assert s.state_summary()['known_hand']['g']==1 and not s.current.exact
    assert s.current.distribution_info['posterior_recovery']['accepted']>0
    assert len(s.current.particles)<=12

def test_exact_zero_is_still_rejected_without_recovery(monkeypatch):
    s=PathSession(scenario(),[Target(frozenset({'g'}))]);s.act(draw_action(s))
    monkeypatch.setattr('src.path_posterior.replenish',lambda *a:pytest.fail('exact impossible outcome must not resample'))
    with pytest.raises(ValueError,match='不可能'):s.draw({'g':3})

def test_physical_copy_labels_and_unrelated_hand_order_are_alpha_equivalent():
    s=PathSession(scenario(),[Target(frozenset({'g'}))]);s.act(draw_action(s));s.draw({'g':1,'u':1,'e':1},complete=True)
    p=s.current.particles[0];q=deepcopy(p);gp=q.state.training['goal_progress'];rename={token:'copy-'+str(i) for i,token in enumerate(gp['cards'])}
    def clean(value):
        if isinstance(value,str):return rename.get(value,value)
        if isinstance(value,dict):return {clean(k):clean(v) for k,v in value.items()}
        if isinstance(value,list):return [clean(v) for v in value]
        return value
    q.state.training=clean(q.state.training);q.state.training['goal_progress']['locations']['hand'].reverse()
    for event in q.trial.tracker.events:event.token=rename.get(event.token,event.token)
    q.trial.tracker.cards=clean(q.trial.tracker.cards)
    for table in q.trial.usable.values():
        for index,tokens in table.items():table[index]={rename.get(token,token) for token in tokens}
    assert state_key(p)==state_key(q)

def test_nested_input_logic_is_rejected_instead_of_silently_flattened():
    with pytest.raises(ValueError,match='巢狀'):
        AnalysisInputSnapshot.capture(scenario(),[Target(frozenset({'g'}))],mode={'AND':[{'OR':['g','u']}]})
