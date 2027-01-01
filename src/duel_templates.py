"""Closed data programs. Entire effect text must be accounted for before use."""
from dataclasses import replace
import re,unicodedata,json,hashlib
from functools import lru_cache
from .duel_models import DuelCard
from .models import CONFIG_ROOT

ENERGIES=dict(zip('草火水雷超鬥惡鋼龍無',('Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal','Dragon','Colorless')))
OPERATIONS=frozenset({'draw','shuffle','discard_hand','hand_to_deck','choose_cards','damage','heal','status','coin','if','switch','mark','mill','knock_out','end_turn'})

def normalized(text):
    value=''.join(unicodedata.normalize('NFKC',text).split())
    for cn,en in ENERGIES.items():value=value.replace('【'+cn+'】','['+en+']').replace('[圖示:'+en+']','['+en+']')
    return value

def validate_program(program,depth=0):
    if not isinstance(program,(list,tuple)) or depth>16:raise ValueError('效果模板格式或巢狀深度不合法。')
    for step in program:
        if not isinstance(step,dict) or step.get('op') not in OPERATIONS:raise ValueError('未註冊的效果模板指令。')
        for field in ('amount','count','until','min','max'):
            if field in step and (type(step[field]) is not int or not 0<=step[field]<=9990):raise ValueError('模板數值須為有界非負整數。')
        if step.get('side','self') not in {'self','opponent',0,1}:raise ValueError('未知效果對象。')
        if step['op']=='choose_cards':
            if step.get('source') not in {'deck','hand','discard','prizes','lost'} or step.get('destination') not in {'deck','hand','discard','prizes','lost'}:raise ValueError('未知卡牌區域。')
            if step.get('min',0)>step.get('max',0):raise ValueError('選卡上下限不正確。')
        if step['op'] in {'coin','if'}:
            validate_program(step.get('then',[]),depth+1);validate_program(step.get('else',[]),depth+1)
    return True

@lru_cache(maxsize=1)
def registry():
    data=json.loads((CONFIG_ROOT/'config/duel_effect_templates.json').read_text(encoding='utf-8'))
    if data.get('schema_version')!=1:raise ValueError('不支援的效果模板版本。')
    identifiers=[entry['id'] for entry in data['templates']]
    if len(identifiers)!=len(set(identifiers)):raise ValueError('效果模板ID重複。')
    return tuple((entry['id'],re.compile(entry['pattern']),entry['program']) for entry in data['templates'])

def bind_template(value,match):
    if isinstance(value,list):return [bind_template(item,match) for item in value]
    if isinstance(value,dict):
        if '$capture' in value:
            captured=match.group(value['$capture'])
            if value.get('as')=='int' and captured.isdecimal():return int(captured)
            if value.get('as')=='text':return captured
            raise ValueError('模板參數類型不符。')
        return {key:bind_template(item,match) for key,item in value.items()}
    return value

def match_template(text):
    for key,pattern,program in registry():
        match=pattern.fullmatch(text)
        if match:
            resolved=bind_template(program,match);validate_program(resolved)
            return key,resolved
    return None,None

def legacy_draw_spec(card):
    """Reuse safe simple programs in the existing probability/training engine."""
    _,program=match_template(normalized(card.effect_text))
    supporter=card.subtype=='支援者卡'
    if program and len(program)==1 and program[0].get('op')=='draw' and program[0].get('side')=='self' and set(program[0])=={'op','side','count'}:
        count=program[0]['count'];return {'key':'auto_draw','count':count,'supporter':supporter,'label':f'抽{count}張'}
    if supporter and program and len(program)==3:
        count=program[-1].get('count')
        if count is not None and program==[{'op':'hand_to_deck','side':'self'},{'op':'shuffle','side':'self'},{'op':'draw','side':'self','count':count}]:
            return {'key':'auto_shuffle_draw','count':count,'supporter':True,'label':f'手牌洗回後抽{count}張'}
    return None

def _selection(source,destination,kind,count,minimum=0,side='self'):
    return {'op':'choose_cards','side':side,'source':source,'destination':destination,'filter':kind,'min':minimum,'max':count}

