"""TelegramTool — pure in-memory implementation for Practice 3."""

from __future__ import annotations

from typing import Any

from ..domain.errors import InvalidParametersError
from .base import SendResult, Tool


class TelegramTool(Tool):
    @property
    def name(self) -> str:
        return "telegram"

    def validate(self, recipient: str, payload: dict[str, Any]) -> None:
        if not recipient or not isinstance(recipient, str):
            raise InvalidParametersError("recipient", "must be a non-empty string")
        # accept numeric chat_id or @username
        if not (recipient.lstrip("-").isdigit() or recipient.startswith("@")):
            raise InvalidParametersError(
                "recipient",
                "must be numeric chat_id or @username",
            )
        if "text" not in payload or not str(payload.get("text", "")).strip():
            raise InvalidParametersError("text", "required and must be non-empty")

    def send(self, recipient: str, payload: dict[str, Any]) -> SendResult:
        try:
            self.validate(recipient, payload)
        except InvalidParametersError as exc:
            return SendResult(success=False, error=str(exc))
        return SendResult(
            success=True,
            external_id=f"tg-msg-{hash((recipient, payload.get('text'))) % 10_000_000}",
        )
