"""Domain-level errors shared across Job, Registry, Tools."""


class DomainError(Exception):
    """Base class for domain errors."""

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.__class__.__name__


class InvalidParametersError(DomainError):
    """Raised when Tool parameters are invalid. Must name the offending field."""

    def __init__(self, field: str, message: str):
        super().__init__(f"Invalid parameter '{field}': {message}", code="invalid_parameters")
        self.field = field
