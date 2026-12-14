"""Skills marketplace — reusable, versioned agent skill packages.

A *skill* packages a reusable instruction block + required service/tool
capabilities + discovery metadata.  Patterns reviewed against openly-licensed
skills-registry references (e.g. ``Soonkeira/skill-nexus-hub``, MIT); this is
an independently implemented, lightweight SQLite/FastAPI marketplace that
reuses AgentBazaar's existing workspace authorization, audit, service layer
and agents rather than introducing a separate application.

Flow supported: discovery → install → version management → upgrade /
rollback-style pinned reinstall → disable / re-enable → uninstall.  Skills
can create real AgentBazaar agent drafts pre-filled from skill instructions +
capabilities.  Nothing here touches the ontology knowledge graph; NVIDIA
governance is unaffected.
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:[-+][0-9A-Za-z.\-+]+)?$")
SLUG_RE = re.compile(r"[^a-z0-9]+")


def is_valid_version(version: str) -> bool:
    return bool(SEMVER_RE.fullmatch(version.strip()))


def _slug(name: str) -> str:
    slug = SLUG_RE.sub("-", name.lower()).strip("-")
    return slug or secrets.token_hex(4)


def _iso() -> str:
    from app.platform import iso

    return iso()


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    try:
        loaded = json.loads(value or "[]")
        return loaded if isinstance(loaded, list) else []
    except (ValueError, TypeError):
        return []


def _clean_capabilities(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    cleaned: list[str] = []
    for value in values:
        if isinstance(value, str) and value.strip() and value.strip() not in cleaned:
            cleaned.append(value.strip())
    return cleaned[:64]


def _skill_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["tags"] = _json_list(item.pop("tags_json", "[]"))
    item["capabilities"] = _json_list(item.pop("capabilities_json", "[]"))
    item.pop("owner_user_id", None)
    return item


def _version_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["capabilities"] = _json_list(item.pop("capabilities_json", "[]"))
    return item


class SkillsMarketplace:
    """Skills registry + marketplace over AgentBazaar's ``PlatformStore``."""

    def __init__(self, platform: Any) -> None:
        self.platform = platform

    # -- create / read -----------------------------------------------------

    def create(
        self,
        user_id: str,
        workspace_id: str,
        *,
        name: str,
        instructions: str,
        summary: str = "",
        category: str = "custom",
        tags: list[str] | None = None,
        capabilities: list[str] | None = None,
        visibility: str = "private",
        version: str = "1.0.0",
    ) -> dict[str, Any]:
        name = name.strip()
        instructions = instructions.strip()
        if not name:
            raise ValueError("Give the skill a name.")
        if len(name) > 120:
            raise ValueError("Skill name must be at most 120 characters.")
        if not instructions:
            raise ValueError("Skill instructions are required.")
        if len(instructions) > 20000:
            raise ValueError("Skill instructions are too long.")
        if not is_valid_version(version):
            raise ValueError("Version must be semantic versioning, e.g. 1.0.0.")
        if visibility not in {"private", "workspace", "public"}:
            raise ValueError("Visibility must be private, workspace or public.")

        skill_id = f"skill_{secrets.token_hex(8)}"
        version_id = f"skv_{secrets.token_hex(8)}"
        slug = _slug(name)
        clean_caps = _clean_capabilities(capabilities or [])
        tags_clean = [str(t).strip()[:40] for t in (tags or []) if str(t).strip()][:20]
        now = _iso()
        with self.platform._lock:
            self.platform._connection.execute(
                """
                INSERT INTO skills(skill_id, owner_user_id, workspace_id, name, slug, summary, category,
                                   tags_json, visibility, version, instructions, capabilities_json,
                                   created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    skill_id,
                    user_id,
                    workspace_id,
                    name,
                    slug,
                    summary.strip()[:500],
                    (category or "custom").strip()[:60],
                    json.dumps(tags_clean),
                    visibility,
                    version,
                    instructions,
                    json.dumps(clean_caps),
                    now,
                    now,
                ),
            )
            self.platform._connection.execute(
                """
                INSERT INTO skill_versions(version_id, skill_id, version, instructions, capabilities_json,
                                           summary, readme, changelog, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '', '', 'published', ?)
                """,
                (version_id, skill_id, version, instructions, json.dumps(clean_caps), summary.strip()[:500], now),
            )
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.created", skill_id)
        return self.get(skill_id, workspace_id, include_private=True) or {}

    def get(self, skill_id: str, workspace_id: str, *, include_private: bool = False) -> dict[str, Any] | None:
        with self.platform._lock:
            row = self.platform._connection.execute("SELECT * FROM skills WHERE skill_id = ?", (skill_id,)).fetchone()
        if not row:
            return None
        item = _skill_row(row)
        if include_private:
            return item
        if item.get("visibility") != "public" and item.get("workspace_id") != workspace_id:
            return None
        return item

    def list(
        self, workspace_id: str, *, query: str = "", category: str = "", include_installed: bool = True
    ) -> list[dict[str, Any]]:
        sql = (
            "SELECT * FROM skills WHERE (visibility = 'public' OR workspace_id = ?"
            + (
                " OR skill_id IN (SELECT skill_id FROM skill_installations WHERE workspace_id = ?)"
                if include_installed
                else ""
            )
            + ")"
        )
        params: list[Any] = [workspace_id, workspace_id] if include_installed else [workspace_id]
        if category:
            sql += " AND category = ?"
            params.append(category)
        sql += " ORDER BY updated_at DESC"
        with self.platform._lock:
            rows = self.platform._connection.execute(sql, params).fetchall()
        items = [_skill_row(row) for row in rows]
        # Reuse provenance: how many agents were created from each skill.
        with self.platform._lock:
            count_rows = self.platform._connection.execute(
                "SELECT skill_id, COUNT(*) AS c FROM agent_skill_bindings WHERE workspace_id = ? GROUP BY skill_id",
                (workspace_id,),
            ).fetchall()
        counts = {str(row["skill_id"]): int(row["c"]) for row in count_rows}
        for item in items:
            item["agent_count"] = counts.get(str(item.get("skill_id")), 0)
        if query.strip():
            from app.agents.agent_discovery import score_query_fit

            q = query.strip()
            scored = []
            for item in items:
                fit = score_query_fit(
                    q,
                    name=item.get("name") or "",
                    summary=item.get("summary") or "",
                    category=item.get("category") or "",
                    capabilities=item.get("tags") or [],
                    service_texts=[item.get("instructions") or ""],
                )
                if fit["query_fit"] > 0:
                    scored.append((fit["query_fit"], item))
            scored.sort(key=lambda pair: -pair[0])
            return [item for _, item in scored]
        return items

    def versions(self, skill_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self.platform._lock:
            rows = self.platform._connection.execute(
                "SELECT * FROM skill_versions WHERE skill_id = ? ORDER BY created_at DESC", (skill_id,)
            ).fetchall()
        return [_version_row(row) for row in rows]

    def installed(self, workspace_id: str) -> list[dict[str, Any]]:
        with self.platform._lock:
            rows = self.platform._connection.execute(
                """
                SELECT i.installation_id, i.skill_id, i.version, i.enabled, i.created_at, i.installed_by,
                       s.name, s.summary, s.category, s.visibility
                FROM skill_installations i JOIN skills s ON s.skill_id = i.skill_id
                WHERE i.workspace_id = ? ORDER BY i.created_at DESC
                """,
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # -- versioning ---------------------------------------------------------

    def _require_owner(self, skill_id: str, user_id: str, workspace_id: str) -> dict[str, Any]:
        with self.platform._lock:
            row = self.platform._connection.execute("SELECT * FROM skills WHERE skill_id = ?", (skill_id,)).fetchone()
        if not row or row["workspace_id"] != workspace_id or row["owner_user_id"] != user_id:
            raise ValueError("Skill not found in this workspace.")
        return _skill_row(row)

    def new_version(
        self,
        skill_id: str,
        user_id: str,
        workspace_id: str,
        *,
        version: str,
        instructions: str,
        summary: str = "",
        capabilities: list[str] | None = None,
        changelog: str = "",
    ) -> dict[str, Any]:
        skill = self._require_owner(skill_id, user_id, workspace_id)
        if not is_valid_version(version):
            raise ValueError("Version must be semantic versioning, e.g. 1.2.3.")
        if not instructions.strip():
            raise ValueError("Skill instructions are required.")
        version_id = f"skv_{secrets.token_hex(8)}"
        now = _iso()
        caps = _clean_capabilities(capabilities if capabilities is not None else skill.get("capabilities") or [])
        new_summary = (summary or skill.get("summary") or "").strip()[:500]
        with self.platform._lock:
            self.platform._connection.execute(
                """
                INSERT INTO skill_versions(version_id, skill_id, version, instructions, capabilities_json,
                                           summary, readme, changelog, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '', ?, 'published', ?)
                """,
                (
                    version_id,
                    skill_id,
                    version,
                    instructions.strip(),
                    json.dumps(caps),
                    new_summary,
                    changelog[:1000],
                    now,
                ),
            )
            self.platform._connection.execute(
                "UPDATE skills SET version = ?, instructions = ?, capabilities_json = ?, summary = ?, updated_at = ? "
                "WHERE skill_id = ?",
                (version, instructions.strip(), json.dumps(caps), new_summary, now, skill_id),
            )
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.version_created", f"{skill_id}:{version}")
        with self.platform._lock:
            created_row = self.platform._connection.execute(
                "SELECT * FROM skill_versions WHERE version_id = ?", (version_id,)
            ).fetchone()
        return _version_row(created_row) if created_row else {}

    def update(
        self,
        skill_id: str,
        user_id: str,
        workspace_id: str,
        *,
        name: str | None = None,
        summary: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        visibility: str | None = None,
    ) -> dict[str, Any]:
        self._require_owner(skill_id, user_id, workspace_id)
        sets: list[str] = []
        params: list[Any] = []
        if name is not None:
            if not name.strip():
                raise ValueError("Name cannot be empty.")
            sets.append("name = ?")
            params.append(name.strip()[:120])
        if summary is not None:
            sets.append("summary = ?")
            params.append(summary.strip()[:500])
        if category is not None:
            sets.append("category = ?")
            params.append((category or "custom").strip()[:60])
        if tags is not None:
            tags_clean = [str(t).strip()[:40] for t in tags if str(t).strip()][:20]
            sets.append("tags_json = ?")
            params.append(json.dumps(tags_clean))
        if visibility is not None:
            if visibility not in {"private", "workspace", "public"}:
                raise ValueError("Visibility must be private, workspace or public.")
            sets.append("visibility = ?")
            params.append(visibility)
        if not sets:
            return self.get(skill_id, workspace_id, include_private=True) or {}
        sets.append("updated_at = ?")
        params.append(_iso())
        params.append(skill_id)
        with self.platform._lock:
            self.platform._connection.execute(f"UPDATE skills SET {', '.join(sets)} WHERE skill_id = ?", params)  # noqa: S608
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.updated", skill_id)
        return self.get(skill_id, workspace_id, include_private=True) or {}

    # -- installation -------------------------------------------------------

    def install(self, skill_id: str, user_id: str, workspace_id: str, *, version: str = "") -> dict[str, Any]:
        skill = self.get(skill_id, workspace_id, include_private=False)
        if not skill:
            # allow owners/workspace to install their own private skills
            owned = self._require_owner_optional(skill_id, user_id, workspace_id)
            skill = owned
        if not skill:
            raise ValueError("Skill not found in this workspace.")
        chosen_version = version or skill.get("version") or "1.0.0"
        known = {v["version"] for v in self.versions(skill_id, workspace_id)}
        if known and chosen_version not in known:
            raise ValueError(f"Version {chosen_version} does not exist for this skill.")
        installation_id = f"skinst_{secrets.token_hex(8)}"
        now = _iso()
        with self.platform._lock:
            self.platform._connection.execute(
                """
                INSERT INTO skill_installations(installation_id, skill_id, version, workspace_id,
                                                installed_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, skill_id) DO UPDATE SET version = excluded.version, enabled = 1,
                    installed_by = excluded.installed_by
                """,
                (installation_id, skill_id, chosen_version, workspace_id, user_id, now),
            )
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.installed", f"{skill_id}:{chosen_version}")
        return next(item for item in self.installed(workspace_id) if item["skill_id"] == skill_id)

    def _require_owner_optional(self, skill_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        try:
            return self._require_owner(skill_id, user_id, workspace_id)
        except ValueError:
            return None

    def upgrade(self, skill_id: str, user_id: str, workspace_id: str, *, version: str) -> dict[str, Any]:
        result = self.install(skill_id, user_id, workspace_id, version=version)
        chosen_version = str(result.get("version") or version or "")
        # Propagate the upgraded instructions/capabilities to agents created
        # from this skill. update_agent creates a NEW DRAFT version per agent,
        # so a published production agent is never silently replaced.
        updated = 0
        version_row = next((v for v in self.versions(skill_id, workspace_id) if v["version"] == chosen_version), None)
        if version_row:
            with self.platform._lock:
                bindings = self.platform._connection.execute(
                    "SELECT agent_id, user_id FROM agent_skill_bindings WHERE skill_id = ? AND workspace_id = ?",
                    (skill_id, workspace_id),
                ).fetchall()
            for binding in bindings:
                try:
                    changed = self.platform.update_agent(
                        str(binding["agent_id"]), str(binding["user_id"]), workspace_id,
                        instructions=version_row.get("instructions") or None,
                        capabilities=version_row.get("capabilities") or [],
                    )
                except Exception:  # noqa: BLE001 - one broken draft must not block the upgrade
                    changed = None
                if changed:
                    updated += 1
                    with self.platform._lock:
                        self.platform._connection.execute(
                            "UPDATE agent_skill_bindings SET version = ? WHERE skill_id = ? AND agent_id = ?",
                            (chosen_version, skill_id, str(binding["agent_id"])),
                        )
                        self.platform._connection.commit()
        if updated:
            self.platform.audit(user_id, workspace_id, "skill.agents_upgraded", f"{skill_id}:{updated} agent(s)")
        result["agents_updated"] = updated
        return result

    def agents_for_skill(self, skill_id: str, workspace_id: str) -> list[dict[str, Any]]:
        """Agents created from this skill (reuse provenance), workspace-scoped."""
        with self.platform._lock:
            rows = self.platform._connection.execute(
                "SELECT b.agent_id, b.version AS bound_version, b.created_at, a.name, a.archived_at "
                "FROM agent_skill_bindings b JOIN agents a ON a.agent_id = b.agent_id "
                "WHERE b.skill_id = ? AND b.workspace_id = ? ORDER BY b.created_at DESC",
                (skill_id, workspace_id),
            ).fetchall()
        return [
            {"agent_id": row["agent_id"], "name": row["name"], "bound_version": row["bound_version"],
             "archived": bool(row["archived_at"]), "created_at": row["created_at"]}
            for row in rows
        ]

    def uninstall(self, installation_id: str, user_id: str, workspace_id: str) -> bool:
        with self.platform._lock:
            result = self.platform._connection.execute(
                "DELETE FROM skill_installations WHERE installation_id = ? AND workspace_id = ?",
                (installation_id, workspace_id),
            )
            self.platform._connection.commit()
        if result.rowcount:
            self.platform.audit(user_id, workspace_id, "skill.uninstalled", installation_id)
        return result.rowcount > 0

    def set_enabled(self, installation_id: str, user_id: str, workspace_id: str, enabled: bool) -> bool:
        with self.platform._lock:
            result = self.platform._connection.execute(
                "UPDATE skill_installations SET enabled = ? WHERE installation_id = ? AND workspace_id = ?",
                (int(enabled), installation_id, workspace_id),
            )
            self.platform._connection.commit()
        if result.rowcount:
            self.platform.audit(
                user_id, workspace_id, "skill.enabled" if enabled else "skill.disabled", installation_id
            )
        return result.rowcount > 0

    def delete(self, skill_id: str, user_id: str, workspace_id: str) -> bool:
        self._require_owner(skill_id, user_id, workspace_id)
        with self.platform._lock:
            self.platform._connection.execute("DELETE FROM skills WHERE skill_id = ?", (skill_id,))
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.deleted", skill_id)
        return True

    # -- create agent from skill --------------------------------------------

    def create_agent_from_skill(
        self, skill_id: str, user_id: str, workspace_id: str, *, name: str = "", visibility: str = "private"
    ) -> dict[str, Any]:
        """Create a real AgentBazaar agent draft pre-filled from the skill."""
        skill = self.get(skill_id, workspace_id, include_private=True)
        if not skill:
            raise ValueError("Skill not found.")
        version_rows = self.versions(skill_id, workspace_id)
        current = next((v for v in version_rows if v["version"] == skill.get("version")), None)
        instructions = (current or {}).get("instructions") or skill.get("instructions") or ""
        capabilities = (current or {}).get("capabilities") or skill.get("capabilities") or []
        agent = self.platform.create_agent(
            user_id,
            workspace_id,
            name=name or skill.get("name") or "Skill agent",
            summary=skill.get("summary") or (skill.get("name") or "Skill"),
            instructions=instructions,
            capabilities=capabilities,
            category=skill.get("category") or "custom",
            visibility=visibility if visibility in {"private", "public"} else "private",
        )
        bound_version = (current or {}).get("version") or skill.get("version") or "1.0.0"
        with self.platform._lock:
            self.platform._connection.execute(
                "INSERT INTO agent_skill_bindings(agent_id, skill_id, version, user_id, workspace_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(agent_id, skill_id) DO UPDATE SET version = excluded.version",
                (agent.get("agent_id"), skill_id, bound_version, user_id, workspace_id, _iso()),
            )
            self.platform._connection.commit()
        self.platform.audit(user_id, workspace_id, "skill.agent_created", f"{skill_id}:{agent.get('agent_id')}")
        return agent
