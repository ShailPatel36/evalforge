import importlib
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput, call_within


class PythonAdapter:
    """Calls `function(payload: dict) -> dict` in this process.

    Python cannot kill a running thread, so a call that times out is abandoned, not stopped: it keeps
    using memory and CPU until it returns. Put apps that may hang behind the REST adapter instead.
    """

    def __init__(self, target: str) -> None:
        module, _, name = target.partition(":")
        self._function: Callable[[dict[str, Any]], Any] = getattr(importlib.import_module(module), name)

    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse:
        payload = case.model_dump(mode="json")
        try:
            result = call_within(lambda: self._function(payload), timeout_s)
        except AdapterError:
            raise
        except Exception as exc:
            raise AdapterError("app_error", f"{type(exc).__name__}: {exc}") from exc
        try:
            return AdapterResponse.model_validate(result)
        except ValidationError as exc:
            raise AdapterError("bad_response", f"Reply does not match the contract: {exc}") from exc
