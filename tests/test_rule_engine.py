from collections import Counter
import pytest
from src.models import Card,GameState
from src.rule_engine import RuleEngine
from src.goal_effects import NEST_TEXT,CANDY_TEXT,CHARM_TEXT
from src.goal_progress import ensure,target_counts
from src.probability import Target
from test_grass_zones import world,cid,E


def add_card(state,name,text,subtype='物品卡',place='hand'):
    new=state.clone();key='test:'+name
    new.deck.cards[key]=Card(key,name,'I',effect_text=text,subtype=subtype)
    new.deck.counts[key]=1;new.deck.counts[E]-=1;new.zones['discard'][E]-=1
    if place=='hand':new.zones['hand'][key]=1
    else:new.zones['discard'][key]=1
    new.training.pop('goal_progress',None);ensure(new);new.validate()
    return new,key


def test_unknown_effect_is_na_while_supported_card_with_no_target_is_false():
    state=world({},[E]);state,unknown=add_card(state,'未知物品','未支援的額外條件。')
    assert RuleEngine.legality(state,unknown)[0] is None
    state,candy=add_card(state,'神奇糖果',CANDY_TEXT)
    assert RuleEngine.legality(state,candy)[0] is False


def test_supporter_first_turn_lock_and_used_count_are_independent():
    supporter=cid('莉莉艾的決意');state=world({supporter:1},[E]*3,turn=1)
    state.training['first_player']=True
    assert RuleEngine.legality(state,supporter)[0] is False
    state.training['turn']=2;state.training['supporter_locked']=True
    assert RuleEngine.legality(state,supporter)[0] is False
    state.training['supporter_locked']=False;state.training['supporter_used']=True
    assert state.supporter_usage_count==1 and RuleEngine.legality(state,supporter)[0] is False


def test_explicit_supporter_limit_exception_bridges_old_boolean_executor():
    supporter=cid('莉莉艾的決意');state=world({supporter:2},[E]*3)
    state.training['supporter_usage_limit']=2
    first=RuleEngine.execute(state,('use_card',supporter,{}))
    assert first.supporter_used_this_turn and first.supporter_usage_count==1
    assert RuleEngine.legality(first,supporter)[0] is True
    second=RuleEngine.execute(first,('use_card',supporter,{}))
    assert second.supporter_usage_count==2 and RuleEngine.supporter_status(second)[0] is False
    assert GameState.from_dict(second.to_dict()).supporter_usage_count==2


def test_nest_ball_pays_before_search_and_enters_without_hand_or_meow_trigger():
    meow=cid('喵喵ex');state=world({},[meow,E])
    state,nest=add_card(state,'巢穴球',NEST_TEXT)
    original=state.to_dict();action=RuleEngine.legal_actions(state,nest)[0]
    paid=RuleEngine.execute(state,action)
    assert state.to_dict()==original and paid.zones['hand'][nest]==0
    assert paid.training['pending_search']['key']=='nest_ball'
    done=RuleEngine.finish_direct_search(paid,meow)
    assert done.battlefield['bench1'][meow]==1 and not done.zones['hand'].get(meow,0)
    assert not done.training.get('bench_trigger')
    assert target_counts(done,[Target(frozenset({meow}))])==[0]


def test_nest_ball_obeys_bench_and_search_lock_and_complete_text_match():
    state=world({},[cid('喵喵ex'),E]);state,nest=add_card(state,'巢穴球',NEST_TEXT)
    state.training['search_locked']=True
    assert RuleEngine.legal_actions(state,nest)==[]
    state.training['search_locked']=False
    state.deck.cards[nest]=Card(nest,'巢穴球','I',effect_text=NEST_TEXT+'然後抽1張。',subtype='物品卡')
    assert RuleEngine.support_status(state,nest)[0] is None


@pytest.mark.parametrize('flag',['bench_locked','pokemon_entry_locked'])
def test_bench_entry_locks_apply_to_hand_pokemon_and_nest_direct_deployment(flag):
    meow=cid('喵喵ex');state=world({meow:1},[E])
    state,nest=add_card(state,'巢穴球',NEST_TEXT);state.training[flag]=True
    assert RuleEngine.legality(state,meow)[0] is False
    assert RuleEngine.legality(state,nest)[0] is False
    assert RuleEngine.legal_actions(state,meow)==RuleEngine.legal_actions(state,nest)==[]


