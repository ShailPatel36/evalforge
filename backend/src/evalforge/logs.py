import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_SECRET = re.compile(r"key|token|secret|password|authorization", re.IGNORECASE)


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: _clean(v) for k, v in value.items() if str(k).endswith("_tokens") or not _SECRET.search(str(k))
        }
    return value


def drop_secrets(_logger: Any, _method: str, event: MutableMapping[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = _clean(dict(event))
    return cleaned


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            drop_secrets,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
    )
