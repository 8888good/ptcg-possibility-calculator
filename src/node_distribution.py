"""Independent weighted compression; never a tree-wide state allowance."""
from collections import Counter
from dataclasses import replace
from fractions import Fraction

def bounded(particles,limit,rng,key):
    groups={};input_count=0
    for particle in particles:
        input_count+=1
        if particle.weight<=0:continue
        identity=key(particle)
        if identity in groups:
            old=groups[identity];groups[identity]=replace(old,weight=old.weight+particle.weight)
        else:groups[identity]=particle
    rows=list(groups.values());mass=sum((p.weight for p in rows),Fraction())
    if not mass:raise ValueError('目前條件沒有合法的可能卡況。')
    rows=[replace(p,weight=p.weight/mass) for p in rows]
    info=dict(input_count=input_count,normalized_count=len(rows),merged_count=len(rows),retained_count=len(rows),resampled=False,discarded_mass=0.,compression_ratio=1-len(rows)/input_count if input_count else 0.)
    if len(rows)>limit:
        selected=Counter(rng.choices(range(len(rows)),[float(p.weight) for p in rows],k=limit))
        omitted=sum((p.weight for i,p in enumerate(rows) if i not in selected),Fraction())
        rows=[replace(rows[i],weight=Fraction(n,limit)) for i,n in selected.items()]
        info.update(retained_count=len(rows),resampled=True,discarded_mass=float(omitted))
    return rows,info
