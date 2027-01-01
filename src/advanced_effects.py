"""Verified second-batch effects, field abilities and hand-to-field actions."""
from collections import Counter
import hashlib
import json
from functools import lru_cache
from .models import CONFIG_ROOT, BOARD_SLOTS
from . import training as core

PROFILES = json.loads((CONFIG_ROOT / 'config/pokemon_profiles.json').read_text(encoding='utf-8'))
EXTRA_EFFECTS = {
    'pokepad': ('寶可平板', '從自己的牌庫選擇1張寶可夢卡（「擁有規則的寶可夢」除外），在給對手看過後加入手牌。並且重洗牌庫。'),
    'gong': ('戰鬥鑼', '從自己的牌庫選擇1張【鬥】屬性的【基礎】寶可夢卡或者「基本【鬥】能量」卡，在給對手看過後加入手牌。並且重洗牌庫。'),
    'switch': ('寶可夢交替', '將自己的戰鬥寶可夢與備戰寶可夢互換。'),
}
MOON_TEXT = '若自己的場上有「太陽岩」，且在自己的回合，從自己的手牌將1張「基本【鬥】能量」卡丟棄，則可使用1次。從自己的牌庫抽出3張卡。在使用了其他的「月光循環」的回合，這個特性無法使用。'
MEOW_TEXT = '在自己的回合，從手牌將這張卡放置於備戰區時，可使用1次。從自己的牌庫選擇1張支援者卡，在給對手看過後加入手牌。並且重洗牌庫。在這個回合，若已經使出了名稱中有「殺手鐧」的特性，則這個特性無法使用。\n將這隻寶可夢與附加的卡，全部放回手牌。'
TOWER_TEXT = '雙方場上所有【無】寶可夢的特性全部消除。'
SEARCH_KEYS = {'ultra_ball', 'pokepad', 'gong', 'meow_catch'}


def normalized(text):
    return ''.join(text.split())


def extra_effect_key(card):
    return next((key for key, (name, text) in EXTRA_EFFECTS.items() if card.kind == 'trainer' and card.name == name and normalized(card.effect_text) == normalized(text)), None)


@lru_cache(maxsize=8192)
def profile(card):
    p = PROFILES.get(card.card_id)
    digest = hashlib.sha256(normalized(card.effect_text).encode()).hexdigest()
    if p and p['name'] == card.name and p['effect_hash'] == digest:return p
    from .shared_effects import profile as shared_profile
    shared=shared_profile(card)
    if shared and shared.get('type') in {'Grass','Fire','Water','Lightning','Psychic','Fighting','Darkness','Metal','Dragon','Colorless'}:return shared
    from .auto_support import validated_profile
    return validated_profile(card)


def ability_key(card):
    from .zone_effects import spec
    s=spec(card)
    if s and s['zone']=='ability':return s['key']
    if card.name == '月石' and normalized(card.effect_text) == normalized(MOON_TEXT):
        return 'moon_cycle'
    if card.name == '喵喵ex' and normalized(card.effect_text) == normalized(MEOW_TEXT):
        return 'meow_catch'
    from .shared_effects import program
    if program(card,'ability'):return 'shared_draw'
    return None


def tower(card):
    return card.name == '火箭隊的監視塔' and normalized(card.effect_text) == normalized(TOWER_TEXT)


def top_pokemon(state, slot):
    ids = state.pokemon_stack(slot)
    return ids[-1] if ids else None


def field_slots(state):
    return [slot for slot in BOARD_SLOTS if slot != 'stadium' and top_pokemon(state, slot)]


def blocked(state, cid):
    # Currently only this verified Colorless ability source needs the stadium.
    card=state.deck.cards[cid];p=profile(card)
    colorless=ability_key(card)=='meow_catch' or bool(p and p.get('type')=='Colorless')
    return colorless and any(q and tower(state.deck.cards[k]) for k,q in state.battlefield['stadium'].items())


def validate_search_catalogue(state, key):
    if key == 'meow_catch':
        if any(c.kind == 'trainer' and c.subtype not in {'物品卡','支援者卡','競技場卡','寶可夢道具'} for c in state.deck.cards.values()):
            raise ValueError('原始牌組含有未核對子種類的訓練家卡，不能猜測支援者檢索目標。')
    if key in {'pokepad', 'gong'}:
        unknown = [c.name for c in state.deck.cards.values() if core.pokemon(c) and
                   (profile(c) is None or (key=='pokepad' and type(profile(c).get('has_rule_box')) is not bool))]
        if unknown:
            raise ValueError('此檢索需要尚未核對的屬性／規則框資料：'+'、'.join(sorted(set(unknown)))+'。不會猜測或省略目標。')


