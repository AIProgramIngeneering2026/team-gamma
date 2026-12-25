"""JobRepository — interface used by the domain / API layer.

Domain never imports SQLite or FastAPI; storage is swapped via this protocol.
"""

from __future__ import annotations

from typing import Any, Protocol

from notifly.domain.job import Job


class JobRepository(Protocol):
    def save(self, job: Job) -> None:
        """Insert or update a Job. Must be transactional with related writes."""
        ...

    def get(self, job_id: str) -> Job | None:
        ...

    def find_by_idempotency_key(self, key: str) -> tuple[Job, dict[str, Any]] | None:
        """
        Return (job, request_body) for a stored idempotency key, or None.
        request_body is the original JSON body used to create the job.
        """
        ...

    def save_with_idempotency(
        self,
        job: Job,
        idempotency_key: str,
        request_body: dict[str, Any],
    ) -> Job:
        """
        Atomically:
          - store idempotency key → job_id + body
          - save job
        If key already exists with the same body, return the existing job.
        If key exists with a different body, raise IdempotencyConflictError.
        """
        ...
