"""Observed successful rollout examples, never instructions based on a saved deck."""
from collections import Counter
from .models import BOARD_SLOTS
from .advanced_effects import top_pokemon, ability_key
from .auto_support import template

PHASES = {'current': '本回合', 'next_start': '下回合開始', 'next_end': '下回合'}


def card_rows(state, counts):
    return [{'card_id': cid, 'name': state.deck.cards[cid].name, 'count': q}
            for cid, q in sorted(counts.items()) if q > 0]


def names(rows):
    return '、'.join(f'{r["name"]} ×{r["count"]}' for r in rows) or '無'


def draw_step(state, drawn, phase, natural=False):
    rows = card_rows(state, Counter(drawn))
    action = '自然抽牌' if natural else '其他來源抽牌'
    return {'phase': phase, 'kind': 'draw', 'drawn': rows,
            'text': f'{PHASES[phase]}：{action} {len(drawn)} 張；本次抽到 {names(rows)}。',
            'group': (phase, action, len(drawn))}


def action_step(before, after, action, phase):
    kind, source, argument = action
    step = {'phase': phase, 'kind': kind, 'cost': [], 'gained': [], 'drawn': []}
    hand_before = Counter(before.zones['hand'])
    hand_after = Counter(after.zones['hand'])
    cost = Counter()
    if kind == 'place':
        step.update(card_id=source, name=before.deck.cards[source].name, destination=argument)
        detail = f'將手牌的「{step["name"]}」放入{BOARD_SLOTS[argument]}。'
    elif kind == 'ability':
        cid = top_pokemon(before, source)
        key = ability_key(before.deck.cards[cid])
        step.update(card_id=cid, name=before.deck.cards[cid].name, slot=source)
        if key=='shared_draw':
            from .shared_effects import binding
            cost.update(argument or {});drawn=hand_after.copy();drawn.subtract(hand_before);drawn.update(cost)
            step['drawn']=card_rows(after,drawn)
            expense=f'棄掉 {names(card_rows(before,cost))}，' if cost else ''
            detail=f'使用{BOARD_SLOTS[source]}「{step["name"]}」的{binding(before.deck.cards[cid])["ability_name"]}；{expense}抽{sum(r["count"] for r in step["drawn"])}張。'
        elif key in {'teal_dance','flip_script'}:
            from .zone_effects import spec as zone_spec
            drawn=hand_after.copy();drawn.subtract(hand_before)
            if key=='teal_dance':
                drawn.update(argument if isinstance(argument,dict) else {argument:zone_spec(before.deck.cards[cid])['attach_count']})
            step['drawn']=card_rows(after,drawn)
            detail=(f'將{zone_spec(before.deck.cards[cid])["attach_count"]}張基本{zone_spec(before.deck.cards[cid])["energy_type"]}能量從手牌附到這隻寶可夢，' if key=='teal_dance' else '')+'使用'+('碧草之舞' if key=='teal_dance' else '扭轉乾坤')+f'抽{sum(r["count"] for r in step["drawn"])}張，本次抽到 '+names(step['drawn'])+'。'
        elif key == 'moon_cycle':
            cost[argument] = 1
            drawn = hand_after.copy()
            drawn.subtract(hand_before)
            drawn.update(cost)
            step['drawn'] = card_rows(after, drawn)
            detail = f'使用{BOARD_SLOTS[source]}「{step["name"]}」的月光循環；棄掉 {names(card_rows(before, cost))}，抽 {sum(r["count"] for r in step["drawn"])} 張，本次抽到 {names(step["drawn"])}。'
        else:
            gained = hand_after-hand_before
            step['gained'] = card_rows(after, gained)
            detail = f'立即使用「{step["name"]}」的殺手鐧捕捉；檢索 {names(step["gained"])}，重洗牌庫。'
    else:
        step.update(card_id=source, name=before.deck.cards[source].name)
        from .zone_effects import spec as zone_spec
        zs=zone_spec(before.deck.cards[source])
        if zs and zs['zone']!='ability':
            gained=hand_after.copy();gained.subtract(hand_before);gained[source]+=1
            step['gained']=card_rows(after,gained)
            if zs['key']=='zone_stamp':
                step['drawn']=card_rows(after,hand_after);step['returned_hand_count']=sum(hand_before.values())-1
                detail=f'使用「{step["name"]}」；自己的其餘手牌洗回後抽{sum(hand_after.values())}張，本次抽到 '+names(step['drawn'])+'。'
            else:detail=f'使用「{step["name"]}」；'+(f'查看牌庫上方最多{zs["look_count"]}張後，' if zs['zone']=='deck_top' else '')+('從棄牌區回收 ' if zs['zone']=='discard' else '從牌庫檢索 ')+names(step['gained'])+'。'
        elif kind=='goal_supporter':
            detail=f'使用支援者「{step["name"]}」；對手的可選擇備戰條件依設定視為成立，記錄本回合已使用。'
        elif kind in {'supporter','item_draw'} and (spec:=template(before.deck.cards[source])) and spec['key'] in {'auto_draw','auto_shuffle_draw'}:
            drawn=hand_after.copy()
            if spec['key']=='auto_draw' and spec.get('hand_action')!='discard':
                drawn.subtract(hand_before);drawn[source]+=1
                if isinstance(argument,dict):cost.update(argument);drawn.update(cost)
            step['drawn']=card_rows(after,drawn)
            if spec['key']=='auto_shuffle_draw':step['returned_hand_count']=sum(hand_before.values())-1
            if spec.get('hand_action')=='discard':
                cost=hand_before.copy();cost[source]-=1
                step['discarded_hand_count']=sum(cost.values())
            prefix='將其餘手牌全部丟棄，' if spec.get('hand_action')=='discard' else '將其餘手牌洗回，' if spec['key']=='auto_shuffle_draw' else ''
            detail=f'使用'+('支援者' if spec['supporter'] else '物品')+f'「{step["name"]}」；{prefix}抽 {sum(r["count"] for r in step["drawn"])} 張，本次抽到 {names(step["drawn"])}。'
        elif kind == 'supporter':
            step['drawn'] = card_rows(after, hand_after)
            step['returned_hand_count'] = sum(hand_before.values())-1
            detail = f'使用支援者「{step["name"]}」；將其餘 {step["returned_hand_count"]} 張手牌洗回，抽 {sum(hand_after.values())} 張，本次抽到 {names(step["drawn"])}。'
        else:
            if kind == 'search':
                cost.update(argument)
            gained = hand_after.copy()
            gained.subtract(hand_before)
            gained.update(cost)
            gained[source] += 1  # the played item is consumed, not a draw
            step['gained'] = card_rows(after, gained)
            expense = f'另外棄掉 {names(card_rows(before, cost))}；' if cost else ''
            verb = '從棄牌堆回收' if kind == 'recover' else '從牌庫檢索'
            detail = f'使用「{step["name"]}」；{expense}{verb} {names(step["gained"])}。'
    step['cost'] = card_rows(before, cost)
    step['text'] = PHASES[phase]+'：'+detail
    # Group by decisions and search/recovery selections, not random draw results.
    step['group'] = (phase, kind, step.get('card_id'), step.get('destination'),
                     tuple((r['card_id'], r['count']) for r in step['cost']),
                     tuple((r['card_id'], r['count']) for r in step['gained']),
                     sum(r['count'] for r in step['drawn']))
    return step


