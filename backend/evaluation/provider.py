"""No live provider is configured in this branch. Inject an authorized worker later."""
from dataclasses import dataclass
from typing import Protocol

class ProviderFailure(RuntimeError):
    """An external call could not return a valid response."""

@dataclass(frozen=True)
class ProviderReply:
    model: str
    raw: dict

class Provider(Protocol):
    def __call__(self,stage:str,request:dict) -> ProviderReply: ...

class DisabledProvider:
    def __call__(self,stage:str,request:dict) -> ProviderReply:
        raise ProviderFailure("External evaluation disabled")
