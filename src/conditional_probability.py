"""Exact disjoint multivariate draws; unspecified identities stay random."""
from collections import Counter
from fractions import Fraction
from math import comb

def allocations(counts,n,limit=None):
    """Enumerate count vectors without replacement, with an explicit size cap."""
    ids=sorted(k for k,q in counts.items() if q);emitted=0
    def visit(i,left,row):
        nonlocal emitted
        if i==len(ids):
            if not left:
                emitted+=1
                if limit and emitted>limit:raise OverflowError('分支數超過精確列舉上限。')
                yield {k:q for k,q in row.items() if q}
            return
        cid=ids[i];later=sum(counts[k] for k in ids[i+1:])
        for q in range(max(0,left-later),min(left,counts[cid])+1):
            row[cid]=q;yield from visit(i+1,left-q,row)
        row.pop(cid,None)
    if type(n) is not int or n<0 or n>sum(counts.values()):return
    yield from visit(0,n,{})

def draw_probability(counts,n,specified):
    if type(n) is not int or n<0 or n>sum(counts.values()):return Fraction(0)
    if any(type(q) is not int or q<0 or q>counts.get(k,0) for k,q in specified.items()):return Fraction(0)
    left=n-sum(specified.values());remaining=sum(q for k,q in counts.items() if k not in specified)
    if left<0 or left>remaining:return Fraction(0)
    numerator=comb(remaining,left)
    for k,q in specified.items():numerator*=comb(counts.get(k,0),q)
    return Fraction(numerator,comb(sum(counts.values()),n))

def conditional_draws(counts,n,specified,limit=512):
    """Exact posterior complete draws. Raises rather than truncating mass."""
    mass=draw_probability(counts,n,specified)
    if not mass:return []
    others={k:q for k,q in counts.items() if k not in specified}
    rows=[]
    for remainder in allocations(others,n-sum(specified.values()),limit):
        full={k:q for k,q in specified.items() if q};full.update(remainder)
        exact={k:full.get(k,0) for k in counts}
        rows.append((full,draw_probability(counts,n,exact)/mass))
    return rows

def known_draw(counts,n,specified,top=(),bottom=()):
    """Uniform middle with actual known ordered prefixes/suffixes."""
    n=min(n,sum(counts.values()));pool=Counter(counts)
    if len(top)+len(bottom)>sum(pool.values()):return Fraction(0),{},0
    for cid in list(top)+list(bottom):
        pool[cid]-=1
        if pool[cid]<0:return Fraction(0),{},0
    fixed=Counter(top[:n]);remaining=max(0,n-len(top))
    middle=sum(pool.values());fixed.update(bottom[:max(0,remaining-middle)])
    random_n=min(remaining,middle)
    wanted={k:q-fixed[k] for k,q in specified.items()}
    return draw_probability(pool,random_n,wanted),fixed,random_n
