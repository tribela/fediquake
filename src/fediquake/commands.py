"""Colon commands and plain-line dispatch (Earthquake-style)."""

from __future__ import annotations

import json
import re
import webbrowser
from typing import Any

import httpx

from fediquake.config import save_config
from fediquake.ids import boost_target_id, effective_status
from fediquake.stream_params import (
    CHANNEL_ORDER,
    LABEL_HOME,
    LABEL_LOCAL,
    LABEL_REMOTE,
    describe_stream_label,
)
from fediquake.terminal import repl_print
from fediquake.terminal_colors import resolve_color_depth


def _emit(session: Any, text: str) -> None:
    repl_print(text, colors=session.formatter.colors)


# Leading Mastodon visibility for :post / :reply / $n reply (optional).
_POST_VISIBILITY_RE = re.compile(
    r"^--(public|unlisted|private|direct)(?=\s|$|\n)",
    re.IGNORECASE | re.DOTALL,
)

# --cw SPOILER_TEXT | body  (pipe separates CW from body)
_CW_RE = re.compile(r"^--cw\s+(.+?)\s*\|\s*(.*)$", re.IGNORECASE | re.DOTALL)


def split_post_visibility(raw: str) -> tuple[str | None, str]:
    """
    If body starts with --public|--unlisted|--private|--direct, return (visibility, rest).
    Otherwise (None, raw stripped).
    """
    s = raw.strip()
    if not s:
        return None, ""
    m = _POST_VISIBILITY_RE.match(s)
    if not m:
        return None, s
    vis = m.group(1).lower()
    rest = s[m.end() :].strip()
    return vis, rest


def split_cw(raw: str) -> tuple[str | None, str]:
    """
    Parse optional CW prefix: --cw SPOILER | body
    Returns (spoiler_text, body). spoiler_text is None if no --cw present.
    """
    m = _CW_RE.match(raw.strip())
    if not m:
        return None, raw.strip()
    return m.group(1).strip(), m.group(2).strip()


def parse_post_args(raw: str) -> tuple[str | None, str | None, str]:
    """
    Parse optional leading flags from a post/reply body:
      [--visibility] [--cw SPOILER |] body
    Returns (visibility, spoiler_text, body).
    """
    s = raw.strip()
    vis, s = split_post_visibility(s)
    cw, s = split_cw(s)
    return vis, cw, s


def _http_err(e: httpx.HTTPStatusError) -> None:
    try:
        body = e.response.text[:800]
    except Exception:
        body = ""
    print(f"HTTP {e.response.status_code}: {body or e!s}")


def _resolve(session: Any, ref: str) -> dict[str, Any] | None:
    ref = ref.strip()
    if not ref.startswith("$"):
        ref = f"${ref}"
    st = session.ids.resolve_alias(ref)
    if st is None:
        print(f"Unknown id {ref}")
    return st


def _http_url(s: object | None) -> str | None:
    if isinstance(s, str) and (s.startswith("https://") or s.startswith("http://")):
        return s
    return None


def _status_web_url(session: Any, status: dict[str, Any]) -> str | None:
    inner = effective_status(status)
    u = _http_url(inner.get("url"))
    if u:
        return u
    sid = inner.get("id")
    if sid is None:
        return None
    try:
        fresh = session.client.status(str(sid))
    except httpx.HTTPStatusError:
        return None
    return _http_url(effective_status(fresh).get("url"))


def cmd_open(session: Any, arg: str) -> None:
    ref = arg.strip()
    if not ref:
        print("Usage: :open $n  (alias :web)")
        return
    st = _resolve(session, ref)
    if not st:
        return
    url = _status_web_url(session, st)
    if not url:
        print("No web URL for this status.")
        return
    webbrowser.open(url, new=2)
    print(url)


def cmd_help(_session: Any) -> None:
    print(
        """Commands:
  :help              Show this help
  :exit / :quit      Leave Fediquake
  :recent [n]        Home timeline (default 20)
  :search QUERY      Search statuses (API v2)
  :post TEXT         Publish (also :toot, :p); optional --vis and/or --cw SPOILER | before text
  :post              Multiline: :post or :post --unlisted etc., then | lines; Ctrl+D sends
  :status $n         Show CW + content
  :json $n           Show raw cached status JSON
  :open $n           Open status in default browser (alias :web)
  $n                 Shorthand for :status $n (shows CW + content)
  :reply $n TEXT     Reply (alias :r); optional --vis / --cw SPOILER | before text
  $n text            Shorthand reply to status $n
  :delete $n         Delete your status (by id)
  :boost $n          Reblog
  :unboost $n        Undo reblog (target toot id)
  :fav $n / :unfav $n Favourite / undo
  :reconnect         Restart all stream workers
  :stream            Show stream transport and last connect line
  :streams           Show home/local/remote toggles
  :streams X on|off  Enable/disable axis (home, local, remote)
  :config            Show config (token redacted)
  :config KEY VALUE  Set KEY (e.g. cw_show true)

CW syntax:  --cw SPOILER | body text
  e.g.  :post --cw food mention | I had a great burger today
  Timeline shows [CW: …] only; :status $n / $n always shows both.
  Set cw_show: true in config to always expand CW in timeline.

Plain lines do not post. Use :post <text> to publish.
"""
    )


