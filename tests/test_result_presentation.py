from html import unescape
from src.result_presentation import render_summary, format_simple_methods, percent
from src.probability import Target, analyze
from src.effect_probability import analyze_effects
from test_effect_probability import isolated, cid_for, MEGA
from test_advanced import E


def test_summary_uses_two_times_and_separates_technical_details():
    s = isolated({cid_for('ultra_ball'):1,E:2}, [MEGA])
    targets = [Target(frozenset({MEGA}))]
    r = analyze_effects(s, targets, samples=10)
    summary = render_summary(s, targets, r)
    assert '這回合結束前拿到' in summary and '最晚下回合結束前拿到' in summary
    assert '兩個數字不能相加' in summary
    assert '95%' not in summary and 'public-greedy' not in summary
    methods = format_simple_methods(r)
    assert '高級球' in methods and '丟棄' in methods and '基本鬥能量' in methods
    assert '分母' not in methods and '占全部試驗' not in methods


def test_zero_estimate_is_not_presented_as_impossible():
    s = isolated({}, [E])
    r = analyze_effects(s, [Target(frozenset({MEGA}))], samples=10)
    assert '不代表一定拿不到' in render_summary(s, [Target(frozenset({MEGA}))], r)
    assert '沒有找到成功做法' in format_simple_methods(r)
    assert percent(.0001) == '低於 0.1%'
    assert percent(None) == '無法計算'


def test_normal_draw_mode_has_no_unsupported_extra_draw_plan():
    s = isolated({}, [MEGA,E])
    targets = [Target(frozenset({MEGA}))]
    r = analyze(s, targets)
    summary = render_summary(s, targets, r)
    assert '50.0%' in summary and '正常抽 1 張' in summary
    assert '不使用卡牌效果' in summary
    assert '這回合：只檢查目前手牌' in format_simple_methods(r)


def test_goal_names_are_escaped_and_or_is_explained(state):
    from dataclasses import replace
    state.deck.cards['a'] = replace(state.deck.cards['a'], name='<b>卡牌 & 名稱</b>')
    target = [Target(frozenset({'a'}))]
    r = analyze(state,target,mode='OR')
    html = render_summary(state,target,r)
    assert '&lt;b&gt;卡牌 &amp; 名稱&lt;/b&gt;' in html
    assert '任一項即可' in html
