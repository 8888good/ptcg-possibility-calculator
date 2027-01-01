from collections import Counter
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache
from math import comb
from pathlib import Path
import json,random,pytest
from src.models import Card,Deck,GameState
from src.shared_effects import binding,program,draw_count,draw_status,ability_status
from src.rule_engine import RuleEngine
from src.training import apply_effect,begin_turn
from src.advanced_effects import use_ability,ability_key
from src.effect_probability import sample_world,Policy
from src.probability import Target
from src.analysis_events import EventTracker
from src.analysis_models import AcquisitionMethod as AM
from src.interactive_path import PathSession,PathNodeType
from src.goal_progress import ensure

@lru_cache(maxsize=1)
def snapshot():return json.loads((Path(__file__).parents[1]/'outputs/hij-community-tc.json').read_text(encoding='utf8'))

def printing(cid):
    d=next(d for d in snapshot() if d['url'].rstrip('/').split('/')[-1]==cid[3:])
    pokemon=d['card_type']=='Pokémon'
    text='\n'.join(a['effect'] for a in d.get('abilities',[])+d.get('attacks',[]) if a.get('effect')) if pokemon else d['effect']
    return Card(cid,d['name'],d['regulation'],'basic_pokemon' if pokemon and d['stage']=='基礎' else 'pokemon' if pokemon else 'trainer',effect_text=text,subtype='' if pokemon else d['card_type'])

def state_for(card,hand=None,hidden=None,board=None,first=False,context=None):
    cards={card.card_id:card,'g':Card('g','共用效果測試目標','I','basic_pokemon'),
        'b':Card('b','共用效果測試起始寶可夢','I','basic_pokemon'),
        'e':Card('e','基本火能量',kind='basic_energy',basic_energy_type='火')}
    counts={card.card_id:2,'g':4,'b':1,'e':53}
    s=GameState(Deck('共用效果合成測試',cards,counts),unknown_prizes=0)
    s.zones['hand']=hand if hand is not None else {card.card_id:1}
    s.battlefield.update(board or {'active':{'b':1}})
    s.zones['board']=dict(sum((Counter(row) for row in s.battlefield.values()),Counter()))
    pool=Counter(hidden or {'g':2,'e':8})
    s.zones['discard']={cid:q-pool[cid]-s.zones['hand'].get(cid,0)-s.zones['board'].get(cid,0) for cid,q in counts.items()}
    s.rule_context.update(turn=1 if first else 2,first_player=first,**(context or {}));s.validate()
    return s

def concrete(s):return sample_world(s,random.Random(41),s.rule_context)

def test_full_text_programs_and_binding_guards():
    from scripts.build_shared_effects import compile_text
    c=printing('TW-10511');assert program(c)['hand']=='discard'
    assert program(replace(c,card_id='imported-alias',name='同完整卡文的測試支援者'))==program(c)
    assert program(replace(c,effect_text=c.effect_text+'然後，將1張卡丟棄。')) is None
    assert program(replace(c,subtype='物品卡')) is None
    assert program(replace(c,mark='G')) is None
    p=printing('TW-12672');assert binding(p) and ability_key(p)=='shared_draw'
    assert binding(replace(p,name='其他寶可夢')) is None
    assert ability_key(replace(p,effect_text=p.effect_text+'追加條件。')) is None
    assert compile_text('Draw 3 cards. Then discard a card.') is None
    assert compile_text('Discard your hand and draw 5 cards.')['hand']=='discard'
    assert compile_text('Draw cards until you have 5 cards in your hand.')['draw']['mode']=='until'

def test_carmine_first_turn_discards_real_copies_without_using_goals():
    c=printing('TW-10511');s=concrete(state_for(c,{c.card_id:1,'g':1,'e':2},hidden={'e':10},first=True))
    ensure(s);tracker=EventTracker(s)
    assert RuleEngine.legality(s,c.card_id)[0] is True
    new=RuleEngine.execute(s,('use_card',c.card_id,{}));tracker.observe(s,new,('use_card',c.card_id,{}))
    assert sum(new.zones['hand'].values())==5 and not new.zones['hand'].get('g')
    assert new.zones['discard']['g']==s.zones['discard']['g']+1
    assert new.zones['discard']['e']==s.zones['discard']['e']+2
    assert new.supporter_usage_count==1 and new.training['first_player']
    assert all(ensure(new)['cards'][token]==c.card_id for token in ensure(new)['used'])
    assert not any(e.kind=='CardPlayed' and e.card_id=='g' for e in tracker.events)
    assert {e.acquisition_method for e in tracker.events if e.kind=='CardAcquired' and not e.details.get('initial')}=={AM.SUPPORTER_DRAW}
    new.training['supporter_locked']=True
    assert RuleEngine.legality(new,c.card_id)[0] is False

