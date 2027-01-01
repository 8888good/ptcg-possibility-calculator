"""Read-only importer for the public Taiwan Trainer deck builder.

Verified against the page's formDeckList field on 2026-11-26. No JS execution,
login, bulk card database requests, or deck registration requests are used.
"""
from dataclasses import asdict, replace
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
import json
import re
import threading
import hashlib
from .models import Card, Deck, GameState, MARKS

BASE = 'https://asia.pokemon-card.com'
CODE = re.compile(r'[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}')
ENERGY_SYMBOLS=dict(zip(('Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal'),'草火水雷超鬥惡鋼'))


def basic_energy_name_type(value):
    text=''.join(value.split())
    match=re.fullmatch(r'基本(?:([草火水雷超鬥惡鋼])|【([草火水雷超鬥惡鋼])】|〖([草火水雷超鬥惡鋼])〗|\[圖示:([A-Za-z]+)\])能量',text)
    if not match:return None
    return next((group for group in match.groups()[:3] if group),None) or ENERGY_SYMBOLS.get(match[4])


def deck_url(value):
    value = value.strip()
    if CODE.fullmatch(value):
        return BASE + '/tw/deck-build/?' + urlencode({'deckCode': value})
    p = urlsplit(value)
    if (p.scheme != 'https' or p.netloc != 'asia.pokemon-card.com'
            or p.path != '/tw/deck-build/' or p.fragment):
        raise ValueError('目前僅支援台灣官方訓練家網站的 /tw/deck-build/ 分享網址或三段牌組代碼。')
    query = parse_qs(p.query)
    codes = query.get('deckCode', [])
    if len(codes) != 1 or not CODE.fullmatch(codes[0]):
        raise ValueError('網址中的 deckCode 格式不正確。')
    return BASE + '/tw/deck-build/?' + urlencode({'deckCode': codes[0]})


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != 'https' or p.netloc != 'asia.pokemon-card.com':
            raise ValueError('官方頁面轉址到未允許的來源，已停止。')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_page(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'asia.pokemon-card.com':
        raise ValueError('不允許的資料來源。')
    request = Request(url, headers={'User-Agent': 'PTCG-Strategy-Assistant/0.2 (personal deck analysis)'})
    with build_opener(SafeRedirect()).open(request, timeout=15) as response:
        if 'text/html' not in response.headers.get('Content-Type', ''):
            raise ValueError('網站未回傳預期的 HTML，請稍後再試。')
        raw = response.read(3_000_001)
        if len(raw) > 3_000_000:
            raise ValueError('官方頁面超出大小限制，請改用檔案匯入。')
        return raw.decode('utf-8-sig')


class DeckParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.value = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('id') == 'formDeckList':
            if self.value is not None:
                raise ValueError('網站出現重複牌組資料，無法安全解析。')
            self.value = attrs.get('value')


def parse_deck_page(html):
    p = DeckParser()
    p.feed(html)
    try:
        rows = json.loads(p.value or 'null')
    except json.JSONDecodeError as exc:
        raise ValueError('官方牌組資料不是有效 JSON。') from exc
    if not isinstance(rows, list) or not 1 <= len(rows) <= 60:
        raise ValueError('找不到可用牌組，請確認分享代碼是否正確，或網站格式是否已變更。')
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('牌組資料結構異常。')
        cid, count, name = row.get('cardId'), row.get('count'), row.get('cardName')
        if type(cid) is not int or not 0 < cid < 10000000 or cid in seen:
            raise ValueError('官方卡牌 ID 重複或格式異常。')
        if type(count) is not int or not 1 <= count <= 60 or not isinstance(name, str) or not name.strip():
            raise ValueError('官方卡牌張數或卡名格式異常。')
        seen.add(cid)
    if sum(row['count'] for row in rows) != 60:
        raise ValueError('官方牌組並非 60 張，不會作為完整牌組匯入。')
    return rows


class Node:
    def __init__(self, tag='', attrs=None):
        self.tag, self.attrs, self.children = tag, dict(attrs or []), []

    def text(self):
        return ''.join(child.text() if isinstance(child, Node) else child for child in self.children)

    def nodes(self, tag=None, cls=None):
        found = []
        if (tag is None or self.tag == tag) and (cls is None or cls in self.attrs.get('class', '').split()):
            found.append(self)
        for child in self.children:
            if isinstance(child, Node):
                found.extend(child.nodes(tag, cls))
        return found


class DetailParser(HTMLParser):
    VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag == 'img' and '/energy/' in (node.attrs.get('src') or ''):
            node.children.append('[圖示:' + Path(urlsplit(node.attrs['src']).path).stem + ']')
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, value):
        self.stack[-1].children.append(value)


