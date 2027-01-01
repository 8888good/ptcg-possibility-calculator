from collections import Counter
from copy import deepcopy
from fractions import Fraction
import random,json,pytest
from src.probability import Target
from src.interactive_path import PathSession,PathNodeType,Particle
from src.shared_analysis import analyze
from src.typed_probability import analyze_typed
from src.node_distribution import bounded
from test_interactive_path import scenario

def cost_state():
    s=scenario();s.zones['hand']={'u':2,'d':1,'e':2}
    hidden=Counter({'g':2,'u':1,'e':15})
    s.zones['discard']={k:q-hidden[k]-s.zones['hand'].get(k,0)-s.zones['board'].get(k,0) for k,q in s.deck.counts.items()}
    s.validate();return s

def session():return PathSession(cost_state(),[Target(frozenset({'g'}))])

def test_ultra_ball_public_cost_then_inspection_and_choice_no_leak_or_refund():
    s=session();original=deepcopy(s.original);action=next(a for a in s.legal_actions() if a[1]=='u')
    assert [a for a in s.legal_actions() if a[1]=='u']==[('use_card','u',{'_staged':True})]
    s.act(action);cost_id=s.current_id
    assert s.current.node_type==PathNodeType.COST_SELECTION
    assert s.cost_options()[0]['u']==1 and s.cost_options()[0]['e']==2
    assert s.observations()==[] and s.selections()==({},0)
    assert s.current.particles[0].state.known_deck_counts=={}
    assert s.legal_actions()==[]
    with pytest.raises(ValueError):s.act(('end_turn','',{}))
    for counts in ({'e':1},{'u':2},{'e':3}):
        with pytest.raises(ValueError):s.choose_cost(counts)
    s.choose_cost({'e':2});paid=s.current_id
    assert s.current.random_kind=='inspection' and s.current.branch_probability is None
    assert s.current.particles[0].state.zones['hand'].get('u')==1
    s.observe(s.observations()[0]['key']);assert set(s.selections()[0])=={'g'}
    cumulative=s.current.cumulative_probability;s.select([])
    assert s.current.branch_probability is None and s.current.cumulative_probability==cumulative
    assert s.current.particles[0].state.zones['hand'].get('e',0)==0
    assert s.evaluate(2)['current_turn'] is not None
    s.go(cost_id);s.choose_cost({'u':1,'e':1})
    assert s.current.particles[0].state.zones['hand'].get('u',0)==0
    assert s.nodes[paid].particles[0].state.zones['hand']['u']==1 and s.original==original

def test_other_effects_share_stages_and_roundtrip_mid_cost():
    from test_advanced import world,MOON,SUN,E,RIOLU
    s=PathSession(world(board={'active':{MOON:1},'bench1':{SUN:1}},turn=2),[Target(frozenset({RIOLU}))])
    s.act(next(a for a in s.legal_actions() if a[0]=='use_ability' and a[1]==MOON))
    assert s.current.node_type==PathNodeType.COST_SELECTION and s.cost_options()[1]==1
    restored=PathSession.from_dict(json.loads(json.dumps(s.to_dict())))
    restored.choose_cost({E:1});assert restored.current.random_kind=='draw' and restored.current.draw_count==3

def test_each_node_has_its_own_budget_and_merges_equivalent_worlds():
    s=session();s.cap=100;base=s.current.particles[0]
    def rows(n,offset=0):
        result=[]
        for i in range(n):
            p=deepcopy(base);p.state.training['supporter_usage_limit']=i+offset+1;p.weight=Fraction(1,n);result.append(p)
        return result
    a=s._add(s.current,PathNodeType.DECISION,'A',rows(80),exact=True)
    b=s._add(a,PathNodeType.DECISION,'B',rows(90,200),exact=True)
    c=s._add(b,PathNodeType.DECISION,'C',rows(100,400),exact=True)
    assert [len(x.particles) for x in (a,b,c)]==[80,90,100] and s.processed_states>=270
    d=s._add(c,PathNodeType.DECISION,'D',rows(150,600),exact=True)
    assert len(d.particles)<=100 and d.distribution_info['resampled'] and not d.exact
    assert sum(p.weight for p in d.particles)==1 and d.distribution_info['discarded_mass']>0
    e=s._add(c,PathNodeType.DECISION,'E',rows(90,900),exact=True)
    assert len(e.particles)==90 and e.exact
    child=s._add(d,PathNodeType.DECISION,'child',rows(2,1200),exact=True)
    assert not child.exact and child.distribution_info['inherited_approximation']
    duplicates=[deepcopy(base) for _ in range(150)]
    merged=s._add(c,PathNodeType.DECISION,'merged',duplicates,exact=True)
    assert len(merged.particles)==1 and not merged.distribution_info['resampled'] and merged.exact

