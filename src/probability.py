"""Exact draw probabilities under an exchangeable hidden deck/prize model.

No card effects or opponent intervention are assumed. Hidden prizes are sampled
once from the unknown pool, so draws and prizes remain correlated.
"""
from dataclasses import dataclass
from collections import defaultdict
from math import comb
from fractions import Fraction
from .models import GameState, integer
from .analysis_models import TargetGoal, TargetHorizon


def choose(n, k):
    return comb(n, k) if 0 <= k <= n else 0


def hypergeometric(n, k, draws, minimum=1):
    for v in (n, k, draws, minimum):
        integer(v)
    if k > n or draws > n:
        raise ValueError("關鍵卡數或抽牌數超過母體。")
    return sum((Fraction(choose(k, x) * choose(n-k, draws-x), choose(n, draws))
                for x in range(minimum, min(k, draws)+1)), Fraction())


@dataclass(frozen=True)
class Target:
    ids: frozenset[str]
    count: int = 1
    goal: TargetGoal = TargetGoal.ACQUIRE
    horizon: TargetHorizon = TargetHorizon.CURRENT_TURN
    destination: str = ''
    ability: str = ''

    def __post_init__(self):
        object.__setattr__(self, 'goal', TargetGoal(self.goal))
        object.__setattr__(self, 'horizon', TargetHorizon(self.horizon))

    def to_dict(self):
        return dict(ids=sorted(self.ids),count=self.count,goal=self.goal.value,
                    horizon=self.horizon.value,destination=self.destination,ability=self.ability)

    @classmethod
    def from_dict(cls,data):
        return cls(frozenset(data.get('ids',data.get('card_ids',[]))),data.get('count',1),
                   data.get('goal',TargetGoal.ACQUIRE),data.get('horizon',TargetHorizon.CURRENT_TURN),
                   data.get('destination',''),data.get('ability',''))


def validate_targets(state, targets, mode):
    if not 1 <= len(targets) <= 4:
        raise ValueError("請設定一至四個目標條件。")
    if mode not in {'AND', 'OR'}:
        raise ValueError("目標運算子必須為 AND 或 OR。")
    for t in targets:
        if not t.ids or not t.ids <= state.deck.cards.keys():
            raise ValueError("目標版本不存在於牌組。")
        if type(t.count) is not int or not 1 <= t.count <= 60:
            raise ValueError("每個目標需求須為一至六十張。")


def exact_draw(state: GameState, targets, draws, mode='AND', cancel=None):
    from .deck_knowledge import analysis_state
    state=analysis_state(state)
    state.validate()
    if state.training and state.training.get('pending_search'):
        raise ValueError('請先完成待處理的檢索，再進行機率分析。')
    validate_targets(state, targets, mode)
    integer(draws, "抽牌張數")
    if draws > state.deck_size():
        raise ValueError("計畫抽牌張數超過實際剩餘牌庫；請調整抽牌計畫。")
    if state.known_deck_counts:return conditional_draw(state,targets,draws,mode,cancel)
    pool = state.pool()
    total = sum(pool.values())
    # The first n cards of a uniformly partitioned and shuffled unknown pool are
    # a uniform n-subset of that pool, even with unknown prizes removed.
    groups = defaultdict(int)
    for cid, q in pool.items():
        signature = tuple(int(cid in t.ids) for t in targets)
        groups[signature] += q
    initial = tuple(min(t.count, sum(state.zones['hand'].get(cid, 0) for cid in t.ids)) for t in targets)
    dp = {(0, initial): 1}
    processed = 0
    for signature, size in groups.items():
        if cancel and cancel():
            raise InterruptedError("分析已取消。")
        next_dp = defaultdict(int)
        remaining_after = total - processed - size
        for (used, values), weight in dp.items():
            low = max(0, draws-used-remaining_after)
            high = min(size, draws-used)
            for take in range(low, high+1):
                updated = tuple(min(t.count, v+s*take) for t, v, s in zip(targets, values, signature))
                next_dp[(used+take, updated)] += weight * choose(size, take)
        dp = next_dp
        processed += size
        if len(dp) > 500000:
            raise ValueError("目標組合過於複雜，請縮小目標數量或需求張數。")
    good = 0
    for (used, values), weight in dp.items():
        satisfied = [v >= t.count for t, v in zip(targets, values)]
        if used == draws and (all(satisfied) if mode == 'AND' else any(satisfied)):
            good += weight
    return Fraction(good, choose(total, draws))


