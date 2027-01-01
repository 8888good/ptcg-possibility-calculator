"""Synthetic fixtures test rules, never assert that fictional cards exist."""
from dataclasses import replace
from fractions import Fraction
import json,pytest
from src.duel_models import DuelCard,DuelState,new_duel
from src.duel_engine import DuelEngine,DuelRulesError
from src.duel_templates import basic_energies,compile_effect,validate_program

E='basic-energy:火';ENGINE=DuelEngine()

def catalog(recoil=False):
    attack={'name':'合成攻擊','cost':['Fire'],'damage':40,'program':[{'op':'damage','target':'source','amount':70,'weakness':False}] if recoil else []}
    return {**basic_energies(),'test-basic':DuelCard('test-basic','合成基礎寶可夢（非真實卡）','H','basic_pokemon',hp=70,element='Fire',weakness='Fire',retreat=1,attacks=(attack,)),
        'test-draw':DuelCard('test-draw','合成抽牌物品（非真實卡）','I','trainer','物品卡',program=({'op':'draw','side':'self','count':3},)),
        'test-search':DuelCard('test-search','合成檢索物品（非真實卡）','J','trainer','物品卡',program=({'op':'choose_cards','side':'self','source':'deck','destination':'hand','filter':'pokemon','min':0,'max':1},{'op':'shuffle','side':'self'}))}

def started(recoil=False):
    cards=catalog(recoil);deck={'test-basic':4,'test-draw':4,'test-search':4,E:48};s=new_duel(cards,[deck,deck],seed=71)
    for side in (0,1):
        token=next(token for token in s.players[side].hand if s.card(token).kind=='basic_pokemon')
        s=ENGINE.act(s,side,{'kind':'setup_active','token':token});s=ENGINE.act(s,side,{'kind':'ready'})
    while s.pending:
        s=ENGINE.act(s,s.pending['player'],{'kind':'choose','values':[0]})
    assert s.phase=='main' and s.active_player==0 and s.players[0].turns==1
    return s

def give(s,side,cid):
    p=s.players[side];found=next((token for token in p.hand if s.cards[token]==cid),None)
    if found:return found
    token=next(token for token in p.deck if s.cards[token]==cid);p.deck.remove(token);p.hand.append(token);s.validate();return token

def attach(s,side):return ENGINE.act(s,side,{'kind':'attach','token':give(s,side,E),'target':s.players[side].active.uid})

def test_setup_conservation_roundtrip_and_first_turn_restrictions():
    s=started();assert len(s.players[0].hand)==7 and len(s.players[1].hand)==6
    assert [len(p.prizes) for p in s.players]==[6,6]
    restored=DuelState.from_dict(json.loads(json.dumps(s.to_dict())));assert restored.to_dict()==s.to_dict()
    s=attach(s,0);before=s.to_dict()
    with pytest.raises(DuelRulesError,match='首回合'):ENGINE.act(s,0,{'kind':'attack','index':0})
    with pytest.raises(DuelRulesError,match='附能'):attach(s,0)
    assert s.to_dict()==before

def test_second_player_attack_applies_weakness_knockout_prizes_and_win():
    s=ENGINE.act(started(),0,{'kind':'end_turn'});assert s.active_player==1
    s=attach(s,1);s=ENGINE.act(s,1,{'kind':'attack','index':0})
    assert s.pending['type']=='prizes' and s.pending['player']==1
    assert s.players[0].active is None and len(s.players[0].discard)==1
    s=ENGINE.act(s,1,{'kind':'choose','values':[s.pending['options'][0]]})
    assert s.phase=='finished' and s.winner==1 and len(s.players[1].prizes)==5
    assert next(event for event in s.events if event['kind']=='damage')['amount']==80
    s.validate()

def test_simultaneous_knockouts_compare_both_win_conditions_after_prizes():
    s=started(recoil=True)
    for p in s.players:p.hand.extend(p.prizes[1:]);p.prizes=p.prizes[:1]
    s=ENGINE.act(s,0,{'kind':'end_turn'});s=attach(s,1);s=ENGINE.act(s,1,{'kind':'attack','index':0})
    assert s.pending['player']==1
    s=ENGINE.act(s,1,{'kind':'choose','values':[s.pending['options'][0]]});assert s.pending['player']==0
    s=ENGINE.act(s,0,{'kind':'choose','values':[s.pending['options'][0]]})
    assert s.phase=='draw' and s.winner is None
    s.validate()

def test_checkup_poison_paralysis_and_deck_out_on_turn_draw():
    s=started();p=s.players[0];p.active.conditions={'poisoned','paralyzed'}
    s=ENGINE.act(s,0,{'kind':'end_turn'});assert s.players[0].active.damage==10
    assert s.players[0].active.conditions=={'poisoned'} and s.active_player==1
    s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
    s=ENGINE.act(s,1,{'kind':'end_turn'})
    assert s.phase=='finished' and s.winner==1 and s.players[0].active.damage==20

