"""Verified own-zone templates. No opponent actions or attack execution."""
from collections import Counter
from functools import lru_cache
import json
from .models import CONFIG_ROOT

SPECS=json.loads((CONFIG_ROOT/'config/grass_effect_templates.json').read_text(encoding='utf-8'))
MULTI={'zone_bug','zone_dawn','zone_energy','zone_lana'}


@lru_cache(maxsize=8192)
def spec(card):
    definition=SPECS.get(card.name)
    if definition and ''.join(card.effect_text.split())==''.join(definition['text'].split()):
        ability=definition['zone']=='ability'
        if ability==(card.kind in {'pokemon','basic_pokemon'}):return definition
    return None


def eligible(state,key,counts):
    from .advanced_effects import profile
    result={}
    for cid,q in counts.items():
        if not q:continue
        c=state.deck.cards[cid];p=profile(c)
        grass_energy=c.kind=='basic_energy' and c.basic_energy_type=='草'
        if key=='zone_bug':ok=grass_energy or(c.kind in {'pokemon','basic_pokemon'} and p and p['type']=='Grass')
        elif key=='zone_dawn':ok=c.kind in {'pokemon','basic_pokemon'} and p and p['stage'] in {'基礎','1階進化','2階進化'}
        elif key=='zone_energy':ok=c.kind=='basic_energy'
        else:ok=c.kind=='basic_energy' or(c.kind in {'pokemon','basic_pokemon'} and p and p.get('has_rule_box') is False)
        if ok:result[cid]=q
    return result


def choices(state,key=None):
    pending=state.training.get('pending_search',{})
    key=key or pending.get('key')
    if key=='zone_bug':counts=pending['visible_top']
    elif key in {'zone_energy','zone_lana'}:counts=state.zones['discard']
    else:counts=Counter(state.training['deck_order'])
    return eligible(state,key,counts)


def begin(state,cid):
    from . import training as core
    from .goal_progress import ensure,move
    from .advanced_effects import validate_search_catalogue,profile
    core.require_training(state);s=spec(state.deck.cards[cid]);t=state.training
    if not s or s['zone']=='ability':raise ValueError('此卡沒有已核對的區域模板。')
    if not t['turn'] or state.zones['hand'].get(cid,0)<1:raise ValueError('請在自己回合使用手牌中的卡。')
    if s['supporter'] and (t['supporter_used'] or (t['turn']==1 and t['first_player'])):raise ValueError('本回合不能使用此支援者。')
    key=s['key']
    if key=='zone_lana':validate_search_catalogue(state,'pokepad')
    if key=='zone_dawn' and any(c.kind in {'pokemon','basic_pokemon'} and not profile(c) for c in state.deck.cards.values()):raise ValueError('尚缺進化階段資料。')
    if key=='zone_stamp' and not t.get('own_knocked_out_last_turn',False):raise ValueError('上個對手回合須有己方寶可夢昏厥。')
    if s['zone']=='discard' and not eligible(state,key,state.zones['discard']):raise ValueError('棄牌區沒有可回收的卡。')
    if s['zone'] in {'deck','deck_top'} and not state.deck_size():raise ValueError('牌庫沒有卡。')
    if key=='zone_stamp' and not(state.deck_size() or sum(state.zones['hand'].values())>1):raise ValueError('沒有可洗回或可抽取的牌。')
    new=state.clone();progress=ensure(new);new.training.pop('bench_trigger',None)
    move(new,cid,'hand','discard',used=True);new.zones['hand'][cid]-=1;new.zones['discard'][cid]=new.zones['discard'].get(cid,0)+1
    if s['supporter']:new.training['supporter_used']=True
    if key=='zone_stamp':
        for held,q in list(new.zones['hand'].items()):
            move(new,held,'hand','deck',q);new.training['deck_order'].extend([held]*q)
        new.zones['hand']={};core.shuffle_deck(new);drawn=core.draw_into_hand(new,5)
        core.log(new,f'使用不公印章：自己的手牌洗回後抽{len(drawn)}張；未模擬對手手牌。')
    else:
        pending=dict(key=key,name=state.deck.cards[cid].name,count=s['count'],zone=s['zone'])
        if key=='zone_bug':
            from .path_randomness import prepare
            prepare(new,7,'peek')
            pending['visible_top']=dict(Counter(new.training['deck_order'][:7]))
            seen=progress['deck'][:7]
            progress['not_prize']=list(set(progress.get('not_prize',[]))|set(seen))
        new.training['pending_search']=pending
        core.log(new,'已使用'+pending['name']+'，請選擇最多'+str(s['count'])+'張卡。')
    new.validate();return new


