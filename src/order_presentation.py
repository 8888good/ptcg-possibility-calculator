from html import escape
from .result_presentation import percent
from .adaptive_presentation import flow_text


def table(method):
    orders=method.get('orders',[])
    if not orders:return '<p>沒有可比較的順序。</p>'
    parts=['<table width="100%" border="1" cellpadding="5" cellspacing="0"><tr bgcolor="#243b56"><td>順序</td><td>持有或已使用</td><td>最後仍持有</td><td>本回合已使用</td></tr>']
    for report in orders:
        parts.append('<tr><td>'+escape(report['title'])+'</td><td><b>'+percent(report['probability'])+'</b></td><td>'+percent(report['held_probability'])+'</td><td>'+percent(report['used_probability'])+'</td></tr>')
    parts.append('</table>')
    comp=method.get('order_comparison',{})
    diff=comp.get('difference',0)*100;lo,hi=comp.get('confidence',[0,0])
    if diff==0:message='兩種順序在本次試算的成功率相同。'
    else:
        title=orders[0]['title'] if diff>0 else orders[1]['title']
        message=f'本次估計較高：{title}，相差 {abs(diff):.2f} 個百分點。'
    if not comp.get('clear_difference'):message+=' 抽樣誤差範圍仍包含相同機率，目前沒有明確差異。'
    use_best=max(orders,key=lambda report:report['used_probability'])
    if use_best['used_probability']>min(report['used_probability'] for report in orders):
        message+=' 若只比較本回合實際使用目標，'+use_best['title']+'的估計較高（'+percent(use_best['used_probability'])+'）。'
    parts.append('<p>'+escape(message)+f'<br>特性優先減支援者優先的差值95%抽樣區間：{lo*100:+.2f}～{hi*100:+.2f} 個百分點。</p>')
    return ''.join(parts)


def summary(result):
    parts=['<html><body style="color:#dfebf8;">']
    for plan in result['overall']['plans']:
        parts.append('<p style="color:#91e6d8;margin:2px 0;"><b>'+escape(plan['title'])+'</b></p>')
        parts.append(table(plan) if plan['available'] else '<p>'+escape(plan['reason'])+'</p>')
    for target in result.get('targets',[]):
        for method in target['methods']:
            if method['available']:
                parts.append('<p><b>'+escape(target['name']+'｜'+method['title'])+'</b></p>'+table(method))
    parts.append('<p>起始抽樣牌局相同，分別完整執行兩種優先策略；不逐次挑贏的結果。僅在合法可用時優先，喵喵入場的即時觸發須立即處理。這是兩套順序策略的比較，尚非所有行動排列的最佳解。</p></body></html>')
    return ''.join(parts)


def steps(method):
    return '\n\n'.join(report['title']+'\n'+flow_text(report.get('branches',{})) for report in method.get('orders',[])) or flow_text(method.get('branches',{}))
