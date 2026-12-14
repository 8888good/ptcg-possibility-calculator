import json,random
from pathlib import Path
from collections import Counter,defaultdict
import pytest
from src.models import GameState
from src.effect_probability import sample_world
from src.zone_effects import begin,finish,choices,use_zone_ability,ability_status
from src.advanced_effects import validate_search_catalogue,profile
from src.training import apply_effect,begin_turn

FIXTURE=Path(__file__).parents[1]/'examples/grass-zone-deck.json'
def cid(name):
    return next(c['card_id'] for c in json.loads(FIXTURE.read_text(encoding='utf-8'))['deck']['cards'] if c['name']==name)
E='basic-energy:草'
def world(hand,hidden,board=None,ko=False,turn=2):
    state=GameState.from_dict(json.loads(FIXTURE.read_text(encoding='utf-8')))
    state.training=None;state.unknown_prizes=0;state.known_deck_counts={}
    state.zones={zone:{} for zone in state.zones}
    state.battlefield=board or {'active':{cid('菊草葉'):1},**{f'bench{i}':{} for i in range(1,6)},'stadium':{}}
    for slot in ('active','bench1','bench2','bench3','bench4','bench5','stadium'):state.battlefield.setdefault(slot,{})
    state.zones['board']=dict(sum((Counter(v) for v in state.battlefield.values()),Counter()))
    state.zones['hand']=hand.copy();pool=Counter(hidden)
    state.zones['discard']={k:q-hand.get(k,0)-pool[k]-state.zones['board'].get(k,0) for k,q in state.deck.counts.items()}
    state.validate();state=sample_world(state,random.Random(4),{'turn':turn,'first_player':False,'own_knocked_out_last_turn':ko})
    progress=state.training['goal_progress'];tokens=defaultdict(list)
    for token in progress['deck']:tokens[progress['cards'][token]].append(token)
    progress['deck']=[tokens[k].pop() for k in hidden];state.training['deck_order']=hidden.copy()
    return state


def test_pokepad_verified_non_rule_box_versions():
    state=world({},[E])
    validate_search_catalogue(state,'pokepad')
    assert profile(state.deck.cards[cid('大竺葵')])['has_rule_box'] is False
    assert profile(state.deck.cards[cid('時拉比')])['has_rule_box'] is False


def test_bug_sees_only_top_seven_and_pays_before_selection():
    target=cid('大竺葵');bug=cid('捕蟲組合')
    state=world({bug:1},[E]*7+[target]);old=state.to_dict()
    pending=begin(state,bug)
    assert state.to_dict()==old and pending.zones['hand'][bug]==0
    assert target not in choices(pending) and choices(pending)[E]==7
    assert set(pending.training['goal_progress']['deck'][:7])<=set(pending.training['goal_progress']['not_prize'])
    with pytest.raises(ValueError):finish(pending,[target])
    with pytest.raises(ValueError):finish(pending,[E]*3)
    done=finish(pending,[E,E]);assert done.zones['hand'][E]==2 and done.deck_size()==6
    assert not done.known_deck_counts  # Looking at seven is not a full-deck observation.


def test_dawn_stage_limits_supporter_and_cancel_keep_paid_cost():
    dawn=cid('小光');basic=cid('啃果蟲');one=cid('裹蜜蟲');two=cid('蜜集大蛇ex')
    state=world({dawn:1},[basic,one,two,E])
    pending=begin(state,dawn)
    with pytest.raises(ValueError):finish(pending,[basic,E])
    done=finish(pending,[basic,one,two]);assert sum(done.zones['hand'].values())==3
    assert done.training['supporter_used'] and done.known_deck_counts
    cancelled=finish(pending,[]);assert cancelled.training['supporter_used'] and cancelled.zones['hand'][dawn]==0
    pending2=world({dawn:1},[basic,E],turn=1);pending2.training['first_player']=True
    with pytest.raises(ValueError):begin(pending2,dawn)


def test_energy_recovery_and_lana_filters():
    energy=cid('能量回收');lana=cid('水蓮的照顧');oger=cid('厄鬼椪 碧草面具ex');normal=cid('大竺葵')
    state=world({energy:1},[E]);pending=begin(state,energy)
    done=finish(pending,[E,E]);assert done.zones['hand'][E]==2
    state=world({lana:1},[E]);pending=begin(state,lana)
    assert normal in choices(pending) and oger not in choices(pending)
    with pytest.raises(ValueError):finish(pending,[oger])
    done=finish(pending,[normal,E,E]);assert done.zones['hand'][normal]==1 and done.training['supporter_used']


