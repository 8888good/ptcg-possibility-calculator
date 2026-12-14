import random
from src.effect_probability import Policy, sample_world
from src.holding_probability import analyze_holding
from src.holding_presentation import instructions
from src.probability import Target
from test_effect_probability import isolated, cid_for, MEGA
from test_advanced import E, MOON, SUN


def scenario():
    return isolated({cid_for('lillie'):1},[E]*8+[MEGA]*3+[cid_for('ultra_ball')]+[MOON]*2+[SUN]*2)


def test_decisions_react_to_draws_and_explain_actual_cost_and_next_action():
    state=scenario()
    result=analyze_holding(state,[Target(frozenset({MEGA}))],samples=150,seed=11)
    plan=result['plans'][0]
    nodes=plan['branches']['nodes']
    assert any('莉莉艾' in o['text'] for n in nodes for o in n['outcomes'])
    assert any('持有或成功使用' in o['text'] for n in nodes for o in n['outcomes'])
    assert any('高級球' in o['text'] and '另外棄掉' in o['text'] for n in nodes for o in n['outcomes'])
    assert all(n['condition'].startswith('手牌：') and n['reason'] for n in nodes)
    text=instructions(result)
    assert '先使用支援者' in text
    assert '接下來依結果分支' in text
    assert '手牌：' not in text and '選擇原因：' not in text
    assert '另棄2張非關鍵卡' in text and '另外棄掉' not in text
    assert plan['denominator']==150
    assert plan['probability']==plan['successes']/150


def test_decision_does_not_inspect_hidden_order_or_prize_identity():
    state=scenario()
    a=sample_world(state,random.Random(1))
    b=a.clone()
    b.training['deck_order'].reverse()
    policy=Policy(state,[Target(frozenset({MEGA}))],'AND',allow_meow=False)
    assert policy.action(a)==policy.action(b)


def test_failed_trials_remain_in_branch_report_and_success_denominator():
    state=isolated({E:1},[MEGA]+[E]*4,{'active':{SUN:1},'bench1':{MOON:1}})
    result=analyze_holding(state,[Target(frozenset({MEGA}))],samples=100)
    plan=result['plans'][0]
    root=plan['branches']['nodes'][0]
    assert root['visits']==100
    assert 0 < root['successes'] < root['visits']
    assert plan['successes']==root['successes']
    assert '未達成目標' in instructions(result)


def test_setup_uses_cheaper_gong_and_does_not_search_for_duplicate_moon():
    ball,gong=cid_for('ultra_ball'),cid_for('gong')
    state=isolated({ball:1,gong:1,E:2},[MOON,E],{'active':{SUN:1}})
    policy=Policy(state,[Target(frozenset({MEGA}))],'AND',allow_meow=False)
    assert policy.action(state)==('search',gong,{})
    final,_,_=policy.run(state)
    # The moon is set up and the cycle is used, preserving the unneeded ball.
    assert final.zones['hand'].get(ball)==1
    assert final.training['abilities_used'].get('moon_cycle')
