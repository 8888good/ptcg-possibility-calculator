"""Physical resource movements, not a sum of overlapping play/move events."""
from collections import Counter,defaultdict

CONSUMPTION_VERSION='physical-discard-lost-events-1'

def ledger(events,cards,initial_deck=None,target_ids=(),final_deck=None):
    events=[e.to_dict() if hasattr(e,'to_dict') else e for e in events]
    played={(e['turn'],e['action_index'],e.get('token')) for e in events if e['kind']=='CardPlayed' and not e.get('details',{}).get('historical')}
    rows=[];investments=[];rights=[];seen=set();unrecovered={};thinning={};deck=Counter(initial_deck or {})
    if initial_deck is None and final_deck is not None:
        deck=Counter(final_deck)
        for e in reversed(events):
            if e['kind']=='CardMoved':
                if e.get('source_zone')=='deck':deck[e['card_id']]+=1
                if e.get('destination_zone')=='deck':deck[e['card_id']]-=1
    labels={'basic_pokemon':'寶可夢投入場上','pokemon':'寶可夢投入場上','basic_energy':'附加能量','special_energy':'附加能量'}
    for e in events:
        if e.get('details',{}).get('historical'):continue
        kind=e['kind'];cid=e.get('card_id');token=e.get('token');action=(e['turn'],e['action_index']);source=e.get('source_zone');dest=e.get('destination_zone')
        if kind in {'SupporterUsageConsumed','AbilityUsed'} or (kind=='EnergyAttached' and e.get('details',{}).get('normal_attachment')):
            rights.append(dict(card_id=cid,card_name=cards[cid].name if cid in cards else '使用權',quantity=e.get('details',{}).get('count',1),
                consumption_type={'SupporterUsageConsumed':'支援者使用權','AbilityUsed':'特性使用權','EnergyAttached':'一般附能權'}[kind],turn_index=e['turn'],action_id=e['action_index']))
        if kind!='CardMoved':continue
        identity=(*action,token,source,dest)
        if identity in seen:continue
        seen.add(identity)
        if source in {'discard','lost'} and dest not in {'discard','lost'} and token in unrecovered:
            rows[unrecovered.pop(token)]['recovered']=True
        if dest in {'discard','lost'} and source!=dest:
            source_card=cards.get(e.get('source_card_id'));text=source_card.effect_text if source_card else ''
            discard_hand=any(phrase in text for phrase in ('手牌全部丟棄','手牌全丟棄','手牌全部棄掉'))
            reason='放逐至失落區' if dest=='lost' else ('使用後棄置' if (*action,token) in played else '支付效果代價' if source=='hand' and not discard_hand else '效果棄置')
            row=dict(card_id=cid,card_name=cards[cid].name,quantity=1,consumption_type=reason,source_zone=source,destination_zone=dest,
                action_id=e['action_index'],turn_index=e['turn'],token=token,recovered=False)
            unrecovered[token]=len(rows);rows.append(row)
        if dest=='board' and source in {'hand','deck'}:
            card=cards[cid];investments.append(dict(card_id=cid,card_name=card.name,quantity=1,source_zone=source,destination_zone=dest,
                consumption_type=labels.get(card.kind,'附加道具' if card.subtype=='寶可夢道具' else '放置競技場'),turn_index=e['turn'],action_id=e['action_index']))
        if source=='deck' or dest=='deck':
            record=thinning.setdefault(action,dict(turn_index=e['turn'],action_id=e['action_index'],deck_size_before=sum(deck.values()),
                target_count_before=sum(deck[k] for k in target_ids),removed_cards=Counter(),returned_cards=Counter()))
            if source=='deck':deck[cid]-=1;record['removed_cards'][cid]+=1
            if dest=='deck':deck[cid]+=1;record['returned_cards'][cid]+=1
            record.update(deck_size_after=sum(deck.values()),target_count_after=sum(deck[k] for k in target_ids))
    return dict(events=rows,investments=investments,rights=rights,cumulative_cards_consumed=len(rows),
        unique_cards_consumed=len({r['token'] for r in rows}),net_cards_consumed=len(unrecovered),
        deck_thinning=[{**v,'removed_cards':dict(v['removed_cards']),'returned_cards':dict(v['returned_cards'])} for v in thinning.values()])

def summarize(weighted,cards):
    expected=Counter();invested=Counter();rights=Counter();totals=[];events=[];thin=[];mean=0;net=0
    for weight,record in weighted:
        mean+=weight*record['cumulative_cards_consumed'];net+=weight*record['net_cards_consumed'];totals.append(record['cumulative_cards_consumed'])
        for row in record['events']:expected[row['card_id'],row['consumption_type']]+=weight*row['quantity']
        for row in record['investments']:invested[row['card_id'],row['consumption_type']]+=weight*row['quantity']
        for row in record['rights']:rights[row['card_id'],row['consumption_type']]+=weight*row['quantity']
        if not events and record['events']:events=record['events']
        if not thin and record['deck_thinning']:thin=record['deck_thinning']
    def rows(counter):return [dict(card_id=cid,card_name=cards[cid].name if cid in cards else '使用權',consumption_type=reason,expected_quantity=float(q)) for (cid,reason),q in sorted(counter.items()) if q]
    return dict(definition=CONSUMPTION_VERSION,expected_cards_consumed=float(mean),minimum_cards_consumed=min(totals,default=0),maximum_cards_consumed=max(totals,default=0),
        expected_net_cards_consumed=float(net),cards=rows(expected),field_investments=rows(invested),usage_rights=rows(rights),representative_events=events,deck_thinning_actions=thin)
