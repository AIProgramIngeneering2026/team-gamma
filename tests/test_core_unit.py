"""5.2 Модульные тесты ядра: Job, Registry, Dispatcher, Tool.

Имена: test_<что>_<условия>_<результат>. Структура AAA.
Внешние каналы — реальные in-memory Tools (без сети); Registry/Dispatcher без HTTP/БД.
"""

from __future__ import annotations

import pytest

from notifly.domain.dispatcher import Dispatcher
from notifly.domain.errors import InvalidParametersError
from notifly.domain.job import InvalidTransitionError, Job, JobStatus
from notifly.domain.registry import Registry, UnknownOperationError
from notifly.tools.base import SendResult, Tool
from notifly.tools.email_tool import EmailTool
from notifly.tools.telegram_tool import TelegramTool
from notifly.tools.webhook_tool import WebhookTool


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeFailingTool(Tool):
    """Tool that always fails send — for Dispatcher failure path."""

    @property
    def name(self) -> str:
        return "fake_fail"

    def validate(self, recipient: str, payload: dict) -> None:
        return None

    def send(self, recipient: str, payload: dict) -> SendResult:
        return SendResult(success=False, error="simulated delivery failure")


class FakeRaisingTool(Tool):
    """Tool that raises from send — Dispatcher must catch and mark failed."""

    @property
    def name(self) -> str:
        return "fake_raise"

    def validate(self, recipient: str, payload: dict) -> None:
        return None

    def send(self, recipient: str, payload: dict) -> SendResult:
        raise RuntimeError("boom")


@pytest.fixture
def registry() -> Registry:
    reg = Registry()
    reg.register(EmailTool())
    reg.register(TelegramTool())
    reg.register(WebhookTool())
    return reg


@pytest.fixture
def dispatcher(registry: Registry) -> Dispatcher:
    return Dispatcher(registry)


# ---------------------------------------------------------------------------
# Job — positive
# ---------------------------------------------------------------------------


def test_job_create_starts_in_accepted():
    # Arrange / Act
    job = Job(channel="email", recipient="a@b.com", payload={"subject": "s", "body": "b"})
    # Assert
    assert job.status == JobStatus.ACCEPTED
    assert not job.is_terminal


def test_job_happy_path_accepted_to_delivered():
    job = Job(channel="email", recipient="a@b.com", payload={"subject": "s", "body": "b"})
    job.start_sending()
    assert job.status == JobStatus.SENDING
    job.mark_delivered()
    assert job.status == JobStatus.DELIVERED
    assert job.is_terminal


def test_job_cancel_from_accepted_succeeds():
    job = Job(channel="email", recipient="a@b.com", payload={"subject": "s", "body": "b"})
    job.cancel()
    assert job.status == JobStatus.CANCELLED


# ---------------------------------------------------------------------------
# Job — negative + parametrized transitions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "from_status,to_status",
    [
        (JobStatus.ACCEPTED, JobStatus.DELIVERED),  # skip sending
        (JobStatus.ACCEPTED, JobStatus.FAILED),
        (JobStatus.SENDING, JobStatus.ACCEPTED),  # back
        (JobStatus.SENDING, JobStatus.CANCELLED),
        (JobStatus.DELIVERED, JobStatus.SENDING),
        (JobStatus.DELIVERED, JobStatus.CANCELLED),
        (JobStatus.FAILED, JobStatus.DELIVERED),
        (JobStatus.CANCELLED, JobStatus.ACCEPTED),
        (JobStatus.CANCELLED, JobStatus.SENDING),
    ],
)
def test_job_forbidden_transition_raises_invalid_transition(from_status, to_status):
    # Arrange
    job = Job(channel="email", recipient="a@b.com", payload={"subject": "s", "body": "b"})
    job.status = from_status
    # Act / Assert
    with pytest.raises(InvalidTransitionError) as ei:
        job.transition_to(to_status)
    assert ei.value.code == "invalid_state_transition"
    assert job.status == from_status  # unchanged