def compile_effect(text):
    """Return a complete program or an explicit reason; no partial regex match."""
    original=normalized(text);s=original
    if not s:return [],[]
    key,resolved=match_template(s)
    if key:return resolved,[]
    program=[]
    # These sentences are information disclosure/shuffling, not extra effects.
    suffixes=('在給對手看過後加入手牌。','在給對手看過後加入手牌,','在給對手看過後加入手牌。並且重洗牌庫。')
    draw=re.fullmatch(r'(?:從自己的牌庫|從牌庫)?抽出?([1-9])張卡。',s)
    if draw:return [{'op':'draw','count':int(draw[1]),'side':'self'}],[]
    shuffled=re.fullmatch(r'將自己的手牌全部放回牌庫並重洗。然後,從牌庫抽出([1-9])張卡。',s)
    if shuffled:return [{'op':'hand_to_deck','side':'self'},{'op':'shuffle','side':'self'},{'op':'draw','side':'self','count':int(shuffled[1])}],[]
    discarded=re.fullmatch(r'將自己的手牌全部丟棄,從牌庫抽出([1-9])張卡。',s)
    if discarded:return [{'op':'discard_hand','side':'self'},{'op':'draw','side':'self','count':int(discarded[1])}],[]
    until=re.fullmatch(r'(?:從自己的牌庫|從牌庫)抽卡直到自己的手牌滿([1-9])張為止。',s)
    if until:return [{'op':'draw','side':'self','until':int(until[1])}],[]
    # A search is completely specified by zone, filter, count and destination.
    search=re.fullmatch(r'從自己的(牌庫|棄牌區)選擇(最多)?([1-9])張(寶可夢卡|基本能量卡|能量卡|支援者卡|物品卡|寶可夢道具卡?)(?:,)?(?:在給對手看過後)?加入手牌。(?:並且重洗牌庫。)?',s)
    if search:
        source='deck' if search[1]=='牌庫' else 'discard'
        kind={'寶可夢卡':'pokemon','基本能量卡':'basic_energy','能量卡':'energy','支援者卡':'supporter','物品卡':'item','寶可夢道具':'tool','寶可夢道具卡':'tool'}[search[4]]
        return [_selection(source,'hand',kind,int(search[3])),*([{'op':'shuffle','side':'self'}] if source=='deck' else [])],[]
    heal=re.fullmatch(r'將這隻寶可夢恢復「?(\d+)」?HP。',s)
    if heal:return [{'op':'heal','target':'source','amount':int(heal[1])}],[]
    recoil=re.fullmatch(r'這隻寶可夢也受到(\d+)點傷害。',s)
    if recoil:return [{'op':'damage','target':'source','amount':int(recoil[1]),'weakness':False}],[]
    status=re.fullmatch(r'將對手的戰鬥寶可夢([中毒灼傷睡眠麻痺混亂、與]+)。',s)
    if status:
        terms={'中毒':'poisoned','灼傷':'burned','睡眠':'asleep','麻痺':'paralyzed','混亂':'confused'}
        found=[value for term,value in terms.items() if term in status[1]]
        if found:return [{'op':'status','target':'defender','conditions':found}],[]
    switch=re.fullmatch(r'將自己的戰鬥寶可夢與備戰寶可夢互換。',s)
    if switch:return [{'op':'switch','side':'self'}],[]
    mill=re.fullmatch(r'將(自己|對手)的牌庫上方([1-9])張卡丟棄。',s)
    if mill:return [{'op':'mill','side':'self' if mill[1]=='自己' else 'opponent','count':int(mill[2])}],[]
    no_attack=re.fullmatch(r'在下個自己的回合,這隻寶可夢無法使用招式。',s)
    if no_attack:return [{'op':'mark','target':'source','key':'cannot_attack_next','value':True}],[]
    coin=re.fullmatch(r'擲1次硬幣若為正面,?(.*)',s)
    if coin:
        steps,issues=compile_effect(coin[1])
        if not issues:return [{'op':'coin','count':1,'then':steps}],[]
    # Multiple fully recognized sentences compose; unknown clauses reject all.
    sentences=[part+'。' for part in s.split('。') if part]
    if len(sentences)>1:
        for sentence in sentences:
            steps,issues=compile_effect(sentence)
            if issues:return [],[original]
            program.extend(steps)
        return program,[]
    return [],[original]

