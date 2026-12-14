"""Read-only presentation view models. Filtering never reaches the simulator."""
from .display_formatters import percent,positive,text,label,GOALS,HORIZONS,METHODS,resource_text
from .typed_presentation import event_steps,validate_event_horizon

def document(body):return '<html><body>'+body+'</body></html>'
def table(rows):return '<table width="100%" cellspacing="0" cellpadding="7">'+''.join('<tr>'+''.join('<td>'+str(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'

def ordered(result):
    recommended=result.get('recommended_strategy')
    return sorted(result.get('strategies',[]),key=lambda s:(s.get('id')!=recommended,-(s.get('goal_probability') if s.get('goal_probability') is not None else -1)))

def notes(result):
    reasons=[]
    for t in result.get('targets',[]):reasons.extend(t.get('limitations',[]))
    for strategy in result.get('strategies',[]):reasons.extend(strategy.get('limitations',[]))
    return list(dict.fromkeys(str(r) for r in reasons if r))

def summary(result,horizon='current_turn',detailed=False,show_zero=False,precision=1,show_routes=False,charts=False):
    mode='各途徑可重疊，不可相加' if result.get('statistics_mode')=='ever' else '首次取得途徑互斥'
    out=['<p>模擬估計 · '+text(HORIZONS.get(horizon,'本回合'))+' · '+mode+'</p>']
    if result.get('analysis_horizon'):out.append('<p>本次分析範圍：'+text(HORIZONS.get(result['analysis_horizon'],result['analysis_horizon']))+'；範圍以外顯示「未分析」。</p>')
    for target in result.get('targets',[]):
        data=target.get('deadlines',{}).get(horizon,{})
        out.append('<h3>'+text(target.get('name','關鍵卡'))+' · '+text(target.get('category',''))+'</h3>')
        out.append('<p>'+text(label(target.get('goal'),GOALS))+f' · {target.get("count",1)} 張</p>')
        if data.get('analyzed') is False:
            out.append('<p><b>未分析</b>：此期限超出本次範圍，請調整關鍵卡期限後重新分析。</p>');continue
        core=[('綜合上手','total_acquisition'),('可使用','legally_usable'),('目標達成','goal_success')]
        out.append(table([(f'<b>{name}</b>',f'<span style="font-size:25px;font-weight:bold;">{text(percent(data.get(key),precision))}</span>') for name,key in core]))
        if charts:
            out.append(table([(name,'▰'*round((data.get(key) or 0)*20)+f' {text(percent(data.get(key),precision))}') for name,key in core]))
        category=target.get('category')
        applicable={'寶可夢':[('成功進場','successfully_entered'),('成功進化','successfully_evolved')],
            '物品':[], '道具':[('成功附加','successfully_attached')], '能量':[('成功附加','successfully_attached')],
            '競技場':[('成功放置','successfully_played')], '支援者':[('成功使用','successfully_played')]}.get(category,[])
        out.append(table([(name,text(percent(data[key],precision))) for name,key in applicable if data.get(key) is not None]))
        sources=target.get('ever_methods' if result.get('statistics_mode')=='ever' else 'first_methods',{})
        # Use the chosen period's actual distribution, rather than another horizon.
        sources=data.get('ever_methods' if result.get('statistics_mode')=='ever' else 'first_methods',sources)
        valid=[(METHODS.get(k,'其他取得'),v) for k,v in sources.items() if v is not None and (positive(v) or show_zero)]
        if valid:out.append('<h4>有效取得途徑</h4>'+table([(text(k),text(percent(v,precision))) for k,v in valid]))
        elif not data.get('total_acquisition'):
            out.append('<p>'+('已有未支援效果，取得途徑可能尚未完整。' if notes(result) else '本次試算未找到可行的取得途徑。')+'</p>')
        if category=='支援者' and data.get('legally_usable')==0:
            out.append('<p><b>使用限制：</b>本策略未出現合法使用時機，請檢查先攻首回合、已用支援者及使用限制。</p>')
        if detailed:
            from .typed_presentation import _metrics
            out.append('<h4>詳細指標</h4>'+table([(text(name),text(percent(data[key],precision))) for key,name in _metrics(target) if key in data and data[key] is not None]))
            out.append('<p>已知手牌 '+str(target.get('held',0))+' 張</p>')
            for key,name in [('deck_count_distribution','牌庫張數'),('prize_count_distribution','獎賞張數')]:
                if target.get(key):out.append('<p>'+name+'：'+text('、'.join(f'{n}張 {percent(p,precision)}' for n,p in target[key].items()))+'</p>')
        if show_routes and target.get('count',1)>1:
            out.append('<h4>補足需求的最後取得途徑</h4>'+table([(text(METHODS.get(k,'其他取得')),text(percent(v,precision))) for k,v in data.get('completion_methods',{}).items() if v is not None and(positive(v) or show_zero)]))
    return document(''.join(out))

def useful_cards(result,names,more=False):
    best=next(iter(ordered(result)),{});roles={}
    target_ids={cid for t in result.get('targets',[]) for cid in t.get('ids',[])}
    for example in best.get('examples',[]):
        if example.get('success') is not True:continue
        failed={e.get('source_card_id') or e.get('card_id') for e in example.get('events',[]) if e.get('kind')=='CardEffectResolved' and e.get('details',{}).get('success') is False}
        effective={e.get('source_card_id') or e.get('card_id') for e in example.get('events',[]) if e.get('kind')=='CardEffectResolved' and e.get('details',{}).get('success') is True}
        for e in example.get('events',[]):
            cid=e.get('source_card_id') or e.get('card_id')
            if cid not in names:continue
            if cid in failed and cid not in effective and cid not in target_ids:continue
            kind=e.get('kind');method=e.get('acquisition_method')
            role=None
            if kind=='CardAcquired':role={'deck_search':'檢索至手牌','discard_recovery':'回收至手牌','ability_draw':'抽牌','supporter_draw':'抽牌','item_draw':'抽牌'}.get(method)
            if kind=='AbilityUsed':role='使用特性'
            if kind=='EnergyAttached':role='滿足附能條件'
            if kind=='PokemonEvolved':role='完成進化'
            if kind=='CardPlayed':role='策略中實際使用'
            if kind=='CardEffectResolved' and not e.get('details',{}).get('success',True):continue
            if role:roles.setdefault(cid,set()).add(role)
    entries=list(roles.items());body='<h3>推薦策略中的有效搭配</h3>'
    body+=table([(text(names[cid]),text('、'.join(sorted(roleset)))) for cid,roleset in (entries if more else entries[:5])])
    if not entries:body+='<p>本次沒有可確認的成功搭配；不推定未支援的效果無效。</p>'
    if len(entries)>5 and not more:body+='<p>另有其他搭配，可按「顯示更多」。</p>'
    return document(body)

def steps(result,names,more=False):
    lines=[]
    for strategy in ordered(result)[:None if more else 3]:
        lines.append(strategy.get('title','推薦策略'))
        example=next((e for e in strategy.get('examples',[]) if e.get('success') is True),next(iter(strategy.get('examples',[])),None))
        if not example:lines.append('沒有可展示的代表性操作。');continue
        lines.append('以下為實際試驗路徑；抽牌或檢索結果不同時，後續行動也會不同。')
        validate_event_horizon(result,example.get('events',[]))
        actions=event_steps(example.get('events',[]),names,{cid for t in result.get('targets',[]) for cid in t.get('ids',[])})
        groups={}
        for e in example.get('events',[]):groups.setdefault((e.get('turn'),e.get('action_index')),[]).append(e)
        for (turn,index),events in groups.items():
            played={e.get('token') for e in events if e.get('kind')=='CardPlayed'}
            costs=[e for e in events if e.get('kind')=='CardMoved' and e.get('source_zone')=='hand' and e.get('destination_zone')=='discard' and e.get('token') not in played]
            if not costs:continue
            source=next((names.get(e.get('card_id')) for e in events if e.get('kind')=='CardPlayed'),'')
            cost='另棄2張非關鍵卡' if source=='高級球' and len(costs)==2 else '棄掉 '+ '、'.join(names.get(e.get('card_id'),'卡牌') for e in costs)
            actions=[line.rstrip('。')+'；代價：'+cost+'。' if line.startswith(f'回合 {turn} · 行動 {index}：') else line for line in actions]
        lines.extend(actions)
        if not example.get('events'):
            lines.extend(s['text'] for s in example.get('steps',[]) if isinstance(s,dict) and isinstance(s.get('text'),str))
        lines.append('')
    return '\n'.join(lines)
