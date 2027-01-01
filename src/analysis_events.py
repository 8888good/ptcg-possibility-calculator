"""Physical-card history for typed probability analyses.

This observes completed legal transitions; it does not choose an action or peek
at unrevealed cards. A shuffle-and-redraw action explicitly includes intermediate
hand -> deck -> hand moves even when the same copy is drawn back immediately.
"""
from copy import deepcopy
from .analysis_models import AcquisitionMethod as AM, GameEvent
from .goal_progress import ensure


def snapshot(state):
    progress = (state.training or {}).get('goal_progress')
    if progress is None:
        progress = ensure(state.clone())
    if progress is None:
        raise ValueError('事件追蹤需要已抽樣、具有實體卡副本紀錄的牌局。')
    locations = {token: zone for zone, tokens in progress['locations'].items() for token in tokens}
    locations.update({token: 'deck' for token in progress['deck']})
    locations.update({token: 'prizes' for token in progress['prizes']})
    return dict(cards=dict(progress['cards']), locations=locations, used=set(progress.get('used', [])))


def _flags(state):
    t = state.training or {}
    context = getattr(state, 'rule_context', {})
    used = bool(getattr(state, 'supporter_used_this_turn', t.get('supporter_used_this_turn', t.get('supporter_used', False))))
    count = max(int(getattr(state, 'supporter_usage_count', t.get('supporter_usage_count', 0))), int(used))
    restrictions = deepcopy(dict(context))
    restrictions.update(deepcopy({key: value for key, value in t.items() if key in {
                    'is_first_turn', 'is_going_first', 'first_player', 'supporter_locked', 'allow_first_turn_supporter',
                    'items_locked', 'item_locked', 'evolution_locked', 'bench_locked',
                    'stadium_locked', 'tools_locked', 'energy_attached', 'stadium_played',
                    'abilities_used', 'own_knocked_out_last_turn', 'effect_locks'}}))
    restrictions.setdefault('is_first_turn', bool(getattr(state, 'is_first_turn', t.get('turn', 0) == 1)))
    restrictions.setdefault('is_going_first', bool(getattr(state, 'is_going_first', t.get('first_player', False))))
    return dict(supporter_used=used or count > 0, supporter_usage_count=count,
                supporter_usage_limit=int(getattr(state, 'supporter_usage_limit', t.get('supporter_usage_limit', 1))),
                restrictions=restrictions)


def _action(action):
    if isinstance(action, dict):
        data = dict(action)
        data.setdefault('source', data.get('card_id'))
        return data
    if action is None: return dict(kind='other', source=None, argument=None)
    return dict(kind=action[0], source=action[1] if len(action) > 1 else None,
                argument=action[2] if len(action) > 2 else None)


def _source(before, data):
    if data.get('source_card_id'): return data['source_card_id']
    source = data.get('source')
    if source in before.deck.cards: return source
    if source in before.battlefield:
        from .advanced_effects import top_pokemon
        return top_pokemon(before, source) or ''
    return ''


def _ability_slot(before, data):
    source, argument = data.get('source'), data.get('argument')
    if data.get('kind') == 'use_stadium': return 'stadium'
    if data.get('slot') in before.battlefield: return data['slot']
    if source in before.battlefield: return source
    if isinstance(argument, dict) and argument.get('slot') in before.battlefield: return argument['slot']
    if isinstance(argument, str) and argument in before.battlefield: return argument
    return ''


def _destination_slot(before, after, cid, data):
    argument = data.get('argument')
    if data.get('destination') in after.battlefield: return data['destination']
    if isinstance(argument, str) and argument in after.battlefield: return argument
    if isinstance(argument, dict) and argument.get('destination') in after.battlefield: return argument['destination']
    if isinstance(argument, (tuple, list)):
        slot = next((item for item in argument if isinstance(item, str) and item in after.battlefield), None)
        if slot: return slot
    return next((slot for slot in after.battlefield if after.battlefield[slot].get(cid, 0) >
                 before.battlefield.get(slot, {}).get(cid, 0)), '')


def _effect_key(state, source):
    if not source: return None
    from .training import effect_key
    return effect_key(state.deck.cards[source])


def _is_shuffle_draw(state, data, source):
    return _effect_key(state, source) in {'lillie', 'auto_shuffle_draw', 'zone_stamp'} or bool(data.get('shuffle_hand'))


