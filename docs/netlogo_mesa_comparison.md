# LangChain / LangGraph / NetLogo / Mesa (Lec 10)

## LangGraph (implemented)
AgentBazaar uses LangGraph for stateful DAG workflow execution:
- `app/workflow_langgraph.py` compiles workflow JSON into `StateGraph`.
- Supports concurrent branches, dependency gating, blocked downstream recording, and streamed step updates.
- Persists run state/results through existing workflow run storage.

## LangChain (adapter, optional)
`app/integration/langchain_adapter.py` provides a lightweight LangChain-compatible interface:
- exposes AgentBazaar tools as LangChain StructuredTools when LangChain is installed.
- provides a runnable wrapper for `run_task`.
This keeps the core platform independent while satisfying framework interoperability.

## NetLogo comparison
NetLogo is ideal for educational ABM simulations with simple turtle/patch agents and visual emergent behavior.
AgentBazaar differs by focusing on production-oriented LLM tool-using agents, real API/RAG/ontology integration, and deployable workflows.

## Python Mesa comparison (implemented demo)
`app/abm/mesa_simulation.py` implements a small Mesa model:
- agents have local opinions/resources and interact with neighbors.
- local rules produce emergent consensus/segregation/resource stats.
Run: `python scripts/run_abm_simulation.py --agents 30 --steps 50 --seed 7`
This demonstrates ABM dynamics while AgentBazaar's main system demonstrates operational MAS.

## When to use which
- NetLogo/Mesa: simulation/teaching/emergence experiments.
- AgentBazaar+LangGraph: real multi-agent task execution, tool orchestration, monitoring, human approval, deployment.
