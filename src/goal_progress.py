"""Track distinct physical copies, so recovered used cards are not double-counted."""
from collections import Counter
from copy import deepcopy

KEY='goal_progress'


def ensure(state):
    if not state.training: return None
    if KEY in state.training:return state.training[KEY]
    cards={};available={}
    for cid,q in state.deck.counts.items():
        available[cid]=[f'{cid}#{i}' for i in range(q)]
        cards.update({token:cid for token in available[cid]})
    def take(cid):return available[cid].pop()
    locations={zone:[take(cid) for cid,q in counts.items() for _ in range(q)] for zone,counts in state.zones.items()}
    progress=dict(cards=cards,locations=locations,deck=[take(cid) for cid in state.training['deck_order']],
                  prizes=[take(cid) for cid in state.training['prizes']],used=[],
                  not_prize=[token for zone,tokens in locations.items() if zone!='prize' for token in tokens])
    state.training[KEY]=progress
    return progress


def bucket(progress,zone):
    return progress[zone] if zone in {'deck','prizes'} else progress['locations'][zone]


def move(state,cid,source,destination,count=1,used=False):
    progress=ensure(state)
    if progress is None:return []
    origin=bucket(progress,source);target=bucket(progress,destination)
    selected=[]
    for _ in range(count):
        token=next(token for token in origin if progress['cards'][token]==cid)
        origin.remove(token);target.append(token);selected.append(token)
        if destination!='prizes' and token not in progress.setdefault('not_prize',[]):progress['not_prize'].append(token)
    if used:mark(state,selected)
    if cid in state.known_deck_counts:
        if source=='deck':state.known_deck_counts[cid]-=count
        if destination=='deck':state.known_deck_counts[cid]+=count
    return selected


def mark(state,tokens):
    progress=ensure(state)
    for token in tokens:
        if token not in progress['used']:progress['used'].append(token)


def target_counts(state,targets):
    progress=state.training.get(KEY) if state.training else None
    if not progress:
        return [sum(state.zones['hand'].get(cid,0) for cid in target.ids) for target in targets]
    tokens=set(progress['used'])|set(progress['locations']['hand'])
    return [sum(progress['cards'][token] in target.ids for token in tokens) for target in targets]


def fulfilled(state,targets,mode='AND'):
    values=[count>=target.count for count,target in zip(target_counts(state,targets),targets)]
    return all(values) if mode=='AND' else any(values)


def used_fulfilled(state,targets,mode='AND'):
    progress=state.training.get(KEY) if state.training else None
    used=progress['used'] if progress else []
    values=[sum(progress['cards'][token] in target.ids for token in used)>=target.count for target in targets]
    return all(values) if mode=='AND' else any(values)


def use_alone_finishes(state,cid,targets,mode):
    progress=ensure(state)
    token=next((token for token in progress['locations']['hand'] if progress['cards'][token]==cid),None)
    tokens=set(progress['used'])|({token} if token else set())
    values=[sum(progress['cards'][item] in target.ids for item in tokens)>=target.count for target in targets]
    return all(values) if mode=='AND' else any(values)


def shuffle(state,rng):
    progress=ensure(state)
    pairs=list(zip(state.training['deck_order'],progress['deck']))
    rng.shuffle(pairs)
    state.training['deck_order']=[cid for cid,_ in pairs]
    progress['deck']=[token for _,token in pairs]


def resample(state,new,rng):
    old=state.training.get(KEY) if state.training else state.rule_context.get('public_goal_progress')
    if not old and not state.known_deck_counts:
        ensure(new);return
    progress=deepcopy(old or ensure(new))
    known={token for tokens in progress['locations'].values() for token in tokens}
    unknown=sorted(set(progress['cards'])-known)
    # A copy publicly played earlier this turn cannot be in an unrevealed prize.
    eligible=[token for token in unknown if token not in set(progress.get('not_prize',progress['used']))]
    prizes=[]
    for cid,q in state.known_deck_counts.items():
        required=state.pool()[cid]-q
        candidates=[token for token in eligible if progress['cards'][token]==cid]
        if required>len(candidates):raise ValueError('已知牌庫／卡獎張數與本回合已公開卡牌紀錄矛盾。')
        rng.shuffle(candidates);prizes.extend(candidates[:required])
    rest=[token for token in eligible if progress['cards'][token] not in state.known_deck_counts]
    rng.shuffle(rest)
    remaining=state.unknown_prizes-len(prizes)
    if remaining<0 or remaining>len(rest):raise ValueError('牌庫／卡獎張數設定無法滿足剩餘獎賞配置。')
    prizes.extend(rest[:remaining])
    deck=[token for token in unknown if token not in set(prizes)]
    rng.shuffle(deck)
    progress.update(deck=deck,prizes=prizes)
    new.training[KEY]=progress
    new.training['deck_order']=[progress['cards'][token] for token in deck]
    new.training['prizes']=[progress['cards'][token] for token in prizes]
