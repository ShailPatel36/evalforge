import json

import pytest

from evalforge.tracing.redact import redact


def test_redacts_nested_values():
    out = redact({"q": "mail me at ana@example.com", "h": {"Authorization": "Bearer abc.def"}})
    assert "ana@example.com" not in json.dumps(out) and "abc.def" not in json.dumps(out)
    assert out["q"] == "mail me at [REDACTED:email]"


def test_order_number_is_kept():
    assert redact("Order 4111111111111112") == "Order 4111111111111112"


@pytest.mark.parametrize("card", ["4111111111111111", "4111 1111 1111 1111", "4111-1111-1111-1111"])
def test_valid_card_is_redacted(card):
    assert redact(f"card {card}.") == "card [REDACTED:card]."


@pytest.mark.parametrize("phone", ["(212) 555-0147", "212-555-0147", "+1 212 555 0147", "+12125550147"])
def test_phone_is_redacted(phone):
    assert redact(f"call {phone} now") == "call [REDACTED:phone] now"


@pytest.mark.parametrize(
    "text", ["on 2026-12-27 at 10:30", "order 1002-55", "costs 129.99", "1234567890", "see FAQ.returns"]
)
def test_ordinary_numbers_are_kept(text):
    assert redact(text) == text


@pytest.mark.parametrize(
    "secret",
    [
        "sk-abcdefghijklmnopqrst1234",
        "AIza" + "a1B2c3D4e5" * 3 + "fghij",
        "AQ." + "a1B2_c3D4-" * 4 + "e5F6",
        "ghp_" + "a" * 36,
        "ef_" + "Ab1-_" * 8,
        "eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl",
        "password=hunter2",
        "api_key: abc123",
    ],
)
def test_secret_text_is_redacted(secret):
    out = redact(f"use {secret} please")
    assert "[REDACTED:secret]" in out and secret not in out


def test_secret_fields_are_redacted_but_token_counts_kept():
    out = redact({"api_key": "x", "input_tokens": 5, "max_tokens": 9, "token": "t"})
    assert out == {
        "api_key": "[REDACTED:field]",
        "input_tokens": 5,
        "max_tokens": 9,
        "token": "[REDACTED:field]",
    }


def test_configured_fields_are_redacted_at_any_depth():
    assert redact({"a": [{"Name": "Ana"}]}, {"name"}) == {"a": [{"Name": "[REDACTED:field]"}]}


def test_original_is_not_changed():
    value = {"q": ["ana@example.com"]}
    redact(value)
    assert value == {"q": ["ana@example.com"]}


def test_long_text_is_redacted_in_linear_time():
    import time

    for text in ("a" * 300_000, "a." * 150_000, "-eyJ" * 75_000, "-----BEGIN PRIVATE KEY-----" * 10_000):
        started = time.perf_counter()
        redact(text)
        assert time.perf_counter() - started < 2, text[:12]


def test_email_with_a_very_long_name_and_a_cut_off_key_are_redacted():
    assert "a@" not in redact("x " + "a" * 100 + "@example.com")
    assert "MIIB" not in redact("-----BEGIN PRIVATE KEY-----\nMIIBsecret")
