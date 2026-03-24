from fediquake.ids import IdRegistry, boost_target_id, effective_status


def test_effective_status_boost():
    inner = {"id": "2", "content": "<p>x</p>", "account": {"acct": "a@x"}}
    outer = {"id": "1", "reblog": inner}
    assert effective_status(outer) == inner


def test_boost_target_id():
    inner = {"id": "99"}
    outer = {"id": "1", "reblog": inner}
    assert boost_target_id(outer) == "99"
    plain = {"id": "7"}
    assert boost_target_id(plain) == "7"


def test_id_registry_dedupe():
    r = IdRegistry()
    s = {"id": "10", "content": ""}
    a1 = r.register(s)
    a2 = r.register(dict(s))
    assert a1 == a2
    assert r.resolve_alias("$1") == s
