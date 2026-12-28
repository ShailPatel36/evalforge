from evalforge.storable import storable


def test_broken_unicode_and_nul_are_replaced():
    out = storable({"a": ["x\ud800y", "n\x00"], "ok": "héllo 🎉"})
    assert out["ok"] == "héllo 🎉" and out["a"][1] == "n\ufffd"
    out["a"][0].encode("utf-8")
