from collections import Counter
import json
import random
import pytest
from src.models import GameState
from src.probability import Target, exact_draw
from src.effect_probability import analyze_effects, sample_world, Policy, wilson
from src.training import effect_key
from src.advanced_effects import top_pokemon
from test_advanced import world, E, RIOLU, MOON, SUN, MEOW

MEGA = 'TW-14196'


def isolated(hand, hidden, board=None, prizes=0, first=False, used=None):
    s = world(board=board or {'active':{RIOLU:1}})
    s.training = None
    s.unknown_prizes = prizes
    s.zones['hand'] = dict(hand)
    remaining = Counter(hidden)
    s.zones['discard'] = {cid: q-s.zones['board'].get(cid, 0)-hand.get(cid, 0)-remaining[cid] for cid, q in s.deck.counts.items()}
    s.validate()
    s = sample_world(s, random.Random(1), {'turn':1, 'first_player':first, 'supporter_used':False, 'abilities_used': used or {}})
    return s


def cid_for(key):
    return next(cid for cid, card in world().deck.cards.items() if effect_key(card) == key)


def result(s, cid=MEGA, **kwargs):
    return analyze_effects(s, [Target(frozenset({cid}))], samples=30, **kwargs)


@pytest.mark.parametrize('slot', ['active','bench1','bench2','bench3','bench4','bench5'])
def test_one_pokemon_per_seat_all_transfer_paths(state, slot):
    original = state.to_dict()
    with pytest.raises(ValueError, match='只能放一隻'):
        state.transfer('b', 'deck', slot, 2)
    placed = state.transfer('b', 'deck', slot)
    with pytest.raises(ValueError, match='只能放一隻'):
        placed.transfer('b', 'deck', slot)
    assert state.to_dict() == original


def test_unrelated_pokemon_rejected_but_evolution_and_energy_are_one_stack():
    s = world()
    with pytest.raises(ValueError, match='只能放一隻'):
        s.transfer(SUN, 'deck', 'active')
    s = s.transfer(MEGA, 'deck', 'active').transfer(E, 'deck', 'active', 2)
    assert top_pokemon(s, 'active') == MEGA
    # JSON order cannot make a pre-evolution's ability active again.
    data = s.to_dict()
    data['battlefield']['active'] = {MEGA:1, E:2, RIOLU:1}
    restored = GameState.from_dict(json.loads(json.dumps(data)))
    assert top_pokemon(restored, 'active') == MEGA
    assert restored.pokemon_stack('active') == [RIOLU, MEGA]


def test_import_rejects_two_independent_pokemon():
    s = world()
    data = s.to_dict()
    data['training'] = None
    data['battlefield']['bench1'] = {SUN:1, MOON:1}
    data['zones']['board'].update({SUN:1, MOON:1})
    with pytest.raises(ValueError, match='只能放一隻'):
        GameState.from_dict(data)


def test_item_search_is_counted_without_extra_draws():
    s = isolated({cid_for('pokepad'):1}, [MOON, E])
    assert exact_draw(s, [Target(frozenset({MOON}))], 0) == 0
    assert result(s, MOON)['current'] == 1


def test_ultra_ball_requires_two_other_cards():
    ball = cid_for('ultra_ball')
    assert result(isolated({ball:1, E:1}, [MEGA]))['current'] == 0
    assert result(isolated({ball:1, E:2}, [MEGA]))['current'] == 1


def test_supporter_first_turn_and_already_used_are_respected():
    lillie = cid_for('lillie')
    s = isolated({lillie:1}, [MEGA]*3, first=True)
    r = result(s)
    assert r['current'] == 0 and r['next_end'] == 1
    s.training['first_player'] = False
    assert result(s)['current'] == 1
    s.training['supporter_used'] = True
    assert result(s)['current'] == 0


