from html import escape
from .result_presentation import percent
from .adaptive_presentation import flow_text
from .result_visibility import positive,rate,EMPTY,display_name


def table(method):
    orders=[report for report in method.get('orders',[]) if positive(report)]
    if not orders:return ''
    parts=['<table width="100%" border="1" cellpadding="5" cellspacing="0"><tr bgcolor="#243b56"><td>順序</td><td>最後仍持有</td><td>本回合已使用</td></tr>']
    for report in orders:
        parts.append('<tr><td>'+escape(report['title'])+'</td><td><b>'+rate(report['held_probability'])+'</b></td><td>'+rate(report['used_probability'])+'</td></tr>')
    parts.append('</table>')
    if len(orders)<2:return display_name(''.join(parts))
    comp=method.get('order_comparison',{})
    diff=comp.get('difference',0)*100;lo,hi=comp.get('confidence',[0,0])
    if diff==0:message='兩種順序在本次試算的整體達成率相同。'
    else:
        title=orders[0]['title'] if diff>0 else orders[1]['title']
        message=f'整體達成率（持有或已使用）估計較高：{title}，相差 {abs(diff):.2f} 個百分點。'
    if not comp.get('clear_difference'):message+=' 抽樣誤差範圍仍包含相同機率，目前沒有明確差異。'
    use_best=max(orders,key=lambda report:report['used_probability'])
    if use_best['used_probability']>min(report['used_probability'] for report in orders):
        message+=' 若只比較本回合實際使用目標，'+use_best['title']+'的估計較高（'+percent(use_best['used_probability'])+'）。'
    parts.append('<p>'+escape(message)+f'<br>特性優先減支援者優先的差值95%抽樣區間：{lo*100:+.2f}～{hi*100:+.2f} 個百分點。</p>')
    return display_name(''.join(parts))


def summary(result):
    parts=['<html><body style="color:#dfebf8;">']
    visible=False
    for plan in result['overall']['plans']:
        if not positive(plan):continue
        visible=True
        parts.append('<p style="color:#91e6d8;margin:2px 0;"><b>'+escape(plan['title'])+'</b></p>')
        parts.append(table(plan))
    from .branch_presentation import fragment
    branches=fragment(result)
    if branches:parts.append(branches);visible=True
    for target in result.get('targets',[]):
        for method in target['methods']:
            if positive(method):
                visible=True
                parts.append('<p><b>'+escape(target['name']+'｜'+method['title'])+'</b></p>'+table(method))
    if not visible:parts.append('<p>'+EMPTY+'</p>')
    parts.append('</body></html>')
    return display_name(''.join(parts))


def steps(method):
    orders=method.get('orders',[])
    return display_name('\n\n'.join(report['title']+'\n'+flow_text(report.get('branches',{})) for report in orders if positive(report)) if orders else flow_text(method.get('branches',{})))
