"""Read-only impact analysis for ontology changes.

The analyzer deliberately accepts plain mappings and tool records; it never
mutates KgStore or RDF artifacts. Provenance and review live in
``agent_bazaar.ontology.governance``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from agent_bazaar.models import ToolRecord, ToolSummary


class ImpactReport(BaseModel):
    subject: str
    affected_tools: list[str] = Field(default_factory=list)
    affected_mappings: list[str] = Field(default_factory=list)
    affected_capabilities: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "low"
    notes: list[str] = Field(default_factory=list)


class OntologyImpactAnalyzer:
    """Report which tools, mappings and capabilities depend on a concept."""

    def analyze(
        self,
        subject: str,
        *,
        tools: list[ToolRecord | ToolSummary] | None = None,
        mappings: list[dict[str, Any]] | None = None,
        task_references: list[dict[str, Any]] | None = None,
    ) -> ImpactReport:
        needle = subject.strip()
        if not needle:
            raise ValueError("subject must not be empty")

        affected_tools: list[str] = []
        affected_capabilities: list[str] = []
        for tool in tools or []:
            tool_id = str(getattr(tool, "tool_id", ""))
            capabilities = list(getattr(tool, "capabilities", []) or [])
            fields: list[Any] = []
            for attr in ("inputs", "outputs"):
                fields.extend(list(getattr(tool, attr, []) or []))
            concepts = {
                str(getattr(field, "concept", ""))
                for field in fields
                if getattr(field, "concept", None) is not None
            }
            if needle in capabilities or needle in concepts:
                affected_tools.append(tool_id)
                affected_capabilities.extend(capability for capability in capabilities if capability == needle)

        affected_mappings: list[str] = []
        for mapping in mappings or []:
            if str(mapping.get("concept") or "") == needle:
                label = str(mapping.get("field_path") or mapping.get("mapping_id") or "")
                if label:
                    affected_mappings.append(label)

        task_hits = 0
        for task in task_references or []:
            if needle in str(task.get("task") or "") or needle in str(task.get("capability") or ""):
                task_hits += 1

        if affected_tools or affected_mappings:
            severity: Literal["low", "medium", "high"] = "high"
        elif task_hits:
            severity = "medium"
        else:
            severity = "low"

        notes: list[str] = []
        if task_hits:
            notes.append(f"{task_hits} task reference(s) mention the subject")
        return ImpactReport(
            subject=needle,
            affected_tools=sorted(set(affected_tools)),
            affected_mappings=sorted(set(affected_mappings)),
            affected_capabilities=sorted(set(affected_capabilities)),
            severity=severity,
            notes=notes,
        )