def cmd_stream(session: Any) -> None:
    if not session.stream_enabled:
        print("Live stream is off (--no-stream).")
        return
    print(f"Configured target: {session.stream_target_hint}")
    if session.stream_last_connected:
        print(f"Last opened connection: {session.stream_last_connected}")
    else:
        print(
            "No successful connection in this session yet. With streaming on, the prompt "
            "uses 🌩 until live data connects, then ⚡. Stream faults print as "
            "[stream error]."
        )


def cmd_streams(session: Any, arg: str) -> None:
    if not session.stream_enabled:
        print("Live stream is off (--no-stream).")
        return
    labels = {LABEL_HOME, LABEL_LOCAL, LABEL_REMOTE}
    if not arg.strip():
        for label, _api in CHANNEL_ORDER:
            on = session.streams_enabled.get(label, False)
            print(f"  {label}: {'on' if on else 'off'} — {describe_stream_label(label)}")
        return
    parts = arg.split()
    if len(parts) != 2:
        print("Usage: :streams  OR  :streams home|local|remote on|off")
        return
    axis, state = parts[0].lower(), parts[1].lower()
    if axis not in labels:
        print("Axis must be home, local, or remote.")
        return
    if state not in ("on", "off", "true", "false", "1", "0"):
        print("Second word must be on or off.")
        return
    on = state in ("on", "true", "1")
    before = dict(session.streams_enabled)
    session.streams_enabled[axis] = on
    if not any(session.streams_enabled.values()):
        session.streams_enabled[LABEL_HOME] = True
        print("At least one stream is required; turned home on.")
    session.cfg.setdefault("streams", {})
    for lbl in (LABEL_HOME, LABEL_LOCAL, LABEL_REMOTE):
        session.cfg["streams"][lbl] = session.streams_enabled[lbl]
    if "stream" in session.cfg:
        del session.cfg["stream"]
    save_config(session.config_path, session.cfg)
    session.sync_stream_toggles(before, dict(session.streams_enabled))
    print(
        f"Stream {axis} {'on' if session.streams_enabled[axis] else 'off'} "
        "(same connection; subscribe/unsubscribe only)."
    )


def cmd_recent(session: Any, arg: str) -> None:
    n = 20
    if arg.strip():
        try:
            n = int(arg.split()[0])
        except ValueError:
            print("Usage: :recent [n]")
            return
    try:
        items = session.client.home_timeline(limit=min(max(n, 1), 40))
    except httpx.HTTPStatusError as e:
        _http_err(e)
        return
    for st in reversed(items):
        alias = session.ids.register(st)
        _emit(session, session.formatter.format_line(alias, st))


def reply_mention_prefix(status: dict[str, Any], own_acct: str | None) -> str:
    """
    Build the mention prefix for a reply: author of the status plus any
    existing mentions in the status, excluding own account.
    """
    inner = effective_status(status)
    acc = inner.get("account") or {}
    author_acct = str(acc.get("acct") or acc.get("username") or "")

    seen: set[str] = set()
    parts: list[str] = []

    def _add(acct: str) -> None:
        if not acct or acct == own_acct:
            return
        if acct not in seen:
            seen.add(acct)
            parts.append(f"@{acct}")

    _add(author_acct)
    for m in inner.get("mentions") or []:
        if isinstance(m, dict):
            _add(str(m.get("acct") or ""))

    return " ".join(parts)


def post_reply_to_alias(session: Any, alias: str, text: str) -> None:
    """Post `text` as a reply to cached status `alias` ($n)."""
    st = session.ids.resolve_alias(alias)
    if not st:
        print(f"Unknown id {alias}")
        return
    tid = boost_target_id(st)
    vis, cw, body = parse_post_args(text)
    if not body:
        print("Reply text is empty.")
        return
    try:
        out = session.client.post_status(body, in_reply_to_id=tid, visibility=vis, spoiler_text=cw)
        new_alias = session.ids.register(out)
        _emit(session, session.formatter.format_line(new_alias, out))
    except httpx.HTTPStatusError as e:
        _http_err(e)


