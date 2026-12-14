from html import escape
from .result_presentation import percent
from .result_visibility import positive


def branch_title(branch):
    if branch['id']==1:return branch['title']
    needed=branch.get('setup_required_successes')
    successes=branch['successes']
    if needed is None:moon='月光循環（條件不足時先補齊）'
    elif needed==0:moon='使用月光循環'
    elif needed==successes:moon='補齊條件後使用月光循環'
    else:moon='使用月光循環（條件不足時先補齊）'
    if branch['id']==2:return '莉莉艾未取得 → '+moon+' → 抽牌／檢索取得'
    if branch['id']==3:return moon+' → 抽牌／檢索取得'
    return moon+'未取得 → 莉莉艾抽牌／檢索取得'


def fragment(result):
    parts=[]
    for target in result.get('targets',[]):
        report=target.get('four_branches')
        if not report:continue
        branches=[branch for branch in report['branches'] if positive(branch)]
        if not branches:continue
        parts.append('<p><b>'+escape(target['name'])+'｜成功分支明細</b></p>')
        n=report['samples']
        parts.append('<table width="100%" border="1" cellpadding="6" cellspacing="0"><tr bgcolor="#243b56"><td>分支</td><td>成功條件</td><td>占全部試驗</td></tr>')
        for index,branch in enumerate(branches,1):
            parts.append(f'<tr><td>分支{index}</td><td>'+escape(branch_title(branch))+'</td><td><b>'+percent(branch['probability'])+f'</b><br>{branch["successes"]}/{n}</td></tr>')
        parts.append('</table>')
    return ''.join(parts)
