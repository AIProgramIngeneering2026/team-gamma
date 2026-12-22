"""WebhookTool — pure in-memory implementation for Practice 3."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from ..domain.errors import InvalidParametersError
from .base import SendResult, Tool


class WebhookTool(Tool):
    @property
    def name(self) -> str:
        return "webhook"

    def validate(self, recipient: str, payload: dict[str, Any]) -> None:
        if not recipient or not isinstance(recipient, str):
            raise InvalidParametersError("recipient", "must be a non-empty string")
        parsed = urlparse(recipient)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise InvalidParametersError(
                "recipient",
                "must be an absolute http(s) URL",
            )
        if not isinstance(payload, dict):
            raise InvalidParametersError("payload", "must be a dict")

    def send(self, recipient: str, payload: dict[str, Any]) -> SendResult:
        try:
            self.validate(recipient, payload)
        except InvalidParametersError as exc:
            return SendResult(success=False, error=str(exc))
        return SendResult(
            success=True,
            external_id=f"wh-{hash(recipient) % 10_000_000}",
        )