def search_targets(state, key):
    validate_search_catalogue(state, key)
    pool = Counter(state.training['deck_order'])
    if key == 'pokepad':
        return {cid:q for cid,q in pool.items() if core.pokemon(state.deck.cards[cid]) and not profile(state.deck.cards[cid])['has_rule_box']}
    if key == 'gong':
        return {cid:q for cid,q in pool.items() if (state.deck.cards[cid].kind == 'basic_energy' and state.deck.cards[cid].basic_energy_type == '鬥') or (state.deck.cards[cid].kind == 'basic_pokemon' and profile(state.deck.cards[cid])['type'] == 'Fighting')}
    if key == 'meow_catch':
        return {cid:q for cid,q in pool.items() if state.deck.cards[cid].subtype == '支援者卡'}
    if key == 'switch':
        return {slot:1 for slot in field_slots(state) if slot.startswith('bench')}
    return {}


def apply_extra_effect(state, cid, target=None, defer_search=False):
    key = core.effect_key(state.deck.cards[cid])
    validate_search_catalogue(state, key)
    new = state.clone()
    from .goal_progress import ensure,move
    ensure(new)
    move(new,cid,'hand','discard',used=True)
    new.training.pop('bench_trigger', None)
    new.zones['hand'][cid] -= 1
    if key == 'switch':
        if target not in search_targets(state, key) or not top_pokemon(state, 'active'):
            raise ValueError('請選擇有寶可夢的備戰席，且戰鬥場必須有寶可夢。')
        new.battlefield['active'], new.battlefield[target] = new.battlefield[target], new.battlefield['active']
        for field in ('entered_turn', 'evolved_turn','ability_source_tokens','damage_by_slot'):
            table = new.training.setdefault(field, {})
            a, b = table.pop('active', None), table.pop(target, None)
            if b is not None: table['active'] = b
            if a is not None: table[target] = a
        core.log(new, '使用寶可夢交替：交換戰鬥場與 '+target+' 的整組寶可夢及附加卡。')
    else:
        if not new.training['deck_order']:
            raise ValueError('牌庫沒有卡，無法使用此檢索效果。')
        if target is not None and target not in search_targets(state, key):
            raise ValueError('目標不符合此卡的檢索條件。')
        if defer_search:
            if target is not None: raise ValueError('請先使用卡牌，再查看牌庫。')
            new.training['pending_search'] = {'key':key, 'name':state.deck.cards[cid].name}
            core.log(new, '已使用 '+state.deck.cards[cid].name+'，請完成檢索。')
        else:
            if target:
                move(new,target,'deck','hand')
                new.training['deck_order'].remove(target)
                new.zones['hand'][target] = new.zones['hand'].get(target, 0)+1
            core.shuffle_deck(new)
            from .deck_knowledge import observe_deck
            observe_deck(new)
            core.log(new, '使用 '+state.deck.cards[cid].name+'，檢索完成並重洗牌庫。')
    new.zones['discard'][cid] = new.zones['discard'].get(cid, 0)+1
    new.validate()
    return new


def play_hand_to_slot(state, cid, slot):
    if slot not in BOARD_SLOTS or state.zones['hand'].get(cid, 0) < 1:
        raise ValueError('請選擇手牌中的卡與有效場上位置。')
    card = state.deck.cards[cid]
    current = top_pokemon(state, slot) if slot != 'stadium' else None
    t = state.training
    if t: core.require_training(state)
    turn = t['turn'] if t else None
    if card.kind == 'basic_pokemon':
        if slot == 'stadium' or current:
            raise ValueError('基礎寶可夢請放到空的戰鬥場或備戰席。')
    elif card.kind == 'pokemon':
        p = profile(card)
        if not current or not p or state.deck.cards[current].name != p.get('evolves_from'):
            raise ValueError('進化對象不符，或此版本的進化資料尚未核對。')
        from .goal_effects import forest_override
        forest=forest_override(state,cid,slot)
        if t and t.get('evolution_locked'):raise ValueError('目前禁止進化，活力森林不會解除進化封鎖。')
        if t and slot not in t.get('entered_turn', {}) and not forest:
            raise ValueError('此舊場面的入場回合尚未記錄，不能推定可進化；請用測起手建立新場面。')
        if t and (turn <= 1 or t.get('entered_turn', {}).get(slot, 0) >= turn or t.get('evolved_turn', {}).get(slot) == turn) and not forest:
            raise ValueError('第一個自己的回合、剛入場或本回合已進化的寶可夢不能正常進化。')
    elif card.kind in {'basic_energy', 'special_energy'}:
        if not current: raise ValueError('能量必須附在有寶可夢的位置。')
        if t and (not turn or t.get('energy_attached')):
            raise ValueError('準備階段不能附能量；一般能量附加每回合一次。')
    elif card.subtype == '競技場卡':
        if slot != 'stadium': raise ValueError('競技場卡請放到競技場區。')
        if t and (not turn or t.get('stadium_played')): raise ValueError('準備階段不能放競技場；一般每回合最多放一張。')
        if any(q and state.deck.cards[k].name == card.name for k,q in state.battlefield['stadium'].items()):
            raise ValueError('不能放置與目前競技場同名的競技場。')
    else:
        raise ValueError('這張卡不是可直接放到此位置的卡。訓練家卡請拖到「使用區」。')
    base = state.clone()
    if card.subtype == '競技場卡':
        for old, count in list(base.battlefield['stadium'].items()):
            if count: base = base.transfer(old, 'stadium', 'discard', count)
    new = base.transfer(cid, 'hand', slot)
    if new.training:
        from .goal_progress import mark
        mark(new,new.training.get('last_moved_tokens',[]))
    if card.kind == 'pokemon':
        count = new.battlefield[slot].pop(cid)
        new.battlefield[slot][cid] = count
    if new.training:
        nt = new.training
        nt.pop('bench_trigger', None)
        if card.kind == 'basic_pokemon':
            nt.setdefault('entered_turn', {})[slot] = turn
            if nt.get('last_moved_tokens'):nt.setdefault('ability_source_tokens',{})[slot]=nt['last_moved_tokens'][0]
            if turn and slot.startswith('bench') and ability_key(card) == 'meow_catch' and not nt.get('abilities_used', {}).get('killer') and not blocked(new, cid):
                nt['bench_trigger'] = {'cid':cid, 'slot':slot, 'turn':turn}
        if card.kind == 'pokemon': nt.setdefault('evolved_turn', {})[slot] = turn
        if card.kind in {'basic_pokemon','pokemon'} and ability_key(card)=='shared_draw':
            from .shared_effects import program
            from .zone_effects import source_token
            if not program(card,'ability').get('group'):
                nt.setdefault('abilities_used',{}).pop('shared:'+source_token(new,slot),None)
        if card.kind in {'basic_energy','special_energy'}: nt['energy_attached'] = True
        if card.subtype == '競技場卡': nt['stadium_played'] = True
        core.log(new, '從手牌放置 '+card.name+' 至 '+BOARD_SLOTS[slot]+'。')
    new.validate(False)
    return new


