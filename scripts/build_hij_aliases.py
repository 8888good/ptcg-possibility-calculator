"""Build auditable aliases; ambiguous matches stay unbound."""
import json,re,hashlib,argparse,unicodedata
from pathlib import Path
from collections import defaultdict,Counter
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--native',type=Path,default=ROOT/'outputs/hij-native-catalog-20261225.json')
parser.add_argument('--traditional',type=Path,default=ROOT/'outputs/hij-community-tc.json')
parser.add_argument('--english',type=Path,default=ROOT/'outputs/hij-community-en.json')
parser.add_argument('--output',type=Path,default=ROOT/'outputs/hij-native-mapping-20261225.json')
args=parser.parse_args()
load=lambda p:json.loads(Path(p).read_text(encoding='utf-8'))
native=load(args.native)['cards'];tc=load(args.traditional);en=load(args.english)
fulltext=lambda s:''.join(unicodedata.normalize('NFKC',s or '').split())
bindings=load(ROOT/'config/native_bilingual_effects.json')['bindings']
by_print=defaultdict(list);by_fp=defaultdict(list)
num=lambda x:str(int(x)) if str(x).isdigit() else str(x)
norm=lambda x:re.sub(r'[^a-z0-9]','',str(x).lower().replace('é','e').replace('’',"'"))
def fingerprint(d):
    parts=d.get('card_key','').split('|')
    if len(parts)!=6:return None
    parts[4]=','.join('0' if x in ('','None','null') else x for x in parts[4].split(','))
    parts[5]=','.join(str(len(energy(a.get('cost',[])))) for a in d.get('attacks',[]))
    return '|'.join(parts)
types=lambda d:tuple(x.upper().replace('DARKNESS','DARK') for x in d.get('types_en',d.get('types',[])))
energy=lambda values:tuple(v.upper().replace('DARKNESS','DARK') for v in values if fulltext(v).lower() not in ('noenergycost','none','free'))
for n in native:by_print[(n['set'].upper(),num(n['number']))].append(n)
def compatible(d,n):
    if d.get('regulation')!=n['mark']:return False
    if d['card_type']!='Pokémon':return n['category']!='POKEMON'
    if n['category']!='POKEMON':return False
    try:
        stages={'基礎':'BASIC','1階進化':'STAGE_1','2階進化':'STAGE_2','Basic':'BASIC','Stage 1':'STAGE_1','Stage 2':'STAGE_2'}
        return stages.get(d.get('stage'))==n.get('stage') and len(d.get('abilities',[]))==len(n['abilities']) and int(d['hp'])==n['hp'] and types(d)==tuple(n['types']) and int(d.get('retreat',0))==len(n['retreat']) and len(d.get('attacks',[]))==len(n['attacks']) and all(
            energy(a.get('cost',[]))==tuple(b['cost']) and
            (int(re.sub(r'[^0-9]','',str(a.get('damage'))) or 0)==b['damage'])
            for a,b in zip(d.get('attacks',[]),n['attacks']))
    except (ValueError,KeyError,TypeError):return False
matched_en=0
for e in en:
    ns=[n for n in by_print[(e['set_name'].upper(),num(e['number']))] if norm(e['name'])==norm(n['name']) and compatible(e,n)]
    if len(ns)==1 and e.get('card_key'):
        by_fp[fingerprint(e)].append((e,ns[0]));matched_en+=1
rows=[];failure=Counter()
for d in tc:
    if d['card_type']=='基本能量卡':continue
    candidates=[n for n in by_print[(d['set_name'].upper(),num(d['number']))] if compatible(d,n)]
    method='exact_asian_print'
    # Exact printing alone is insufficient for cross-language trainers; only Pokemon stats for now.
    if d['card_type']!='Pokémon':candidates=[]
    if not candidates and d.get('card_key'):
        candidates=[n for e,n in by_fp[fingerprint(d)] if compatible(d,n)]
        method='bilingual_structural_key'
    if d['card_type']!='Pokémon':
        binding=next((b for b in bindings if b['traditional_name']==d['name'] and fulltext(b['traditional_text'])==fulltext(d.get('effect'))),None)
        if binding:
            category={'物品卡':'ITEM','支援者卡':'SUPPORTER','競技場卡':'STADIUM','寶可夢道具':'TOOL'}.get(d['card_type'])
            candidates=[n for n in native if not n['implementation']['needsAudit'] and n['name']==binding['native_name'] and n.get('trainerType')==category
                and fulltext(n['text'])==fulltext(binding['native_text'])]
            method='reviewed_full_text_binding'
    candidates=[n for n in candidates if not n['implementation']['needsAudit']]
    signatures={n['implementation']['signature'] for n in candidates}
    unique_names={n['name'] for n in candidates}
    if len(unique_names)==1 and len(signatures)==1:
        n=sorted(candidates,key=lambda n:n['key'])[0]
        state='mapped';key=n['key']
    else:state='unmapped' if not candidates else 'ambiguous';key=None;failure[d['card_type']]+=1
    match=re.search(r'/detail/(\d+)/',d['url']);cid='TW-'+match[1] if match else d['print_key']
    rows.append({'card_id':cid,'name':d['name'],'mark':d['regulation'],'set':d['set_name'],'number':d['number'],
        'key':key,'status':state,'method':method if key else None,'source':d['url'],
        'definition_sha256':hashlib.sha256(json.dumps(d,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
        'verification':'metadata_match_not_complete_rules_certification','definition':d})
def tc_rule_key(d):
    # Alternate art can inherit an exact same-language rules record. Never infer
    # equivalence from a Pokemon name, illustrator, HP, or damage alone.
    fields=('name','regulation','card_type','stage','hp','types_en','types','attacks','abilities','effect',
            'evolve_from','weakness','resistance','retreat','rule','rules','tags')
    data={k:d.get(k) for k in fields}
    return json.dumps(data,ensure_ascii=False,sort_keys=True)
equivalent=defaultdict(list)
for row in rows:
    if row['key']:equivalent[tc_rule_key(row['definition'])].append(row['key'])
for row in rows:
    if row['key']:continue
    keys=equivalent[tc_rule_key(row['definition'])]
    if keys:
        row.update(key=sorted(keys)[0],status='mapped',method='identical_traditional_rules')
report={'schema_version':1,'source':'https://github.com/type-null/PTCG-database',
    'source_commit':'18e0de2feb7a35ebe4296ede0ba6cc768961489b','engine_commit':'4b36f32f56db149dd847e57ff75878731012f83d',
    'complete':False,'printings':rows,'summary':dict(Counter(r['status'] for r in rows))}
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
base=ROOT/'full_engine/data';base.mkdir(parents=True,exist_ok=True)
compact={k:v for k,v in report.items() if k!='printings'}
compact['printings']=[{k:v for k,v in row.items() if k!='definition'} for row in rows]
(base/'traditional_aliases.json').write_text(json.dumps(compact,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
rules={}
for row in rows:
    if row['key'] and row['key'] not in rules:
        d=row['definition'];rules[row['key']]={'name':d['name'],'source':d['url'],'text':d.get('effect',''),
            'attacks':d.get('attacks',[]),'abilities':d.get('abilities',[])}
(base/'traditional_text.json').write_text(json.dumps(rules,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
print('native',len(native),'English Pokemon matches',matched_en,'TW',report['summary'],'missing',dict(failure))
print('Full inventory/rule verification complete:',report['complete'])
