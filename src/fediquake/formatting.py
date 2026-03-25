"""Terminal formatting for statuses and notifications."""

from __future__ import annotations

import html
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from fediquake.ids import effective_status
from fediquake.terminal_colors import ColorDepth, cw_label_escapes, foreground_for_acct, reset_escape

_TAG_RE = re.compile(r"<[^>]+>")

# Mastodon status.visibility — short emoji hint (public / unlisted / followers / DM)
_VISIBILITY_EMOJI: dict[str, str] = {
    "public": "🌐",
    "unlisted": "🌙",
    "private": "🔒",
    "direct": "✉️",
}


def visibility_badge(status: dict[str, Any]) -> str:
    """Emoji + space for effective status visibility, or empty if unknown."""
    eff = effective_status(status)
    v = str(eff.get("visibility") or "").strip().lower()
    if not v:
        return ""
    emoji = _VISIBILITY_EMOJI.get(v)
    if not emoji:
        return ""
    return f"{emoji} "


def strip_html(content: str) -> str:
    plain = _TAG_RE.sub("", content)
    return html.unescape(plain).replace("\n", " ").strip()


_MENTION_A_RE = re.compile(
    r'<a\b[^>]*\bclass="[^"]*\bmention\b[^"]*"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_INNER_TAG_RE = re.compile(r"<[^>]+>")


def plain_from_status_html(
    content: str,
    *,
    color_mention: "Callable[[str], str] | None" = None,
) -> str:
    """Mastodon status HTML → readable plain text with paragraph/line breaks.

    If color_mention is provided, mention anchors are replaced with colored text.
    """
    if not content:
        return ""
    s = str(content)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</p>\s*", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<p[^>]*>", "", s, flags=re.IGNORECASE)

    if color_mention is not None:
        def _replace_mention(m: re.Match) -> str:
            inner = _INNER_TAG_RE.sub("", m.group(1))
            text = html.unescape(inner).strip()
            acct = text.lstrip("@")
            return color_mention(acct)
        s = _MENTION_A_RE.sub(_replace_mention, s)

    s = _TAG_RE.sub("", s)
    s = html.unescape(s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _acct_of(status: dict[str, Any]) -> str:
    acc = effective_status(status).get("account") or {}
    if not isinstance(acc, dict):
        return "?"
    return str(acc.get("acct") or acc.get("username") or "?")


def effective_account(status: dict[str, Any]) -> dict[str, Any]:
    eff = effective_status(status)
    acc = eff.get("account") or {}
    return acc if isinstance(acc, dict) else {}


# Mastodon media_attachments[].type — label (singular, plural)
_MEDIA_TYPE_WORDS: dict[str, tuple[str, str]] = {
    "image": ("image", "images"),
    "gifv": ("GIF", "GIFs"),
    "video": ("video", "videos"),
    "audio": ("audio", "audio"),
    "unknown": ("attachment", "attachments"),
}


def _media_type_sort_key(typ: str) -> tuple[int, str]:
    order = {"image": 0, "gifv": 1, "video": 2, "audio": 3}
    return (order.get(typ, 9), typ)


# Keep media line readable in narrow terminals
_ALT_MAX_EACH = 160
_ALT_MAX_COMBINED = 400


def _attachment_alt_text(att: dict[str, Any]) -> str:
    """Mastodon uses 'description' for alt text; some forks use 'alt'."""
    raw = att.get("description")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raw = att.get("alt")
    if raw is None:
        return ""
    s = str(raw).strip().replace("\n", " ")
    if not s:
        return ""
    if len(s) > _ALT_MAX_EACH:
        return s[: _ALT_MAX_EACH - 1] + "…"
    return s


def _combined_alt_suffix(atts: list[dict[str, Any]]) -> str:
    parts = [_attachment_alt_text(a) for a in atts]
    parts = [p for p in parts if p]
    if not parts:
        return ""
    joined = " · ".join(parts)
    if len(joined) > _ALT_MAX_COMBINED:
        joined = joined[: _ALT_MAX_COMBINED - 1] + "…"
    return f" — alt: {joined}"


def media_attachment_note(status: dict[str, Any]) -> str:
    """
    Short suffix when the (effective) status has media, e.g. ' [+1 image]' or
    ' [+1 image — alt: …]' when descriptions exist.
    """
    eff = effective_status(status)
    raw = eff.get("media_attachments")
    if not isinstance(raw, list) or not raw:
        return ""
    atts = [a for a in raw if isinstance(a, dict)]
    if not atts:
        return ""
    counts = Counter((a.get("type") or "unknown").lower() for a in atts)
    chunks: list[str] = []
    for typ, n in sorted(counts.items(), key=lambda x: _media_type_sort_key(x[0])):
        sing, plur = _MEDIA_TYPE_WORDS.get(typ, _MEDIA_TYPE_WORDS["unknown"])
        chunks.append(f"{n} {plur if n != 1 else sing}")
    base = " [+" + ", ".join(chunks) + "]"
    return base + _combined_alt_suffix(atts)


def cw_text(status: dict[str, Any]) -> str:
    """Return spoiler_text of the effective status, or empty string."""
    eff = effective_status(status)
    raw = eff.get("spoiler_text")
    return str(raw).strip() if raw else ""


class StatusFormatter:
    def __init__(
        self,
        colors: bool = True,
        color_depth: ColorDepth = ColorDepth.BASIC,
        cw_show: bool = False,
    ) -> None:
        self.colors = colors
        self.color_depth = color_depth
        self.cw_show = cw_show

    def _fg(self, acct: str) -> str:
        return foreground_for_acct(acct, colors_enabled=self.colors, depth=self.color_depth)

    def _rst(self) -> str:
        return reset_escape(colors_enabled=self.colors)

    def _cw_label(self, cw: str) -> str:
        op, cl = cw_label_escapes(colors_enabled=self.colors, depth=self.color_depth)
        return f"{op}⚠ CW: {cw}{cl}"

    def _color_mention(self, acct: str) -> str:
        return f"{self._fg(acct)}@{acct}{self._rst()}"

    def _render_body(self, eff: dict[str, Any], *, show_content: bool) -> str:
        """Render CW + optional content as a single string."""
        cw = cw_text(eff)
        if show_content:
            content = plain_from_status_html(
                str(eff.get("content") or ""),
                color_mention=self._color_mention,
            )
        else:
            content = ""
        if cw and not show_content:
            return self._cw_label(cw)
        if cw and show_content:
            label = self._cw_label(cw)
            return f"{label}\n{content}" if content else label
        return content

    def _quote_block(self, eff: dict[str, Any]) -> str:
        """Render an inline quote block for accepted quotes."""
        quote = eff.get("quote")
        if not isinstance(quote, dict):
            return ""
        state = str(quote.get("state") or "")
        if state == "pending":
            return "\n  ┆ [quote pending approval]"
        quoted = quote.get("quoted_status")
        if not isinstance(quoted, dict):
            if state and state not in ("accepted", "blocked_account", "blocked_domain", "muted_account"):
                return f"\n  ┆ [quote {state}]"
            return ""
        q_acc = (quoted.get("account") or {})
        q_acct = str(q_acc.get("acct") or q_acc.get("username") or "?")
        q_copen = self._fg(q_acct)
        q_rst = self._rst()
        q_cw = cw_text(quoted)
        if q_cw and not (self.cw_show):
            q_body = self._cw_label(q_cw)
        else:
            q_body = plain_from_status_html(
                str(quoted.get("content") or ""),
                color_mention=self._color_mention,
            )
            if q_cw:
                q_body = f"{self._cw_label(q_cw)} {q_body}"
        lines = q_body.splitlines()
        rendered = "\n".join(f"  ┆ {ln}" for ln in lines) if lines else "  ┆"
        return f"\n  ┆ {q_copen}@{q_acct}{q_rst}:\n{rendered}"

    def format_line(self, alias: str, status: dict[str, Any], *, expand_cw: bool = False) -> str:
        eff = effective_status(status)
        acct = _acct_of(status)
        copen = self._fg(acct)
        cclose = self._rst()
        show_content = self.cw_show or expand_cw or not cw_text(eff)
        text = self._render_body(eff, show_content=show_content)
        boost = ""
        if status.get("reblog"):
            booster = status.get("account") or {}
            bacct = str(booster.get("acct") or booster.get("username") or "?")
            boost = f"{self._fg(bacct)}@{bacct}{self._rst()} boosted: "
        vis = visibility_badge(status)
        header = f"{alias} {vis}{boost}{copen}@{acct}{cclose}:"
        note = media_attachment_note(status)
        quote_block = self._quote_block(eff)
        if "\n" in text or quote_block:
            body = "\n".join(f"  {ln}" if ln else "" for ln in text.split("\n"))
            out = f"{header}\n{body}{quote_block}"
            if len(out) > 2000:
                out = out[:1997] + "..."
            return out + note
        single = f"{header} {text}"
        if len(single) > 500:
            single = single[:497] + "..."
        return single + note

    def format_notification(self, note: dict[str, Any]) -> str:
        ntype = str(note.get("type") or "?")
        acc = note.get("account") or {}
        acct = str(acc.get("acct") or acc.get("username") or "?")
        copen = self._fg(acct)
        cclose = self._rst()
        status = note.get("status")
        extra = ""
        vis = ""
        if isinstance(status, dict):
            vis = visibility_badge(status)
            snippet = strip_html(str(effective_status(status).get("content") or ""))[:200]
            if snippet:
                extra = " " + snippet
            extra += media_attachment_note(status)
        return f"[{ntype}] {vis}{copen}@{acct}{cclose}{extra}"
