from __future__ import annotations


class DomainError(Exception):
    """Base domain/application error with stable machine code."""

    code = "domain_error"

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class InvariantViolationError(DomainError):
    code = "invariant_violation"


class StaleDraftError(InvariantViolationError):
    code = "stale_draft"

    def __init__(self) -> None:
        super().__init__("Черновик изменён в другой вкладке. Сравните версии перед сохранением.")


class ForbiddenError(DomainError):
    code = "forbidden"


class UnauthorizedError(DomainError):
    code = "unauthorized"


class ExternalServiceError(DomainError):
    code = "external_service_error"
