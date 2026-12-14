from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import comb
from pathlib import Path
import json,random
import pytest
from src.importers import import_text
from src.probability import Target
from src.sequence_probability import explicit_routes
from src.effect_probability import sample_world
from src.training import apply_effect,eligible_targets,finish_ultra_search
from src.advanced_effects import play_hand_to_slot,use_ability
from test_effect_probability import isolated,cid_for
from test_advanced import E,RIOLU,MOON,SUN,MEOW

LILLIE = 'TW-14019'


def screenshot():
    return import_text((Path(__file__).parents[1]/'examples/screenshot-lillie-1.2.json').read_text(encoding='utf-8'))


def routes(s=None,context=None):
    return explicit_routes(s or screenshot(),Target(frozenset({LILLIE})),context or {'turn':1,'first_player':False,'supporter_used':False})


def test_screenshot_exact_probabilities_include_joint_prize_failures_and_explicit_cost():
    s = screenshot()
    assert s.deck_size()==46 and sum(s.pool().values())==52
    a,b = routes(s)
    expected = Fraction(46,52)-Fraction(comb(47,2),comb(52,6))
    assert Fraction(a['exact_fraction'])==expected==Fraction(383157,433160)
    assert Fraction(b['exact_fraction'])==Fraction(1357,6188)
    assert a['playable_probability']==a['probability']
    assert b['playable_probability']==b['probability']
    assert a['cost']=={'TW-17182':1,'TW-14200':1}
    assert b['draws']==3 and b['final_deck_size']==42
    assert a['final_deck_size']==44
    assert s.training is None  # image reconstruction never invents real hidden identities


def test_gong_moon_joint_formula_matches_exhaustive_small_prize_and_draw_worlds():
    hidden = [MOON,MOON,LILLIE,LILLIE,E,E,E,E]
    s = isolated({cid_for('gong'):1,E:1},hidden,{'active':{SUN:1},'bench1':{RIOLU:1}},prizes=2)
    b = routes(s)[1]
    expected = Fraction()
    for prizes in combinations(range(8),2):
        deck = [i for i in range(8) if i not in prizes]
        moon = next((i for i in deck if hidden[i]==MOON),None)
        if moon is None: continue
        deck.remove(moon)
        good = sum(any(hidden[i]==LILLIE for i in draw) for draw in combinations(deck,3))
        expected += Fraction(good,comb(len(deck),3)*comb(8,2))
    assert Fraction(b['exact_fraction'])==expected


@pytest.mark.parametrize('blocked',['first','used'])
def test_holding_and_can_play_this_turn_are_distinct(blocked):
    context = {'turn':1,'first_player':blocked=='first','supporter_used':blocked=='used'}
    for route in routes(context=context):
        assert route['probability']>0
        assert route['playable_probability']==0 and route['supporter_slot_probability']==0


def test_lillie_needs_cards_to_draw_or_return_in_addition_to_a_free_supporter_slot():
    s = isolated({cid_for('ultra_ball'):1,E:1,'TW-17182':1},[MEOW,LILLIE])
    a = routes(s)[0]
    assert a['probability']==1 and a['supporter_slot_probability']==1
    assert a['final_hand_size']==1 and a['final_deck_size']==0
    assert a['playable_probability']==0


@pytest.mark.parametrize('blocked',['sun','energy','moon_used','meow_used','bench'])
def test_exact_routes_reject_missing_or_consumed_resources(blocked):
    s = screenshot()
    context = {'turn':1,'first_player':False,'supporter_used':False}
    index = 1
    if blocked=='sun':
        s.battlefield['active']={RIOLU:1}
        s.zones['board']={RIOLU:2}
    elif blocked=='energy': s.zones['hand'][E]=0
    elif blocked=='moon_used': context['abilities_used']={'moon_cycle':True}
    elif blocked=='meow_used':
        context['abilities_used']={'killer':True}
        index=0
    else:
        for slot,cid in [('bench2',SUN),('bench3',RIOLU),('bench4',MOON),('bench5',MOON)]:
            s.battlefield[slot]={cid:1}
            s.zones['board'][cid]=s.zones['board'].get(cid,0)+1
    s.validate()
    route = routes(s,context)[index]
    assert not route['available'] and route['probability'] is None and route['reason']


