"""One boundary shared by simulation, paths, caches and presentation.

Keep the established NEXT_TURN_START meaning: before the natural draw.
Mixed target deadlines require the latest requested boundary, never beyond it.
"""
from enum import Enum

class AnalysisHorizon(str,Enum):
    CURRENT_TURN_END='current_turn'
    NEXT_TURN_START='next_turn_start'
    NEXT_TURN_END='next_turn_end'

    @classmethod
    def for_targets(cls,targets,override=None):
        order={'current_turn':0,'next_turn_start':1,'next_turn_end':2,'cumulative':2}
        needed=max(order[t.horizon.value] for t in targets)
        if override is not None:
            chosen=cls(override)
            if order[chosen.value]<needed:raise ValueError('分析範圍早於關鍵卡期限；請先調整關鍵卡期限。')
            return chosen
        return list(cls)[needed]

    @property
    def deadlines(self):
        if self is self.CURRENT_TURN_END:return ('current_turn',)
        if self is self.NEXT_TURN_START:return ('current_turn','next_turn_start')
        return ('current_turn','next_turn_start','next_turn_end','cumulative')

def unavailable_breakdown(template):
    return {**{key:({k:None for k in value} if isinstance(value,dict) else None) for key,value in template.items()},'analyzed':False}
