"""Type-specific views that distinguish acquisition from supporter allowance."""
from html import escape
from .result_presentation import percent
from .holding_presentation import summary as combined_summary, instructions as combined_instructions, details as combined_details
from .adaptive_presentation import branch_text, flow_text, simple_action_text
from .order_presentation import steps as order_steps
from .result_visibility import positive,rate,EMPTY,display_name


def summary(state,targets,result):
    if not result['effects']:
        return combined_summary(state,targets,result['overall'])
    lines = ['<html><body style="color:#dfebf8;">',
             '<p><b>'+escape(result['checkpoint'])+'</b></p>']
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
        methods=[method for method in target['methods'] if positive(method)]
        if not methods:
            message=('本次單獨抽牌／檢索沒有成功結果；請到「搭配使用」或「順序比較」查看混合操作。'
                     if any(positive(plan) for plan in result['overall']['plans']) else EMPTY)
            lines.append('<p>'+message+'</p>');continue
        extra = '<td>上手且本回合仍有支援者次數</td>' if target['supporter_target'] else ''
        lines.append('<table width="100%" cellspacing="0" cellpadding="8" border="1" style="border-color:#34465e;">'
                     '<tr bgcolor="#243b56"><td>取得方式</td><td>持有或本回合已使用</td>'+extra+'</tr>')
        unavailable_notes = []
        for method in methods:
            if target['supporter_target'] and not method['available'] and not method['sources']:
                unavailable_notes.append(method['title']+'：'+method['reason'])
                continue
            value = percent(method['probability']) if method['available'] else ('不可用' if method['sources'] else '未支援')
            title = '靠抽牌（不使用喵喵ex）' if method['id']=='draw_only' and target['supporter_target'] else method['title']
            label = escape(title)
            slot = ''
            if target['supporter_target']:
                slot = '<td>'+rate(method['supporter_slot_probability'])+'</td>'
                if method['supporter_blockers']:
                    if method['slot_successes']:
                        blocked_rate = sum(method['supporter_blockers'].values())/method['denominator']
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
    lines.append('</body></html>')
    return ''.join(lines)


def instructions(result):
    if not result['effects']:
        return combined_instructions(result['overall'])
    lines = ['搭配使用',combined_instructions(result['overall']),'','單獨抽牌／檢索的操作','']
    for i,target in enumerate(result['targets'],1):
        if not any(positive(method) for method in target['methods']):continue
        lines.append(f'條件 {i}：{target["name"]}（'+ '／'.join(target['types'])+'）')
        for method in target['methods']:
            if not positive(method):continue
            lines.append(method['title'])
            if not method['available']:
                lines += [method['reason'],'']
                continue
            lines += [order_steps(method),'']
    return display_name('\n'.join(lines))


def rules(result):
    overall=result['overall']
    ko=result.get('turn_conditions',{}).get('own_knocked_out_last_turn',False)
    lines=['計算時點：'+result['checkpoint'],
           '上個對手回合有己方寶可夢昏厥：'+('是' if ko else '否')+'（由按鈕設定，不模擬對手回合）。',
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
    lines += ['顯示規則：只顯示本次成功機率大於0的做法、順序及分支；正值列中的零值欄位以「—」代替。很小的正機率仍會保留。',
              '零結果只在畫面隱藏，不改變計算、試驗分母、加總或匯出JSON；本次抽樣為0不代表真實機率必然為0。',
              '成功分支明細列於「順序比較」，隱藏零機率後依顯示順序重新編號；不同操作順序的策略不跨策略相加。',
              '支援者次數欄僅要求仍持有且次數可用；已使用目標仍算成功。外部使用條件依設定視為成立。']
    lines += ['順序表的最後仍持有只檢查結束手牌，本回合已使用只檢查實際使用紀錄；不把持有視為已使用。使用後又回收到手上時，可能同時符合兩欄，不能直接相加。',
              '多張目標可能分別留在手上或已合法使用；若有這類混合成功，另顯示整體達成欄，避免全部持有與全部已使用皆為0時看不到成功率。各欄不可直接相加。',
              '分支描述依成功試驗實際是否執行準備動作區分：已滿足月光循環條件就直接使用；不足才補齊。同一分支包含兩類試驗時以條件句表示。']
    if result.get('known_deck_counts'):
        if result.get('deck_knowledge_source') in {'deck_search','legacy_deck_search'}:
            lines.append('本次使用合法檢索後已查看的完整牌庫組成；只記張數，不保留或預知洗牌後牌序，也不必公開獎賞。')
        lines.append('本次牌庫／卡獎條件：')
        lines.extend(f'{row["name"]} [{row["card_id"]}]：牌庫 {row["deck_count"]}，卡獎 {row["prize_count"]}' for row in result['known_deck_counts'])
        lines.append('抽樣嚴格符合這些數量；其他未輸入卡牌仍按未知配置。條件不會再額外扣一次牌庫或獎賞。這不是自動讀取練習局隱藏牌序，也不是未輸入卡牌的完整檢索後驗模型。')
    for plan in overall['plans']:
        lines += [plan['title'],*plan['instructions'],'']
        if not plan['available']:lines.append(plan['reason'])
        report=plan.get('branches',{})
        if report.get('omitted_routes'): lines.append(f'另有 {report["omitted_routes"]} 種後續未展開。')
    for target in result.get('targets',[]):
        if target.get('four_branches'):
            report=target['four_branches'];lines.extend(['同一操作順序的各階段成功分支互斥，可以相加；不同起步順序分開比較。高級球必須付得起兩張代價且真的檢索到目標，才算成功。',report.get('moon_first_reason',''),
                '莉莉艾依獎賞抽8或6張；月光循環須補齊月石、太陽岩與手牌鬥能量，可使用已支援檢索／回收，不額外使用其他支援者或喵喵。'])
        lines.append('目標：'+target['name'])
        for route in target.get('explicit_routes',[]):
            if route.get('supporter_note'):lines.append(route['supporter_note'])
        for method in target['methods']:
            lines += [method['title'],*method['instructions'],'']
            if method.get('supporter_note'):lines.append(method['supporter_note'])
            if not method['available']:lines.append(method['reason'])
    lines += list(dict.fromkeys(overall.get('warnings',[])+result.get('warnings',[])))
    lines += ['匯入自動辨識：']+[row['name']+'：'+row['status']+'；'+row['reason'] for row in result.get('support_audit',[])]
    lines.append('未納入的其他卡文：'+('、'.join(overall.get('unsupported',[])) or '無'))
    lines.append('限定精確路線只執行所列步驟，各路線獨立，不額外追加其他抽牌或下回合抽牌。')
    lines.append(overall.get('assumptions',''))
    return display_name('\n'.join(lines))


def details(result):
    if not result['effects']:
        return combined_details(result['overall'])
    lines = ['方法：'+result['method'],'']
    for target in result['targets']:
        lines.append(target['name'])
        for method in target['methods']:
            if not positive(method):continue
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
                if method['supporter_slot_probability']>0:
                    lines.append('上手且仍有支援者次數：'+percent(method['supporter_slot_probability']))
                lines.extend(f'上手但受限：{reason}，{count} 次' for reason,count in method['supporter_blockers'].items())
            for i,example in enumerate(method['examples'],1):
                lines.append(f'第 {i} 次試驗（未篩選成功）：'+('符合目標' if example['success'] else '未符合目標'))
                lines += ['  '+step['text'] for step in example['steps']]
            lines.append('')
    lines += ['搭配使用的整體結果：',combined_details(result['overall'])]
    return simple_action_text('\n'.join(lines))