def test_moon_cost_sun_and_shared_used_flag():
    board = {'active':{RIOLU:1}, 'bench1':{MOON:1}, 'bench2':{SUN:1}}
    s = isolated({E:1}, [MEGA, E, E], board)
    assert result(s)['current'] == 1
    s.training['abilities_used'] = {'moon_cycle':True}
    assert result(s)['current'] == 0
    no_sun = isolated({E:1}, [MEGA, E, E], {'active':{RIOLU:1},'bench1':{MOON:1}})
    assert result(no_sun)['current'] == 0
    no_cost = isolated({}, [MEGA, E, E], board)
    assert result(no_cost)['current'] == 0


def test_meow_search_supporter_draw_chain_and_closed_entry_window():
    lillie = cid_for('lillie')
    s = isolated({MEOW:1}, [lillie, MEGA, MEGA, MEGA])
    assert result(s)['current'] == 1
    s.training['abilities_used'] = {'killer':True}
    assert result(s)['current'] == 0
    s = isolated({}, [lillie, MEGA], {'active':{RIOLU:1},'bench1':{MEOW:1}})
    assert result(s)['current'] == 0
    tower = next(cid for cid, c in s.deck.cards.items() if c.name == '火箭隊的監視塔')
    s = isolated({MEOW:1}, [lillie, MEGA], {'active':{RIOLU:1},'stadium':{tower:1}})
    assert result(s)['current'] == 0


def test_full_bench_cannot_create_meow_trigger():
    lillie = cid_for('lillie')
    board = {'active':{RIOLU:1}, 'bench1':{SUN:1},'bench2':{SUN:1},'bench3':{'TW-16380':1},'bench4':{MOON:1},'bench5':{MOON:1}}
    s = isolated({MEOW:1}, [lillie, MEGA], board)
    assert result(s)['current'] == 0


def test_recovery_from_discard_contributes_to_probability():
    stretcher = cid_for('stretcher')
    s = isolated({stretcher:1}, [E])
    assert result(s)['current'] == 1


def test_unknown_prizes_match_analytic_search_probability():
    s = isolated({cid_for('pokepad'):1}, [MOON]+[E]*6, prizes=6)
    r = analyze_effects(s, [Target(frozenset({MOON}))], samples=1500)
    assert r['current'] == pytest.approx(1/7, abs=.025)
    assert r['confidence']['current'][0] < 1/7 < r['confidence']['current'][1]


def test_saved_hidden_world_cannot_change_decision_or_result():
    s = isolated({cid_for('ultra_ball'):1,E:2}, [MEGA,E,E,E,E,E,E], prizes=6)
    other = s.clone()
    other.training['deck_order'], other.training['prizes'][0] = [other.training['prizes'][0]], other.training['deck_order'][0]
    other.training['seed'] = 999999
    targets = [Target(frozenset({MEGA}))]
    p = Policy(s, targets, 'AND')
    assert p.action(s) == p.action(other)
    before = s.to_dict()
    assert result(s) == result(other)
    assert s.to_dict() == before


def test_and_or_conditional_and_wilson():
    s = isolated({cid_for('pokepad'):1}, [MOON,E])
    goals = [Target(frozenset({MOON})), Target(frozenset({MEGA}))]
    assert analyze_effects(s, goals, samples=20, mode='AND')['current'] == 0
    r = analyze_effects(s, goals, samples=20, mode='OR')
    assert r['current'] == r['next_end'] == 1
    assert r['next_given_failure'] is None
    assert wilson(0, 0) is None
    assert wilson(0, 100)[0] == 0
    assert wilson(100, 100)[1] == 1


def test_refuses_unmodeled_information_and_cancels():
    s = world()
    s.training['search_observed'] = True
    with pytest.raises(ValueError, match='後驗'):
        result(s)
    s.training.pop('search_observed')
    with pytest.raises(InterruptedError):
        result(s, cancel=lambda:True)
    s.training['pending_search'] = True
    with pytest.raises(ValueError, match='檢索'):
        result(s)
