"""FastAPI application — thin HTTP layer over domain + repository."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Path as PathParam, Request
from fastapi.responses import JSONResponse

from notifly.api.errors import domain_error_to_response, error_body, unhandled_exception_handler
from notifly.api.schemas import CreateNotificationRequest, Notification
from notifly.domain.dispatcher import Dispatcher
from notifly.domain.registry import Registry
from notifly.storage.memory import IdempotencyConflictError, InMemoryJobRepository
from notifly.storage.sqlite import SqliteJobRepository
from notifly.tools.email_tool import EmailTool
from notifly.tools.telegram_tool import TelegramTool
from notifly.tools.webhook_tool import WebhookTool


def _build_registry() -> Registry:
    reg = Registry()
    reg.register(EmailTool())
    reg.register(TelegramTool())
    reg.register(WebhookTool())
    return reg


def _job_to_response(job) -> dict[str, Any]:
    return Notification(
        id=job.id,
        channel=job.channel,
        recipient=job.recipient,
        payload=job.payload,
        status=job.status.value,
        error=job.error,
        metadata=job.metadata,
    ).model_dump()


def create_app(
    *,
    db_path: str | Path = ":memory:",
    use_memory: bool = False,
) -> FastAPI:
    """
    Factory for the FastAPI app.

    - use_memory=True → InMemoryJobRepository (unit tests)
    - otherwise SQLite + migrations
    """
    app = FastAPI(title="Notifly API", version="1.0.0")

    registry = _build_registry()
    dispatcher = Dispatcher(registry)

    if use_memory:
        repo: Any = InMemoryJobRepository()
    else:
        repo = SqliteJobRepository(db_path=db_path)
        repo.apply_migrations()

    app.state.repo = repo
    app.state.dispatcher = dispatcher
    app.state.registry = registry

    app.add_exception_handler(Exception, unhandled_exception_handler)

    # ------------------------------------------------------------------
    # Routes
    # ------------------------------------------------------------------

    @app.post("/notifications", response_model=None, status_code=201)
    def create_notification(
        body: CreateNotificationRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ):
        if not idempotency_key:
            return JSONResponse(
                status_code=400,
                content=error_body(
                    "missing_idempotency_key",
                    "Header Idempotency-Key is required",
                ),
            )

        request_body = body.model_dump()

        # Idempotent replay?
        existing = repo.find_by_idempotency_key(idempotency_key)
        if existing is not None:
            job, prev_body = existing
            if prev_body == request_body:
                return JSONResponse(status_code=200, content=_job_to_response(job))
            return domain_error_to_response(IdempotencyConflictError(idempotency_key))

        try:
            job = dispatcher.create_job(
                channel=body.channel,
                recipient=body.recipient,
                payload=body.payload,
                metadata=body.metadata,
            )
            # Validate early (before persist) so bad params don't create jobs
            tool = registry.get(body.channel)
            tool.validate(body.recipient, body.payload)
        except Exception as exc:
            return domain_error_to_response(exc)

        saved = repo.save_with_idempotency(job, idempotency_key, request_body)

        # Drive the state machine (accepted → sending → delivered|failed)
        # State change + result persist in one logical unit via save()
        try:
            dispatcher.dispatch(saved)
        except Exception as exc:
            # Validation already done; tool failures become failed status inside Job
            return domain_error_to_response(exc)

        repo.save(saved)
        return JSONResponse(status_code=201, content=_job_to_response(saved))

    @app.get("/notifications/{job_id}", response_model=None)
    def get_notification(job_id: str = PathParam(...)):
        job = repo.get(job_id)
        if job is None:
            return JSONResponse(
                status_code=404,
                content=error_body("not_found", f"Job '{job_id}' not found"),
            )
        return JSONResponse(status_code=200, content=_job_to_response(job))

    @app.post("/notifications/{job_id}/cancel", response_model=None)
    def cancel_notification(job_id: str = PathParam(...)):
        job = repo.get(job_id)
        if job is None:
            return JSONResponse(
                status_code=404,
                content=error_body("not_found", f"Job '{job_id}' not found"),
            )
        try:
            dispatcher.cancel(job)
        except Exception as exc:
            return domain_error_to_response(exc)
        repo.save(job)
        return JSONResponse(status_code=200, content=_job_to_response(job))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
