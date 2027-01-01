"""One-time/idempotent factoring of existing bindings into reusable families."""
from pathlib import Path
import sys,json
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.effect_templates import encode_draw

def count(default=0,maximum=60):return dict(type='integer',minimum=0,maximum=maximum,default=default)
def enum(values,default):return dict(type='enum',values=values,default=default)
def ref(name):return {'$param':name}
def build_library():
    usage={'first_turn':dict(type='boolean',default=False),'active_only':dict(type='boolean',default=False),
        'group':dict(type='string',default=''),'requires_knockout_last_turn':dict(type='boolean',default=False)}
    draw_args=dict(draw_count=count(),draw_mode=enum(['fixed','own_prizes','opponent_prizes','ancient'],'fixed'),alternative_count=count(),
        condition_threshold=count(3),condition_comparison=enum(['at_most','exact','at_least'],'at_most'),tag=enum(['Ancient','Future'],'Ancient'))
    draw={"mode":ref('draw_mode'),"count":ref('draw_count'),"alternative":ref('alternative_count'),"threshold":ref('condition_threshold'),"comparison":ref('condition_comparison'),"tag":ref('tag')}
    defs={}
    def add(key,label,args,program):defs[key]=dict(label=label,parameters=args,program=program)
    add('shared-draw','抽 N 張／依條件抽牌',deepcopy(draw_args),dict(hand='keep',draw=deepcopy(draw)))
    add('shared-shuffle-draw','手牌洗回後抽 N 張',deepcopy(draw_args),dict(hand='shuffle',draw=deepcopy(draw)))
    discard_args={**deepcopy(draw_args),'discard_mode':enum(['choose','all'],'choose'),'discard_count':count()}
    add('shared-discard-draw','棄 N 張或其餘全部手牌後抽 M 張',discard_args,dict(
        hand={'$select':{'parameter':'discard_mode','cases':{'choose':'keep','all':'discard'}}},draw=deepcopy(draw),
        cost={'discard_hand':{'$select':{'parameter':'discard_mode','cases':{'choose':ref('discard_count'),'all':0}}}}))
    add('shared-draw-until','抽至手牌 N 張',{'hand_size':count()},dict(hand='keep',draw=dict(mode='until',count=ref('hand_size'))))
    types=['Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal','Dragon','Colorless']
    energies=list('草火水雷超鬥惡鋼');stages=['基礎','1階進化','2階進化']
    filters=dict(type='array',max_items=16,default=[],items=dict(type='object',required=['kind'],properties={
        'kind':dict(type='enum',values=['pokemon','basic_energy']), 'type':dict(type='enum',values=types),
        'energy_type':dict(type='enum',values=energies),'has_rule_box':dict(type='boolean'),'stage':dict(type='enum',values=stages)}))
    select_args=dict(source=enum(['deck','deck_top','discard'],'deck'),max_count=count(1),look_count=count(),filters=filters,
        stages=dict(type='array',max_items=3,default=[],items=dict(type='enum',values=stages)),per_stage_limit=count())
    add('select_cards','從指定區域選最多 N 張符合篩選的卡',select_args,dict(zone=ref('source'),count=ref('max_count'),look_count=ref('look_count'),
        filters=ref('filters'),stages=ref('stages'),per_stage_limit=ref('per_stage_limit')))
    for key,tail,field,label in [('attach_energy_then_draw','draw','count','附指定能量後抽 N 張'),('attach_energy_then_heal','heal','heal_amount','附指定能量後恢復 H HP')]:
        args=dict(energy_type=enum(energies,'草'),destination=enum(['source','own_pokemon'],'source'),attach_count=dict(type='integer',minimum=1,maximum=60,default=1))
        args['draw_count' if tail=='draw' else 'heal_amount']=count(maximum=60 if tail=='draw' else 990)
        add(key,label,args,dict(zone='ability',energy_type=ref('energy_type'),destination=ref('destination'),attach_count=ref('attach_count'),**{field:ref('draw_count' if tail=='draw' else 'heal_amount')}))
    add('discard_tools_before_damage','傷害前丟棄防守寶可夢的道具',{'target':enum(['opponent_active'],'opponent_active')},dict(event='attack',operation='discard_tools',target=ref('target')))
    return dict(schema_version=1,usage_parameters=usage,templates=defs)

def main():
    (ROOT/'config/effect_template_families.json').write_text(json.dumps(build_library(),ensure_ascii=False,indent=2),encoding='utf8')
    path=ROOT/'config/shared_card_effects.json';data=json.loads(path.read_text(encoding='utf8'))
    if data['schema_version']==1:
        templates=data.pop('templates')
        for row in list(data['bindings'].values())+data['native_bindings']:
            if 'template' in row:row.update(encode_draw(templates[row['template']]))
        data.update(schema_version=2,template_library='effect_template_families.json')
        path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    path=ROOT/'config/grass_effect_templates.json';data=json.loads(path.read_text(encoding='utf8'))
    if data.get('schema_version')!=2:
        for name,row in data.items():
            key=row['key'];params={};usage={};scope='ability' if row['zone']=='ability' else 'trainer'
            if key in {'zone_bug','zone_energy','zone_lana','zone_dawn'}:
                family='select_cards';params.update(source=row['zone'],max_count=row.pop('count'))
                if key=='zone_bug':params.update(look_count=7,filters=[{'kind':'pokemon','type':'Grass'},{'kind':'basic_energy','energy_type':'草'}])
                elif key=='zone_energy':params['filters']=[{'kind':'basic_energy'}]
                elif key=='zone_lana':params['filters']=[{'kind':'pokemon','has_rule_box':False},{'kind':'basic_energy'}]
                else:params.update(filters=[{'kind':'pokemon'}],stages=['基礎','1階進化','2階進化'],per_stage_limit=1)
            elif key in {'teal_dance','syrup_supply'}:
                family='attach_energy_then_draw' if key=='teal_dance' else 'attach_energy_then_heal'
                params.update(energy_type='草',destination='source' if key=='teal_dance' else 'own_pokemon')
                params['draw_count' if key=='teal_dance' else 'heal_amount']=row.pop('count') if key=='teal_dance' else 30
                row.pop('count',None)
            else:
                family='shared-draw' if key=='flip_script' else 'shared-shuffle-draw';params['draw_count']=row.pop('count')
                usage['requires_knockout_last_turn']=True
                if key=='flip_script':usage['group']='flip_script'
            row.update(template=family,parameters=params,usage=usage,scope=scope)
        path.write_text(json.dumps(dict(schema_version=2,template_library='effect_template_families.json',bindings=data),ensure_ascii=False,indent=2),encoding='utf8')
    path=ROOT/'config/native_effect_templates.json';data=json.loads(path.read_text(encoding='utf8'))
    if data['schema_version']==1:
        data.pop('templates')
        for row in data['bindings']:row.update(template='discard_tools_before_damage',parameters={'target':'opponent_active'},scope='attack')
        data.update(schema_version=2,template_library='effect_template_families.json')
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    print('Reusable families:',len(build_library()['templates']))

if __name__=='__main__':main()
