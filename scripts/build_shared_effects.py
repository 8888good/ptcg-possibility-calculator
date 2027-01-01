"""Compile whole English/Traditional-Chinese clauses to a shared, closed IR."""
import argparse,hashlib,json,re,sys
from pathlib import Path
from collections import defaultdict,Counter
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.shared_effects import normalized

from src.effect_compiler import compile_text
from src.effect_templates import encode_draw

def main():
    a=argparse.ArgumentParser();a.add_argument('--native',type=Path,default=ROOT/'outputs/hij-native-catalog-20261225.json');a.add_argument('--traditional',type=Path,default=ROOT/'outputs/hij-community-tc.json');args=a.parse_args()
    read=lambda p:json.loads(p.read_text(encoding='utf8'))
    native=read(args.native)['cards'];tc=read(args.traditional);aliases=read(ROOT/'full_engine/data/traditional_aliases.json')['printings']
    by_native={c['key']:c for c in native};by_cid={r['card_id']:r for r in aliases};instances={};native_bindings=[];matches=defaultdict(list)
    def register(p):
        instance=encode_draw(p);key=json.dumps(instance,sort_keys=True);instances[key]=instance;return key
    for c in native:
        if c['implementation']['needsAudit']:continue
        if c['category']=='TRAINER' and c.get('trainerType') in ('ITEM','SUPPORTER'):
            p=compile_text(c['text'])
            if p:
                key=register(p);native_bindings.append(dict(key=c['key'],scope='trainer',**instances[key],expected_text=c['text']));matches[(key,c['trainerType'])].append(c['key'])
        for i,power in enumerate(c['abilities']):
            p=compile_text(power['text'],scope='ability')
            if p and power.get('useWhenInPlay'):
                key=register(p);native_bindings.append(dict(key=c['key'],scope='ability',index=i,**instances[key],expected_text=power['text']))
    native_abilities={(r['key'],r['index']):r for r in native_bindings if r['scope']=='ability'};bindings={}
    for d in tc:
        cid='TW-'+d['url'].rstrip('/').split('/')[-1];subtype=d['card_type'];row=by_cid.get(cid);card=by_native.get(row.get('key')) if row and row.get('key') else None
        text=d.get('effect','') if subtype!='Pokémon' else '\n'.join(a.get('effect') or '' for a in d.get('abilities',[])+d.get('attacks',[]) if a.get('effect'))
        kind='trainer' if subtype!='Pokémon' else 'basic_pokemon' if d.get('stage')=='基礎' else 'pokemon'
        entry=dict(name=d['name'],mark=d['regulation'],kind=kind,subtype=subtype if kind=='trainer' else '',text_sha256=hashlib.sha256(normalized(text).encode()).hexdigest(),source=d['url'])
        if card:
            previous=d.get('evolve_from') or ''
            if isinstance(previous,list):previous=previous[0] if previous else ''
            entry['tags']=card['tags'];entry['profile']=dict(name=d['name'],source=d['url'],type=(d.get('types_en') or d.get('types') or [''])[0],stage=d.get('stage'),
                evolves_from=previous,has_rule_box=any(t in card['tags'] for t in ('ex','Mega ex','EX','V','VSTAR','VMAX','GX','Radiant')))
        if subtype in ('物品卡','支援者卡'):
            p=compile_text(text,'tc');key=register(p) if p else None
            refs=matches.get((key,{'物品卡':'ITEM','支援者卡':'SUPPORTER'}[subtype]),[])
            if refs:entry.update(scope='trainer',**instances[key],native_references=refs)
        elif card:
            for i,ability in enumerate(d.get('abilities',[])):
                r=native_abilities.get((card['key'],i))
                if r:
                    # The whole printing has already passed the strict bilingual
                    # metadata binding. Keep native action names separate from labels.
                    entry.update(scope='ability',**{k:r[k] for k in ('template','parameters','usage')},ability_name=ability['name'].strip(),native_references=[card['key']]);break
        if 'scope' in entry or 'tags' in entry:bindings[cid]=entry
    data=dict(schema_version=2,template_library='effect_template_families.json',native_bindings=native_bindings,bindings=bindings,
        provenance={'rules_commit':'4b36f32f56db149dd847e57ff75878731012f83d','metadata_commit':'18e0de2feb7a35ebe4296ede0ba6cc768961489b'})
    (ROOT/'config/shared_card_effects.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    print('Shared templates:',len({v['template'] for v in instances.values()}),'native effect bindings:',len(native_bindings),'Traditional effect bindings:',dict(Counter(r.get('scope','profile') for r in bindings.values())))

if __name__=='__main__':main()
