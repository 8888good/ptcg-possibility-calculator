from collections import Counter
from copy import deepcopy
from pathlib import Path
from fractions import Fraction
import json,random
import pytest
from src.importers import import_text
from src.models import GameState
from src.effect_probability import sample_world
from src.probability import Target
from src.advanced_effects import profile,ability_key
from src.current_turn_effects import effect_key,energy_provision,claim_bonus,bonus_actions
from src.rule_engine import RuleEngine
from src.interactive_path import PathSession,PathNodeType
from src.shared_analysis import analyze
from src.training import begin_turn,apply_effect
from src.resource_ledger import ledger

G='basic-energy:草';O='TW-14677';H='TW-10907';R='TW-18492';B='TW-11701';MEGA='TW-14025';BUG='TW-11675';L='TW-17200';C='TW-13963'

def world(hand,board=None,deck=None,prizes=None,**facts):
    base=import_text(Path('examples/grass-zone-deck.json').read_text(encoding='utf-8'))
    s=GameState(deepcopy(base.deck),unknown_prizes=0);s.zones['hand']=dict(hand);s.zones['prize']=dict(prizes or {})
    for slot,counts in (board or {'active':{C:1}}).items():s.battlefield[slot]=dict(counts)
    s.zones['board']=dict(sum((Counter(v) for v in s.battlefield.values()),Counter()))
    if deck is not None:s.zones['discard']={k:q-s.zones['hand'].get(k,0)-s.zones['prize'].get(k,0)-s.zones['board'].get(k,0)-deck.get(k,0) for k,q in s.deck.counts.items()}
    s.rule_context.update(turn=2,first_player=False,**facts);s.validate()
    s=sample_world(s,random.Random(37),s.rule_context)
    s.training['entered_turn']={slot:0 for slot,counts in s.battlefield.items() if counts and slot!='stadium'};s.validate();return s

def search(s,target,**kwargs):
    return analyze(s,[target],samples=100,particle_limit=32,search_node_limit=800,search_depth=7,search_time_limit=12,**kwargs).probability_report

@pytest.mark.parametrize('pre',['TW-10555','TW-10426'])
def test_real_hydrapple_both_dipplin_printings_evolve(pre):
    s=world({H:1},board={'active':{C:1},'bench1':{pre:1}})
    assert profile(s.deck.cards[H])['evolves_from']=='裹蜜蟲'
    action=RuleEngine.legal_actions(s,H,'evolve','bench1')[0]
    out=RuleEngine.execute(s,action);out.validate();assert out.pokemon_stack('bench1')==[pre,H]

def test_parser_follows_branch_instead_of_all_previous_stage_species():
    from src.website import DetailParser,parse_pokemon_profile
    s=world({});c=s.deck.cards[H]
    html='<p class="mainInfomation"><img src="/energy/Grass.png"></p><ul class="evolutionStep first"><li class="step"><a>啃果蟲</a></li><li><ul class="evolutionStep second"><li class="step"><a>蘋裹龍</a></li><li class="step"><a>豐蜜龍</a></li><li class="step"><a>裹蜜蟲</a></li><li><ul class="evolutionStep third"><li class="step active"><a>蜜集大蛇ex</a></li></ul></li></ul></li></ul>'
    p=DetailParser();p.feed(html);assert json.loads(parse_pokemon_profile(p.root,c,'2階進化'))['evolves_from']=='裹蜜蟲'

def test_syrup_attaches_to_chosen_pokemon_heals_and_has_per_copy_limit():
    s=world({G:2},board={'active':{O:1},'bench1':{H:1}},damage_by_slot={'active':50,'bench1':10})
    p=PathSession(s,[Target(frozenset({H}),goal='resolve_effect')]);saved=s.to_dict()
    action=next(a for a in p._concrete_actions() if a[0]=='use_ability' and a[1]==H and a[2].get('destination')=='active')
    p.act(action);after=p.current.particles[0]
    assert after.state.battlefield['active'][G]==1 and after.state.training['damage_by_slot']['active']==20
    assert not after.state.training.get('energy_attached')
    assert not RuleEngine.legal_actions(after.state,H,'activate_ability')
    assert after.trial.metrics(after.state,p.targets[0],0,'current_turn')['effect_resolved'] is True
    assert any(e.kind=='DamageHealed' and e.details['hp']==30 for e in after.trial.tracker.events)
    assert ledger(after.trial.tracker.events,s.deck.cards)['cumulative_cards_consumed']==0
    assert s.to_dict()==saved

