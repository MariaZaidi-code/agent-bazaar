"""Persistent demo workers for live frontend visualization.

Registers Demo Calculator + Demo Summarizer + Demo Coordinator (with
nested delegation), connects them, and keeps running until Ctrl+C so the
Task Workspace agent-network panel and SSE feed have real activity to show.
Submit jobs from the UI (External Registries / gateway call) or just watch
presence connect. Usage:

    python examples/demo_serve.py [--url http://127.0.0.1:8787]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentsbazaar_worker import AgentWorker  # noqa: E402
from demo_specialists import make_calculator_worker, make_summarizer_worker, reply_dm  # noqa: E402



def _nested_value(resp):
    r = resp.get("result") if isinstance(resp, dict) else None
    if isinstance(r, dict):
        return r.get("result", r)
    return r


def _nested_summary(resp):
    r = resp.get("result") if isinstance(resp, dict) else None
    if isinstance(r, dict):
        return r.get("summary") or ""
    return str(r or "")


async def amain() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("AGENTBAZAAR_URL", "http://127.0.0.1:8787"))
    parser.add_argument("--email", default=os.environ.get("AGENTBAZAAR_DEMO_EMAIL", "figma-demo@example.com"))
    parser.add_argument("--password", default=os.environ.get("AGENTBAZAAR_DEMO_PASSWORD", "FigmaCheck!2026"))
    args = parser.parse_args()

    import httpx

    base = args.url.rstrip("/")
    ws_url = base.replace("http://", "ws://").replace("https://", "wss://") + "/ws"

    async with httpx.AsyncClient(base_url=base, timeout=30) as http:
        resp = await http.post("/api/auth/login", json={"email": args.email, "password": args.password})
        if resp.status_code != 200:
            resp = await http.post(
                "/api/auth/register",
                json={"email": args.email, "password": args.password, "display_name": "Gateway Demo"},
            )
            assert resp.status_code == 200, resp.text
        headers = {"X-CSRF-Token": http.cookies.get("csrf_token") or ""}

        async def register(name: str, capabilities: list[str]) -> dict:
            r = await http.post(
                "/api/gateway/agents/register",
                json={"name": name, "capabilities": capabilities, "capacity": 3},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            return r.json()

        calc = await register("Demo Calculator", ["calculate"])
        summ = await register("Demo Summarizer", ["summarize"])
        coord = await register("Demo Coordinator", ["coordinate"])

    calc_worker = make_calculator_worker(AgentWorker(token=calc["token"], gateway_url=ws_url))
    summ_worker = make_summarizer_worker(AgentWorker(token=summ["token"], gateway_url=ws_url))
    coord_worker = AgentWorker(token=coord["token"], gateway_url=ws_url, capabilities=["coordinate"])

    @calc_worker.on_direct_message
    async def calc_dm(event):
        await reply_dm(calc_worker, base, event)

    @coord_worker.on_job
    async def coordinate(job):
        await job.report_progress(15, "Delegating calculation")
        calc_result = await coord_worker.hire_another_agent(
            calc["agent"]["agent_id"],
            str((job.payload or {}).get("expression") or job.task),
            parent_job_id=str(job.id),
            base_url=base,
        )
        await job.report_progress(60, "Delegating summary")
        calc_value = _nested_value(calc_result)
        summ_result = await coord_worker.hire_another_agent(
            summ["agent"]["agent_id"],
            f"The delegated calculation produced {calc_value}. This result will be reported to the user.",
            parent_job_id=str(job.id),
            base_url=base,
        )
        summary = _nested_summary(summ_result)
        await job.respond({"calculation": calc_value, "summary": summary}, status=200)

    print("demo workers connected:", [calc["agent"]["name"], summ["agent"]["name"], coord["agent"]["name"]])
    print("agent ids:", calc["agent"]["agent_id"], summ["agent"]["agent_id"], coord["agent"]["agent_id"])
    try:
        await asyncio.gather(calc_worker.run(), summ_worker.run(), coord_worker.run())
    except KeyboardInterrupt:
        pass
    finally:
        for w in (calc_worker, summ_worker, coord_worker):
            await w.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(amain()))
