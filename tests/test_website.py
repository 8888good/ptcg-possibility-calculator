import json
import threading
from html import escape
import pytest
from src.website import (BASE, deck_url, parse_deck_page, parse_card_page, import_website,
                         SafeRedirect, check_ace_spec)


def detail(name, mark='I', subtype='物品卡', stage=''):
    # Synthetic HTML modeled on the official page's observed structure.
    return f'''<h1 class="pageHeader cardDetail"><span class="evolveMarker">{stage}</span>{name}</h1>
    <section class="cardInformationColumn"><h3 class="commonHeader">{subtype}</h3>
    <p class="skillEffect">測試效果</p></section>
    <section class="expansionColumn"><span class="alpha">{mark}</span>
    <span class="collectorNumber">001/100</span></section>'''


def page(rows):
    return '<input id="formDeckList" value="' + escape(json.dumps(rows), quote=True) + '">'


def data():
    return [{'cardId': 1, 'cardName': '測試基礎', 'count': 4},
            {'cardId': 2, 'cardName': '測試物品', 'count': 4},
            {'cardId': 3, 'cardName': '基本鬥能量', 'count': 52}]


def fake_fetch(url):
    if '/deck-build/' in url:
        return page(data())
    if '/card-search/list/' in url:
        return '<input name="trainersTag[]" value="104" checked><p class="resultNumber">0</p>'
    if url.endswith('/1/'):
        return detail('測試基礎', stage='基礎', subtype='招式')
    if url.endswith('/2/'):
        return detail('測試物品', mark='J')
    return detail('基本鬥能量', mark='F', subtype='基本能量卡')


def test_code_and_url():
    code = 'turziW-cHLVVq-ydvpHm'
    expected = BASE + '/tw/deck-build/?deckCode=' + code
    assert deck_url(code) == expected
    assert deck_url(expected) == expected


@pytest.mark.parametrize('value', [
    'wrong-code', 'https://evil.example/tw/deck-build/?deckCode=turziW-cHLVVq-ydvpHm',
    'http://asia.pokemon-card.com/tw/deck-build/?deckCode=turziW-cHLVVq-ydvpHm',
    'https://asia.pokemon-card.com@evil.example/tw/deck-build/',
    'https://asia.pokemon-card.com/tw/deck-build/?deckCode=turziW-cHLVVq-ydvpHm&deckCode=aaaaaa-bbbbbb-cccccc',
    'https://asia.pokemon-card.com:444/tw/deck-build/?deckCode=turziW-cHLVVq-ydvpHm',
])
def test_disallowed_urls(value):
    with pytest.raises(ValueError):
        deck_url(value)


def test_parse_hidden_json_and_missing_code():
    assert parse_deck_page(page(data())) == data()
    for html in ['<h1>查無牌組</h1>', '<input id="formDeckList" value="[]">']:
        with pytest.raises(ValueError):
            parse_deck_page(html)
    rows = data()
    rows[0]['count'] = 5
    with pytest.raises(ValueError, match='60'):
        parse_deck_page(page(rows))


def test_card_mark_stage_and_normalized_energy():
    pokemon = parse_card_page(detail('測試基礎', stage='基礎', subtype='招式'), 1, '測試基礎')
    assert pokemon.mark == 'I'
    assert pokemon.kind == 'basic_pokemon'
    assert pokemon.data_origin == 'official_page'
    energy = parse_card_page(detail('基本鬥能量', mark='G', subtype='基本能量卡'), 3, '基本鬥能量')
    assert energy.card_id == 'basic-energy:鬥'
    assert energy.mark == '' and energy.set_id == '' and energy.image_url == ''
    assert energy.data_origin == 'normalized_energy'
    with pytest.raises(ValueError, match='不在'):
        parse_card_page(detail('範圍外', mark='G'), 5, '範圍外')
    with pytest.raises(ValueError, match='不一致'):
        parse_card_page(detail('卡片甲'), 6, '卡片乙')


