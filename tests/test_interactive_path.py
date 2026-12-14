from collections import Counter
from copy import deepcopy
from fractions import Fraction
import json,pytest
from src.models import Card,Deck,GameState
from src.training import EFFECTS
from src.probability import Target
from src.conditional_probability import draw_probability,allocations
from src.interactive_path import PathSession,PathNodeType,signature

def scenario(hidden=None,prizes=0,supporter=False):
    cards={'g':Card('g','路徑測試目標','I','basic_pokemon'),
        'b':Card('b','路徑測試起始寶可夢','I','basic_pokemon'),
        'u':Card('u','高級球','I','trainer',subtype='物品卡',effect_text=EFFECTS['ultra_ball'][1]),
        'd':Card('d','測試抽三張卡','I','trainer',subtype='支援者卡' if supporter else '物品卡',effect_text='從自己的牌庫抽出3張卡。'),
        'e':Card('e','基本火能量',kind='basic_energy',basic_energy_type='火'),
        'w':Card('w','基本水能量',kind='basic_energy',basic_energy_type='水')}
    deck=Deck('合成規則測試，非官方牌組',cards,{'g':2,'b':1,'u':3,'d':2,'e':42,'w':10})
    s=GameState(deck,unknown_prizes=prizes);s.zones['hand']={'d':2};s.battlefield['active']={'b':1};s.zones['board']={'b':1}
    hidden=Counter(hidden or {'g':2,'u':3,'e':15})
    s.zones['discard']={cid:q-hidden[cid]-s.zones['hand'].get(cid,0)-s.zones['board'].get(cid,0) for cid,q in deck.counts.items()}
    s.rule_context.update(turn=2,first_player=False);s.validate();return s

def start(s=None,goal='acquire',**kwargs):return PathSession(s or scenario(),[Target(frozenset({'g'}),goal=goal)],**kwargs)
def draw_action(session):return next(a for a in session.legal_actions() if a[0]=='use_card' and a[1]=='d')

def test_required_multivariate_example_and_exhaustive_mass():
    pool={'g':2,'u':3,'other':15}
    assert draw_probability(pool,3,{'g':1,'u':1,'other':1})==Fraction(90,1140)
    assert sum(draw_probability(pool,3,row) for row in allocations(pool,3))==1
    assert draw_probability(pool,3,{'u':4})==0

def test_exact_action_branch_draw_and_no_state_pollution():
    state=scenario();before=deepcopy(state.to_dict());s=start(state);s.act(draw_action(s))
    assert s.current.node_type==PathNodeType.CHANCE and s.current.branch_probability is None
    assert s.outcome_probability({'g':1,'u':1,'e':1})==Fraction(90,1140)
    s.draw({'g':1,'u':1,'e':1},complete=True)
    assert s.current.branch_probability==Fraction(90,1140) and s.current.cumulative_probability==Fraction(90,1140)
    assert s.state_summary()['known_hand']=={'d':1,'g':1,'u':1,'e':1}
    assert any(a[1]=='u' for a in s.legal_actions())
    assert state.to_dict()==before
    r=s.evaluate(5);assert r['current_turn']==1 and r['selected']==1

def test_partial_draw_retains_all_identities_and_discard_choices_are_public():
    s=start(scenario({'g':2,'u':3,'e':8,'w':7}));s.act(draw_action(s));s.draw({'u':1,'g':0})
    assert s.current.exact and len(s.current.particles)==3
    assert s.state_summary()['unknown_hand']==2
    assert {p.state.zones['hand'].get('w',0) for p in s.current.particles}=={0,1,2}
    assert not any(a[1]=='u' for a in s.legal_actions())
    assert not s.can_apply()[0]

def test_two_draws_condition_and_path_product():
    s=start();s.act(draw_action(s));s.draw({'g':0,'u':1})
    first=Fraction(315,1140);assert s.current.cumulative_probability==first
    s.act(draw_action(s));assert s.outcome_probability({'g':1,'u':1,'e':1})==Fraction(52,680)
    s.draw({'g':1,'u':1,'e':1},True)
    assert s.current.cumulative_probability==first*Fraction(52,680)
    assert len(s.current.particles[0].state.training['deck_order'])==14

def test_unknown_prizes_posterior_and_known_prize_exclusion():
    s=start(scenario(prizes=2));assert s.current.exact
    assert sum(p.weight*p.state.training['prizes'].count('g') for p in s.current.particles)==Fraction(1,5)
    s.act(draw_action(s));assert s.outcome_probability({'g':1})==Fraction(2*153,1140)
    s.draw({'g':1})
    assert sum(p.weight*p.state.training['prizes'].count('g') for p in s.current.particles)==Fraction(2,17)
    state=scenario();state.zones['prize']={'g':1};state.zones['discard']['g']=0
    # Move a real pool copy to a known prize, preserving total counts.
    assert start(state).current.particles[0].state.training['deck_order'].count('g')==1

