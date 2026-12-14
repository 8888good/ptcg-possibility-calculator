"""Paired rollouts compare declared public-information policies, never oracles."""
from math import sqrt
from hashlib import sha256
import json
from .effect_probability import reached,wilson
from .goal_progress import fulfilled,used_fulfilled,target_counts
from .card_access import supporter_slot
from .achievement import successful_route
from .adaptive_presentation import Branches,outcome_condition

ORDERS=(('ability_first','特性優先，再使用支援者'),('supporter_first','支援者優先，再使用特性'))


def stats(order,title):
    return dict(order=order,title=title,successes=0,denominator=0,held_successes=0,used_successes=0,mixed_successes=0,
                slot_successes=0,usable_successes=0,supporter_blockers={},meow_uses=0,limited_trials=0,
                examples=[],_branches=Branches(),_execution_hash=sha256())


def record(report,before,world,trace,cap,targets,mode,require_meow=False):
    gate=not require_meow or world.training.get('abilities_used',{}).get('killer',False)
    success=fulfilled(world,targets,mode) and gate
    held=reached(world,targets,mode) and gate;used=used_fulfilled(world,targets,mode) and gate
    keys=('kind','card_id','slot','destination','cost','gained','drawn','returned_hand_count')
    actual=[{key:step[key] for key in keys if key in step} for step in trace]
    payload=[actual,world.zones['hand'],bool(success),bool(held),bool(used)]
    report['_execution_hash'].update((json.dumps(payload,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8'))
    allowed,reason=supporter_slot(world)
    report['denominator']+=1;report['successes']+=success
    report['held_successes']+=held;report['used_successes']+=used
    report['mixed_successes']+=success and not held and not used
    report['slot_successes']+=held and allowed
    report['usable_successes']+=used or (held and allowed)
    if held and not allowed:report['supporter_blockers'][reason]=report['supporter_blockers'].get(reason,0)+1
    report['limited_trials']+=cap
    report['meow_uses']+=bool(world.training.get('abilities_used',{}).get('killer') and not before.training.get('abilities_used',{}).get('killer'))
    ending_gate,end_reason=outcome_condition(world,targets,mode,None,success,require_meow)
    report['_branches'].add(trace,success,dict(outcome_gate=ending_gate,outcome_reason=end_reason))
    if len(report['examples'])<2:
        example=successful_route(world,targets,trace)
        progress=world.training.get('goal_progress',{})
        for goal,count,target in zip(example['goals'],target_counts(world,targets),targets):
            goal.update(achieved=count,satisfied=count>=goal['required'],
                        used=sum(progress['cards'][token] in target.ids for token in progress.get('used',[])))
        if not trace and not success:example['steps']=[dict(kind='no_action',text='沒有可執行的操作，且目標尚未達成。')]
        example.update(success=success,final_hand=dict(world.zones['hand']),supporter_used=world.training['supporter_used'])
        example['steps']=[{k:v for k,v in step.items() if k!='group'} for step in example['steps']]
        report['examples'].append(example)
    return int(success)


def finish(orders,deltas):
    for report in orders:
        report['execution_fingerprint']=report.pop('_execution_hash').hexdigest()
        n=report['denominator']
        report['branches']=report.pop('_branches').report()
        report['probability']=report['successes']/n if n else None
        report['confidence']=wilson(report['successes'],n) if n else None
        for name,key in [('held_probability','held_successes'),('used_probability','used_successes'),
                         ('mixed_probability','mixed_successes'),
                         ('supporter_slot_probability','slot_successes'),('usable_probability','usable_successes')]:
            report[name]=report[key]/n if n else None
    valid=[report for report in orders if report['denominator'] and report.get('available',True)]
    if not valid:return {},{}
    best=max(valid,key=lambda report:report['probability'])
    reference=None
    if len(orders)>2:
        alternatives=[report for report in valid if report['execution_fingerprint']!=best['execution_fingerprint']]
        reference=max(alternatives or [r for r in valid if r is not best],key=lambda report:report['probability'],default=best)
        first,second=orders.index(best),orders.index(reference)
        deltas=[row[first]-row[second] for row in deltas]
    n=len(deltas);difference=sum(deltas)/n if n else 0.
    variance=max(0.,(sum(d*d for d in deltas)-n*difference*difference)/(n-1)) if n>1 else 0.
    radius=1.95996398454*sqrt(variance/n) if n else 0.
    comparison=dict(difference=difference,confidence=[max(-1.,difference-radius),min(1.,difference+radius)],
                    samples=n,preferred=best['order'],clear_difference=(difference-radius>0 or difference+radius<0),
                    note='相同起始抽樣牌局配對比較；機率是該順序策略的全部試驗成功率，不相加、不逐次挑較成功的一組。')
    if reference is not None:comparison.update(kind='entry_and_order',preferred_title=best['title'],reference_title=reference['title'])
    selected={key:value for key,value in best.items() if key not in {'order','title'}}
    selected.update(orders=orders,recommended_order=best['order'],order_comparison=comparison)
    return selected,comparison
