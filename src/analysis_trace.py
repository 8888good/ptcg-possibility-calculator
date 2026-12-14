"""Optional, read-only tracing of the very trials used for statistics."""
from contextvars import ContextVar
from contextlib import contextmanager
from collections import Counter

_sink=ContextVar('analysis_trace',default=None)

def record(kind,value):
    sink=_sink.get()
    if sink:sink((kind,value))

def random_result(state,count,kind):
    cards=state.training['prizes' if kind=='prize' else 'deck_order'][:count]
    record('random',[kind,dict(Counter(cards))])

@contextmanager
def tracing(sink):
    token=_sink.set(sink)
    try:yield
    finally:_sink.reset(token)
