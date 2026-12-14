"""Thread-local work reporting. Timers measure time, never invent work."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass,asdict
from time import monotonic

_sink=ContextVar('analysis_progress_sink',default=None)

def work(stage,completed=0,total=None,nodes=0):
    sink=_sink.get()
    if sink:sink(stage,completed,total,nodes)

@contextmanager
def reporting(callback):
    token=_sink.set(callback)
    try:yield
    finally:_sink.reset(token)

@dataclass
class AnalysisProgress:
    analysis_id:str
    stage:str
    completed_work:int=0
    total_work:int|None=None
    processed_nodes:int=0
    elapsed_seconds:float=0
    percentage:float|None=None
    estimated_remaining_seconds:float|None=None
    is_estimated:bool=False

class ProgressReporter:
    def __init__(self,analysis_id,emit):
        self.analysis_id=analysis_id;self.emit=emit;self.started=monotonic();self.stage_started=self.started;self.last=0;self.stage=''
    def __call__(self,stage,completed=0,total=None,nodes=0):
        now=monotonic()
        if stage==self.stage and now-self.last<.08 and completed!=total:return
        if stage!=self.stage:self.stage_started=now
        self.stage=stage;self.last=now;elapsed=now-self.started
        # Completion of simulations alone is not completion of the report.
        percentage=100*completed/total if total and completed<total else None
        eta=(now-self.stage_started)*(total-completed)/completed if total and completed>5 and completed<total else None
        self.emit(AnalysisProgress(self.analysis_id,stage,completed,total,nodes,elapsed,percentage,eta).__dict__)
