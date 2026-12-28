import math
from typing import Any


def storable(value: Any) -> Any:
    """Copy a JSON-like value, replacing what PostgreSQL refuses: NUL characters, NaN and infinity."""
    if isinstance(value, str):
        return value.replace("\x00", "\ufffd")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [storable(v) for v in value]
    return value