def clean(value):
    return re.sub(r'\s+', ' ', value).strip()


def parse_pokemon_profile(root,card,stage):
    info=root.nodes('p','mainInfomation')
    images=info[0].nodes('img') if len(info)==1 else []
    types=[Path(urlsplit(image.attrs.get('src','')).path).stem for image in images]
    if len(types)!=1 or types[0] not in {'Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal','Dragon','Colorless'}:return ''
    if stage not in {'基礎','1階進化','2階進化'}:return ''
    previous=''
    lists=root.nodes('ul','evolutionStep')
    level='first' if stage=='1階進化' else 'second' if stage=='2階進化' else None
    candidates=set()
    # A branching evolution family can have several species at the previous
    # stage. Follow the active species' actual nested branch, not every name
    # in the preceding level (Dipplin is the Hydrapple branch, not Flapple).
    branch_parents=set()
    def walk_group(group,parent=''):
        last=parent
        for child in group.children:
            if not isinstance(child,Node):continue
            if child.tag=='li' and 'step' in child.attrs.get('class','').split():
                links=[node for node in child.children if isinstance(node,Node) and node.tag=='a']
                if not links:continue
                current=clean(links[0].text())
                if current==card.name and parent:branch_parents.add(parent)
                last=current
            else:
                for nested in child.children:
                    if isinstance(nested,Node) and nested.tag=='ul' and 'evolutionStep' in nested.attrs.get('class','').split():walk_group(nested,last)
    for group in lists:
        if 'first' in group.attrs.get('class','').split():walk_group(group)
    if level:
        for group in lists:
            if level not in group.attrs.get('class','').split():continue
            for child in group.children:
                if isinstance(child,Node) and child.tag=='li' and 'step' in child.attrs.get('class','').split():
                    links=child.nodes('a')
                    if links:candidates.add(clean(links[0].text()))
        if len(branch_parents)==1:previous=next(iter(branch_parents))
        elif len(candidates)==1:previous=next(iter(candidates))
    return json.dumps(dict(name=card.name,source=card.source,type=types[0],stage=stage,evolves_from=previous,
        has_rule_box=None,effect_hash=hashlib.sha256(''.join(card.effect_text.split()).encode()).hexdigest()),ensure_ascii=False)


def check_pokemon_rulebox(card,card_id,fetch):
    # Verify exact printing against every current official Rule Box category.
    categories={'6','7','8','102','103','107'}
    params=[('keyword',card.name),('cardType','1'),('regulation','all')]+[('spPokemon[]',key) for key in sorted(categories)]
    parser=DetailParser();parser.feed(fetch(BASE+'/tw/card-search/list/?'+urlencode(params)))
    options=[node for node in parser.root.nodes('input') if node.attrs.get('name')=='spPokemon[]']
    if {node.attrs.get('value') for node in options}!=categories:return None
    if not all('checked' in node.attrs for node in options):return None
    totals={clean(node.text()) for node in parser.root.nodes('p','resultNumber')}
    if len(totals)!=1 or not next(iter(totals)).isdecimal():return None
    if totals=={'0'}:return False
    if any(node.attrs.get('href')==f'/tw/card-search/detail/{card_id}/' for node in parser.root.nodes('a')):return True
    return None  # Pagination or changed markup must not become a negative guess.


