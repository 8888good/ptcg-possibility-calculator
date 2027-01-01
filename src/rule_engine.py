"""Public, type-aware legality with explicit unsupported/illegal distinction.

None means a required rule/effect is not implemented; False means a supported
operation is currently illegal. Hidden deck contents are inspected only after
the search card/ability has been used and its costs paid.
"""
from collections import Counter
from itertools import combinations_with_replacement
from .models import BOARD_SLOTS
from .advanced_effects import profile,top_pokemon,field_slots,ability_key,blocked,play_hand_to_slot,use_ability,validate_search_catalogue
from .training import effect_key,apply_effect,eligible_targets,finish_ultra_search
from .goal_effects import new_effect_key,verified_tool,forest_override,candy_pairs,begin_nest_search,finish_direct_search,use_candy,attach_tool,normalize,FOREST_TEXT


def value(goal):return getattr(goal,'value',goal)


ABILITY_NAMES={'teal_dance':'碧草之舞','flip_script':'扭轉乾坤','syrup_supply':'熟成充能',
               'moon_cycle':'月光循環','meow_catch':'殺手鐧捕捉','overgrowth':'繁茂'}


def ability_matches(key,requested):
    return not requested or (key is not None and normalize(str(requested)) in {normalize(key),normalize(ABILITY_NAMES.get(key,''))})


def matches_ability(card,requested):
    from .current_turn_effects import passive_key
    from .shared_effects import binding
    row=binding(card)
    if row and row.get('scope')=='ability':
        return not requested or normalize(str(requested)) in {normalize('shared_draw'),normalize(row['ability_name'])}
    return ability_matches(ability_key(card) or passive_key(card),requested)


