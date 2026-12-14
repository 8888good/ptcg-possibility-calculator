import pytest
from src.acquisition_probability import analyze_acquisition
from src.acquisition_presentation import summary
from src.probability import Target
from test_effect_probability import isolated, cid_for, MEGA
from test_advanced import world, E, RIOLU, MOON, SUN, MEOW


def card_id(name):
    return next(cid for cid,c in world().deck.cards.items() if c.name==name)


def estimate(state,cid=MEGA,**kwargs):
    goals = cid if isinstance(cid,list) else [Target(frozenset({cid}))]
    return analyze_acquisition(state,goals,samples=kwargs.pop('samples',20),**kwargs)


def method(result,ident,index=0):
    return next(m for m in result['targets'][index]['methods'] if m['id']==ident)


def test_pokemon_search_and_draw_are_separate_and_pay_costs():
    ball = cid_for('ultra_ball')
    r = estimate(isolated({ball:1,E:2},[MEGA]))
    assert r['targets'][0]['types']==['寶可夢']
    assert method(r,'draw_only')['probability']==0
    assert method(r,'search_without_meow')['probability']==1
    assert all(step['kind']!='supporter' for ex in method(r,'search_without_meow')['examples'] for step in ex['steps'])
    insufficient = estimate(isolated({ball:1,E:1},[MEGA]))
    assert method(insufficient,'search_without_meow')['probability']==0


def test_search_scope_cannot_treat_every_pokemon_as_a_pokepad_target():
    r = estimate(isolated({cid_for('pokepad'):1},[MEGA,E]))
    search = method(r,'search_without_meow')
    assert search['probability']==0 and '寶可平板' not in search['sources']
    r = estimate(isolated({cid_for('gong'):1},[RIOLU,E]),RIOLU)
    assert method(r,'search_without_meow')['probability']==1


@pytest.mark.parametrize('name,kind',[('力量蛋白飲','物品'),('氣球','道具'),('火箭隊的監視塔','競技場')])
def test_trainer_categories_draw_without_inventing_unimplemented_search(name,kind):
    cid = card_id(name)
    r = estimate(isolated({cid_for('lillie'):1},[cid,E]),cid)
    assert r['targets'][0]['types']==[kind]
    assert method(r,'draw_only')['probability']==1
    search = method(r,'search_without_meow')
    assert not search['available'] and search['probability'] is None and search['reason']


@pytest.mark.parametrize('status',['free','used','first'])
def test_supporter_draw_from_moon_respects_remaining_supporter_allowance(status):
    boss = card_id('老大的指令')
    s = isolated({E:1},[boss,E,E],{'active':{RIOLU:1},'bench1':{MOON:1},'bench2':{SUN:1}},first=status=='first')
    if status=='used': s.training['supporter_used']=True
    r = estimate(s,boss)
    draw = method(r,'draw_only')
    assert draw['probability']==1
    assert draw['supporter_slot_probability']==0
    assert draw['used_probability']==(1 if status=='free' else 0)
    if status!='free': assert draw['supporter_blockers']


def test_drawing_key_supporter_with_lillie_uses_up_the_supporter_slot():
    boss = card_id('老大的指令')
    r = estimate(isolated({cid_for('lillie'):1},[boss,E]),boss)
    draw = method(r,'draw_only')
    assert draw['probability']==1 and draw['supporter_slot_probability']==0
    assert draw['supporter_blockers']=={'本回合已使用支援者':20}


@pytest.mark.parametrize('status',['free','used','first'])
def test_meow_search_does_not_spend_supporter_slot_but_first_turn_and_prior_use_still_block_it(status):
    lillie = cid_for('lillie')
    s = isolated({MEOW:1},[lillie,E],first=status=='first')
    if status=='used': s.training['supporter_used']=True
    r = estimate(s,lillie)
    search = method(r,'search_meow')
    assert search['probability']==1 and search['meow_uses']==20
    assert search['supporter_slot_probability']==0
    assert search['used_probability']==(1 if status=='free' else 0)
    assert method(r,'draw_only')['probability']==0
    assert method(r,'search_without_meow')['probability'] is None


def test_search_can_chain_ultra_ball_to_meow_without_a_random_draw():
    boss = card_id('老大的指令')
    s = isolated({cid_for('ultra_ball'):1,E:2},[MEOW,boss,E])
    r = estimate(s,boss)
    search = method(r,'search_meow')
    assert search['probability']==1 and search['meow_uses']==20
    assert method(r,'draw_only')['probability']==0
    for ex in search['examples']:
        assert any(step.get('name')=='高級球' for step in ex['steps'])
        assert not any(step['kind']=='supporter' or step.get('drawn') for step in ex['steps'])


def test_night_stretcher_recovery_is_not_labeled_draw_or_deck_search():
    r = estimate(isolated({cid_for('stretcher'):1},[E]))
    assert method(r,'draw_only')['probability']==0
    assert method(r,'search_without_meow')['probability']==0
    assert r['overall']['plans'][0]['probability']==1


def test_no_next_turn_draw_and_already_held_needs_no_acquisition():
    r = estimate(isolated({},[MEGA]))
    assert r['next_turn_draws']==0 and not r['next_turn_actions']
    assert method(r,'draw_only')['probability']==0
    held = estimate(isolated({MEGA:1},[E]))
    assert held['targets'][0]['already_satisfied']
    assert all(m['probability'] is None for m in held['targets'][0]['methods'])


def test_joint_and_or_results_are_simulated_instead_of_multiplying_individual_rates():
    boss = card_id('老大的指令')
    s = isolated({E:1},[MEGA,boss,E,E],{'active':{RIOLU:1},'bench1':{MOON:1},'bench2':{SUN:1}})
    goals = [Target(frozenset({MEGA})),Target(frozenset({boss}))]
    r = estimate(s,goals,samples=400)
    assert method(r,'draw_only',0)['probability']==pytest.approx(.75,abs=.08)
    assert method(r,'draw_only',1)['probability']==pytest.approx(.75,abs=.08)
    assert r['overall']['plans'][0]['probability']==pytest.approx(.5,abs=.08)
    assert estimate(s,goals,samples=20,mode='OR')['overall']['plans'][0]['probability']==1


def test_supporter_output_distinguishes_holding_from_allowance_and_full_card_conditions():
    boss = card_id('老大的指令')
    s = isolated({cid_for('lillie'):1},[boss,E])
    goals = [Target(frozenset({boss}))]
    r = estimate(s,boss)
    text = summary(s,goals,r)
    assert '上手且本回合仍有支援者次數' in text
    from src.acquisition_presentation import rules
    assert '外部使用條件依設定一律視為成立' not in text
    assert '外部使用條件' in rules(r)
    assert '本回合已使用支援者' in text
    assert '不使用喵喵ex' in text and '靠檢索（使用喵喵ex）' not in text


def test_hidden_saved_world_does_not_influence_typed_methods_or_mutate_the_input():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1},[lillie]+[E]*6,prizes=6)
    other = s.clone()
    other.training['deck_order'],other.training['prizes'][0]=[other.training['prizes'][0]],other.training['deck_order'][0]
    other.training['seed']=222
    before = s.to_dict()
    assert estimate(s,lillie)==estimate(other,lillie)
    assert s.to_dict()==before
    with pytest.raises(InterruptedError): estimate(s,lillie,cancel=lambda:True)