def test_public_information_does_not_reveal_hidden_hand_deck_or_prizes():
    s=started();s=ENGINE.act(s,0,{'kind':'end_turn'});s=attach(s,1);s=ENGINE.act(s,1,{'kind':'attack','index':0})
    view=s.public_view(1)
    assert view['players'][0]['hand']=={'count':len(s.players[0].hand)}
    assert view['players'][0]['prizes']=={'count':6}
    assert view['pending']['type']=='prizes' and all(token.startswith('p1-') and ':' not in token for token in view['pending']['options'])
    assert not {'seed','rng_step','cards','owners','resolution'}&view.keys()
    assert all(event.get('private_to') in {None,1} for event in view['events'])
    assert 'options' not in s.public_view(0)['pending']

def test_search_pays_card_before_authorized_inspection_and_is_atomic():
    s=started();token=give(s,0,'test-search');before=s.to_dict()
    s=ENGINE.act(s,0,{'kind':'trainer','token':token})
    assert token in s.players[0].discard and s.pending['type']=='cards'
    assert 'options' not in s.public_view(1)['pending']
    assert all(option['card_id']=='test-basic' for option in s.public_view(0)['pending']['options'])
    after=s.to_dict()
    with pytest.raises(DuelRulesError):ENGINE.act(s,0,{'kind':'choose','values':['not-an-option']})
    assert s.to_dict()==after
    chosen=s.pending['options'][0];s=ENGINE.act(s,0,{'kind':'choose','values':[chosen]})
    assert chosen in s.players[0].hand and s.pending is None and any(e['kind']=='deck_shuffled' for e in s.events)
    assert before['rng_step']<s.rng_step

def test_retreat_selects_real_energy_clears_conditions_and_is_once_per_turn():
    s=started();token=give(s,0,'test-basic');s=ENGINE.act(s,0,{'kind':'bench','token':token});s=attach(s,0)
    s.players[0].active.conditions={'poisoned'}
    s=ENGINE.act(s,0,{'kind':'retreat','target':token});assert s.pending['type']=='retreat'
    energy=s.pending['options'][0];s=ENGINE.act(s,0,{'kind':'choose','values':[energy]})
    assert s.players[0].active.uid==token and energy in s.players[0].discard
    assert all(not p.conditions for p in s.players[0].bench)
    with pytest.raises(DuelRulesError,match='撤退'):ENGINE.act(s,0,{'kind':'retreat','target':s.players[0].bench[0].uid,'discard':[]})

def test_effect_templates_full_match_and_unknown_clauses_fail_closed():
    steps,unknown=compile_effect('從自己的牌庫抽出3張卡。');assert not unknown and steps==[{'op':'draw','count':3,'side':'self'}]
    steps,unknown=compile_effect('從自己的牌庫抽出3張卡。再獲得勝利。');assert not steps and unknown
    with pytest.raises(ValueError):validate_program([{'op':'python','code':'print(1)'}])
    cards=catalog();cards['test-basic']=replace(cards['test-basic'],issues=('未知持續特性',))
    with pytest.raises(ValueError,match='尚未完成'):new_duel(cards,[{'test-basic':4,E:56}]*2)

def test_legal_actions_do_not_inspect_hidden_cards_or_change_rng():
    s=started();before=s.to_dict();actions=ENGINE.legal_actions(s,0)
    assert {'kind':'end_turn'} in actions and not any(a['kind']=='attack' for a in actions)
    assert ENGINE.legal_actions(s,1)==[] and s.to_dict()==before
    altered=s.clone();p=altered.players[1];p.hand[0],p.deck[0]=p.deck[0],p.hand[0]
    assert altered.public_view(0)==s.public_view(0)
    assert ENGINE.legal_actions(altered,0)==actions

def test_complete_baseline_games_and_incomplete_trials_are_reported_separately():
    from src.duel_simulation import analyze_matches,play_match
    cards=catalog();deck={'test-basic':4,'test-draw':4,'test-search':4,E:48}
    state,steps=play_match(cards,[deck,deck],seed=2,max_actions=500)
    assert state.phase in {'finished','draw'} and steps<500;state.validate()
    report=analyze_matches(cards,[deck,deck],samples=6,max_actions=500)
    assert report['incomplete']==0 and sum(report['wins'])+report['draws']==6
    assert sum(report['win_probability'])<=1 and not report['optimality_proven']
    truncated=analyze_matches(cards,[deck,deck],samples=2,max_actions=1)
    assert truncated['incomplete']==2 and truncated['win_probability'] is None
    assert truncated['win_probability_bounds']==[[0,1],[0,1]]
