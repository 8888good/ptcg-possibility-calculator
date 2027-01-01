"""Different values exercise one family through the real executors."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import pytest
from src.effect_templates import instantiate,encode_draw,library
from src.shared_effects import effect_binding,program
from src.effect_compiler import compile_text
from src.models import Card
from src.probability import Target
from src.rule_engine import RuleEngine
from src.interactive_path import PathSession,PathNodeType
from test_shared_effects import printing,state_for,concrete

@pytest.fixture(autouse=True)
def clear_binding_cache_after_synthetic_parameters():
    from src.zone_effects import spec
    spec.cache_clear()
    yield
    spec.cache_clear()

@pytest.mark.parametrize('discard,draw',[(0,1),(1,2),(2,3),(3,6),(2,10)])
def test_one_discard_draw_family_takes_independent_numbers(discard,draw):
    row=dict(template='shared-discard-draw',scope='ability',parameters={'discard_mode':'choose','discard_count':discard,'draw_count':draw})
    p=instantiate(row)
    assert p['cost']['discard_hand']==discard and p['draw']['count']==draw and p['hand']=='keep'
    assert effect_binding(printing('TW-12523'))['template']==effect_binding(printing('TW-12833'))['template']==row['template']

@pytest.mark.parametrize('subtype',['物品卡','支援者卡'])
@pytest.mark.parametrize('discard,draw',[(1,2),(2,3),(3,5)])
def test_imported_complete_card_text_fills_numbers_and_pays_real_cost(subtype,discard,draw):
    c=Card('parameterized-card',f'參數化合成測試 {discard}/{draw}','I','trainer',subtype=subtype,
        effect_text=f'這張卡必須將自己的{discard}張手牌丟棄才可使用。從自己的牌庫抽出{draw}張卡。')
    s=concrete(state_for(c,{c.card_id:1,'e':discard,'g':1},hidden={'e':10}))
    row=effect_binding(c);assert row['template']=='shared-discard-draw'
    assert row['parameters']['discard_count']==discard and row['parameters']['draw_count']==draw
    actions=RuleEngine.legal_actions(s,c.card_id)
    a=next(a for a in actions if a[2]['discard']=={'e':discard})
    new=RuleEngine.execute(s,a)
    assert sum(new.zones['hand'].values())==1+draw and new.zones['hand']['g']==1
    assert new.zones['discard']['e']==s.zones['discard']['e']+discard
    assert new.supporter_usage_count==(subtype=='支援者卡')

def test_paid_discard_trainer_path_uses_parameterized_draw_count():
    c=Card('parameterized-path','參數化抽牌測試','I','trainer',subtype='物品卡',effect_text='這張卡必須將自己的2張手牌丟棄才可使用。從自己的牌庫抽出3張卡。')
    path=PathSession(state_for(c,{c.card_id:1,'e':2}),[Target(frozenset({'g'}))])
    path.act(next(a for a in path.legal_actions() if a[1]==c.card_id));path.choose_cost({'e':2})
    assert path.current.node_type==PathNodeType.CHANCE and path.current.draw_count==3
    assert path.outcome_probability({'g':1})==Fraction(7,15)

def test_draw_until_and_conditional_values_are_parameters():
    c=Card('until-test','參數化補手測試','I','trainer',subtype='物品卡',effect_text='從牌庫抽卡直到自己的手牌滿5張為止。')
    s=concrete(state_for(c,{c.card_id:1,'e':2}));new=RuleEngine.execute(s,('use_card',c.card_id,{}))
    assert sum(new.zones['hand'].values())==5 and effect_binding(c)['template']=='shared-draw-until'
    p=instantiate(dict(template='shared-shuffle-draw',parameters={'draw_count':3,'draw_mode':'opponent_prizes','alternative_count':7,'condition_threshold':2}))
    assert p['draw']['count']==3 and p['draw']['alternative']==7 and p['draw']['threshold']==2
    assert encode_draw(compile_text('Draw 12 cards.'))['parameters']['draw_count']==12
    assert compile_text('Draw 61 cards.') is None

@pytest.mark.parametrize('args',[{'discard_count':-1},{'draw_count':True},{'draw_count':61},{'draw_count':1.5},{'execute':'anything'}])
def test_invalid_parameters_fail_before_an_effect_can_execute(args):
    with pytest.raises(ValueError):instantiate({'template':'shared-discard-draw','parameters':args})

def test_selection_count_top_limit_and_filter_come_from_parameters(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid,E
    s=world({cid('捕蟲組合'):1},[E]*4+[cid('大竺葵')])
    config=deepcopy(z.SPECS['捕蟲組合']);config.update(look_count=3,count=1,filters=[{'kind':'basic_energy','energy_type':'草'}])
    monkeypatch.setitem(z.SPECS,'捕蟲組合',config)
    new=z.begin(s,cid('捕蟲組合'));assert new.training['pending_search']['visible_top']=={E:3}
    assert z.finish(new,[E]).zones['hand'][E]==1
    with pytest.raises(ValueError):z.finish(new,[E,E])

def test_recovery_cards_share_zone_and_filter_template():
    from src.zone_effects import _BINDINGS
    a=_BINDINGS['能量回收'];b=_BINDINGS['水蓮的照顧']
    assert a['template']==b['template']=='select_cards'
    assert a['parameters']['max_count']==2 and b['parameters']['max_count']==3
    assert len(a['parameters']['filters'])==1 and len(b['parameters']['filters'])==2

def test_heal_and_attached_draw_amounts_are_not_fixed_in_the_executor(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid,E
    for name,field,amount in [('蜜集大蛇ex','heal_amount',60),('厄鬼椪 碧草面具ex','count',2)]:
        c=cid(name);s=world({E:1},[E]*5,board={'active':{c:1}});s.training['damage_by_slot']={'active':90}
        config=deepcopy(z.SPECS[name]);config[field]=amount;monkeypatch.setitem(z.SPECS,name,config)
        new=z.use_zone_ability(s,'active',E)
        if field=='heal_amount':assert new.training['damage_by_slot']['active']==30
        else:assert sum(new.zones['hand'].values())==2

def test_stage_quotas_can_be_changed_without_rewriting_the_search(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid
    basic=cid('菊草葉');dawn=cid('小光');s=world({dawn:1},[basic,basic],board={'active':{cid('厄鬼椪 碧草面具ex'):1}})
    config=deepcopy(z.SPECS['小光']);config.update(count=2,per_stage_limit=2,stages=['基礎']);monkeypatch.setitem(z.SPECS,'小光',config)
    pending=z.begin(s,dawn);new=z.finish(pending,[basic,basic]);assert new.zones['hand'][basic]==2
    action=('use_card',dawn,{})
    new=RuleEngine.execute(s,action,selector=lambda paid,ids:basic if basic in ids else None)
    assert new.zones['hand'][basic]==2

def test_parameterized_multi_energy_attachment_uses_staged_public_cost(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid,E
    c=cid('厄鬼椪 碧草面具ex');goal=cid('莉莉艾的決意')
    config=deepcopy(z.SPECS['厄鬼椪 碧草面具ex']);config.update(attach_count=2,count=2)
    monkeypatch.setitem(z.SPECS,'厄鬼椪 碧草面具ex',config)
    s=world({E:2},[goal,E,E],board={'active':{c:1}})
    a=next(a for a in RuleEngine.legal_actions(s,c,'activate_ability') if a[2].get('attachment_cost')=={E:2})
    new=RuleEngine.execute(s,a);assert new.battlefield['active'][E]==2 and sum(new.zones['hand'].values())==2
    s.training=None
    path=PathSession(s,[Target(frozenset({goal}))]);path.act(next(a for a in path.legal_actions() if a[0]=='use_ability'))
    assert path.current.node_type==PathNodeType.COST_SELECTION
    assert path.cost_options()[1]==2
    path.choose_cost({E:2});assert path.current.node_type==PathNodeType.CHANCE and path.current.draw_count==2

def test_independent_usage_conditions_are_executed_not_only_saved(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid,E
    c=cid('厄鬼椪 碧草面具ex');s=world({E:2},[E]*4,board={'active':{c:1},'bench1':{c:1}})
    config=deepcopy(z.SPECS['厄鬼椪 碧草面具ex']);config.update(active_only=True,group='synthetic_shared_limit')
    monkeypatch.setitem(z.SPECS,'厄鬼椪 碧草面具ex',config)
    assert z.ability_status(s,'bench1',E)
    new=z.use_zone_ability(s,'active',E)
    new.battlefield['active'],new.battlefield['bench1']=new.battlefield['bench1'],new.battlefield['active']
    new.training.pop('ability_source_tokens',None)
    assert z.ability_status(new,'active',E)

def test_search_first_turn_exception_is_a_separate_usage_setting(monkeypatch):
    from src import zone_effects as z
    from test_grass_zones import world,cid,E
    dawn=cid('小光');s=world({dawn:1},[E,cid('菊草葉')],turn=1);s.training['first_player']=True
    assert RuleEngine.legality(s,dawn)[0] is False
    config=deepcopy(z.SPECS['小光']);config['first_turn']=True;monkeypatch.setitem(z.SPECS,'小光',config);z.spec.cache_clear()
    assert RuleEngine.legality(s,dawn)[0] is True
    out=RuleEngine.execute(s,('use_card',dawn,{}));assert out.supporter_usage_count==1 and out.training['pending_search']

@pytest.mark.parametrize('remaining,expected',[(2,7),(3,3)])
def test_import_extracts_conditional_threshold_and_both_draw_counts(remaining,expected):
    c=Card('conditional-parameter-card','條件數值合成測試','I','trainer',subtype='支援者卡',effect_text='將自己的手牌全部放回牌庫並重洗。然後，從牌庫抽出3張卡。若對手剩餘獎賞卡的張數為2張以下，則改為抽出7張卡。')
    s=concrete(state_for(c,context={'opponent_prizes_remaining':remaining}))
    row=effect_binding(c);assert row['template']=='shared-shuffle-draw' and row['parameters']['condition_threshold']==2
    new=RuleEngine.execute(s,('use_card',c.card_id,{}));assert sum(new.zones['hand'].values())==expected