def test_known_order_not_ignored_and_shuffle_clears_it():
    s=start(known_top=['g','u','e'],known_bottom=['u']);s.act(draw_action(s))
    assert s.outcome_probability({'g':1,'u':1,'e':1})==1
    assert s.outcome_probability({'g':0})==0
    s.draw({'g':1,'u':1,'e':1},True)
    assert s.current.particles[0].state.training['deck_order'][-1]=='u'
    action=next(a for a in s.legal_actions() if a[1]=='u');s.act(action);s.choose_cost({'d':1,'e':1})
    observed=s.observations();assert sum(r['probability'] for r in observed)==1
    s.observe(observed[0]['key']);s.select(['g'])
    assert '_path_order' not in s.current.particles[0].state.training

def test_paid_search_observation_then_choice_not_lucky_strategy():
    state=scenario();state.zones['hand']={'u':1,'d':1,'e':2};state.zones['discard']['u']=0;state.zones['discard']['d']=1;state.zones['discard']['e']-=2
    # Remove the spent hand Ultra Ball from the original pool.
    state.zones['discard']['u']=0
    state.validate();s=start(state)
    action=next(a for a in s.legal_actions() if a[1]=='u')
    s.act(action);s.choose_cost({'e':2})
    assert s.current.node_type==PathNodeType.CHANCE and s.current.random_kind=='inspection'
    assert s.current.particles[0].state.zones['discard']['u']==1
    assert s.current.particles[0].state.zones['discard']['e']>=2
    observations=s.observations();s.observe(observations[0]['key'])
    assert s.current.node_type==PathNodeType.SELECTION
    assert s.selections()[0]['g']==2
    before=s.current.cumulative_probability;s.select(['g'])
    assert s.current.branch_probability is None and s.current.cumulative_probability==before
    assert s.current.particles[0].state.zones['hand']['g']==1

def test_supporter_draw_does_not_make_target_supporter_usable_this_turn():
    from dataclasses import replace
    state=scenario(supporter=True)
    state.deck.cards['g']=replace(state.deck.cards['g'],kind='trainer',subtype='支援者卡',name='老大的指令',effect_text='選擇1隻對手的備戰寶可夢，與戰鬥寶可夢互換。')
    s=start(state,goal='legally_usable');s.act(draw_action(s));s.draw({'g':1,'u':1,'e':1},True)
    assert not s.state_summary()['supporter_available']
    assert not any(a[1]=='g' for a in s.legal_actions())
    result=s.evaluate(5);assert result['current_turn']==0 and result['next_turn_start'] is None

def test_back_branch_history_and_json_roundtrip_preserve_events():
    s=start();s.act(draw_action(s));draw_id=s.current_id;s.draw({'g':1,'u':1,'e':1},True);left=s.current_id
    s.current.particles[0].trial.tracker.target_completed(s.current.particles[0].state,s.targets[0])
    s.go(draw_id);s.draw({'g':0,'u':1});right=s.current_id
    assert right!=left and s.nodes[left].particles[0].state.zones['hand']['g']==1
    restored=PathSession.from_dict(json.loads(json.dumps(s.to_dict(),ensure_ascii=False)))
    assert restored.current_id==right and restored.nodes[draw_id].children_ids==[left,right]
    assert restored.fingerprint()==s.fingerprint()
    restored.go(left);assert any(e.kind=='TargetCompleted' for e in restored.current.particles[0].trial.tracker.events)

def test_branch_table_partition_and_impossible_count():
    s=start();s.act(draw_action(s));catalog=s.branch_catalog(full=True)
    assert catalog['complete'] and catalog['coverage']==1
    with pytest.raises(ValueError):s.draw({'g':4})
    with pytest.raises(ValueError):s.draw({'g':3})

def test_cache_includes_action_and_history():
    s=start();root=s.fingerprint();s.act(draw_action(s));assert s.fingerprint()!=root
    s.draw({'g':1,'u':1,'e':1},True);old=s.fingerprint()
    s.current.particles[0].trial.tracker.target_completed(s.current.particles[0].state,s.targets[0]);assert s.fingerprint()!=old

def test_cancel_raises_and_does_not_publish_partial_result():
    s=start()
    with pytest.raises(InterruptedError):s.evaluate(20,cancel=lambda:True)
    assert s.current.analysis is None

def test_refine_unknown_hand_and_apply_preserves_usage_without_private_world():
    from src.effect_probability import sample_world
    import random
    s=start(scenario({'g':2,'u':3,'e':8,'w':7}));s.act(draw_action(s));s.draw({'u':1,'g':0})
    s.refine_hand({'d':1,'u':1,'e':1,'w':1});assert s.can_apply()[0]
    actual=s.apply_state();assert actual.training is None
    assert 'deck' not in actual.rule_context['public_goal_progress'] and 'prizes' not in actual.rule_context['public_goal_progress']
    reloaded=sample_world(actual,__import__('random').Random(3))
    assert reloaded.training['turn']==2 and len(reloaded.training['goal_progress']['used'])==1
    actual.validate()

