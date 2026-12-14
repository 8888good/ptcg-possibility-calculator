from html import escape
from .result_presentation import percent
from .adaptive_presentation import flow_text
from .result_visibility import positive,rate,EMPTY,display_name


def visible_orders(method):
    orders=[report for report in method.get('orders',[]) if positive(report)]
    if len(orders)<2:return orders
    # Equal percentages alone do not prove that the operations are the same.
    # Merge only complete, identical operation trees and outcome counters.
    def complete(report):
        tree=report.get('branches',{})
        return ('routes' in tree and not tree.get('omitted_routes') and not tree.get('omitted_nodes')
                and not any(node.get('omitted_outcomes') for node in tree.get('nodes',[])))
    keys=('successes','denominator','held_successes','used_successes','slot_successes',
          'meow_uses','limited_trials','supporter_blockers','branches')
    same_fingerprint=(bool(orders[0].get('execution_fingerprint')) and all(
        report.get('execution_fingerprint')==orders[0]['execution_fingerprint'] for report in orders[1:]))
    complete_match=not any(report.get('execution_fingerprint') for report in orders) and all(complete(report) for report in orders) and all(
        all(report.get(key)==orders[0].get(key) for key in keys) for report in orders[1:])
    if same_fingerprint or complete_match:
        return [{**orders[0],'title':route_label(orders[0]),'merged_order':True}]
    return orders


def route_label(report):
    routes=report.get('branches',{}).get('routes',[])
    texts=[step['text'] for route in routes for step in route['steps']]
    moon=any('月光循環' in text for text in texts)
    meow=any('殺手鐧捕捉' in text for text in texts)
    supporter=any('使用支援者' in text for text in texts)
    if moon and not supporter:
        prepared=any(any('從牌庫檢索' in step['text'] or '放入備戰' in step['text']
                         for step in route['steps'][:next((i for i,s in enumerate(route['steps']) if '月光循環' in s['text']),0)])
                     for route in routes)
        title='補齊條件後使用月光循環' if prepared else '使用月光循環'
        return title+'，再用喵喵ex檢索' if meow else title
    if meow and not supporter:return '使用喵喵ex檢索'
    return '依目前牌況操作' if texts else '保留目前手牌'


def table(method):
    orders=visible_orders(method)
    if not orders:return ''
    label='做法' if len(orders)==1 else '順序'
    parts=['<table width="100%" border="1" cellpadding="5" cellspacing="0"><tr bgcolor="#243b56"><td>'+label+'</td><td>最後仍持有</td><td>本回合已使用</td></tr>']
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
    orders=visible_orders(method)
    if len(orders)==1:return flow_text(orders[0].get('branches',{}))
    return display_name('\n\n'.join(report['title']+'\n'+flow_text(report.get('branches',{})) for report in orders if positive(report)) if orders else flow_text(method.get('branches',{})))
