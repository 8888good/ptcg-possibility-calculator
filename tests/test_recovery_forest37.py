from copy import deepcopy
from fractions import Fraction
import json
import pytest
from src.probability import Target
from src.rule_engine import RuleEngine
from src.advanced_effects import play_hand_to_slot
from src.training import apply_effect
from src.interactive_path import PathSession
from src.shared_analysis import analyze
from src.auto_support import support_rows
from src.resource_ledger import ledger
from src.version import APP_VERSION,RULES_REVISION
from test_current_effects37 import world,G,O,H,L,MEGA,C

N='TW-14201';W='TW-11693';F='TW-14842';BASIC='TW-14023';MID='TW-14024'

def sparse_discard(s,keep):
    s.zones['lost']={k:q-keep.get(k,0) for k,q in s.zones['discard'].items() if q-keep.get(k,0)>0}
    s.zones['discard']=dict(keep);s.training.pop('goal_progress',None);s.validate();return s

def report(s,target):return analyze(s,[target],samples=100,particle_limit=32,search_node_limit=800,search_depth=8,search_time_limit=12).probability_report

def test_stretcher_recovers_rule_pokemon_while_lana_excludes_it():
    s=world({N:1,W:1},deck={G:1});before=s.to_dict()
    a=RuleEngine.legal_actions(s,N);assert any(x[2].get('target')==O for x in a)
    out=RuleEngine.execute(s,('use_card',N,{'target':O}));assert out.zones['hand'][O]==1
    assert out.zones['discard'][N]==s.zones['discard'].get(N,0)+1 and out.training['deck_order']==s.training['deck_order']
    paid=RuleEngine.execute(s,('use_card',W,{}))
    from src.zone_effects import choices,finish
    assert O not in choices(paid) and MEGA in choices(paid)
    with pytest.raises(ValueError):finish(paid,[O])
    assert s.to_dict()==before

def test_lana_recovers_three_physical_copies_and_pays_one_supporter():
    s=world({W:1},deck={G:1});p=PathSession(s,[Target(frozenset({G}),count=2)])
    p.act(('use_card',W,{}));p.observe(p.observations()[0]['key']);p.select([G,G,MEGA])
    particle=p.current.particles[0];out=particle.state
    assert out.zones['hand'][G]==2 and out.zones['hand'][MEGA]==1
    assert out.supporter_usage_count==1 and out.training['deck_order']==s.training['deck_order']
    assert out.known_deck_counts==s.known_deck_counts and out.training['rng_step']==s.training['rng_step']
    acquisitions=[e for e in particle.trial.tracker.events if e.kind=='CardAcquired' and e.acquisition_method and e.acquisition_method.value=='discard_recovery']
    assert len(acquisitions)==3 and len({e.token for e in acquisitions})==3
    assert ledger(particle.trial.tracker.events,out.deck.cards)['cumulative_cards_consumed']==1

def test_recovered_energy_is_a_followup_draw_resource_in_strategy_search():
    s=sparse_discard(world({N:1},board={'active':{O:1}},deck={L:4,G:8}),{G:1})
    r=report(s,Target(frozenset({L})))
    assert [x['goal_probability'] for x in r['strategies']]==pytest.approx([1/3,1/3])
    assert '夜間擔架' in r['strategies'][0]['first_action']
    assert r['strategies'][0]['expected_cards_consumed']==1

def test_lana_two_energy_two_teal_draws_and_supporter_rights_are_accounted_for():
    s=sparse_discard(world({W:1},board={'active':{O:1},'bench1':{O:1}},deck={L:1,G:9}),{G:2})
    r=report(s,Target(frozenset({L})))
    assert [x['goal_probability'] for x in r['strategies']]==pytest.approx([.2,.2])
    r=report(s,Target(frozenset({L}),goal='legally_usable'))
    assert [x['goal_probability'] for x in r['strategies']]==[0,0]

def test_forest_raw_desktop_core_allows_fresh_chain_without_rewriting_timing():
    s=world({MID:1,MEGA:1},board={'active':{BASIC:1},'stadium':{F:1}},deck={G:1});s.training['entered_turn']={'active':2}
    first=play_hand_to_slot(s,MID,'active');last=play_hand_to_slot(first,MEGA,'active')
    assert last.pokemon_stack('active')==[BASIC,MID,MEGA]
    assert last.training['entered_turn']['active']==2 and last.training['evolved_turn']['active']==2
    assert s.pokemon_stack('active')==[BASIC]

