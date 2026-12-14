"""Readable, exact, finite sequences, distinct from broad acquisition policies."""
from html import escape
from .result_presentation import percent
from .models import BOARD_SLOTS


def summary(result):
    blocks = ['<html><body style="color:#dfebf8;"><p><b>具體路線：逐步操作後的精確機率</b><br>包含所需寶可夢可能在獎賞卡內的情況，不加入其他抽牌或下回合抽牌。</p>']
    any_routes = False
    for target in result.get('targets',[]):
        routes = target.get('explicit_routes',[])
        if not routes: continue
        any_routes = True
        blocks.append('<p style="font-size:16px;color:#91e6d8;"><b>目標：'+escape(target['name'])+f' {target["required"]} 張</b></p>')
        blocks.append('<table width="100%" cellspacing="6" cellpadding="9"><tr>')
        for index,route in enumerate(routes,1):
            blocks.append('<td width="49%" valign="top" bgcolor="#1c3049">')
            blocks.append(f'<p><b>路線 {index}｜{escape(route["title"])}</b></p>')
            if not route['available']:
                blocks.append('<p>目前無法照做：'+escape(route['reason'])+'</p></td>')
                continue
            if route['id']=='ultra_meow_supporter':
                # Costs are already rendered in the full first instruction.
                brief = [route['instructions'][0],f'抓喵喵ex 放到{BOARD_SLOTS[route["slot"]]}，立即使用特性。',
                         '檢索目標支援者並保留；不追加其他效果。']
            else:
                brief = ['用1張戰鬥鑼抓月石並重洗。',f'把月石放到{BOARD_SLOTS[route["slot"]]}（太陽岩已在場）。',
                         f'棄1張基本鬥能量，月光循環抽{route["draws"]}張並保留目標。']
            blocks.append('<ol>'+''.join('<li>'+escape(text)+'</li>' for text in brief)+'</ol>')
            value = route['playable_probability'] if route['playability_verified'] else route['supporter_slot_probability']
            label = '上手且本回合能開1張' if route['playability_verified'] else '拿到且本回合仍有支援者次數'
            explanation = '<br>'+escape(route['supporter_note']) if value==0 and route['probability']>0 else ''
            blocks.append(f'<p><b>{label}：</b><br><span style="font-size:25px;color:#91e6d8;"><b>{value:.4%}</b></span><br>只看留在手上：{route["probability"]:.4%}{explanation}</p></td>')
        blocks.append('</tr></table>')
    if not any_routes: blocks.append('<p>此目標沒有目前已提供的具體路線；請看一般抽牌／檢索結果與搭配使用。</p>')
    blocks.append('<p>兩條路線各自從原場面開始，不是接著做，百分比不能相加。完整代價、步驟與使用條件見「操作步驟」。精確計算已包含未知獎賞，沒有抽樣誤差。</p></body></html>')
    return ''.join(blocks)


def text(result):
    lines = ['具體路線的精確計算（與抽牌／檢索政策試算分開）']
    for target in result.get('targets',[]):
        for route in target.get('explicit_routes',[]):
            lines.append(target['name']+'｜'+route['title'])
            if not route['available']:
                lines.append('不可用：'+route['reason'])
                continue
            lines.extend(f'{i}. {step}' for i,step in enumerate(route['instructions'],1))
            lines.append(f'留手機率：{route["probability"]:.6%}，精確分數 {route["exact_fraction"]}')
            lines.append(f'所需寶可夢可在牌庫中找到的機率：{route["prerequisites_probability"]:.6%}')
            if route['playable_probability'] is not None:
                lines.append(f'上手且本回合可使用：{route["playable_probability"]:.6%}')
            else:
                lines.append('僅判斷支援者次數；其他卡文條件未完整模擬。')
            lines.append(route['supporter_note'])
            lines.append('')
    return '\n'.join(lines)