def finish(state,selected=None):
    from . import training as core
    from .goal_progress import move
    from .advanced_effects import profile
    core.require_training(state,allow_pending=True)
    pending=state.training.get('pending_search',{});key=pending.get('key')
    if key not in MULTI:raise ValueError('沒有待處理的多張選擇。')
    picks=Counter(selected or []);available=choices(state)
    if sum(picks.values())>pending['count'] or any(q>available.get(cid,0) or q<1 for cid,q in picks.items()):raise ValueError('選擇數量或種類不符。')
    if key=='zone_dawn':
        stages=Counter(profile(state.deck.cards[cid])['stage'] for cid in picks.elements())
        if any(q>1 for q in stages.values()):raise ValueError('基礎、1階、2階各最多1張。')
    new=state.clone();source='discard' if pending['zone']=='discard' else 'deck'
    for cid,q in picks.items():
        move(new,cid,source,'hand',q);new.zones['hand'][cid]=new.zones['hand'].get(cid,0)+q
        if source=='discard':new.zones['discard'][cid]-=q
        else:
            for _ in range(q):new.training['deck_order'].remove(cid)
    new.training.pop('pending_search')
    if source=='deck':
        if key!='zone_bug':
            from .deck_knowledge import observe_deck
            observe_deck(new)
        core.shuffle_deck(new)
    core.log(new,'完成'+pending['name']+'：取得'+str(sum(picks.values()))+'張。')
    new.validate();return new


def source_token(state,slot):
    from .goal_progress import ensure
    from .advanced_effects import top_pokemon
    progress=ensure(state);cid=top_pokemon(state,slot)
    table=state.training.setdefault('ability_source_tokens',{})
    for position,token in list(table.items()):
        if position=='stadium' or progress['cards'].get(token)!=top_pokemon(state,position) or token not in progress['locations']['board']:table.pop(position)
    if slot in table and progress['cards'].get(table[slot])==cid and table[slot] in progress['locations']['board']:return table[slot]
    used=set(table.values())
    token=next(token for token in progress['locations']['board'] if progress['cards'][token]==cid and token not in used)
    table[slot]=token;return token


def ability_status(state,slot,energy=None):
    from .advanced_effects import top_pokemon
    cid=top_pokemon(state,slot);s=spec(state.deck.cards[cid]) if cid else None;t=state.training or {}
    if not s or s['zone']!='ability':return '此位置沒有區域特性。'
    if not t.get('turn') or t.get('game_over'):return '請先開始自己的回合。'
    if t.get('pending_search'):return '請先完成檢索。'
    if s['key']=='flip_script' and not state.deck_size():return '牌庫沒有卡可抽。'
    if s['key']=='flip_script':
        if not t.get('own_knocked_out_last_turn',False):return '上個對手回合沒有記錄己方寶可夢昏厥。'
        return '本回合已使用扭轉乾坤。' if t.get('abilities_used',{}).get('flip_script') else ''
    probe=state.clone();token=source_token(probe,slot)
    usage=('teal:' if s['key']=='teal_dance' else 'syrup:')+token
    if t.get('abilities_used',{}).get(usage):return '這隻寶可夢本回合已使用此特性。'
    available=[cid for cid,q in state.zones['hand'].items() if q and state.deck.cards[cid].kind=='basic_energy' and state.deck.cards[cid].basic_energy_type=='草']
    if not available or (energy is not None and energy not in available):return '手牌須有基本草能量。'
    return ''


