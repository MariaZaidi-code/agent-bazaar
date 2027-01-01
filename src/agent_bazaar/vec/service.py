"""Factory helpers for the shared vector service."""

from __future__ import annotations

from agent_bazaar.config import Settings, get_settings
from agent_bazaar.vec.embedder import build_embedder
from agent_bazaar.vec.index import VectorService

__all__ = ["VectorService", "build_vector_service"]


def build_vector_service(settings: Settings | None = None, force_fallback: bool = False) -> VectorService:
    resolved = settings or get_settings()
    embedder = build_embedder(settings=resolved, force_fallback=force_fallback)
    if resolved.vector_db.enabled:
        from agent_bazaar.vec.vectordb import build_vector_db_index

        return VectorService(embedder, build_vector_db_index(resolved, embedder.dim))
    return VectorService(embedder)