@pytest.mark.parametrize('kind',list('草火水雷超鬥惡鋼'))
@pytest.mark.parametrize('wrapper',['{}','【{}】','〖{}〗'])
def test_basic_energy_bracket_names_are_canonical(kind,wrapper):
    name='基本'+wrapper.format(kind)+'能量'
    card=parse_card_page(detail(name,mark='G',subtype='基本能量卡'),7,name)
    assert card.name==f'基本{kind}能量' and card.card_id==f'basic-energy:{kind}'
    assert card.basic_energy_type==kind and card.mark==''


def test_energy_icon_alias_requires_matching_type_and_official_basic_category():
    html=detail('基本<img src="/various_images/energy/Grass.png">能量',subtype='基本能量卡')
    assert parse_card_page(html,7,'基本【草】能量').basic_energy_type=='草'
    with pytest.raises(ValueError,match='不一致'):parse_card_page(html,7,'基本【火】能量')
    with pytest.raises(ValueError,match='不一致'):
        parse_card_page(detail('基本草能量',subtype='特殊能量卡'),7,'基本【草】能量')
    with pytest.raises(ValueError,match='種類無法確認'):
        parse_card_page(detail('基本【妖】能量',subtype='基本能量卡'),7,'基本【妖】能量')


def test_bracket_energy_full_import_merges_printings_and_reuses_cache(tmp_path):
    rows=[{'cardId':1,'cardName':'測試基礎','count':4}, {'cardId':2,'cardName':'測試物品','count':4},
          {'cardId':3,'cardName':'基本【草】能量','count':26},{'cardId':4,'cardName':'基本草能量','count':26}]
    def fetch(url):
        if '/deck-build/' in url:return page(rows)
        if url.endswith('/3/'):return detail('基本草能量',mark='G',subtype='基本能量卡')
        if url.endswith('/4/'):return detail('基本【草】能量',mark='F',subtype='基本能量卡')
        return fake_fetch(url)
    state=import_website('aaaaaa-bbbbbb-cccccc',tmp_path,fetch=fetch)
    assert state.deck.counts['basic-energy:草']==52 and len(state.deck.cards)==3
    def cached(url):
        assert '/deck-build/' in url
        return fetch(url)
    assert import_website('aaaaaa-bbbbbb-cccccc',tmp_path,fetch=cached)==state


def test_import_cache_and_cancel(tmp_path):
    state = import_website('aaaaaa-bbbbbb-cccccc', tmp_path, fetch=fake_fetch)
    state.validate()
    assert sum(state.deck.counts.values()) == 60
    assert len(list(tmp_path.glob('*.json'))) == 3
    requests = []
    def cached_fetch(url):
        requests.append(url)
        assert '/deck-build/' in url
        return fake_fetch(url)
    assert import_website('aaaaaa-bbbbbb-cccccc', tmp_path, fetch=cached_fetch) == state
    assert len(requests) == 1
    canceled = threading.Event()
    canceled.set()
    with pytest.raises(InterruptedError):
        import_website('aaaaaa-bbbbbb-cccccc', cancel=canceled, fetch=fake_fetch)


def test_atomic_failure_no_partial_cache(tmp_path):
    def bad_fetch(url):
        return detail('測試物品', mark='G') if url.endswith('/2/') else fake_fetch(url)
    with pytest.raises(ValueError, match='整副牌組匯入取消'):
        import_website('aaaaaa-bbbbbb-cccccc', tmp_path, fetch=bad_fetch)
    assert not list(tmp_path.glob('*.json'))


def test_redirect_block():
    with pytest.raises(ValueError):
        SafeRedirect().redirect_request(None, None, 302, '', {}, 'https://evil.example/data')


def test_ace_exact_version_and_missing_metadata():
    card = parse_card_page(detail('測試物品'), 2, '測試物品')
    positive = '<input name="trainersTag[]" value="104" checked><p class="resultNumber">1</p><a href="/tw/card-search/detail/2/">卡</a>'
    assert check_ace_spec(card, 2, lambda _: positive)
    with pytest.raises(ValueError, match='印刷版本'):
        check_ace_spec(card, 7, lambda _: positive)
    with pytest.raises(ValueError, match='格式'):
        check_ace_spec(card, 2, lambda _: '<p class="resultNumber">0</p>')
