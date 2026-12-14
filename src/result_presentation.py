"""Plain-language result views; calculation and audit data stay unchanged."""
from html import escape
from .achievement import names
from .models import BOARD_SLOTS


def percent(value):
    if value is None:
        return '無法計算'
    if 0 < value < .001:
        return '低於 0.1%'
    return f'{value:.1%}' if value not in (0, 1) else f'{value:.0%}'


def frequency(value, simulated):
    if value is None:
        return '牌庫不足，無法繼續到這個時間。'
    if value == 0:
        return '這次試算沒有成功例子，不代表一定拿不到。' if simulated else '依目前條件，這個時間無法達成。'
    if value == 1:
        return '這次試算全部成功，但實際抽牌仍可能不同。' if simulated else '依目前條件，手牌一定符合目標。'
    if value < .01:
        return '拿到的機會很低，可查看達成方式嘗試其他安排。'
    return f'相同情況試 100 次，大約 {round(value*100)} 次能拿到。'


def short_step(step):
    kind = step['kind']
    if kind == 'already_in_hand':
        return '你現在的手牌已符合目標，不必再使用卡牌。'
    if kind == 'draw':
        count = sum(r['count'] for r in step['drawn'])
        return ('下回合開始，正常抽 '+str(count)+' 張。') if step['phase'] == 'next_start' else f'抽 {count} 張牌。'
    name = step.get('name', '')
    cost = names(step.get('cost', []))
    gained = names(step.get('gained', []))
    drawn = sum(r['count'] for r in step.get('drawn', []))
    if kind == 'place':
        return f'把「{name}」從手牌放到{BOARD_SLOTS[step["destination"]]}。'
    if kind == 'ability':
        if step.get('drawn'):
            return f'使用「{name}」的月光循環：丟棄 {cost}，抽 {drawn} 張。'
        return f'立刻使用「{name}」的殺手鐧捕捉，找出 {gained}。'
    if kind == 'supporter':
        return f'使用「{name}」：其餘手牌洗回牌庫，抽 {drawn} 張。'
    if kind == 'recover':
        return f'使用「{name}」，從棄牌區拿回 {gained}。'
    expense = f'先丟棄 {cost}，' if step.get('cost') else ''
    outcome = f'找出 {gained}' if step.get('gained') else '這次沒有取得卡牌'
    return f'使用「{name}」：{expense}{outcome}，重洗牌庫。'


def example_lines(example):
    lines = []
    previous_phase = None
    for i, step in enumerate(example['steps'], 1):
        if step['phase'] != previous_phase and step['phase'] == 'next_end':
            lines.append('  進入下回合後，繼續：')
        lines.append(f'{i}. {short_step(step)}')
        previous_phase = step['phase']
    obtained = [f'{g["names"]} {g["held"]} 張' for g in example['goals'] if g['satisfied']]
    lines.append('這個成功例子最後拿到：'+'、'.join(obtained)+'。')
    return lines


def format_simple_methods(result):
    if 'routes' not in result:
        lines = ['只看正常抽牌', '', '這個模式不使用物品、支援者或寶可夢特性。',
                 '這回合：只檢查目前手牌。', '下回合：正常抽 1 張，再檢查手牌。', '']
        for goal in result['draw_methods']['requirements']:
            lines.append(f'「{goal["names"]}」需要 {goal["required"]} 張，現在有 {goal["held"]} 張，還缺 {goal["missing"]} 張。')
        return '\n'.join(lines)
    lines = ['可以怎麼拿到關鍵牌？', '以下是試算成功的例子；抽到的牌會變，照做不保證成功。', '']
    for label, key in (('這回合可以參考的做法', 'current'), ('如果這回合還沒拿到，下回合可以參考的做法', 'next_given_failure')):
        lines += [label]
        examples = result['routes'][key]['examples']
        if not examples:
            if key == 'next_given_failure' and not result['routes'][key]['denominator']:
                lines.append('這次試算都在本回合成功，沒有需要等到下回合的例子。')
            else:
                lines.append('這次試算沒有找到成功做法，可嘗試調整手牌或場面後再算。')
            lines.append('')
            continue
        for i, example in enumerate(examples[:2], 1):
            lines += [f'做法 {i}', *example_lines(example), '']
    lines.append('更多試算紀錄與各種數據，請看「詳細數據」。')
    return '\n'.join(lines)


def render_summary(state, targets, result):
    simulated = 'samples' in result
    goals = '；'.join('／'.join(state.deck.cards[cid].name for cid in sorted(t.ids))+f' {t.count} 張' for t in targets)
    relation = '以下條件要全部拿到' if result['mode'] == 'AND' else '以下條件拿到任一項即可'
    held = [sum(state.zones['hand'].get(cid, 0) for cid in t.ids) >= t.count for t in targets]
    already = all(held) if result['mode'] == 'AND' else any(held)
    panels = []
    for title, key, explanation, route_key in (
        ('這回合結束前拿到', 'current', '從你現在的手牌與場面開始計算。', 'current'),
        ('最晚下回合結束前拿到', 'next_end', '包含這回合已拿到的情況。', 'next_given_failure')):
        route = result.get('routes', {}).get(route_key, {}).get('examples', [])
        way = ''
        if route:
            brief = ' → '.join(short_step(s) for s in route[0]['steps'][:2])
            way = '<p><b>成功做法例子</b><br>'+escape(brief)+(' …' if len(route[0]['steps']) > 2 else '')+'</p>'
        elif not simulated:
            way = '<p>只看目前手牌。</p>' if key == 'current' else '<p>下回合正常抽 1 張。</p>'
        message = '你目前的手牌已符合目標，不必等下一次抽牌。' if already else frequency(result[key], simulated)
        panels.append('<td width="49%" valign="top" bgcolor="#1c3049" style="padding:12px;">'
                      f'<p style="font-size:16px;"><b>{title}</b></p>'
                      f'<p style="font-size:30px;color:#91e6d8;"><b>{percent(result[key])}</b></p>'
                      f'<p>{escape(message)}<br>{explanation}</p>{way}</td>')
    note = '會自動使用已支援的物品、支援者與場上特性。這是試算估計，不保證實際抽牌結果。' if simulated else '這個模式不使用卡牌效果，只看目前手牌與下回合正常抽的 1 張。'
    return ('<html><body style="color:#dfebf8;">'
            f'<p><b>{relation}：</b>{escape(goals)}</p>'
            '<table width="100%" cellspacing="6" cellpadding="10"><tr>'+''.join(panels)+'</tr></table>'
            '<p><b>兩個數字不能相加</b>：右邊已經包含左邊的成功情況。</p>'
            '<p>切換「達成方式」查看完整出牌順序；「詳細數據」保留更多計算資訊。</p>'
            f'<p style="color:#9fb3cc;">{note}</p></body></html>')
