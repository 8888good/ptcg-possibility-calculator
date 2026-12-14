from dataclasses import replace
import pytest
from src.models import GameState
from src.probability import Target
from src.analysis_models import TargetGoal as G,TargetHorizon as H
from src.typed_probability import analyze_typed
from src.rule_engine import RuleEngine
from src.goal_effects import NEST_TEXT,CANDY_TEXT,CHARM_TEXT
from src.goal_progress import move
from test_grass_zones import world,cid,E
from test_rule_engine import add_card


def analyze(state,target,**options):return analyze_typed(state,[target],samples=8,**options)
def row(report,horizon='current_turn'):return report['targets'][0]['deadlines'][horizon]


@pytest.mark.parametrize('first,used',[(True,False),(False,True)])
def test_supporter_search_acquisition_is_not_usage_when_turn_right_unavailable(first,used):
    meow=cid('喵喵ex');boss=cid('老大的指令')
    state=world({meow:1},[boss,E],turn=1 if first else 2)
    state.training['first_player']=first;state.training['supporter_used']=used
    report=analyze(state,Target(frozenset({boss}),goal=G.ACQUIRE))
    current=row(report)
    assert current['total_acquisition']==current['deck_search']==1
    assert current['legally_usable']==current['successfully_played']==0
    assert current['acquisition_with_supporter_unavailable']==1


def test_supporter_used_history_survives_consumed_allowance():
    boss=cid('老大的指令');state=world({boss:1},[E,E])
    report=analyze(state,Target(frozenset({boss}),goal=G.SUCCESSFULLY_PLAYED))
    current=row(report)
    assert current['successfully_played']==current['legally_usable']==1
    assert current['already_in_hand']==1 and current['direct_draw']==current['deck_search']==0
    assert report['goal_probability']==1


def test_other_supporter_draw_consumes_right_but_next_turn_reset_can_restore_it():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意')
    state=world({lillie:1},[boss,E,E])
    report=analyze(state,Target(frozenset({boss}),goal=G.ACQUIRE,horizon=H.NEXT_TURN_START))
    current=row(report);future=row(report,'next_turn_start')
    assert current['total_acquisition']==current['direct_draw']==1
    assert current['acquisition_with_supporter_unavailable']==1 and current['legally_usable']==0
    assert future['held_at_end_of_turn']==future['legally_usable']==1
    locked=analyze(state,Target(frozenset({boss}),goal=G.ACQUIRE,horizon=H.NEXT_TURN_START),opponent_scenario='supporter_locked_next')
    assert row(locked,'next_turn_start')['legally_usable']==0


def test_supporter_exception_keeps_remaining_right_at_acquisition_time():
    boss=cid('老大的指令');lillie=cid('莉莉艾的決意')
    state=world({lillie:1},[boss,E,E]);state.training['supporter_usage_limit']=2
    report=analyze(state,Target(frozenset({boss}),goal=G.SUCCESSFULLY_PLAYED))
    current=row(report)
    assert current['acquisition_with_supporter_available']==1
    assert current['acquisition_with_supporter_unavailable']==0
    assert current['successfully_played']==report['goal_probability']==1


def test_direct_nest_deployment_has_no_hand_acquisition_or_meow_entry_trigger():
    meow=cid('喵喵ex');state=world({},[meow,E]);state,nest=add_card(state,'巢穴球',NEST_TEXT)
    report=analyze(state,Target(frozenset({meow}),goal=G.DIRECT_TO_FIELD))
    current=row(report)
    assert current['direct_to_field']==current['successfully_entered']==1
    assert current['total_acquisition']==current['deck_search']==0
    assert current['ability_used']==0


def test_drawn_candy_with_no_legal_evolution_is_acquired_but_not_usable():
    oger=cid('厄鬼椪 碧草面具ex');state=world({oger:1,E:1},[])
    state,candy=add_card(state,'神奇糖果',CANDY_TEXT)
    move(state,candy,'hand','deck');state.zones['hand'][candy]-=1;state.training['deck_order'].append(candy)
    report=analyze(state,Target(frozenset({candy}),goal=G.ACQUIRE))
    current=row(report)
    assert current['total_acquisition']==current['direct_draw']==1
    assert current['legally_usable']==current['successfully_played']==0


@pytest.mark.parametrize('kind,goal',[('evolution',G.EVOLVE),('tool',G.ATTACH),('special_energy',G.ATTACH)])
def test_unimplemented_legality_is_na_for_goal_not_false_zero(kind,goal):
    state=world({},[E])
    if kind=='evolution':
        target=cid('大竺葵');state.zones['discard'][target]-=1;state.zones['hand'][target]=1
        state.deck.cards[target]=replace(state.deck.cards[target],effect_text='未知進化例外。',profile_json='',data_origin='user_provided')
        state.training.pop('goal_progress',None)
        from src.goal_progress import ensure
        ensure(state)
    else:
        subtype='寶可夢道具' if kind=='tool' else ''
        state,target=add_card(state,'未知附加卡','尚未核對的附加代價。',subtype=subtype)
        if kind=='special_energy':state.deck.cards[target]=replace(state.deck.cards[target],kind='special_energy')
    state.validate();report=analyze(state,Target(frozenset({target}),goal=goal))
    assert report['goal_probability'] is None
    assert row(report)['goal_success'] is None


def test_known_tool_attachment_and_effect_application_are_separate():
    state=world({},[E]);state,tool=add_card(state,'勇氣護符',CHARM_TEXT,'寶可夢道具')
    report=analyze(state,Target(frozenset({tool}),goal=G.ATTACH,destination='active'))
    assert row(report)['successfully_attached']==report['goal_probability']==1
    assert row(report)['effect_resolved'] is None


def test_forest_enables_same_turn_goal_evolution_in_simulation():
    basic=cid('菊草葉');one=cid('月桂葉');forest=cid('活力森林')
    state=world({one:1},[E,E],{'active':{basic:1},'stadium':{forest:1}})
    state.training['entered_turn']={'active':2}
    report=analyze(state,Target(frozenset({one}),goal=G.EVOLVE,destination='active'))
    assert row(report)['successfully_evolved']==report['goal_probability']==1


def test_specified_wrong_ability_does_not_count_another_ability():
    oger=cid('厄鬼椪 碧草面具ex');state=world({E:1},[E,E],{'active':{oger:1}})
    target=Target(frozenset({oger}),goal=G.ACTIVATE_ABILITY,ability='月光循環')
    assert RuleEngine.legality(state,oger,'activate_ability',ability='月光循環')[0] is False
    report=analyze(state,target)
    assert row(report)['ability_used']==report['goal_probability']==0