def test_carmine_exact_original_path_probability_uses_five_draws():
    c=printing('TW-10511');s=state_for(c,{c.card_id:1,'e':2},first=True,context={'energy_attachment_locked':True})
    original=s.to_dict();path=PathSession(s,[Target(frozenset({'g'}))])
    action=next(a for a in path.legal_actions() if a[1]==c.card_id)
    path.act(action)
    assert path.current.node_type==PathNodeType.CHANCE
    assert path.outcome_probability({'g':1})==Fraction(comb(2,1)*comb(8,4),comb(10,5))
    assert path.outcome_probability({'g':0})==Fraction(comb(8,5),comb(10,5))
    paid=path.current.particles[0].state
    assert paid.zones['discard']['e']==s.zones['discard']['e']+2
    assert paid.supporter_usage_count==1
    path.draw({'g':1,'e':4},True)
    assert path.state_summary()['known_hand']=={'g':1,'e':4}
    assert s.to_dict()==original

@pytest.mark.parametrize('prizes,count',[(6,4),(3,8),(0,8)])
def test_lacey_and_emcee_public_opponent_prize_count(prizes,count):
    c=printing('TW-10993');s=concrete(state_for(c,context={'opponent_prizes_remaining':prizes}))
    assert draw_count(s,c.card_id)==count
    assert sum(RuleEngine.execute(s,('use_card',c.card_id,{})).zones['hand'].values())==count
    emcee=printing('TW-12719');s=concrete(state_for(emcee,context={'opponent_prizes_remaining':prizes}))
    assert draw_count(s,emcee.card_id)==(2 if prizes>3 else 4)

def test_missing_conditional_information_is_unknown_and_does_not_mutate():
    c=printing('TW-10993');s=concrete(state_for(c));before=s.to_dict()
    assert draw_status(s,c.card_id)[0] is None
    assert RuleEngine.legality(s,c.card_id)[0] is None
    with pytest.raises(ValueError,match='對手剩餘獎賞'):RuleEngine.execute(s,('use_card',c.card_id,{}))
    assert s.to_dict()==before

def test_per_copy_draw_ability_enters_original_policy_and_path():
    c=printing('TW-12672');s=concrete(state_for(c,{},board={'active':{c.card_id:1},'bench1':{c.card_id:1}}))
    before=s.to_dict();assert ability_status(s,'active')[0] is True;assert s.to_dict()==before
    policy=Policy(s,[Target(frozenset({'g'}))],'AND');action=policy.action(s)
    assert action[0]=='ability'
    new=use_ability(s,'active');assert sum(new.zones['hand'].values())==1
    assert not ability_status(new,'active')[0] and ability_status(new,'bench1')[0]
    new=use_ability(new,'bench1');assert sum(new.zones['hand'].values())==2
    assert ability_status(begin_turn(new),'active')[0]
    path=PathSession(state_for(c,{},board={'active':{c.card_id:1}}),[Target(frozenset({'g'}))])
    a=next(a for a in path.legal_actions() if a[0]=='use_ability')
    assert '指定特性' not in path.action_text(a)
    path.act(a);assert path.outcome_probability({'g':1})==Fraction(1,5)

def test_kangaskhan_active_only_and_global_once_per_turn():
    c=printing('TW-14071');s=concrete(state_for(c,{},board={'active':{c.card_id:1},'bench1':{c.card_id:1}}))
    assert ability_status(s,'bench1')[0] is False
    new=use_ability(s,'active');assert sum(new.zones['hand'].values())==2
    new.battlefield['active'],new.battlefield['bench1']=new.battlefield['bench1'],new.battlefield['active']
    new.training.pop('ability_source_tokens',None)
    assert ability_status(new,'active')[0] is False
    assert ability_status(begin_turn(new),'active')[0] is True

@pytest.mark.parametrize('cid,cost,draw',[('TW-12523',1,2),('TW-12833',2,1)])
def test_hand_discard_ability_cost_and_draw_are_separate_physical_movements(cid,cost,draw):
    c=printing(cid);s=concrete(state_for(c,{'g':1,'e':cost},hidden={'e':8},board={'active':{c.card_id:1}}));ensure(s)
    tracker=EventTracker(s);new=use_ability(s,'active',{'e':cost});tracker.observe(s,new,('ability','active',{'e':cost}))
    assert new.zones['hand']['g']==1 and new.zones['hand']['e']==draw
    assert new.zones['discard']['e']==s.zones['discard']['e']+cost
    assert not ensure(new)['used']
    assert any(e.kind=='AbilityUsed' and e.card_id==cid for e in tracker.events)
    assert any(e.kind=='CardAcquired' and e.acquisition_method==AM.ABILITY_DRAW for e in tracker.events)
    assert not ability_status(new,'active')[0]
    with pytest.raises(ValueError,match='棄牌張數'):use_ability(s,'active',{})

