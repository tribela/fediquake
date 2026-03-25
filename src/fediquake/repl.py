"""REPL with optional streaming and prompt_toolkit."""

from __future__ import annotations

import contextlib
import queue
import threading
import time
from pathlib import Path
from typing import Any

import re

from prompt_toolkit import PromptSession
from prompt_toolkit.application.current import get_app
from prompt_toolkit.eventloop.inputhook import InputHookContext
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.patch_stdout import patch_stdout

from fediquake.client import MastodonClient
from fediquake.commands import (
    cmd_post,
    execute_line,
    is_multiline_reply_opener,
    parse_multiline_post_opener,
    post_reply_to_alias,
    reply_mention_prefix,
)
from fediquake.formatting import StatusFormatter
from fediquake.ids import IdRegistry
from fediquake.stream_params import (
    CHANNEL_ORDER,
    active_channels,
    coerce_streams_enabled,
    line_prefix_for_source,
)
from fediquake.streaming import MultiplexWebSocketStream, SseStreamThread
from fediquake.terminal import repl_print
from fediquake.terminal_colors import resolve_color_depth

# How often to flush the stream queue while prompt_toolkit is blocking on input.
_STREAM_PUMP_INTERVAL_SEC = 0.05


_ALIAS_ONLY_RE = re.compile(r"^\$\d+$")


