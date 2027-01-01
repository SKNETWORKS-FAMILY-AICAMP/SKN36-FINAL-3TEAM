"""Server-side evaluation interfaces. No Django or network dependency."""
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any

class ContractViolation(ValueError):
    """Invalid or unverified evaluation data."""

def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractViolation(message)

def nonempty(value: object) -> bool:
    return isinstance(value,str) and bool(value.strip()) and "\0" not in value

@dataclass(frozen=True)
class PolicyIdentity:
    motion_id: str
    rubric_version: str
    manifest_sha256: str
    model: str

    def validate(self) -> None:
        require(all(nonempty(x) for x in (self.motion_id,self.rubric_version,self.model)), "invalid policy identity")
        require(len(self.motion_id)<=50 and len(self.rubric_version)<=50 and len(self.model)<=100, "identity too long")
        require(isinstance(self.manifest_sha256,str) and re.fullmatch(r"[0-9a-f]{64}",self.manifest_sha256) is not None, "invalid manifest digest")

@dataclass(frozen=True)
class EvaluationInput:
    motion_id: str
    rubric_version: str
    level: str
    transcript: str
    feedback_language: str = "ko"
    recording_duration_ms: int | None = None
    recording_stop_reason: str = "unknown"
    stt_diagnostic: dict | None = None

    def validate(self) -> None:
        require(nonempty(self.motion_id) and nonempty(self.rubric_version) and len(self.motion_id)<=50 and len(self.rubric_version)<=50,"invalid identity")
        require(self.level in ("beginner","intermediate","advanced"),"invalid level")
        require(isinstance(self.transcript,str) and "\0" not in self.transcript and len(self.transcript)<=25000,"invalid transcript")
        require(self.feedback_language in ("ko","en","zh"),"invalid language")
        ms=self.recording_duration_ms
        require(ms is None or type(ms) is int and 0<=ms<=120000,"invalid duration")
        require(self.recording_stop_reason in ("unknown","manual","time_limit","technical_error"),"invalid stop reason")
        require(self.recording_stop_reason!="time_limit" or ms==120000,"time_limit requires verified duration")
        require(self.stt_diagnostic is None or isinstance(self.stt_diagnostic,dict),"invalid diagnostic")

@dataclass(frozen=True)
class Criterion:
    key: str
    score: int
    reason: str

@dataclass(frozen=True)
class VerifiedScore:
    """Returned by a trusted registered policy after full semantic validation.
    Values (including bounds) are not allowed from a client or raw model response.
    A provisional diagnostic may carry a reason, in which case display is blocked.
    """
    criteria: tuple[Criterion,...] = ()
    quality_cap: int | None = None
    repetition_cap: int | None = None
    grade: str | None = None
    correction: str | None = None
    feedback: tuple[dict,...] = ()
    completed_repetitions: int | None = None
    reported_score: int | None = None
    deferred_reason: str | None = None

    @classmethod
    def deferred(cls, reason: str):
        return cls(deferred_reason=reason)

class OutcomeStatus(StrEnum):
    COMPLETED="completed"
    DEFERRED="deferred"
    FAILED="failed"

@dataclass(frozen=True)
class EvaluationOutcome:
    status: OutcomeStatus
    reason: str | None = None
    diagnostic_score: int | None = None
    _learner_payload: dict[str,Any] | None = None

    def learner_result(self) -> dict | None:
        """Only completed, validated results may cross the public boundary."""
        return deepcopy(self._learner_payload) if self.status is OutcomeStatus.COMPLETED else None
