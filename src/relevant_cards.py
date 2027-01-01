"""Context-sensitive backwards dependencies from verified effect metadata.

This controls presentation only. The rule engine still sees every card, including
all anonymous draw results, costs and combinations.
"""
import re
from .advanced_effects import ability_key,profile,field_slots,top_pokemon
from .training import effect_key
from .effect_probability import Policy
from .zone_effects import spec,eligible
from .goal_effects import new_effect_key
from .rule_engine import RuleEngine

class RelevantCardAnalyzer:
    def analyze(self,state,targets,mode='AND'):
        cards=state.deck.cards;t=state.training or {};future=any(x.horizon.value in {'next_turn_end','cumulative'} for x in targets)
        roles={cid:{'關鍵卡'} for target in targets for cid in target.ids}
        field={top_pokemon(state,s) for s in field_slots(state)};field.discard(None)
        free=any(not top_pokemon(state,s) for s in state.battlefield if s.startswith('bench'))
        used=t.get('abilities_used',{});supporter=RuleEngine.supporter_status(state)[0] is True
        pool=state.pool()
        recovery=any((effect_key(c)=='stretcher' or (spec(c) and spec(c)['zone']=='discard')) and pool.get(cid,0)+state.zones['hand'].get(cid,0) for cid,c in cards.items())
        available=lambda cid:pool.get(cid,0)+state.zones['hand'].get(cid,0)+state.zones['board'].get(cid,0)+(state.zones['discard'].get(cid,0) if recovery else 0)>0
        reserve_supporter=mode=='AND' and not future and state.supporter_usage_limit-state.supporter_usage_count<=1 and any(
            x.goal.value in {'legally_usable','successfully_played','resolve_effect'} and any(cards[k].subtype=='支援者卡' for k in x.ids) for x in targets)
        energy_types=set();companions=set();policy=Policy(state,targets,'AND')
        field_names={cards[k].name for k in field}
        hand_names={cards[k].name for k,q in state.zones['hand'].items() if q}
        locked=t.get('ability_locked',False)
        for cid,c in cards.items():
            key=effect_key(c);ability=ability_key(c);s=spec(c)
            if not available(cid):continue
            can_support=future or (RuleEngine.supporter_status(state,c)[0] is True and not reserve_supporter)
            draw=key in {'lillie','auto_draw','auto_shuffle_draw','zone_stamp'}
            if draw and ((c.subtype=='支援者卡' and can_support) or (c.subtype!='支援者卡' and not t.get('item_locked',False))):
                if key!='zone_stamp' or t.get('own_knocked_out_last_turn'):roles.setdefault(cid,set()).add('可用抽牌來源')
            if locked or not ability:continue
            active=(cid in field) or (free and not t.get('pokemon_entry_locked',False))
            if not active:continue
            if ability=='shared_draw':
                from .shared_effects import ability_status
                if future or (c.kind=='basic_pokemon' and free) or any(top_pokemon(state,slot)==cid and ability_status(state,slot)[0] is True for slot in field_slots(state)):
                    roles.setdefault(cid,set()).add('共用模板的抽牌特性來源')
            if ability=='moon_cycle' and (future or not used.get('moon_cycle')):
                required=set(re.findall('場上有「([^」]+)」',c.effect_text))
                if not any(x.kind=='basic_energy' and x.basic_energy_type=='鬥' and available(k) for k,x in cards.items()):continue
                if not future and required-field_names and not free:continue
                if any(not any(x.name==name and available(k) for k,x in cards.items()) for name in required-field_names):continue
                if cid not in field and not any(ability_key(cards[k])=='moon_cycle' for k in field):roles.setdefault(cid,set()).add('抽牌特性來源')
                energy_types.add('鬥')
                companions.update(required-hand_names)
            elif ability=='teal_dance':
                # Each physical copy has its own use limit. A new copy can help
                # only if it can enter; an existing copy may need fresh energy.
                from .zone_effects import source_token
                slots=[slot for slot in field_slots(state) if top_pokemon(state,slot)==cid]
                unused=any(not used.get('teal:'+source_token(state.clone(),slot)) for slot in slots)
                if future or unused or (free and pool.get(cid,0)+state.zones['hand'].get(cid,0)):
                    if free and cid not in field:roles.setdefault(cid,set()).add('附能後抽牌的特性來源')
                    elif free and pool.get(cid,0):roles.setdefault(cid,set()).add('另一隻可用的抽牌來源')
                    energy_types.add('草')
            elif ability=='flip_script' and t.get('own_knocked_out_last_turn') and not used.get('flip_script'):
                if cid not in field and not any(ability_key(cards[k])=='flip_script' for k in field):roles.setdefault(cid,set()).add('符合昏厥條件的抽牌來源')
            elif ability=='meow_catch' and (future or not used.get('killer')) and free:
                reachable=policy.allowed.get(ability,set())
                if reachable & roles.keys():roles.setdefault(cid,set()).add('進場時檢索支援者')
            elif ability=='syrup_supply' and any(x.goal.value=='attach' and any(cards[k].kind=='basic_energy' and cards[k].basic_energy_type=='草' for k in x.ids) for x in targets):
                roles.setdefault(cid,set()).add('目標附能的特性來源');energy_types.add('草')
        field_names={cards[k].name for k in field}
        for cid,c in cards.items():
            if not available(cid):continue
            if c.kind=='basic_energy' and c.basic_energy_type in energy_types:roles.setdefault(cid,set()).add('可用特性的能量代價')
            if c.name in companions-field_names:roles.setdefault(cid,set()).add('尚缺的特性發動條件')
        # Only field/evolution/ability goals need evolution setup. Acquiring an
        # evolution card alone does not require its parent on the field.
        field_goals={'direct_to_field','evolve','successfully_played','activate_ability','resolve_effect','attach'}
        needs_field={cid for x in targets if x.goal.value in field_goals for cid in x.ids}
        changed=True
        while changed:
            changed=False
            parent_names={profile(cards[cid]).get('evolves_from') for cid in needs_field if profile(cards[cid])}
            for cid,c in cards.items():
                if not available(cid):continue
                if c.name in parent_names and c.name not in field_names and cid not in roles:
                    roles[cid]={'進化前置'};needs_field.add(cid);changed=True
                if c.subtype=='支援者卡' and not(future or (supporter and not reserve_supporter)):continue
                key=effect_key(c) or ability_key(c);s=spec(c);reachable=policy.allowed.get(key,set())
                if key=='meow_catch' and (not free or (used.get('killer') and not future)):continue
                if s and s['zone'] in {'deck','deck_top','discard'}:
                    counts=state.zones['discard'] if s['zone']=='discard' else {k:1 for k in cards}
                    reachable=set(eligible(state,s['key'],counts))
                if new_effect_key(c)=='nest_ball':
                    reachable={k for k in roles if cards[k].kind=='basic_pokemon' and (k in needs_field or any('特性' in role for role in roles[k])) and ability_key(cards[k])!='meow_catch'} if free else set()
                if new_effect_key(c)=='rare_candy' and parent_names:reachable=needs_field
                if reachable & roles.keys() and cid not in roles:
                    roles[cid]={'檢索／回收關鍵卡或後續資源'};changed=True
        # Search sources can matter even when they cannot directly fetch a
        # target. The solver generates all legal choices; this is display only.
        for cid,c in cards.items():
            if not available(cid):continue
            key=effect_key(c) or new_effect_key(c);s=spec(c)
            if key in {'ultra_ball','pokepad','gong','nest_ball'} or (s and s.get('zone') in {'deck','deck_top'}):
                roles.setdefault(cid,set()).add('可檢索或改變牌庫組成；牌庫壓縮候選')
        return {cid:sorted(values) for cid,values in roles.items()}
