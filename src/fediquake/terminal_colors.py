"""Detect terminal color capability and build ANSI foreground sequences."""

from __future__ import annotations

import os
from enum import Enum
from typing import Any


class ColorDepth(str, Enum):
    """How rich account-name colors should be."""

    BASIC = "basic"  # 6 ANSI foregrounds (31–36)
    COLOR_256 = "256"  # 38;5;n (6×6×6 cube)
    TRUECOLOR = "truecolor"  # 38;2;r;g;b


def resolve_color_depth(cfg_value: Any, *, colors_on: bool) -> ColorDepth:
    """
    `cfg_value` is config.yaml `color_depth` when set (string); otherwise use env detection.
    """
    if not colors_on:
        return ColorDepth.BASIC
    if isinstance(cfg_value, str):
        m = cfg_value.strip().lower()
        if m in ("256", "8bit", "ansi256"):
            return ColorDepth.COLOR_256
        if m in ("truecolor", "24bit", "rgb"):
            return ColorDepth.TRUECOLOR
        if m in ("basic", "16", "ansi"):
            return ColorDepth.BASIC
    return detect_color_depth()


def detect_color_depth() -> ColorDepth:
    """
    Best-effort capability from environment (NO_COLOR is not handled here;
    StatusFormatter.colors=False skips all escapes).
    """
    if os.environ.get("NO_COLOR", "").strip():
        return ColorDepth.BASIC
    ct = (os.environ.get("COLORTERM") or "").strip().lower()
    if ct in ("truecolor", "24bit"):
        return ColorDepth.TRUECOLOR
    term = (os.environ.get("TERM") or "").lower()
    if "256" in term or "kitty" in term or "wezterm" in term:
        return ColorDepth.COLOR_256
    return ColorDepth.BASIC


def _hash_u32(s: str) -> int:
    h = 0
    for ch in s:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return h


def _hsl_to_rgb(h: float, s: float, lightness: float) -> tuple[int, int, int]:
    """h, s, lightness in [0,1], returns 0–255 RGB."""
    if s == 0.0:
        v = int(round(lightness * 255))
        return v, v, v

    def hue_to_rgb(p: float, q: float, t: float) -> float:
        if t < 0:
            t += 1
        if t > 1:
            t -= 1
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    q = lightness * (1 + s) if lightness < 0.5 else lightness + s - lightness * s
    p = 2 * lightness - q
    r = hue_to_rgb(p, q, h + 1 / 3)
    g = hue_to_rgb(p, q, h)
    b = hue_to_rgb(p, q, h - 1 / 3)
    return (
        max(0, min(255, int(round(r * 255)))),
        max(0, min(255, int(round(g * 255)))),
        max(0, min(255, int(round(b * 255)))),
    )


def acct_to_rgb(acct: str) -> tuple[int, int, int]:
    """Stable saturated color for a handle; tuned for typical dark terminals."""
    h = _hash_u32(acct)
    hue = (h % 360) / 360.0
    s = 0.55 + (h >> 8 & 0xFF) / 255.0 * 0.15
    light = 0.58 + (h >> 16 & 0xFF) / 255.0 * 0.12
    return _hsl_to_rgb(hue, s, light)


def _cube256_from_hash(h: int) -> int:
    """Index in 6×6×6 xterm cube (16–231), skipping very dim corners."""
    r = 1 + (h % 5)
    g = 1 + ((h // 5) % 5)
    b = 1 + ((h // 25) % 5)
    return 16 + 36 * r + 6 * g + b


def _no_color_env() -> bool:
    return bool(os.environ.get("NO_COLOR", "").strip())


def foreground_for_acct(
    acct: str,
    *,
    colors_enabled: bool,
    depth: ColorDepth,
) -> str:
    if not colors_enabled or not acct or _no_color_env():
        return ""
    if depth == ColorDepth.BASIC:
        h = sum(ord(c) for c in acct) % 6
        return f"\033[{31 + h}m"
    if depth == ColorDepth.COLOR_256:
        idx = _cube256_from_hash(_hash_u32(acct))
        return f"\033[38;5;{idx}m"
    if depth == ColorDepth.TRUECOLOR:
        r, g, b = acct_to_rgb(acct)
        return f"\033[38;2;{r};{g};{b}m"
    return ""


def reset_escape(*, colors_enabled: bool) -> str:
    if not colors_enabled or _no_color_env():
        return ""
    return "\033[0m"


def cw_label_escapes(
    *,
    colors_enabled: bool,
    depth: ColorDepth,
) -> tuple[str, str]:
    """
    Return (open, close) ANSI escapes for the CW label background.
    Dark amber bg + bold black fg, degrading gracefully across color depths.
    """
    if not colors_enabled or _no_color_env():
        return "", ""
    if depth == ColorDepth.TRUECOLOR:
        # amber background, near-black foreground, bold
        bg = "\033[48;2;180;100;0m"
        fg = "\033[38;2;20;10;0m\033[1m"
    elif depth == ColorDepth.COLOR_256:
        # xterm-256: colour 130 (dark orange bg), colour 232 (near-black fg)
        bg = "\033[48;5;130m"
        fg = "\033[38;5;232m\033[1m"
    else:
        # ANSI basic: yellow bg (43), black fg (30), bold
        bg = "\033[43m"
        fg = "\033[30m\033[1m"
    return bg + fg, "\033[0m"
