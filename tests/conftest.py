import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from src.models import Card, Deck, GameState


@pytest.fixture
def state():
    # Synthetic cards, never asserted to be official physical printings.
    cards = {"a": Card('a', '測試關鍵卡A（非真實卡）', 'H'),
             "b": Card('b', '測試基礎寶可夢B（非真實卡）', 'I', 'basic_pokemon'),
             "e": Card('e', '手動基本火能量', kind='basic_energy', basic_energy_type='火')}
    return GameState(Deck('合成測試資料，非真實牌組', cards, {'a': 4, 'b': 4, 'e': 52}), unknown_prizes=0)
