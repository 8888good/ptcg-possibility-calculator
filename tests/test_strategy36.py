from collections import Counter
from fractions import Fraction as F
from copy import deepcopy
import json,random
import pytest
from src.models import Card,Deck,GameState
from src.probability import Target
from src.strategy_search import analyze,Search,Value,rank,report_value
from src.interactive_path import PathSession
from src.resource_ledger import ledger

def draw_state(thinners=0):
    cards={'g':Card('g','關鍵物品','I','trainer',subtype='物品卡'), 'b':Card('b','起始寶可夢','I','basic_pokemon'),
        'd':Card('d','抽一張','I','trainer',subtype='物品卡',effect_text='從自己的牌庫抽出1張卡。'),
        'e':Card('e','基本火能量',kind='basic_energy',basic_energy_type='火')}
    counts={'g':3,'b':1,'d':1,'e':55};hidden=Counter(g=3,e=27);hand={'d':1}
    if thinners:
        from src.training import EFFECTS
        cards.update(u=Card('u','高級球','I','trainer',subtype='物品卡',effect_text=EFFECTS['ultra_ball'][1]),x=Card('x','非目標寶可夢','I','basic_pokemon'))
        counts.update(u=thinners,x=thinners);counts['e']-=2*thinners;hidden['e']-=thinners;hidden['x']=thinners;hand.update(u=thinners,e=thinners*2)
    s=GameState(Deck('精確策略合成資料',cards,counts),unknown_prizes=0);s.zones['board']={'b':1};s.battlefield['active']={'b':1};s.zones['hand']=hand
    s.zones['discard']={k:q-hidden[k]-hand.get(k,0)-s.zones['board'].get(k,0) for k,q in counts.items()};s.rule_context.update(turn=2,first_player=False);s.validate();return s

def test_raw_probability_then_physical_cost_lexicographic_and_ties():
    v=lambda p,c:Value(F(p),F(c),[],{})
    assert rank(v(F(8504,10000),4))>rank(v(F(8496,10000),0))
    assert rank(v(F(85,100),2))>rank(v(F(85,100),4))
    assert rank(v(F(85,100),2))==rank(v(F(85,100),2))

def test_only_two_searches_and_exact_draw_probability_and_snapshot_coherence():
    s=draw_state();r=analyze(s,[Target(frozenset({'g'}))],samples=100,particle_limit=32,search_node_limit=2000,search_depth=8,search_time_limit=10)
    assert r['strategy_comparison']['search_tasks']==2 and len(r['strategies'])==2
    assert r['goal_probability']==pytest.approx(.1)
    assert r['strategies'][0]['expected_cards_consumed']==1
    assert r['strategies'][0]['is_exact']
    assert r['strategies'][1]['same_steps_as_unrestricted']
    assert r['strategies'][0]['first_action']=='使用「抽一張」'
    assert 'meowth_used_best' not in r['strategy_comparison']

def test_thinning_three_non_targets_uses_real_transitions_and_exact_probability():
    s=draw_state(3);p=PathSession(s,[Target(frozenset({'g'}))])
    for _ in range(3):
        action=next(a for a in p._concrete_actions() if a[1]=='u' and a[2].get('discard')=={'e':2})
        p.act(action);p.observe(p.observations()[0]['key']);p.select(['x'])
    assert p.current.particles[0].state.deck_size()==27
    p.act(next(a for a in p._concrete_actions() if a[1]=='d'))
    assert p.outcome_probability({'g':1})==F(3,27)
    p.draw({'g':1});p.act(('end_turn','',{}))
    state=p.current.particles[0].state;record=ledger(p.current.particles[0].trial.tracker.events,state.deck.cards,final_deck=state.training['deck_order'])
    assert record['cumulative_cards_consumed']==10  # 3 balls, 6 costs, draw Item
    assert any(x['deck_size_before']==30 and x['deck_size_after']==29 for x in record['deck_thinning'])

def test_search_retains_thinning_even_without_a_direct_target_search():
    s=draw_state(1);p=PathSession(s,[Target(frozenset({'g'}))])
    assert any(choice[1][1]=='u' for choice in Search().choices(p) if choice[0]=='act')
    from src.relevant_cards import RelevantCardAnalyzer
    assert '壓縮' in ' '.join(RelevantCardAnalyzer().analyze(p.current.particles[0].state,p.targets)['u'])

