"""Present the selected conditional policies and physical resource accounting."""
from .display_formatters import percent,HORIZONS

def resource_lines(resource):
    lines=['累積卡牌消耗期望值：'+f"{resource.get('expected_cards_consumed',0):.3f} 張（包含成功及失敗結果）",
        f"已評估結果最少／最多：{resource.get('minimum_cards_consumed',0)}／{resource.get('maximum_cards_consumed',0)} 張；回收後淨消耗期望值：{resource.get('expected_net_cards_consumed',0):.3f} 張"]
    for title,key in [('消耗的具體卡牌','cards'),('投入場上的資源（不加到棄置消耗）','field_investments'),('使用權（不折算成卡牌）','usage_rights')]:
        lines+=['',title]
        lines.extend(f"{r['card_name']} · {r['consumption_type']}：期望 {r['expected_quantity']:.3f} 張／次" for r in resource.get(key,[]))
        if not resource.get(key):lines.append('無')
    return '\n'.join(lines)

def policy_lines(tree,names,indent=''):
    kind=tree.get('kind');lines=[]
    if kind=='decision':
        lines.append(indent+tree['label'])
        lines+=policy_lines(tree.get('next',{}),names,indent)
        for index,alternative in enumerate(tree.get('tied_alternatives',[]),1):
            lines+=['',indent+f'並列解 {index}（未四捨五入成功率與消耗皆相同）：']+policy_lines(alternative,names,indent+'  ')
    elif kind=='chance':
        lines.append(indent+'依實際觀察結果分支：')
        for index,branch in enumerate(tree.get('branches',[]),1):
            lines+=['',indent+f"分支 {index}｜{branch['label']}（{percent(branch['probability'])}）"]
            lines+=policy_lines(branch.get('next',{}),names,indent+'  ')
    elif kind=='fallback':
        lines.append(indent+'以下為搜尋邊界的抽樣後續範例；尚未完整展開所有條件，不能視為必然抽牌結果。')
        for index,example in enumerate(tree.get('examples',[]),1):
            lines+=['',indent+f'觀察及後續範例 {index}（抽樣占比 {percent(example["probability"])}）：']
            lines.extend(indent+'  '+step for step in example['steps'])
            grouped={}
            for e in example.get('resource_events',[]):
                key=(e['card_name'],e['consumption_type']);grouped[key]=grouped.get(key,0)+e['quantity']
            if grouped:lines.append(indent+'  此後續消耗：'+'、'.join(f'{name} ×{q}（{reason}）' for (name,reason),q in grouped.items()))
    elif kind=='terminal':lines.append(indent+'到達指定期限，依目標條件判定。')
    return lines

def text(result,names):
    lines=[result.get('title','策略'),'目標成功率：'+percent(result.get('goal_probability')),
        '優先行動：'+result.get('first_action','尚未確認'),'分析期限：'+HORIZONS.get(result.get('analysis_horizon'),'指定期限'),
        '精確度：'+('已完整列舉並比較合法策略。' if result.get('is_exact') else '目前搜尋到的最佳策略；含截斷／抽樣，未證明全域最優。'),
        '喵喵ex指定效果實際發動率：'+percent(result.get('meowth_usage_probability'))]
    availability=result.get('meowth_current_availability')
    if availability=='absent':lines.append('牌組沒有已辨識且適用的喵喵ex效果版本。')
    elif availability=='currently_unavailable':lines.append('起始卡況不能直接發動該效果；後續若能合法檢索、進場並符合觸發條件，仍可能使用。')
    if result.get('same_steps_as_unrestricted'):lines+=['','與全域最優解相同，不需要使用喵喵 ex。']
    else:lines+=['','具體操作順序及條件式行動：',*policy_lines(result.get('policy_graph',{}),names)]
    lines+=['','具體資源消耗：',resource_lines(result.get('resource_consumption',{}))]
    thinning=result.get('resource_consumption',{}).get('deck_thinning_actions',[])
    if thinning:
        lines+=['','牌庫組成變動（實際試驗路徑範例，不代表每個結果都相同）：']
        for row in thinning:
            removed='、'.join(names.get(k,'卡牌')+f' ×{q}' for k,q in row['removed_cards'].items()) or '無'
            returned='、'.join(names.get(k,'卡牌')+f' ×{q}' for k,q in row['returned_cards'].items()) or '無'
            lines.append(f"牌庫 {row['deck_size_before']} → {row['deck_size_after']} 張；取出：{removed}；放回：{returned}")
    if result.get('limitations'):lines+=['','分析說明與限制：',*result['limitations']]
    return '\n'.join(lines)