def ability_sources(state):
    return [(slot, top_pokemon(state, slot)) for slot in field_slots(state) if ability_key(state.deck.cards[top_pokemon(state, slot)])]


def use_ability(state, slot, energy=None,destination=None):
    core.require_training(state)
    if not state.training['turn']: raise ValueError('準備階段不能使用此特性。')
    cid = top_pokemon(state, slot) if slot in BOARD_SLOTS else None
    if not cid or not ability_key(state.deck.cards[cid]): raise ValueError('此位置沒有已支援特性的寶可夢。')
    if blocked(state, cid): raise ValueError('火箭隊的監視塔使無屬性寶可夢失去特性。')
    key = ability_key(state.deck.cards[cid])
    if key=='shared_draw':
        from .shared_effects import use_ability as shared_ability
        return shared_ability(state,slot,energy if isinstance(energy,dict) else None)
    if key in {'teal_dance','flip_script','syrup_supply'}:
        from .zone_effects import use_zone_ability
        return use_zone_ability(state,slot,energy,destination)
    used = state.training.get('abilities_used', {})
    new = state.clone()
    nt = new.training
    from .goal_progress import ensure,move
    ensure(new)
    if key == 'moon_cycle':
        if used.get(key): raise ValueError('本回合已使用月光循環，所有同名特性共享此限制。')
        if not any(state.deck.cards[top_pokemon(state, s)].name == '太陽岩' for s in field_slots(state)):
            raise ValueError('場上必須有太陽岩才能使用月光循環。')
        if energy not in state.deck.cards or state.deck.cards[energy].kind != 'basic_energy' or state.deck.cards[energy].basic_energy_type != '鬥' or state.zones['hand'].get(energy, 0) < 1:
            raise ValueError('必須從手牌丟棄一張基本鬥能量。')
        if not nt['deck_order']: raise ValueError('牌庫無卡可抽，不能使用此特性。')
        nt.pop('bench_trigger', None)
        move(new,energy,'hand','discard')
        new.zones['hand'][energy] -= 1
        new.zones['discard'][energy] = new.zones['discard'].get(energy, 0)+1
        drawn = core.draw_into_hand(new, 3)
        nt.setdefault('abilities_used', {})[key] = True
        core.log(new, f'使用月光循環：棄一張基本鬥能量，抽 {len(drawn)} 張。')
    else:
        trigger = nt.get('bench_trigger')
        if not trigger or trigger != {'cid':cid, 'slot':slot, 'turn':nt['turn']}:
            raise ValueError('殺手鐧捕捉只能在自己的回合從手牌放入備戰區的當下使用。')
        if used.get('killer'): raise ValueError('本回合已使用名稱含殺手鐧的特性。')
        validate_search_catalogue(state, 'meow_catch')
        if not nt['deck_order']: raise ValueError('牌庫為空，不能使用此檢索。')
        nt.pop('bench_trigger', None)
        nt.setdefault('abilities_used', {})['killer'] = True
        nt['pending_search'] = {'key':'meow_catch', 'name':'殺手鐧捕捉'}
        core.log(new, '使用殺手鐧捕捉，請從牌庫選支援者，然後重洗。')
    new.validate()
    return new
