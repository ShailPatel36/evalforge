import math
from typing import Any


def is_storable_text(value: str) -> bool:
    return "\x00" not in value and not any("\ud800" <= ch <= "\udfff" for ch in value)


def storable(value: Any) -> Any:
    """Copy a JSON-like value, replacing what PostgreSQL refuses: NUL, half characters, NaN and infinity."""
    if isinstance(value, str):
        if is_storable_text(value):
            return value
        return "".join(ch if is_storable_text(ch) else "\ufffd" for ch in value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [storable(v) for v in value]
    return value
