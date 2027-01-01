"""Produce a coverage inventory without equating loaded code with full support."""
from pathlib import Path
from collections import Counter
import csv,json
ROOT=Path(__file__).resolve().parent

def main():
    read=lambda p:json.loads((ROOT/p).read_text(encoding='utf-8'))
    catalog=read('outputs/hij-native-catalog-20261225.json')
    aliases=read('full_engine/data/traditional_aliases.json')
    corrections=read('full_engine/data/metadata_overrides.json')
    shared=read('config/shared_card_effects.json')
    families=read('config/effect_template_families.json')
    cards=catalog['cards'];pending=[c for c in cards if c['implementation']['needsAudit']]
    report={
        'complete':False,'official_inventory_verified':False,'per_card_rules_certification_complete':False,
        'rules_id':catalog['rulesId'],'loaded_native_definitions':len(cards),
        'definitions_passing_load_checks':len(cards)-len(pending),
        'by_mark':dict(Counter(c['mark'] or 'basic_energy' for c in cards)),
        'canonical_basic_energies':sum(c.get('energyType')=='BASIC' for c in cards),
        'traditional_nonbasic_snapshot_printings':len(aliases['printings']),
        'traditional_printings_with_bindings':sum(bool(r['key']) for r in aliases['printings']),
        'traditional_printings_without_bindings':sum(not r['key'] for r in aliases['printings']),
        'bilingual_metadata_corrections':len(corrections['corrections']),
        'requires_review':[{'key':c['key'],'name':c['name'],'mark':c['mark'],'details':c['implementation']} for c in pending],
        'discovery_issues':catalog.get('discoveryIssues',[]),'duplicate_definitions':catalog['duplicates'],
        'full_duel_probability_integration':'partial_shared_effects',
        'shared_effect_integration':{'templates':len({r['template'] for r in shared['native_bindings']}),'available_template_families':len(families['templates']),
            'parameterized':True,'native_effect_bindings':len(shared['native_bindings']),
            'traditional_effect_printings':sum('scope' in row for row in shared['bindings'].values()),
            'traditional_profile_printings':sum('profile' in row for row in shared['bindings'].values()),
            'operations':['draw','discard_hand_then_draw','shuffle_hand_then_draw','conditional_prize_draw','ancient_count_draw','ability_draw','discard_cost_ability_draw'],
            'consumers':['offline_duel','legacy_probability','strategy_search','interactive_path'],
            'full_duel_probability_supported':False},
        'legacy_probability_note':'共用模板中已綁定的抽牌／手牌處理特性會實際納入原機率、兩種策略搜尋及互動路徑；其他新對戰效果仍未全面整合。',
        'official_source_note':'官方來源曾回傳 HTTP 403，已停止擷取；社群快照不等於已核對完整官方 H/I/J 清單。',
        'sources':{'rules_engine':{'repository':'https://github.com/twinleafgg/twinleafgg','commit':'4b36f32f56db149dd847e57ff75878731012f83d'},
            'card_metadata':{'repository':aliases['source'],'commit':aliases['source_commit']}}
    }
    (ROOT/'full_engine/data/coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    fields=['card_id','name','mark','set','number','status','source']
    with (ROOT/'outputs/hij-unmapped-printings.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.DictWriter(handle,fields,extrasaction='ignore');writer.writeheader()
        writer.writerows(r for r in aliases['printings'] if not r['key'])
    print(json.dumps({k:v for k,v in report.items() if k in ('complete','loaded_native_definitions','definitions_passing_load_checks',
        'traditional_printings_with_bindings','traditional_printings_without_bindings','bilingual_metadata_corrections','full_duel_probability_integration')},ensure_ascii=False))

if __name__=='__main__':main()
