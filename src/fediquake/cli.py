"""CLI entry: config, OAuth, and REPL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import httpx

from fediquake.client import MastodonClient
from fediquake.config import (
    apply_env_overrides,
    default_config_dir,
    default_config_path,
    load_config,
    normalize_instance_url,
    save_config,
)
from fediquake.oauth import run_interactive_oauth
from fediquake.repl import run_repl


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="fediquake",
        description="Terminal Mastodon client (Earthquake-style).",
    )
    parser.add_argument(
        "--no-stream",
        action="store_true",
        help="Disable live user streaming (WebSocket / SSE).",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help=f"Config directory (default: {default_config_dir()}).",
    )
    args = parser.parse_args()

    config_path = default_config_path(args.config_dir)
    cfg: dict[str, Any] = apply_env_overrides(load_config(config_path))

    if not cfg.get("instance_url"):
        u = input("Instance URL (e.g. mastodon.social or https://mastodon.social): ").strip()
        if not u:
            print("Instance URL required.", file=sys.stderr)
            sys.exit(1)
        cfg["instance_url"] = normalize_instance_url(u)
        save_config(config_path, cfg)

    if not cfg.get("access_token"):
        with httpx.Client(timeout=60.0) as http:
            cfg = run_interactive_oauth(cfg["instance_url"], config_path, http)

    token = cfg.get("access_token")
    if not token:
        print("No access token.", file=sys.stderr)
        sys.exit(1)

    instance = normalize_instance_url(str(cfg["instance_url"]))
    cfg["instance_url"] = instance

    client = MastodonClient(instance, str(token))
    try:
        me = client.verify_credentials()
        acct = me.get("acct") or me.get("username") or "?"
        print(f"Logged in as @{acct}")
    except httpx.HTTPStatusError as e:
        print(f"Auth failed: {e.response.status_code} {e.response.text[:400]}", file=sys.stderr)
        client.close()
        sys.exit(1)

    ws_stream_base = client.websocket_streaming_base()

    try:
        run_repl(
            client,
            cfg,
            config_path,
            stream_enabled=not args.no_stream,
            instance_url=instance,
            access_token=str(token),
            websocket_streaming_base=ws_stream_base,
            own_acct=str(acct),
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
