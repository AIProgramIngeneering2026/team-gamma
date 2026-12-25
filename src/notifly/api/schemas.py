"""Pydantic schemas aligned with openapi.yaml."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CreateNotificationRequest(BaseModel):
    channel: str = Field(..., description="email | telegram | webhook")
    recipient: str
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class Notification(BaseModel):
    id: str
    channel: str
    recipient: str
    payload: dict[str, Any]
    status: str
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None
