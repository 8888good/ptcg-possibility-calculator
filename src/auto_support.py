"""Closed, full-text templates. Imported text is data, never executable code."""
from functools import lru_cache
import hashlib,json,re,unicodedata
from html import escape


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC',text).split())


@lru_cache(maxsize=8192)
def template(card):
    from .zone_effects import spec as zone_spec
    zone=zone_spec(card)
    if zone and zone['zone']!='ability':return zone
    if card.kind!='trainer' or card.subtype not in {'物品卡','支援者卡'}:return None
    text=normalized(card.effect_text)
    match=re.fullmatch(r'從自己的牌庫抽出([1-9])張卡。',text)
    if match:return {'key':'auto_draw','count':int(match[1]),'supporter':card.subtype=='支援者卡','label':'抽'+match[1]+'張'}
    match=re.fullmatch(r'將自己的手牌全部放回牌庫並重洗。然後,從牌庫抽出([1-9])張卡。',text)
    if match and card.subtype=='支援者卡':
        return {'key':'auto_shuffle_draw','count':int(match[1]),'supporter':True,'label':'手牌洗回後抽'+match[1]+'張'}
    from .training import EFFECTS
    from .advanced_effects import EXTRA_EFFECTS
    for key,(name,known) in {**EFFECTS,**EXTRA_EFFECTS}.items():
        subtype='支援者卡' if key=='lillie' else '物品卡'
        if card.subtype==subtype and text==normalized(known):
            return {'key':key,'supporter':key=='lillie','label':'相同卡文：'+name}
    # Extra clauses, opponent effects and conditional text never partially match.
    return None


def auto_key(card):
    spec=template(card)
    return spec['key'] if spec else None


def apply_draw_template(state,cid):
    from . import training as core
    from .goal_progress import ensure,move
    spec=template(state.deck.cards[cid])
    if not spec or spec['key'] not in {'auto_draw','auto_shuffle_draw'}:raise ValueError('未辨識的抽牌模板。')
    t=state.training
    if spec['supporter'] and (t.get('supporter_used') or (t['turn']==1 and t['first_player'])):
        raise ValueError('本回合不能再使用支援者，或為先攻首回合。')
    if not state.deck_size() and (spec['key']=='auto_draw' or sum(state.zones['hand'].values())<=1):
        raise ValueError('沒有可抽取的牌，不能使用此效果。')
    new=state.clone();ensure(new);new.training.pop('bench_trigger',None)
    move(new,cid,'hand','discard',used=True);new.zones['hand'][cid]-=1
    new.zones['discard'][cid]=new.zones['discard'].get(cid,0)+1
    if spec['key']=='auto_shuffle_draw':
        for held,q in list(new.zones['hand'].items()):
            move(new,held,'hand','deck',q);new.training['deck_order'].extend([held]*q)
        new.zones['hand']={};core.shuffle_deck(new)
    drawn=core.draw_into_hand(new,spec['count'])
    if spec['supporter']:new.training['supporter_used']=True
    core.log(new,f'使用{state.deck.cards[cid].name}（自動模板）：抽{len(drawn)}張。')
    new.validate();return new


@lru_cache(maxsize=8192)
def validated_profile(card):
    try:
        p=json.loads(card.profile_json)
        if not isinstance(p,dict):return None
        if card.kind not in {'pokemon','basic_pokemon'} or card.data_origin!='official_page':return None
        if p.get('name')!=card.name or p.get('source')!=card.source:return None
        if p.get('effect_hash')!=hashlib.sha256(''.join(card.effect_text.split()).encode()).hexdigest():return None
        if p.get('type') not in {'Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal','Dragon','Colorless'}:return None
        if p.get('has_rule_box') is not None and type(p['has_rule_box']) is not bool:return None
        if p.get('stage') not in {'基礎','1階進化','2階進化'}:return None
        if (card.kind=='basic_pokemon')!=(p['stage']=='基礎'):return None
        if not isinstance(p.get('evolves_from',''),str):return None
        return p
    except (ValueError,TypeError):return None


def support_rows(state):
    from .training import effect_key
    from .advanced_effects import ability_key,tower,profile
    rows=[]
    for cid,card in state.deck.cards.items():
        key=effect_key(card);spec=template(card);ability=ability_key(card)
        status='未支援';reason='效果尚未納入模擬；仍可作關鍵卡計算抽取機率。'
        if card.kind=='basic_energy':status='已支援';reason='基本能量與已支援代價。'
        elif key:
            status='已支援';reason=('自動模板：'+spec['label']) if spec else '完整卡文符合已支援效果。'
            if key in {'switch'}:status='部分支援';reason='可手動使用；機率策略不主動使用此效果。'
            if key=='zone_stamp':status='部分支援';reason='依昏厥按鈕處理自己洗手抽5張；不處理對手手牌。'
        elif card.kind in {'pokemon','basic_pokemon'}:
            p=profile(card);status='部分支援'
            reason=('特性已支援；攻擊與傷害未模擬。' if ability else '抽取／入場可處理；其他特性及攻擊未自動實作。')
            if ability=='syrup_supply':reason='手牌附能已支援；恢復HP與攻擊未模擬，取得關鍵卡策略不主動使用此純附能效果。'
            if not p:reason+=' 尚缺屬性／規則框資料。'
            elif p.get('has_rule_box') is None:reason+=' 屬性已讀取，規則框仍待核對。'
        elif tower(card):status='部分支援';reason='已納入對喵喵ex的封鎖，其他對象未完整模擬。'
        rows.append(dict(card_id=cid,name=card.name,quantity=state.deck.counts[cid],status=status,reason=reason,template=key or ability or ''))
    return rows


def summary_text(state):
    rows=support_rows(state)
    counts={label:sum(row['quantity'] for row in rows if row['status']==label) for label in ('已支援','部分支援','未支援')}
    return '匯入自動辨識：'+' ／ '.join(f'{key} {value}張' for key,value in counts.items())


def support_html(state):
    rows=support_rows(state)
    return '<p>'+escape(summary_text(state))+'</p><p>已支援指本工具範圍內的效果；不是完整對戰裁定。</p><table border="1" cellpadding="5"><tr><td>卡牌</td><td>狀態</td><td>辨識結果／限制</td></tr>'+''.join(
        '<tr><td>'+escape(row['name'])+f' ×{row["quantity"]}</td><td>'+row['status']+'</td><td>'+escape(row['reason'])+'</td></tr>' for row in rows)+'</table>'