def test_syrup_heals_only_existing_damage_and_evolution_is_in_probability_search():
    s=world({H:1,G:1},board={'active':{C:1},'bench1':{'TW-10555':1}},deck={G:1},damage_by_slot={'active':10})
    r=search(s,Target(frozenset({H}),goal='activate_ability'))
    assert [x['goal_probability'] for x in r['strategies']]==[1,1]
    assert any(e['kind']=='PokemonEvolved' for e in r['strategies'][0]['examples'][0]['events'])

def test_overgrowth_passive_not_an_activation_and_no_physical_duplication_or_stacking():
    s=world({},board={'active':{C:1,G:1},'bench1':{MEGA:1},'bench2':{MEGA:1}})
    assert energy_provision(s,'active')=={'physical':{'草':1},'units':{'草':2},'grass_doubled':True}
    assert ability_key(s.deck.cards[MEGA]) is None and RuleEngine.legal_actions(s,MEGA,'resolve_effect')==[]
    r=search(s,Target(frozenset({MEGA}),goal='resolve_effect',count=2))
    assert [x['goal_probability'] for x in r['strategies']]==[1,1]
    p=PathSession(s,[Target(frozenset({MEGA}),goal='resolve_effect')]);p=PathSession.from_dict(json.loads(json.dumps(p.to_dict())))
    assert p.state_summary()['provided_energy']['active']['units']['草']==2
    s.training['passive_abilities_suppressed']=True;assert energy_provision(s,'active')['units']['草']==1

@pytest.mark.parametrize('prizes,legal',[(4,False),(3,True),(2,True),(1,True),(0,True)])
def test_red_prize_condition_and_real_opponent_counts(prizes,legal):
    s=world({R:1},deck={G:4},opponent_prizes_remaining=prizes,opponent_hand_count=5,opponent_deck_count=10)
    assert effect_key(s.deck.cards[R])=='red_card'
    actions=RuleEngine.legal_actions(s,R);assert bool(actions)==legal
    if not legal:return
    before=list(s.training['deck_order']);out=RuleEngine.execute(s,actions[0]);assert out.training['opponent_hand_count']==3 and out.training['opponent_deck_count']==12
    assert out.training['deck_order']==before and sum(out.zones['hand'].values())==0 and out.zones['discard'][R]==1
    assert out.training['opponent_effects'][-1]['shuffled_returned_hand_only']

def test_red_zero_hand_forbidden_official_ruling_and_unknown_counts_stay_unknown():
    s=world({R:1},opponent_hand_count=0);assert not RuleEngine.legal_actions(s,R)
    s=world({R:1});out=RuleEngine.execute(s,RuleEngine.legal_actions(s,R)[0])
    assert out.training['opponent_hand_count'] is None and out.training['opponent_deck_count'] is None
    assert out.training['opponent_effects'][-1]['draw_bounds']==[0,3]
    s=world({R:1},opponent_hand_count=1,opponent_deck_count=0);out=apply_effect(s,R);assert out.training['opponent_hand_count']==1 and out.training['opponent_deck_count']==0

def test_red_real_play_changes_lillie_shuffle_probability_without_faking_own_draws():
    known={H:2,MEGA:2,'TW-10555':1,'TW-10426':1}
    s=world({R:1,L:1},deck={BUG:1,G:7},prizes=known,opponent_prizes_remaining=3,opponent_hand_count=5,opponent_deck_count=10)
    r=search(s,Target(frozenset({BUG})))
    assert [p['goal_probability'] for p in r['strategies']]==[1,1]
    assert r['strategies'][0]['expected_cards_consumed']==2
    assert '特殊紅牌' in r['strategies'][0]['first_action']
    s.training['opponent_prizes_remaining']=4
    r=search(s,Target(frozenset({BUG})))
    assert [p['goal_probability'] for p in r['strategies']]==pytest.approx([8/9,8/9])

def test_briar_card_effect_and_bonus_do_not_invent_attack_or_normal_prizes():
    s=world({B:1},deck={G:1},prizes={G:1,BUG:1},opponent_prizes_remaining=2)
    p=PathSession(s,[Target(frozenset({B}),goal='resolve_effect')]);p.act(('use_card',B,{}));particle=p.current.particles[0]
    assert particle.state.supporter_usage_count==1
    assert not bonus_actions(particle.state)
    assert particle.trial.metrics(particle.state,p.targets[0],0,'current_turn')['effect_resolved']
    with pytest.raises(ValueError):claim_bonus(particle.state)
    s.training['opponent_prizes_remaining']=3;assert RuleEngine.legal_actions(s,B)==[]

