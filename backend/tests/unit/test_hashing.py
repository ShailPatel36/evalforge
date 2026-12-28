from evalforge.hashing import content_hash


def test_hash_ignores_key_order():
    assert content_hash({"a": 1, "b": [2]}) == content_hash({"b": [2], "a": 1})


def test_hash_changes_with_value():
    assert content_hash({"a": 1}) != content_hash({"a": 2})


def test_hash_keeps_non_ascii_text_distinct():
    assert content_hash("é") != content_hash("e")
