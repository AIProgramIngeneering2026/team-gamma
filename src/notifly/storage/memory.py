"""In-memory repository for unit tests (no DB)."""

from __future__ import annotations

import copy
from typing import Any

from notifly.domain.job import Job


class IdempotencyConflictError(Exception):
    def __init__(self, key: str):
        super().__init__(f"Idempotency-Key '{key}' was reused with a different body")
        self.key = key
        self.code = "idempotency_conflict"


class InMemoryJobRepository:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        # key → (job_id, request_body)
        self._idem: dict[str, tuple[str, dict[str, Any]]] = {}

    def save(self, job: Job) -> None:
        self._jobs[job.id] = copy.deepcopy(job)

    def get(self, job_id: str) -> Job | None:
        job = self._jobs.get(job_id)
        return copy.deepcopy(job) if job else None

    def find_by_idempotency_key(self, key: str) -> tuple[Job, dict[str, Any]] | None:
        entry = self._idem.get(key)
        if not entry:
            return None
        job_id, body = entry
        job = self.get(job_id)
        if job is None:
            return None
        return job, copy.deepcopy(body)

    def save_with_idempotency(
        self,
        job: Job,
        idempotency_key: str,
        request_body: dict[str, Any],
    ) -> Job:
        existing = self.find_by_idempotency_key(idempotency_key)
        if existing is not None:
            prev_job, prev_body = existing
            if prev_body == request_body:
                return prev_job
            raise IdempotencyConflictError(idempotency_key)
        self._jobs[job.id] = copy.deepcopy(job)
        self._idem[idempotency_key] = (job.id, copy.deepcopy(request_body))
        return copy.deepcopy(job)
