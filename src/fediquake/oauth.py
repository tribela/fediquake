"""Mastodon app registration and OAuth (authorization code with OOB redirect)."""

from __future__ import annotations

import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from fediquake.config import normalize_instance_url, save_config

OOB_REDIRECT = "urn:ietf:wg:oauth:2.0:oob"
DEFAULT_SCOPES = "read write follow"
CLIENT_NAME = "Fediquake"


def register_app(instance_url: str, http: httpx.Client) -> dict[str, Any]:
    base = normalize_instance_url(instance_url)
    r = http.post(
        f"{base}/api/v1/apps",
        json={
            "client_name": CLIENT_NAME,
            "redirect_uris": OOB_REDIRECT,
            "scopes": DEFAULT_SCOPES,
            "website": "https://github.com/",
        },
    )
    r.raise_for_status()
    return r.json()


def build_authorize_url(instance_url: str, client_id: str) -> str:
    base = normalize_instance_url(instance_url)
    q = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": OOB_REDIRECT,
            "response_type": "code",
            "scope": DEFAULT_SCOPES,
        }
    )
    return f"{base}/oauth/authorize?{q}"


def exchange_code(
    instance_url: str,
    client_id: str,
    client_secret: str,
    code: str,
    http: httpx.Client,
) -> dict[str, Any]:
    base = normalize_instance_url(instance_url)
    r = http.post(
        f"{base}/oauth/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": OOB_REDIRECT,
            "grant_type": "authorization_code",
            "code": code.strip(),
            "scope": DEFAULT_SCOPES,
        },
    )
    r.raise_for_status()
    return r.json()


def run_interactive_oauth(
    instance_url: str,
    config_path: Path,
    http: httpx.Client,
) -> dict[str, Any]:
    from fediquake.config import load_config

    base = normalize_instance_url(instance_url)
    cfg = load_config(config_path)
    cfg["instance_url"] = base

    if not cfg.get("client_id") or not cfg.get("client_secret"):
        app = register_app(base, http)
        cfg["client_id"] = app["client_id"]
        cfg["client_secret"] = app["client_secret"]
        save_config(config_path, cfg)

    auth_url = build_authorize_url(base, cfg["client_id"])
    print("Open this URL in a browser, authorize Fediquake, then paste the code:\n")
    print(auth_url)
    print()
    code = input("Authorization code: ").strip()
    if not code:
        raise SystemExit("No code provided.")

    token_payload = exchange_code(
        base, cfg["client_id"], cfg["client_secret"], code, http
    )
    cfg["access_token"] = token_payload.get("access_token")
    if not cfg["access_token"]:
        raise SystemExit(f"Token response missing access_token: {token_payload}")
    save_config(config_path, cfg)
    return cfg
