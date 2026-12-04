"""Curated, read-only workflows for the public AgentBazaar task catalogue."""

from __future__ import annotations

PUBLIC_WORKFLOWS: tuple[dict[str, object], ...] = (
    {
        "id": "local-conditions",
        "title": "Check local conditions",
        "goal": "weather",
        "summary": "Get a weather outlook and, when available, related air-quality or alert information.",
        "audience": "Anyone planning an outdoor activity",
        "task": (
            "Check the weather forecast and any relevant weather alerts for Islamabad, Pakistan for today. "
            "Include the source and say if any part is unavailable."
        ),
        "steps": [
            "Find a forecast for the place and date",
            "Check for related public alerts",
            "Summarize the result and sources",
        ],
        "safeguards": ["Read-only public information", "Not an emergency alert service"],
        "risk": "Low risk",
    },
    {
        "id": "research-brief",
        "title": "Build a research brief",
        "goal": "research",
        "summary": "Find public research or news references and summarize what the sources say.",
        "audience": "Students, readers, and community researchers",
        "task": (
            "Find recent research papers and reputable public references about urban heat islands. "
            "Summarize the main themes, link sources, and distinguish source findings from your summary."
        ),
        "steps": [
            "Search public research sources",
            "Collect source links and titles",
            "Summarize themes with source attribution",
        ],
        "safeguards": [
            "A research summary is not a substitute for reading the sources",
            "Search coverage may be incomplete",
        ],
        "risk": "Low risk",
    },
    {
        "id": "travel-basics",
        "title": "Compare travel basics",
        "goal": "travel",
        "summary": "Look up public country, local-time, and holiday information to help prepare a trip.",
        "audience": "People planning an early-stage trip",
        "task": (
            "Give me a travel basics brief for visiting Japan next month: country facts, local time zones, "
            "and public holidays that may affect travel. Link sources and mark anything that needs "
            "current confirmation."
        ),
        "steps": [
            "Look up public destination information",
            "Check local-time and calendar data",
            "List facts and items to confirm before travel",
        ],
        "safeguards": ["Does not book or purchase anything", "Confirm entry rules and schedules with official sources"],
        "risk": "Low risk",
    },
    {
        "id": "place-and-route",
        "title": "Find a place or route",
        "goal": "places",
        "summary": "Search public place information or request a route between locations.",
        "audience": "People navigating or exploring a place",
        "task": (
            "Find public points of interest near the Lahore Fort in Lahore. Give me a short list with "
            "source links, and mention if location results are incomplete."
        ),
        "steps": ["Resolve the requested place", "Search public location data", "Return results with source details"],
        "safeguards": ["Location coverage varies by provider", "Check accessibility and opening hours with the venue"],
        "risk": "Low risk",
    },
    {
        "id": "writing-helper",
        "title": "Translate or improve writing",
        "goal": "language",
        "summary": "Translate text or check clarity and grammar while preserving the intended meaning.",
        "audience": "Anyone writing across languages",
        "task": (
            "Translate this sentence from English to Urdu, then check that the translation preserves its "
            "meaning: 'The meeting has been moved to Thursday afternoon.' Explain any ambiguity."
        ),
        "steps": ["Identify the language task", "Use a language service", "Return the result and note ambiguity"],
        "safeguards": ["Review translations before using them for legal, medical, or official purposes"],
        "risk": "Low risk",
    },
)


def list_public_workflows(goal: str = "", query: str = "") -> list[dict[str, object]]:
    goal = goal.strip().casefold()
    query = query.strip().casefold()
    results = []
    for workflow in PUBLIC_WORKFLOWS:
        if goal and str(workflow["goal"]) != goal:
            continue
        if query and query not in " ".join(str(value) for value in workflow.values()).casefold():
            continue
        results.append(dict(workflow))
    return results
