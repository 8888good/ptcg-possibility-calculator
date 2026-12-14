"""Type-specific views that distinguish acquisition from supporter allowance."""
from html import escape
from .result_presentation import percent
from .holding_presentation import summary as combined_summary, instructions as combined_instructions, details as combined_details
from .adaptive_presentation import branch_text, flow_text
from .order_presentation import steps as order_steps


def summary(state,targets,result):
    if not result['effects']:
        return combined_summary(state,targets,result['overall'])
    lines = ['<html><body style="color:#dfebf8;">',
             '<p><b>'+escape(result['checkpoint'])+'</b><br>抽牌、檢索分開試算；不加入下回合抽牌。</p>']
    for index,target in enumerate(result['targets'],1):
        lines.append(f'<p style="color:#91e6d8;font-size:16px;"><b>條件 {index}｜{escape("／".join(target["types"]))}：{escape(target["name"])}</b></p>')
        lines.append(f'<p>需要 {target["required"]} 張，目前手牌 {target["held"]} 張。</p>')
        if target['has_supporters'] and not target['supporter_target']:
            lines.append('<p>此條件混合不同種類；若要單獨看支援者使用次數，請將支援者另設條件。</p>')
        if target['supporter_target']:
            lines.append('<p><b>目前支援者次數：</b>'+escape(result['initial_supporter_slot']['reason'])+'</p>')
        if target['already_satisfied']:
            lines.append('<p style="font-size:22px;">已持有或本回合已使用，目標已達成，不必再抽或檢索。</p>')
            continue
        extra = '<td>上手且本回合仍有支援者次數</td>' if target['supporter_target'] else ''
        lines.append('<table width="100%" cellspacing="0" cellpadding="8" border="1" style="border-color:#34465e;">'
                     '<tr bgcolor="#243b56"><td>取得方式</td><td>持有或本回合已使用</td>'+extra+'</tr>')
        unavailable_notes = []
        for method in target['methods']:
            if target['supporter_target'] and not method['available'] and not method['sources']:
                unavailable_notes.append(method['title']+'：'+method['reason'])
                continue
            value = percent(method['probability']) if method['available'] else ('不可用' if method['sources'] else '未支援')
            title = '靠抽牌（不使用喵喵ex）' if method['id']=='draw_only' and target['supporter_target'] else method['title']
            label = escape(title)
            if method['sources']:
                label += '<br><span style="font-size:11px;color:#9fb3cc;">支援：'+escape('、'.join(method['sources']))+'</span>'
            slot = ''
            if target['supporter_target']:
                slot = '<td>'+ (percent(method['supporter_slot_probability']) if method['available'] else '—')+'</td>'
                if method['supporter_blockers']:
                    if method['slot_successes']:
                        blocked_rate = (method['successes']-method['slot_successes'])/method['denominator']
                        note = '另有 '+percent(blocked_rate)+' 上手但次數受限'
                    else:
                        note = '不能使用：'+'、'.join(method['supporter_blockers'])
                    slot = slot[:-5]+'<br><span style="font-size:11px;">'+escape(note)+'</span></td>'
            lines.append('<tr><td>'+label+'</td><td style="color:#91e6d8;font-size:22px;"><b>'+value+'</b></td>'+slot+'</tr>')
            if not method['available']:
                columns = 3 if target['supporter_target'] else 2
                lines.append(f'<tr><td colspan="{columns}" style="color:#9fb3cc;font-size:12px;">'+escape(method['reason'])+'</td></tr>')
        lines.append('</table>')
        if unavailable_notes:
            lines.append('<p style="font-size:11px;color:#9fb3cc;">'+escape('；'.join(unavailable_notes))+'</p>')
        if target['supporter_target']:
            lines.append('<p>右欄只統計「仍持有且次數可用」；已使用目標支援者仍算成功，另見順序比較的「本回合已使用」。對手場面等外部使用條件依設定一律視為成立。</p>')
    lines += ['<p>以上為試算估計，各做法不能相加。每個條件獨立計算；真正搭配抽牌、檢索及回收時，請看「搭配使用」。</p>',
              '<p>尚未支援的檢索不代表實體卡池不存在該方式。詳細步驟、代價及未納入卡文可在其他頁籤查看。</p></body></html>']
    return ''.join(lines)