def successful_route(state, targets, trace):
    steps = list(trace) or [{'phase':'current', 'kind':'already_in_hand',
                            'text':'目前手牌已符合目標，不需額外使用卡牌。',
                            'group':('current','already_in_hand')}]
    goals = []
    for target in targets:
        rows = card_rows(state, {cid: state.zones['hand'].get(cid, 0) for cid in target.ids})
        count = sum(r['count'] for r in rows)
        goals.append({'required':target.count, 'held':count, 'satisfied':count >= target.count,
                      'cards':rows, 'names':'／'.join(state.deck.cards[cid].name for cid in sorted(target.ids))})
    return {'steps':steps, 'goals':goals}


class RouteCollector:
    def __init__(self):
        self.groups = {key:{} for key in ('current','next_start','next_end','next_given_failure')}

    def add(self, horizon, route):
        key = tuple(step['group'] for step in route['steps'])
        groups = self.groups[horizon]
        if key not in groups:
            groups[key] = {'count':0, 'route':route}
        groups[key]['count'] += 1

    def report(self, samples, failures, limit=3):
        result = {}
        for horizon, groups in self.groups.items():
            denominator = failures if horizon == 'next_given_failure' else samples
            total = sum(g['count'] for g in groups.values())
            examples = []
            for group in sorted(groups.values(), key=lambda g: -g['count'])[:limit]:
                route = group['route']
                examples.append({'count':group['count'], 'probability':group['count']/denominator,
                                 'share_of_successes':group['count']/total,
                                 'steps':[{k:v for k,v in step.items() if k != 'group'} for step in route['steps']],
                                 'goals':route['goals']})
            result[horizon] = {'examples':examples, 'total_successes':total, 'denominator':denominator,
                               'other_successes':total-sum(r['count'] for r in examples)}
        return result


