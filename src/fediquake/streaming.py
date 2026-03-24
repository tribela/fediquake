"""Mastodon live streams: one WebSocket with multiple subscribe frames, or one SSE thread per channel."""

from __future__ import annotations

import json
import queue
import threading
import time
import urllib.parse
from typing import Any, Callable

import httpx
import websocket

from fediquake.config import normalize_instance_url
from fediquake.sse import decode_stream_event, parse_mastodon_websocket_message, parse_sse_block
from fediquake.stream_params import CHANNEL_ORDER


def https_to_websocket_base(https_url: str) -> str:
    base = normalize_instance_url(https_url)
    if base.startswith("https://"):
        return "wss://" + base[8:]
    if base.startswith("http://"):
        return "ws://" + base[7:]
    return "wss://" + base


class SseStreamThread(threading.Thread):
    """HTTP SSE for one Mastodon channel."""

    def __init__(
        self,
        instance_url: str,
        access_token: str,
        stream_param: str,
        source_label: str,
        out_queue: queue.Queue,
        stop_event: threading.Event,
        channel_stop: threading.Event,
        on_error: Callable[[str], None] | None = None,
    ):
        super().__init__(daemon=True)
        self.base = normalize_instance_url(instance_url)
        self._token = access_token
        self._stream_param = stream_param
        self._source_label = source_label
        self._queue = out_queue
        self._stop = stop_event
        self.channel_stop = channel_stop
        self._on_error = on_error
        self._reconnect_delay = 2.0

    @property
    def source_label(self) -> str:
        return self._source_label

    def _queue_connected(self, transport: str, public_url: str) -> None:
        self._queue.put(
            {
                "_stream_connected": True,
                "transport": transport,
                "url": public_url,
                "source": self._source_label,
            }
        )

    def _emit_sse_block(self, block: str) -> None:
        block = block.strip()
        if not block or block.startswith(":"):
            return
        event, data = parse_sse_block(block)
        payload = decode_stream_event(event, data)
        if payload is not None:
            self._queue.put(
                {
                    "_stream": True,
                    "source": self._source_label,
                    "event": event,
                    "payload": payload,
                }
            )

    def _run_http_sse(self) -> str:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "text/event-stream",
        }
        buffer = ""
        with httpx.Client(timeout=None) as client:
            with client.stream(
                "GET",
                f"{self.base}/api/v1/streaming",
                params={"stream": self._stream_param},
                headers=headers,
            ) as response:
                if response.status_code == 400:
                    return "use_ws"
                response.raise_for_status()
                qs = urllib.parse.urlencode({"stream": self._stream_param})
                self._queue_connected("SSE", f"{self.base}/api/v1/streaming?{qs}")
                for chunk in response.iter_bytes():
                    if self._stop.is_set() or self.channel_stop.is_set():
                        break
                    buffer += chunk.decode("utf-8", errors="replace")
                    while "\n\n" in buffer or "\r\n\r\n" in buffer:
                        if "\n\n" in buffer:
                            block, buffer = buffer.split("\n\n", 1)
                        else:
                            block, buffer = buffer.split("\r\n\r\n", 1)
                        self._emit_sse_block(block)
        return "ok"

    def _run_websocket_single(self, ws_origin: str) -> None:
        q = urllib.parse.urlencode(
            {"stream": self._stream_param, "access_token": self._token},
            safe="",
        )
        ws_url = f"{ws_origin.rstrip('/')}/api/v1/streaming?{q}"
        ws = websocket.create_connection(ws_url, timeout=90, enable_multithread=True)
        qs = urllib.parse.urlencode({"stream": self._stream_param})
        self._queue_connected(
            "WebSocket",
            f"{ws_origin.rstrip('/')}/api/v1/streaming?{qs}",
        )
        try:
            ws.settimeout(30.0)
            while not self._stop.is_set() and not self.channel_stop.is_set():
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except websocket.WebSocketConnectionClosedException:
                    break
                if raw is None:
                    continue
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")
                msg = parse_mastodon_websocket_message(raw)
                if msg is None:
                    continue
                if msg.get("_stream_ws_error"):
                    if self._on_error:
                        self._on_error(msg.get("message", "websocket error"))
                    break
                self._queue.put(msg)
        finally:
            try:
                ws.close()
            except Exception:
                pass

    def run(self) -> None:
        use_ws: str | None = None
        while not self._stop.is_set() and not self.channel_stop.is_set():
            try:
                if use_ws:
                    self._run_websocket_single(use_ws)
                else:
                    outcome = self._run_http_sse()
                    if outcome == "use_ws":
                        use_ws = https_to_websocket_base(self.base)
                        continue
                self._reconnect_delay = 2.0
            except Exception as e:
                if self._on_error:
                    self._on_error(str(e))
                if self._stop.is_set():
                    break
                time.sleep(self._reconnect_delay)
                self._reconnect_delay = min(self._reconnect_delay * 1.5, 120.0)


