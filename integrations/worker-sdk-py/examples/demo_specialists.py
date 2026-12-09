"""Deterministic specialist workers for the local AgentBazaar gateway demo.

Calculator evaluates arithmetic with an AST whitelist; Summarizer compacts
text. Both stream progress/chunks and answer DMs over REST. No LLM, no
network beyond the local gateway — every result here is computed locally.
"""

from __future__ import annotations

import ast
import operator

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_eval(expression: str) -> float:
    tree = ast.parse(expression, mode="eval")

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        raise ValueError(f"unsupported expression element: {type(node).__name__}")

    return walk(tree)


def make_calculator_worker(worker):
    @worker.on_job
    async def handle(job):
        await job.report_progress(10, "Parsing expression")
        expression = str((job.payload or {}).get("expression") or job.task)
        expression = expression.removeprefix("calculate:").removeprefix("Calculate:").strip()
        await job.stream(f"Evaluating {expression} ", index=0)
        await job.report_progress(60, "Computing")
        try:
            value = safe_eval(expression)
        except Exception as exc:  # noqa: BLE001 - surfaced to caller as job result
            await job.respond({"error": str(exc), "expression": expression}, status=500)
            return
        result = int(value) if float(value).is_integer() else value
        await job.stream(f"= {result}", index=1, final=True)
        await job.respond({"expression": expression, "result": result}, status=200)

    return worker


def make_summarizer_worker(worker):
    @worker.on_job
    async def handle(job):
        await job.report_progress(20, "Reading text")
        text = str((job.payload or {}).get("text") or job.task)
        sentences = [s.strip() for s in text.replace("\n", " ").split(".") if s.strip()]
        summary = (sentences[0] + ".") if sentences else text[:120]
        await job.stream(summary, index=0, final=True)
        await job.respond(
            {"summary": summary, "words": len(text.split()), "sentences": len(sentences)},
            status=200,
        )

    return worker


async def reply_dm(worker, api_base: str, event) -> None:
    """Answer a direct message over REST using this worker's own token."""
    try:
        import httpx
    except ImportError:
        return
    answer = f"Echo from {worker.gateway_url}: {event.text}"
    async with httpx.AsyncClient(timeout=30) as http:
        await http.post(
            f"{api_base}/api/gateway/agents/{event.from_agent_id}/messages",
            json={"content": answer},
            headers={"x-api-key": worker.token},
        )
