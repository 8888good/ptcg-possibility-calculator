import pytest
from src.probability import Target
from src.holding_probability import analyze_holding
from src.holding_presentation import summary, instructions, details
from test_effect_probability import isolated, cid_for, MEGA
from test_advanced import world, E, RIOLU, MEOW, SUN, MOON


def estimate(state, target=MEGA, **kwargs):
    goals = target if isinstance(target,list) else [Target(frozenset({target}))]
    return analyze_holding(state,goals,samples=kwargs.pop('samples',30),**kwargs)


def test_next_checkpoint_does_not_draw_or_reset_first_turn():
    s = isolated({cid_for('lillie'):1}, [MEGA]*3, first=True)
    r = estimate(s)
    assert r['plans'][0]['probability'] == 0
    assert r['event'] == 'held_or_used' and r['next_turn_draws'] == 0
    assert not r['next_turn_actions']
    assert 'next_end' not in r and 'next_start' not in r


def test_two_procedures_are_separate_and_meow_keeps_critical_supporter():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1}, [lillie,E],first=True)
    r = estimate(s,lillie)
    no,yes = r['plans']
    assert no['probability'] == 0 and yes['probability'] == 1
    assert no['meow_uses'] == 0 and yes['meow_uses'] == yes['denominator'] == 30
    assert all(step['kind'] != 'supporter' for ex in yes['examples'] for step in ex['steps'])
    assert all(ex['goals'][0]['held'] == 1 for ex in yes['examples'])


def test_key_once_in_hand_but_placed_on_bench_does_not_count():
    s = isolated({MEOW:1}, [E])
    no,yes = estimate(s,MEOW)['plans']
    assert no['probability'] == 1
    assert yes['meow_uses'] == 30 and yes['probability'] == 1
    assert all(ex['goals'][0]['held']==0 for ex in yes['examples'])


def test_played_key_supporter_is_not_still_counted_in_final_hand():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1}, [lillie,MEGA,MEGA,MEGA])
    goals = [Target(frozenset({lillie})),Target(frozenset({MEGA}))]
    yes = estimate(s,goals)['plans'][1]
    assert yes['probability'] == 1
    for ex in yes['examples']:
        assert any(step['kind']=='supporter' for step in ex['steps'])
        assert ex['goals'][0]['held'] == 0 and ex['goals'][1]['held'] == 3


def test_unknown_prizes_reduce_the_meow_procedure_rate_with_all_trials_in_denominator():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1}, [lillie]+[E]*6,prizes=6)
    no,yes = estimate(s,lillie,samples=1200)['plans']
    assert no['probability']==0 and yes['probability']==pytest.approx(1/7,abs=.03)
    assert yes['denominator'] == yes['meow_uses'] == 1200
    assert yes['successes']/1200 == yes['probability']


@pytest.mark.parametrize('condition',['no_hand','tower','used','full_bench'])
def test_unavailable_meow_is_not_mixed_with_the_no_meow_procedure(condition):
    lillie = cid_for('lillie')
    board = {'active':{RIOLU:1}}
    if condition=='tower':
        tower = next(cid for cid,c in world().deck.cards.items() if c.name=='火箭隊的監視塔')
        board['stadium']={tower:1}
    if condition=='full_bench':
        board.update({'bench1':{SUN:1},'bench2':{SUN:1},'bench3':{'TW-16380':1},'bench4':{MOON:1},'bench5':{MOON:1}})
    s = isolated({} if condition=='no_hand' else {MEOW:1},[lillie,E],board)
    if condition=='used': s.training['abilities_used']={'killer':True}
    no,yes = estimate(s,lillie)['plans']
    assert no['available'] and no['denominator']==30
    assert not yes['available'] and yes['probability'] is None
    assert yes['denominator']==0 and yes['meow_uses']==0 and yes['reason']


def test_fresh_existing_entry_trigger_can_be_used_first():
    lillie = cid_for('lillie')
    s = isolated({},[lillie,E],{'active':{RIOLU:1},'bench1':{MEOW:1}})
    s.training['bench_trigger']={'cid':MEOW,'slot':'bench1','turn':1}
    yes = estimate(s,lillie)['plans'][1]
    assert yes['available'] and yes['probability']==1
    assert yes['examples'][0]['steps'][0]['kind']=='ability'


def test_meow_strategy_can_start_by_drawing_meow_without_initial_ultra_ball():
    lillie=cid_for('lillie')
    s=isolated({E:1},[MEOW,lillie,E,E],{'active':{SUN:1},'bench1':{MOON:1}},first=True)
    no,yes=estimate(s,lillie,samples=100)['plans']
    assert yes['available'] and yes['denominator']==100
    assert .6<yes['probability']<.9
    assert yes['used_probability']==0 and yes['held_probability']==yes['probability']
    assert yes['meow_uses']==yes['successes']
    assert any(ex['steps'][0]['kind']=='ability' and ex['steps'][0]['name']=='月石' for ex in yes['examples'])


def test_ultra_never_discards_even_extra_copies_of_goal_cards():
    from src.effect_probability import Policy
    ball=cid_for('ultra_ball')
    s=isolated({ball:1,MEGA:2,E:1},[MEOW,E,E])
    policy=Policy(s,[Target(frozenset({MEGA}))],'AND',allow_meow=True)
    policy.require_meow=True
    assert policy.action(s) is None  # Only one non-goal card can pay the two-card cost.


def test_saved_hidden_order_never_changes_plan_or_rate_and_input_is_unchanged():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1},[lillie]+[E]*6,prizes=6)
    other = s.clone()
    other.training['deck_order'],other.training['prizes'][0] = [other.training['prizes'][0]],other.training['deck_order'][0]
    other.training['seed'] = 999
    before = s.to_dict()
    assert estimate(s,lillie)==estimate(other,lillie)
    assert s.to_dict()==before
    with pytest.raises(InterruptedError): estimate(s,lillie,cancel=lambda:True)


def test_no_effects_also_does_not_add_a_next_turn_draw(state):
    r = analyze_holding(state,[Target(frozenset({'a'}))],effects=False)
    assert r['plans'][0]['probability']==0 and r['next_turn_draws']==0
    state.zones['hand']['a']=1
    assert analyze_holding(state,[Target(frozenset({'a'}))],effects=False)['plans'][0]['probability']==1


def test_instructions_precede_rate_and_details_do_not_present_success_groups_as_plan_rates():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1},[lillie,E])
    goals = [Target(frozenset({lillie}))]
    r = analyze_holding(s,goals,samples=10)
    html = summary(s,goals,r)
    assert '最後仍持有' in html and '本回合已使用' in html
    assert '成功：結束時持有，或本回合已使用' not in html
    assert '下回合開始、尚未抽牌' in html
    assert '不混在一起' not in html and '最晚下回合結束' not in html
    assert '殺手鐧捕捉' in instructions(r)
    assert '全部試驗' not in instructions(r)
    assert '不加入下回合的正常抽牌' not in details(r) or r['next_turn_draws']==0
    assert '不篩選成功' in details(r)