def test_same_name_stadium_cannot_be_played_again():
    forest=cid('活力森林');state=world({forest:1},[E],{'active':{cid('菊草葉'):1},'stadium':{forest:1}})
    assert RuleEngine.legality(state,forest)[0] is False
    assert RuleEngine.legal_actions(state,forest)==[]


def test_candy_requires_old_basic_and_verified_hand_stage_two_ancestry():
    basic=cid('菊草葉');two=cid('大竺葵');state=world({two:1},[E])
    state,candy=add_card(state,'神奇糖果',CANDY_TEXT)
    state.training['entered_turn']={'active':2}
    assert RuleEngine.legal_actions(state,candy)==[]
    state.training['entered_turn']={'active':1}
    action=RuleEngine.legal_actions(state,candy)[0]
    done=RuleEngine.execute(state,action)
    assert done.pokemon_stack('active')==[basic,two]
    assert done.zones['discard'][candy]==1 and done.training['evolved_turn']['active']==2
    assert GameState.from_dict(done.to_dict()).pokemon_stack('active')==[basic,two]


def test_forest_allows_grass_chain_in_turn_two_but_not_turn_one_or_candy():
    basic=cid('菊草葉');one=cid('月桂葉');two=cid('大竺葵');forest=cid('活力森林')
    state=world({one:1,two:1},[E],{'active':{basic:1},'stadium':{forest:1}})
    state.training['entered_turn']={'active':2}
    first=RuleEngine.execute(state,('play_card',one,'active'))
    second=RuleEngine.execute(first,('play_card',two,'active'))
    assert second.pokemon_stack('active')==[basic,one,two]
    state.training['turn']=1
    assert RuleEngine.legal_actions(state,one)==[]
    state.training['turn']=2;state,candy=add_card(state,'神奇糖果',CANDY_TEXT)
    assert RuleEngine.legal_actions(state,candy)==[]


def test_stadium_placement_is_independent_of_effect_and_preserves_used_goal():
    forest=cid('活力森林');lillie=cid('莉莉艾的決意')
    state=world({forest:1,lillie:1},[E]*4)
    assert RuleEngine.legality(state,forest,'resolve_effect')[0] is False
    placed=RuleEngine.execute(state,('play_card',forest,'stadium'))
    done=RuleEngine.execute(placed,('use_card',lillie,{}))
    assert target_counts(done,[Target(frozenset({forest}))])==[1]
    assert done.battlefield['stadium'][forest]==1 and done.training['stadium_played']


def test_normal_energy_limit_does_not_block_teal_effect_attachment():
    oger=cid('厄鬼椪 碧草面具ex');state=world({E:2},[cid('小光'),E],{'active':{oger:1}})
    first=RuleEngine.execute(state,('play_card',E,'active'))
    actions=RuleEngine.legal_actions(first,E,'attach','active')
    assert actions and all(a[0]=='use_ability' for a in actions)
    done=RuleEngine.execute(first,actions[0])
    assert done.battlefield['active'][E]==2 and done.training['energy_attached']


def test_known_tool_attachment_limit_and_unmodeled_effect_remain_separate():
    state=world({},[E]);state,tool=add_card(state,'勇氣護符',CHARM_TEXT,subtype='寶可夢道具')
    done=RuleEngine.execute(state,('attach_tool',tool,'active'))
    assert done.battlefield['active'][tool]==1
    assert RuleEngine.support_status(done,tool,'resolve_effect')[0] is None
    done.training['tool_locked']=True
    assert RuleEngine.legality(done,tool,'attach')[0] is False


def test_rule_context_manual_supporter_properties_roundtrip():
    state=world({},[E]);state.training=None
    state.rule_context={'supporter_usage_count':1,'supporter_usage_limit':2,'supporter_locked':False,'turn':2,'first_player':True}
    done=GameState.from_dict(state.to_dict())
    assert done.supporter_used_this_turn and done.supporter_usage_count==1 and done.supporter_usage_limit==2
    assert done.is_going_first and not done.is_first_turn and not done.supporter_locked
