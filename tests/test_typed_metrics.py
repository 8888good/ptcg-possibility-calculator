"""Behavioral regressions for acquisition provenance and real use opportunities."""
from src.analysis_models import AcquisitionMethod as AM
from src.analysis_events import EventTracker
from src.probability import Target
from src.typed_probability import Trial,analyze_typed,begin_next
from src.rule_engine import RuleEngine
from src.goal_effects import NEST_TEXT,CANDY_TEXT
from src.goal_progress import move
from src.training import draw_one,draw_into_hand
from test_grass_zones import world,cid,E
from test_rule_engine import add_card


def target(card,count=1,**kwargs):return Target(frozenset({card}),count,**kwargs)


def row(trial,state,goal,deadline='current_turn'):
    return trial.metrics(state,goal,trial.targets.index(goal),deadline)


def test_01_item_search_transition_does_not_consume_target_supporter_allowance():
    # Synthetic transition source, deliberately not asserted to be a real card.
    # This verifies the event contract independently of the closed card registry.
    boss=cid('老大的指令');state=world({},[boss,E]);state,item=add_card(state,'合成支援者檢索物品（非實體卡）','測試區域轉移來源。')
    goal=target(boss);trial=Trial(state,[goal]);after=state.clone()
    move(after,item,'hand','discard',used=True);after.zones['hand'][item]-=1;after.zones['discard'][item]=1
    move(after,boss,'deck','hand');after.training['deck_order'].remove(boss);after.zones['hand'][boss]=1
    after.validate();trial.observe(state,after,{'kind':'deck_search','source':item,'acquisition_method':AM.DECK_SEARCH})
    metrics=row(trial,after,goal)
    assert metrics['total_acquisition'] and metrics['deck_search'] and metrics['legally_usable']
    assert metrics['acquisition_with_supporter_available'] and not metrics['acquisition_with_supporter_unavailable']
    assert RuleEngine.legality(after,boss)[0] is True


def test_02_supporter_draw_acquires_but_does_not_leave_another_supporter_use():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意');state=world({lillie:1},[boss,E,E])
    goal=target(boss);trial=Trial(state,[goal]);after=RuleEngine.execute(state,('use_card',lillie,{}))
    trial.observe(state,after,('supporter',lillie,None));metrics=row(trial,after,goal)
    assert metrics['total_acquisition'] and metrics['direct_draw'] and metrics['held_at_end_of_turn']
    assert not metrics['legally_usable'] and not metrics['successfully_played']
    assert metrics['acquisition_with_supporter_unavailable'] and metrics['acquired_but_never_usable']


def test_03_meow_acquisition_after_another_supporter_is_still_not_usable():
    meow=cid('喵喵ex');boss=cid('老大的指令');state=world({meow:1},[boss,E])
    state.training['supporter_used']=True;goal=target(boss);trial=Trial(state,[goal])
    placed=RuleEngine.execute(state,('play_card',meow,'bench1'));trial.observe(state,placed,('play_card',meow,'bench1'))
    action=('use_ability',meow,{'slot':'bench1'});after=RuleEngine.execute(placed,action,selector=lambda paid,ids:boss)
    trial.observe(placed,after,action);metrics=row(trial,after,goal)
    assert metrics['deck_search'] and metrics['total_acquisition']
    assert metrics['acquisition_with_supporter_unavailable'] and not metrics['legally_usable']


def test_04_first_player_turn_one_can_acquire_supporter_without_playing_it():
    boss=cid('老大的指令');oger=cid('厄鬼椪 碧草面具ex');state=world({E:1},[boss,E],{'active':{oger:1}},turn=1)
    state.training['first_player']=True;goal=target(boss);trial=Trial(state,[goal])
    action=('use_ability',oger,{'slot':'active','energy':E});after=RuleEngine.execute(state,action)
    trial.observe(state,after,action);metrics=row(trial,after,goal)
    assert metrics['total_acquisition'] and not metrics['legally_usable'] and not metrics['successfully_played']
    assert not metrics['acquisition_with_supporter_available'] and metrics['acquisition_with_supporter_unavailable']


def test_05_nest_ball_deployment_is_not_hand_search_or_acquisition():
    oger=cid('厄鬼椪 碧草面具ex');state=world({},[oger,E]);state,nest=add_card(state,'巢穴球',NEST_TEXT)
    goal=target(oger,goal='direct_to_field');trial=Trial(state,[goal]);action=RuleEngine.legal_actions(state,nest)[0]
    after=RuleEngine.execute(state,action,selector=lambda paid,ids:oger);trial.observe(state,after,action)
    metrics=row(trial,after,goal)
    assert metrics['direct_to_field'] and metrics['successfully_entered'] and metrics['goal_success']
    assert not metrics['deck_search'] and not metrics['total_acquisition'] and not metrics['held_at_end_of_turn']


