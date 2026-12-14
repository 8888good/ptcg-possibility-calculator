"""Display the predeclared procedure directly with its own end-hand rate."""
from html import escape
from .result_presentation import percent, frequency
from .adaptive_presentation import branch_text, flow_text
from .order_presentation import table as order_table, steps as order_steps


def summary(state,targets,result):
    goals = '；'.join('／'.join(state.deck.cards[cid].name for cid in sorted(t.ids))+f' {t.count} 張' for t in targets)
    relation = '要同時保留' if result['mode']=='AND' else '保留任一項即可'
    cells = []
    for index,plan in enumerate(result['plans']):
        instructions = plan['instructions']
        # Always show the mandatory Meow step; full conditional rules are in
        # the instructions tab and are fixed before any trial is sampled.
        if plan['id']=='with_meow':
            brief = [plan['entry'],'依序找支援者：'+plan['search_order']+'；都沒有則不拿牌。',
                     '接著採用做法A的規則；目標湊齊就停手並保留。']
        elif plan['id']=='without_meow':
            brief = ['全程不發動喵喵ex 檢索。','依目前牌況選擇回收、檢索、特性、補場或支援者；每步後重新評估。',
                     '每步後重新檢查；目標湊齊就停手並保留。']
        else:
            brief = instructions
        steps = ''.join('<li>'+escape(text)+'</li>' for text in brief)
        if plan['available']:
            value = percent(plan['probability'])
            explanation = frequency(plan['probability'],result['effects'])
        else:
            value = '目前無法照做'
            explanation = plan['reason']
        cells.append('<td width="49%" valign="top" bgcolor="#1c3049" style="padding:10px;">'
                     f'<p><b>做法 {chr(65+index)}：{escape(plan["title"])}</b></p>'
                     f'<ol>{steps}</ol>'
                     '<p>成功：結束時持有，或本回合已使用：</p>'
                     f'<p style="font-size:28px;color:#91e6d8;"><b>{value}</b></p>'
                     f'<p>{escape(explanation)}</p>'+order_table(plan)+'</td>')
        if result.get('supporter_goals') and plan['available']:
            cells[-1] = cells[-1][:-5]+'<p>整體目標達成且仍有支援者次數：'+percent(plan['supporter_slot_probability'])+'</p></td>'
    return ('<html><body style="color:#dfebf8;">'
            f'<p><b>{escape(result["checkpoint"])}</b><br>{relation}：{escape(goals)}</p>'
            '<table width="100%" cellspacing="5" cellpadding="8"><tr>'+''.join(cells)+'</tr></table>'
            '<p>兩個百分比各自對應上方的做法，不混在一起，也不相加。完整規則見「規則說明」。</p>'
            '<p>不加入下回合抽牌或效果；對手回合造成的手牌變動不模擬。這是目標達成機率，不是勝率。</p></body></html>')


def instructions(result):
    lines = []
    for index,plan in enumerate(result['plans']):
        lines += [f'做法 {chr(65+index)}：{plan["title"]}']
        if not plan['available']:
            lines += ['目前無法照做：'+plan['reason'],'']
            continue
        lines.append(order_steps(plan) if result['effects'] else '不執行其他操作，檢查目前持有或本回合已使用紀錄。')
        lines.append('')
    return '\n'.join(lines)


def details(result):
    lines = ['事件：操作完成時持有或本回合已使用目標卡', '時間：'+result['checkpoint'],
             '下回合自然抽牌：0 張；下回合效果：不使用', '方法：'+result['method'],'']
    for plan in result['plans']:
        lines.append(plan['title'])
        if not plan['available']:
            lines += ['未試算：'+plan['reason'],'']
            continue
        lines.append(f'符合目標 {plan["successes"]}/{plan["denominator"]} 次；機率 {percent(plan["probability"])}')
        if plan['confidence']:
            lo,hi = plan['confidence']
            lines.append(f'95%抽樣區間：{lo:.2%}～{hi:.2%}')
        lines.append(f'實際使用喵喵ex 特性：{plan["meow_uses"]}/{plan["denominator"]} 次')
        lines.append(branch_text(plan.get('branches',{})))
        if plan.get('limited_trials'):
            lines.append(f'有 {plan["limited_trials"]} 次試驗達操作上限，結果可能偏低。')
        for i,example in enumerate(plan['examples'],1):
            lines.append(f'第 {i} 次試驗（依抽樣順序展示，不篩選成功）：'+('符合目標' if example['success'] else '未符合目標'))
            lines.extend('  '+step['text'] for step in example['steps'])
            lines.extend(f'  {g["names"]}：持有 {g["held"]} 張，已用 {g.get("used",0)} 張，去重達成 {g.get("achieved",g["held"])}/{g["required"]} 張' for g in example['goals'])
        lines.append('')
    lines += result['warnings']
    lines += ['未納入的其他卡文：'+('、'.join(result['unsupported']) or '無'),result.get('assumptions','不使用卡牌效果，只檢查現有手牌。')]
    return '\n'.join(lines)
