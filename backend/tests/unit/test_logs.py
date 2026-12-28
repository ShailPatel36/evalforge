from evalforge.logs import drop_secrets


def test_secret_fields_are_dropped_and_token_counts_kept():
    event = {"api_key": "x", "Authorization": "y", "db_password": "z", "input_tokens": 7, "event": "call"}
    assert drop_secrets(None, "info", event) == {"input_tokens": 7, "event": "call"}


def test_nested_secret_is_dropped():
    assert drop_secrets(None, "info", {"cfg": {"secret": "x", "n": 1}}) == {"cfg": {"n": 1}}
