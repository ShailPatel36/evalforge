import importlib
import queue
import threading
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput


class PythonAdapter:
    """Calls `function(payload: dict) -> dict` in this process.

    Python cannot kill a running thread, so a call that times out is abandoned, not stopped: it keeps
    using memory and CPU until it returns. Put apps that may hang behind the REST adapter instead.
    """

    def __init__(self, target: str) -> None:
        module, _, name = target.partition(":")
        self._function: Callable[[dict[str, Any]], Any] = getattr(importlib.import_module(module), name)

    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse:
        done: queue.Queue[tuple[Any, Exception | None]] = queue.Queue(maxsize=1)

        def call() -> None:
            try:
                done.put((self._function(case.model_dump(mode="json")), None))
            except Exception as exc:
                done.put((None, exc))

        # A daemon thread, because a hung call must not keep the worker from shutting down.
        threading.Thread(target=call, daemon=True, name=f"app-{case.case_id}").start()
        try:
            result, error = done.get(timeout=timeout_s)
        except queue.Empty:
            raise AdapterError("timeout", f"No reply within {timeout_s} s") from None
        if isinstance(error, AdapterError):
            raise error
        if error is not None:
            raise AdapterError("app_error", f"{type(error).__name__}: {error}") from error
        try:
            return AdapterResponse.model_validate(result)
        except ValidationError as exc:
            raise AdapterError("bad_response", f"Reply does not match the contract: {exc}") from exc
