from evalforge.hashing import content_hash


def test_hash_ignores_key_order():
    assert content_hash({"a": 1, "b": [2]}) == content_hash({"b": [2], "a": 1})


def test_hash_changes_with_value():
    assert content_hash({"a": 1}) != content_hash({"a": 2})


def test_hash_keeps_non_ascii_text_distinct():
    assert content_hash("é") != content_hash("e")


def test_one_number_has_one_hash_however_it_is_written():
    """A browser turns 1.0 into 1. That must not look like a new version."""
    assert content_hash({"a": [1.0, {"b": 0.0}]}) == content_hash({"a": [1, {"b": 0}]})
    assert content_hash(1.5) != content_hash(1)
    assert content_hash(True) != content_hash(1)
    assert content_hash("1.0") != content_hash("1")