class ReplSession:
    def __init__(
        self,
        client: MastodonClient,
        cfg: dict[str, Any],
        config_path: Path,
        stream_enabled: bool,
        instance_url: str,
        access_token: str,
        websocket_streaming_base: str | None = None,
    ) -> None:
        self.client = client
        self.cfg = cfg
        self.config_path = config_path
        self.stream_enabled = stream_enabled
        self.instance_url = instance_url
        self.access_token = access_token
        self.websocket_streaming_base = websocket_streaming_base
        self.streams_enabled: dict[str, bool] = coerce_streams_enabled(cfg)
        self.stream_last_connected: str | None = None
        self._stream_live: bool = False
        self.ids = IdRegistry()
        colors = cfg.get("colors", True)
        if isinstance(colors, str):
            colors = colors.lower() in ("1", "true", "yes", "on")
        colors_b = bool(colors)
        cw_show = cfg.get("cw_show", False)
        if isinstance(cw_show, str):
            cw_show = cw_show.lower() in ("1", "true", "yes", "on")
        self.formatter = StatusFormatter(
            colors=colors_b,
            color_depth=resolve_color_depth(cfg.get("color_depth"), colors_on=colors_b),
            cw_show=bool(cw_show),
        )
        self.stream_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self.stream_stop = threading.Event()
        self._stream_workers: list[threading.Thread] = []
        self._multiplex: MultiplexWebSocketStream | None = None
        self._sse_by_label: dict[str, SseStreamThread] = {}
        self._ptk_main_message = lambda: self._main_prompt()
        self.own_acct: str | None = None

    @property
    def stream_target_hint(self) -> str:
        if not self.stream_enabled:
            return "(disabled: --no-stream)"
        chans = active_channels(self.streams_enabled)
        if not chans:
            return "(no channels — home forced on next save)"
        desc = ", ".join(f"{label} ({api})" for api, label in chans)
        if self.websocket_streaming_base:
            o = self.websocket_streaming_base.rstrip("/")
            return f"WebSocket multiplex {o}/api/v1/streaming — {desc}"
        return f"SSE parallel — {desc}"

    def start_stream(self) -> None:
        if not self.stream_enabled:
            return
        self._stream_live = False
        self.stream_stop.clear()
        channels = active_channels(self.streams_enabled)
        if not channels:
            return

        def on_err(msg: str) -> None:
            self.stream_queue.put({"_error": True, "message": msg})

        workers: list[threading.Thread] = []
        self._multiplex = None
        self._sse_by_label = {}
        if self.websocket_streaming_base:
            mux = MultiplexWebSocketStream(
                self.instance_url,
                self.access_token,
                self.websocket_streaming_base,
                channels,
                self.stream_queue,
                self.stream_stop,
                on_error=on_err,
            )
            self._multiplex = mux
            workers.append(mux)
        else:
            for api, label in channels:
                ch_stop = threading.Event()
                t = SseStreamThread(
                    self.instance_url,
                    self.access_token,
                    api,
                    label,
                    self.stream_queue,
                    self.stream_stop,
                    channel_stop=ch_stop,
                    on_error=on_err,
                )
                self._sse_by_label[label] = t
                workers.append(t)
        self._stream_workers = workers
        for w in workers:
            w.start()

    def stop_stream(self) -> None:
        self.stream_stop.set()
        for w in self._stream_workers:
            w.join(timeout=8)
        self._stream_workers = []
        self._multiplex = None
        self._sse_by_label = {}
        self._stream_live = False

    def restart_stream(self) -> None:
        self.stop_stream()
        self.stream_stop = threading.Event()
        self.start_stream()

    def _start_sse_channel(self, api: str, label: str) -> None:
        if label in self._sse_by_label or not self.stream_enabled:
            return
        if self.websocket_streaming_base:
            return

        def on_err(msg: str) -> None:
            self.stream_queue.put({"_error": True, "message": msg})

        ch_stop = threading.Event()
        t = SseStreamThread(
            self.instance_url,
            self.access_token,
            api,
            label,
            self.stream_queue,
            self.stream_stop,
            channel_stop=ch_stop,
            on_error=on_err,
        )
        self._sse_by_label[label] = t
        self._stream_workers.append(t)
        t.start()

    def _stop_sse_channel(self, label: str) -> None:
        t = self._sse_by_label.pop(label, None)
        if t is None:
            return
        t.channel_stop.set()
        t.join(timeout=8)
        with contextlib.suppress(ValueError):
            self._stream_workers.remove(t)

    def sync_stream_toggles(self, before: dict[str, bool], after: dict[str, bool]) -> None:
        if not self.stream_enabled:
            return
        if self.websocket_streaming_base:
            if self._multiplex is None:
                self.restart_stream()
                return
            for label, api in CHANNEL_ORDER:
                was = before.get(label, False)
                now = after.get(label, False)
                if was == now:
                    continue
                if now:
                    self._multiplex.request_subscribe(api)
                else:
                    self._multiplex.request_unsubscribe(api)
            return
        for label, api in CHANNEL_ORDER:
            was = before.get(label, False)
            now = after.get(label, False)
            if was == now:
                continue
            if now:
                self._start_sse_channel(api, label)
            else:
                self._stop_sse_channel(label)

    def drain_stream(self) -> None:
        while True:
            try:
                item = self.stream_queue.get_nowait()
            except queue.Empty:
                break
            if item.get("_error"):
                print(f"[stream error] {item.get('message', '')}")
                continue
            if item.get("_stream_connected"):
                tr = item.get("transport", "?")
                url = item.get("url", "?")
                detail = item.get("channels_detail") or item.get("source")
                extra = f" — {detail}" if detail else ""
                self.stream_last_connected = f"{tr} {url}{extra}"
                self._stream_live = True
                continue
            self._handle_stream_item(item)

    def _handle_stream_item(self, item: dict[str, Any]) -> None:
        if not item.get("_stream"):
            return
        source = str(item.get("source", "home"))
        prefix = line_prefix_for_source(source)
        event = item.get("event")
        payload = item.get("payload")
        if event == "update" and isinstance(payload, dict):
            alias = self.ids.register(payload)
            repl_print(
                prefix + self.formatter.format_line(alias, payload),
                colors=self.formatter.colors,
            )
        elif event == "notification" and isinstance(payload, dict):
            repl_print(
                prefix + self.formatter.format_notification(payload),
                colors=self.formatter.colors,
            )
        elif event == "delete":
            pid: Any = payload
            if isinstance(pid, dict) and "id" in pid:
                pid = pid["id"]
            print(f"{prefix}[delete] {pid}")
        elif event == "filters_changed":
            print(f"{prefix}[filters_changed]")

    def _main_prompt(self) -> str:
        if not self.stream_enabled:
            return "⚡ "
        # Cloud + bolt while waiting; lone bolt when the live stream is up.
        return "⚡ " if self._stream_live else "🌩 "

    def _read_multiline_body(
        self,
        ptk_session: PromptSession,
        stream_hook: Any,
        *,
        cancel_message: str,
    ) -> str | None:
        """Read body until EOF (Ctrl+D). Ctrl+C cancels."""
        lines: list[str] = []
        while True:
            self.drain_stream()
            try:
                part = ptk_session.prompt("| ", inputhook=stream_hook)
            except EOFError:
                print()
                return "\n".join(lines)
            except KeyboardInterrupt:
                print()
                print(f"({cancel_message})")
                return None
            lines.append(part)

    def loop(self) -> None:
        # While prompt() blocks waiting for keys, the event loop calls this hook
        # on the main thread so stream lines appear without pressing Enter.
        def stream_inputhook(context: InputHookContext) -> None:
            live = self._stream_live
            while not context.input_is_ready():
                self.drain_stream()
                if self._stream_live != live:
                    live = self._stream_live
                    with contextlib.suppress(RuntimeError):
                        get_app().invalidate()
                time.sleep(_STREAM_PUMP_INTERVAL_SEC)

        kb = KeyBindings()

        @kb.add("space")
        def _space_expand_alias(event) -> None:
            buf = event.app.current_buffer
            text = buf.text
            cur = buf.cursor_position
            before = text[:cur]
            if _ALIAS_ONLY_RE.match(before) and cur == len(text):
                alias = before.strip()
                st = self.ids.resolve_alias(alias)
                if st:
                    prefix = reply_mention_prefix(st, self.own_acct)
                    if prefix:
                        buf.insert_text(" " + prefix + " ")
                        return
            buf.insert_text(" ")

        session = PromptSession(
            message=self._ptk_main_message,
            key_bindings=kb,
        )
        stream_hook = stream_inputhook if self.stream_enabled else None
        with patch_stdout():
            while True:
                self.drain_stream()
                try:
                    # Pass message every time: nested prompt("| ") mutates session.message.
                    line = session.prompt(self._ptk_main_message, inputhook=stream_hook)
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                self.drain_stream()
                ml_post, ml_post_vis = parse_multiline_post_opener(line)
                if ml_post:
                    body = self._read_multiline_body(
                        session,
                        stream_hook,
                        cancel_message="multiline post cancelled",
                    )
                    if body is None:
                        continue
                    body = body.strip()
                    if not body:
                        print("Empty post; nothing sent.")
                        continue
                    cmd_post(self, body, default_visibility=ml_post_vis)
                    continue
                ml_reply = is_multiline_reply_opener(line)
                if ml_reply:
                    ml_reply_alias, ml_reply_vis = ml_reply
                    body = self._read_multiline_body(
                        session,
                        stream_hook,
                        cancel_message="multiline reply cancelled",
                    )
                    if body is None:
                        continue
                    body = body.strip()
                    if not body:
                        print("Empty reply; nothing sent.")
                        continue
                    vis_prefix = f"--{ml_reply_vis} " if ml_reply_vis else ""
                    post_reply_to_alias(self, ml_reply_alias, vis_prefix + body)
                    continue
                if not execute_line(self, line):
                    break


def run_repl(
    client: MastodonClient,
    cfg: dict[str, Any],
    config_path: Path,
    stream_enabled: bool,
    instance_url: str,
    access_token: str,
    websocket_streaming_base: str | None = None,
    own_acct: str | None = None,
) -> None:
    repl_session = ReplSession(
        client,
        cfg,
        config_path,
        stream_enabled,
        instance_url,
        access_token,
        websocket_streaming_base=websocket_streaming_base,
    )
    repl_session.own_acct = own_acct
    repl_session.start_stream()
    try:
        repl_session.loop()
    finally:
        repl_session.stop_stream()