def compile_card(record):
    p=record['printing'];profile=record.get('profile',{});issues=[];attacks=[];abilities=[];bindings=[]
    def binding(text,context):
        normalized_text=normalized(text)
        key,program=match_template(normalized_text)
        bindings.append({'context':context,'template_id':key or ('composed' if not compile_effect(text)[1] else 'unresolved'),
                         'text_sha256':hashlib.sha256(normalized_text.encode('utf-8')).hexdigest()})
    for raw in record.get('attacks',[]):
        damage=raw.get('damage','');match=re.fullmatch(r'(\d*)',damage)
        if not match:issues.append('招式傷害公式：'+raw['name']);base=0
        else:base=int(match[1] or 0)
        program,unknown=compile_effect(raw['text'])
        binding(raw['text'],'attack:'+raw['name'])
        if unknown:issues.append('招式效果：'+raw['name'])
        attacks.append({'name':raw['name'],'cost':raw.get('cost',[]),'damage':base,'program':program,'text':raw['text']})
    for raw in record.get('abilities',[]):
        text=normalized(raw['text']);frequency='once_per_turn'
        prefix='在自己的回合時可使用1次。'
        if text.startswith(prefix):program,unknown=compile_effect(text[len(prefix):])
        else:program,unknown=[],[text]
        if unknown:issues.append('特性：'+raw['name'])
        binding(text[len(prefix):] if text.startswith(prefix) else text,'ability:'+raw['name'])
        abilities.append({'name':raw['name'],'program':program,'frequency':frequency,'text':raw['text']})
    program=[]
    if p['kind']=='trainer':
        program,unknown=compile_effect(p['effect_text'])
        binding(p['effect_text'],'trainer')
        if unknown:issues.append('訓練家效果')
        if not p['effect_text']:issues.append('缺少訓練家效果卡文')
        if p.get('subtype')=='寶可夢道具' and p.get('effect_text'):issues.append('道具持續效果')
        if p.get('subtype')=='競技場卡' and p.get('effect_text'):issues.append('競技場持續效果')
    if p['kind']=='special_energy':issues.append('特殊能量規則')
    if p['kind'] in {'pokemon','basic_pokemon'} and (not record.get('hp') or not profile.get('type')):issues.append('HP／屬性資料')
    if p['kind']=='pokemon' and not profile.get('evolves_from'):issues.append('進化來源資料')
    if p['kind'] in {'pokemon','basic_pokemon'} and not attacks and not abilities:issues.append('招式／特性欄位缺失')
    if record.get('other_clauses'):issues.append('其他規則文字')
    # Rule-box prize counts and special tags require verified explicit metadata.
    prizes=record.get('prize_count',1)
    if p['kind'] in {'pokemon','basic_pokemon'} and profile.get('has_rule_box') is not False and 'prize_count' not in record:issues.append('規則寶可夢獎賞數尚未核對')
    weak=record.get('weakness') or {};resist=record.get('resistance') or {}
    return DuelCard(p['card_id'],p['name'],p['mark'],p['kind'],p.get('subtype',''),
        hp=record.get('hp') or 0,element=profile.get('type',''),stage={'基礎':0,'1階進化':1,'2階進化':2}.get(profile.get('stage'),0),
        evolves_from=profile.get('evolves_from',''),weakness=next(iter(weak.get('types',[])),''),
        resistance=next(iter(resist.get('types',[])),''),resistance_amount=int(re.search(r'(\d+)',resist.get('value','')).group(1)) if re.search(r'(\d+)',resist.get('value','')) else 30,
        retreat=record.get('retreat') or 0,prizes=prizes,ace_spec=p.get('ace_spec',False),attacks=tuple(attacks),abilities=tuple(abilities),
        program=tuple(program),bindings=tuple(bindings),issues=tuple(dict.fromkeys(issues)),source=p['source'],source_hash=record['source_sha256'])

def basic_energies():
    return {f'basic-energy:{cn}':DuelCard(f'basic-energy:{cn}',f'基本{cn}能量',kind='basic_energy',basic_energy=en) for cn,en in ENERGIES.items() if en not in {'Dragon','Colorless'}}
