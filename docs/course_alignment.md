# Course Alignment Implementation (Agent Based Modeling)

This document maps the course outline requirements to concrete AgentBazaar implementations added/verified in this repository.

## Lec 1-2: Agents, ABM, MAS, architecture/behavior
- Multi-agent role architecture: `app/agents/*` (planner/retriever/executor/verifier/synthesizer/repair/trust/drift etc.), `app/a2a/broker.py`.
- Agent state/attributes/lifecycle: agent registry, trust/health, workflow run states, versioning/rollback.
- ABM simulation demo (emergence): `app/abm/mesa_simulation.py`, `scripts/run_abm_simulation.py`, docs below.

## Lec 3-4: Planning/decision making, LLMs, RAG, vector DB, prompting, tool use
- Planning/decision traces: `app/agents/planner.py`, `app/agents/client.py` (`self_reflection`, trace events).
- LLM integration: `app/config.py`, `app/llm/*`, health reports LLM status.
- RAG: document ingestion/chunking/search/QA (`app/*document*`, `app/knowledge/*`, routes in `app/main.py`).
- Vector store: local vector index (`src/agent_bazaar/vec/index.py`, `embedder.py`) used for retrieval; documented as AgentBazaar vector memory/index (optional FAISS/Chroma adapters can be plugged in via same interface).
- Prompt management: `app/prompts/*.txt` and prompt templates exposed by MCP/prompts endpoints.

## Lec 5: Workflows, memory, knowledge management
- Workflow engine: `app/workflow_nodes.py`, `app/workflow_langgraph.py`, `app/workflow_durable.py`.
- Short-term memory: per-task/run context, trace messages, conversation/task state (`TraceStore`, workflow run state).
- Long-term memory: persisted documents/knowledge chunks, trust/feedback history, agent-scoped memory documents, vector index.
- Knowledge retrieval: RAG/document search endpoints.

## Lec 6-8: Patterns, multi-agent collaboration, communication/coordination
- Collaboration/A2A broker: `app/a2a/broker.py`, `app/a2a/messages.py`.
- FIPA-ACL/speech-act style metadata: `performative`, `protocol`, `conversation_id`, `ontology`, `in_reply_to` in A2A messages (REQUEST/INFORM/FAILURE/REFUSE etc.). See `docs/agent_communication_standards.md`.

## Lec 9: ReAct/CoT/ToT/reflection/self-correction/failure modes
- Reasoning patterns supported: `react`, `cot`, `tot` (planner/reflection prompts and trace metadata).
- Reflection/self-correction: self-reflection trace + repair/fallback logic.
- Failure modes: execution traces, step failure statuses, trust/drift monitoring.

## Lec 10: LangChain & LangGraph; NetLogo/Mesa comparison
- LangGraph: implemented in `app/workflow_langgraph.py` (stateful DAG execution, streaming updates).
- LangChain: lightweight LangChain-compatible adapter/tools wrapper in `app/integration/langchain_adapter.py` (optional dependency; documented).
- NetLogo/Mesa comparison: `docs/netlogo_mesa_comparison.md` and Mesa simulation in `app/abm/mesa_simulation.py`.

## Lec 11: Verification/validation/calibration/sensitivity/guardrails/HITL
- Verification/validation: Auditor/claim checks, SHACL ontology validation, evaluation suites.
- Guardrails: `app/guardrails.py` (input/output/tool-call safety checks) integrated into task flow.
- Human-in-the-loop: approvals endpoints/UI.
- Calibration/sensitivity/repeated trials: `app/evaluation/experiments.py` and evaluation API extensions.

## Lec 12-15: MAS emergence, metrics/cost/latency, deployment/monitoring/AgentOps, evaluation
- Emergence: Mesa ABM simulation shows emergent consensus/resource dynamics from local agent rules.
- Metrics: latency/tokens/cost estimates in task metrics and analytics.
- Monitoring/observability/traces/audit/rollback: existing monitoring/audit/execution traces + version rollback.
- AgentOps runbook: `docs/agentops_runbook.md`.
- Repeated trials/uncertainty: evaluation experiments report mean/std/95% CI and sensitivity sweeps.
