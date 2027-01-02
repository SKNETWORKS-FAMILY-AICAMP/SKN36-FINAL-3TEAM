"""One deterministic aggregate from already calibrated trusted criteria/bounds."""
from dataclasses import dataclass
from types import MappingProxyType
from .contract import Criterion, nonempty, require

WEIGHTS = MappingProxyType({"completeness":30,"accuracy":30,"structure":15,"teaching":15,"naturalness":10})

@dataclass(frozen=True)
class CalculatedScore:
    base_score: int
    final_score: int

def calculate_score(criteria: tuple[Criterion,...], quality_cap: int, repetition_cap: int) -> CalculatedScore:
    require(isinstance(criteria,(tuple,list)) and len(criteria)==len(WEIGHTS), "invalid criteria count")
    require(all(isinstance(c,Criterion) and isinstance(c.key,str) and type(c.score) is int and 0<=c.score<=100 and nonempty(c.reason) for c in criteria),"invalid criterion")
    require({c.key for c in criteria}==set(WEIGHTS),"missing or duplicate criterion")
    require(all(type(c) is int and 0<=c<=100 for c in (quality_cap,repetition_cap)),"invalid score ceiling")
    # Integer half-up, identical to existing Django rubric weights.
    base=(sum(c.score*WEIGHTS[c.key] for c in criteria)+50)//100
    return CalculatedScore(base,min(base,quality_cap,repetition_cap))
