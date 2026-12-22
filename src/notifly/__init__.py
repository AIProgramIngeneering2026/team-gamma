"""Notifly domain core — pure Python, no web framework, no DB drivers."""

from .domain.job import Job, JobStatus, InvalidTransitionError
from .domain.registry import Registry, UnknownOperationError
from .domain.dispatcher import Dispatcher
from .domain.errors import InvalidParametersError
from .tools.base import Tool, SendResult
from .tools.email_tool import EmailTool
from .tools.telegram_tool import TelegramTool
from .tools.webhook_tool import WebhookTool

__all__ = [
    "Job",
    "JobStatus",
    "InvalidTransitionError",
    "Registry",
    "UnknownOperationError",
    "Dispatcher",
    "InvalidParametersError",
    "Tool",
    "SendResult",
    "EmailTool",
    "TelegramTool",
    "WebhookTool",
]