def test_trade_path_selects_cost_before_draw_and_keeps_other_copy_available():
    c=printing('TW-12523');s=state_for(c,{c.card_id:1,'e':1},board={'active':{c.card_id:1}})
    path=PathSession(s,[Target(frozenset({'g'}))]);action=next(a for a in path.legal_actions() if a[0]=='use_ability')
    path.act(action);assert path.current.node_type==PathNodeType.COST_SELECTION
    counts,required=path.cost_options();assert required==1 and counts[c.card_id]==1
    path.choose_cost({'e':1});assert path.current.node_type==PathNodeType.CHANCE
    assert path.current.draw_count==2
    assert path.outcome_probability({'g':1})==Fraction(16,45)
    path.draw({'g':1,'e':1},True)
    assert not any(a[0]=='use_ability' for a in path.legal_actions())

def test_original_strategy_search_uses_shared_effect_and_exact_probability():
    from src.typed_probability import analyze_typed
    c=printing('TW-10511');s=state_for(c,{c.card_id:1,'e':2},first=True,context={'energy_attachment_locked':True})
    # Keep the target passive so unrelated bench-placement alternatives do not
    # exhaust this small, intentionally exact search budget.
    s.deck.cards['g']=replace(s.deck.cards['g'],kind='trainer',subtype='物品卡')
    report=analyze_typed(s,[Target(frozenset({'g'}))],samples=32,search_depth=3,search_node_limit=96,search_time_limit=4)
    assert report['goal_probability']==pytest.approx(7/9)
    assert report['optimization']['search_tasks']==2
    assert all(row['goal_probability']==pytest.approx(7/9) for row in report['strategies'])
    metrics=report['targets'][0]['deadlines']['current_turn']
    assert metrics['direct_draw']==pytest.approx(report['goal_probability']) and metrics['deck_search']==0
    best=report['strategy_comparison']['unrestricted_best']
    assert best['resource_consumption']['expected_cards_consumed']==pytest.approx(3)
    assert '丹瑜' in best['first_action']
    assert best['is_exact']
    assert report['optimization']['cache_hits']>0

def test_named_shared_ability_goal_matches_its_printed_name():
    from src.typed_probability import Trial
    c=printing('TW-12672');s=concrete(state_for(c,{},board={'active':{c.card_id:1}}))
    target=Target(frozenset({c.card_id}),goal='activate_ability',ability=binding(c)['ability_name'])
    t=Trial(s,[target]);new=RuleEngine.execute(s,('use_ability',c.card_id,{'slot':'active'}));t.observe(s,new,('use_ability',c.card_id,{'slot':'active'}))
    assert t.metrics(new,target,0,'current_turn')['goal_success'] is True
    wrong=replace(target,ability='不存在的特性')
    assert not RuleEngine.legal_actions(s,c.card_id,'activate_ability',ability=wrong.ability)

def test_legacy_rollout_explains_two_cost_abilities_without_losing_card_names():
    from src.interactive_path import reorder
    c=printing('TW-12523');s=concrete(state_for(c,{'e':2},board={'active':{c.card_id:1},'bench1':{c.card_id:1}}))
    reorder(s,['e','e','g','e'],random.Random(9))
    trace=[];new,ok,capped=Policy(s,[Target(frozenset({'g'}))],'AND').run(s,trace=trace)
    assert ok and not capped and len(trace)==2
    assert all(step['cost']==[{'card_id':'e','name':'基本火能量','count':1}] for step in trace)
    assert '基本火能量' in trace[0]['next_action']

def test_first_turn_exception_is_recorded_as_available_when_acquired():
    from src.supporter_analysis import acquisition_allowance
    c=printing('TW-10511');s=concrete(state_for(c,first=True));tracker=EventTracker(s)
    event=next(e for e in tracker.events if e.kind=='CardAcquired' and e.card_id==c.card_id)
    assert acquisition_allowance(s,[(event.token,event.acquisition_method,event)],1)==(True,False)

def test_awakening_drum_counts_verified_ancient_pokemon_and_excludes_unknowns():
    from src.shared_effects import registry
    c=printing('TW-9761');s=state_for(c)
    cid=next(cid for cid,row in registry()['bindings'].items() if row['kind']=='basic_pokemon' and 'Ancient' in row.get('tags',[]))
    ancient=printing(cid);s.deck.cards[cid]=ancient;s.deck.counts[cid]=2;s.deck.counts['e']-=2;s.zones['discard']['e']-=2
    s.battlefield['active']={cid:1};s.battlefield['bench1']={cid:1};s.zones['board']={cid:2};s.zones['discard']['b']+=1
    s=concrete(s);assert draw_count(s,c.card_id)==2
    new=RuleEngine.execute(s,('use_card',c.card_id,{}));assert sum(new.zones['hand'].values())==2
    unknown=concrete(state_for(c))
    assert draw_status(unknown,c.card_id)[0] is None
