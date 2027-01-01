"""Repair bounded printed values only when exact bilingual printing evidence agrees.

This does not translate or manufacture effects. A changed effect clause, attack
count, ambiguous printing, or unsupported variable damage remains a review item.
"""
import argparse,json,re,unicodedata,hashlib
from collections import defaultdict,Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def normalized(text):
    text=unicodedata.normalize('NFKD',str(text or '')).replace('’',"'").replace('×','x')
    text=''.join(c for c in text if not unicodedata.combining(c))
    for symbol in 'GRWLPFDMNC':text=text.replace('{'+symbol+'}','['+symbol+']')
    return ''.join(text.lower().split())

def energy(values):return [v.upper().replace('DARKNESS','DARK') for v in values if normalized(v) not in ('noenergycost','none','free')]
def number(value):return str(int(value)) if str(value).isdigit() else str(value)
def damage(value):
    if isinstance(value,dict):return int(value.get('amount') or 0),str(value.get('suffix') or '').replace('×','x')
    match=re.fullmatch(r'(\d+)?([+×x-]?)',str(value or ''))
    if not match:raise ValueError('unsupported damage notation')
    return int(match[1] or 0),match[2].replace('×','x')
def fingerprint(d):
    parts=d.get('card_key','').split('|')
    if len(parts)!=6:return None
    parts[4]=','.join('0' if x in ('','None','null') else x for x in parts[4].split(','))
    parts[5]=','.join(str(len(energy(a.get('cost',[])))) for a in d.get('attacks',[]))
    return '|'.join(parts)
def printed(d):
    weakness=d.get('weakness') or {};resistance=d.get('resistance') or {}
    if weakness.get('type') and weakness.get('value') not in ('×2','x2',None):raise ValueError('unconfirmed weakness rule')
    evolve=d.get('evolve_from') or []
    if isinstance(evolve,str):evolve=[evolve]
    return {'mark':d['regulation'],'stage':{'Basic':'BASIC','Stage 1':'STAGE_1','Stage 2':'STAGE_2'}[d['stage']],
        'hp':int(d['hp']),'types':energy(d.get('types_en',d.get('types',[]))),
        'retreat':['COLORLESS']*int(d.get('retreat',0)),
        'evolvesFrom':evolve[0] if len(evolve)==1 else '',
        'weakness':[{'type':t,'value':2,'mode':'multiply'} for t in energy(weakness.get('type',[]))],
        'resistance':[{'type':t,'value':-int(re.sub(r'[^0-9]','',str(resistance.get('value') or '30')))} for t in energy(resistance.get('type',[]))],
        'attacks':[{'cost':energy(a.get('cost',[])),'damage':damage(a.get('damage'))[0],
            'calculation':damage(a.get('damage'))[1]} for a in d.get('attacks',[])]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw',type=Path,default=ROOT/'outputs/hij-native-raw-metadata-20261225.json')
    parser.add_argument('--english',type=Path,default=ROOT/'outputs/hij-community-en.json')
    parser.add_argument('--traditional',type=Path,default=ROOT/'outputs/hij-community-tc.json')
    parser.add_argument('--output',type=Path,default=ROOT/'full_engine/data/metadata_overrides.json')
    args=parser.parse_args();load=lambda p:json.loads(p.read_text(encoding='utf-8'))
    alias_file=ROOT/'config/native_rules_equivalents.json'
    equivalent=set()
    if alias_file.is_file():
        equivalent={(normalized(r['native_text']),normalized(r['source_text'])) for r in load(alias_file)['equivalents']}
    same_clause=lambda a,b:normalized(a)==normalized(b) or (normalized(a),normalized(b)) in equivalent
    raw=load(args.raw);english=load(args.english);traditional=load(args.traditional)
    by_print=defaultdict(list);by_fp=defaultdict(list)
    canonical_names=defaultdict(set)
    for c in raw:canonical_names[normalized(c['name'])].add(c['name'])
    for row in {r['key']:r for r in raw}.values():by_print[(row['set'].upper(),number(row['number']))].append(row)
    for row in traditional:
        if row.get('card_key'):by_fp[fingerprint(row)].append(row)
    corrections=[];reviews=[]
    seen=set()
    for d in english:
        if d['card_type']!='Pokémon' or d.get('regulation') not in ('H','I','J'):continue
        candidates=[c for c in by_print[(d['set_name'].upper(),number(d['number']))] if normalized(c['name'])==normalized(d['name']) and c['category']=='POKEMON']
        if len(candidates)!=1:continue
        c=candidates[0]
        if c['key'] in seen:continue
        seen.add(c['key'])
        try:target=printed(d)
        except (ValueError,KeyError,TypeError):continue
        parent_names=canonical_names[normalized(target['evolvesFrom'])]
        if len(parent_names)==1:target['evolvesFrom']=next(iter(parent_names))
        before={k:c.get(k) for k in target}
        before['attacks']=[{k:a[k] for k in ('cost','damage','calculation')} for a in c['attacks']]
        for a,b in zip(before['attacks'],target['attacks']):
            if a['calculation'].replace('×','x')==b['calculation'].replace('×','x'):b['calculation']=a['calculation']
        if before==target:continue
        item={'key':c['key'],'expected':before,'corrected':target,'english_source':d['url']}
        peers=[p for p in by_fp[fingerprint(d)] if energy(p.get('types_en',p.get('types',[])))==target['types'] and
            int(p.get('hp',0))==target['hp'] and len(p.get('attacks',[]))==len(target['attacks']) and
            all(energy(a.get('cost',[]))==b['cost'] and damage(a.get('damage'))[0]==b['damage'] for a,b in zip(p.get('attacks',[]),target['attacks']))]
        same_effect=len(c['attacks'])==len(d.get('attacks',[])) and len(c['abilities'])==len(d.get('abilities',[])) and all(
            same_clause(a['text'],b.get('effect')) for a,b in zip(c['attacks'],d.get('attacks',[]))) and all(
            same_clause(a['text'],b.get('effect')) for a,b in zip(c['abilities'],d.get('abilities',[])))
        # +/x is a printed annotation; a custom reducer computes its actual value.
        # A changed numeric base may affect that reducer and needs separate review.
        changed_damage=any(a['damage']!=b['damage'] for a,b in zip(before['attacks'],target['attacks']))
        plain=not c['customReducer'] and not c['abilities'] and not any(a['text'] for a in c['attacks'])
        if not peers or not same_effect or (changed_damage and not plain):
            item['reason']='no_bilingual_confirmation' if not peers else 'effect_text_requires_review' if not same_effect else 'custom_damage_requires_review'
            reviews.append(item);continue
        item['traditional_sources']=sorted({p['url'] for p in peers})
        item['evidence_sha256']=hashlib.sha256(json.dumps([d,*peers],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        corrections.append(item)
    report={'schema_version':1,'source_commit':'18e0de2feb7a35ebe4296ede0ba6cc768961489b',
        'engine_commit':'4b36f32f56db149dd847e57ff75878731012f83d','corrections':corrections,'needs_review':reviews}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Bilingual-confirmed metadata corrections:',len(corrections),'pending review:',len(reviews),dict(Counter(r['reason'] for r in reviews)))

if __name__=='__main__':main()
