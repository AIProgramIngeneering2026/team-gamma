"""Registry — maps channel name → Tool instance.

Dispatcher never imports concrete Tools; it only talks to Registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .errors import DomainError

if TYPE_CHECKING:
    from ..tools.base import Tool


class UnknownOperationError(DomainError):
    """Raised when Registry cannot find a Tool for the requested channel."""

    def __init__(self, operation: str):
        super().__init__(
            f"Unknown operation/channel: '{operation}'",
            code="unknown_operation",
        )
        self.operation = operation


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a Tool under its .name. Overwrites if already present."""
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        """Return Tool by name or raise UnknownOperationError."""
        try:
            return self._tools[name]
        except KeyError:
            raise UnknownOperationError(name) from None

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return list(self._tools.keys())
