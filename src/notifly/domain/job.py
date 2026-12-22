"""Job — notification with explicit state machine.

States (from Practice 2 diagram):
  accepted → sending → delivered
                     → failed
  accepted → cancelled

All other transitions are forbidden and raise InvalidTransitionError.
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from .errors import DomainError


class JobStatus(str, Enum):
    ACCEPTED = "accepted"
    SENDING = "sending"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Allowed transitions: from_status → set of allowed to_status
_ALLOWED: dict[JobStatus, set[JobStatus]] = {
    JobStatus.ACCEPTED: {JobStatus.SENDING, JobStatus.CANCELLED},
    JobStatus.SENDING: {JobStatus.DELIVERED, JobStatus.FAILED},
    JobStatus.DELIVERED: set(),
    JobStatus.FAILED: set(),
    JobStatus.CANCELLED: set(),
}


class InvalidTransitionError(DomainError):
    """Raised when a transition is not allowed by the state machine."""

    def __init__(self, job_id: str, from_status: JobStatus, to_status: JobStatus):
        msg = (
            f"Invalid transition for job {job_id}: "
            f"{from_status.value} → {to_status.value}"
        )
        super().__init__(msg, code="invalid_state_transition")
        self.job_id = job_id
        self.from_status = from_status
        self.to_status = to_status


class Job:
    """Notification Job. Transition rules live here, not in callers."""

    def __init__(
        self,
        channel: str,
        recipient: str,
        payload: dict[str, Any],
        *,
        job_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        self.id = job_id or str(uuid4())
        self.channel = channel
        self.recipient = recipient
        self.payload = dict(payload)
        self.metadata = dict(metadata or {})
        self.status = JobStatus.ACCEPTED
        self.error: str | None = None

    # ------------------------------------------------------------------
    # State machine
    # ------------------------------------------------------------------

    def can_transition(self, to: JobStatus) -> bool:
        return to in _ALLOWED[self.status]

    def transition_to(self, to: JobStatus, *, error: str | None = None) -> None:
        """
        Perform a transition. Raises InvalidTransitionError if forbidden.
        The rule is enforced inside Job — callers cannot bypass it.
        """
        if not self.can_transition(to):
            raise InvalidTransitionError(self.id, self.status, to)
        self.status = to
        if error is not None:
            self.error = error

    # Convenience methods that encode the intended semantics

    def start_sending(self) -> None:
        self.transition_to(JobStatus.SENDING)

    def mark_delivered(self) -> None:
        self.transition_to(JobStatus.DELIVERED)

    def mark_failed(self, error: str) -> None:
        self.transition_to(JobStatus.FAILED, error=error)

    def cancel(self) -> None:
        """Only legal from ACCEPTED."""
        self.transition_to(JobStatus.CANCELLED)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def is_terminal(self) -> bool:
        return self.status in {
            JobStatus.DELIVERED,
            JobStatus.FAILED,
            JobStatus.CANCELLED,
        }

    def __repr__(self) -> str:
        return f"<Job id={self.id} status={self.status.value} channel={self.channel}>"