def test_knockout_flag_gates_bird_shared_limit_and_stamp_own_side_only():
    bird=cid('吉雉雞ex');stamp=cid('不公印章')
    state=world({stamp:1},[E]*7,{'active':{bird:1}})
    with pytest.raises(ValueError):use_zone_ability(state,'active')
    with pytest.raises(ValueError):begin(state,stamp)
    state.training['own_knocked_out_last_turn']=True
    drawn=use_zone_ability(state,'active');assert sum(drawn.zones['hand'].values())==4
    with pytest.raises(ValueError):use_zone_ability(drawn,'active')
    result=begin(state,stamp);assert sum(result.zones['hand'].values())==5
    assert not result.training['supporter_used'] and result.unknown_prizes==state.unknown_prizes
    drawn.turn_conditions['own_knocked_out_last_turn']=True
    next_turn=begin_turn(drawn);assert next_turn.training['own_knocked_out_last_turn'] is False
    assert next_turn.turn_conditions['own_knocked_out_last_turn'] is False


def test_teal_is_per_physical_pokemon_and_does_not_consume_normal_attachment():
    oger=cid('厄鬼椪 碧草面具ex');goal=cid('莉莉艾的決意')
    state=world({E:2},[goal,goal,E],{'active':{oger:1},'bench1':{oger:1}})
    first=use_zone_ability(state,'active',E)
    assert first.battlefield['active'][E]==1 and not first.training.get('energy_attached',False)
    with pytest.raises(ValueError):use_zone_ability(first,'active',E)
    second=use_zone_ability(first,'bench1',E);assert second.battlefield['bench1'][E]==1
    assert len([key for key in second.training['abilities_used'] if key.startswith('teal:')])==2


def test_hydrapple_attachment_can_target_another_own_pokemon_without_drawing():
    hydra=cid('蜜集大蛇ex');oger=cid('厄鬼椪 碧草面具ex')
    state=world({E:1},[],{'active':{hydra:1},'bench1':{oger:1}})
    result=use_zone_ability(state,'active',E,'bench1')
    assert result.battlefield['bench1'][E]==1 and result.zones['hand'][E]==0
    assert not result.training.get('energy_attached',False)


def test_teal_cannot_refresh_by_moving_to_an_empty_slot():
    oger=cid('厄鬼椪 碧草面具ex')
    state=world({E:2},[cid('小光'),E],{'active':{cid('菊草葉'):1},'bench1':{oger:1}})
    used=use_zone_ability(state,'bench1',E)
    used.battlefield['bench2']=used.battlefield['bench1'];used.battlefield['bench1']={}
    assert ability_status(used,'bench2')
    with pytest.raises(ValueError):use_zone_ability(used,'bench2',E)


def test_teal_can_attach_when_deck_empty_without_inventing_draw():
    oger=cid('厄鬼椪 碧草面具ex')
    state=world({E:1},[],{'active':{oger:1}})
    new=use_zone_ability(state,'active',E)
    assert sum(new.zones['hand'].values())==0 and new.battlefield['active'][E]==1


def test_bug_observed_copies_cannot_be_resampled_into_hidden_prizes():
    bug=cid('捕蟲組合');state=world({bug:1},[E]*7+[cid('大竺葵'),E,E])
    state.unknown_prizes=2
    state.training['prizes']=state.training['deck_order'][-2:];state.training['deck_order']=state.training['deck_order'][:-2]
    p=state.training['goal_progress'];p['prizes']=p['deck'][-2:];p['deck']=p['deck'][:-2]
    new=finish(begin(state,bug),[E])
    observed=set(new.training['goal_progress']['not_prize'])
    for seed in range(20):
        sampled=sample_world(new,random.Random(seed))
        assert not observed.intersection(sampled.training['goal_progress']['prizes'])


def test_ko_buttons_sync_persist_and_invalidate(tmp_path):
    from PySide6.QtWidgets import QApplication
    from src.ui import MainWindow
    app=QApplication.instance() or QApplication([]);w=MainWindow(tmp_path/'ko.db')
    w.commit(world({},[E]));w.report={'old':True}
    w.ko_button.click();assert w.analysis_ko_button.isChecked() and w.analysis_stale and w.report == {'old':True}
    loaded=GameState.from_dict(w.state.to_dict());assert loaded.training['own_knocked_out_last_turn']
    w.undo();assert not w.ko_button.isChecked()
    w.redo();assert w.analysis_ko_button.isChecked()
    w.close();app.processEvents()