def format_methods(result):
    labels = {'current':'本回合結束前', 'next_start':'下回合自然抽牌後（累積）',
              'next_end':'下回合結束前（累積）', 'next_given_failure':'本回合未達成後，下回合成功'}
    if 'routes' not in result:
        methods = result['draw_methods']
        lines = ['純抽牌的達成方式', '', '只使用抽牌，不發動物品、支援者或特性。',
                 '條件關係：'+('全部條件同時符合（AND）' if methods['relation'] == 'AND' else '任一條件符合即可（OR）'), '']
        for i, requirement in enumerate(methods['requirements'], 1):
            lines.append(f'條件 {i}：{requirement["names"]}；手牌已有 {requirement["held"]} 張，需要 {requirement["required"]} 張，尚缺 {requirement["missing"]} 張。')
        lines += ['', '抽牌步驟：']
        for horizon, draws in methods['plans'].items():
            if draws is None:
                lines.append(labels[horizon]+'：牌庫不足，無法完成指定抽牌計畫。')
            elif draws == 0:
                lines.append(labels[horizon]+'：不再抽牌，僅檢查目前手牌是否符合條件。')
            else:
                lines.append(f'{labels[horizon]}：從現在起累積抽 {draws} 張，補足上述條件。機率 {result[horizon]:.4%}。')
        lines += ['', '下回合自然抽的一張已包含在累積張數。各條件可含替代版本；同一張卡可同時符合重疊條件，尚缺張數不能直接相加。',
                  '這是成功所需條件，不表示一定能抽到；沒有預先指定或顯示實際隱藏牌序。']
        return '\n'.join(lines)
    lines = ['達成方式：成功模擬例子', result['routes_note'], '']
    for horizon, summary in result['routes'].items():
        lines.append(labels[horizon])
        if not summary['denominator']:
            lines += ['本回合已全部成功，沒有失敗樣本可供條件分析。', '']
            continue
        if not summary['examples']:
            lines += ['本次模擬沒有成功樣本；未找到達成方式，不表示真實機率必為零。', '']
            continue
        denominator_name = '本回合失敗樣本' if horizon == 'next_given_failure' else '全部試驗'
        for index, example in enumerate(summary['examples'], 1):
            lines.append(f'方式 {index}：此類成功 {example["count"]}/{summary["denominator"]} 次，占{denominator_name} {example["probability"]:.2%}（占此時點成功樣本 {example["share_of_successes"]:.2%}）。')
            for i, step in enumerate(example['steps'], 1):
                lines.append(f'  {i}. {step["text"]}')
            for i, goal in enumerate(example['goals'], 1):
                lines.append(f'  條件 {i}「{goal["names"]}」：手牌 {goal["held"]}/{goal["required"]} 張，'+('符合' if goal['satisfied'] else '未符合')+'。')
            lines.append('')
        if summary['other_successes']:
            lines.append(f'另有 {summary["other_successes"]} 次成功樣本屬其他行動組合，未逐一列出。')
        lines.append('')
    return '\n'.join(lines)


def preview_method(result):
    for key in ('current','next_end'):
        examples = result['routes'][key]['examples']
        if examples:
            steps = examples[0]['steps']
            brief = ' → '.join(step['text'] for step in steps[:3])
            return '達成方式例：'+brief+(' ……' if len(steps) > 3 else '')+'\n完整步驟與其他方式見「達成方式」頁籤。'
    return '本次模擬未找到成功方式，詳見「達成方式」頁籤。'
