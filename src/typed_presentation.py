"""Present one declared policy's event-derived metrics, without mixing maxima."""
from html import escape
from collections import OrderedDict,Counter
import json

GOALS={
    'acquire':'取得至手牌','hold_at_end_of_turn':'期限時仍持有','legally_usable':'具有合法使用時機',
    'successfully_played':'成功使用／進場','direct_to_field':'從其他區域直接進場','evolve':'成功進化',
    'attach':'成功附加','activate_ability':'成功使用指定特性','resolve_effect':'成功完成指定效果','complete_combo':'完成全部戰術條件'}
HORIZONS={'current_turn':'本回合結束','next_turn_start':'下回合開始（抽牌前）','next_turn_end':'下回合結束','cumulative':'截至下回合累積'}
METHODS={'already_in_hand':'原本已在手牌','natural_draw':'自然抽牌','supporter_draw':'支援者抽牌','item_draw':'物品抽牌',
         'ability_draw':'特性抽牌','stadium_draw':'競技場抽牌','attack_draw':'招式抽牌','deck_search':'牌庫檢索至手牌',
         'discard_recovery':'棄牌堆回收至手牌','prize_acquisition':'取得獎賞至手牌','direct_to_bench':'直接進備戰區',
         'direct_to_field':'直接進場','other':'其他取得'}
METRICS=[('already_in_hand','原本已在手牌'),('direct_draw','直接抽牌取得'),('deck_search','檢索取得'),
         ('discard_recovery','棄牌堆回收取得'),('prize_acquisition','獎賞取得'),('other_acquisition','其他方式取得'),
         ('total_acquisition','綜合上手'),('direct_to_field','直接進場'),('legally_usable','曾有合法使用時機'),
         ('successfully_played','成功使用／進場'),('successfully_entered','成功進場'),('successfully_evolved','成功進化'),
         ('successfully_attached','成功附加'),('normal_energy_attached','一般能量附加成功'),('effect_energy_attached','效果能量附加成功'),
         ('tool_effect_applied','道具效果實際生效'),('ability_used','成功使用指定特性'),('effect_resolved','成功完成指定效果'),
         ('acquisition_with_supporter_available','取得時保留支援者使用權'),
         ('acquisition_with_supporter_unavailable','取得時支援者使用權已不可用'),
         ('acquired_but_never_usable','已取得但從未能合法使用'),('held_at_end_of_turn','期限時仍持有'),('goal_success','指定目標達成')]


def value(raw):
    return getattr(raw,'value',raw)


def percent(raw):
    if raw is None:return 'N/A'
    return f'{float(raw)*100:.1f}%'