def _method(before, after, data, source, original, destination, cid):
    if destination == 'board' and original == 'deck':
        slot = _destination_slot(before, after, cid, data)
        return AM.DIRECT_TO_BENCH if slot.startswith('bench') else AM.DIRECT_TO_FIELD
    if destination != 'hand': return AM.OTHER
    if original == 'discard': return AM.DISCARD_RECOVERY
    if original in {'prize', 'prizes'}: return AM.PRIZE_ACQUISITION
    if original != 'deck': return AM.OTHER
    if data.get('acquisition_method') is not None: return AM(data['acquisition_method'])
    kind = data.get('kind')
    if kind in {'natural_draw', 'turn_start', 'turn_started', 'draw_one', 'draw'}: return AM.NATURAL_DRAW
    if kind == 'attack_draw': return AM.ATTACK_DRAW
    if kind == 'stadium_draw': return AM.STADIUM_DRAW
    if kind == 'item_draw': return AM.ITEM_DRAW
    if kind in {'search', 'deck_search', 'nest_ball'}: return AM.DECK_SEARCH
    if kind in {'ability', 'use_ability'}:
        from .advanced_effects import ability_key
        key = ability_key(before.deck.cards[source]) if source else None
        if key == 'meow_catch': return AM.DECK_SEARCH
        if key in {'moon_cycle', 'teal_dance', 'flip_script','shared_draw'}: return AM.ABILITY_DRAW
    key = _effect_key(before, source)
    if key in {'ultra_ball', 'pokepad', 'gong', 'zone_bug', 'zone_dawn'}: return AM.DECK_SEARCH
    if key in {'lillie', 'auto_draw', 'auto_shuffle_draw', 'zone_stamp'}:
        card = before.deck.cards[source]
        if card.subtype == '支援者卡': return AM.SUPPORTER_DRAW
        if card.subtype == '競技場卡': return AM.STADIUM_DRAW
        return AM.ITEM_DRAW
    return AM.OTHER


