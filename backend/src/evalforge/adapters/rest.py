import httpx
from pydantic import ValidationError

from evalforge.adapters.base import AdapterError, AdapterResponse, AppInput, ErrorKind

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

    def invoke(self, case: AppInput, timeout_s: float) -> AdapterResponse:
        try:
            reply = self._client.post(self._url, json=case.model_dump(mode="json"), timeout=timeout_s)
        except httpx.TimeoutException as exc:
            raise AdapterError("timeout", f"No reply within {timeout_s} s") from exc
        except httpx.HTTPError as exc:
            raise AdapterError("unavailable", f"{type(exc).__name__}: {exc}") from exc
        if reply.status_code != 200:
            kind = _STATUS_KINDS.get(reply.status_code, "app_error")
            raise AdapterError(kind, f"HTTP {reply.status_code}: {reply.text[:500]}")
        try:
            return AdapterResponse.model_validate(reply.json())
        except (ValueError, ValidationError) as exc:
            raise AdapterError("bad_response", f"Reply does not match the contract: {exc}") from exc
