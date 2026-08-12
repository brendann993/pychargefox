from __future__ import annotations

from typing import Any


class ChargefoxError(Exception):
    pass


class ChargefoxConnectionError(ChargefoxError):
    pass


class ChargefoxHTTPError(ChargefoxError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response_text: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


class ChargefoxGraphQLError(ChargefoxError):
    def __init__(self, errors: list[dict[str, Any]]):
        self.errors = errors
        message = "Chargefox GraphQL request failed"

        if errors:
            first_error = errors[0]
            message = first_error.get("message") or message

        super().__init__(message)


class ChargefoxParseError(ChargefoxError):
    pass