def test_known_prized_meow_is_not_treated_as_an_accessible_deck_card():
    s = screenshot()
    s.zones['prize'][MEOW]=1
    s.unknown_prizes=5
    assert not routes(s)[0]['available']


def test_insufficient_ultra_cost_and_cancel_are_checked():
    s = screenshot()
    s.zones['hand']={cid_for('ultra_ball'):1,E:1}
    assert not routes(s)[0]['available']
    with pytest.raises(InterruptedError):
        explicit_routes(screenshot(),Target(frozenset({LILLIE})),cancel=lambda:True)


def test_exact_gong_moon_probability_agrees_with_actual_card_engine_execution():
    s = screenshot()
    b = routes(s)[1]
    rng = random.Random(431)
    successes=0
    before = s.to_dict()
    for _ in range(700):
        w = sample_world(s,rng,{'turn':1,'first_player':False,'supporter_used':False})
        w = apply_effect(w,b['card_id'],defer_search=True)
        candidates = eligible_targets(w,'gong')
        moon = next((cid for cid in b['resource_ids'] if cid in candidates),None)
        w = finish_ultra_search(w,moon)
        if moon is None: continue
        w = play_hand_to_slot(w,moon,b['slot'])
        w = use_ability(w,b['slot'],b['energy_id'])
        successes += w.zones['hand'].get(LILLIE,0)>0
        assert not w.training['supporter_used']
    assert successes/700==pytest.approx(b['probability'],abs=.045)
    assert s.to_dict()==before


def test_other_supporter_routes_do_not_claim_full_card_playability():
    s = screenshot()
    boss = next(cid for cid,c in s.deck.cards.items() if c.name=='老大的指令')
    for route in explicit_routes(s,Target(frozenset({boss}))):
        assert route['available'] and route['playability_verified']
        assert route['playable_probability'] == route['probability']
        assert '對手場面' in route['supporter_note']


def test_gui_automatically_shows_the_two_exact_screenshot_routes(tmp_path):
    import time
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow(tmp_path/'exact-route-ui.db')
    w.analysis_model.setCurrentIndex(0)
    w.commit(screenshot())
    w.samples.setValue(100)
    w.targets = [Target(frozenset({LILLIE}))]
    w.start_analysis()
    deadline = time.monotonic()+60
    while w.thread is not None and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    assert w.thread is None and w.report
    from src.version import APP_VERSION
    assert w.report['app_version']==APP_VERSION
    assert not hasattr(w,'result_tabs')
    from src.order_presentation import visible_orders
    for plan in w.report['result']['overall']['plans']:
        visible=visible_orders(plan)
        assert visible
        if len(visible)>1:
            assert '特性優先' in w.desktop_layout.strategy_steps.toPlainText() and '支援者優先' in w.desktop_layout.strategy_steps.toPlainText()
        elif visible[0].get('merged_order'):
            assert len({order['execution_fingerprint'] for order in plan['orders'] if order['probability']>0})==1
            assert visible[0]['title'] in w.desktop_layout.strategy_steps.toPlainText()
    assert '戰鬥鑼' in w.desktop_layout.strategy_steps.toPlainText()
    assert '手牌：' not in w.desktop_layout.strategy_steps.toPlainText()
    assert w.desktop_layout.statistics.rules_fold.button.text()=='分析說明與限制'
    assert '所有試驗都納入機率' in w.analysis_rules_view.toPlainText()
    text = w.desktop_layout.strategy_steps.toPlainText()
    assert '88.4562%' in text and '21.9295%' in text
    assert '另棄2張非關鍵卡' in text
    assert '裁判 ×1' not in text and '戰鬥鑼 ×1' not in text
    w.close()
    app.processEvents()
