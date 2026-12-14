"""Typed analysis contracts; unknown or inapplicable probabilities stay None."""
from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum


class AcquisitionMethod(Enum):
    ALREADY_IN_HAND = 'already_in_hand'
    NATURAL_DRAW = 'natural_draw'
    SUPPORTER_DRAW = 'supporter_draw'
    ITEM_DRAW = 'item_draw'
    ABILITY_DRAW = 'ability_draw'
    STADIUM_DRAW = 'stadium_draw'
    ATTACK_DRAW = 'attack_draw'
    DECK_SEARCH = 'deck_search'
    DISCARD_RECOVERY = 'discard_recovery'
    PRIZE_ACQUISITION = 'prize_acquisition'
    DIRECT_TO_BENCH = 'direct_to_bench'
    DIRECT_TO_FIELD = 'direct_to_field'
    OTHER = 'other'


DRAW_METHODS = frozenset({AcquisitionMethod.NATURAL_DRAW, AcquisitionMethod.SUPPORTER_DRAW,
                         AcquisitionMethod.ITEM_DRAW, AcquisitionMethod.ABILITY_DRAW,
                         AcquisitionMethod.STADIUM_DRAW, AcquisitionMethod.ATTACK_DRAW})


class TargetGoal(Enum):
    ACQUIRE = 'acquire'
    HOLD_AT_END_OF_TURN = 'hold_at_end_of_turn'
    LEGALLY_USABLE = 'legally_usable'
    SUCCESSFULLY_PLAYED = 'successfully_played'
    DIRECT_TO_FIELD = 'direct_to_field'
    EVOLVE = 'evolve'
    ATTACH = 'attach'
    ACTIVATE_ABILITY = 'activate_ability'
    RESOLVE_EFFECT = 'resolve_effect'
    COMPLETE_COMBO = 'complete_combo'


class TargetHorizon(Enum):
    CURRENT_TURN = 'current_turn'
    NEXT_TURN_START = 'next_turn_start'
    NEXT_TURN_END = 'next_turn_end'
    CUMULATIVE = 'cumulative'


def json_value(value):
    if isinstance(value, Enum): return value.value
    if is_dataclass(value): return {f.name: json_value(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict): return {json_value(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)): return [json_value(v) for v in value]
    return value


@dataclass
class ProbabilityBreakdown:
    already_in_hand: float = 0.
    direct_draw: float = 0.
    deck_search: float = 0.
    discard_recovery: float = 0.
    prize_acquisition: float = 0.
    other_acquisition: float = 0.
    total_acquisition: float = 0.
    direct_to_field: float | None = None
    legally_usable: float | None = None
    successfully_played: float | None = None
    effect_resolved: float | None = None
    acquisition_with_supporter_available: float | None = None
    acquisition_with_supporter_unavailable: float | None = None
    acquired_but_never_usable: float | None = None
    held_at_end_of_turn: float = 0.
    successfully_entered: float | None = None
    successfully_evolved: float | None = None
    successfully_attached: float | None = None
    goal_success: float | None = None
    combo_completed: float | None = None
    ability_activated: float | None = None
    tool_attached: float | None = None
    tool_effect_active: float | None = None
    stadium_placed: float | None = None
    stadium_effect_used: float | None = None
    normal_energy_attached: float | None = None
    effect_energy_attached: float | None = None
    designated_energy_attached: float | None = None
    energy_requirement_satisfied: float | None = None
    first_acquisition: dict[str, float] = field(default_factory=dict)
    ever_acquisition: dict[str, float] = field(default_factory=dict)
    last_completion_method: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            values = value.values() if isinstance(value, dict) else [value]
            if any(v is not None and (not isinstance(v, (int, float)) or not 0 <= v <= 1) for v in values):
                raise ValueError(f'{f.name} 的機率須為0至1或None。')

    def to_dict(self): return json_value(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        # Preserve the engine's established raw keys in the typed model without
        # conflating generic attachment with a Tool's effect actually applying.
        for canonical, raw in {'ability_activated':'ability_used',
                               'first_acquisition':'first_methods',
                               'ever_acquisition':'ever_methods',
                               'last_completion_method':'completion_methods',
                               'tool_effect_active':'tool_effect_applied'}.items():
            if canonical not in data and raw in data: data[canonical] = data[raw]
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})


@dataclass
class TurnProbabilityReport:
    current_turn: ProbabilityBreakdown = field(default_factory=ProbabilityBreakdown)
    next_turn_start: ProbabilityBreakdown | None = None
    next_turn: ProbabilityBreakdown | None = None
    cumulative: ProbabilityBreakdown | None = None
    next_turn_given_current_failure: float | None = None
    assumptions: list[str] = field(default_factory=list)

    def __post_init__(self):
        value = self.next_turn_given_current_failure
        if value is not None and (not isinstance(value, (int, float)) or not 0 <= value <= 1):
            raise ValueError('本回合失敗條件下的下回合成功率須為0至1或None。')

    def to_dict(self): return json_value(self)

    @classmethod
    def from_dict(cls, data):
        result = dict(data)
        for key in ('current_turn', 'next_turn_start', 'next_turn', 'cumulative'):
            if isinstance(result.get(key), dict): result[key] = ProbabilityBreakdown.from_dict(result[key])
        return cls(**{f.name: result[f.name] for f in fields(cls) if f.name in result})


@dataclass
class GameEvent:
    kind: str
    card_id: str = ''
    token: str = ''
    source_zone: str = ''
    destination_zone: str = ''
    acquisition_method: AcquisitionMethod | None = None
    source_card_id: str = ''
    turn: int = 0
    action_index: int = 0
    supporter_used: bool = False
    supporter_usage_count: int = 0
    supporter_usage_limit: int = 1
    restrictions: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    @property
    def method(self): return self.acquisition_method

    def to_dict(self): return json_value(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        if data.get('acquisition_method') is not None:
            data['acquisition_method'] = AcquisitionMethod(data['acquisition_method'])
        return cls(**data)