def test_shared_trial_ledger_does_not_consume_node_budget_or_change_statistics():
    # Shared analysis now uses one joint belief and two policies, not N copies
    # of the six old heuristic rollouts. The node cap still applies everywhere.
    from test_strategy36 import draw_state
    from test_shared_analysis import without_ids
    s=draw_state();targets=[Target(frozenset({'g'}))]
    a=analyze(s,targets,samples=25,particle_limit=3);p=a.path_session
    assert len(p.current.particles)<=3 and a.analysis_metadata['search_tasks']==2
    assert without_ids(a.probability_report)==without_ids(analyze_typed(s,targets,samples=25,particle_limit=3))
    p.act(next(x for x in p.legal_actions() if x[1]=='d'));parent=p.evaluate(25)['selected']
    catalog=p.branch_catalog(full=True);assert catalog['coverage']==1
    weighted=0
    for row in catalog['rows']:
        branch=p.fork();branch.draw(row['specified']);assert len(branch.current.particles)<=3
        weighted+=float(row['probability'])*branch.evaluate(2)['selected']
    assert weighted==pytest.approx(parent)


def test_current_scope_never_begins_next_turn_and_marks_unanalyzed(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('current-turn scope crossed boundary')
    monkeypatch.setattr('src.typed_probability.begin_next',forbidden)
    report=analyze_typed(scenario(),[Target(frozenset({'g'}))],samples=3)
    assert report['analyzed_deadlines']==['current_turn']
    assert report['targets'][0]['deadlines']['next_turn_end']['goal_success'] is None
    assert report['targets'][0]['deadlines']['next_turn_end']['analyzed'] is False
    assert all(e['turn']<=report['initial_turn'] for p in report['strategies'] for ex in p['examples'] for e in ex['events'])
    s=session();s.act(('end_turn','',{}));assert s.current.node_type==PathNodeType.TERMINAL and s.legal_actions()==[]
    with pytest.raises(ValueError):s.act(('next_turn','',{}))
    assert s.evaluate(2)['next_turn_end'] is None
    from src.typed_presentation import summary
    from src.compact_presentation import summary as compact
    assert '未分析' in summary(report) and '未分析' in compact(report,'next_turn_end')

def test_target_supporter_cannot_be_used_by_resetting_turn_outside_scope():
    from test_grass_zones import world,cid,E
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意');s=world({lillie:1},[boss,E,E])
    acquire=analyze_typed(s,[Target(frozenset({boss}),goal='acquire')],samples=2)
    used=analyze_typed(s,[Target(frozenset({boss}),goal='successfully_played')],samples=2)
    # A real continuation after that draw must still have a natural-draw card;
    # the tiny first fixture exhausts its deck and would lose on the next turn.
    after_draw=world({boss:1},[E,E]);after_draw.training['supporter_used']=True
    later=analyze_typed(after_draw,[Target(frozenset({boss}),goal='successfully_played',horizon='next_turn_end')],samples=2)
    assert acquire['goal_probability']==1 and used['goal_probability']==0 and later['goal_probability']==1
    assert used['targets'][0]['deadlines']['next_turn_end']['goal_success'] is None
    assert any(e['kind']=='TurnStarted' for p in later['strategies'] for ex in p['examples'] for e in ex['events'])

def test_next_turn_start_keeps_established_before_draw_semantics_and_cache_separation(monkeypatch):
    from test_grass_zones import world,cid,E
    boss=cid('老大的指令');state=world({boss:1},[E,E]);state.training['supporter_used']=True
    calls=[];original=__import__('src.typed_probability',fromlist=['draw_into_hand']).draw_into_hand
    monkeypatch.setattr('src.typed_probability.draw_into_hand',lambda *a,**kw:(calls.append(1),original(*a,**kw))[1])
    target=Target(frozenset({boss}),goal='legally_usable',horizon='next_turn_start')
    report=analyze_typed(state,[target],samples=2)
    assert not calls and report['goal_probability']==1 and report['analyzed_deadlines']==['current_turn','next_turn_start']
    p=PathSession(state,[target]);root=p.fingerprint();p.act(('next_turn_start','',{}))
    assert p.current.node_type==PathNodeType.TERMINAL and p.legal_actions()==[]
    other=PathSession(state,[Target(frozenset({boss}),goal='legally_usable')]);assert root!=other.fingerprint()

def test_gui_cost_picker_requires_two_and_never_changes_real_game(tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from src.ui import MainWindow
    from test_progress_and_paths_ui import wait
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'staged.db');w.commit(cost_state());w.targets=[Target(frozenset({'g'}))]
    w.samples.setValue(100);page=w.desktop_layout.path_page;page.session=PathSession(w.state,w.targets);page.refresh();original=deepcopy(w.state.to_dict())
    assert w.possible_state_limit.maximum()>=5000
    row=next(i for i in range(page.actions.count()) if page.actions.item(i).data(Qt.ItemDataRole.UserRole)[1]=='u')
    page.actions.setCurrentRow(row);page.confirm();wait(app,w,lambda:page.thread is None)
    assert page.session.current.node_type==PathNodeType.COST_SELECTION and not page.choose.isEnabled()
    assert page.spins['u'].maximum()==1
    page.plus_buttons['e'].click();assert not page.choose.isEnabled()
    page.plus_buttons['e'].click();assert page.choose.isEnabled()
    page.confirm();wait(app,w,lambda:page.thread is None)
    assert page.session.current.random_kind=='inspection' and w.state.to_dict()==original
    assert not page.distribution_label.isVisible()
    assert '單節點卡況上限' in page.distribution_label.text()
    w.close();app.processEvents()


def test_paid_random_snapshot_and_history_never_duplicate_costs():
    from test_advanced import world,MOON,SUN,E,RIOLU
    s=PathSession(world(board={'active':{MOON:1},'bench1':{SUN:1}},turn=2),[Target(frozenset({RIOLU}))])
    s.act(next(a for a in s.legal_actions() if a[0]=='use_ability' and a[1]==MOON));cost_id=s.current_id
    before=s.current.particles[0].state.zones['discard'].get(E,0)
    s.choose_cost({E:1});chance=s.current_id
    assert s.current.particles[0].state.zones['discard'].get(E,0)==before+1
    assert s.current.pending_input_id==cost_id
    outcome=dict(Counter(s._prepared(next(iter(s._operation_particles(s.current))),s.current).state.training['deck_order'][:3]));s.draw(outcome,complete=True)
    assert all(p.state.zones['discard'].get(E,0)==before+1 for p in s.current.particles)
    s.go(chance);s.draw(outcome,complete=True)
    assert all(p.state.zones['discard'].get(E,0)==before+1 for p in s.current.particles)
    assert s.nodes[cost_id].particles[0].state.zones['discard'].get(E,0)==before


def test_strategy_text_rejects_out_of_scope_events():
    from src.typed_presentation import steps
    from src.compact_presentation import steps as compact_steps
    report=analyze_typed(scenario(),[Target(frozenset({'g'}))],samples=1)
    ex=report['strategies'][0]['examples'][0]
    ex['events'].append({'kind':'TurnStarted','turn':report['initial_turn']+1,'action_index':99})
    with pytest.raises(ValueError,match='超出分析期限'):steps(report)
    with pytest.raises(ValueError,match='超出分析期限'):compact_steps(report,{})

def test_unanalyzed_columns_preserve_unknown_metric_keys():
    report=analyze_typed(scenario(),[Target(frozenset({'g'}),goal='resolve_effect')],samples=1)
    rows=report['targets'][0]['deadlines']
    assert rows['current_turn']['goal_success'] is None
    for key in rows['current_turn']:
        if key in {'first_methods','ever_methods','completion_methods'}:continue
        assert key in rows['next_turn_end'] and rows['next_turn_end'][key] is None
    assert rows['next_turn_end']['analyzed'] is False


def test_legacy_path_migrates_without_reusing_future_cache_or_mutating_file():
    p=PathSession(scenario(),[Target(frozenset({'g'}),horizon='next_turn_end')]);p.act(('next_turn','',{}))
    payload=json.loads(json.dumps(p.to_dict()));payload['version']='3.3';payload.pop('analysis_horizon')
    payload['targets'][0]['horizon']='current_turn';payload['nodes'][0]['analysis']={'selected':.9,'next_turn_end':1}
    original=deepcopy(payload);restored=PathSession.from_dict(payload)
    assert payload==original and restored.current_id=='1' and len(restored.nodes)==1
    assert restored.current.analysis is None and not any(a[0].startswith('next_turn') for a in restored.legal_actions())
    assert restored.evaluate(2)['next_turn_end'] is None
