from collections import Counter
import pytest
from src.achievement import format_methods
from src.effect_probability import analyze_effects
from src.probability import analyze, Target
from test_effect_probability import isolated, cid_for, MEGA
from test_advanced import E, RIOLU, MOON, SUN


def estimate(state, goals=None, **kwargs):
    return analyze_effects(state, goals or [Target(frozenset({MEGA}))], samples=40, **kwargs)


def test_search_route_records_paid_cost_and_target():
    ball = cid_for('ultra_ball')
    r = estimate(isolated({ball:1, E:2}, [MEGA]))
    route = r['routes']['current']['examples'][0]
    step = route['steps'][0]
    assert step['kind'] == 'search' and step['card_id'] == ball
    assert [(c['card_id'],c['count']) for c in step['cost']] == [(E,2)]
    assert [(c['card_id'],c['count']) for c in step['gained']] == [(MEGA,1)]
    assert route['goals'][0]['satisfied']
    assert '棄掉' in step['text'] and '檢索' in step['text']


def test_draw_example_preserves_energy_discard_and_drawn_copies():
    board = {'active':{RIOLU:1},'bench1':{MOON:1},'bench2':{SUN:1}}
    r = estimate(isolated({E:1}, [MEGA,E,E], board))
    step = r['routes']['current']['examples'][0]['steps'][0]
    assert step['kind'] == 'ability'
    assert [(c['card_id'],c['count']) for c in step['cost']] == [(E,1)]
    assert {c['card_id']:c['count'] for c in step['drawn']} == {MEGA:1,E:2}


def test_next_turn_route_and_conditional_denominator():
    lillie = cid_for('lillie')
    r = estimate(isolated({lillie:1}, [MEGA]*3, first=True), [Target(frozenset({MEGA}),2)])
    assert not r['routes']['current']['examples']
    assert not r['routes']['next_start']['examples']
    route = r['routes']['next_end']['examples'][0]
    assert route['steps'][0]['phase'] == 'next_start'
    assert route['steps'][0]['kind'] == 'draw'
    assert route['steps'][1]['phase'] == 'next_end'
    assert route['steps'][1]['kind'] == 'supporter'
    assert r['routes']['next_given_failure']['denominator'] == 40
    assert r['routes']['next_given_failure']['examples'][0]['probability'] == 1


def test_already_achieved_is_not_presented_as_needing_a_draw():
    r = estimate(isolated({MEGA:1}, [E]), current_draws=1)
    assert r['routes']['current']['examples'][0]['steps'][0]['kind'] == 'already_in_hand'
    assert r['routes']['next_given_failure']['denominator'] == 0
    assert '沒有失敗樣本' in format_methods(r)


def test_route_counts_conserve_probability_and_examples_are_not_promises():
    s = isolated({cid_for('pokepad'):1}, [MOON]+[E]*6, prizes=6)
    r = estimate(s, [Target(frozenset({MOON}))])
    for horizon, summary in r['routes'].items():
        assert sum(e['count'] for e in summary['examples'])+summary['other_successes'] == summary['total_successes']
        if summary['denominator']:
            assert summary['total_successes']/summary['denominator'] == pytest.approx(r[horizon])
    assert '不保證' in format_methods(r)
    assert '並非事先選定此路線的成功率' in r['routes_note']


def test_no_success_examples_and_pure_draw_requirements_are_explicit():
    s = isolated({}, [E])
    r = estimate(s)
    assert all(not group['examples'] for group in r['routes'].values())
    assert '沒有成功樣本' in format_methods(r)
    exact = analyze(s, [Target(frozenset({MEGA}),2)], 0, 1)
    assert exact['draw_methods']['requirements'][0]['missing'] == 2
    assert exact['draw_methods']['plans']['next_end'] is None
    text = format_methods(exact)
    assert '尚缺 2 張' in text and '牌庫不足' in text
    assert '不發動物品' in text