def test_job_cancel_from_delivered_raises():
    job = Job(channel="email", recipient="a@b.com", payload={"subject": "s", "body": "b"})
    job.start_sending()
    job.mark_delivered()
    with pytest.raises(InvalidTransitionError):
        job.cancel()


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_registry_get_known_channel_returns_tool(registry: Registry):
    tool = registry.get("email")
    assert tool.name == "email"


def test_registry_get_unknown_channel_raises_unknown_operation(registry: Registry):
    with pytest.raises(UnknownOperationError) as ei:
        registry.get("sms")
    assert ei.value.code == "unknown_operation"
    assert "sms" in ei.value.message


# ---------------------------------------------------------------------------
# Tool — invalid params (parametrized)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "channel,recipient,payload,field",
    [
        ("email", "not-email", {"subject": "s", "body": "b"}, "recipient"),
        ("email", "a@b.com", {"subject": "", "body": "b"}, "subject"),
        ("email", "a@b.com", {"subject": "s", "body": ""}, "body"),
        ("telegram", "bad", {"text": "hi"}, "recipient"),
        ("telegram", "@user", {"text": ""}, "text"),
        ("webhook", "ftp://x", {"x": 1}, "recipient"),
        ("webhook", "not-a-url", {"x": 1}, "recipient"),
    ],
)
def test_tool_validate_invalid_params_raises_with_field(
    registry: Registry, channel, recipient, payload, field
):
    tool = registry.get(channel)
    with pytest.raises(InvalidParametersError) as ei:
        tool.validate(recipient, payload)
    assert ei.value.field == field
    assert ei.value.code == "invalid_parameters"


def test_email_tool_validate_valid_params_ok():
    EmailTool().validate("user@example.com", {"subject": "Hi", "body": "Body"})


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def test_dispatcher_create_and_dispatch_happy_path(dispatcher: Dispatcher):
    job = dispatcher.create_job(
        channel="email",
        recipient="a@b.com",
        payload={"subject": "Hi", "body": "Hello"},
    )
    assert job.status == JobStatus.ACCEPTED
    result = dispatcher.dispatch(job)
    assert result.status == JobStatus.DELIVERED


def test_dispatcher_unknown_channel_on_create_raises(dispatcher: Dispatcher):
    with pytest.raises(UnknownOperationError):
        dispatcher.create_job(channel="sms", recipient="x", payload={})


def test_dispatcher_invalid_params_before_transition(dispatcher: Dispatcher):
    job = dispatcher.create_job(
        channel="email",
        recipient="bad",
        payload={"subject": "s", "body": "b"},
    )
    with pytest.raises(InvalidParametersError):
        dispatcher.dispatch(job)
    assert job.status == JobStatus.ACCEPTED  # not moved


def test_dispatcher_tool_failure_marks_job_failed():
    reg = Registry()
    reg.register(FakeFailingTool())
    disp = Dispatcher(reg)
    job = disp.create_job(channel="fake_fail", recipient="x", payload={})
    result = disp.dispatch(job)
    assert result.status == JobStatus.FAILED
    assert result.error is not None


def test_dispatcher_tool_exception_marks_job_failed():
    reg = Registry()
    reg.register(FakeRaisingTool())
    disp = Dispatcher(reg)
    job = disp.create_job(channel="fake_raise", recipient="x", payload={})
    result = disp.dispatch(job)
    assert result.status == JobStatus.FAILED
    assert "boom" in (result.error or "")


def test_dispatcher_cancel_only_from_accepted(dispatcher: Dispatcher):
    job = dispatcher.create_job(
        channel="email",
        recipient="a@b.com",
        payload={"subject": "s", "body": "b"},
    )
    dispatcher.dispatch(job)
    with pytest.raises(InvalidTransitionError):
        dispatcher.cancel(job)
