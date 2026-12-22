"""EmailTool — pure in-memory implementation for Practice 3 (no real SMTP)."""

from __future__ import annotations

import re
from typing import Any

from ..domain.errors import InvalidParametersError
from .base import SendResult, Tool

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailTool(Tool):
    @property
    def name(self) -> str:
        return "email"

    def validate(self, recipient: str, payload: dict[str, Any]) -> None:
        if not recipient or not isinstance(recipient, str):
            raise InvalidParametersError("recipient", "must be a non-empty string")
        if not _EMAIL_RE.match(recipient):
            raise InvalidParametersError("recipient", f"invalid email address: {recipient!r}")
        if "subject" not in payload or not str(payload.get("subject", "")).strip():
            raise InvalidParametersError("subject", "required and must be non-empty")
        if "body" not in payload or not str(payload.get("body", "")).strip():
            raise InvalidParametersError("body", "required and must be non-empty")

    def send(self, recipient: str, payload: dict[str, Any]) -> SendResult:
        # In Practice 3 we stay pure: simulate success.
        # Real SMTP will appear later; for now we only exercise the domain.
        try:
            self.validate(recipient, payload)
        except InvalidParametersError as exc:
            return SendResult(success=False, error=str(exc))
        return SendResult(
            success=True,
            external_id=f"email-msg-{hash((recipient, payload.get('subject'))) % 10_000_000}",
        )