def instructions(result):
    if not result['effects']:
        return combined_instructions(result['overall'])
    lines = ['搭配使用',combined_instructions(result['overall']),'','單獨抽牌／檢索的操作','']
    for i,target in enumerate(result['targets'],1):
        lines.append(f'條件 {i}：{target["name"]}（'+ '／'.join(target['types'])+'）')
        for method in target['methods']:
            lines.append(method['title'])
            if not method['available']:
                lines += [method['reason'],'']
                continue
            lines += [order_steps(method),'']
    return '\n'.join(lines)


def rules(result):
    overall=result['overall']
    lines=['計算時點：'+result['checkpoint'],
           '成功為操作結束時仍持有，或本回合已合法打出／使用關鍵卡。只曾拿到、用作棄牌代價、洗回後沒有再取得，都不算。合法放置寶可夢或其他卡牌算打出；單純移動或發動場上特性不重複算打出。',
           '每張實體副本去重：同一張用過又回收到手上，只計一次。',
           '不加入下回合抽牌或效果。支援者次數與喵喵做法分開計算。',
           '操作步驟依當下牌況改變；取得新牌後重新選擇，不是固定步驟。',
           '操作頁把相同開場合併，接著列出連貫的後續路線；每個後續從同一個分岔點接續，不依編號全部執行。',
           '操作頁最多展開8種代表後續，包含成功及失敗；詳細牌況與分支次數請看「詳細數據」。',
           '所有試驗都納入機率，並非只算畫面展開的路線；分支不能相加或相乘。',
           '兩種順序使用相同起始抽樣，分別完整執行後比較；估計較高者不是逐次挑成功結果，也不是所有行動排列的最佳解。',
           '依使用者要求，對手場面等外部使用條件一律視為成立；自身先後攻、使用次數、代價與已支援卡文仍須符合。',
           '目前依已支援效果選擇操作，尚非完整最佳策略搜尋。','']
    for plan in overall['plans']:
        lines += [plan['title'],*plan['instructions'],'']
        report=plan.get('branches',{})
        if report.get('omitted_routes'): lines.append(f'另有 {report["omitted_routes"]} 種後續未展開。')
    for target in result.get('targets',[]):
        lines.append('目標：'+target['name'])
        for method in target['methods']:
            lines += [method['title'],*method['instructions'],'']
    lines += overall.get('warnings',[])
    lines.append(overall.get('assumptions',''))
    return '\n'.join(lines)


def details(result):
    if not result['effects']:
        return combined_details(result['overall'])
    lines = ['方法：'+result['method'],result['note'],'']
    for target in result['targets']:
        lines.append(target['name'])
        for method in target['methods']:
            lines.append(method['title'])
            if not method['available']:
                lines += ['未試算：'+method['reason'],'']
                continue
            lines.append(f'持有或已使用 {method["successes"]}/{method["denominator"]} 次；機率 {percent(method["probability"])}')
            lo,hi = method['confidence']
            lines.append(f'95%抽樣區間：{lo:.2%}～{hi:.2%}')
            lines.append(f'實際使用喵喵特性 {method["meow_uses"]} 次')
            lines.append(branch_text(method.get('branches',{})))
            if target['supporter_target']:
                lines.append('上手且仍有支援者次數：'+percent(method['supporter_slot_probability']))
                lines.append(method['supporter_note'])
                lines.extend(f'上手但受限：{reason}，{count} 次' for reason,count in method['supporter_blockers'].items())
            for i,example in enumerate(method['examples'],1):
                lines.append(f'第 {i} 次試驗（未篩選成功）：'+('符合目標' if example['success'] else '未符合目標'))
                lines += ['  '+step['text'] for step in example['steps']]
            lines.append('')
    lines += result['warnings']
    lines += ['搭配使用的整體結果：',combined_details(result['overall'])]
    return '\n'.join(lines)
