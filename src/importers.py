"""Atomic, offline import. Never replaces unsupported printings by name."""
import csv
import io
import json
from .models import Card, Deck, GameState

FIELDS = ['card_id', 'name', 'quantity', 'mark', 'kind', 'set_id', 'number', 'source', 'ace_spec', 'basic_energy_type', 'effect_text', 'data_origin', 'retrieved_at', 'subtype', 'image_url','profile_json']


def parse_rows(rows, name='匯入牌組'):
    deck = Deck(name)
    errors = []
    for i, raw in enumerate(rows, 2):
        try:
            row = {k: v for k, v in raw.items() if v is not None and v != ''}
            qty = row.pop('quantity', None)
            if type(qty) is not int:
                if not isinstance(qty, str) or not qty.isdecimal():
                    raise ValueError("quantity 須為正整數。")
                qty = int(qty)
            if qty <= 0:
                raise ValueError("quantity 須大於零。")
            if 'ace_spec' in row and isinstance(row['ace_spec'], str):
                if row['ace_spec'].lower() not in {'true', 'false', '1', '0'}:
                    raise ValueError("ace_spec 須為 true 或 false。")
                row['ace_spec'] = row['ace_spec'].lower() in {'true', '1'}
            card = Card(**row)
            card.validate()
            if card.card_id in deck.cards and deck.cards[card.card_id] != card:
                raise ValueError("同一版本 ID 的資料互相衝突。")
            deck.cards[card.card_id] = card
            deck.counts[card.card_id] = deck.counts.get(card.card_id, 0) + qty
        except (ValueError, TypeError) as exc:
            errors.append(f"第 {i} 列：{exc}")
    if errors:
        raise ValueError("匯入取消，原資料未變更：\n" + '\n'.join(errors))
    deck.validate(False)
    return GameState(deck, unknown_prizes=0)


def import_text(text, fmt='auto'):
    text = text.lstrip('\ufeff').strip()
    if not text:
        raise ValueError("請先輸入牌組資料。")
    if fmt == 'json' or (fmt == 'auto' and text.startswith(('{', '['))):
        data = json.loads(text)
        if isinstance(data, dict) and 'schema_version' in data:
            return GameState.from_dict(data)
        if isinstance(data, dict) and isinstance(data.get('state'), dict) and 'schema_version' in data['state']:
            # Analysis exports embed their complete session here. Restore only
            # that session; historical targets/results must not become current.
            return GameState.from_dict(data['state'])
        if isinstance(data, list):
            return parse_rows(data)
        if isinstance(data, dict) and isinstance(data.get('cards'), list):
            return parse_rows(data['cards'], data.get('name', '匯入牌組'))
        raise ValueError("JSON 須為卡牌陣列、含 cards 的牌組、版本 1 的牌局檔，或含完整 state 牌局的分析報告。")
    delimiter = '\t' if '\t' in text.splitlines()[0] else ','
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames or not {'card_id', 'name', 'quantity'} <= set(reader.fieldnames):
        raise ValueError("文字／CSV 請包含 card_id,name,quantity,mark,kind 欄位。只有卡名時無法確認版本，請手動補齊。")
    return parse_rows(list(reader))


def export_csv(deck):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    for cid, c in deck.cards.items():
        writer.writerow(dict(card_id=cid, name=c.name, quantity=deck.counts[cid], mark=c.mark, kind=c.kind,
                             set_id=c.set_id, number=c.number, source=c.source, ace_spec=c.ace_spec,
                             basic_energy_type=c.basic_energy_type, effect_text=c.effect_text, data_origin=c.data_origin,
                             retrieved_at=c.retrieved_at, subtype=c.subtype, image_url=c.image_url,profile_json=c.profile_json))
    return out.getvalue()