def parse_card_page(html, card_id, expected_name):
    parser = DetailParser()
    parser.feed(html)
    root = parser.root
    headers = root.nodes('h1', 'cardDetail')
    if len(headers) != 1:
        raise ValueError(f'{expected_name}：找不到官方卡牌詳情。')
    header = headers[0]
    markers = header.nodes(cls='evolveMarker')
    stage = clean(markers[0].text()) if markers else ''
    name = clean(''.join(c if isinstance(c, str) else c.text() if 'evolveMarker' not in c.attrs.get('class', '').split() else '' for c in header.children))
    details = root.nodes('section', 'cardInformationColumn')
    expansions = root.nodes('section', 'expansionColumn')
    if len(details) != 1 or len(expansions) != 1:
        raise ValueError(f'{name}：卡牌詳情格式已變更。')
    types = [clean(n.text()) for n in details[0].nodes('h3', 'commonHeader')]
    subtype = next((t for t in types if t in {'基本能量卡','特殊能量卡','支援者卡','物品卡','競技場卡','寶可夢道具'}), '')
    energy_alias=(subtype=='基本能量卡' and basic_energy_name_type(name) is not None and
                  basic_energy_name_type(name)==basic_energy_name_type(expected_name))
    if name != expected_name.strip() and not energy_alias:
        raise ValueError(f'版本 {card_id} 卡名不一致：牌組為 {expected_name}，官方詳情為 {name}。')
    effects = '\n'.join(clean(n.text()) for n in details[0].nodes('p', 'skillEffect'))
    stamp = datetime.now(timezone.utc).isoformat()
    source = f'{BASE}/tw/card-search/detail/{card_id}/'
    if subtype == '基本能量卡':
        # Keep energy type/count only; do not import this printing's old mark,
        # set, collector number or art into the H/I/J printing catalogue.
        kind=basic_energy_name_type(name)
        if not kind:
            raise ValueError(f'{name}：基本能量種類無法確認。')
        return Card(f'basic-energy:{kind}', f'基本{kind}能量', kind='basic_energy', basic_energy_type=kind,
                    source=source, data_origin='normalized_energy', retrieved_at=stamp, subtype=subtype)
    marks = expansions[0].nodes('span', 'alpha')
    mark = clean(marks[0].text()) if len(marks) == 1 else ''
    if mark not in MARKS:
        raise ValueError(f'{name}（TW-{card_id}）：官方標記為 {mark or "未知"}，不在 H／I／J 範圍。')
    if stage:
        kind = 'basic_pokemon' if stage == '基礎' else 'pokemon'
    elif subtype == '特殊能量卡':
        kind = 'special_energy'
    elif subtype in {'支援者卡','物品卡','競技場卡','寶可夢道具'}:
        kind = 'trainer'
    else:
        raise ValueError(f'{name}：無法確認卡牌種類，請人工檢查。')
    symbols = expansions[0].nodes('span', 'expansionSymbol')
    numbers = expansions[0].nodes('span', 'collectorNumber')
    images = root.nodes('div', 'cardImage')
    image_url = images[0].nodes('img')[0].attrs.get('src', '') if images and images[0].nodes('img') else ''
    set_id = ''
    if symbols and symbols[0].nodes('img'):
        set_id = Path(urlsplit(symbols[0].nodes('img')[0].attrs.get('src', '')).path).stem
    card = Card(f'TW-{card_id}', name, mark, kind, set_id, clean(numbers[0].text()) if numbers else '',
                source, effects, False, data_origin='official_page', retrieved_at=stamp,
                subtype=subtype, image_url=image_url)
    if kind in {'basic_pokemon','pokemon'}:card=replace(card,profile_json=parse_pokemon_profile(root,card,stage))
    card.validate()
    return card