class EventTracker:
    def __init__(self, state=None):
        self.events = []
        self.action_index = 0
        self.cards = {}
        self._ended_turns = set()
        self._completed = set()
        if state is not None: self.initialize(state)

    def initialize(self, state):
        self.events = []; self.action_index = 0; self._ended_turns = set(); self._completed = set()
        snap = snapshot(state); self.cards = snap['cards']
        for token, zone in snap['locations'].items():
            if zone == 'hand':
                self._emit(state, 'CardAcquired', token, 'hand', 'hand', AM.ALREADY_IN_HAND,
                           details={'initial': True})
        for token in sorted(snap['used']):
            self._emit(state, 'CardPlayed', token, '', snap['locations'].get(token, ''),
                       source_card_id=self.cards[token], details={'historical': True, 'prior_to_analysis': True})
        # Per-copy abilities carry an exact source token; do not invent a source
        # for old global flags whose original physical source was not recorded.
        for key, value in (state.training or {}).get('abilities_used', {}).items():
            if value and key.startswith(('teal:', 'syrup:','shared:')):
                token = key.split(':', 1)[1]
                if token in self.cards:
                    self._emit(state, 'AbilityUsed', token, source_card_id=self.cards[token],
                               details={'historical': True, 'ability': 'teal_dance' if key.startswith('teal:') else 'shared_draw' if key.startswith('shared:') else 'syrup_supply'})
        return self

    def _emit(self, state, kind, token='', source_zone='', destination_zone='', acquisition_method=None,
              source_card_id='', details=None, card_id=None, turn=None):
        event = GameEvent(kind=kind, card_id=card_id if card_id is not None else self.cards.get(token, ''),
                          token=token, source_zone=source_zone, destination_zone=destination_zone,
                          acquisition_method=acquisition_method, source_card_id=source_card_id,
                          turn=(state.training or {}).get('turn', 0) if turn is None else turn,
                          action_index=self.action_index, details=deepcopy(details or {}), **_flags(state))
        self.events.append(event)
        return event

    def turn_ended(self, state):
        turn = (state.training or {}).get('turn', 0)
        if turn not in self._ended_turns:
            self._ended_turns.add(turn)
            return self._emit(state, 'TurnEnded')
        return None

    def observe(self, before, after, action, index=None):
        self.action_index = self.action_index + 1 if index is None else index
        old, new = snapshot(before), snapshot(after)
        self.cards.update(new['cards'])
        data = _action(action); source = _source(before, data); kind = data.get('kind', 'other')
        start = len(self.events)
        if (before.training or {}).get('turn', 0) != (after.training or {}).get('turn', 0):
            self.turn_ended(before)
            self._emit(after, 'TurnStarted')
        elif kind in {'turn_end', 'turn_ended'}:
            self.turn_ended(after)
        old_hand = [token for token, zone in old['locations'].items() if zone == 'hand']
        source_token = next((token for token in old_hand if old['cards'][token] == source), '')
        returned = set(old_hand) - ({source_token} if source_token else set()) if _is_shuffle_draw(before, data, source) else set()
        for token in old['locations']:
            original, destination = old['locations'][token], new['locations'][token]
            cid = self.cards[token]
            if token in returned:
                self._emit(after, 'CardMoved', token, 'hand', 'deck', AM.OTHER, source,
                           {'intermediate': True})
                original = 'deck'
                if destination == 'deck': continue
            elif original == destination:
                continue
            method = _method(before, after, data, source, original, destination, cid)
            slot = _destination_slot(before, after, cid, data) if destination == 'board' else ''
            self._emit(after, 'CardMoved', token, original, destination, method, source,
                       {'destination_slot': slot} if slot else {})
            if destination == 'hand':
                self._emit(after, 'CardAcquired', token, original, destination, method, source)
            if destination == 'board':
                card = after.deck.cards[cid]
                if card.kind in {'basic_energy', 'special_energy'}:
                    normal = bool(data.get('normal_attachment', source == cid and kind not in {'ability', 'use_ability'}))
                    self._emit(after, 'EnergyAttached', token, original, destination, method, source,
                               {'destination_slot': slot, 'normal_attachment': normal})
                elif card.subtype == '寶可夢道具':
                    self._emit(after, 'ToolAttached', token, original, destination, method, source,
                               {'destination_slot': slot})
                elif card.kind == 'pokemon':
                    self._emit(after, 'PokemonEvolved', token, original, destination, method, source,
                               {'destination_slot': slot})
        played = set(new['used']) - set(old['used'])
        if source_token and new['locations'].get(source_token) != 'hand': played.add(source_token)
        for token in sorted(played):
            # Direct deployment is an entry event, not a hand acquisition/play.
            if old['locations'].get(token) != 'hand': continue
            destination = new['locations'].get(token, '')
            self._emit(after, 'CardPlayed', token, 'hand', destination, source_card_id=source,
                       details={'destination_slot': _destination_slot(before, after, self.cards[token], data) if destination == 'board' else ''})
        acquired = [event for event in self.events[start:] if event.kind == 'CardAcquired']
        direct = [event for event in self.events[start:] if event.kind == 'CardMoved' and event.source_zone == 'deck' and event.destination_zone == 'board']
        ability = kind in {'ability', 'use_ability'}
        effect_token = source_token
        # Ordinary hand-to-field evolution also applies Forest automatically;
        # never require a separate activation click for a continuous Stadium.
        if kind in {'place','play_card'} and any(e.kind=='PokemonEvolved' for e in self.events[start:]):
            from .goal_effects import forest_override,verified_forest
            for evo in [e for e in self.events[start:] if e.kind=='PokemonEvolved']:
                slot=evo.details.get('destination_slot','')
                if slot and forest_override(before,evo.card_id,slot):
                    for forest,q in before.battlefield['stadium'].items():
                        if not q or not verified_forest(before.deck.cards[forest]):continue
                        token=next(t for t,z in old['locations'].items() if z=='board' and old['cards'][t]==forest)
                        self._emit(after,'StadiumEffectUsed',token,source_card_id=forest,card_id=forest,details={'slot':slot,'evolution':evo.card_id,'continuous':True})
                        self._emit(after,'CardEffectResolved',token,source_card_id=forest,card_id=forest,details={'success':True,'slot':slot,'evolution':evo.card_id,'continuous':True})
        if (ability or kind == 'use_stadium') and source:
            from .advanced_effects import ability_key
            tokens = [token for token, zone in old['locations'].items() if zone == 'board' and self.cards[token] == source]
            table = (after.training or {}).get('ability_source_tokens', {})
            slot = _ability_slot(before, data)
            token = table.get(slot)
            # For per-copy abilities, the newly used key is authoritative when
            # the caller did not carry a source slot in its action metadata.
            if token not in tokens:
                old_used = (before.training or {}).get('abilities_used', {})
                new_used = (after.training or {}).get('abilities_used', {})
                token = next((key.split(':', 1)[1] for key, value in new_used.items() if value and not old_used.get(key)
                              and key.startswith(('teal:', 'syrup:','shared:')) and key.split(':', 1)[1] in tokens), None)
            if token not in tokens: token = tokens[0] if tokens else ''
            effect_token = token
            self._emit(after, 'AbilityUsed' if ability else 'StadiumEffectUsed', token, source_card_id=source, card_id=source,
                       details={'ability': ability_key(before.deck.cards[source]) if ability else '', 'slot': slot,
                                'retrieved_count': sum(event.acquisition_method == AM.DECK_SEARCH for event in acquired)})
        old_flags, new_flags = _flags(before), _flags(after)
        if (before.training or {}).get('turn') == (after.training or {}).get('turn') and new_flags['supporter_usage_count'] > old_flags['supporter_usage_count']:
            self._emit(after, 'SupporterUsageConsumed', source_token, source_card_id=source,
                       card_id=source, details={'count': new_flags['supporter_usage_count'] - old_flags['supporter_usage_count']})
        key = _effect_key(before, source)
        if kind=='briar_bonus':self._emit(after,'PrizeBonusClaimed',source_token,source_card_id=source,card_id=source,details={'extra_prizes':1,'turn_ends':True,'conditional':True})
        if key=='red_card' and kind=='use_card':
            self._emit(after,'OpponentHandReset',source_token,source_card_id=source,card_id=source,details=(after.training.get('opponent_effects') or [{}])[-1])
        if key=='briar' and kind=='use_card':
            self._emit(after,'PrizeBonusEnabled',source_token,source_card_id=source,card_id=source,details={'extra_prizes':1,'conditional':True})
        if ability and source and ability_key(before.deck.cards[source])=='syrup_supply':
            arg=data.get('argument') or {};slot=arg.get('destination',arg.get('slot','')) if isinstance(arg,dict) else ''
            from .current_turn_effects import context
            healed=context(before).get('damage_by_slot',{}).get(slot,0)-context(after).get('damage_by_slot',{}).get(slot,0)
            self._emit(after,'DamageHealed',effect_token,source_card_id=source,card_id=source,details={'destination_slot':slot,'hp':healed})
        is_trainer_effect = source and before.deck.cards[source].kind == 'trainer' and kind not in {'place', 'play_card', 'attach_tool'}
        if ability or is_trainer_effect or data.get('resolved') is not None:
            if data.get('resolved') is not None: resolved = bool(data['resolved'])
            elif ability or key in {'ultra_ball', 'pokepad', 'gong', 'stretcher', 'zone_bug', 'zone_dawn', 'zone_energy', 'zone_lana'}:
                resolved = bool(acquired or direct or any(event.kind == 'EnergyAttached' for event in self.events[start:]))
            else:
                resolved = bool(acquired or direct or any(event.kind in {'EnergyAttached', 'PokemonEvolved', 'ToolAttached'} for event in self.events[start:])
                                or key in {'switch', 'boss','red_card','briar'} or kind in {'goal_supporter', 'rare_candy'})
            self._emit(after, 'CardEffectResolved', effect_token, source_card_id=source, card_id=source,
                       details={'success': resolved,'ability':ability_key(before.deck.cards[source]) if ability and source else key, 'acquired_count': len(acquired), 'direct_to_field_count': len(direct)})
        return self.events[start:]

    def events_for(self, target, kind=None, turn=None):
        ids = target.ids if hasattr(target, 'ids') else frozenset(target)
        return [event for event in self.events if event.card_id in ids and (kind is None or event.kind == kind)
                and (turn is None or event.turn == turn)]

    def acquired_events(self, target, turn=None): return self.events_for(target, 'CardAcquired', turn)

    def acquired_tokens(self, target, turn=None): return {event.token for event in self.acquired_events(target, turn)}

    def used_tokens(self, target, turn=None): return {event.token for event in self.events_for(target, 'CardPlayed', turn)}

    def first_acquisition(self, target, turn=None):
        return next(iter(self.acquired_events(target, turn)), None)

    def first_method(self, target, turn=None):
        event = self.first_acquisition(target, turn)
        return event.acquisition_method if event else None

    def ever_methods(self, target, turn=None):
        return {event.acquisition_method for event in self.acquired_events(target, turn)}

    def completion_method(self, target, turn=None):
        seen = set()
        for event in self.acquired_events(target, turn):
            seen.add(event.token)
            if len(seen) >= target.count: return event.acquisition_method
        return None

    def target_completed(self, state, target, details=None):
        turn = (state.training or {}).get('turn', 0)
        key = (turn, tuple(sorted(target.ids)), target.count, str(target.goal), str(target.horizon), target.destination, target.ability)
        if key in self._completed: return None
        self._completed.add(key)
        return self._emit(state, 'TargetCompleted', details={**target.to_dict(), **(details or {})})

    def to_dict(self): return [event.to_dict() for event in self.events]
