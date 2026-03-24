"""Short $id aliases for statuses (session-scoped)."""

from __future__ import annotations

from typing import Any


def effective_status(status: dict[str, Any]) -> dict[str, Any]:
    """Return inner status for boosts, else the status itself."""
    rb = status.get("reblog")
    if rb and isinstance(rb, dict):
        return rb
    return status


def boost_target_id(status: dict[str, Any]) -> str:
    """API id to pass to reblog/unreblog (original toot id)."""
    return str(effective_status(status)["id"])


class IdRegistry:
    def __init__(self) -> None:
        self._next = 1
        self._by_alias: dict[str, dict[str, Any]] = {}
        self._id_to_alias: dict[str, str] = {}

    def register(self, status: dict[str, Any]) -> str:
        oid = str(status["id"])
        existing = self._id_to_alias.get(oid)
        if existing:
            return existing
        alias = f"${self._next}"
        self._next += 1
        self._by_alias[alias] = status
        self._id_to_alias[oid] = alias
        return alias

    def resolve_alias(self, ref: str) -> dict[str, Any] | None:
        alias = ref if ref.startswith("$") else f"${ref}"
        return self._by_alias.get(alias)