def check_ace_spec(card, card_id, fetch):
    # Detail pages omit ACE SPEC rules. Query the site's actual ACE filter,
    # never infer the flag from an arbitrary mention in effect text.
    if card.kind not in {'trainer', 'special_energy'}:
        return False
    field = 'trainersTag[]' if card.kind == 'trainer' else 'energiesTag[]'
    params = {'keyword': card.name, 'cardType': '2' if card.kind == 'trainer' else '3',
              'regulation': 'all', field: '104'}
    parser = DetailParser()
    parser.feed(fetch(BASE + '/tw/card-search/list/?' + urlencode(params)))
    root = parser.root
    checked = any(n.attrs.get('name') == field and n.attrs.get('value') == '104' and 'checked' in n.attrs
                  for n in root.nodes('input'))
    totals = {clean(n.text()) for n in root.nodes('p', 'resultNumber')}
    if not checked or len(totals) != 1 or not next(iter(totals)).isdecimal():
        raise ValueError(f'{card.name}：官方 ACE SPEC 篩選格式無法確認。')
    if totals == {'0'}:
        return False
    if any(n.attrs.get('href') == f'/tw/card-search/detail/{card_id}/' for n in root.nodes('a')):
        return True
    raise ValueError(f'{card.name}：ACE SPEC 結果未能確認此印刷版本，請人工確認，未自動套用其他版本。')


def import_website(value, cache_dir=None, cancel=None, progress=None, fetch=fetch_page):
    event = cancel or threading.Event()
    url = deck_url(value)
    if event.is_set():
        raise InterruptedError('匯入已取消。')
    rows = parse_deck_page(fetch(url))
    cards, counts, pending, errors = {}, {}, {}, []
    cache = Path(cache_dir) if cache_dir else None
    for i, row in enumerate(rows, 1):
        if event.is_set():
            raise InterruptedError('匯入已取消。')
        cid, name = row['cardId'], row['cardName']
        cache_file = cache / f'{cid}-v3.json' if cache else None
        if progress:
            progress(f'官方卡牌核對 {i}/{len(rows)}：{name}')
        try:
            card = None
            if cache_file and cache_file.exists():
                try:
                    cached = Card(**json.loads(cache_file.read_text(encoding='utf-8')))
                    age = datetime.now(timezone.utc) - datetime.fromisoformat(cached.retrieved_at)
                    same_name=(cached.name==name or (cached.kind=='basic_energy' and
                        basic_energy_name_type(name)==cached.basic_energy_type))
                    if timedelta(0) <= age <= timedelta(days=7) and same_name and cached.source == f'{BASE}/tw/card-search/detail/{cid}/':
                        cached.validate()
                        card = cached
                except (ValueError, TypeError, KeyError):
                    card = None
            if card is None:
                html = fetch(f'{BASE}/tw/card-search/detail/{cid}/')
                card = parse_card_page(html, cid, name)
                if event.is_set():
                    raise InterruptedError('匯入已取消。')
                card = replace(card, ace_spec=check_ace_spec(card, cid, fetch))
                if card.profile_json:
                    metadata=json.loads(card.profile_json)
                    try:metadata['has_rule_box']=check_pokemon_rulebox(card,cid,fetch)
                    except (ValueError,OSError):metadata['has_rule_box']=None
                    card=replace(card,profile_json=json.dumps(metadata,ensure_ascii=False))
                    card.validate()
                pending[cid] = card
                if event.wait(.15):
                    raise InterruptedError('匯入已取消。')
            if card.card_id in cards and cards[card.card_id].kind != 'basic_energy':
                raise ValueError('官方版本 ID 發生衝突。')
            cards[card.card_id] = card
            counts[card.card_id] = counts.get(card.card_id, 0) + row['count']
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        raise ValueError('整副牌組匯入取消，原牌局未變更：\n' + '\n'.join(errors))
    state = GameState(Deck('官方牌組 ' + parse_qs(urlsplit(url).query)['deckCode'][0], cards, counts), unknown_prizes=6,
                      note='來源：' + url + '\n僅抓取此牌組所需版本；基本能量已轉為種類／張數資料。效果依完整卡文自動辨識，未支援者另列。')
    state.validate()
    if event.is_set():
        raise InterruptedError('匯入已取消。')
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        for cid, card in pending.items():
            (cache / f'{cid}-v3.json').write_text(json.dumps(asdict(card), ensure_ascii=False, indent=2), encoding='utf-8')
    return state
