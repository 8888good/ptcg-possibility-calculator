from copy import deepcopy
from fractions import Fraction
import json,pytest
from src.shared_analysis import analyze
from src.typed_probability import analyze_typed
from src.probability import Target
from src.interactive_path import PathSession
from test_interactive_path import scenario,draw_action

def without_ids(value):
    if isinstance(value,dict):return {k:without_ids(v) for k,v in value.items() if k!='analysis_id'}
    if isinstance(value,list):return [without_ids(v) for v in value]
    return value

@pytest.fixture
def shared():return analyze(scenario(prizes=2),[Target(frozenset({'g'}))],samples=30,particle_limit=16)

def test_one_run_preserves_existing_statistics_and_same_root(shared,monkeypatch):
    report=shared.probability_report;p=shared.path_session
    assert without_ids(report)==without_ids(analyze_typed(shared.initial_state,p.targets,samples=30,particle_limit=16))
    assert p.current.analysis['selected']==report['goal_probability']
    assert len(p.current.particles)<=16 and p.cap==16 and sum(x.weight for x in p.current.particles)==1 and len(shared.decision_graph.roots)==2
    assert p.seed==report['seed'] and shared.state_cache is p.cache
    monkeypatch.setattr('src.interactive_path.run_turn',lambda *a:pytest.fail('cached root reran simulation'))
    assert p.evaluate(30)['selected']==report['goal_probability']
    assert shared.analysis_metadata['root_source']=='same_strategy_search'

def test_weighted_child_success_matches_parent_same_policy(shared,monkeypatch):
    from test_strategy36 import draw_state
    p=analyze(draw_state(),[Target(frozenset({'g'}))],samples=30,particle_limit=16).path_session
    p.act(draw_action(p));parent=p.current;baseline=p.evaluate(30)
    catalog=p.branch_catalog(full=True);assert catalog['coverage']==1
    weighted=0
    for row in catalog['rows']:
        child=p.fork();child.draw(row['specified']);result=child.evaluate(30)
        assert result['source']=='strategy_search'
        assert child.current.branch_probability==row['probability']
        weighted+=float(row['probability'])*result['selected']
    assert weighted==pytest.approx(baseline['selected'])
    assert parent.analysis==baseline


def test_shared_save_load_and_no_history_weight_mutation(shared):
    p=shared.path_session;weights=[x.weight for x in p.current.particles]
    p.act(draw_action(p));row=p.branch_catalog()['rows'][0];p.draw(row['specified'])
    assert [x.weight for x in p.nodes['1'].particles]==weights
    restored=PathSession.from_dict(json.loads(json.dumps(p.to_dict())))
    assert restored.evaluate(30)==p.evaluate(30)
    assert restored.analysis_id==shared.analysis_id
    assert restored.current.graph_cursor==p.current.graph_cursor

def test_known_order_limits_joint_choices_and_preserves_other_identities():
    s=PathSession(scenario(),[Target(frozenset({'g'}))],known_top=['g','e','e'])
    s.act(draw_action(s))
    assert s.draw_options(True)['g']['maximum']==1
    assert not s.draw_options(True).get('u',{}).get('maximum',0)
    assert s.quantity_limit('e',{'g':1},3)==2
    assert not s.combination_possible({'g':0})
    s.draw({'g':1});assert sum(s.current.particles[0].state.zones['hand'].values())==4

def test_default_filter_does_not_expose_unrelated_energy_or_redundant_draws():
    s=PathSession(scenario(supporter=True),[Target(frozenset({'g'}))]);s.act(draw_action(s))
    options=s.draw_options()
    assert 'g' in options and 'u' in options
    assert 'e' not in options and 'w' not in options and 'd' not in options
    assert s.draw_options(True)['e']['maximum']>0

