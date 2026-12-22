"""
Practice 3 tests for Notifly domain core.

Covers:
  - happy path
  - every applicable villainy (З1–З6) against our state machine
  - unknown operation
  - invalid parameters (with field name)
"""

from __future__ import annotations

import pytest

from notifly import (
    Dispatcher,
    EmailTool,
    InvalidParametersError,
    InvalidTransitionError,
    Job,
    JobStatus,
    Registry,
    TelegramTool,
    UnknownOperationError,
    WebhookTool,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def registry() -> Registry:
    r = Registry()
    r.register(EmailTool())
    r.register(TelegramTool())
    r.register(WebhookTool())
    return r


@pytest.fixture
def dispatcher(registry: Registry) -> Dispatcher:
    return Dispatcher(registry)


def _email_payload() -> dict:
    return {"subject": "Hello", "body": "World"}


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_happy_path_email(dispatcher: Dispatcher):
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    assert job.status == JobStatus.ACCEPTED

    dispatcher.dispatch(job)
    assert job.status == JobStatus.DELIVERED
    assert job.error is None


def test_happy_path_telegram(dispatcher: Dispatcher):
    job = dispatcher.create_job("telegram", "@alice", {"text": "ping"})
    dispatcher.dispatch(job)
    assert job.status == JobStatus.DELIVERED


def test_happy_path_webhook(dispatcher: Dispatcher):
    job = dispatcher.create_job(
        "webhook",
        "https://hooks.example.com/notify",
        {"event": "test"},
    )
    dispatcher.dispatch(job)
    assert job.status == JobStatus.DELIVERED


def test_cancel_from_accepted(dispatcher: Dispatcher):
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.cancel(job)
    assert job.status == JobStatus.CANCELLED


# ---------------------------------------------------------------------------
# Злодейства (З1–З6) — each must be rejected by the core
# ---------------------------------------------------------------------------

def test_z1_transition_from_delivered(dispatcher: Dispatcher):
    """З1: попытка перехода из терминального состояния delivered."""
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.dispatch(job)
    assert job.status == JobStatus.DELIVERED

    with pytest.raises(InvalidTransitionError) as exc:
        job.start_sending()
    assert exc.value.code == "invalid_state_transition"
    assert job.status == JobStatus.DELIVERED  # state unchanged


def test_z2_cancel_from_delivered(dispatcher: Dispatcher):
    """З2: отмена уже доставленного уведомления."""
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.dispatch(job)

    with pytest.raises(InvalidTransitionError):
        dispatcher.cancel(job)
    assert job.status == JobStatus.DELIVERED


def test_z3_cancel_from_failed(dispatcher: Dispatcher):
    """З3: отмена из failed."""
    job = Job("email", "user@example.com", _email_payload())
    job.start_sending()
    job.mark_failed("simulated")

    with pytest.raises(InvalidTransitionError):
        job.cancel()
    assert job.status == JobStatus.FAILED


def test_z4_skip_states_accepted_to_delivered():
    """З4: пропуск состояния sending (accepted → delivered напрямую)."""
    job = Job("email", "user@example.com", _email_payload())
    assert job.status == JobStatus.ACCEPTED

    with pytest.raises(InvalidTransitionError):
        job.mark_delivered()
    assert job.status == JobStatus.ACCEPTED


def test_z5_double_cancel(dispatcher: Dispatcher):
    """З5: повторная отмена уже отменённого Job."""
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.cancel(job)
    assert job.status == JobStatus.CANCELLED

    with pytest.raises(InvalidTransitionError):
        dispatcher.cancel(job)
    assert job.status == JobStatus.CANCELLED


def test_z6_transition_from_cancelled_to_sending(dispatcher: Dispatcher):
    """З6: попытка «оживить» отменённый Job (cancelled → sending)."""
    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.cancel(job)

    with pytest.raises(InvalidTransitionError):
        job.start_sending()
    assert job.status == JobStatus.CANCELLED


# ---------------------------------------------------------------------------
# Unknown operation + invalid parameters
# ---------------------------------------------------------------------------

def test_unknown_operation(dispatcher: Dispatcher):
    with pytest.raises(UnknownOperationError) as exc:
        dispatcher.create_job("sms", "+7999", {"text": "hi"})
    assert exc.value.code == "unknown_operation"
    assert "sms" in str(exc.value)


def test_invalid_parameters_email_missing_subject(dispatcher: Dispatcher):
    job = dispatcher.create_job("email", "user@example.com", {"body": "only body"})
    with pytest.raises(InvalidParametersError) as exc:
        dispatcher.dispatch(job)
    assert exc.value.field == "subject"
    assert job.status == JobStatus.ACCEPTED  # Job not moved


def test_invalid_parameters_email_bad_address(dispatcher: Dispatcher):
    job = dispatcher.create_job("email", "not-an-email", _email_payload())
    with pytest.raises(InvalidParametersError) as exc:
        dispatcher.dispatch(job)
    assert exc.value.field == "recipient"


def test_invalid_parameters_telegram_missing_text(dispatcher: Dispatcher):
    job = dispatcher.create_job("telegram", "@bob", {})
    with pytest.raises(InvalidParametersError) as exc:
        dispatcher.dispatch(job)
    assert exc.value.field == "text"


# ---------------------------------------------------------------------------
# Registry / Dispatcher independence
# ---------------------------------------------------------------------------

def test_dispatcher_does_not_know_concrete_tools(registry: Registry):
    """New Tool can be added without touching Dispatcher."""
    class FakeTool:
        name = "fake"

        def validate(self, recipient, payload):
            pass

        def send(self, recipient, payload):
            from notifly.tools.base import SendResult
            return SendResult(success=True, external_id="fake-1")

    registry.register(FakeTool())  # type: ignore[arg-type]
    d = Dispatcher(registry)
    job = d.create_job("fake", "anyone", {})
    d.dispatch(job)
    assert job.status == JobStatus.DELIVERED


def test_tool_failure_becomes_failed_status(dispatcher: Dispatcher, monkeypatch):
    """Падение Tool (success=False) переводит Job в failed."""
    tool = dispatcher.registry.get("email")

    def always_fail(recipient, payload):
        from notifly.tools.base import SendResult
        return SendResult(success=False, error="smtp_timeout")

    monkeypatch.setattr(tool, "send", always_fail)

    job = dispatcher.create_job("email", "user@example.com", _email_payload())
    dispatcher.dispatch(job)
    assert job.status == JobStatus.FAILED
    assert "smtp_timeout" in (job.error or "")
