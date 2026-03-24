"""Orthogonal stream axes (home / local / remote) and Mastodon API channel names."""

from __future__ import annotations

from typing import Any

# Mastodon streaming channel names (WebSocket subscribe / SSE path)
API_USER = "user"
API_PUBLIC_LOCAL = "public:local"
API_PUBLIC = "public"
API_PUBLIC_REMOTE = "public:remote"

LABEL_HOME = "home"
LABEL_LOCAL = "local"
LABEL_REMOTE = "remote"

# (config_label, api_channel)
CHANNEL_ORDER: tuple[tuple[str, str], ...] = (
    (LABEL_HOME, API_USER),
    (LABEL_LOCAL, API_PUBLIC_LOCAL),
    (LABEL_REMOTE, API_PUBLIC_REMOTE),
)

# Legacy single-key config: Mastodon API ?stream= values
LEGACY_STREAM_PARAMS = frozenset(
    {API_USER, API_PUBLIC, API_PUBLIC_LOCAL, API_PUBLIC_REMOTE}
)


def normalize_stream_mode_alias(name: str) -> str | None:
    """Map a single-mode alias to API stream= (legacy)."""
    n = name.strip().lower()
    if n in ("user", "home", "h"):
        return API_USER
    if n in ("public:remote", "remote", "r"):
        return API_PUBLIC_REMOTE
    if n in ("public", "fed", "federated"):
        return API_PUBLIC
    if n in ("local", "l", "public:local"):
        return API_PUBLIC_LOCAL
    if n in LEGACY_STREAM_PARAMS:
        return n
    return None


def coerce_config_stream_value(raw: Any) -> str:
    """Legacy: one API stream value from config."""
    if raw is None:
        return API_USER
    if isinstance(raw, str) and raw.strip() in LEGACY_STREAM_PARAMS:
        return raw.strip()
    if isinstance(raw, str):
        m = normalize_stream_mode_alias(raw)
        if m:
            return m
    return API_USER


def coerce_streams_enabled(cfg: dict[str, Any]) -> dict[str, bool]:
    """
    Orthogonal toggles under config key 'streams': { home, local, remote }.
    Migrates legacy 'stream' (single API value) if 'streams' is absent.
    """
    raw = cfg.get("streams")
    if isinstance(raw, dict):
        out = {
            LABEL_HOME: bool(raw.get(LABEL_HOME, True)),
            LABEL_LOCAL: bool(raw.get(LABEL_LOCAL, False)),
            LABEL_REMOTE: bool(raw.get(LABEL_REMOTE, False)),
        }
        return _ensure_one_stream(out)
    param = coerce_config_stream_value(cfg.get("stream"))
    out = {
        LABEL_HOME: param == API_USER,
        LABEL_LOCAL: param == API_PUBLIC_LOCAL,
        LABEL_REMOTE: param in (API_PUBLIC, API_PUBLIC_REMOTE),
    }
    return _ensure_one_stream(out)


def _ensure_one_stream(on: dict[str, bool]) -> dict[str, bool]:
    if not any(on.values()):
        return {**on, LABEL_HOME: True}
    return on


def active_channels(enabled: dict[str, bool]) -> list[tuple[str, str]]:
    """Return [(api_name, label), ...] for enabled axes (stable order)."""
    return [
        (api, label)
        for label, api in CHANNEL_ORDER
        if enabled.get(label, False)
    ]


def describe_stream_label(label: str) -> str:
    if label == LABEL_HOME:
        return "home (followed timeline + notifications)"
    if label == LABEL_LOCAL:
        return "local (public posts from this instance)"
    if label == LABEL_REMOTE:
        return "remote (public posts from other instances; public:remote)"
    return label


def line_prefix_for_source(source: str) -> str:
    return f"[{source}] "


def mastodon_stream_field_to_label(stream_field: Any) -> str:
    """Map server 'stream' array in a WS frame to our home/local/remote label."""
    if stream_field is None:
        return LABEL_HOME
    if isinstance(stream_field, str):
        keys = [stream_field]
    elif isinstance(stream_field, list):
        keys = [str(x) for x in stream_field if x is not None]
    else:
        return LABEL_HOME
    if not keys:
        return LABEL_HOME
    key = keys[0]
    if key == API_USER:
        return LABEL_HOME
    if key == API_PUBLIC_LOCAL:
        return LABEL_LOCAL
    if key in (API_PUBLIC_REMOTE, API_PUBLIC):
        return LABEL_REMOTE
    return key.replace(":", "_")
