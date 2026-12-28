from typing import Any


class EvalForgeError(Exception):
    status = 500
    code = "internal_error"

    def __init__(self, message: str, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


class Unauthorized(EvalForgeError):
    status, code = 401, "unauthorized"


class Forbidden(EvalForgeError):
    status, code = 403, "forbidden"


class NotFound(EvalForgeError):
    status, code = 404, "not_found"


class Conflict(EvalForgeError):
    status, code = 409, "conflict"


class InvalidInput(EvalForgeError):
    status, code = 422, "invalid_input"


class InfraError(EvalForgeError):
    status, code = 503, "unavailable"