_PLAIN_ALIAS_VIS_RE = re.compile(
    r"^(\$\d+)\s+--(public|unlisted|private|direct)\s*$",
    re.IGNORECASE,
)


def is_multiline_reply_opener(line: str) -> tuple[str, str | None] | None:
    """
    Return (alias, visibility) if the line opens a multiline reply; else None.

    Accepted forms:
      :reply $n          — colon command, no visibility
      :reply $n --vis    — colon command with visibility
      :r $n / :r $n --vis
      $n --vis           — plain shorthand with visibility only (no body text)
    """
    s = line.strip()

    # Plain shorthand: $n --visibility (no body)
    m = _PLAIN_ALIAS_VIS_RE.match(s)
    if m:
        return m.group(1), m.group(2).lower()

    if not s.startswith(":"):
        return None
    rest = s[1:].strip()
    parts = rest.split(None, 1)
    if len(parts) < 2 or parts[0].lower() not in ("reply", "r"):
        return None
    tail = parts[1].strip()
    # $n alone
    m = re.match(r"^(\$\d+)\s*$", tail)
    if m:
        return m.group(1), None
    # $n --visibility alone
    m = re.match(r"^(\$\d+)\s+--(public|unlisted|private|direct)\s*$", tail, re.IGNORECASE)
    if m:
        return m.group(1), m.group(2).lower()
    return None


def parse_multiline_post_opener(line: str) -> tuple[bool, str | None]:
    """
    Multiline mode: :post / :toot / :p with no body, or with only --visibility.
    Returns (True, visibility) where visibility None means API default; (False, _) if not opener.
    """
    s = line.strip()
    if not s.startswith(":"):
        return False, None
    rest = s[1:].strip()
    parts = rest.split(None, 1)
    if not parts or parts[0].lower() not in ("post", "toot", "p"):
        return False, None
    if len(parts) == 1:
        return True, None
    if len(parts) == 2:
        m = re.fullmatch(
            r"--(public|unlisted|private|direct)", parts[1].strip(), flags=re.IGNORECASE
        )
        if m:
            return True, m.group(1).lower()
    return False, None


def is_multiline_post_opener(line: str) -> bool:
    """True if the line starts multiline :post / :toot / :p (optional --visibility only)."""
    return parse_multiline_post_opener(line)[0]


def cmd_post(
    session: Any,
    arg: str,
    *,
    default_visibility: str | None = None,
    spoiler_text: str | None = None,
) -> None:
    vis, cw, text = parse_post_args(arg.strip())
    if vis is None:
        vis = default_visibility
    if cw is not None:
        spoiler_text = cw
    if not text:
        print(
            "Usage: :post [--vis] [--cw SPOILER |] <text>  "
            "or multiline :post (aliases :toot, :p)"
        )
        return
    try:
        out = session.client.post_status(text, visibility=vis, spoiler_text=spoiler_text)
        alias = session.ids.register(out)
        _emit(session, session.formatter.format_line(alias, out))
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_reply(session: Any, arg: str) -> None:
    arg = arg.strip()
    if not arg:
        print(
            "Usage: :reply $n [--public|--unlisted|--private|--direct] <text>  "
            "or  :reply $n  then multiline; Ctrl+D sends (alias :r)"
        )
        return
    m = re.match(r"^(\$\d+)\s+(.+)$", arg, re.DOTALL)
    if m:
        alias, body = m.group(1), m.group(2).strip()
        if not body:
            print("Empty reply text.")
            return
        post_reply_to_alias(session, alias, body)
        return
    if re.match(r"^(\$\d+)$", arg):
        print("For multiline reply, use :reply $n alone on the ⚡ line (no text after the id).")
        return
    print("Usage: :reply $n <text>  — $n is a short id from the timeline (e.g. $1)")


def cmd_search(session: Any, arg: str) -> None:
    q = arg.strip()
    if not q:
        print("Usage: :search QUERY")
        return
    try:
        data = session.client.search(q, type_="statuses", limit=20)
    except httpx.HTTPStatusError as e:
        _http_err(e)
        return
    statuses = data.get("statuses") or []
    for st in statuses:
        alias = session.ids.register(st)
        _emit(session, session.formatter.format_line(alias, st))


def cmd_status(session: Any, arg: str) -> None:
    ref = arg.strip()
    if not ref:
        print("Usage: :status $n")
        return
    st = _resolve(session, ref)
    if not st:
        return
    alias = session.ids.register(st)
    _emit(session, session.formatter.format_line(alias, st, expand_cw=True))


