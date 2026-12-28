"""The assistant's tools, working on made-up orders."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache
def _orders() -> dict[str, dict[str, Any]]:
    orders: dict[str, dict[str, Any]] = json.loads(
        Path(__file__).with_name("orders.json").read_text(encoding="utf-8")
    )
    return orders


def _find(order_id: str) -> dict[str, Any]:
    if order_id not in _orders():
        raise LookupError(f"No order {order_id}")
    return _orders()[order_id]


def lookup_order(order_id: str) -> dict[str, Any]:
    order = _find(order_id)
    text = {
        "processing": "is being packed and has not been dispatched yet",
        "shipped": f"has been dispatched and should arrive on {order['date']}",
        "delivered": f"was delivered on {order['date']}",
        "cancelled": "was cancelled",
    }[order["status"]]
    return {"order_id": order_id, "status": order["status"], "summary": f"Order {order_id} {text}."}


def check_refund_eligibility(order_id: str) -> dict[str, Any]:
    order = _find(order_id)
    can = "can" if order["refund_eligible"] else "cannot"
    summary = f"Order {order_id} {can} be refunded because {order['reason']}."
    return {"order_id": order_id, "eligible": order["refund_eligible"], "summary": summary}


def create_ticket(topic: str) -> dict[str, Any]:
    summary = (
        f"I have opened a ticket for {topic}. A member of our team will contact you within one working day."
    )
    return {"topic": topic, "summary": summary}


TOOLS = {
    "lookup_order": lookup_order,
    "check_refund_eligibility": check_refund_eligibility,
    "create_ticket": create_ticket,
}
