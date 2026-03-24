import json

from fediquake.sse import decode_stream_event, parse_sse_block


def test_parse_sse_update():
    block = 'event: update\ndata: {"id":"1","content":"<p>hi</p>"}\n'
    ev, data = parse_sse_block(block)
    assert ev == "update"
    assert '"id"' in (data or "")


def test_decode_update():
    payload = decode_stream_event(
        "update", '{"id": "42", "content": "<p>x</p>"}'
    )
    assert payload["id"] == "42"


def test_decode_delete_numeric():
    out = decode_stream_event("delete", "99")
    assert out == 99


def test_parse_joins_data_lines():
    block = "event: msg\ndata: line1\ndata: line2\n"
    ev, data = parse_sse_block(block)
    assert ev == "msg"
    assert data == "line1\nline2"
