"""Load and save Fediquake configuration (XDG-style user config dir)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from platformdirs import user_config_dir

CONFIG_FILENAME = "config.yaml"


def default_config_dir() -> Path:
    """POSIX: $XDG_CONFIG_HOME/fediquake or ~/.config/fediquake (see platformdirs)."""
    return Path(user_config_dir("fediquake", appauthor=False))


def default_config_path(config_dir: Path | None = None) -> Path:
    base = config_dir if config_dir is not None else default_config_dir()
    return base / CONFIG_FILENAME


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data if isinstance(data, dict) else {}


def save_config(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, default_flow_style=False, allow_unicode=True)


def apply_env_overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    out = dict(cfg)
    token = os.environ.get("FEDIQUAKE_TOKEN")
    url = os.environ.get("FEDIQUAKE_INSTANCE_URL")
    if token:
        out["access_token"] = token
    if url:
        out["instance_url"] = url.rstrip("/")
    return out


def normalize_instance_url(url: str) -> str:
    u = url.strip().rstrip("/")
    if u.startswith("http://") or u.startswith("https://"):
        return u
    return f"https://{u}"
