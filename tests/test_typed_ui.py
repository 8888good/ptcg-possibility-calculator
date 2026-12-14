import copy,time,sys
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication
from src.ui import MainWindow
from src.probability import Target
from src.analysis_models import TargetGoal,TargetHorizon
from src import typed_presentation


def fake_report():
    breakdown=dict(total_acquisition=.5,direct_draw=.25,deck_search=.25,discard_recovery=0,prize_acquisition=0,
                   already_in_hand=0,other_acquisition=0,legally_usable=None,successfully_played=None,
                   held_at_end_of_turn=.5,goal_success=.5)
    target=dict(ids=['a'],name='測試關鍵卡A',category='物品',count=1,goal='acquire',horizon='current_turn',
                goal_probability=.5,deadlines={key:copy.deepcopy(breakdown) for key in typed_presentation.HORIZONS},
                first_methods={'item_draw':.25,'deck_search':.25,'attack_draw':None},
                ever_methods={'item_draw':.4,'deck_search':.3,'attack_draw':None},completion_methods={},limitations=['此測試卡的使用效果尚未確認。'])
    strategy=dict(id='draw-first',title='先用抽牌來源',goal_probability=.5,targets=[target],resource_cost={'discarded':1},
                  supporter_consumed_probability=.25,examples=[dict(success=True,steps=[dict(text='抽到檢索卡後，檢索目標卡。')])])
    return dict(typed_analysis=True,method='typed-events-v1',effects=True,samples=100,seed=3,
                statistics_mode='first',opponent_scenario='none',targets=[target],strategies=[strategy],
                recommended_strategy='draw-first',conditional_next_success=.25,assumptions=['不加入對手干擾。'])


def test_dynamic_goals_and_serialized_deadline(tmp_path,state):
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'typed.db');w.commit(state)
    assert w.analysis_model.currentIndex()==2
    w.available.setCurrentRow(w.ids.index('b'))
    choices={w.target_goal.itemData(i) for i in range(w.target_goal.count())}
    assert 'activate_ability' in choices and 'evolve' not in choices and 'attach' not in choices
    assert '寶可夢' in w.target_card_info.text() and '手牌' in w.target_card_info.text()
    w.available.setCurrentRow(w.ids.index('e'))
    choices={w.target_goal.itemData(i) for i in range(w.target_goal.count())}
    assert 'attach' in choices and 'activate_ability' not in choices
    w.target_goal.setCurrentIndex(w.target_goal.findData('attach'))
    w.target_horizon.setCurrentIndex(w.target_horizon.findData('next_turn_end'))
    w.target_destination.setCurrentIndex(w.target_destination.findData('bench1'));w.add_target()
    target=w.targets[0]
    assert target.goal==TargetGoal.ATTACH and target.horizon==TargetHorizon.NEXT_TURN_END and target.destination=='bench1'
    assert target.to_dict()['horizon']=='next_turn_end'
    assert w.desktop_layout.statistics.rules_fold.button.text()=='分析說明與限制'
    w.close();app.processEvents()


def test_typed_worker_dispatches_scenarios_and_renders_na(tmp_path,state,monkeypatch):
    calls=[]
    def calculate(state,targets,**kwargs):
        calls.append((targets,kwargs));report=fake_report();report.update(statistics_mode=kwargs['statistics_mode'],opponent_scenario=kwargs['opponent_scenario']);return report
    monkeypatch.setitem(sys.modules,'src.typed_probability',SimpleNamespace(analyze_typed=calculate))
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'worker.db');w.commit(state)
    w.targets=[Target(frozenset({'a'}),goal='acquire',horizon='next_turn_start')];w.refresh_targets()
    w.statistics_mode.setCurrentIndex(w.statistics_mode.findData('ever'))
    w.opponent_scenario.setCurrentIndex(w.opponent_scenario.findData('supporter_locked_next'));w.prize_draws.setValue(3)
    w.start_analysis();deadline=time.monotonic()+5
    while w.thread is not None and time.monotonic()<deadline:app.processEvents();time.sleep(.005)
    assert w.thread is None and w.report and calls
    assert calls[0][1]['statistics_mode']=='ever' and calls[0][1]['prize_draws']==3
    assert calls[0][1]['opponent_scenario']=='supporter_locked_next'
    assert w.report['targets'][0]['horizon']=='next_turn_start'
    assert 'N/A' in w.results.toPlainText() and '0.0%' in w.results.toPlainText()
    assert '可重疊' in w.results.toPlainText() and '不可相加' in w.results.toPlainText()
    assert not hasattr(w,'result_tabs') and w.desktop_layout.statistics.table.rowCount()==1
    assert '抽到檢索卡後' in w.desktop_layout.strategy_steps.toPlainText()
    w.close();app.processEvents()


def test_presentation_keeps_all_metrics_on_same_strategy_and_does_not_invent_numbers():
    report=fake_report();second=copy.deepcopy(report['strategies'][0]);second.update(id='search-first',title='先檢索',goal_probability=.8)
    second['targets'][0]['deadlines']['current_turn'].update(total_acquisition=.8,deck_search=.75,direct_draw=.05)
    report['strategies'].append(second)
    html=typed_presentation.strategies(report)
    assert '75.0%' in html and '25.0%' in html and 'N/A' in html
    assert '先用抽牌來源' in html and '先檢索' in html
    assert '首次取得途徑' in typed_presentation.rules(report)
    report['statistics_mode']='ever'
    assert '40.0%' in typed_presentation.summary(report) and '30.0%' in typed_presentation.summary(report)


def test_live_engine_keeps_next_turn_supporter_and_presents_distinct_deadlines():
    from src.typed_probability import analyze_typed
    from test_grass_zones import world,cid,E
    lillie=cid('莉莉艾的決意');state=world({lillie:1},[E]*3,turn=2)
    report=analyze_typed(state,[Target(frozenset({lillie}),goal='successfully_played',horizon='next_turn_end')],samples=4)
    target=report['targets'][0];periods=target['deadlines']
    assert periods['current_turn']['successfully_played']==0
    assert periods['current_turn']['held_at_end_of_turn']==1
    assert periods['next_turn_start']['held_at_end_of_turn']==1
    assert periods['next_turn_end']['successfully_played']==1
    html=typed_presentation.summary(report)
    assert '下回合開始（抽牌前）' in html and '100.0%' in html
