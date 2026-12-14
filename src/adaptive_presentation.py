"""Explain observable decision branches, including unsuccessful trials."""
from collections import Counter
import re
from .achievement import card_rows, names
from .advanced_effects import top_pokemon
from .models import BOARD_SLOTS


def simple_action_text(text):
    return re.sub(r'另外棄掉(?:：| )[^；。\n]*([；。])',
                  lambda match:'另棄2張非關鍵卡'+match[1],text)


def visible_condition(state):
    t = state.training or {}
    board = '、'.join(BOARD_SLOTS[slot]+'：'+state.deck.cards[cid].name
                     for slot in state.battlefield if (cid := top_pokemon(state,slot))) or '無'
    used = '、'.join(sorted(key for key,value in t.get('abilities_used',{}).items() if value)) or '無'
    return (f'手牌：{names(card_rows(state,state.zones["hand"]))}；場上：{board}；'
            f'支援者已用：{"是" if t.get("supporter_used") else "否"}；已用特性：{used}；'
            f'牌庫 {state.deck_size()} 張；棄牌：{names(card_rows(state,state.zones["discard"]))}')


def explain_action(state, action):
    kind = action[0]
    return {
        'place':'目標尚缺，先把可用特性所需的寶可夢放進空備戰席；入場後重新判斷可用特性。',
        'ability':'目前場面與代價符合特性條件；發動後依實際抽到／檢索到的牌重新選擇下一步。',
        'search':'依目前缺少的目標與可用元件選擇檢索；先支付代價，再查看牌庫，找不到時也不退還代價。',
        'recover':'棄牌堆已有可補足目標或建立後續操作的卡，支付物品後回收。',
        'supporter':'目標仍未補足，且支援者次數允許；使用洗手抽牌，依新手牌重新判斷。',
        'item_draw':'使用已辨識的物品抽牌模板，依新手牌重新選擇下一步。',
        'goal_supporter':'已取得目標支援者且使用次數可用；實際使用後保留成功紀錄。',
    }[kind]


def describe_next(state, action):
    if action is None: return '沒有其他可用的受支援操作，結束並檢查手牌。'
    kind,source,argument = action
    if kind == 'place': return f'將{state.deck.cards[source].name}放到{BOARD_SLOTS[argument]}。'
    if kind == 'ability':
        cid = top_pokemon(state,source)
        cost = f'，棄掉1張{state.deck.cards[argument].name}' if argument else ''
        return f'發動{BOARD_SLOTS[source]}的{state.deck.cards[cid].name}特性{cost}。'
    cost = '，另棄2張非關鍵卡' if kind=='search' and argument else ''
    target = f'，回收{state.deck.cards[argument].name}' if kind=='recover' else ''
    return f'使用{state.deck.cards[source].name}{cost}{target}。'


class Branches:
    def __init__(self):
        self.nodes = {}
        self.paths = Counter()

    def add(self, trace, success):
        path = tuple(compact_action(step) for step in trace if step.get('kind') not in {'no_action','already_in_hand'})
        self.paths[(path,bool(success))] += 1
        # Aggregate by public pre-action state, never by a saved deck/prize order.
        # Include failures; descendant success is only a diagnostic, not the route rate.
        for step in trace:
            condition = step.get('condition')
            if not condition: continue
            key = (condition,step.get('decision',step['kind']))
            node = self.nodes.setdefault(key,dict(condition=condition,reason=step.get('reason',''),
                                                  visits=0,successes=0,outcomes=Counter()))
            node['visits'] += 1
            node['successes'] += bool(success)
            node['outcomes'][step['text']+'\n    這個結果下的下一步：'+step.get('next_action','依新牌況重新判斷。')] += 1

    def report(self, limit=16):
        ordered = sorted(self.nodes.values(),key=lambda n:-n['visits'])
        routes = self.paths.most_common(8)
        # Preserve an observed failure/success alternative when one exists.
        for status in (True,False):
            if not any(key[1]==status for key,_ in routes):
                extra = next(((key,count) for key,count in self.paths.most_common() if key[1]==status),None)
                if extra:
                    if len(routes)==8: routes[-1]=extra
                    else: routes.append(extra)
        return {'total_routes':len(self.paths),'omitted_routes':max(0,len(self.paths)-len(routes)),
                'routes':[dict(steps=[dict(text=text,gate=gate) for text,gate in path],success=success,count=count)
                          for (path,success),count in routes],
                'total_nodes':len(ordered),'omitted_nodes':max(0,len(ordered)-limit),
                'nodes':[dict(condition=n['condition'],reason=n['reason'],visits=n['visits'],
                              successes=n['successes'],outcomes=[dict(text=text,count=count)
                              for text,count in n['outcomes'].most_common(4)],
                              omitted_outcomes=max(0,len(n['outcomes'])-4)) for n in ordered[:limit]]}


