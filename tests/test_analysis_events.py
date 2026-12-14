import json
import pytest
from src.analysis_models import AcquisitionMethod as AM, TargetGoal, TargetHorizon, GameEvent, ProbabilityBreakdown, TurnProbabilityReport
from src.analysis_events import EventTracker
from src.probability import Target
from src.training import draw_one, apply_effect, finish_ultra_search, begin_turn, take_prize
from src.advanced_effects import play_hand_to_slot, use_ability
from test_grass_zones import world, cid, E


def goal(card, count=1): return Target(frozenset({card}), count)


def test_target_extended_fields_keep_old_construction_and_roundtrip():
    original=goal(cid('蜜集大蛇ex'))
    assert original.goal==TargetGoal.ACQUIRE and original.horizon==TargetHorizon.CURRENT_TURN
    target=Target(original.ids,2,'activate_ability','next_turn_end','bench2','syrup_supply')
    assert Target.from_dict(json.loads(json.dumps(target.to_dict())))==target
    assert Target.from_dict({'ids':list(original.ids)})==original


def test_breakdowns_keep_inapplicable_probabilities_null_and_serialize():
    report=TurnProbabilityReport(current_turn=ProbabilityBreakdown(direct_draw=.5,total_acquisition=.5))
    assert report.current_turn.direct_to_field is None and report.current_turn.successfully_played is None
    assert TurnProbabilityReport.from_dict(json.loads(json.dumps(report.to_dict())))==report
    with pytest.raises(ValueError): ProbabilityBreakdown(total_acquisition=1.1)


def test_breakdown_raw_engine_methods_and_ability_are_preserved_by_model_roundtrip():
    raw=dict(total_acquisition=.75,ability_used=1.,successfully_attached=.5,goal_success=1.,
             first_methods={'already_in_hand':.25,'deck_search':.5,'prize_acquisition':None},
             ever_methods={'already_in_hand':.25,'deck_search':.75},completion_methods={'deck_search':.75})
    model=ProbabilityBreakdown.from_dict(raw)
    assert model.ability_activated==1 and model.successfully_attached==.5 and model.goal_success==1
    assert model.first_acquisition==raw['first_methods'] and model.ever_acquisition==raw['ever_methods']
    assert model.last_completion_method==raw['completion_methods'] and model.tool_attached is None
    assert ProbabilityBreakdown.from_dict(json.loads(json.dumps(model.to_dict())))==model
    with pytest.raises(ValueError):TurnProbabilityReport(next_turn_given_current_failure=-.1)


def test_initial_hand_is_not_a_new_draw_or_search():
    pokemon=cid('厄鬼椪 碧草面具ex');state=world({pokemon:1},[E])
    tracker=EventTracker(state);target=goal(pokemon)
    assert tracker.first_method(target)==AM.ALREADY_IN_HAND
    assert tracker.ever_methods(target)=={AM.ALREADY_IN_HAND}
    assert len(tracker.acquired_tokens(target))==1
    assert not tracker.events_for(target,'CardPlayed')
    assert GameEvent.from_dict(tracker.events[0].to_dict())==tracker.events[0]


def test_drawn_search_card_does_not_relabel_the_target_as_a_draw():
    ball=cid('高級球');pokemon=cid('蜜集大蛇ex');state=world({E:2},[ball,pokemon,E])
    original=state.to_dict();tracker=EventTracker(state)
    drawn=draw_one(state);tracker.observe(state,drawn,('natural_draw',None,None))
    found=apply_effect(drawn,ball,discard={E:2},target=pokemon)
    tracker.observe(drawn,found,('search',ball,{E:2}))
    assert tracker.first_method(goal(ball))==AM.NATURAL_DRAW
    assert tracker.first_method(goal(pokemon))==AM.DECK_SEARCH
    event=tracker.first_acquisition(goal(pokemon))
    assert event.source_card_id==ball and event.source_zone=='deck' and event.destination_zone=='hand'
    assert event.turn==2 and event.action_index==2
    assert state.to_dict()==original