def test_prize_result_is_random_and_updates_prize_posterior():
    s=start(scenario(prizes=2),prize_allowance=1)
    assert any(a[0]=='prize' for a in s.legal_actions())
    s.act(next(a for a in s.legal_actions() if a[0]=='prize'))
    assert s.current.random_kind=='prize'
    assert s.outcome_probability({'g':1})==Fraction(1,10)
    s.draw({'g':1},True)
    assert s.current.branch_probability==Fraction(1,10)
    assert s.state_summary()['known_hand']['g']==1 and all(p.state.unknown_prizes==1 for p in s.current.particles)
    assert not any(a[0]=='prize' for a in s.legal_actions())

def test_end_then_next_turn_resets_limits_and_allows_new_actions():
    s=PathSession(scenario(),[Target(frozenset({'g'}),horizon='next_turn_end')]);s.act(('end_turn','',{}));s.act(('next_turn','',{}))
    assert s.current.random_kind=='draw';s.draw({'e':1},True)
    assert s.state_summary()['turn']==3
    assert any(a[1]=='d' for a in s.legal_actions())
    s.act(('end_turn','',{}));assert s.current.node_type==PathNodeType.TERMINAL

def test_direct_nest_entry_is_not_hand_acquisition():
    from dataclasses import replace
    from src.goal_effects import NEST_TEXT
    state=scenario();state.deck.cards['d']=replace(state.deck.cards['d'],name='巢穴球',effect_text=NEST_TEXT)
    s=start(state);action=next(a for a in s.legal_actions() if a[0]=='nest_ball');s.act(action);s.choose_target(s.stage_options()[0])
    s.observe(s.observations()[0]['key']);s.select(['g'])
    assert s.current.particles[0].state.zones['board']['g']==1
    assert not s.current.particles[0].state.zones['hand'].get('g',0)
    assert not any(e.kind=='CardAcquired' and e.card_id=='g' for e in s.current.particles[0].trial.tracker.events)

def test_unknown_effect_is_na_and_timeout_never_publishes_partial():
    s=start(goal='resolve_effect');result=s.evaluate(4)
    assert result['selected'] is None
    other=start()
    with pytest.raises(TimeoutError):other.evaluate(100,time_limit=0)
    assert other.current.analysis is None

def test_two_ultra_balls_keep_multiplicity_and_paid_costs():
    s=start();s.act(draw_action(s));s.draw({'g':0,'u':2,'e':1},True)
    assert s.state_summary()['known_hand']['u']==2
    action=next(a for a in s.legal_actions() if a[1]=='u')
    s.act(action);s.choose_cost({'d':1,'e':1});s.observe(s.observations()[0]['key']);s.select(['g'])
    assert s.state_summary()['known_hand']['u']==1
    assert not any(a[1]=='u' for a in s.legal_actions())

def test_known_deck_count_forces_prize_and_sibling_no_contamination():
    state=scenario(prizes=2);state.known_deck_counts={'g':0}
    s=start(state);s.act(draw_action(s));assert s.outcome_probability({'g':1})==0
    with pytest.raises(ValueError):s.draw({'g':1})
    assert s.current.node_type==PathNodeType.CHANCE

def test_or_targets_and_action_evaluation_use_selected_action_not_parent_cache():
    s=PathSession(scenario(),[Target(frozenset({'g'})),Target(frozenset({'u'}))],mode='OR')
    s.evaluate(4);s.act(('end_turn','',{}));assert s.evaluate(4)['current_turn']==0

def test_search_resolution_keeps_physical_source_token_and_acquisition_method():
    state=scenario();state.zones['hand']={'u':1,'d':1,'e':2};state.zones['discard'].update(u=0,d=1,e=state.zones['discard']['e']-2)
    s=PathSession(state,[Target(frozenset({'u'}),goal='resolve_effect')]);s.act(next(a for a in s.legal_actions() if a[1]=='u'));s.choose_cost({'e':2})
    s.observe(s.observations()[0]['key']);s.select(['g'])
    assert s.evaluate(4)['selected']==1
    events=s.current.particles[0].trial.tracker.events
    assert any(e.kind=='CardEffectResolved' and e.card_id=='u' and e.token and e.details['success'] for e in events)
    assert any(e.kind=='CardAcquired' and e.card_id=='g' and e.acquisition_method.value=='deck_search' for e in events)

def test_remaining_known_prefix_is_preserved_physically_and_after_apply():
    s=start(known_top=['g','u','e','u']);s.act(draw_action(s));s.draw({'g':1,'u':1,'e':1},True)
    for p in s.current.particles:
        assert p.state.training['_path_order']['top']==['u']
        assert p.state.training['deck_order'][0]=='u'
    actual=s.apply_state();assert actual.rule_context['known_deck_top']==['u']
    restored=PathSession(actual,s.targets);assert all(p.state.training['deck_order'][0]=='u' for p in restored.current.particles)

def test_statistics_respect_new_public_order_without_affecting_legacy_states():
    from src.typed_probability import analyze_typed
    from src.acquisition_probability import analyze_acquisition
    state=scenario();state.rule_context['known_deck_top']=['g']
    result=analyze_typed(state,[Target(frozenset({'g'}))],samples=5,context={'turn':2})
    assert result['targets'][0]['deadlines']['current_turn']['total_acquisition']==1
    with pytest.raises(ValueError,match='已知牌庫順序'):analyze_acquisition(state,[Target(frozenset({'g'}))],samples=1)
