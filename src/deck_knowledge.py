"""Retain legally observed composition, without retaining hidden deck order."""
from collections import Counter


def observe_deck(state):
    counts=Counter(state.training['deck_order'])
    state.known_deck_counts={cid:counts[cid] for cid in state.deck.cards}
    state.training.update(search_observed=True,full_deck_observed=True,deck_knowledge_source='deck_search')


def analysis_state(state):
    """Recover old legal search observations; do not read an unobserved world."""
    t=state.training
    if not t or not t.get('search_observed') or t.get('pending_search'):return state
    if t.get('full_deck_observed') and set(state.known_deck_counts)==set(state.deck.cards):return state
    log=t.get('log',[])
    reset=max((i for i,text in enumerate(log) if '重新配置隱藏牌庫' in text),default=-1)
    searched=max((i for i,text in enumerate(log) if
        (text.startswith('完成') and ('重洗牌庫' in text or '取得' in text)) or
        (text.startswith('使用高級球：') or '檢索完成並重洗牌庫' in text)),default=-1)
    new=state.clone()
    if reset>=0 and reset>=searched:
        # The older settings dialog regenerated private cards but kept the
        # old flag. That regenerated composition was never legally observed.
        new.training.update(search_observed=False,full_deck_observed=False,
                            deck_knowledge_source='manual_constraints' if new.known_deck_counts else 'unknown_reset')
    else:
        # The old flag records a legal full-deck inspection. Subsequent draws
        # and hand returns are public to this player, so composition is known.
        observe_deck(new)
        new.training['deck_knowledge_source']='legacy_deck_search'
    return new