def test_overlapping_ever_methods_use_distinct_physical_copies_and_completion_method():
    ball=cid('高級球');pokemon=cid('蜜集大蛇ex');state=world({ball:1,E:2},[pokemon,pokemon,E])
    tracker=EventTracker(state);drawn=draw_one(state)
    tracker.observe(state,drawn,('natural_draw',None,None))
    searched=apply_effect(drawn,ball,discard={E:2},target=pokemon)
    tracker.observe(drawn,searched,('search',ball,{E:2}))
    target=goal(pokemon,2)
    assert len(tracker.acquired_tokens(target))==2
    assert tracker.ever_methods(target)=={AM.NATURAL_DRAW,AM.DECK_SEARCH}
    assert tracker.first_method(target)==AM.NATURAL_DRAW and tracker.completion_method(target)==AM.DECK_SEARCH


def test_recovery_of_same_copy_does_not_count_as_two_acquired_copies_or_as_played_cost():
    ball=cid('高級球');oger=cid('厄鬼椪 碧草面具ex');hydra=cid('蜜集大蛇ex');stretcher=cid('夜間擔架')
    state=world({ball:1,oger:1,E:1,stretcher:1},[hydra,E,oger,oger,oger]);tracker=EventTracker(state)
    paid=apply_effect(state,ball,discard={oger:1,E:1},target=hydra)
    tracker.observe(state,paid,('search',ball,{oger:1,E:1}))
    recovered=apply_effect(paid,stretcher,target=oger)
    tracker.observe(paid,recovered,('recover',stretcher,oger))
    assert len(tracker.acquired_tokens(goal(oger)))==1
    assert tracker.ever_methods(goal(oger))=={AM.ALREADY_IN_HAND,AM.DISCARD_RECOVERY}
    assert not tracker.used_tokens(goal(oger))


def test_shuffle_redraw_same_copy_has_a_new_acquisition_event_but_one_copy():
    lillie=cid('莉莉艾的決意');oger=cid('厄鬼椪 碧草面具ex')
    state=world({lillie:1,oger:1},[E]);tracker=EventTracker(state)
    after=apply_effect(state,lillie);tracker.observe(state,after,('supporter',lillie,None))
    acquired=tracker.acquired_events(goal(oger))
    assert [event.method for event in acquired]==[AM.ALREADY_IN_HAND,AM.SUPPORTER_DRAW]
    assert acquired[0].token==acquired[1].token
    assert acquired[1].supporter_used and acquired[1].supporter_usage_count==1
    assert len(tracker.acquired_tokens(goal(oger)))==1
    assert [(event.source_zone,event.destination_zone) for event in tracker.events_for(goal(oger),'CardMoved')]==[('hand','deck'),('deck','hand')]
    assert any(event.kind=='SupporterUsageConsumed' and event.card_id==lillie for event in tracker.events)


def test_empty_meow_activation_is_not_successful_search_resolution():
    meow=cid('喵喵ex');state=world({meow:1},[E,E]);placed=play_hand_to_slot(state,meow,'bench1')
    tracker=EventTracker(placed);pending=use_ability(placed,'bench1');after=finish_ultra_search(pending,None)
    tracker.observe(placed,after,('ability','bench1',None))
    ability=tracker.events_for(goal(meow),'AbilityUsed')[-1]
    resolution=tracker.events_for(goal(meow),'CardEffectResolved')[-1]
    assert ability.details['retrieved_count']==0 and resolution.details['success'] is False
    assert not [event for event in tracker.events if event.kind=='CardAcquired' and event.method==AM.DECK_SEARCH]


def test_initial_used_history_is_preserved_but_existing_board_is_not_invented_as_used():
    oger=cid('厄鬼椪 碧草面具ex');chiko=cid('菊草葉')
    placed=play_hand_to_slot(world({oger:1},[E]),oger,'bench1');tracker=EventTracker(placed)
    assert len(tracker.used_tokens(goal(oger),turn=2))==1
    assert not tracker.used_tokens(goal(chiko))
    assert not tracker.acquired_tokens(goal(oger))


def test_turn_reset_keeps_success_history_and_classifies_next_natural_draw():
    boss=cid('老大的指令');state=world({boss:1},[E,E]);tracker=EventTracker(state)
    played=apply_effect(state,boss);tracker.observe(state,played,('goal_supporter',boss,None))
    next_turn=begin_turn(played);events=tracker.observe(played,next_turn,('turn_start',None,None))
    assert [event.kind for event in events[:2]]==['TurnEnded','TurnStarted']
    assert tracker.used_tokens(goal(boss),turn=2) and not tracker.used_tokens(goal(boss),turn=3)
    natural=tracker.acquired_events(goal(E),turn=3)
    assert natural[0].method==AM.NATURAL_DRAW and not natural[0].supporter_used
    assert not next_turn.training['goal_progress']['used']


