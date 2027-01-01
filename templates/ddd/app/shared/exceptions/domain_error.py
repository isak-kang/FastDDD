from enum import Enum

from app.shared.exceptions.base import BaseAppException


class DomainError(BaseAppException):
    """Base class for context-specific errors.

    Each context defines its own error codes in ``app/contexts/{context}/domain/errors.py``
    as an ``Enum`` whose values are ``(status_code, code, default_message)`` tuples,
    plus a ``{Context}Error(DomainError)`` subclass.
    """

    def __init__(
        self,
        error_code: Enum,
        message: str | None = None,
        detail: object | None = None,
    ) -> None:
        status_code, code, default_message = error_code.value
        super().__init__(
            code=code,
            message=message or default_message,
            status_code=status_code,
            detail=detail,
        )
