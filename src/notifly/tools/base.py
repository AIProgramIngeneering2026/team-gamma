"""Tool contract (from Practice 2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SendResult:
    success: bool
    external_id: str | None = None
    error: str | None = None
    raw_response: Any = field(default=None, repr=False)


class Tool(ABC):
    """
    Common contract for delivery channels.

    - validate() is called by Dispatcher before send().
    - send() must never raise; all failures become SendResult(success=False).
    """

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def validate(self, recipient: str, payload: dict[str, Any]) -> None:
        """
        Raise InvalidParametersError(field=..., message=...) on bad input.
        """
        ...

    @abstractmethod
    def send(self, recipient: str, payload: dict[str, Any]) -> SendResult:
        """
        Perform the delivery.
        Must not raise — return SendResult(success=False, error=...) instead.
        """
        ...