def test_optimal_search_can_choose_non_target_thinning_before_drawing():
    r=analyze(draw_state(1),[Target(frozenset({'g'}))],samples=100,particle_limit=32,search_node_limit=3000,search_depth=10,search_time_limit=15)
    a=r['strategies'][0]
    assert a['goal_probability']==pytest.approx(3/29) and '高級球' in a['first_action']
    assert a['expected_cards_consumed']==pytest.approx(4)

def test_cost_events_are_deduplicated_and_investments_and_recovery_separate():
    s=draw_state(1);cards=s.deck.cards
    def e(kind,cid,token,src='',dst='',action=1):return dict(kind=kind,card_id=cid,token=token,source_zone=src,destination_zone=dst,turn=2,action_index=action,details={})
    events=[e('CardMoved','u','u0','hand','discard'),e('CardPlayed','u','u0','hand','discard'),
        e('CardMoved','e','e0','hand','discard'),e('CardMoved','e','e1','hand','discard'),e('CardMoved','x','x0','hand','board'),
        e('CardMoved','u','u0','discard','hand',2),e('CardMoved','u','u0','hand','discard',3),e('CardPlayed','u','u0','hand','discard',3)]
    row=ledger(events,cards)
    assert row['cumulative_cards_consumed']==4 and row['unique_cards_consumed']==3 and row['net_cards_consumed']==3
    assert len(row['investments'])==1 and row['events'][0]['recovered']

def meow_state(draw=False):
    from src.importers import import_text
    from pathlib import Path
    original=import_text((Path('examples/turziW-cHLVVq-ydvpHm.json')).read_text(encoding='utf-8'))
    meow=original.deck.cards['TW-18038']
    cards={'m':__import__('dataclasses').replace(meow,card_id='TW-18038'),'g':Card('g','關鍵支援者','J','trainer',subtype='支援者卡'),
           'b':Card('b','起始寶可夢','I','basic_pokemon'),'d':Card('d','抽一張','I','trainer',subtype='物品卡',effect_text='從自己的牌庫抽出1張卡。'),
           'e':Card('e','基本火能量',kind='basic_energy',basic_energy_type='火')}
    cards['TW-18038']=cards.pop('m');counts={'TW-18038':1,'g':1,'b':1,'d':1,'e':56}
    s=GameState(Deck('實際版本喵喵效果合成情境',cards,counts),unknown_prizes=0);s.zones['board']={'b':1};s.battlefield['active']={'b':1}
    s.zones['hand']={'d':1} if draw else {'TW-18038':1}
    hidden=Counter({'TW-18038':1,'g':1} if draw else {'g':1})
    s.zones['discard']={k:q-hidden[k]-s.zones['hand'].get(k,0)-s.zones['board'].get(k,0) for k,q in counts.items()}
    s.rule_context.update(turn=2,first_player=False);s.validate();return s

def test_meow_forbidden_is_independent_and_real_effect_usage_classified():
    s=meow_state();r=analyze(s,[Target(frozenset({'g'}))],samples=20,particle_limit=16,search_node_limit=160,search_time_limit=2)
    a,b=r['strategies'];assert a['goal_probability']==1 and b['goal_probability']==0
    assert a['meowth_usage_mode']=='used' and b['meowth_usage_mode']=='not_used'
    assert a['meowth_usage_probability']==1 and b['meowth_usage_probability']==0
    assert all(not any(e['kind']=='AbilityUsed' and e['details'].get('ability')=='meow_catch' for e in example['events']) for example in b['examples'])

def test_conditional_meow_usage_is_not_a_forced_use_category():
    r=analyze(meow_state(True),[Target(frozenset({'g'}))],samples=20,particle_limit=16,search_node_limit=300,search_depth=9,search_time_limit=3)
    a,b=r['strategies'];assert a['goal_probability']>=b['goal_probability']
    assert a['meowth_usage_mode']=='conditional' and 0<a['meowth_usage_probability']<1
    assert '視結果使用' in a['title']

def test_approximate_budget_never_claims_proven_optimal_and_separate_cache():
    p=PathSession(draw_state(),[Target(frozenset({'g'}))]);a=Search(False,max_nodes=0,time_limit=0);b=Search(True,max_nodes=0,time_limit=0)
    value=a.walk(p);assert not value.complete
    r=report_value(value,p,'first',0,'unrestricted',a)
    assert r['optimality_status']=='best_found' and not r['is_exact']
    assert a.cache is not b.cache and a.forbidden!=b.forbidden
