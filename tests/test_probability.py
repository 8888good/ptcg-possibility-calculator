from fractions import Fraction
from itertools import combinations
from math import comb
import random
import pytest
from src.probability import Target, analyze, exact_draw, hypergeometric, prize_distribution


def test_reference_hypergeometric():
    assert hypergeometric(40, 4, 1) == Fraction(1, 10)
    assert float(hypergeometric(40, 4, 5)) == pytest.approx(1-comb(36, 5)/comb(40, 5))
    assert hypergeometric(0, 0, 0) == 0
    assert hypergeometric(1, 1, 1) == 1
    assert hypergeometric(40, 0, 5) == 0


def test_invalid_draws():
    for values in [(40, 41, 1), (40, 4, 41), (-1, 0, 0), (40, 4, True)]:
        with pytest.raises(ValueError):
            hypergeometric(*values)


def test_known_hand(state):
    t = [Target(frozenset({'a'}))]
    assert exact_draw(state, t, 0) == 0
    state.zones['hand']['a'] = 1
    assert exact_draw(state, t, 0) == 1
    assert analyze(state, t)['next_given_failure'] is None


def test_unknown_prizes_joint_model(state):
    state.zones['discard']['e'] = 20
    state.unknown_prizes = 6
    assert state.deck_size() == 34
    t = [Target(frozenset({'a'}))]
    assert exact_draw(state, t, 5) == hypergeometric(40, 4, 5)
    dist = prize_distribution(state, {'a'})
    assert sum(x['probability'] for x in dist) == pytest.approx(1)
    marginal = sum(x['probability'] * float(hypergeometric(34, x['deck_keys'], 5)) for x in dist)
    assert marginal == pytest.approx(float(exact_draw(state, t, 5)))


def test_partial_known_prizes(state):
    state.zones['prize']['a'] = 2
    state.unknown_prizes = 4
    dist = prize_distribution(state, {'a'})
    assert {x['deck_keys'] for x in dist} == {0, 1, 2}
    assert all(x['total_prize_keys'] + x['deck_keys'] == 4 for x in dist)
    assert exact_draw(state, [Target(frozenset({'a'}))], 1) == Fraction(2, 58)


def test_all_prized_or_discarded(state):
    state.zones['prize']['a'] = 4
    assert exact_draw(state, [Target(frozenset({'a'}))], 5) == 0
    state.zones['prize'].clear()
    state.zones['discard']['a'] = 4
    assert exact_draw(state, [Target(frozenset({'a'}))], 5) == 0


@pytest.mark.parametrize('mode', ['AND', 'OR'])
def test_overlapping_targets_against_hidden_world_enumeration(state, mode):
    state.zones['discard'] = {'a': 2, 'b': 2, 'e': 50}
    state.unknown_prizes = 2
    # Six hidden cards: two A, two B, two E, two prizes, four deck cards.
    cards = ['a', 'a', 'b', 'b', 'e', 'e']
    targets = [Target(frozenset({'a', 'b'}), 2), Target(frozenset({'b'}), 1)]
    total = good = 0
    for prizes in combinations(range(6), 2):
        remaining = [i for i in range(6) if i not in prizes]
        for draw in combinations(remaining, 2):
            ids = [cards[i] for i in draw]
            conditions = [sum(cid in t.ids for cid in ids) >= t.count for t in targets]
            total += 1
            good += all(conditions) if mode == 'AND' else any(conditions)
    assert exact_draw(state, targets, 2, mode) == Fraction(good, total)


def test_cross_turn_conditional(state):
    r = analyze(state, [Target(frozenset({'a'}))], 3, 2)
    assert r['current'] <= r['next_start'] <= r['next_end']
    assert r['current']+(1-r['current'])*r['next_given_failure'] == pytest.approx(r['next_end'])
    assert r['next_end'] == pytest.approx(float(hypergeometric(60, 4, 6)))


def test_empty_future_and_draw_shortfall(state):
    state.zones['discard'] = {'a': 3, 'b': 4, 'e': 52}
    t = [Target(frozenset({'a'}))]
    result = analyze(state, t, 1)
    assert result['current'] == 1
    assert result['next_start'] is None
    with pytest.raises(ValueError):
        exact_draw(state, t, 2)


def test_seeded_simulation_independent_check(state):
    state.unknown_prizes = 6
    rng = random.Random(741)
    population = ['a']*4 + ['b']*4 + ['e']*52
    count = 0
    trials = 20000
    for _ in range(trials):
        # One permutation per world; prizes and deck share the same world.
        shuffled = rng.sample(population, 60)
        count += 'a' in shuffled[6:11]
    p = float(exact_draw(state, [Target(frozenset({'a'}))], 5))
    assert abs(count/trials-p) < .015


def test_cancellation_and_target_validation(state):
    with pytest.raises(InterruptedError):
        exact_draw(state, [Target(frozenset({'a'}))], 3, cancel=lambda: True)
    for targets in [[], [Target(frozenset({'missing'}))], [Target(frozenset({'a'}), 0)]]:
        with pytest.raises(ValueError):
            exact_draw(state, targets, 1)
