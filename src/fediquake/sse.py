"""Parse Mastodon streaming (SSE) message blocks and WebSocket frames."""

from __future__ import annotations

import json
from typing import Any

from fediquake.stream_params import mastodon_stream_field_to_label


def parse_sse_block(block: str) -> tuple[str | None, str | None]:
    """Parse one SSE block (lines ending with blank line). Returns (event, data)."""
    event: str | None = None
    data_lines: list[str] = []
    for raw in block.splitlines():
        line = raw.rstrip("\r")
        if line.startswith("event:"):
            event = line[6:].strip() or None
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    data = "\n".join(data_lines) if data_lines else None
    return event, data


def parse_mastodon_websocket_message(raw: str) -> dict[str, Any] | None:
    """
    Parse a Mastodon streaming WebSocket text frame.

    Multiplexed connections send: {"stream": ["user"], "event": "...", "payload": "..."}.
    Errors: {"error": "...", "status": 403}
    """
    try:
        outer = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(outer, dict):
        return None
    if "error" in outer and "event" not in outer:
        return {
            "_stream_ws_error": True,
            "message": str(outer.get("error", "error")),
            "status": outer.get("status"),
        }
    event = outer.get("event")
    if event is None:
        return None
    if event in ("heartbeat",):
        return None
    stream_field = outer.get("stream")
    source = mastodon_stream_field_to_label(stream_field)
    pl = outer.get("payload")
    inner: Any
    if pl is None or pl == "":
        inner = None
    elif isinstance(pl, str):
        try:
            inner = json.loads(pl)
        except json.JSONDecodeError:
            inner = pl
    else:
        inner = pl
    if event == "delete" and isinstance(inner, int):
        inner = str(inner)
    return {"_stream": True, "source": source, "event": event, "payload": inner}


def decode_stream_event(event: str | None, data: str | None) -> Any:
    """Return parsed JSON for known payload events, or dict with raw fields."""
    if data is None:
        return None
    if event in ("update", "status", "notification", "delete", "conversation"):
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            return {"_event": event, "_raw": data}
    try:
        return json.loads(data)
    except json.JSONDecodeError:
        return {"_event": event, "_raw": data}