def test_gui_one_analysis_builds_both_views_and_invalidates_together(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication,QPushButton
    from src.ui import MainWindow
    from test_progress_and_paths_ui import wait
    import src.typed_probability as typed
    app=QApplication.instance() or QApplication([]);calls=[];original=typed.analyze_typed
    def recorded(*a,**kw):calls.append(1);return original(*a,**kw)
    monkeypatch.setattr(typed,'analyze_typed',recorded)
    w=MainWindow(tmp_path/'integrated.db');w.commit(scenario());w.targets=[Target(frozenset({'g'}))];w.samples.setValue(100);w.context_turn.setValue(2)
    w.start_analysis();wait(app,w,lambda:w.thread is None)
    page=w.desktop_layout.path_page
    assert calls==[1] and w.analysis_result and page.session
    assert w.report['result'] is w.analysis_result.probability_report
    assert page.session.analysis_id==w.analysis_result.analysis_id
    assert page.session.current.analysis['selected']==w.report['result']['goal_probability']
    for _ in range(3):w.desktop_layout.analysis_pages.setCurrentIndex(1);w.desktop_layout.analysis_pages.setCurrentIndex(0)
    assert calls==[1] and page.thread is None
    assert not any('建立假設路徑' in b.text() for b in w.findChildren(QPushButton))
    w.samples.setValue(200)
    assert w.report is not None and w.analysis_result is not None and page.session is not None and w.analysis_stale and page.stale
    assert not page.choose.isEnabled()
    w.close();app.processEvents()


def test_late_branch_cannot_replace_newer_analysis(tmp_path,shared):
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'stale.db');page=w.desktop_layout.path_page
    w.analysis_result=shared;page.bind(shared);page.job_id='old-branch';page._origin_analysis_id='old-analysis'
    page.accept('old-branch',shared.path_session.fork())
    assert page.session is shared.path_session
    page.invalidate();page.accept('old-branch',shared.path_session)
    assert page.session is shared.path_session and page.stale
    w.close();app.processEvents()

def test_moon_cost_only_when_relevant_and_deadline_allows_reset():
    from test_advanced import world,MOON,SUN,RIOLU,E
    from src.relevant_cards import RelevantCardAnalyzer
    s=world(board={'active':{MOON:1},'bench1':{SUN:1}},turn=2)
    analyze_roles=RelevantCardAnalyzer().analyze
    targets=[Target(frozenset({RIOLU}))]
    assert E in analyze_roles(s,targets)
    s.training['abilities_used']={'moon_cycle':True}
    assert E not in analyze_roles(s,targets)
    assert E not in analyze_roles(s,[Target(frozenset({RIOLU}),horizon='next_turn_start')])
    assert E in analyze_roles(s,[Target(frozenset({RIOLU}),horizon='next_turn_end')])

def test_current_supporter_use_goal_reserves_last_supporter_permission():
    from test_grass_zones import world,cid,E
    from src.relevant_cards import RelevantCardAnalyzer
    lillie=cid('莉莉艾的決意');boss=cid('老大的指令')
    s=world({},[lillie,boss,E])
    assert lillie not in RelevantCardAnalyzer().analyze(s,[Target(frozenset({boss}),goal='successfully_played')])
    assert lillie in RelevantCardAnalyzer().analyze(s,[Target(frozenset({boss}),goal='acquire')])


def test_cli_exports_shared_path_with_same_run(tmp_path,monkeypatch):
    import main
    state=tmp_path/'state.json';state.write_text(json.dumps(scenario().to_dict()),encoding='utf-8')
    report=tmp_path/'report.json';path=tmp_path/'path.json'
    monkeypatch.setattr('sys.argv',['main.py','--state',str(state),'--typed','--target','g','--samples','4','--output',str(report),'--path-output',str(path)])
    assert main.main()==0
    raw=json.loads(report.read_text(encoding='utf-8'));s=PathSession.from_dict(json.loads(path.read_text(encoding='utf-8')))
    assert s.current.analysis['selected']==raw['goal_probability'] and len(s.current.particles)==1 and len(s.strategy_comparison['restrictions'])==2
