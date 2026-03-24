import json

from fediquake.sse import parse_mastodon_websocket_message


def test_ws_update_home():
    inner = {"id": "1", "content": "<p>x</p>"}
    raw = json.dumps(
        {
            "stream": ["user"],
            "event": "update",
            "payload": json.dumps(inner),
        }
    )
    msg = parse_mastodon_websocket_message(raw)
    assert msg is not None
    assert msg["source"] == "home"
    assert msg["event"] == "update"
    assert msg["payload"] == inner


def test_ws_update_local_label():
    inner = {"id": "2", "content": "<p>y</p>"}
    raw = json.dumps(
        {
            "stream": ["public:local"],
            "event": "update",
            "payload": json.dumps(inner),
        }
    )
    msg = parse_mastodon_websocket_message(raw)
    assert msg is not None
    assert msg["source"] == "local"


def test_ws_delete_string_payload():
    raw = json.dumps(
        {"stream": ["public:remote"], "event": "delete", "payload": "109"}
    )
    msg = parse_mastodon_websocket_message(raw)
    assert msg is not None
    assert msg["source"] == "remote"
    assert msg["event"] == "delete"
    assert msg["payload"] == "109"


def test_ws_heartbeat_ignored():
    raw = '{"event":"heartbeat"}'
    assert parse_mastodon_websocket_message(raw) is None


def test_ws_server_error():
    raw = '{"error":"nope","status":403}'
    msg = parse_mastodon_websocket_message(raw)
    assert msg is not None
    assert msg["_stream_ws_error"] is True