def branch_text(report):
    lines = ['依牌況調整的詳細操作分支（包含成功及失敗試驗）：',
             '每一步完成後重新檢查目標；已達成就停手。抽到不同牌，下一步可以不同。',
             '以下列出本次試算最常遇到的公開牌況；不是要求依編號逐條執行，也不是所有可能牌況。']
    for i,node in enumerate(report.get('nodes',[]),1):
        lines += [f'牌況 {i}｜若 {node["condition"]}', '選擇原因：'+node['reason']]
        for outcome in node['outcomes']:
            lines.append(f'  此結果出現 {outcome["count"]} 次：{outcome["text"]}')
        if node['omitted_outcomes']:
            lines.append(f'  另有 {node["omitted_outcomes"]} 種抽牌／檢索結果未展開。')
        lines.append('  接著：若目標已在手上則停止；否則依更新後的手牌、場面及次數，重新選擇合法操作。')
    if report.get('omitted_nodes'):
        lines.append(f'另有 {report["omitted_nodes"]} 種較少見牌況未展開；全部試驗仍納入機率。')
    if not report.get('nodes'):
        lines.append('沒有執行卡牌操作：目標已達成，或目前沒有可用的受支援操作。')
    lines.append('分支出現次數不是整體成功率，各分支不能相加；整體機率以全部試驗的最終手牌計算。')
    return '\n'.join(lines)


def compact_action(step):
    """Keep the action and paid costs; omit random redraw inventories."""
    text=simple_action_text(step['text'].removeprefix('本回合：'))
    for separator in ('，本次抽到','；本次抽到'):
        text=text.split(separator)[0]
    text=text.rstrip('。')+'。'
    kind,name=step['kind'],step.get('name','這張卡')
    if kind=='place': gate=f'若{name}已在手上，且有空的備戰席'
    elif kind=='ability': gate=f'若場上的{name}仍可發動特性，且代價足夠'
    else: gate=f'若仍缺目標，且手上有{name}並能使用'
    return text,gate


def flow_text(report):
    """Narrate actual continuous paths, sharing their common opening."""
    merged={}
    for route in report.get('routes',[]):
        normalized=[{**step,'text':simple_action_text(step['text'])} for step in route['steps']]
        key=tuple((step['text'],step['gate']) for step in normalized)
        item=merged.setdefault(key,dict(steps=normalized,statuses=set()))
        item['statuses'].add(route['success'])
    routes=list(merged.values())
    if not routes: return '目前沒有可接續的操作。'
    prefix=[]
    for group in zip(*(r['steps'] for r in routes)):
        if all(step==group[0] for step in group): prefix.append(group[0])
        else: break
    outcome_gates=None
    offset=len(prefix)
    heads=[];outcomes=[]
    for route in routes:
        rest=route['steps'][offset:]
        if not rest or '從牌庫檢索 ' not in rest[0]['text']:break
        head,outcome=rest[0]['text'].split('從牌庫檢索 ',1)
        heads.append((head,rest[0]['gate']));outcomes.append(outcome.rstrip('。'))
    if len(heads)==len(routes) and heads and len(set(heads))==1 and len(set(outcomes))>1:
        prefix.append(dict(text=heads[0][0]+'查看牌庫並選擇檢索目標。',gate=heads[0][1]))
        outcome_gates=['若這次檢索'+('未取得卡牌' if outcome=='無' else '取得'+outcome) for outcome in outcomes]
    lines=[]
    for i,step in enumerate(prefix,1):
        lines.append(f'{i}. '+('先' if i==1 else '接著')+step['text'])
    endings=[]
    for route_index,route in enumerate(routes):
        rest=route['steps'][len(prefix):]
        endings_text=[]
        if True in route['statuses']: endings_text.append('若目標已持有或成功使用，就完成本次目標。')
        if False in route['statuses']: endings_text.append('未達成目標的情況，這條後續在此結束。' if True in route['statuses'] else '這條後續未達成目標。')
        end='\n  '.join(endings_text)
        if outcome_gates is not None:gate=outcome_gates[route_index]
        elif not rest:
            gate='完成上述操作後' if prefix else '若目前沒有其他可接續的操作'
        else: gate=rest[0]['gate']
        endings.append((gate,rest,end))
    if len(endings)==1 and not endings[0][1]:
        return '\n'.join([*lines,endings[0][2]])
    if endings:
        lines.append('\n接下來依結果分支：' if prefix else '依目前可用資源選擇起點：')
    for i,(gate,rest,end) in enumerate(endings,1):
        lines.append('')
        lines.append(f'{"後續" if prefix else "路線"} {i}｜{gate}：')
        for index,step in enumerate(rest,1):
            lines.append('  '+('先' if index==1 else '接著')+step['text'])
        lines.append('  '+end)
    return '\n'.join(lines)
