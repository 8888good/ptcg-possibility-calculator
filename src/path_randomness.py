"""Scoped hooks for hypothetical outcomes; inactive for ordinary analyses."""
from contextlib import contextmanager
from contextvars import ContextVar
_resolver=ContextVar('path_draw_resolver',default=None)

def prepare(state,count,kind='draw'):
    callback=_resolver.get()
    size=len(state.training['prizes']) if kind=='prize' else len(state.training['deck_order'])
    if callback:callback(state,min(count,size),kind)
    from .analysis_trace import random_result
    random_result(state,min(count,size),kind)

@contextmanager
def resolving(callback):
    token=_resolver.set(callback)
    try:yield
    finally:_resolver.reset(token)
