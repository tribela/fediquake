from fediquake.stream_params import (
    active_channels,
    coerce_streams_enabled,
    mastodon_stream_field_to_label,
)


def test_coerce_streams_dict():
    cfg = {
        "streams": {"home": True, "local": True, "remote": False},
    }
    e = coerce_streams_enabled(cfg)
    assert e["home"] and e["local"] and not e["remote"]


def test_coerce_legacy_stream_key():
    cfg = {"stream": "public:local"}
    e = coerce_streams_enabled(cfg)
    assert not e["home"] and e["local"] and not e["remote"]


def test_coerce_legacy_stream_public_enables_remote_axis():
    cfg = {"stream": "public"}
    e = coerce_streams_enabled(cfg)
    assert not e["home"] and not e["local"] and e["remote"]


def test_coerce_all_off_forces_home():
    cfg = {"streams": {"home": False, "local": False, "remote": False}}
    e = coerce_streams_enabled(cfg)
    assert e["home"] is True


def test_active_channels_order():
    e = {"home": True, "local": True, "remote": True}
    ch = active_channels(e)
    assert ch[0] == ("user", "home")
    assert ch[1] == ("public:local", "local")
    assert ch[2] == ("public:remote", "remote")


def test_mastodon_stream_field():
    assert mastodon_stream_field_to_label(["user"]) == "home"
    assert mastodon_stream_field_to_label(["public:local"]) == "local"
    assert mastodon_stream_field_to_label(["public:remote"]) == "remote"
    assert mastodon_stream_field_to_label(["public"]) == "remote"
