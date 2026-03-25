"""Mastodon REST API client."""

from __future__ import annotations

from typing import Any

import httpx

from fediquake.config import normalize_instance_url


class MastodonClient:
    def __init__(self, instance_url: str, access_token: str, timeout: float = 60.0):
        self.base = normalize_instance_url(instance_url)
        self._token = access_token
        self._timeout = timeout
        self._client = httpx.Client(
            base_url=self.base,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=timeout,
        )

    def close(self) -> None:
        self._client.close()

    def verify_credentials(self) -> dict[str, Any]:
        r = self._client.get("/api/v1/accounts/verify_credentials")
        r.raise_for_status()
        return r.json()

    def instance_v2(self) -> dict[str, Any]:
        r = self._client.get("/api/v2/instance")
        r.raise_for_status()
        return r.json()

    def websocket_streaming_base(self) -> str | None:
        """URL from /api/v2/instance (e.g. wss://host)"""
        try:
            data = self.instance_v2()
        except httpx.HTTPStatusError:
            return None
        urls = (data.get("configuration") or {}).get("urls") or {}
        u = urls.get("streaming")
        if isinstance(u, str) and (u.startswith("wss://") or u.startswith("ws://")):
            return u.rstrip("/")
        return None

    def home_timeline(self, limit: int = 20) -> list[dict[str, Any]]:
        r = self._client.get(
            "/api/v1/timelines/home",
            params={"limit": min(limit, 40)},
        )
        r.raise_for_status()
        return r.json()

    def status(self, status_id: str) -> dict[str, Any]:
        r = self._client.get(f"/api/v1/statuses/{status_id}")
        r.raise_for_status()
        return r.json()

    def post_status(
        self,
        text: str,
        in_reply_to_id: str | None = None,
        visibility: str | None = None,
        spoiler_text: str | None = None,
        quoted_status_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"status": text}
        if in_reply_to_id is not None:
            body["in_reply_to_id"] = in_reply_to_id
        if visibility is not None:
            body["visibility"] = visibility
        if spoiler_text is not None:
            body["spoiler_text"] = spoiler_text
        if quoted_status_id is not None:
            body["quoted_status_id"] = quoted_status_id
        r = self._client.post("/api/v1/statuses", json=body)
        r.raise_for_status()
        return r.json()

    def delete_status(self, status_id: str) -> dict[str, Any]:
        r = self._client.delete(f"/api/v1/statuses/{status_id}")
        r.raise_for_status()
        return r.json()

    def reblog(self, status_id: str) -> dict[str, Any]:
        r = self._client.post(f"/api/v1/statuses/{status_id}/reblog")
        r.raise_for_status()
        return r.json()

    def unreblog(self, status_id: str) -> dict[str, Any]:
        r = self._client.post(f"/api/v1/statuses/{status_id}/unreblog")
        r.raise_for_status()
        return r.json()

    def favourite(self, status_id: str) -> dict[str, Any]:
        r = self._client.post(f"/api/v1/statuses/{status_id}/favourite")
        r.raise_for_status()
        return r.json()

    def unfavourite(self, status_id: str) -> dict[str, Any]:
        r = self._client.post(f"/api/v1/statuses/{status_id}/unfavourite")
        r.raise_for_status()
        return r.json()

    def search(
        self,
        query: str,
        type_: str = "statuses",
        limit: int = 20,
    ) -> dict[str, Any]:
        r = self._client.get(
            "/api/v2/search",
            params={"q": query, "type": type_, "limit": min(limit, 40)},
        )
        r.raise_for_status()
        return r.json()
