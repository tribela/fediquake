import pytest

from fediquake.terminal_colors import (
    ColorDepth,
    acct_to_rgb,
    detect_color_depth,
    foreground_for_acct,
    resolve_color_depth,
)


def test_acct_to_rgb_stable():
    r1, g1, b1 = acct_to_rgb("user@host")
    r2, g2, b2 = acct_to_rgb("user@host")
    assert (r1, g1, b1) == (r2, g2, b2)
    assert 0 <= r1 <= 255 and 0 <= g1 <= 255 and 0 <= b1 <= 255


def test_foreground_basic(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    s = foreground_for_acct(
        "a@b", colors_enabled=True, depth=ColorDepth.BASIC
    )
    assert s.startswith("\033[")
    assert "31" in s or "32" in s or "33" in s or "34" in s or "35" in s or "36" in s


def test_foreground_256(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    s = foreground_for_acct(
        "x@y", colors_enabled=True, depth=ColorDepth.COLOR_256
    )
    assert s.startswith("\033[38;5;")


def test_foreground_truecolor(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    s = foreground_for_acct(
        "z@w", colors_enabled=True, depth=ColorDepth.TRUECOLOR
    )
    assert s.startswith("\033[38;2;")


def test_foreground_disabled():
    assert (
        foreground_for_acct("a@b", colors_enabled=False, depth=ColorDepth.TRUECOLOR)
        == ""
    )


def test_resolve_color_depth_config_overrides():
    assert (
        resolve_color_depth("truecolor", colors_on=True) == ColorDepth.TRUECOLOR
    )
    assert resolve_color_depth("256", colors_on=True) == ColorDepth.COLOR_256
    assert resolve_color_depth("basic", colors_on=True) == ColorDepth.BASIC
    assert resolve_color_depth(None, colors_on=False) == ColorDepth.BASIC


def test_detect_respects_colorterm(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("COLORTERM", "truecolor")
    assert detect_color_depth() == ColorDepth.TRUECOLOR


def test_no_color_env_strips_foreground(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert (
        foreground_for_acct(
            "a@b", colors_enabled=True, depth=ColorDepth.TRUECOLOR
        )
        == ""
    )