def cmd_json(session: Any, arg: str) -> None:
    ref = arg.strip()
    if not ref:
        print("Usage: :json $n")
        return
    st = _resolve(session, ref)
    if not st:
        return
    try:
        blob = json.dumps(st, indent=2, ensure_ascii=False)[:8000]
    except (TypeError, ValueError):
        blob = str(st)[:8000]
    print(blob)


def cmd_delete(session: Any, arg: str) -> None:
    st = _resolve(session, arg)
    if not st:
        return
    try:
        session.client.delete_status(str(st["id"]))
        print("Deleted.")
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_boost(session: Any, arg: str) -> None:
    st = _resolve(session, arg)
    if not st:
        return
    tid = boost_target_id(st)
    try:
        session.client.reblog(tid)
        print("Boosted.")
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_unboost(session: Any, arg: str) -> None:
    st = _resolve(session, arg)
    if not st:
        return
    tid = boost_target_id(st)
    try:
        session.client.unreblog(tid)
        print("Unboosted.")
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_fav(session: Any, arg: str) -> None:
    st = _resolve(session, arg)
    if not st:
        return
    tid = boost_target_id(st)
    try:
        session.client.favourite(tid)
        print("Favourited.")
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_unfav(session: Any, arg: str) -> None:
    st = _resolve(session, arg)
    if not st:
        return
    tid = boost_target_id(st)
    try:
        session.client.unfavourite(tid)
        print("Unfavourited.")
    except httpx.HTTPStatusError as e:
        _http_err(e)


def cmd_config(session: Any, arg: str) -> None:
    if not arg.strip():
        red = dict(session.cfg)
        if red.get("access_token"):
            red["access_token"] = "***"
        if red.get("client_secret"):
            red["client_secret"] = "***"
        for k, v in sorted(red.items()):
            print(f"  {k}: {v}")
        return
    parts = arg.split(None, 1)
    key = parts[0]
    val = parts[1] if len(parts) > 1 else ""
    if key in ("access_token", "client_secret") and not val:
        print("Refusing to clear secrets without a value.")
        return
    session.cfg[key] = val
    save_config(session.config_path, session.cfg)
    if key == "colors":
        session.formatter.colors = str(val).lower() in ("1", "true", "yes", "on")
        session.formatter.color_depth = resolve_color_depth(
            session.cfg.get("color_depth"), colors_on=session.formatter.colors
        )
    if key == "color_depth":
        session.formatter.color_depth = resolve_color_depth(val, colors_on=session.formatter.colors)
    print(f"Set {key} = {val!r}")


def run_command(session: Any, line: str) -> bool:
    rest = line[1:].strip()
    if not rest:
        print("Empty command. Try :help")
        return True
    parts = rest.split(None, 1)
    cmd = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    if cmd in ("help", "h", "?"):
        cmd_help(session)
    elif cmd in ("exit", "quit", "q"):
        return False
    elif cmd == "recent":
        cmd_recent(session, arg)
    elif cmd in ("post", "toot", "p"):
        cmd_post(session, arg)
    elif cmd in ("reply", "r"):
        cmd_reply(session, arg)
    elif cmd == "search":
        cmd_search(session, arg)
    elif cmd in ("status", "s"):
        cmd_status(session, arg)
    elif cmd == "json":
        cmd_json(session, arg)
    elif cmd in ("open", "web"):
        cmd_open(session, arg)
    elif cmd == "delete":
        cmd_delete(session, arg)
    elif cmd in ("boost", "rt", "retweet"):
        cmd_boost(session, arg)
    elif cmd in ("unboost", "unreblog"):
        cmd_unboost(session, arg)
    elif cmd in ("fav", "favourite", "favorite"):
        cmd_fav(session, arg)
    elif cmd in ("unfav", "unfavourite", "unfavorite"):
        cmd_unfav(session, arg)
    elif cmd == "reconnect":
        session.restart_stream()
        print("Reconnecting stream…")
    elif cmd == "stream":
        cmd_stream(session)
    elif cmd == "streams":
        cmd_streams(session, arg)
    elif cmd == "config":
        cmd_config(session, arg)
    else:
        print(f"Unknown command :{cmd}. Try :help")
    return True


def execute_line(session: Any, line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if s.startswith(":"):
        return run_command(session, s)

    m = re.match(r"^(\$\d+)\s+(.+)$", s, re.DOTALL)
    if m:
        alias, text = m.group(1), m.group(2).strip()
        post_reply_to_alias(session, alias, text)
        return True

    if re.match(r"^\$\d+$", s):
        return run_command(session, ":status " + s)

    print(
        "That line does not run anything. Use :post or :reply $n <text> (or $n <text>). See :help."
    )
    return True