def test_new_effects_are_in_probability_not_only_manual_actions():
    from src.acquisition_probability import analyze_acquisition
    from src.probability import Target
    target=cid('大竺葵');goal=[Target(frozenset({target}))]
    for name in ('捕蟲組合','小光'):
        state=world({cid(name):1},[target,E,E,E])
        r=analyze_acquisition(state,goal,samples=10)
        assert r['overall']['plans'][0]['probability']==1
        assert r['targets'][0]['methods'][1]['probability']==1
    state=world({E:1},[target,E,E,E],{'active':{cid('厄鬼椪 碧草面具ex'):1}})
    assert 0<analyze_acquisition(state,goal,samples=80)['overall']['plans'][0]['probability']<1
    bird=world({},[target,E,E,E],{'active':{cid('吉雉雞ex'):1}})
    assert analyze_acquisition(bird,goal,samples=10)['overall']['plans'][0]['probability']==0
    bird.training['own_knocked_out_last_turn']=True
    assert .5<analyze_acquisition(bird,goal,samples=80)['overall']['plans'][0]['probability']<1


def test_multi_pick_updates_missing_goals_and_completes_instead_of_setup():
    from src.effect_probability import Policy
    from src.probability import Target
    from src.zone_effects import resolve_for_policy
    from src.goal_progress import fulfilled
    bug=cid('捕蟲組合');a=cid('啃果蟲');b=cid('菊草葉');oger=cid('厄鬼椪 碧草面具ex')
    state=world({bug:1,E:2},[a,a,b,oger,E,E,E])
    targets=[Target(frozenset({k})) for k in (a,b)]
    policy=Policy(state,targets,'AND',allow_meow=False)
    done=resolve_for_policy(state,bug,policy)
    assert fulfilled(done,targets) and done.zones['hand'][a]==done.zones['hand'][b]==1
    assert not done.zones['hand'].get(oger,0)
    assert state.zones['hand']=={bug:1,E:2}  # Selection views never mutate the input.


def test_multi_pick_does_not_take_already_satisfied_target_twice():
    from src.effect_probability import Policy
    from src.probability import Target
    from src.zone_effects import resolve_for_policy
    bug=cid('捕蟲組合');a=cid('啃果蟲');b=cid('菊草葉')
    state=world({bug:1},[a,a,b,E,E,E,E])
    policy=Policy(state,[Target(frozenset({a})),Target(frozenset({b}),2)],'AND',allow_meow=False)
    done=resolve_for_policy(state,bug,policy)
    assert done.zones['hand'][a]==done.zones['hand'][b]==1


def test_required_meow_route_uses_its_only_ball_for_meow():
    from src.effect_probability import Policy
    from src.probability import Target
    ball=cid('高級球');meow=cid('喵喵ex');lillie=cid('莉莉艾的決意')
    a=cid('啃果蟲');b=cid('菊草葉')
    state=world({ball:1,E:2},[meow,lillie,a,b,E])
    policy=Policy(state,[Target(frozenset({k})) for k in (lillie,a,b)],'AND')
    policy.require_meow=True
    action=policy.action(state)
    assert action[0]=='search' and action[1]==ball
    paid=apply_effect(state,ball,discard=action[2],defer_search=True)
    done=policy.search(paid)
    assert done.zones['hand'][meow]==1 and not done.zones['hand'].get(a,0)
    assert policy.action(done)==('place',meow,'bench1')


def test_draw_setup_requires_spare_energy_and_reserves_available_sources():
    from src.effect_probability import Policy
    from src.probability import Target
    from src.zone_effects import use_zone_ability
    oger=cid('厄鬼椪 碧草面具ex');a=cid('啃果蟲');b=cid('菊草葉')
    state=world({E:2},[cid('不公印章'),a,b,oger],{'active':{oger:1}})
    policy=Policy(state,[Target(frozenset({k})) for k in (a,b)],'AND',allow_meow=False)
    assert policy.value(state,oger)>policy.value(state,a)
    state.zones['hand'][E]=1  # Compare visible utility only; no hidden-deck access.
    assert policy.value(state,oger)<policy.value(state,a)
    state.zones['hand'][E]=2
    used=use_zone_ability(state,'active',E)
    # The existing Ogerpon is now spent; one remaining energy can power a new one.
    assert policy.value(used,oger)>policy.value(used,b)