def test_06_acquired_candy_without_evolution_pair_is_not_usable():
    state=world({},[E]);state,candy=add_card(state,'神奇糖果',CANDY_TEXT)
    goal=target(candy);trial=Trial(state,[goal]);metrics=row(trial,state,goal)
    assert metrics['already_in_hand'] and metrics['total_acquisition']
    assert metrics['legally_usable'] is False and metrics['successfully_played'] is False
    assert metrics['successfully_evolved'] is None


def test_07_played_supporter_keeps_use_success_even_when_allowance_consumed():
    boss=cid('老大的指令');state=world({boss:1},[E,E]);goal=target(boss,goal='successfully_played')
    trial=Trial(state,[goal]);after=RuleEngine.execute(state,('use_card',boss,{}))
    trial.observe(state,after,('goal_supporter',boss,None));metrics=row(trial,after,goal)
    assert after.supporter_used_this_turn and metrics['successfully_played'] and metrics['goal_success']
    assert metrics['legally_usable'] and not metrics['held_at_end_of_turn'] and not metrics['acquired_but_never_usable']


def test_08_drawing_search_card_then_searching_goal_is_search_provenance():
    ball=cid('高級球');hydra=cid('蜜集大蛇ex');state=world({E:2},[ball,hydra,E])
    goal=target(hydra);trial=Trial(state,[goal]);drawn=draw_one(state)
    trial.observe(state,drawn,('natural_draw','',None))
    action=('use_card',ball,{'discard':{E:2}});after=RuleEngine.execute(drawn,action,selector=lambda paid,ids:hydra)
    trial.observe(drawn,after,('search',ball,{E:2}));metrics=row(trial,after,goal)
    assert metrics['deck_search'] and not metrics['direct_draw']
    assert metrics['first_methods'][AM.DECK_SEARCH.value] and not metrics['first_methods'][AM.NATURAL_DRAW.value]


def test_09_two_distinct_copies_overlap_ever_routes_but_completion_is_once():
    ball=cid('高級球');hydra=cid('蜜集大蛇ex');state=world({ball:1,E:2},[hydra,hydra,E])
    goal=target(hydra,2);trial=Trial(state,[goal]);drawn=draw_one(state)
    trial.observe(state,drawn,('natural_draw','',None))
    after=RuleEngine.execute(drawn,('use_card',ball,{'discard':{E:2}}),selector=lambda paid,ids:hydra)
    trial.observe(drawn,after,('search',ball,{E:2}));metrics=row(trial,after,goal)
    assert metrics['total_acquisition'] and len(metrics['per_card_acquisitions'])==2
    assert metrics['ever_methods'][AM.NATURAL_DRAW.value] and metrics['ever_methods'][AM.DECK_SEARCH.value]
    assert metrics['first_methods'][AM.NATURAL_DRAW.value] and metrics['completion_methods'][AM.DECK_SEARCH.value]
    assert sum(metrics['first_methods'].values())==sum(metrics['completion_methods'].values())==1


def test_10_keep_blocked_supporter_for_next_turn_and_recheck_opponent_scenario():
    boss=cid('老大的指令');state=world({boss:1},[E,E]);state.training['supporter_used']=True
    goal=target(boss,goal='successfully_played',horizon='next_turn_end')
    result=analyze_typed(state,[goal],samples=2);metrics=result['targets'][0]['deadlines']
    assert metrics['current_turn']['total_acquisition'] and not metrics['current_turn']['legally_usable']
    assert not metrics['current_turn']['successfully_played'] and metrics['next_turn_start']['held_at_end_of_turn']
    assert metrics['next_turn_start']['legally_usable'] and metrics['next_turn_end']['successfully_played']
    assert metrics['cumulative']['successfully_played'] and result['conditional_next_success']==1
    blocked=analyze_typed(state,[goal],samples=2,opponent_scenario='supporter_locked_next')
    assert blocked['targets'][0]['deadlines']['next_turn_end']['successfully_played']==0
    assert blocked['conditional_next_success']==0


