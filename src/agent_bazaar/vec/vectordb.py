"""Optional vector database backend (Qdrant, local file mode).

This backend is off by default. When ``vector_db.enabled`` is false the app
uses the local numpy vector index in :mod:`agent_bazaar.vec.index`. When it is
true, vectors are stored in a persistent Qdrant collection on local disk
(``QdrantClient(path=...)``); no Qdrant server or network connection is needed.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np

from agent_bazaar.config import Settings
from agent_bazaar.logging_utils import get_logger
from agent_bazaar.protocols import IndexItem, SearchHit

logger = get_logger("agent_bazaar.vec.vectordb")

_QDRANT_PREFIX = "ab_"
_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9_.-]+")
_MANIFEST_NAME = "ab_collections.json"
_POINT_NAMESPACE = uuid.UUID("8f0c4a9e-4e0a-5f37-9c2b-2f7a3d6e1b44")


def _qdrant_collection_name(collection: str) -> str:
    digest = hashlib.sha256(collection.encode("utf-8")).hexdigest()[:16]
    safe = _UNSAFE_CHARS.sub("_", collection).strip("._-") or "collection"
    return f"{_QDRANT_PREFIX}{safe[:40]}-{digest}"


def _point_id(collection: str, item_id: str) -> str:
    return str(uuid.uuid5(_POINT_NAMESPACE, f"{collection}:{item_id}"))


class QdrantVectorIndex:
    """Persistent vector index backed by Qdrant in local file mode."""

    backend = "qdrant"

    def __init__(self, dim: int, location: str | Path) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:  # pragma: no cover - depends on optional install
            raise RuntimeError(
                "The optional Qdrant vector DB backend is enabled, but qdrant-client is not installed. "
                "Install it with: pip install -r requirements-vectordb.txt"
            ) from exc
        self.dim = int(dim)
        self.location = Path(location)
        self.location.mkdir(parents=True, exist_ok=True)
        self._client = QdrantClient(path=str(self.location))
        self._manifest_path = self.location / _MANIFEST_NAME
        self._names: dict[str, str] = self._load_names()

    # -- manifest ---------------------------------------------------------
    def _load_names(self) -> dict[str, str]:
        if not self._manifest_path.exists():
            return {}
        try:
            raw = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(key): str(value) for key, value in raw.items() if isinstance(value, str)}

    def _save_names(self) -> None:
        temporary = self._manifest_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self._names, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self._manifest_path)

    # -- collection helpers ----------------------------------------------
    def _exists(self, qname: str) -> bool:
        try:
            return bool(self._client.collection_exists(qname))
        except Exception:
            return False

    def _ensure_collection(self, collection: str) -> str:
        from qdrant_client import models

        qname = self._names.get(collection)
        if qname is None:
            qname = _qdrant_collection_name(collection)
            self._names[collection] = qname
            self._save_names()
        if not self._exists(qname):
            self._client.create_collection(
                collection_name=qname,
                vectors_config=models.VectorParams(size=self.dim, distance=models.Distance.COSINE),
            )
            return qname
        info = self._client.get_collection(qname)
        vectors = info.config.params.vectors
        size = getattr(vectors, "size", None)
        if size is not None and int(size) != self.dim:
            raise ValueError(
                f"Qdrant collection for {collection!r} has dimension {size}, expected {self.dim}"
            )
        return qname

    def _existing_collection(self, collection: str) -> str | None:
        qname = self._names.get(collection) or _qdrant_collection_name(collection)
        if self._exists(qname):
            self._names.setdefault(collection, qname)
            return qname
        return None

    # -- index API --------------------------------------------------------
    def upsert(
        self,
        collection: str,
        items: Iterable[IndexItem],
        vectors: list[list[float]] | None = None,
    ) -> int:
        from qdrant_client import models

        item_list = list(items)
        vector_list = list(vectors) if vectors is not None else None
        if vector_list is not None and len(vector_list) != len(item_list):
            raise ValueError("vectors must align with items")
        if not item_list:
            return 0
        points = []
        for position, item in enumerate(item_list):
            if vector_list is None:
                vector = np.zeros(self.dim, dtype=np.float32)
            else:
                vector = np.asarray(vector_list[position], dtype=np.float32).reshape(-1)
                if vector.shape != (self.dim,):
                    raise ValueError(f"item {item.id!r} has an invalid vector dimension")
            points.append(
                models.PointStruct(
                    id=_point_id(collection, item.id),
                    vector=[float(component) for component in vector],
                    payload={"id": item.id, "text": item.text, "metadata": dict(item.metadata)},
                )
            )
        qname = self._ensure_collection(collection)
        self._client.upsert(collection_name=qname, points=points)
        return len(item_list)

    def remove(self, collection: str, item_id: str) -> bool:
        from qdrant_client import models

        qname = self._existing_collection(collection)
        if qname is None:
            return False
        point_id = _point_id(collection, item_id)
        found = self._client.retrieve(collection_name=qname, ids=[point_id], with_payload=False)
        if not found:
            return False
        self._client.delete(
            collection_name=qname,
            points_selector=models.PointIdsList(points=[point_id]),
        )
        return True

    def get(self, collection: str, item_id: str) -> IndexItem | None:
        qname = self._existing_collection(collection)
        if qname is None:
            return None
        point_id = _point_id(collection, item_id)
        found = self._client.retrieve(collection_name=qname, ids=[point_id], with_payload=True)
        if not found:
            return None
        payload = dict(found[0].payload or {})
        return IndexItem(
            id=str(payload.get("id", item_id)),
            text=str(payload.get("text", "")),
            metadata=dict(payload.get("metadata") or {}),
        )

    def search(
        self,
        collection: str,
        query_vector: list[float] | np.ndarray,
        k: int = 5,
    ) -> list[SearchHit]:
        if k <= 0:
            return []
        qname = self._existing_collection(collection)
        if qname is None:
            return []
        query = np.asarray(query_vector, dtype=np.float32).reshape(-1)
        if query.shape != (self.dim,):
            raise ValueError("query_vector dimension does not match index dimension")
        response = self._client.query_points(
            collection_name=qname,
            query=[float(component) for component in query],
            limit=k,
            with_payload=True,
        )
        hits: list[SearchHit] = []
        for point in response.points:
            payload = dict(point.payload or {})
            hits.append(
                SearchHit(
                    id=str(payload.get("id", point.id)),
                    score=round(float(point.score), 6),
                    text=str(payload.get("text", "")),
                    metadata=dict(payload.get("metadata") or {}),
                )
            )
        return hits

    def count(self, collection: str) -> int:
        qname = self._existing_collection(collection)
        if qname is None:
            return 0
        return int(self._client.count(collection_name=qname, exact=True).count)

    def collections(self) -> list[str]:
        known = []
        for collection, qname in self._names.items():
            if self._exists(qname):
                known.append(collection)
        return sorted(known)

    def clear(self, collection: str) -> None:
        qname = self._names.get(collection)
        if qname is not None and self._exists(qname):
            self._client.delete_collection(qname)
        self._names.pop(collection, None)
        self._save_names()

    def persist(self, directory: str | Path | None = None) -> Path:
        # Qdrant local mode writes on every upsert/delete; nothing else to flush.
        self.location.mkdir(parents=True, exist_ok=True)
        return self.location

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass


def build_vector_db_index(settings: Settings, dim: int) -> Any:
    """Build the configured vector DB index. Raises if the config is invalid."""
    config = settings.vector_db
    provider = (config.provider or "").strip().lower()
    if provider == "qdrant":
        return QdrantVectorIndex(dim=dim, location=settings.paths.vector_db_dir)
    raise ValueError(f"Unsupported vector DB provider {provider!r}; supported providers: qdrant")