class MultiplexWebSocketStream(threading.Thread):
    """
    One WebSocket to /api/v1/streaming?access_token=… then JSON subscribe per channel.
    See Mastodon streaming/index.js (type: subscribe / unsubscribe).
    """

    def __init__(
        self,
        instance_url: str,
        access_token: str,
        ws_origin: str,
        channels: list[tuple[str, str]],
        out_queue: queue.Queue,
        stop_event: threading.Event,
        on_error: Callable[[str], None] | None = None,
    ):
        super().__init__(daemon=True)
        self.base = normalize_instance_url(instance_url)
        self._token = access_token
        self._ws_origin = ws_origin.rstrip("/")
        self._queue = out_queue
        self._stop = stop_event
        self._on_error = on_error
        self._reconnect_delay = 2.0
        self._subscribed: set[str] = {api for api, _ in channels}
        self._api_to_label: dict[str, str] = {
            api: label for label, api in CHANNEL_ORDER
        }
        self._cmd_queue: queue.Queue[tuple[str, str]] = queue.Queue()

    def request_subscribe(self, api: str) -> None:
        self._cmd_queue.put(("subscribe", api))

    def request_unsubscribe(self, api: str) -> None:
        self._cmd_queue.put(("unsubscribe", api))

    def _channels_detail(self) -> str:
        return ", ".join(
            f"{api}→{self._api_to_label.get(api, api)}"
            for api in sorted(self._subscribed)
        )

    def _flush_cmd_queue_to_subscribed(self) -> None:
        """Apply pending subscribe/unsubscribe to desired set before sending to server."""
        while True:
            try:
                kind, api = self._cmd_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "subscribe":
                self._subscribed.add(api)
            elif kind == "unsubscribe":
                self._subscribed.discard(api)

    def _process_cmd_queue(self, ws: Any) -> None:
        while True:
            try:
                kind, api = self._cmd_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "subscribe":
                if api not in self._subscribed:
                    ws.send(json.dumps({"type": "subscribe", "stream": api}))
                    self._subscribed.add(api)
            elif kind == "unsubscribe":
                if api in self._subscribed:
                    ws.send(json.dumps({"type": "unsubscribe", "stream": api}))
                    self._subscribed.discard(api)

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self._run_once()
                self._reconnect_delay = 2.0
            except Exception as e:
                if self._on_error:
                    self._on_error(str(e))
                if self._stop.is_set():
                    break
                time.sleep(self._reconnect_delay)
                self._reconnect_delay = min(self._reconnect_delay * 1.5, 120.0)

    def _run_once(self) -> None:
        q = urllib.parse.urlencode({"access_token": self._token}, safe="")
        ws_url = f"{self._ws_origin}/api/v1/streaming?{q}"
        ws = websocket.create_connection(ws_url, timeout=90, enable_multithread=True)
        self._flush_cmd_queue_to_subscribed()
        self._queue.put(
            {
                "_stream_connected": True,
                "transport": "WebSocket",
                "url": f"{self._ws_origin}/api/v1/streaming (multiplex)",
                "channels_detail": self._channels_detail(),
            }
        )
        try:
            for api in sorted(self._subscribed):
                ws.send(json.dumps({"type": "subscribe", "stream": api}))
            ws.settimeout(0.35)
            while not self._stop.is_set():
                self._process_cmd_queue(ws)
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except websocket.WebSocketConnectionClosedException:
                    break
                if raw is None:
                    continue
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")
                msg = parse_mastodon_websocket_message(raw)
                if msg is None:
                    continue
                if msg.get("_stream_ws_error"):
                    if self._on_error:
                        self._on_error(
                            f"{msg.get('message', 'error')} (status={msg.get('status')})"
                        )
                    break
                self._queue.put(msg)
        finally:
            try:
                ws.close()
            except Exception:
                pass