def test_forest_still_obeys_first_turn_family_and_evolution_lock():
    s=world({MID:1,MEGA:1},board={'active':{BASIC:1},'stadium':{F:1}},deck={G:1});s.training['entered_turn']={'active':2}
    with pytest.raises(ValueError):play_hand_to_slot(s,MEGA,'active')
    s.training['turn']=1
    with pytest.raises(ValueError):play_hand_to_slot(s,MID,'active')
    s.training['turn']=0
    with pytest.raises(ValueError):play_hand_to_slot(s,MID,'active')
    s.training['turn']=2;s.training['evolution_locked']=True
    with pytest.raises(ValueError):play_hand_to_slot(s,MID,'active')
    s.training['evolution_locked']=False;first=play_hand_to_slot(s,MID,'active')
    removed=first.transfer(F,'stadium','discard')
    with pytest.raises(ValueError):play_hand_to_slot(removed,MEGA,'active')

def test_forest_effect_records_ordinary_evolution_without_activation_action():
    s=world({MID:1},board={'active':{BASIC:1},'stadium':{F:1}},deck={G:1});s.training['entered_turn']={'active':2}
    p=PathSession(s,[Target(frozenset({F}),goal='resolve_effect')]);p.act(('play_card',MID,'active'));particle=p.current.particles[0]
    assert particle.trial.metrics(particle.state,p.targets[0],0,'current_turn')['effect_resolved']
    effects=[e for e in particle.trial.tracker.events if e.kind=='StadiumEffectUsed']
    assert len(effects)==1 and effects[0].card_id==F and effects[0].token
    assert not any(e.kind=='AbilityUsed' for e in particle.trial.tracker.events)
    assert next(r for r in support_rows(s) if r['card_id']==F)['status']=='已支援'

def test_lana_recover_chain_then_forest_evolution_is_in_joint_strategy():
    s=sparse_discard(world({W:1,F:1},deck={G:1}),{BASIC:1,MID:1,MEGA:1})
    r=report(s,Target(frozenset({MEGA}),goal='evolve'))
    assert [x['goal_probability'] for x in r['strategies']]==[1,1]
    assert r['strategies'][0]['expected_cards_consumed']==1

def test_bounded_fallback_plans_verified_recovery_ancestors_with_public_information():
    from src.strategy_search import Search
    s=sparse_discard(world({W:1,F:1},deck={G:1}),{BASIC:1,MID:1,MEGA:1})
    p=PathSession(s,[Target(frozenset({MEGA}),goal='evolve')]);original=p.to_dict()
    for forbidden in (False,True):
        value=Search(forbidden,max_nodes=0,max_depth=0,time_limit=None).rollout(p,1)
        assert value.probability==1 and not value.complete
        events=value.leaves[0][1].trial.tracker.events
        recovered=[e for e in events if e.kind=='CardAcquired' and e.acquisition_method.value=='discard_recovery']
        assert {e.card_id for e in recovered}=={BASIC,MID,MEGA}
    assert p.to_dict()==original

def test_recovery_dialog_exact_selection_limits_filters_and_cancel():
    from PySide6.QtWidgets import QApplication,QDialogButtonBox
    from src.recovery_ui import RecoveryDialog
    app=QApplication.instance() or QApplication([]);s=world({N:1,W:1},deck={G:1});before=s.to_dict()
    d=RecoveryDialog(None,s,N);ok=d.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert O in d.spins and not ok.isEnabled();d.spins[O].setValue(1);assert ok.isEnabled()
    out=d.value();assert out.zones['hand'][O]==1
    d.reject();assert s.to_dict()==before
    d=RecoveryDialog(None,s,W);assert O not in d.spins and G in d.spins
    d.spins[G].setValue(2);d.spins[MEGA].setValue(1);assert d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    d.spins[MID].setValue(1);assert not d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    with pytest.raises(ValueError):d.value()
    assert s.to_dict()==before;d.reject();app.processEvents()

def test_recovery_dialog_respects_item_and_supporter_locks():
    from PySide6.QtWidgets import QApplication,QDialogButtonBox
    from src.recovery_ui import RecoveryDialog
    app=QApplication.instance() or QApplication([])
    for card,flag in [(N,'item_locked'),(W,'supporter_locked')]:
        s=world({card:1},deck={G:1});s.training[flag]=True;d=RecoveryDialog(None,s,card)
        assert not d.spins and not d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled();d.reject()
    app.processEvents()

def test_same_version_rules_update_drops_old_probabilities_keeps_history():
    s=world({MID:1},board={'active':{BASIC:1},'stadium':{F:1}},deck={G:1});p=PathSession(s,[Target(frozenset({MID}),goal='evolve')])
    p.act(('play_card',MID,'active'));p.current.analysis={'selected':.123};data=p.to_dict()
    assert data['version']==APP_VERSION=='3.7' and data['rules_revision']==RULES_REVISION
    fresh=PathSession.from_dict(json.loads(json.dumps(data)));assert fresh.current.analysis['selected']==.123
    data.pop('rules_revision');old=PathSession.from_dict(json.loads(json.dumps(data)))
    assert old.current_id==p.current_id and len(old.nodes)==len(p.nodes)
    assert all(n.analysis is None for n in old.nodes.values()) and old.strategy_comparison is None
    assert '規則已更新' in old.rule_update_note
