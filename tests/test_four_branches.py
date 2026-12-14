import random
from pathlib import Path
from src.importers import import_text
from src.probability import Target
from src.effect_probability import sample_world,Policy
from src.lillie_moon_branches import analyze_branches,setup_plan
from test_effect_probability import isolated,cid_for,MEGA
from test_advanced import E,SUN,MOON,RIOLU


def screenshot():
    return import_text((Path(__file__).parents[1]/'examples/screenshot-mega-1.6.json').read_text(encoding='utf-8'))


def test_screenshot_lillie_branches_are_exclusive_and_moon_cannot_start():
    state=screenshot();goal=Target(frozenset({MEGA}))
    result=analyze_branches(state,goal,samples=80,context={'turn':2,'first_player':True})
    branches=result['branches'];a,b=result['orders']
    assert not result['moon_first_setup_possible']
    assert branches[2]['successes']==branches[3]['successes']==0
    assert b['successes']==branches[0]['successes']+branches[1]['successes']
    assert branches[2]['setup_required_successes']==branches[3]['setup_required_successes']==0
    from src.branch_presentation import branch_title
    assert branch_title(branches[2]).startswith('使用月光循環 →')
    assert '補齊' not in branch_title(branches[2])
    assert a['successes']==0 and b['successes']>0
    assert result['strategy_result']['recommended_order']=='supporter_first'
    assert all(branch['denominator']==80 for branch in branches)
    assert any(step.get('returned_hand_count')==5 and sum(row['count'] for row in step['drawn'])==8
               for branch in branches for step in branch['example'] if step['kind']=='supporter')


def test_known_zero_mega_in_deck_does_not_count_an_ultra_ball_as_success():
    state=screenshot();state.known_deck_counts={MEGA:0}
    result=analyze_branches(state,Target(frozenset({MEGA})),samples=25,context={'turn':2,'first_player':True})
    assert all(branch['successes']==0 for branch in result['branches'])


def test_both_moon_first_success_and_lillie_fallback_count_in_small_world():
    state=isolated({cid_for('lillie'):1,E:1},[MEGA]+[E]*7+[cid_for('ultra_ball')]*3+[cid_for('gong')]*2+[SUN]+[RIOLU]+['TW-17195'],
                   {'active':{SUN:1},'bench1':{MOON:1}})
    result=analyze_branches(state,Target(frozenset({MEGA})),samples=100,seed=19)
    branches=result['branches'];a,b=result['orders']
    assert result['moon_first_setup_possible']
    assert branches[2]['successes']>0 and branches[3]['successes']>0
    assert a['successes']==branches[2]['successes']+branches[3]['successes']
    assert b['successes']==branches[0]['successes']+branches[1]['successes']
    assert branches[2]['setup_required_successes']==branches[3]['setup_required_successes']==0
    from src.branch_presentation import branch_title
    from src.holding_presentation import plan_title
    from src.order_presentation import table
    assert branch_title(branches[2]).startswith('使用月光循環 →')
    assert '補齊' not in branch_title(branches[2])
    assert plan_title({'title':'莉莉艾／月光循環：兩種順序與四分支','recommended_order':'ability_first'})=='先用月光循環'
    html=table({'orders':[a]})
    assert '<td>持有或已使用</td>' not in html
    assert '<td>最後仍持有</td><td>本回合已使用</td>' in html


def test_setup_recipe_preserves_one_gong_for_energy_and_uses_pokepad_for_sun():
    state=isolated({cid_for('gong'):1,cid_for('pokepad'):1,cid_for('lillie'):1},[SUN,E,MEGA],
                   {'active':{RIOLU:1},'bench1':{MOON:1}})
    policy=Policy(state,[Target(frozenset({MEGA}))],'AND',allow_meow=False)
    path,limited=setup_plan(state,policy)
    assert path and not limited
    searches=[action for action in path if action[0]=='search']
    assert any(action[1]==cid_for('gong') and action[2][0]==E for action in searches)
    assert any(action[1]==cid_for('pokepad') and action[2][0]==SUN for action in searches)


def test_snapshot_hidden_order_does_not_change_branch_probabilities():
    state=sample_world(screenshot(),random.Random(4),{'turn':2,'first_player':True})
    other=state.clone();other.training['deck_order'].reverse()
    goal=Target(frozenset({MEGA}))
    assert analyze_branches(state,goal,samples=20)==analyze_branches(other,goal,samples=20)


def test_gui_has_deck_count_button_and_four_branch_results_for_first_player_turn_two(tmp_path):
    import time
    from PySide6.QtWidgets import QApplication,QPushButton
    from src.ui import MainWindow
    app=QApplication.instance() or QApplication([])
    w=MainWindow(tmp_path/'four-branches.db');w.analysis_model.setCurrentIndex(0);w.commit(screenshot())
    w.targets=[Target(frozenset({MEGA}))];w.refresh_targets()
    assert w.findChild(QPushButton,'deck_counts_target_0') is not None
    w.context_turn.setValue(2);w.context_first.setCurrentIndex(1);w.samples.setValue(100)
    w.start_analysis();deadline=time.monotonic()+30
    while w.thread is not None and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert w.thread is None and w.report
    assert w.report['manual_context']['turn']==2 and w.report['manual_context']['first_player']
    assert not hasattr(w,'result_tabs')
    text=w.desktop_layout.strategy_steps.toPlainText()
    assert '莉莉艾先用' in text and '成功分支明細' in text
    assert '四分支' not in text and '分支1＋2' not in text
    assert '分支3＋4' not in text
    assert w.desktop_layout.statistics.rules_fold.button.text()=='分析說明與限制'
    assert w.desktop_layout.analysis_pages.count()==2
    assert w.report['result']['targets'][0]['four_branches']['branches'][2]['probability']==0
    w.close();app.processEvents()
