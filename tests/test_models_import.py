import json
from dataclasses import replace
import pytest
from src.models import Card, GameState
from src.importers import import_text, export_csv
from src.storage import Repository


@pytest.mark.parametrize('mark', ['A', 'G', 'K', '', 'h', 'HI'])
def test_reject_unsupported_marks(mark):
    with pytest.raises(ValueError):
        Card('id', '卡', mark).validate()


@pytest.mark.parametrize('mark', ['H', 'I', 'J'])
def test_allowed_marks(mark):
    Card('id', '卡', mark).validate()


def test_energy_and_card_effect_claim():
    Card('fire', '手動火能量', kind='basic_energy', basic_energy_type='火').validate()
    for c in [Card('bad', '假基本能量', kind='basic_energy'),
              Card('bad', '其他印刷能量', 'G', 'basic_energy', basic_energy_type='火'),
              Card('bad', '卡', 'H', implementation_status='supported')]:
        with pytest.raises(ValueError):
            c.validate()


def test_conservation(state):
    state.zones['hand']['a'] = 3
    state.zones['discard']['a'] = 2
    with pytest.raises(ValueError):
        state.validate()
    state.zones['discard']['a'] = 1
    state.validate()
    assert state.pool()['a'] == 0


def test_deck_validations(state):
    state.validate()
    state.deck.counts['b'] = 5
    with pytest.raises(ValueError, match='四張'):
        state.validate()
    state.deck.counts['b'] = 4
    state.deck.counts['e'] = 50
    with pytest.raises(ValueError, match='60'):
        state.validate()


def test_same_name_across_printings(state):
    state.deck.cards['a2'] = replace(state.deck.cards['a'], card_id='a2', mark='J')
    state.deck.counts['a2'] = 1
    with pytest.raises(ValueError, match='四張'):
        state.validate(False)


def test_ace_spec(state):
    state.deck.cards['a'] = replace(state.deck.cards['a'], ace_spec=True)
    with pytest.raises(ValueError, match='ACE SPEC'):
        state.validate(False)


def test_impossible_prizes(state):
    state.unknown_prizes = 7
    with pytest.raises(ValueError):
        state.validate()
    state.unknown_prizes = 6
    state.zones['prize']['a'] = 1
    with pytest.raises(ValueError):
        state.validate()


def test_roundtrip_json_csv_and_storage(state, tmp_path):
    state.zones['hand']['a'] = 2
    state.unknown_prizes = 4
    imported = import_text(json.dumps(state.to_dict()))
    assert imported == state
    csv_state = import_text(export_csv(state.deck))
    assert csv_state.deck == state.deck.__class__('匯入牌組', state.deck.cards, state.deck.counts)
    repo = Repository(tmp_path / 'cards.db')
    session_id = repo.save(state)
    assert repo.load(session_id) == state
    assert len(repo.list_sessions()) == 1
    repo.save_analysis({'state': state.to_dict()})
    repo.close()


def test_import_atomic_and_version_specific():
    bad = 'card_id,name,quantity,mark,kind\ngood,卡A,1,H,trainer\nbad,卡B,1,G,trainer'
    with pytest.raises(ValueError, match='匯入取消'):
        import_text(bad)
    with pytest.raises(ValueError, match='無法確認版本'):
        import_text('4 高級球')


def test_invalid_types():
    for qty in [True, 1.5, -1, '2.5']:
        with pytest.raises(ValueError):
            import_text(json.dumps([{'card_id':'a', 'name':'A', 'mark':'H', 'quantity':qty}]))
