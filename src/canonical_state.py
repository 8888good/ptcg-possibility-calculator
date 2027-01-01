"""Canonical exchangeable card-count states, with physical goal provenance.

Unknown deck/prize permutations and RNG implementation details are not facts
known to the player. Known ordering, visibility, per-copy use and goal history
are facts and are preserved. Card versions remain separate unless already the
same catalogue ID; no speculative 'other card' representative is introduced.
"""
from collections import Counter,defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from .version import APP_VERSION,RULES_REVISION

def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))

@lru_cache(maxsize=256)
def catalogue(cards):
    return sha256(encode([(c.card_id,c.name,c.kind,c.subtype,c.mark,c.effect_text,c.basic_energy_type,c.ace_spec,c.profile_json) for c in cards]).encode()).hexdigest()

def state_key(particle):
    state=particle.state;trial=particle.trial;t=state.training or {};gp=t.get('goal_progress',{})
    cards=gp.get('cards',{});target_ids={cid for target in trial.targets for cid in target.ids}
    used=set(gp.get('used',[]));not_prize=set(gp.get('not_prize',[]));order=t.get('_path_order',{})
    locations={token:zone for zone,tokens in gp.get('locations',{}).items() for token in tokens}
    locations.update({token:'deck' for token in gp.get('deck',[])})
    locations.update({token:'prizes' for token in gp.get('prizes',[])})
    known={}
    for i,token in enumerate(gp.get('deck',[])[:len(order.get('top',[]))]):known[token]=('top',i)
    bottom=order.get('bottom',[])
    if bottom:
        for i,token in enumerate(gp.get('deck',[])[-len(bottom):]):known[token]=('bottom',i)
    relevant=[e for e in trial.tracker.events if e.card_id in target_ids and e.token]
    stages={key:i for i,key in enumerate(dict.fromkeys((e.turn,e.action_index) for e in relevant))}
    histories=defaultdict(list)
    for e in relevant:
        histories[e.token].append((e.kind,e.turn,stages[(e.turn,e.action_index)],e.source_zone,e.destination_zone,
            e.acquisition_method.value if e.acquisition_method else None,e.source_card_id,
            e.supporter_used,e.supporter_usage_count,e.supporter_usage_limit,
            {k:e.restrictions.get(k) for k in ('is_first_turn','is_going_first','supporter_locked','allow_first_turn_supporter')},e.details))
    membership=defaultdict(list)
    for turn,table in trial.usable.items():
        for index,tokens in table.items():
            for token in tokens:membership[token].append((turn,index))
    carry={token for token,_ in trial.carry};abilities=t.get('abilities_used',{});sources=t.get('ability_source_tokens',{})
    traits={}
    for token,cid in cards.items():
        descriptor=(cid,locations.get(token),token in used,token in not_prize,known.get(token),
            sorted(slot for slot,value in sources.items() if value==token),
            sorted(key.split(':',1)[0] for key,value in abilities.items() if value and key in {'teal:'+token,'syrup:'+token}),
            histories.get(token,[]),sorted(membership.get(token,[])),token in carry)
        traits[token]=sha256(encode(descriptor).encode()).hexdigest()
    def clean(value):
        if isinstance(value,str):
            if value in traits:return '@'+traits[value]
            for prefix in ('teal:','syrup:'):
                if value.startswith(prefix) and value[len(prefix):] in traits:return prefix+'@'+traits[value[len(prefix):]]
            return value
        if isinstance(value,dict):return {clean(k):clean(v) for k,v in value.items()}
        if isinstance(value,(list,tuple)):return [clean(x) for x in value]
        if isinstance(value,set):return sorted(clean(x) for x in value)
        return getattr(value,'value',value)
    def bag(tokens):return sorted(Counter(traits.get(token,token) for token in tokens).items())
    def queues(tokens):
        # Keep provenance order *within* a card ID only when copies differ:
        # the existing executor recovers/plays the first matching physical copy.
        # Ordering unrelated card names or interchangeable copies is irrelevant.
        groups=defaultdict(list)
        for token in tokens:groups[cards.get(token,'')].append(traits.get(token,token))
        return dict(groups)
    ignored={'deck_order','prizes','seed','rng_step','log','mulligans','goal_progress','last_moved_tokens','_path_order'}
    context={k:v for k,v in state.rule_context.items() if k not in {'public_goal_progress','known_deck_top','known_deck_bottom'}}
    snapshots=clean(trial.snapshots)
    for rows in snapshots.values():
        for row in rows:
            if 'per_card_acquisitions' in row:row['per_card_acquisitions'].sort(key=encode)
    payload=dict(version=APP_VERSION,rules_revision=RULES_REVISION,catalogue=catalogue(tuple(state.deck.cards[k] for k in sorted(state.deck.cards))),
        counts=state.deck.counts,zones={z:{k:q for k,q in v.items() if q} for z,v in state.zones.items()},
        unknown_prizes=state.unknown_prizes,known_deck_counts=state.known_deck_counts,battlefield=state.battlefield,
        rules=clean(context),conditions=state.turn_conditions,training=clean({k:v for k,v in t.items() if k not in ignored}),
        known_order=order,public_order={k:state.rule_context.get(k,[]) for k in ('known_deck_top','known_deck_bottom')},
        physical_distribution=bag(cards),deck=bag(gp.get('deck',[])),prizes=bag(gp.get('prizes',[])),
        queues={zone:queues(tokens) for zone,tokens in gp.get('locations',{}).items()},
        goals=[x.to_dict() for x in trial.targets],initial_turn=trial.initial_turn,snapshots=snapshots,
        completed=clean(sorted(trial.tracker._completed)),ended=sorted(trial.tracker._ended_turns),resources=trial.resources,
        limitations=sorted(trial.limitations),extra_progress=clean({k:v for k,v in gp.items() if k not in {'cards','locations','deck','prizes','used','not_prize'}}))
    payload['resource_history']=clean([(e.card_id,e.token,e.source_zone,e.destination_zone,e.turn,e.action_index)
        for e in trial.tracker.events if e.kind=='CardMoved' and (e.destination_zone in {'discard','lost'} or e.source_zone in {'discard','lost'})])
    return sha256(encode(payload).encode()).hexdigest()
