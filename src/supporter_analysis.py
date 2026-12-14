"""Supporter acquisition allowance, distinct from actual legal use history."""
from .rule_engine import RuleEngine


def acquisition_allowance(state,records,count):
    free=set();spent=set()
    for token,_,event in records:
        if event is None:
            available=RuleEngine.supporter_status(state)[0] is True
        else:
            flags=event.restrictions
            available=(event.supporter_usage_count<event.supporter_usage_limit and
                not flags.get('supporter_locked',False) and
                (not(flags.get('is_first_turn',False) and flags.get('is_going_first',False)) or flags.get('allow_first_turn_supporter',False)))
        (free if available else spent).add(token)
    return len(free)>=count,len(spent)>=count
