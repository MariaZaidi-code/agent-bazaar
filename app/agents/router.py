"""Automatic multi-agent routing over the existing A2A Broker.

Maps planner sub-goals to the registered specialist agents (the same registry
the coordinator endpoint uses) and decides when a top-level request should be
split across more than one specialist. No second registry, broker or workflow
engine is created here.
"""

from __future__ import annotations

#: Capability -> specialist agent registered in app/services.py.
SPECIALIST_FOR_CAPABILITY: dict[str, str] = {
    "SearchResearchPapers": "research-agent",
    "GetDBpediaSummary": "research-agent",
    "SearchWikidata": "research-agent",
    "QueryStructuredData": "data-analyst-agent",
    "TransformData": "data-analyst-agent",
    "SearchRepositories": "api-integration-agent",
    "SearchQuestions": "api-integration-agent",
    "AnswerFromDocument": "document-intelligence-agent",
    "ModifyCodeWorkspace": "code-agent",
}


def specialist_for(capability: str) -> str | None:
    return SPECIALIST_FOR_CAPABILITY.get(capability)


def plan_routing(subgoals: list) -> list[tuple[object, str]]:
    """Return ``(subgoal, specialist_name)`` pairs for routable sub-goals."""
    routes: list[tuple[object, str]] = []
    for subgoal in subgoals:
        name = specialist_for(str(getattr(subgoal, "capability", "")))
        if name:
            routes.append((subgoal, name))
    return routes


def needs_multi_agent_routing(subgoals: list) -> bool:
    """True when every sub-goal is routable and at least two specialists differ.

    Mixed requests that include a non-routable capability stay on the single
    Client Agent chain so nothing the planner asked for is dropped.
    """
    if len(subgoals) < 2:
        return False
    routes = plan_routing(subgoals)
    if len(routes) != len(subgoals):
        return False
    return len({name for _subgoal, name in routes}) >= 2


def specialist_payload(
    subgoal,
    task: str,
    document_ids: list[str],
    prior_results: list[dict] | None = None,
) -> dict[str, object]:
    """Build the task text and context for one specialist handoff.

    ``prior_results`` are completed handoffs from earlier in the same run;
    their answers are passed to the next specialist as labelled context so it
    can build on real previous findings instead of starting from nothing.
    """
    capability = str(getattr(subgoal, "capability", ""))
    slots = getattr(subgoal, "slots", {}) or {}
    description = str(getattr(subgoal, "description", "") or task)
    payload: dict[str, object] = {"task": description}
    if capability == "QueryStructuredData":
        payload["task"] = str(slots.get("question") or description)
    elif capability == "AnswerFromDocument":
        payload["document_ids"] = list(document_ids)
    chunks: list[str] = []
    for item in prior_results or []:
        answer = str(item.get("answer") or "").strip()
        if not answer or item.get("error"):
            continue
        agent = str(item.get("recipient") or "specialist")
        handoff_capability = str(item.get("capability") or "")
        chunks.append(f"{agent} ({handoff_capability}) returned:\n{answer[:1500]}")
    if chunks:
        payload["context"] = (
            "Findings from earlier agents in this run (use as context; do not repeat them verbatim):\n\n"
            + "\n\n".join(chunks)
        )
    return payload
