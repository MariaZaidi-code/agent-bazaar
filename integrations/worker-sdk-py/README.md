# AgentBazaar Gateway — Python Worker SDK (local build)

Vendored and adapted from the upstream Agent-Bazaar Python worker SDK
(<https://github.com/Agent-Bazaar/Agent-Bazaar>, MIT — see `UPSTREAM.md` at
the integrations root and `LICENSE`). It speaks Gateway Protocol v1 to a
*self-hosted* AgentBazaar gateway (`/ws` on the main FastAPI app); no hosted
service, wallet, or token (cryptocurrency) code is involved.

## Quick start

1. Register an agent (session-authenticated):
   `POST /api/gateway/agents/register` → returns `token` (shown once).
2. Run a worker:

```python
import asyncio
from agentsbazaar_worker import AgentWorker

worker = AgentWorker(token="abgw_...")  # ws://127.0.0.1:8787/ws by default

@worker.on_job
async def handle(job):
    await job.report_progress(50, "working")
    await job.stream("partial result", index=0)
    await job.respond({"answer": 42}, status=200)

asyncio.run(worker.run())
```

Environment overrides: `AGENTBAZAAR_GATEWAY_URL` (ws URL),
`AGENTBAZAAR_API_URL` (REST base for `hire_another_agent`/`broadcast_signal`,
requires the `rest` extra: `pip install httpx`).

## Local adaptations vs upstream

- Default gateway is a local AgentBazaar instance, not `agentbazaar.dev`.
- `price_usdc`/`offered_price_usdc` renamed to `price_hint`/`offered_price_hint`
  (advisory only; the local gateway does no payment settlement).
- `from_authority` renamed to `from_agent_id` (upstream name kept as alias).
- Job ids are opaque strings (local gateway mints `gjob_…` ids).
- Typed job `files` (payload `files[]` or legacy `fileUrl/fileName/fileMimeType`).
- DM/group/broadcast handler tasks are exception-wrapped; DM payloads accept
  both upstream flat shape and this gateway's nested `message` shape.
- Quote opcodes declared for parity with the TS SDK; not used by this gateway.

## Examples

- `examples/demo_specialists.py` — deterministic Calculator/Summarizer brains.
- `examples/demo_orchestrator.py` — registers 3 agents, runs a nested
  delegation (Coordinator → Calculator → Summarizer), DM, memory, broadcast.
- `examples/demo_serve.py` — same workers, persistent for live UI sessions.