def use_zone_ability(state,slot,energy=None,destination=None):
    from . import training as core
    from .goal_progress import move
    from .advanced_effects import top_pokemon
    core.require_training(state);reason=ability_status(state,slot,energy)
    if reason:raise ValueError(reason)
    new=state.clone();s=spec(state.deck.cards[top_pokemon(state,slot)])
    new.training.pop('bench_trigger',None)
    if s['key'] in {'teal_dance','syrup_supply'}:
        destination=slot if s['key']=='teal_dance' else (destination or slot)
        if destination not in new.battlefield or destination=='stadium' or not top_pokemon(new,destination):raise ValueError('請選擇己方有寶可夢的位置。')
        if energy is None:energy=next(cid for cid,q in state.zones['hand'].items() if q and state.deck.cards[cid].kind=='basic_energy' and state.deck.cards[cid].basic_energy_type=='草')
        token=source_token(new,slot);move(new,energy,'hand','board',used=True)
        new.zones['hand'][energy]-=1;new.zones['board'][energy]=new.zones['board'].get(energy,0)+1
        new.battlefield[destination][energy]=new.battlefield[destination].get(energy,0)+1
        new.training.setdefault('abilities_used',{})[('teal:' if s['key']=='teal_dance' else 'syrup:')+token]=True
    else:new.training.setdefault('abilities_used',{})['flip_script']=True
    drawn=core.draw_into_hand(new,s['count']);core.log(new,'使用'+{'teal_dance':'碧草之舞','flip_script':'扭轉乾坤','syrup_supply':'蜜集大蛇ex特性（僅處理附能，未處理HP）'}[s['key']]+'：抽'+str(len(drawn))+'張。')
    new.validate();return new


def resolve_for_policy(state,cid,policy):
    s=spec(state.deck.cards[cid]);new=begin(state,cid)
    if s['key'] in MULTI:
        pool=choices(new);selected=[];stages=set()
        from .advanced_effects import profile
        for index in range(s['count']):
            ids=[k for k,q in pool.items() if q and (s['key']!='zone_dawn' or profile(new.deck.cards[k])['stage'] not in stages)]
            # Evaluate each next pick with earlier picks already in hand. These
            # are clones: only the final finish commits cards and shuffle RNG.
            view=finish(new,selected) if selected else new
            target=direct_completion_pick(view,policy,pool,ids,s['count']-index,s['key'],stages)
            if target is None:target=policy.best(view,ids)
            if target is None or policy.value(view,target)<=0:break
            selected.append(target);pool[target]-=1
            if s['key']=='zone_dawn':stages.add(profile(new.deck.cards[target])['stage'])
        new=finish(new,selected)
    return new


def direct_completion_pick(state,policy,pool,ids,capacity,key,stages):
    """Prefer finishing all goals now over searching for another setup piece.

    Uses only the already revealed selection pool. Stage quotas and earlier
    selections are included; overlapping target groups are checked at the end.
    """
    from .goal_progress import target_counts
    from .advanced_effects import profile
    if policy.mode!='AND':return None
    counts=(target_counts(state,policy.targets) if policy.goal_mode=='held_or_used' else
            [sum(state.zones['hand'].get(k,0) for k in goal.ids) for goal in policy.targets])
    remaining=Counter({k:pool[k] for k in ids});picks=[];used_stages=set(stages)
    for goal,count in zip(policy.targets,counts):
        deficit=max(0,goal.count-count-sum(k in goal.ids for k in picks))
        for _ in range(deficit):
            candidates=[k for k in goal.ids if remaining[k]>0 and
                        (key!='zone_dawn' or profile(state.deck.cards[k])['stage'] not in used_stages)]
            if not candidates or len(picks)>=capacity:
                return None
            chosen=max(sorted(candidates),key=lambda k:policy.missing_value(state,k))
            picks.append(chosen);remaining[chosen]-=1
            if key=='zone_dawn':used_stages.add(profile(state.deck.cards[chosen])['stage'])
    success=[count+sum(k in goal.ids for k in picks)>=goal.count for goal,count in zip(policy.targets,counts)]
    return picks[0] if picks and all(success) else None