def conditional_draw(state,targets,draws,mode,cancel=None):
    groups=defaultdict(int)
    for cid,q in state.pool().items():
        known=cid in state.known_deck_counts
        quantity=state.known_deck_counts[cid] if known else q
        groups[(tuple(int(cid in t.ids) for t in targets),known)]+=quantity
    initial=tuple(min(t.count,sum(state.zones['hand'].get(cid,0) for cid in t.ids)) for t in targets)
    dp={(0,0,initial):1}
    known_total=sum(state.known_deck_counts.values())
    unknown_total=sum(q for (sig,known),q in groups.items() if not known)
    for (sig,known),quantity in groups.items():
        if cancel and cancel():raise InterruptedError('分析已取消。')
        new=defaultdict(int)
        for (used,uncertain,values),weight in dp.items():
            for take in range(min(quantity,draws-used)+1):
                updated=tuple(min(t.count,v+s*take) for t,v,s in zip(targets,values,sig))
                new[(used+take,uncertain+(0 if known else take),updated)]+=weight*choose(quantity,take)
        dp=new
        if len(dp)>500000:raise ValueError('條件組合過於複雜，請縮小目標數量。')
    total=Fraction()
    for (used,uncertain,values),weight in dp.items():
        goals=[value>=t.count for value,t in zip(values,targets)]
        if used==draws and (all(goals) if mode=='AND' else any(goals)) and choose(unknown_total,uncertain):
            total+=Fraction(weight*choose(state.deck_size()-known_total,uncertain),choose(unknown_total,uncertain))
    return total/choose(state.deck_size(),draws)


def prize_distribution(state, ids):
    pool = state.pool()
    total = sum(pool.values())
    key_count = sum(pool[cid] for cid in ids)
    prizes = state.unknown_prizes
    known = sum(state.zones['prize'].get(cid, 0) for cid in ids)
    dist = []
    for hidden in range(max(0, prizes-(total-key_count)), min(key_count, prizes)+1):
        p = Fraction(choose(key_count, hidden)*choose(total-key_count, prizes-hidden), choose(total, prizes))
        dist.append({"unknown_prize_keys": hidden, "total_prize_keys": known+hidden,
                     "deck_keys": key_count-hidden, "probability": float(p)})
    return dist


def analyze(state, targets, current_draws=0, next_extra_draws=0, mode='AND', cancel=None):
    integer(current_draws)
    integer(next_extra_draws)
    p_now = exact_draw(state, targets, current_draws, mode, cancel)
    size = state.deck_size()
    p_start = p_end = None
    if current_draws+1 <= size:
        p_start = exact_draw(state, targets, current_draws+1, mode, cancel)
    if current_draws+1+next_extra_draws <= size:
        p_end = exact_draw(state, targets, current_draws+1+next_extra_draws, mode, cancel)
    conditional = (p_end-p_now)/(1-p_now) if p_end is not None and p_now < 1 else None
    return {"current": float(p_now), "next_start": None if p_start is None else float(p_start),
            "next_end": None if p_end is None else float(p_end),
            "next_given_failure": None if conditional is None else float(conditional),
            "deck_size": size, "unknown_pool": sum(state.pool().values()),
            "prizes": [prize_distribution(state, t.ids) for t in targets],
            "draw_methods": {"relation": mode, "requirements": [
                {"names": '／'.join(state.deck.cards[cid].name for cid in sorted(t.ids)),
                 "required": t.count, "held": sum(state.zones['hand'].get(cid, 0) for cid in t.ids),
                 "missing": max(0, t.count-sum(state.zones['hand'].get(cid, 0) for cid in t.ids))}
                for t in targets],
                "plans": {"current": current_draws, "next_start": current_draws+1 if p_start is not None else None,
                          "next_end": current_draws+1+next_extra_draws if p_end is not None else None}},
            "method": "精確組合計算", "current_draws": current_draws,
            "next_extra_draws": next_extra_draws, "mode": mode,
            "assumptions": "均勻未知牌庫／獎賞；無已知牌頂或牌底；不處理效果、洗回、棄牌、取獎賞、對手干擾；手牌僅增加。下回合含一次自然抽牌。"}