def test_11_initial_target_is_not_misreported_as_new_draw_or_search():
    oger=cid('厄鬼椪 碧草面具ex');state=world({oger:1},[E,E]);goal=target(oger)
    result=analyze_typed(state,[goal],samples=2)
    metrics=result['targets'][0]['deadlines']['current_turn']
    assert metrics['total_acquisition']==metrics['already_in_hand']==1
    assert metrics['direct_draw']==metrics['deck_search']==metrics['discard_recovery']==0
    assert metrics['prize_acquisition'] is None
    assert sum(value for value in metrics['first_methods'].values() if value is not None)==1


def test_12_play_goal_preserves_supporter_allowance_and_ranks_real_use_not_acquisition():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意');oger=cid('厄鬼椪 碧草面具ex')
    state=world({lillie:1,E:1},[boss,E,E],{'active':{oger:1}})
    acquisition=analyze_typed(state,[target(boss)],samples=20)
    play=analyze_typed(state,[target(boss,goal='successfully_played')],samples=20)
    assert acquisition['goal_probability']==1
    assert 0<play['goal_probability']<1
    selected=next(strategy for strategy in play['strategies'] if strategy['id']==play['recommended_strategy'])
    assert selected['goal_probability']==max(strategy['goal_probability'] for strategy in play['strategies'])
    assert selected['targets'][0]['deadlines']['current_turn']['successfully_played']==selected['goal_probability']
    assert selected['targets'][0]['deadlines']['current_turn']['acquisition_with_supporter_unavailable']==0


def test_hidden_saved_deck_order_is_not_an_oracle_and_input_stays_unchanged():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意');oger=cid('厄鬼椪 碧草面具ex')
    state=world({lillie:1,E:1},[boss,E,E],{'active':{oger:1}});other=state.clone()
    other.training['deck_order'].reverse();other.training['goal_progress']['deck'].reverse();other.training['seed']=999999
    before=state.to_dict();goal=target(boss,goal='successfully_played')
    assert analyze_typed(state,[goal],samples=5)==analyze_typed(other,[goal],samples=5)
    assert state.to_dict()==before


def test_two_physical_energy_cards_combine_normal_and_effect_attachment_without_double_count():
    oger=cid('厄鬼椪 碧草面具ex');state=world({E:2},[E,E],{'active':{oger:1}})
    goal=target(E,2,goal='attach',destination='active');trial=Trial(state,[goal])
    normal=RuleEngine.execute(state,('play_card',E,'active'));trial.observe(state,normal,('play_card',E,'active'))
    action=('use_ability',oger,{'slot':'active','energy':E});after=RuleEngine.execute(normal,action)
    trial.observe(normal,after,action);metrics=row(trial,after,goal)
    assert metrics['successfully_attached'] and metrics['designated_energy_attached'] and metrics['goal_success']
    assert not metrics['normal_energy_attached'] and not metrics['effect_energy_attached']
    assert len({event.token for event in trial.tracker.events if event.kind=='EnergyAttached'})==2


def test_supporter_limit_exception_uses_count_and_limit_instead_of_any_used_boolean():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意');state=world({lillie:1},[boss,E,E])
    state.training['supporter_usage_limit']=2;goal=target(boss);trial=Trial(state,[goal])
    after=RuleEngine.execute(state,('use_card',lillie,{}));trial.observe(state,after,('supporter',lillie,None))
    metrics=row(trial,after,goal)
    assert after.supporter_used_this_turn and after.supporter_usage_count==1 and after.supporter_usage_limit==2
    assert metrics['legally_usable'] and metrics['acquisition_with_supporter_available']
    assert not metrics['acquisition_with_supporter_unavailable']


def test_first_completion_partition_and_overlapping_ever_mode_keep_same_policy_probability():
    ball=cid('高級球');hydra=cid('蜜集大蛇ex');oger=cid('厄鬼椪 碧草面具ex')
    state=world({ball:1,E:3,cid('活力森林'):2},[hydra,hydra,E],{'active':{oger:1}})
    goal=target(hydra,2)
    first=analyze_typed(state,[goal],samples=6,statistics_mode='first')
    ever=analyze_typed(state,[goal],samples=6,statistics_mode='ever')
    assert first['recommended_strategy']==ever['recommended_strategy'] and first['goal_probability']==ever['goal_probability']
    a=first['targets'][0]['deadlines']['current_turn'];b=ever['targets'][0]['deadlines']['current_turn']
    assert a['direct_draw']+a['deck_search']==a['total_acquisition']
    assert b['deck_search']==1 and b['direct_draw']>0
    assert b['direct_draw']+b['deck_search']>b['total_acquisition']
