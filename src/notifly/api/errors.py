"""Unified API error format.

Body always:
  {
    "code": "machine_readable_code",
    "message": "human readable",
    "details": { ... optional field-level info ... }
  }

No stack traces, file paths, or SQL in responses.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from notifly.domain.errors import DomainError, InvalidParametersError
from notifly.domain.job import InvalidTransitionError
from notifly.domain.registry import UnknownOperationError
from notifly.storage.memory import IdempotencyConflictError


def error_body(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if details:
        body["details"] = details
    return body


def domain_error_to_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, InvalidParametersError):
        return JSONResponse(
            status_code=400,
            content=error_body(
                "invalid_parameters",
                exc.message,
                details={"field": exc.field},
            ),
        )
    if isinstance(exc, UnknownOperationError):
        return JSONResponse(
            status_code=400,
            content=error_body(
                "unknown_operation",
                exc.message,
                details={"operation": exc.operation},
            ),
        )
    if isinstance(exc, InvalidTransitionError):
        return JSONResponse(
            status_code=409,
            content=error_body(
                "invalid_state_transition",
                exc.message,
                details={
                    "job_id": exc.job_id,
                    "from": exc.from_status.value,
                    "to": exc.to_status.value,
                },
            ),
        )
    if isinstance(exc, IdempotencyConflictError):
        return JSONResponse(
            status_code=409,
            content=error_body(
                "idempotency_conflict",
                str(exc),
                details={"key": exc.key},
            ),
        )
    if isinstance(exc, DomainError):
        return JSONResponse(
            status_code=400,
            content=error_body(exc.code, exc.message),
        )
    # Unexpected — still no traceback in body
    return JSONResponse(
        status_code=500,
        content=error_body("internal_error", "Internal server error"),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return domain_error_to_response(exc)
