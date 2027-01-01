"""Instantiate closed effect families; card bindings contain values, not code."""
from copy import deepcopy
from functools import lru_cache
import json
from .models import CONFIG_ROOT

@lru_cache(maxsize=1)
def library():
    data=json.loads((CONFIG_ROOT/'config/effect_template_families.json').read_text(encoding='utf8'))
    if data.get('schema_version')!=1:raise ValueError('不支援的通用效果模板版本。')
    return data

def validate_value(value,spec,name):
    kind=spec['type']
    if kind=='integer':valid=type(value) is int and spec.get('minimum',0)<=value<=spec.get('maximum',60)
    elif kind=='boolean':valid=type(value) is bool
    elif kind=='string':valid=isinstance(value,str) and len(value)<=spec.get('max_length',128)
    elif kind=='enum':valid=value in spec['values'] and type(value) is type(spec['values'][0])
    elif kind=='array':
        valid=isinstance(value,list) and len(value)<=spec.get('max_items',60)
        if valid:
            for item in value:validate_value(item,spec['items'],name+'[]')
    elif kind=='object':
        valid=isinstance(value,dict) and not(set(value)-set(spec['properties'])) and not(set(spec.get('required',[]))-set(value))
        if valid:
            for key,item in value.items():validate_value(item,spec['properties'][key],name+'.'+key)
    else:raise ValueError('未註冊的模板參數種類。')
    if not valid:raise ValueError('模板參數不合法：'+name)

def parameters(specs,values):
    if not isinstance(values,dict) or set(values)-set(specs):raise ValueError('含有未定義的模板參數。')
    result={}
    for name,spec in specs.items():
        if name not in values and 'default' not in spec:raise ValueError('缺少模板參數：'+name)
        value=values.get(name,deepcopy(spec.get('default')));validate_value(value,spec,name);result[name]=value
    return result

def substitute(value,params):
    if isinstance(value,list):return [substitute(v,params) for v in value]
    if isinstance(value,dict):
        if '$param' in value:
            if set(value)!={'$param'} or value['$param'] not in params:raise ValueError('模板引用了未定義的參數。')
            return deepcopy(params[value['$param']])
        if '$select' in value:
            choice=value['$select'];selected=params[choice['parameter']]
            if selected not in choice['cases']:raise ValueError('模板參數沒有對應的操作。')
            return substitute(choice['cases'][selected],params)
        if any(k.startswith('$') for k in value):raise ValueError('未註冊的模板指令。')
        return {k:substitute(v,params) for k,v in value.items()}
    return value

def instantiate(binding,definitions=None):
    definitions=definitions or library()
    template=definitions['templates'].get(binding.get('template'))
    if not template:raise ValueError('未註冊的通用效果模板。')
    args=parameters(template['parameters'],binding.get('parameters',{}))
    usage=parameters(definitions['usage_parameters'],binding.get('usage',{}))
    result=substitute(template['program'],args)
    result.update(usage,scope=binding.get('scope','trainer'))
    if result['scope'] not in {'trainer','ability','attack'}:raise ValueError('未知的效果來源。')
    return result

def encode_draw(p):
    """Factor a parsed complete clause into family, parameters and use rules."""
    mode=p['draw']['mode'];args={};usage={k:p[k] for k in ('first_turn','active_only','group') if p.get(k)}
    if mode=='until':family='shared-draw-until';args['hand_size']=p['draw']['count']
    else:
        family='shared-shuffle-draw' if p['hand']=='shuffle' else 'shared-discard-draw' if p['hand']=='discard' or p.get('cost',{}).get('discard_hand') else 'shared-draw'
        args['draw_count']=p['draw']['count']
        if mode!='fixed':args['draw_mode']=mode
        if 'alternative' in p['draw']:args['alternative_count']=p['draw']['alternative']
        if mode=='own_prizes':args.update(condition_threshold=p['draw'].get('threshold',6),condition_comparison=p['draw'].get('comparison','exact'))
        elif mode=='opponent_prizes':args.update(condition_threshold=p['draw'].get('threshold',3),condition_comparison=p['draw'].get('comparison','at_most'))
        if mode=='ancient':args['tag']=p['draw'].get('tag','Ancient')
        if family=='shared-discard-draw':
            args['discard_mode']='all' if p['hand']=='discard' else 'choose'
            if args['discard_mode']=='choose':args['discard_count']=p['cost']['discard_hand']
    return dict(template=family,parameters=args,usage=usage)
