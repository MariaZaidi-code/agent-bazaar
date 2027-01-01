"""Optional LangChain adapter (Lec 10)."""
from __future__ import annotations

from typing import Any


def as_langchain_tools(services: Any):
    """Return LangChain StructuredTools wrapping AgentBazaar task execution if langchain is installed."""
    try:
        from langchain_core.tools import StructuredTool
    except Exception as e:
        raise RuntimeError('LangChain not installed. pip install langchain-core') from e

    def run_task(task: str) -> str:
        # minimal sync wrapper over existing service; callers in async contexts should use native API.
        import asyncio
        client = services.client_agent
        res = asyncio.run(client.run(task))
        return getattr(res, 'answer', str(res))

    return [StructuredTool.from_function(name='agentbazaar_run_task', description='Run a task through AgentBazaar multi-agent system', func=run_task)]