class RuleEngine:
    @staticmethod
    def context(state):
        data=dict(state.rule_context);data.update(state.turn_conditions);data.update(state.training or {})
        return data

    @staticmethod
    def supporter_status(state,card=None):
        t=RuleEngine.context(state)
        from .shared_effects import first_turn_allowed
        if t.get('supporter_locked'):return False,'本回合受到支援者使用限制。'
        if t.get('turn',1)<1 or t.get('game_over'):return False,'目前不是可操作的自己回合。'
        if t.get('turn',1)==1 and t.get('first_player',False) and not t.get('allow_first_turn_supporter',False) and not (card and first_turn_allowed(card)):return False,'先攻第一回合不能使用支援者。'
        count=t.get('supporter_usage_count',int(bool(t.get('supporter_used',False))))
        limit=t.get('supporter_usage_limit',1)
        if type(count) is not int or type(limit) is not int or min(count,limit)<0:return None,'支援者使用次數／上限資料不完整。'
        return (False,'本回合支援者使用次數已用盡。') if count>=limit else (True,'仍有支援者使用次數。')

    @staticmethod
    def support_status(state,cid,goal='successfully_played'):
        if cid not in state.deck.cards:return None,'牌組沒有此版本。'
        c=state.deck.cards[cid];g=value(goal)
        if g in {'acquire','hold_at_end_of_turn','complete_combo'}:return True,''
        if g=='direct_to_field':return (True,'') if c.kind in {'basic_pokemon','pokemon'} else (None,'此類卡牌不適用直接進場指標。')
        if g=='evolve':return (True,'') if c.kind=='pokemon' and profile(c) else (None,'此卡不是已核對進化資料的進化寶可夢。')
        if g=='activate_ability':return (True,'') if ability_key(c) else (None,'此卡沒有已實作的指定特性。')
        if g=='resolve_effect':
            if c.subtype=='競技場卡':return ((True,'') if c.name=='活力森林' and normalize(c.effect_text)==normalize(FOREST_TEXT) else (None,'此競技場效果尚未實作。'))
            if c.subtype=='寶可夢道具':return None,'道具附加與效果生效分開；此道具效果尚未實作。'
            from .current_turn_effects import passive_key
            if c.kind in {'basic_pokemon','pokemon'} and not (ability_key(c) or passive_key(c)):return None,'此寶可夢沒有已實作的效果；進場與效果生效分開。'
        if c.kind in {'basic_pokemon','pokemon'}:
            return (True,'') if c.kind=='basic_pokemon' or profile(c) else (None,'尚缺此寶可夢的進化資料。')
        if c.kind=='basic_energy':return True,''
        if c.kind=='special_energy':return None,'此特殊能量的附加條件／效果尚未核對。'
        if c.subtype=='競技場卡':return True,''
        if c.subtype=='寶可夢道具':return (True,'') if verified_tool(c) else (None,'此道具的特殊附加條件尚未核對。')
        key=effect_key(c)
        from .zone_effects import spec as zone_spec,validate_catalogue
        zs=zone_spec(c)
        if zs and key and key.startswith('zone_'):
            try:validate_catalogue(state,zs)
            except ValueError as exc:return None,str(exc)
        from .shared_effects import program,draw_status
        if program(c,'trainer'):
            allowed,reason=draw_status(state,cid)
            if allowed is None:return None,reason
        if key in {'pokepad','gong','zone_bug','zone_lana','zone_dawn'}:
            try:validate_search_catalogue(state,'pokepad' if key=='zone_lana' else ('gong' if key.startswith('zone_') else key))
            except ValueError as exc:return None,str(exc)
        return (True,'') if key or new_effect_key(c) else (None,'此卡的完整效果尚未實作；不可把未知可用性當作0%。')

    @staticmethod
    def legality(state,cid,goal='successfully_played',destination='',ability='',check_hand=True):
        supported,reason=RuleEngine.support_status(state,cid,goal)
        if supported is not True:return supported,reason
        g=value(goal);c=state.deck.cards[cid];t=RuleEngine.context(state)
        if g in {'activate_ability','resolve_effect'} and ability and not matches_ability(c,ability):return False,'此版本沒有指定的特性。'
        if g in {'acquire','hold_at_end_of_turn','complete_combo'}:return True,''
        if t.get('game_over') or t.get('turn',1)<1:return False,'目前不是可操作的自己回合。'
        if t.get('_path_ended'):return False,'本回合已結束。'
        from .current_turn_effects import passive_key,passive_active,use_condition
        if g=='resolve_effect' and passive_key(c):return (True,'持續特性自動生效，無須按鈕發動。') if passive_active(state,cid) else (False,'持續特性來源尚未在場上或已被消除。')
        field_goal=g in {'activate_ability','resolve_effect'} and (ability_key(c) or c.subtype=='競技場卡')
        if check_hand and not field_goal and state.zones['hand'].get(cid,0)<1:return False,'目標卡目前不在手牌。'
        if c.subtype=='支援者卡':
            allowed,reason=RuleEngine.supporter_status(state,c)
            if not allowed:return allowed,reason
        if c.subtype=='物品卡' and t.get('item_locked'):return False,'本回合受到物品使用限制。'
        if c.subtype=='寶可夢道具' and t.get('tool_locked'):return False,'目前禁止附加寶可夢道具。'
        if c.subtype=='競技場卡' and not field_goal and t.get('stadium_locked'):return False,'目前禁止放置競技場。'
        if c.kind in {'basic_pokemon','pokemon'} and not field_goal and t.get('pokemon_entry_locked'):return False,'目前禁止寶可夢進場。'
        if c.kind=='basic_pokemon' and not field_goal and t.get('bench_locked'):return False,'目前禁止將寶可夢放入備戰區。'
        if new_effect_key(c)=='nest_ball' and (t.get('bench_locked') or t.get('pokemon_entry_locked')):return False,'目前禁止將寶可夢放入備戰區。'
        if c.kind=='pokemon' and t.get('evolution_locked'):return False,'目前禁止進化。'
        if t.get('evolution_locked') and (new_effect_key(c)=='rare_candy' or (field_goal and c.subtype=='競技場卡')):return False,'目前禁止進化。'
        if field_goal and ability_key(c) and t.get('ability_locked'):return False,'目前禁止使用特性。'
        if (effect_key(c) in {'ultra_ball','pokepad','gong','zone_bug','zone_dawn'} or new_effect_key(c)=='nest_ball' or (field_goal and ability_key(c)=='meow_catch')) and t.get('search_locked'):return False,'目前禁止牌庫檢索。'
        if effect_key(c) in {'red_card','briar'}:
            allowed,reason=use_condition(state,effect_key(c))
            if not allowed:return allowed,reason
        actions=RuleEngine._actions(state,cid,g,destination,ability,check_hand)
        return (True,'') if actions else (False,'目前缺少合法目標、代價、場上空位或可用次數。')

    @staticmethod
    def legal_actions(state,cid,goal='successfully_played',destination='',ability='',protected_ids=()):
        status,_=RuleEngine.legality(state,cid,goal,destination,ability)
        if status is not True:return []
        return RuleEngine._actions(state,cid,value(goal),destination,ability,True,protected_ids)

    @staticmethod
    def _actions(state,cid,g,destination='',ability='',check_hand=True,protected_ids=()):
        c=state.deck.cards[cid];t=RuleEngine.context(state);hand=state.zones['hand'];actions=[]
        from .current_turn_effects import passive_key
        if g=='resolve_effect' and passive_key(c):return []
        slots=[destination] if destination in BOARD_SLOTS else list(field_slots(state))
        if g in {'activate_ability','resolve_effect'} and ability_key(c):
            if t.get('ability_locked') or blocked(state,cid):return []
            for slot in field_slots(state):
                if top_pokemon(state,slot)!=cid:continue
                if destination and slot!=destination:continue
                if ability_key(c)=='shared_draw':
                    from .shared_effects import cost_options
                    if RuleEngine._ability_legal(state,slot):
                        actions.extend(('use_ability',cid,dict(slot=slot,**({'discard':cost} if cost else {}))) for cost in cost_options(state,cid,protected_ids))
                    continue
                from .zone_effects import spec as zone_spec,energy_options
                zs=zone_spec(c)
                if zs and zs.get('attach_count',1)>1:
                    for cost in energy_options(state,zs):
                        if not RuleEngine._ability_legal(state,slot,cost):continue
                        for dest in (field_slots(state) if zs['destination']=='own_pokemon' else [None]):
                            arg=dict(slot=slot,attachment_cost=cost)
                            if dest:arg['destination']=dest
                            actions.append(('use_ability',cid,arg))
                    continue
                energies=[k for k,q in hand.items() if q and state.deck.cards[k].kind=='basic_energy']
                args=[None] if ability_key(c) in {'flip_script','meow_catch','shared_draw'} else energies
                for energy in args:
                    if not RuleEngine._ability_legal(state,slot,energy):continue
                    destinations=field_slots(state) if ability_key(c)=='syrup_supply' else [None]
                    for dest in destinations:
                        args=dict(slot=slot,energy=energy)
                        if dest:args['destination']=dest
                        actions.append(('use_ability',cid,args))
            return actions
        if g=='resolve_effect' and c.subtype=='競技場卡':
            if not state.battlefield['stadium'].get(cid,0):return []
            for evo,q in hand.items():
                if not q or state.deck.cards[evo].kind!='pokemon':continue
                for slot in field_slots(state):
                    if forest_override(state,evo,slot) and RuleEngine._can_place(state,evo,slot):actions.append(('use_stadium',cid,dict(slot=slot,evolution=evo)))
            return actions
        if g=='direct_to_field':return []  # sources such as Nest Ball act on another card
        if c.kind=='basic_pokemon':
            for slot in ([destination] if destination else [f'bench{i}' for i in range(1,6)]):
                if slot.startswith('bench') and not top_pokemon(state,slot):actions.append(('play_card',cid,slot))
            return actions
        if c.kind=='pokemon':
            return [('play_card',cid,slot) for slot in slots if RuleEngine._can_place(state,cid,slot)]
        if c.kind=='basic_energy':
            if not t.get('energy_attached') and not t.get('energy_attachment_locked'):
                actions.extend(('play_card',cid,slot) for slot in slots if top_pokemon(state,slot))
            if not t.get('ability_locked'):
                for source_slot in field_slots(state):
                    source=top_pokemon(state,source_slot);key=ability_key(state.deck.cards[source])
                    if key not in {'teal_dance','syrup_supply'}:continue
                    from .zone_effects import spec as zone_spec,energy_options
                    zs=zone_spec(state.deck.cards[source])
                    if zs['energy_type']!=c.basic_energy_type:continue
                    for dest in (slots if key=='syrup_supply' else [source_slot]):
                        if destination and dest!=destination:continue
                        if not top_pokemon(state,dest):continue
                        if zs['attach_count']>1:
                            for cost in energy_options(state,zs):
                                if cid in cost and RuleEngine._ability_legal(state,source_slot,cost):
                                    arg=dict(slot=source_slot,attachment_cost=cost)
                                    if zs['destination']=='own_pokemon':arg['destination']=dest
                                    actions.append(('use_ability',source,arg))
                        elif RuleEngine._ability_legal(state,source_slot,cid):actions.append(('use_ability',source,dict(slot=source_slot,energy=cid,destination=dest)))
            return actions
        if c.subtype=='競技場卡':
            if not t.get('stadium_played') and not any(q and state.deck.cards[k].name==c.name for k,q in state.battlefield['stadium'].items()):return [('play_card',cid,'stadium')]
            return []
        if c.subtype=='寶可夢道具':
            limit=t.get('tool_attachment_limit',1)
            for slot in slots:
                count=sum(q for k,q in state.battlefield[slot].items() if state.deck.cards[k].subtype=='寶可夢道具')
                if top_pokemon(state,slot) and count<limit:actions.append(('attach_tool',cid,slot))
            return actions
        newkey=new_effect_key(c);key=effect_key(c)
        if key in {'red_card','briar'}:return [('use_card',cid,{})]
        if newkey=='nest_ball':
            return [('nest_ball',cid,dict(slot=slot)) for slot in [f'bench{i}' for i in range(1,6)] if not top_pokemon(state,slot)] if state.deck_size() else []
        if newkey=='rare_candy':return [('rare_candy',cid,dict(slot=slot,evolution=evo)) for slot,evo in candy_pairs(state) if not destination or destination==slot]
        if key=='ultra_ball':
            if not state.deck_size():return []
            remain=Counter(hand);remain[cid]-=1
            ids=sorted(k for k,q in remain.items() if q and k not in protected_ids)
            for a,b in combinations_with_replacement(ids,2):
                cost=Counter((a,b))
                if all(q<=remain[k] for k,q in cost.items()):actions.append(('use_card',cid,dict(discard=dict(cost))))
            return actions
        if key in {'pokepad','gong'}:
            try:validate_search_catalogue(state,key)
            except ValueError:return []
            return [('use_card',cid,{})] if state.deck_size() else []
        if key=='stretcher':return [('use_card',cid,dict(target=k)) for k,q in state.zones['discard'].items() if q and (state.deck.cards[k].kind in {'basic_pokemon','pokemon','basic_energy'})]
        if key=='switch':return [('use_card',cid,dict(target=slot)) for slot in field_slots(state) if slot.startswith('bench')]
        if key and key.startswith('zone_'):
            from .zone_effects import spec,eligible
            s=spec(c)
            if key=='zone_stamp':return [('use_card',cid,{})] if t.get('own_knocked_out_last_turn') and (state.deck_size() or sum(hand.values())>1) else []
            pool=state.zones['discard'] if s['zone']=='discard' else {**state.pool(),**state.known_deck_counts}
            return [('use_card',cid,{})] if eligible(state,key,pool) and (s['zone']=='discard' or state.deck_size()) else []
        if key=='boss':return [('use_card',cid,{})] if t.get('opponent_bench_available',True) else []
        if key in {'lillie','auto_draw','auto_shuffle_draw'}:
            from .shared_effects import program,draw_status,cost_options
            if program(c,'trainer'):
                return [('use_card',cid,{'discard':cost} if cost else {}) for cost in cost_options(state,cid,protected_ids)] if draw_status(state,cid)[0] is True else []
            return [('use_card',cid,{})] if state.deck_size() or (key!='auto_draw' and sum(hand.values())>1) else []
        return []

    @staticmethod
    def _can_place(state,cid,slot):
        try:
            RuleEngine._place(state,cid,slot)
            return True
        except ValueError:return False

    @staticmethod
    def _ability_legal(state,slot,energy=None):
        """Test public costs/limits without drawing or peeking at hidden cards."""
        t=RuleEngine.context(state);cid=top_pokemon(state,slot)
        if not cid or t.get('pending_search') or t.get('ability_locked') or blocked(state,cid):return False
        key=ability_key(state.deck.cards[cid])
        if key=='shared_draw':
            from .shared_effects import ability_status
            return ability_status(state,slot)[0] is True
        if key in {'teal_dance','flip_script','syrup_supply'}:
            from .zone_effects import ability_status
            return not ability_status(state,slot,energy)
        if key=='moon_cycle':
            return bool(not t.get('abilities_used',{}).get('moon_cycle') and state.deck_size() and energy in state.deck.cards and
                        state.zones['hand'].get(energy,0) and state.deck.cards[energy].kind=='basic_energy' and state.deck.cards[energy].basic_energy_type=='鬥' and
                        any(state.deck.cards[top_pokemon(state,s)].name=='太陽岩' for s in field_slots(state)))
        if key=='meow_catch':
            if t.get('search_locked') or t.get('abilities_used',{}).get('killer') or not state.deck_size():return False
            try:validate_search_catalogue(state,key)
            except ValueError:return False
            return t.get('bench_trigger')==dict(cid=cid,slot=slot,turn=t.get('turn'))
        return False

    @staticmethod
    def _place(state,cid,slot):
        # Desktop drag/drop, legacy policy, and strategy search share the same
        # printed evolution rule. No clone-only timing rewrite is necessary.
        return play_hand_to_slot(state,cid,slot)

    @staticmethod
    def execute(state,action,selector=None):
        if state.training is None:raise ValueError('請先建立模擬牌局，再執行卡牌操作。')
        kind,cid,arg=action;c=state.deck.cards[cid]
        goal='activate_ability' if kind=='use_ability' else ('resolve_effect' if kind=='use_stadium' else 'successfully_played')
        dest=arg if isinstance(arg,str) else (arg or {}).get('slot','')
        allowed,reason=RuleEngine.legality(state,cid,goal,dest)
        if allowed is not True:raise ValueError(reason)
        new=state.clone();t=RuleEngine.context(new);new.training.update({k:v for k,v in t.items() if k in {'supporter_usage_count','supporter_usage_limit','supporter_locked','item_locked','search_locked','ability_locked','evolution_locked'}})
        supporter=c.subtype=='支援者卡';count=state.supporter_usage_count
        if supporter:
            new.training['supporter_used']=False
            if t.get('allow_first_turn_supporter'):new.training['first_player']=False
        if kind=='play_card':new=RuleEngine._place(new,cid,arg)
        elif kind=='attach_tool':new=attach_tool(new,cid,arg)
        elif kind=='nest_ball':new=begin_nest_search(new,cid,arg['slot'])
        elif kind=='rare_candy':new=use_candy(new,cid,arg['slot'],arg['evolution'])
        elif kind=='use_stadium':new=RuleEngine._place(new,arg['evolution'],arg['slot'])
        elif kind=='use_ability':new=use_ability(new,arg['slot'],arg.get('discard') if ability_key(c)=='shared_draw' else arg.get('attachment_cost',arg.get('energy')),arg.get('destination'))
        elif kind=='use_card':new=apply_effect(new,cid,discard=arg.get('discard'),target=arg.get('target'),defer_search=True)
        else:raise ValueError('未知的目標操作。')
        if supporter:
            new.training['first_player']=state.training.get('first_player',False)
            new.training['supporter_usage_count']=count+1
            # Keep the old executor's boolean as exhausted/not-exhausted;
            # supporter_used_this_turn remains true via the actual usage count.
            new.training['supporter_used']=count+1>=new.supporter_usage_limit
        if selector is not None and new.training.get('pending_search'):new=RuleEngine.resolve_pending(new,selector)
        new.validate();return new

    @staticmethod
    def resolve_pending(state,selector=None):
        pending=state.training.get('pending_search')
        if not pending:return state
        select=selector or (lambda paid,ids:sorted(ids)[0] if ids else None)
        key=pending.get('key','ultra_ball') if isinstance(pending,dict) else 'ultra_ball'
        zone=pending.get('zone','deck') if isinstance(pending,dict) else 'deck'
        from .analysis_trace import record
        from collections import Counter
        pool=(pending['visible_top'] if zone=='deck_top' else state.zones['discard'] if zone=='discard' else Counter(state.training['deck_order']))
        record('inspection',{k:q for k,q in pool.items() if q})
        if key=='nest_ball':
            ids=[k for k in set(state.training['deck_order']) if state.deck.cards[k].kind=='basic_pokemon']
            target=select(state,ids);record('selection',[target] if target else [])
            return finish_direct_search(state,target)
        if key.startswith('zone_'):
            from .zone_effects import choices,finish,stage_allowed,by_key
            pool=choices(state);selected=[];stages=Counter()
            for _ in range(pending['count']):
                ids=[k for k,q in pool.items() if q and stage_allowed(state,key,k,stages)]
                view=finish(state,selected) if selected else state
                target=select(view,ids)
                if target is None:break
                if target not in ids:raise ValueError('檢索選擇不合法。')
                selected.append(target);pool[target]-=1
                if by_key(key).get('per_stage_limit'):stages[profile(state.deck.cards[target])['stage']]+=1
            record('selection',selected)
            return finish(state,selected)
        target=select(state,eligible_targets(state,key));record('selection',[target] if target else [])
        return finish_ultra_search(state,target)

    finish_direct_search=staticmethod(finish_direct_search)
