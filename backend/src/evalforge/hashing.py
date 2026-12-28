import hashlib
import json
from typing import Any


def content_hash(value: Any) -> str:
    """SHA-256 of a JSON value, the same whatever order its keys were written in."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
