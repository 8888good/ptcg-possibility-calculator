"""UI-independent interaction plans over legal concrete rule-engine actions.

Every stage narrows legal actions using public information. Hidden inspections
remain deferred to the normal executor after all public costs are selected.
"""
from collections import Counter
from .training import effect_key

def group_actions(actions):
    groups={};result=[]
    for action in actions:groups.setdefault((action[0],action[1]),[]).append(action)
    for (kind,cid),choices in groups.items():
        has_cost=any(isinstance(a[2],dict) and ('discard' in a[2] or 'attachment_cost' in a[2] or a[2].get('energy')) for a in choices)
        if has_cost or len(choices)>1:
            result.append((kind,cid,{'_staged':True}))
        else:result.extend(choices)
    return result

def next_stage(actions,completed=()):
    # Choosing the physical ability source precedes its energy cost; all other
    # effect targets follow public costs. No deck inspection occurs here.
    slots={a[2].get('slot') for a in actions if isinstance(a[2],dict) and a[0]=='use_ability'}
    if len(slots)>1 and 'slot' not in completed:return dict(kind='target',field='slot',title='選擇發動特性的寶可夢位置',actions=actions,completed=list(completed))
    if 'discard' not in completed and any(isinstance(a[2],dict) and 'discard' in a[2] for a in actions):
        return dict(kind='cost',field='discard',required=sum(actions[0][2]['discard'].values()),title='選擇棄牌代價',actions=actions)
    if 'attachment_cost' not in completed and any(isinstance(a[2],dict) and 'attachment_cost' in a[2] for a in actions):
        return dict(kind='cost',field='attachment_cost',required=sum(actions[0][2]['attachment_cost'].values()),title='選擇要附加的能量',actions=actions)
    energies={a[2].get('energy') for a in actions if isinstance(a[2],dict) and a[2].get('energy')}
    if energies and 'energy' not in completed:return dict(kind='cost',field='energy',required=1,title='選擇特性所需的能量',actions=actions)
    return dict(kind='target',field='action',title='選擇效果目標／放置位置',actions=actions)

def cost_options(stage,state):
    if stage['field']=='attachment_cost':
        ids={k for a in stage['actions'] for k in a[2]['attachment_cost']}
        return {k:state.zones['hand'].get(k,0) for k in ids if state.zones['hand'].get(k,0)}
    if stage['field']=='discard':
        counts=Counter(state.zones['hand'])
        if stage['actions'][0][0]=='use_card':counts[stage['actions'][0][1]]-=1
        return {k:q for k,q in counts.items() if q>0}
    energies={a[2]['energy'] for a in stage['actions']}
    return {k:state.zones['hand'].get(k,0) for k in energies if state.zones['hand'].get(k,0)}

def choose_cost(stage,counts):
    if any(type(q) is not int or q<0 for q in counts.values()) or sum(counts.values())!=stage['required']:
        raise ValueError(f"代價必須恰好選擇{stage['required']}張。")
    wanted={k:q for k,q in counts.items() if q}
    if stage['field'] in {'discard','attachment_cost'}:return [a for a in stage['actions'] if a[2][stage['field']]==wanted]
    return [a for a in stage['actions'] if wanted=={a[2]['energy']:1}]