def test_briar_conditional_known_bonus_is_optimized_and_ends_turn():
    s=world({B:1},deck={G:1},prizes={G:1,BUG:1},opponent_prizes_remaining=2,tera_knockout_assumed=True)
    r=search(s,Target(frozenset({BUG})))
    assert [p['goal_probability'] for p in r['strategies']]==[1,1]
    p=PathSession(s,[Target(frozenset({BUG}))]);p.act(('use_card',B,{}));p.act(('briar_bonus',B,{'known_prize':BUG}))
    assert p.current.node_type==PathNodeType.TERMINAL and p.current.particles[0].state.zones['hand'][BUG]==1
    assert p.current.particles[0].state.zones['prize'][G]==1 and p.legal_actions()==[]
    restored=PathSession.from_dict(json.loads(json.dumps(p.to_dict())));assert restored.current.node_type==PathNodeType.TERMINAL
    out=begin_turn(restored.current.particles[0].state);assert not out.training.get('briar_bonus') and not out.training.get('tera_knockout_assumed')

def test_briar_unknown_bonus_probability_and_deadline_are_not_double_counted():
    s=world({B:1},deck={G:1},prizes={G:1,BUG:1},opponent_prizes_remaining=2,tera_knockout_assumed=True)
    s.zones['prize']={};s.unknown_prizes=2;s.training['prizes']=[G,BUG];s.known_deck_counts={G:1};s.training.pop('goal_progress',None);s.validate()
    p=PathSession(s,[Target(frozenset({BUG}))]);p.act(('use_card',B,{}));p.act(('briar_bonus',B,{}))
    assert p.current.random_kind=='prize' and p.outcome_probability({BUG:1})==Fraction(1,2)
    p.draw({BUG:1},complete=True);assert p.current.node_type==PathNodeType.TERMINAL and p.legal_actions()==[]
    assert p.current.particles[0].state.unknown_prizes==1

def test_context_sampling_and_public_export_keep_new_effect_facts():
    s=world({R:1},opponent_prizes_remaining=4,opponent_hand_count=5,damage_by_slot={'active':40})
    p=PathSession(s,[Target(frozenset({R}))]);out=p.apply_state()
    assert out.rule_context['opponent_prizes_remaining']==4 and out.rule_context['damage_by_slot']['active']==40
    q=PathSession(out,[Target(frozenset({R}))]);assert not RuleEngine.legal_actions(q.current.particles[0].state,R)

def test_bonus_next_start_stops_before_natural_draw_and_expires():
    s=world({B:1},deck={G:2},prizes={G:1,BUG:1},opponent_prizes_remaining=2,tera_knockout_assumed=True)
    p=PathSession(s,[Target(frozenset({BUG}),horizon='next_turn_start')]);p.act(('use_card',B,{}));p.act(('briar_bonus',B,{'known_prize':BUG}))
    assert p.current.node_type==PathNodeType.TURN
    assert {a[0] for a in p.legal_actions()}=={'next_turn_start'}
    p.act(('next_turn_start','',{}));assert p.current.node_type==PathNodeType.TERMINAL
    state=p.current.particles[0].state;assert len(state.training['deck_order'])==2
    assert not state.training.get('briar_bonus') and not state.training['tera_knockout_assumed']

def test_passive_explicit_effect_name_and_next_start_roundtrip():
    s=world({},board={'active':{C:1,G:1},'bench1':{MEGA:1}},deck={G:1})
    r=search(s,Target(frozenset({MEGA}),goal='resolve_effect',ability='繁茂',horizon='next_turn_start'))
    assert [p['goal_probability'] for p in r['strategies']]==[1,1]

@pytest.mark.parametrize('facts',[{'opponent_prizes_remaining':True},{'opponent_prizes_remaining':7},{'opponent_deck_count':-1},{'damage_by_slot':{'active':13}}])
def test_invalid_public_effect_conditions_are_rejected(facts):
    with pytest.raises(ValueError):world({},**facts)

def test_effect_condition_dialog_updates_real_state_and_snapshot(qtbot=None):
    from PySide6.QtWidgets import QApplication
    from src.effect_conditions_ui import EffectConditionsDialog
    from src.analysis_snapshot import AnalysisInputSnapshot
    app=QApplication.instance() or QApplication([]);s=world({R:1});d=EffectConditionsDialog(None,s)
    d.values['opponent_prizes_remaining'].setValue(4);d.damage['active'].setValue(50);d.ko.setChecked(True);new=d.value()
    assert new.training['opponent_prizes_remaining']==4 and new.training['damage_by_slot']['active']==50
    snap=AnalysisInputSnapshot.capture(new,[Target(frozenset({R}))]);assert '4 張' in snap.public_details()
    assert RuleEngine.legal_actions(new,R)==[] and s.training.get('opponent_prizes_remaining') is None
    d.close();app.processEvents()
