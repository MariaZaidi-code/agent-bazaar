from __future__ import annotations

import io
import json
import re
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import Settings
from app.core.db import connect
from app.knowledge.retrieval import TfidfIndex, tokenize
from app.providers.base import BaseProvider
from app.schemas import DocumentInfo

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


class DocumentStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        settings.ensure_dirs()
        self._lock = threading.RLock()
        self._connection = connect(settings.documents_db)
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                document_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                text TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '[]',
                version INTEGER NOT NULL DEFAULT 1,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS document_chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                FOREIGN KEY(document_id) REFERENCES documents(document_id) ON DELETE CASCADE
            )
            """
        )
        self._connection.commit()
        for column, definition in (
            ("tags", "TEXT NOT NULL DEFAULT '[]'"),
            ("version", "INTEGER NOT NULL DEFAULT 1"),
            ("chunk_count", "INTEGER NOT NULL DEFAULT 0"),
            ("owner_user_id", "TEXT NOT NULL DEFAULT 'user_demo'"),
            ("owner_workspace_id", "TEXT NOT NULL DEFAULT 'ws_demo'"),
            ("visibility", "TEXT NOT NULL DEFAULT 'private'"),
        ):
            try:
                self._connection.execute(f"ALTER TABLE documents ADD COLUMN {column} {definition}")
                self._connection.commit()
            except sqlite3.OperationalError:
                pass
        seed_project_text = (
            b"Agent Bazaar project brief. Agent Bazaar is a multi-agent system that "
            b"validates third-party services before a developer relies on them. "
            b"The system maps service listings to a shared ontology and stores them in "
            b"a knowledge graph. The Client agent finds, ranks, composes and executes "
            b"tools, while the Auditor verifies provider claims with documentation and "
            b"live probes. The Mapper learns from corrections and repairs drifted "
            b"mappings. The project uses free resources and reports its results against "
            b"two baselines: plain LLM tool-calling and retrieval without the ontology. "
            b"The main goal is to make third-party service use discoverable, verifiable, "
            b"composable and self-healing. The demonstration chains geocoding, weather "
            b"and currency tools, shows claim badges, and recovers from an injected "
            b"provider outage using a compatible substitute."
        ).decode("utf-8")
        # Older startup code made every file with this filename public and rewrote
        # its owner. Keep the known seed public, but quarantine mismatched rows.
        # Their original owner cannot be reconstructed after that old rewrite.
        self._connection.execute(
            "UPDATE documents SET visibility = 'private', "
            "owner_user_id = CASE WHEN owner_user_id = 'system' THEN 'legacy_unclaimed' ELSE owner_user_id END, "
            "owner_workspace_id = CASE WHEN owner_user_id = 'system' THEN '' ELSE owner_workspace_id END "
            "WHERE name = 'agent_bazaar_project_brief.txt' AND text <> ?",
            (seed_project_text,),
        )
        self._connection.execute(
            "UPDATE documents SET visibility = 'public', owner_user_id = 'system', owner_workspace_id = '' "
            "WHERE name = 'agent_bazaar_project_brief.txt' AND text = ? AND owner_user_id IN ('system', 'user_demo')",
            (seed_project_text,),
        )
        self._connection.commit()
        # Older installs stored extracted text without materialized chunks.
        # Backfill those rows so they work with scoped task evidence retrieval.
        with self._lock:
            legacy_rows = self._connection.execute(
                """
                SELECT d.document_id, d.text
                FROM documents d
                WHERE NOT EXISTS (
                    SELECT 1 FROM document_chunks dc WHERE dc.document_id = d.document_id
                )
                """
            ).fetchall()
            for row in legacy_rows:
                chunks = self._chunk_text(str(row["text"] or ""), 500)
                if not chunks or not chunks[0]:
                    continue
                for index, chunk in enumerate(chunks):
                    self._connection.execute(
                        """
                        INSERT INTO document_chunks (chunk_id, document_id, chunk_index, text)
                        VALUES (?, ?, ?, ?)
                        """,
                        (f"{row['document_id']}_{index}", row["document_id"], index, chunk),
                    )
                self._connection.execute(
                    "UPDATE documents SET chunk_count = ? WHERE document_id = ?",
                    (len(chunks), row["document_id"]),
                )
            self._connection.commit()
        if settings.seed_document and not self.list():
            self.add_document(
                "agent_bazaar_project_brief.txt",
                (
                    b"Agent Bazaar project brief. Agent Bazaar is a multi-agent system that "
                    b"validates third-party services before a developer relies on them. "
                    b"The system maps service listings to a shared ontology and stores them in "
                    b"a knowledge graph. The Client agent finds, ranks, composes and executes "
                    b"tools, while the Auditor verifies provider claims with documentation and "
                    b"live probes. The Mapper learns from corrections and repairs drifted "
                    b"mappings. The project uses free resources and reports its results against "
                    b"two baselines: plain LLM tool-calling and retrieval without the ontology. "
                    b"The main goal is to make third-party service use discoverable, verifiable, "
                    b"composable and self-healing. The demonstration chains geocoding, weather "
                    b"and currency tools, shows claim badges, and recovers from an injected "
                    b"provider outage using a compatible substitute."
                ),
                owner_user_id="system",
                owner_workspace_id="",
                visibility="public",
            )

    @staticmethod
    def _extract_text(name: str, data: bytes) -> str:
        suffix = Path(name).suffix.lower()
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(data))
                return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
            except Exception as exc:
                raise ValueError(f"could not parse PDF: {exc}") from exc
        if suffix == ".docx":
            try:
                from docx import Document

                document = Document(io.BytesIO(data))
                return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
            except Exception as exc:
                raise ValueError(f"could not parse DOCX: {exc}") from exc
        for encoding in ("utf-8", "utf-16", "latin-1"):
            try:
                return data.decode(encoding).lstrip("\ufeff \t\r\n")
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore").lstrip("\ufeff \t\r\n")

    @staticmethod
    def _chunk_text(text: str, max_chars: int = 500) -> list[str]:
        pieces = [part.strip() for part in re.split(r"\n+", text) if part.strip()]
        chunks: list[str] = []
        for piece in pieces:
            if len(piece) <= max_chars:
                chunks.append(piece)
                continue
            sentences = SENTENCE_SPLIT.split(piece)
            current = ""
            for sentence in sentences:
                if len(current) + len(sentence) + 1 > max_chars and current:
                    chunks.append(current.strip())
                    current = sentence
                else:
                    current = f"{current} {sentence}".strip()
            if current:
                chunks.append(current.strip())
        if not chunks:
            chunks = [
                text[i : i + max_chars].strip()
                for i in range(0, len(text), max_chars)
                if text[i : i + max_chars].strip()
            ]
        return chunks or [text[:max_chars]]

    def add_document(
        self,
        name: str,
        data: bytes,
        *,
        owner_user_id: str = "user_demo",
        owner_workspace_id: str = "ws_demo",
        visibility: str = "private",
    ) -> DocumentInfo:
        if not data:
            raise ValueError("document is empty")
        text = self._extract_text(name, data)
        if not text:
            raise ValueError("no text could be extracted from the document")
        document_id = f"doc_{uuid4().hex[:12]}"
        suffix = Path(name).suffix.lower() or ".txt"
        path = self.settings.uploads_dir / f"{document_id}{suffix}"
        path.write_bytes(data)
        created_at = datetime.now(UTC)
        chunks = self._chunk_text(text, 500)
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO documents
                    (document_id, name, path, size_bytes, text, tags, version, chunk_count,
                     owner_user_id, owner_workspace_id, visibility, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    name,
                    str(path),
                    len(data),
                    text,
                    "[]",
                    1,
                    len(chunks),
                    owner_user_id,
                    owner_workspace_id,
                    visibility,
                    created_at.isoformat(),
                ),
            )
            for index, chunk in enumerate(chunks):
                self._connection.execute(
                    """
                    INSERT INTO document_chunks (chunk_id, document_id, chunk_index, text)
                    VALUES (?, ?, ?, ?)
                    """,
                    (f"{document_id}_{index}", document_id, index, chunk),
                )
            self._connection.commit()
        return DocumentInfo(
            document_id=document_id,
            name=name,
            size_bytes=len(data),
            text_chars=len(text),
            tags=[],
            version=1,
            chunks=len(chunks),
            visibility=visibility,
            created_at=created_at,
        )

    def _parse_tags(self, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item) for item in value]
        if not value:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed]
        except (json.JSONDecodeError, TypeError):
            pass
        return []

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT document_id, name, size_bytes, length(text) AS text_chars, tags, version,
                       chunk_count, visibility, owner_user_id, owner_workspace_id, created_at
                FROM documents ORDER BY created_at DESC
                """
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["tags"] = self._parse_tags(item.get("tags"))
            item["version"] = int(item.get("version") or 1)
            item["chunks"] = int(item.get("chunk_count") or 0)
            result.append(item)
        return result

    def list_accessible(self, user_id: str, workspace_id: str, authenticated: bool) -> list[dict[str, Any]]:
        result = []
        for item in self.list():
            owned = (
                authenticated
                and item.get("owner_user_id") == user_id
                and item.get("owner_workspace_id") == workspace_id
            )
            if item.get("visibility") != "public" and not owned:
                continue
            visible = {key: value for key, value in item.items() if key not in {"owner_user_id", "owner_workspace_id"}}
            visible["can_edit"] = bool(owned)
            result.append(visible)
        return result

    def can_access(self, document_id: str, user_id: str, workspace_id: str, authenticated: bool) -> bool:
        document = self.get(document_id)
        if document is None:
            return False
        return document.get("visibility") == "public" or (
            authenticated
            and document.get("owner_user_id") == user_id
            and document.get("owner_workspace_id") == workspace_id
        )

    def set_visibility(self, document_id: str, user_id: str, workspace_id: str, visibility: str) -> bool:
        if visibility not in {"private", "public"}:
            raise ValueError("Visibility must be private or public.")
        with self._lock:
            row = self._connection.execute(
                "SELECT document_id FROM documents "
                "WHERE document_id = ? AND owner_user_id = ? AND owner_workspace_id = ?",
                (document_id, user_id, workspace_id),
            ).fetchone()
            if row is None:
                return False
            self._connection.execute(
                "UPDATE documents SET visibility = ?, version = version + 1 WHERE document_id = ?",
                (visibility, document_id),
            )
            self._connection.commit()
        return True

    def get(self, document_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM documents WHERE document_id = ?", (document_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["tags"] = self._parse_tags(item.get("tags"))
        item["version"] = int(item.get("version") or 1)
        item["chunks"] = int(item.get("chunk_count") or 0)
        return item

    def latest(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM documents ORDER BY created_at DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def get_chunks(self, document_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT chunk_id, document_id, chunk_index, text
                FROM document_chunks WHERE document_id = ? ORDER BY chunk_index
                """,
                (document_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_tags(self, document_id: str, tags: list[str]) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT document_id FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            if row is None:
                return False
            self._connection.execute(
                """
                UPDATE documents SET tags = ?, version = version + 1 WHERE document_id = ?
                """,
                (json.dumps(tags), document_id),
            )
            self._connection.commit()
        return True

    def search_documents(
        self,
        query: str,
        top_k: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        selected_ids = list(dict.fromkeys(str(item) for item in (document_ids or []) if str(item)))
        with self._lock:
            query_sql = """
                SELECT dc.document_id, dc.chunk_index, dc.text, d.name
                FROM document_chunks dc JOIN documents d ON d.document_id = dc.document_id
            """
            if selected_ids:
                placeholders = ",".join("?" for _ in selected_ids)
                rows = self._connection.execute(
                    f"{query_sql} WHERE dc.document_id IN ({placeholders})",
                    selected_ids,
                ).fetchall()
            else:
                rows = self._connection.execute(query_sql).fetchall()
        if not rows:
            return []
        documents = {f"{row['document_id']}:{row['chunk_index']}": row["text"] for row in rows}
        index = TfidfIndex(documents)
        ranked = index.search(query, top_k=top_k)
        meta = {f"{row['document_id']}:{row['chunk_index']}": row for row in rows}
        results = []
        for key, score in ranked:
            if float(score) <= 0.0:
                continue
            row = meta[key]
            results.append(
                {
                    "document_id": row["document_id"],
                    "name": row["name"],
                    "chunk_index": row["chunk_index"],
                    "snippet": row["text"][:300],
                    "text": row["text"],
                    "score": round(float(score), 4),
                }
            )
        return results

    def delete(self, document_id: str) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT path FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            if row is None:
                return False
            self._connection.execute("DELETE FROM document_chunks WHERE document_id = ?", (document_id,))
            self._connection.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
            self._connection.commit()
        path = Path(row["path"])
        try:
            resolved = path.resolve()
            if resolved.is_file() and self.settings.uploads_dir.resolve() in resolved.parents:
                resolved.unlink()
        except OSError:
            pass
        return True


class DocumentQAProvider(BaseProvider):
    # v2: fact-bearing sentences outrank title-like matches, and the
    # "according to X," attribution clause is excluded from scoring.
    cache_version = 2
    def __init__(self, *args: Any, document_store: DocumentStore, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.document_store = document_store

    @staticmethod
    def _chunks(text: str, max_chars: int = 700) -> list[str]:
        paragraphs = [piece.strip() for piece in text.split("\n") if piece.strip()]
        chunks: list[str] = []
        for paragraph in paragraphs:
            if len(paragraph) <= max_chars:
                chunks.append(paragraph)
                continue
            sentences = SENTENCE_SPLIT.split(paragraph)
            current = ""
            for sentence in sentences:
                if len(current) + len(sentence) > max_chars and current:
                    chunks.append(current.strip())
                    current = sentence
                else:
                    current = f"{current} {sentence}".strip()
            if current:
                chunks.append(current.strip())
        return chunks or [text[:max_chars]]

    def _answer(self, params: dict[str, Any]) -> dict[str, Any]:
        question = str(params.get("question", "")).strip()
        if not question:
            raise ValueError("question is required")
        requested_ids = params.get("document_ids") or []
        document_id = str(params.get("document_id", "") or "")
        if isinstance(requested_ids, str):
            requested_ids = [requested_ids]
        selected_ids = list(dict.fromkeys(str(item) for item in requested_ids if str(item)))
        if document_id and document_id not in selected_ids:
            selected_ids.append(document_id)
        available = {str(item["document_id"]): item for item in self.document_store.list()}
        documents = [available.get(item) for item in selected_ids] if selected_ids else []
        documents = [item for item in documents if item is not None]
        if not documents:
            if selected_ids:
                # An explicit selection that resolves to nothing is an error:
                # never silently answer from a different knowledge source.
                raise ValueError("select a knowledge source before asking a document question")
            # No selection was made (agent runs, seeded demos). Fall back to the
            # newest *public* knowledge source so document questions keep working
            # without exposing private documents.
            fallback = next(
                (item for item in self.document_store.list() if item.get("visibility") == "public"),
                None,
            )
            if fallback is None:
                raise ValueError("select a knowledge source before asking a document question")
            documents = [fallback]
        hits = self.document_store.search_documents(
            question,
            top_k=5,
            document_ids=[str(item["document_id"]) for item in documents],
        )
        if not hits:
            hits = [
                {
                    "document_id": document["document_id"],
                    "name": document["name"],
                    "chunk_index": first_chunk.get("chunk_index", 0),
                    "text": first_chunk.get("text", ""),
                    "score": 0.0,
                }
                for document in documents
                for first_chunk in self.document_store.get_chunks(str(document["document_id"]))[:1]
            ]
        # "According to the uploaded brief, what is ..." — the attribution
        # clause is not the information need. Scoring those words gives the
        # document title an unfair advantage over the sentence with the facts.
        focus = re.sub(
            r"(?is)^\s*(?:according to|based on)\b.*?,\s*",
            "",
            question,
        ).strip()
        query_tokens = set(tokenize(focus or question))
        candidates: list[tuple[float, float, str, set[str]]] = []
        seen_sentences: set[str] = set()
        for hit in hits:
            chunk = str(hit["text"])
            score = float(hit.get("score") or 0.0)
            for sentence in SENTENCE_SPLIT.split(chunk):
                clean = sentence.strip()
                if not clean or clean in seen_sentences:
                    continue
                seen_sentences.add(clean)
                overlap = query_tokens & set(tokenize(clean))
                if not overlap:
                    continue
                coverage = len(overlap) / max(1, len(query_tokens))
                # Retrieve rank is useful as a tie-breaker, but a title-like
                # sentence that merely repeats the question wording must not
                # outrank a sentence that actually contains the facts.
                candidates.append((coverage, score, clean, overlap))
        candidates.sort(key=lambda item: (-item[0], -item[1], len(item[2])))
        selected: list[str] = []
        covered: set[str] = set()
        for coverage, score, sentence, overlap in candidates:
            if not (overlap - covered):
                continue
            selected.append(sentence)
            covered |= overlap
            if len(selected) >= 2:
                break
        best = " ".join(selected)
        best_score = coverage if candidates else 0.0
        if not best or best_score <= 0.0:
            best = str(hits[0]["text"])
            answer = f"The document does not directly answer that question. The closest passage is: {best}"
        else:
            answer = best
        answer = answer.lstrip("\ufeff \t\r\n")
        citations = [
            {
                "document_id": hit["document_id"],
                "name": hit["name"],
                "chunk_index": hit["chunk_index"],
                "quote": str(hit["text"])[:350],
                "score": round(float(hit.get("score") or 0.0), 4),
            }
            for hit in hits[:3]
        ]
        return {
            "answer": {
                "answer": answer,
                "citations": citations,
                "document_id": documents[0]["document_id"],
                "document_ids": [item["document_id"] for item in documents],
            }
        }

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._answer(params)

    async def offline(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._answer(params)
