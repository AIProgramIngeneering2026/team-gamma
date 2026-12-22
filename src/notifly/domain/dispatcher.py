"""Dispatcher — orchestrates Job lifecycle using Registry + Tools.

Does not import any concrete Tool. New channels are added only by
registering them in the Registry.
"""

from __future__ import annotations

from typing import Any

from .job import Job, JobStatus
from .registry import Registry
from .errors import InvalidParametersError
from ..tools.base import SendResult


class Dispatcher:
    def __init__(self, registry: Registry):
        self.registry = registry

    def create_job(
        self,
        channel: str,
        recipient: str,
        payload: dict[str, Any],
        *,
        metadata: dict[str, Any] | None = None,
    ) -> Job:
        """
        Create a Job in ACCEPTED state.
        Does not yet call the Tool — caller decides when to dispatch.
        """
        # Early check that the channel exists
        self.registry.get(channel)  # raises UnknownOperationError if missing
        return Job(
            channel=channel,
            recipient=recipient,
            payload=payload,
            metadata=metadata,
        )

    def dispatch(self, job: Job) -> Job:
        """
        Drive the Job through the state machine:
          accepted → sending → delivered | failed

        - Gets Tool from Registry (no concrete knowledge).
        - Validates parameters via Tool.validate().
        - Calls Tool.send(); maps result / exception into Job transition.
        """
        if job.status != JobStatus.ACCEPTED:
            # Only start from accepted; any other state is a logic error of the caller
            from .job import InvalidTransitionError
            raise InvalidTransitionError(job.id, job.status, JobStatus.SENDING)

        tool = self.registry.get(job.channel)

        # Validate before touching the state machine
        try:
            tool.validate(job.recipient, job.payload)
        except InvalidParametersError:
            # Validation errors stay outside the Job lifecycle —
            # we do not move the Job at all; re-raise so caller can react.
            raise

        # Now enter the machine
        job.start_sending()

        try:
            result: SendResult = tool.send(job.recipient, job.payload)
        except Exception as exc:  # Tool must not raise, but we harden anyway
            job.mark_failed(f"tool_exception: {exc}")
            return job

        if result.success:
            job.mark_delivered()
        else:
            job.mark_failed(result.error or "unknown delivery error")

        return job

    def cancel(self, job: Job) -> Job:
        """Attempt cancellation. Only legal from ACCEPTED (enforced by Job)."""
        job.cancel()
        return job
