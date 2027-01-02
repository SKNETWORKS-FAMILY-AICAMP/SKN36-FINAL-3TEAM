"""Run independently validated stages without writing to a database or logging input.

The injected provider must be a server-owned callback. The public request API must
never construct VerifiedScore, choose a provider, or provide trusted recording metadata.
"""
from copy import deepcopy
from dataclasses import asdict
from .contract import (EvaluationInput, EvaluationOutcome, OutcomeStatus, ContractViolation,
                       VerifiedScore, nonempty, require)
from .motions import MotionRegistry
from .provider import Provider, ProviderReply, ProviderFailure, DisabledProvider
from .score import calculate_score

_DEFERRED=frozenset(("no_speech","low_stt_confidence","poor_audio_quality","recording_interrupted",
                     "rubric_method_review","repetition_evidence_unverified"))

def _defer(reason, score=None):
    # Never return provider-written prose, raw payloads, or unknown reason codes.
    return EvaluationOutcome(OutcomeStatus.DEFERRED,reason if reason in _DEFERRED else "rubric_method_review",score)

class EvaluationEngine:
    def __init__(self,registry:MotionRegistry,provider:Provider|None=None):
        self._registry=registry
        self._provider=provider if provider is not None else DisabledProvider()

    def _call(self,stage,request,model):
        require(isinstance(request,dict),"invalid stage request")
        reply=self._provider(stage,deepcopy(request))
        require(isinstance(reply,ProviderReply) and reply.model==model and isinstance(reply.raw,dict),"invalid response identity")
        return deepcopy(reply.raw)

    def evaluate(self,inp:EvaluationInput) -> EvaluationOutcome:
        try:
            require(isinstance(inp,EvaluationInput),"invalid input type")
            inp.validate()
        except ContractViolation:
            return EvaluationOutcome(OutcomeStatus.FAILED,"invalid_input")
        try:
            policy=self._registry.resolve(inp.motion_id,inp.rubric_version)
            if policy is None:
                return EvaluationOutcome(OutcomeStatus.FAILED,"unsupported_rubric")
            if inp.recording_stop_reason=="technical_error":
                return _defer("recording_interrupted")
            if not inp.transcript.strip():
                return _defer("no_speech")
            if reason:=policy.preflight(inp):
                return _defer(reason)
            model=policy.identity.model
            evidence=self._call("evidence",policy.evidence_request(inp),model)
            if reason:=policy.validate_evidence(inp,evidence):
                return _defer(reason)
            grade=self._call("grade",policy.grade_request(inp,evidence),model)
            policy.validate_grade(inp,evidence,grade)
            count=self._call("count",policy.count_request(inp),model)
            verified=policy.finalize(inp,evidence,grade,count,model)
            require(isinstance(verified,VerifiedScore),"unverified result")
            if not verified.criteria:
                require(nonempty(verified.deferred_reason) and verified.reported_score is None,"empty score without deferral")
                return _defer(verified.deferred_reason)
            calc=calculate_score(verified.criteria,verified.quality_cap,verified.repetition_cap)
            require(type(verified.reported_score) is int and verified.reported_score==calc.final_score,"aggregate mismatch")
            if verified.deferred_reason:
                return _defer(verified.deferred_reason,calc.final_score)
            require(nonempty(verified.grade) and nonempty(verified.correction),"missing grade or correction")
            require(type(verified.completed_repetitions) is int and verified.completed_repetitions>=0,"invalid repetition count")
            require(isinstance(verified.feedback,tuple) and all(isinstance(x,dict) for x in verified.feedback),"invalid feedback")
            display={"overallScore":calc.final_score,"grade":verified.grade,
                     "criteria":[asdict(c) for c in verified.criteria],"correction":verified.correction,
                     "feedback":deepcopy(list(verified.feedback)),"completedRepetitions":verified.completed_repetitions,
                     "appliedCaps":{"quality":verified.quality_cap,"repetition":verified.repetition_cap},
                     "rubricVersion":inp.rubric_version}
            return EvaluationOutcome(OutcomeStatus.COMPLETED,diagnostic_score=calc.final_score,_learner_payload=display)
        except ProviderFailure:
            return EvaluationOutcome(OutcomeStatus.FAILED,"provider_error")
        except ContractViolation:
            return EvaluationOutcome(OutcomeStatus.FAILED,"contract_rejected")
        except Exception:
            # Worker later records a sanitized error category; no transcript leakage.
            return EvaluationOutcome(OutcomeStatus.FAILED,"internal_error")
