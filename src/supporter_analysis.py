"""Supporter acquisition allowance, distinct from actual legal use history."""
from .rule_engine import RuleEngine


def acquisition_allowance(state,records,count):
    free=set();spent=set()
    for token,_,event in records:
        from .shared_effects import first_turn_allowed
        cid=(event.card_id if event else (state.training or {}).get('goal_progress',{}).get('cards',{}).get(token))
        card=state.deck.cards.get(cid)
        if event is None:
            available=RuleEngine.supporter_status(state,card)[0] is True
        else:
            flags=event.restrictions
            available=(event.supporter_usage_count<event.supporter_usage_limit and
                not flags.get('supporter_locked',False) and
                (not(flags.get('is_first_turn',False) and flags.get('is_going_first',False)) or flags.get('allow_first_turn_supporter',False) or bool(card and first_turn_allowed(card))))
        (free if available else spent).add(token)
    return len(free)>=count,len(spent)>=count