def _table(rows,headers=('指標','機率')):
    out=['<table width="100%" border="1" cellspacing="0" cellpadding="6"><tr bgcolor="#243b56">'+''.join('<th>'+escape(str(x))+'</th>' for x in headers)+'</tr>']
    out.extend('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)
    return ''.join(out)+'</table>'


def _document(body):return '<html><body style="color:#dfebf8;">'+body+'</body></html>'


def _deadlines(target):
    raw=target.get('deadlines',{})
    if hasattr(raw,'to_dict'):raw=raw.to_dict()
    return raw


def _breakdown(target,horizon=None):
    horizon=value(horizon or target.get('horizon','current_turn'))
    return _deadlines(target).get(horizon,{}) or {}


def _metrics(target):
    category=target.get('category','')
    keep={'already_in_hand','direct_draw','deck_search','discard_recovery','prize_acquisition','other_acquisition','total_acquisition','legally_usable','successfully_played','held_at_end_of_turn','goal_success'}
    if category in {'寶可夢','pokemon','basic_pokemon'}:keep|={'direct_to_field','successfully_entered','successfully_evolved','ability_used','effect_resolved'}
    if category in {'道具','寶可夢道具','tool','能量','energy','basic_energy','special_energy'}:keep|={'successfully_attached','effect_resolved'}
    if category in {'道具','寶可夢道具','tool'}:keep|={'tool_effect_applied'}
    if category in {'能量','energy','basic_energy','special_energy'}:keep|={'normal_energy_attached','effect_energy_attached'}
    if category in {'競技場','stadium','物品','item'}:keep|={'effect_resolved'}
    if category in {'支援者','supporter'}:keep|={'acquisition_with_supporter_available','acquisition_with_supporter_unavailable','acquired_but_never_usable'}
    return [(key,label) for key,label in METRICS if key in keep]


def summary(result):
    mode=result.get('statistics_mode','first')
    note=('首次取得途徑（互斥）' if mode=='first' else '各途徑曾成功（可重疊，不可相加）')
    body='<p style="margin:2px 0;"><b>統計：'+escape(note)+'</b></p>'
    conditional=result.get('conditional_next_success')
    if isinstance(conditional,dict):conditional=conditional.get('probability')
    for target in result.get('targets',[]):
        goal=value(target.get('goal','acquire'));horizon=value(target.get('horizon','current_turn'))
        body+='<p style="margin:8px 0 3px;"><b>'+escape(target.get('name','關鍵卡'))+' · '+escape(str(target.get('category','')))+' · '+escape(GOALS.get(goal,goal))+'</b><br>'
        body+=escape(HORIZONS.get(horizon,horizon))+f'；需要 {target.get("count",1)} 張；目標達成 <b>'+percent(target.get('goal_probability'))+'</b></p>'
        meta=[]
        if 'input_hand' in target or 'held' in target:meta.append('已知手牌 '+str(target.get('input_hand',target.get('held')))+' 張')
        if target.get('known_deck_count') is not None:meta.append('已知牌庫 '+str(target['known_deck_count'])+' 張')
        for key,label in (('deck_count_distribution','牌庫張數分布'),('prize_count_distribution','獎賞張數分布')):
            distribution=target.get(key)
            if isinstance(distribution,dict):meta.append(label+'：'+'、'.join(str(number)+'張 '+percent(probability) for number,probability in distribution.items()))
        if meta:body+='<p>'+escape('；'.join(meta))+'</p>'
        breakdown=_breakdown(target)
        body+=_table([(escape(label),percent(breakdown.get(key))) for key,label in _metrics(target)])
        stages=[]
        for deadline,report in _deadlines(target).items():
            render=lambda key:'未分析' if report.get('analyzed') is False else percent(report.get(key))
            stages.append((escape(HORIZONS.get(deadline,deadline)),render('total_acquisition'),render('successfully_played'),render('goal_success')))
        if stages:body+='<p>分回合結果</p>'+_table(stages,('期限','綜合上手','成功使用','目標達成'))
        methods=target.get('first_methods' if mode=='first' else 'ever_methods',{})
        methods_title=('至少取得1張時的首次途徑（另見下方湊齊需求的途徑）' if mode=='first' and target.get('count',1)>1 else '展開取得途徑')
        if methods:body+='<p>'+methods_title+'</p>'+_table([(escape(METHODS.get(key,key)),percent(prob)) for key,prob in methods.items()])
        completion=target.get('completion_methods',{})
        if target.get('count',1)>1 and completion:body+='<p>湊齊需求張數時的最後取得途徑</p>'+_table([(escape(METHODS.get(key,key)),percent(prob)) for key,prob in completion.items()])
        limits=target.get('limitations',[])
        if limits:body+='<p style="color:#e8c98f;">'+escape('；'.join(map(str,limits)))+'</p>'
    body+='<p>本回合失敗的條件下，下回合目標達成：'+('未分析' if 'analyzed_deadlines' in result and 'next_turn_end' not in result['analyzed_deadlines'] else percent(conditional))+'</p>'
    return _document(body)


def strategies(result):
    entries=result.get('strategies',[])
    body='<p>每一欄皆來自同一套完整策略；依你選擇的目標排序，沒有把不同策略的最高數值拼在一起。</p>'
    body+=_table([(escape(f'做法 {index+1}：'+item.get('title',item.get('id',''))),percent(item.get('goal_probability')),percent(item.get('supporter_consumed_probability')),
                  escape(json.dumps(item.get('resource_cost',{}),ensure_ascii=False))) for index,item in enumerate(entries)],('做法','指定目標達成','使用支援者','預期資源消耗'))
    if not entries:return _document(body+'<p>沒有可比較的策略。</p>')
    targets=entries[0].get('targets',[])
    for index,target in enumerate(targets):
        body+='<h3>'+escape(target.get('name','關鍵卡'))+'</h3>'
        rows=[]
        for key,label in _metrics(target):
            rows.append((escape(label),*[percent(_breakdown(item.get('targets',[])[index]).get(key)) if len(item.get('targets',[]))>index else 'N/A' for item in entries]))
        def period(item,horizon):
            if len(item.get('targets',[]))<=index:return 'N/A'
            data=_deadlines(item['targets'][index]).get(horizon,{}) or {}
            return '未分析' if data.get('analyzed') is False else percent(data.get('successfully_played'))
        rows.append(('下回合成功使用',*[period(item,'next_turn_end') for item in entries]))
        rows.append(('截至下回合累積成功使用',*[period(item,'cumulative') for item in entries]))
        body+=_table(rows,('指標',*[f'做法 {i+1}' for i in range(len(entries))]))
    return _document(body)


def validate_event_horizon(result,events):
    boundary=result.get('analysis_horizon');initial=result.get('initial_turn')
    if boundary is None or initial is None:return
    last=initial if boundary=='current_turn' else initial+1
    for event in events:
        if not isinstance(event,dict) or not isinstance(event.get('turn'),int):continue
        if event['turn']>last:raise ValueError('策略紀錄超出分析期限，請重新分析；未發布越界步驟。')
        if boundary=='next_turn_start' and event['turn']>initial and event.get('kind') not in {'TurnStarted','TargetCompleted'} and not (event.get('kind')=='CardEffectResolved' and event.get('details',{}).get('passive')):
            raise ValueError('下回合開始（抽牌前）的紀錄包含後續行動，請重新分析。')

def event_steps(events,names,target_ids):
    groups=OrderedDict()
    for event in events:
        if not isinstance(event,dict):continue
        groups.setdefault((event.get('turn','?'),event.get('action_index','?')),[]).append(event)
    lines=[]
    def name(event):return event.get('name') or names.get(event.get('card_id',''),event.get('card_id',''))
    def rows(items):return '、'.join(label+(f' ×{count}' if count>1 else '') for label,count in Counter(name(event) for event in items).items())
    for (turn,index),group in groups.items():
        kinds={e.get('kind') for e in group};parts=[]
        if 'TurnStarted' in kinds:
            lines.append(f'自己的第 {turn} 回合開始（尚未自然抽牌）。')
            lines.extend(event_steps([e for e in group if e.get('kind')!='TurnStarted'],names,target_ids));continue
        if 'TurnEnded' in kinds:
            lines.extend(event_steps([e for e in group if e.get('kind')!='TurnEnded'],names,target_ids))
            lines.append(f'自己的第 {turn} 回合結束。');continue
        acquisitions=[e for e in group if e.get('kind')=='CardAcquired']
        initial=[e for e in acquisitions if e.get('acquisition_method')=='already_in_hand' and e.get('card_id') in target_ids]
        if initial:parts.append('開始時已持有 '+rows(initial))
        attachments=[e for e in group if e.get('kind') in {'EnergyAttached','ToolAttached'}]
        evolved=[e for e in group if e.get('kind')=='PokemonEvolved']
        moved_ids={e.get('card_id') for e in attachments+evolved}
        played=[e for e in group if e.get('kind')=='CardPlayed' and e.get('card_id') not in moved_ids]
        if played:parts.append('使用 '+rows(played))
        if evolved:parts.append('進化為 '+rows(evolved))
        abilities=[e for e in group if e.get('kind')=='AbilityUsed']
        if abilities:parts.append('使用 '+rows(abilities)+' 的特性')
        stadiums=[e for e in group if e.get('kind')=='StadiumEffectUsed']
        if stadiums:parts.append('套用 '+rows(stadiums)+' 的競技場效果')
        if attachments:parts.append('附加 '+rows(attachments))
        for event in group:
            details=event.get('details',{});kind=event.get('kind')
            if kind=='DamageHealed':parts.append('恢復 '+str(details.get('hp',0))+'HP')
            elif kind=='OpponentHandReset':parts.append('對手手牌洗勻置底後抽最多3張')
            elif kind=='PrizeBonusEnabled':parts.append('啟用白蕾雅本回合條件式加獎效果')
            elif kind=='PrizeBonusClaimed':parts.append('依太晶擊倒情境取得額外1張獎賞，並結束本回合')
            elif kind=='CardEffectResolved' and details.get('passive')=='overgrowth':parts.append('繁茂持續生效：每張基本草能量提供2草，不疊加')
        draws=[e for e in acquisitions if e.get('acquisition_method') in {'natural_draw','supporter_draw','item_draw','ability_draw','stadium_draw','attack_draw'}]
        if draws:
            text=('自然抽牌' if all(e.get('acquisition_method')=='natural_draw' for e in draws) else '抽牌')+f' {len(draws)} 張'
            goal_draws=[e for e in draws if e.get('card_id') in target_ids]
            if goal_draws:text+='，取得 '+rows(goal_draws)
            parts.append(text)
        for method,label in (('deck_search','檢索取得'),('discard_recovery','從棄牌區回收'),('prize_acquisition','取得獎賞卡')):
            matching=[e for e in acquisitions if e.get('acquisition_method')==method]
            if matching:parts.append(label+' '+rows(matching))
        direct=[e for e in group if e.get('kind')=='CardMoved' and e.get('source_zone')=='deck' and e.get('destination_zone')=='board']
        if direct:parts.append('直接進場 '+rows(direct))
        if any(e.get('kind')=='CardEffectResolved' and e.get('details',{}).get('success') is False for e in group):parts.append('本次未取得所需卡牌')
        if parts:lines.append(f'回合 {turn} · 行動 {index}：'+'；'.join(parts)+'。')
    return lines


def steps(result):
    lines=[]
    names=result.get('card_names',{})
    labels={'CardAcquired':'取得關鍵卡','CardPlayed':'使用卡牌','CardEffectResolved':'完成效果','AbilityUsed':'使用特性',
            'EnergyAttached':'附加能量','ToolAttached':'附加道具','PokemonEvolved':'寶可夢進化','TurnStarted':'開始回合','TurnEnded':'結束回合','TargetCompleted':'目標達成'}
    target_ids={cid for target in result.get('targets',[]) for cid in target.get('ids',[])}
    for strategy in result.get('strategies',[]):
        lines.append(strategy.get('title',strategy.get('id','做法')))
        examples=strategy.get('examples',[])
        if not examples:lines+=['本次沒有可展示的行動路徑。',''];continue
        for i,example in enumerate(examples[:2],1):
            success=example.get('success')
            lines.append(f'範例 {i}（'+('目標達成' if success is True else '未達成目標' if success is False else '部分條件未確認')+'）')
            events=example.get('steps',example.get('events',[]))
            validate_event_horizon(result,events)
            if 'events' in example and 'steps' not in example:
                lines.extend(event_steps(events,names,target_ids));lines.append('');continue
            for step in events:
                if isinstance(step,str):lines.append(step);continue
                text=step.get('text')
                if text:lines.append(text);continue
                kind=step.get('kind',step.get('event_type','事件'))
                cid=step.get('card_id','')
                if kind in {'CardMoved','SupporterUsageConsumed'}:continue
                if kind=='CardAcquired' and cid not in target_ids:continue
                card=step.get('name',names.get(cid,cid));source=step.get('source_card_id','')
                method=step.get('acquisition_method');extra=''
                if method:extra='（'+METHODS.get(method,method)+('；來源 '+names.get(source,source) if source else '')+'）'
                if kind=='CardEffectResolved' and step.get('details',{}).get('success') is False:extra+='（未取得所需卡牌）'
                lines.append(f'回合 {step.get("turn","?")} · 行動 {step.get("action_index","?")}：{labels.get(kind,kind)} {card}{extra}')
            lines.append('')
    return '\n'.join(lines) or '目前沒有可展示的步驟。'


def details(result):return json.dumps(result,ensure_ascii=False,indent=2)


def rules(result):
    mode=result.get('statistics_mode','first')
    lines=['成功事件分別記錄取得、持有、可合法使用、成功使用與完成效果，不以最終手牌替代全部歷史。',
           '首次取得途徑互斥；至少1張時可加總。各途徑曾成功允許重疊，不可加總。',
           '多張需求的分項取得率依湊齊需求時最後取得途徑分類；首次取得途徑另指至少取得1張時的來源。',
           '目前統計模式：'+('首次取得途徑' if mode=='first' else '各途徑曾成功'),
           '下回合開始在自然抽牌之前；下回合結束分析才加入自然抽牌及該回合操作。',
           '支援者取得當下與後續每個合法使用時機均獨立判斷；已使用目標保留事件紀錄。',
           '直接從牌庫進場不算上手；附加道具與道具效果生效分開判定。',
           '獎賞取得按指定張數作條件試算，不預測攻擊或昏厥能否成立。',
           '對手情境：'+str(result.get('opponent_scenario','none')),
           'N/A代表不適用或未支援；不會當成0%。本次抽樣0%亦不代表理論上絕不可能。']
    assumptions=result.get('assumptions',[])
    lines.extend([assumptions] if isinstance(assumptions,str) else map(str,assumptions))
    for target in result.get('targets',[]):
        lines.extend(target.get('limitations',[]))
    return '\n'.join(dict.fromkeys(lines))
