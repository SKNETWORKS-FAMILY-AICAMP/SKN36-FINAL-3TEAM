"""Explicit trusted motion-version registry; never load user-selected files or code."""
from typing import Protocol
from types import MappingProxyType
from .contract import EvaluationInput, PolicyIdentity, VerifiedScore, require

class MotionPolicy(Protocol):
    identity: PolicyIdentity
    def preflight(self,inp:EvaluationInput) -> str | None: ...
    def evidence_request(self,inp:EvaluationInput) -> dict: ...
    def validate_evidence(self,inp:EvaluationInput,raw:dict) -> str | None: ...
    def grade_request(self,inp:EvaluationInput,raw:dict) -> dict: ...
    def validate_grade(self,inp:EvaluationInput,evidence:dict,grade:dict) -> None: ...
    def count_request(self,inp:EvaluationInput) -> dict: ...
    def finalize(self,inp:EvaluationInput,evidence:dict,grade:dict,count:dict,model:str) -> VerifiedScore: ...

class MotionRegistry:
    def __init__(self,policies=()):
        versions={}
        for policy in policies:
            identity=policy.identity
            require(isinstance(identity,PolicyIdentity),"invalid identity")
            identity.validate()
            key=(identity.motion_id,identity.rubric_version)
            require(key not in versions,"duplicate policy version")
            versions[key]=(identity,policy)
        self._policies=MappingProxyType(versions)

    def resolve(self,motion_id:str,rubric_version:str):
        registered=self._policies.get((motion_id,rubric_version))
        if registered is None:
            return None
        identity,policy=registered
        require(policy.identity==identity,"policy identity changed")
        return policy
