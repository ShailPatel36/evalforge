import hashlib
import json
from typing import Any


def _plain(value: Any) -> Any:
    """1.0 and 1 are the same number, and a browser can only send the second."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def content_hash(value: Any) -> str:
    """SHA-256 of a JSON value, the same whatever order its keys were written in."""
    canonical = json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
