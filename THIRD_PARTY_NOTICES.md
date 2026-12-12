# Third-party notices

AgentBazaar integrates third-party open-source code and data. The canonical
record — licences, copyrights, what was reused vs. adapted, and what was
deliberately rejected (with reasons) — lives in:

- [`docs/OPEN_SOURCE_ATTRIBUTIONS.md`](docs/OPEN_SOURCE_ATTRIBUTIONS.md)
  (sections A–D: earlier waves; section E: the 2026-12 nine-repository
  integration — LangGraph, Rete.js, official A2A Python SDK, Jentic,
  APIs.guru, MCP Registry, and the documented patterns-only dispositions for
  langgraph-swarm, Prefect and Node-RED).

Vendored browser builds carry their MIT banner in-file, and the full Rete.js
licence text is shipped at
`app/web/static/agentbazaar/vendor/rete-LICENSE.txt`. Python dependencies
(`langgraph`, `a2a-sdk`, and their transitive chains) ship under their own
licence texts in the installed distributions; versions are pinned in
`pyproject.toml`.
