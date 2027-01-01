"""Immutable, reproducible analysis inputs; public presentation never exposes RNG worlds."""
from dataclasses import dataclass
import json
from .version import APP_VERSION,RULES_REVISION

@dataclass(frozen=True)
class AnalysisInputSnapshot:
    encoded: str

    @classmethod
    def capture(cls,state,targets,mode='AND',context=None,**parameters):
        if not isinstance(mode,str) or mode not in {'AND','OR'}:raise ValueError('目前只支援單層全部／任一條件；不會自動改寫巢狀條件。')
        from .rule_engine import RuleEngine
        effective=RuleEngine.context(state)
        effective.update(context or {})
        if state.training:effective.update({k:v for k,v in state.training.items() if k not in {'deck_order','prizes','goal_progress','log'}})
        parameters={'seed':20261127,'samples':1000,'particle_limit':256,'statistics_mode':'first','opponent_scenario':'none','prize_draws':0,'search_node_limit':96,'search_depth':6,'search_time_limit':4,**parameters}
        payload=dict(version=APP_VERSION,rules_revision=RULES_REVISION,state=state.to_dict(),targets=[t.to_dict() for t in targets],
                     mode=mode,context=context,effective_context=effective,parameters=parameters)
        return cls(json.dumps(payload,ensure_ascii=False,sort_keys=True))

    def to_dict(self):return json.loads(self.encoded)

    def public_summary(self):
        from .display_formatters import GOALS,HORIZONS
        d=self.to_dict();s=d['state'];cards=s['deck']['cards']
        if isinstance(cards,list):cards={c['card_id']:c for c in cards}
        name=lambda cid:cards.get(cid,{}).get('name','未確認卡牌')
        rows=[]
        for target in d['targets']:
            ids=target.get('ids',target.get('card_ids',[]));goal=target.get('goal','acquire');h=target.get('horizon','current_turn')
            title=' 或 '.join(name(cid) for cid in sorted(ids))
            detail=f"{title} ×{target.get('count',1)}｜{GOALS.get(goal,'指定目標')}｜{HORIZONS.get(h,'指定期限')}"
            if target.get('destination'):
                from .models import BOARD_SLOTS
                detail+='｜位置：'+BOARD_SLOTS.get(target['destination'],'指定位置')
            if target.get('ability'):detail+='｜特性／效果：'+str(target['ability'])
            rows.append(detail)
        c=d['effective_context'];p=d['parameters']
        header=('全部達成（AND）' if d['mode']=='AND' else '任一達成（OR）')+'；單一條件內版本可替代（OR）'
        rights=f"自己的第 {c.get('turn',1)} 回合・{'先攻' if c.get('first_player') else '後攻'}；支援者：{'已使用' if c.get('supporter_used') else '尚未使用'}"
        settings=f"試算 {p.get('samples','未提供')} 次；單節點上限 {p.get('particle_limit','未提供')}；只分析各條件指定期限"
        return '\n'.join([header,*rows,rights,settings])

    def public_details(self):
        d=self.to_dict();s=d['state'];cards=s['deck']['cards']
        if isinstance(cards,list):cards={c['card_id']:c for c in cards}
        def names(counts):return '、'.join(cards.get(k,{}).get('name','未確認卡牌')+f' ×{q}' for k,q in counts.items() if q) or '無'
        lines=['牌組：'+s['deck'].get('name','未命名')]
        for key,title in [('hand','手牌'),('discard','棄牌'),('prize','已知獎賞')]:lines.append(title+'：'+names(s['zones'].get(key,{})))
        lines.append('未知獎賞：'+str(s.get('unknown_prizes',0))+' 張')
        if s.get('known_deck_counts'):lines.append('已確認牌庫張數：'+names(s['known_deck_counts']))
        for key,title in [('known_deck_top','已知牌庫頂端順序'),('known_deck_bottom','已知牌庫底端順序')]:
            if s.get('rule_context',{}).get(key):lines.append(title+'：'+' → '.join(cards.get(cid,{}).get('name','未確認卡牌') for cid in s['rule_context'][key]))
        for slot,counts in s.get('battlefield',{}).items():
            if counts:lines.append({'active':'戰鬥場','stadium':'競技場'}.get(slot,slot.replace('bench','備戰 '))+'：'+names(counts))
        c=d['effective_context'];t=s.get('training') or {}
        abilities=c.get('abilities_used',{});ability_names={'moon_cycle':'月光循環','killer':'殺手鐧捕捉','flip_script':'翻盤'}
        used=[];progress=t.get('goal_progress',s.get('rule_context',{}).get('public_goal_progress',{}))
        for key,value in abilities.items():
            if not value:continue
            if key in ability_names:used.append(ability_names[key]);continue
            token=key.split(':',1)[-1];cid=progress.get('cards',{}).get(token)
            used.append((cards.get(cid,{}).get('name','場上寶可夢')+'的'+('碧草之舞' if key.startswith('teal:') else '特性')))
        lines.append('已用特性：'+('、'.join(used) or '無'))
        lines.append('一般附能：'+('已使用' if c.get('energy_attached') else '尚未使用'))
        lines.append('支援者次數：已用 '+str(c.get('supporter_usage_count',int(bool(c.get('supporter_used')))))+'／上限 '+str(c.get('supporter_usage_limit',1)))
        lines.append('上個對手回合己方昏厥：'+('是' if c.get('own_knocked_out_last_turn') else '否'))
        for key,label in [('opponent_prizes_remaining','對手剩餘獎賞'),('opponent_hand_count','對手手牌'),('opponent_deck_count','對手牌庫')]:
            lines.append(label+'：'+(str(c[key])+' 張' if c.get(key) is not None else '未指定（使用條件依設定假設成立）'))
        lines.append('白蕾雅太晶擊倒情境：'+('已指定，額外取獎後結束本回合' if c.get('tera_knockout_assumed') else '未指定，不自動取得額外獎賞'))
        if c.get('damage_by_slot'):lines.append('場上已受傷害：'+'、'.join(slot+' '+str(q) for slot,q in c['damage_by_slot'].items()))
        labels={'supporter_locked':'禁止支援者','item_locked':'禁止物品','search_locked':'禁止檢索','ability_locked':'禁止特性','bench_locked':'禁止備戰','evolution_locked':'禁止進化','stadium_locked':'禁止放置競技場','tool_locked':'禁止附加道具','pokemon_entry_locked':'禁止寶可夢進場','energy_attachment_locked':'禁止一般附能','allow_first_turn_supporter':'允許先攻首回合支援者'}
        limits=[title for key,title in labels.items() if c.get(key)]
        if limits:lines.append('規則限制：'+'、'.join(limits))
        p=d['parameters'];lines.append('統計：'+('首次取得（互斥）' if p.get('statistics_mode','first')=='first' else '各途徑曾取得（可重疊）'))
        lines.append('對手情境：'+('下回合禁止支援者' if p.get('opponent_scenario')=='supporter_locked_next' else '不加入對手干擾'))
        lines.append('假設行動前取獎：'+str(p.get('prize_draws',0))+' 張')
        lines.append('試算 '+str(p.get('samples'))+' 次；單節點上限 '+str(p.get('particle_limit'))+'；固定亂數種子 '+str(p.get('seed')))
        lines.append(f"每種限制搜尋節點預算 {p.get('search_node_limit')}；深度 {p.get('search_depth')}；搜尋秒數預算 {p.get('search_time_limit')}。隨機分支最多32種，邊界策略備援抽樣最多256次；實際精確度依結果標記。")
        return '\n'.join(lines)
