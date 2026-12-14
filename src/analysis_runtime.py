"""Thread-local fast count queries inside validated, atomic calculations.

Public inputs and every completed executor transition still run full validate.
No validation cache survives a calculation or skips mutable user input checks.
"""
from contextvars import ContextVar
from functools import wraps

validated_calculation=ContextVar('validated_calculation',default=False)

def calculation(function):
    @wraps(function)
    def run(*args,**kwargs):
        first=args[0] if args else None
        if not validated_calculation.get():
            if hasattr(first,'validate'):first.validate()
            elif hasattr(first,'nodes'):
                node_id=kwargs.get('node_id') or (args[3] if len(args)>3 else None) or first.current_id
                for particle in first.nodes[node_id].particles:particle.state.validate()
        token=validated_calculation.set(True)
        try:return function(*args,**kwargs)
        finally:validated_calculation.reset(token)
    return run
