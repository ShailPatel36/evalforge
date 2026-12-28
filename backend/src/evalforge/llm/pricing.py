import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from typing import Any


@dataclass(frozen=True)
class CostEstimate:
    usd: Decimal | None  # None means unknown, which is not the same as free
    pricing_version: str


@lru_cache
def _table() -> dict[str, Any]:
    table: dict[str, Any] = json.loads(
        files("evalforge.llm").joinpath("pricing.json").read_text(encoding="utf-8")
    )
    return table


def estimate_cost(
    model: str | None, input_tokens: int | None, output_tokens: int | None, on: date | None = None
) -> CostEstimate:
    table = _table()
    version: str = table["version"]
    day = (on or datetime.now(UTC).date()).isoformat()
    prices = [p for p in table["models"].get(model, []) if p["from"] <= day]
    if not prices or input_tokens is None or output_tokens is None:
        return CostEstimate(None, version)
    price = prices[-1]
    usd = (Decimal(price["input"]) * input_tokens + Decimal(price["output"]) * output_tokens) / 1_000_000
    return CostEstimate(usd, version)
