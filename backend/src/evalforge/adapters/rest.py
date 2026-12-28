import json
import time

import httpx
from pydantic import ValidationError

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput, ErrorKind, call_within

MAX_REPLY = 10 * 1024 * 1024

_STATUS_KINDS: dict[int, ErrorKind] = {
    408: "timeout",
    429: "rate_limited",
    502: "unavailable",
    503: "unavailable",
    504: "timeout",
}


class RestAdapter:
    """Posts the case as JSON and expects an AdapterResponse-shaped JSON object back."""

    def __init__(
        self, url: str, credential: str | None, transport: httpx.BaseTransport | None = None
    ) -> None:
        headers = {"Authorization": f"Bearer {credential}"} if credential else {}
        self._url = url
        # Redirects stay off: following one could leave the allowed host with the credential attached.
        self._client = httpx.Client(headers=headers, transport=transport, follow_redirects=False)

    def _post(self, case: AppInput, timeout_s: float) -> tuple[int, bytes]:
        # httpx limits each read, not the whole reply, so the total is checked here as well. That also
        # ends the thread that `call_within` stopped waiting for.
        deadline = time.monotonic() + timeout_s
        body = bytearray()
        with self._client.stream(
            "POST", self._url, json=case.model_dump(mode="json"), timeout=timeout_s
        ) as reply:
            for part in reply.iter_bytes():
                body += part
                if len(body) > MAX_REPLY:
                    raise AdapterError("bad_response", "The reply is larger than 10 MB")
                if time.monotonic() > deadline:
                    raise AdapterError("timeout", f"No complete reply within {timeout_s} s")
        return reply.status_code, bytes(body)

    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse:
        try:
            status, body = call_within(lambda: self._post(case, timeout_s), timeout_s)
        except httpx.TimeoutException as exc:
            raise AdapterError("timeout", f"No reply within {timeout_s} s") from exc
        except httpx.HTTPError as exc:
            raise AdapterError("unavailable", f"{type(exc).__name__}: {exc}") from exc
        if status != 200:
            kind = _STATUS_KINDS.get(status, "app_error")
            raise AdapterError(kind, f"HTTP {status}: {body[:500].decode('utf-8', 'replace')}")
        try:
            return AdapterResponse.model_validate(json.loads(body))
        except (ValueError, ValidationError) as exc:
            raise AdapterError("bad_response", f"Reply does not match the contract: {exc}") from exc
