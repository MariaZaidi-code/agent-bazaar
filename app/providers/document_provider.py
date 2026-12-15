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
            ("scope", "TEXT NOT NULL DEFAULT 'workspace'"),
            ("agent_id", "TEXT NOT NULL DEFAULT ''"),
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
        if suffix == ".xlsx":
            try:
                import xml.etree.ElementTree as ET
                import zipfile

                def _local(tag: str) -> str:
                    return tag.split("}")[-1]

                lines: list[str] = []
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    names = set(archive.namelist())
                    shared: list[str] = []
                    if "xl/sharedStrings.xml" in names:
                        sroot = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                        for si in sroot:
                            shared.append("".join(node.text or "" for node in si.iter() if _local(node.tag) == "t"))
                    sheet_names = sorted(
                        item for item in names if item.startswith("xl/worksheets/sheet") and item.endswith(".xml")
                    )
                    for sheet_name in sheet_names:
                        sroot = ET.fromstring(archive.read(sheet_name))
                        for row in sroot.iter():
                            if _local(row.tag) != "row":
                                continue
                            cells: list[str] = []
                            for cell in row:
                                if _local(cell.tag) != "c":
                                    continue
                                cell_type = cell.get("t") or ""
                                value: str | None = None
                                inline = ""
                                for node in cell.iter():
                                    local = _local(node.tag)
                                    if local == "v":
                                        value = node.text
                                    elif local == "t" and cell_type == "inlineStr":
                                        inline += node.text or ""
                                if cell_type == "s" and value is not None:
                                    try:
                                        cells.append(shared[int(float(value))])
                                    except (ValueError, IndexError):
                                        cells.append("")
                                elif cell_type == "inlineStr":
                                    cells.append(inline)
                                elif value is not None:
                                    cells.append(value)
                            if any(cells):
                                lines.append(", ".join(cells))
                            if len(lines) >= 5000:
                                break
                return "\n".join(lines).strip()[:200000]
            except Exception as exc:
                raise ValueError(f"could not parse XLSX: {exc}") from exc
        if suffix in {".xls", ".zip", ".gz", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".mp3", ".mp4", ".bin", ".exe", ".dll"}:
            raise ValueError(
                f"unsupported document format '{suffix}'; supported formats are PDF, DOCX, XLSX, TXT, MD and JSON"
            )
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
        agent_id: str = "",
        scope: str = "workspace",
    ) -> DocumentInfo:
        if not data:
            raise ValueError("document is empty")
        clean_scope = scope if scope in {"workspace", "agent"} else "workspace"
        clean_agent = str(agent_id or "").strip() if clean_scope == "agent" else ""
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
                     owner_user_id, owner_workspace_id, visibility, scope, agent_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    clean_scope,
                    clean_agent,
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
            scope=clean_scope,
            agent_id=clean_agent,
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
                       chunk_count, visibility, scope, agent_id, owner_user_id, owner_workspace_id, created_at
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

    def list_accessible(self, user_id: str, workspace_id: str, authenticated: bool, *, agent_id: str | None = None) -> list[dict[str, Any]]:
        result = []
        for item in self.list():
            if agent_id is not None and str(item.get("agent_id") or "") != agent_id:
                continue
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

    def agent_document_ids(self, user_id: str, workspace_id: str, agent_id: str) -> list[str]:
        """Knowledge-memory docs scoped to one agent, owned by this user/workspace."""
        if not agent_id:
            return []
        with self._lock:
            rows = self._connection.execute(
                "SELECT document_id FROM documents WHERE agent_id = ? AND owner_user_id = ? "
                "AND owner_workspace_id = ? ORDER BY created_at DESC",
                (agent_id, user_id, workspace_id),
            ).fetchall()
        return [str(row["document_id"]) for row in rows]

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
    # v6: headings and short labels can no longer be returned as the answer,
    # so cached heading-only answers must not be replayed.
    # v7: candidate sentences come from every chunk of the selected documents.
    cache_version = 12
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
            # Zero-overlap retrieval (e.g. compare/summarize vocabulary that
            # does not occur in the text): fall back to the opening chunks of
            # each selected document so the closest-passage answer carries
            # real evidence instead of only a title.
            hits = [
                {
                    "document_id": document["document_id"],
                    "name": document["name"],
                    "chunk_index": chunk.get("chunk_index", 0),
                    "text": chunk.get("text", ""),
                    "score": 0.0,
                }
                for document in documents
                for chunk in self.document_store.get_chunks(str(document["document_id"]))[:3]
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
        # Section headings score highest on term overlap but hold no evidence.
        # Pool every chunk of the selected documents (not only the top 5 hits)
        # so the fact-bearing sentences under those headings can be selected.
        pooled: dict[tuple[str, Any], dict[str, Any]] = {}
        for hit in hits:
            pooled[(str(hit["document_id"]), hit.get("chunk_index"))] = hit
        for document in documents:
            for chunk in self.document_store.get_chunks(str(document["document_id"])):
                pooled.setdefault(
                    (str(document["document_id"]), chunk.get("chunk_index")),
                    {
                        **chunk,
                        "document_id": document["document_id"],
                        "name": document["name"],
                        "score": 0.0,
                    },
                )
        pooled_hits = list(pooled.values())
        # A heading such as "2. Main financial risks" matches almost every
        # question word but carries no evidence. Fact-bearing sentences win,
        # then headings, then short labels; retrieval rank breaks ties.
        candidates: list[tuple[int, int, float, float, str, set[str]]] = []
        seen_sentences: set[str] = set()
        for hit in pooled_hits:
            chunk = str(hit["text"])
            score = float(hit.get("score") or 0.0)
            for sentence in SENTENCE_SPLIT.split(chunk):
                clean = sentence.strip()
                if not clean or clean in seen_sentences:
                    continue
                seen_sentences.add(clean)
                sentence_tokens = set(tokenize(clean))
                overlap = query_tokens & sentence_tokens
                coverage = len(overlap) / max(1, len(query_tokens))
                new_tokens = sentence_tokens - query_tokens
                # A title or section heading ends without sentence punctuation
                # ("2. Main financial risks", "… Quarterly Report (internal draft)").
                # Digits alone do not make a line a fact, so they no longer
                # exempt a title from this test.
                heading_like = len(clean) < 90 and not re.search(r"[.!?]\s*$", clean)
                informative = len(clean) >= 40 and len(new_tokens) >= 2 and not heading_like
                # Keep informative sentences that share no query term: a request
                # such as "analyze performance and recommend improvements" uses
                # none of the report's words, and a title must not be the answer
                # when real evidence exists.
                if not overlap and not informative:
                    continue
                # Bias towards language that actually describes the request:
                # risks, recommendations and other explanatory wording.
                intent_bonus = 1 if re.search(
                    r"\b(risk|risks|recommend\w*|should|would|could|cost|costs|increase\w*|decrease\w*|margin\w*|revenue|overdue|hedg\w*|supplier\w*)\b",
                    clean,
                    re.I,
                ) else 0
                candidates.append(
                    (
                        1 if informative else 0,
                        1 if not heading_like else 0,
                        coverage,
                        (score, intent_bonus),
                        clean,
                        overlap,
                    )
                )
        candidates.sort(key=lambda item: (-item[0], -item[1], -item[2], -item[3][1], -item[3][0], len(item[4])))
        # Summary intent ("summarize this document, main objectives, key
        # conclusions") has almost no vocabulary overlap with fact-bearing
        # sentences, so coverage ranking returns the title. For summaries,
        # select diverse sentences directly: fact-bearing (digits/dates)
        # first, then the highest-ranked chunks' opening sentences.
        summary_selected: list[str] = []
        if re.search(r"\b(summarize|summarise|summary|main points|objectives|key conclusions|main arguments)\b", question, re.I):
            # Summary vocabulary rarely occurs in the document text itself,
            # so TF-IDF retrieval can legitimately return zero hits. Pool
            # sentences from every chunk of the selected documents instead.
            pool: dict[tuple[str, Any], dict[str, Any]] = {}
            for hit in hits:
                pool[(str(hit["document_id"]), hit.get("chunk_index"))] = hit
            for document in documents:
                for chunk in self.document_store.get_chunks(str(document["document_id"])):
                    pool.setdefault(
                        (str(document["document_id"]), chunk.get("chunk_index")),
                        {**chunk, "document_id": document["document_id"], "name": document["name"], "score": 0.0},
                    )
            ranked: list[tuple[int, float, str]] = []
            seen_all: set[str] = set()
            for hit in pool.values():
                for sentence in SENTENCE_SPLIT.split(str(hit["text"])):
                    clean = sentence.strip()
                    if not clean or clean in seen_all:
                        continue
                    seen_all.add(clean)
                    ranked.append((0 if re.search(r"\d", clean) else 1, -float(hit.get("score") or 0.0), clean))
            ranked.sort(key=lambda item: (item[0], item[1]))
            selected_tokens: list[set[str]] = []
            for _rank, _neg_score, sentence in ranked:
                toks = set(tokenize(sentence))
                if any(
                    len(toks & other) / max(1, min(len(toks), len(other))) > 0.6
                    for other in selected_tokens
                ):
                    continue
                summary_selected.append(sentence)
                selected_tokens.append(toks)
                if len(summary_selected) >= 4:
                    break
        selected: list[str] = []
        covered: set[str] = set()
        sentence_limit = 3 if re.search(
            r"\b(explain|describe|compare|why|how|analyz\w*|recommend\w*|detail\w*)\b", question, re.I
        ) else 2
        # Evidence-bearing sentences only, unless the document holds none.
        usable = [item for item in candidates if item[0] == 1] or candidates
        for _informative, _not_heading, _coverage, _rank, sentence, _overlap in usable:
            toks = set(tokenize(sentence))
            if not (toks - covered):
                continue
            selected.append(sentence)
            covered |= toks
            if len(selected) >= sentence_limit:
                break
        # An explanatory request ("explain the main risks and recommendations")
        # needs more than one line of evidence. Add distinct informative
        # sentences in rank order until the limit is reached; never repeat.
        if len(selected) < sentence_limit:
            for _informative, _not_heading, _coverage, _rank, sentence, _overlap in usable:
                if sentence in selected:
                    continue
                toks = set(tokenize(sentence))
                if any(
                    len(toks & set(tokenize(other))) / max(1, min(len(toks), len(tokenize(other)))) > 0.6
                    for other in selected
                ):
                    continue
                selected.append(sentence)
                if len(selected) >= sentence_limit:
                    break
        best = " ".join(selected)
        best_score = candidates[0][2] if candidates else 0.0
        if summary_selected:
            answer = " ".join(summary_selected)
        elif not best:
            best = " ".join(str(hit["text"]) for hit in hits[:3])
            answer = f"The document does not directly answer that question. The closest passage is: {best}"
        elif best_score <= 0.0:
            # No sentence repeats the question's words. When the question's own
            # vocabulary does not occur in the document at all, say that the
            # document does not answer it; otherwise offer the closest evidence.
            document_tokens: set[str] = set()
            for pooled_hit in pooled_hits:
                document_tokens |= set(tokenize(str(pooled_hit.get("text") or "")))
            if query_tokens & document_tokens:
                answer = f"Closest evidence in the document: {best}"
            else:
                best = " ".join(str(hit["text"]) for hit in hits[:3])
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