def test_required_meow_beats_goal_ogerpon_with_draw_setup_bonus():
    from src.effect_probability import Policy
    from src.probability import Target
    ball=cid('高級球');meow=cid('喵喵ex');oger=cid('厄鬼椪 碧草面具ex');lillie=cid('莉莉艾的決意')
    state=world({ball:1,E:2},[meow,oger,lillie,E])
    policy=Policy(state,[Target(frozenset({k})) for k in (oger,lillie)],'AND')
    policy.require_meow=True
    assert policy.value(state,oger)>policy.value(state,meow)  # The old numeric priority failed here.
    trace=[];policy.run(state,trace=trace)
    assert trace[0]['gained'][0]['card_id']==meow
    assert any(step['kind']=='ability' and step['name']=='喵喵ex' for step in trace)


def test_paid_meow_search_does_not_take_unrelated_pokemon_when_meow_absent():
    from src.acquisition_probability import AcquisitionPolicy
    from src.probability import Target
    ball=cid('高級球');a=cid('啃果蟲');one=cid('裹蜜蟲');lillie=cid('莉莉艾的決意')
    state=world({ball:1,E:2},[a,one,E])
    policy=AcquisitionPolicy(state,[Target(frozenset({lillie}))],'search',True)
    paid=apply_effect(state,ball,discard={E:2},defer_search=True)
    done=policy.search(paid)
    assert not sum(done.zones['hand'].values()) and len(done.training['deck_order'])==3
    assert done.zones['discard'][ball]>=1 and done.known_deck_counts


def test_spent_teal_does_not_request_energy_or_waste_bug_for_energy():
    from src.effect_probability import Policy
    from src.probability import Target
    oger=cid('厄鬼椪 碧草面具ex');bug=cid('捕蟲組合');lillie=cid('莉莉艾的決意')
    state=world({E:1,bug:1},[cid('不公印章')]+[E]*7+[lillie],{'active':{oger:1}})
    state=use_zone_ability(state,'active',E)
    policy=Policy(state,[Target(frozenset({lillie}))],'AND',allow_meow=False)
    assert policy.teal_resources(state)==(0,0)
    assert policy.value(state,E)==0 and policy.best(state,[E]) is None
    assert policy.action(state) is None and state.zones['hand'][bug]==1


def test_bug_takes_only_enough_energy_for_available_teal_sources():
    from src.effect_probability import Policy
    from src.probability import Target
    from src.zone_effects import resolve_for_policy
    oger=cid('厄鬼椪 碧草面具ex');bug=cid('捕蟲組合');lillie=cid('莉莉艾的決意')
    state=world({oger:1,bug:1},[E]*7+[lillie])
    policy=Policy(state,[Target(frozenset({lillie}))],'AND',allow_meow=False)
    done=resolve_for_policy(state,bug,policy)
    assert done.zones['hand'][E]==1


def test_playing_goal_ogerpon_remains_a_legal_used_success():
    from src.goal_progress import fulfilled,used_fulfilled
    from src.advanced_effects import play_hand_to_slot
    from src.probability import Target
    oger=cid('厄鬼椪 碧草面具ex');goal=[Target(frozenset({oger}))]
    state=world({oger:1},[E])
    done=play_hand_to_slot(state,oger,'bench1')
    assert not done.zones['hand'][oger] and fulfilled(done,goal) and used_fulfilled(done,goal)


def test_whole_turn_compares_meow_first_against_building_draw_source_first():
    from src.holding_probability import analyze_holding
    from src.probability import Target
    ball=cid('高級球');meow=cid('喵喵ex');oger=cid('厄鬼椪 碧草面具ex');lillie=cid('莉莉艾的決意')
    state=world({ball:1,E:2,cid('活力森林'):2},[oger,meow,lillie,E],turn=1)
    state.training['first_player']=True
    result=analyze_holding(state,[Target(frozenset({k})) for k in (oger,lillie)],samples=80)
    plan=result['plans'][1]
    assert len(plan['orders'])==4 and all(order['denominator']==80 for order in plan['orders'])
    early=[o for o in plan['orders'] if o['entry_priority']=='meow_first']
    draw=[o for o in plan['orders'] if o['entry_priority']=='draw_first']
    assert all(o['probability']==0 for o in early)
    assert max(o['probability'] for o in draw)>0
    assert plan['probability']==max(o['probability'] for o in plan['orders'])
    assert plan['entry_priority']=='draw_first'