def test_direct_deck_to_bench_is_not_a_hand_acquisition():
    from src.goal_progress import move
    oger=cid('厄鬼椪 碧草面具ex');state=world({},[oger,E]);after=state.clone()
    move(after,oger,'deck','board');after.training['deck_order'].remove(oger)
    after.zones['board'][oger]=1;after.battlefield['bench1']={oger:1};after.validate()
    tracker=EventTracker(state);tracker.observe(state,after,('nest_ball',None,oger))
    assert not tracker.acquired_events(goal(oger))
    direct=tracker.events_for(goal(oger),'CardMoved')[-1]
    assert direct.method==AM.DIRECT_TO_BENCH and direct.details['destination_slot']=='bench1'


def test_prize_acquisition_and_normal_vs_effect_energy_attachments():
    from src.goal_progress import move
    oger=cid('厄鬼椪 碧草面具ex');lillie=cid('莉莉艾的決意')
    state=world({E:2},[lillie,E],{'active':{oger:1}})
    move(state,lillie,'deck','prizes');state.training['deck_order'].remove(lillie)
    state.training['prizes']=[lillie];state.unknown_prizes=1;state.validate()
    tracker=EventTracker(state);prize=take_prize(state);tracker.observe(state,prize,('prize',None,None))
    assert tracker.first_method(goal(lillie))==AM.PRIZE_ACQUISITION
    normal=play_hand_to_slot(prize,E,'active');tracker.observe(prize,normal,('place',E,'active'))
    effect=use_ability(normal,'active',E);tracker.observe(normal,effect,('ability','active',E))
    attaches=tracker.events_for(goal(E),'EnergyAttached')
    assert [event.details['normal_attachment'] for event in attaches]==[True,False]
    assert len({event.token for event in attaches})==2


def test_evolution_event_has_destination_and_completed_goal_deduplicates_per_turn():
    bay=cid('月桂葉');state=world({bay:1},[E]);state.training['entered_turn']={'active':0}
    tracker=EventTracker(state);after=play_hand_to_slot(state,bay,'active')
    tracker.observe(state,after,('play_card',bay,'active'))
    assert tracker.events_for(goal(bay),'PokemonEvolved')[0].details['destination_slot']=='active'
    target=Target(frozenset({bay}),goal='evolve')
    assert tracker.target_completed(after,target) is not None
    assert tracker.target_completed(after,target) is None
    assert json.loads(json.dumps(tracker.to_dict()))[-1]['kind']=='TargetCompleted'


def test_new_use_ability_actions_keep_correct_distinct_source_tokens():
    oger=cid('厄鬼椪 碧草面具ex');state=world({E:2},[E,E],{'active':{oger:1},'bench1':{oger:1}})
    tracker=EventTracker(state)
    active=use_ability(state,'active',E);tracker.observe(state,active,('use_ability',oger,{'slot':'active','energy':E}))
    benched=use_ability(active,'bench1',E);tracker.observe(active,benched,('use_ability',oger,{'slot':'bench1','energy':E}))
    abilities=tracker.events_for(goal(oger),'AbilityUsed');resolved=tracker.events_for(goal(oger),'CardEffectResolved')
    assert len({event.token for event in abilities})==2
    assert [event.token for event in abilities]==[event.token for event in resolved]
    assert all(event.token and event.details['success'] for event in resolved)


def test_stadium_effect_resolution_uses_the_stadium_physical_copy():
    forest=cid('活力森林');bay=cid('月桂葉');chiko=cid('菊草葉')
    state=world({bay:1},[E],{'active':{chiko:1},'stadium':{forest:1}});state.training['entered_turn']={'active':0}
    tracker=EventTracker(state);after=play_hand_to_slot(state,bay,'active')
    tracker.observe(state,after,('use_stadium',forest,{'slot':'active','evolution':bay}))
    effects=tracker.events_for(goal(forest),'CardEffectResolved')
    assert len(effects)==1 and effects[0].token.startswith(forest+'#') and effects[0].details['success']
