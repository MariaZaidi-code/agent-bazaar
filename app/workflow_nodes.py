"""Typed workflow node execution — one executor shared by the synchronous
``POST /api/workflows/{id}/runs`` loop and the durable checkpointed engine
(``app.workflow_durable``).  This module does not create a second workflow
engine: ordering, validation, versioning, persistence, approval checkpoints,
audit and authorization stay where they were.  What is added is per-node
execution by type.

Node types (MUSE §7): ``input``, ``agent``, ``tool``, ``api``, ``knowledge``,
``condition``, ``merge``, ``auditor``, ``parallel``, ``output``.

Every node returns a step record that carries what the node actually received
(``input``), what it produced (``output``) and any ``error`` — so a run can be
inspected node by node.  Nothing here fabricates a result: a missing provider,
an empty retrieval, an unresolved reference or a failed audit check are
recorded exactly as they happened.

Reference syntax for parameter/query/source bindings:

* ``$input``            → the workflow's run input (task text)
* ``$<node_id>.answer`` → a previous node's answer
* ``$<node_id>.data.x`` → a nested field of a previous node's output
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import UTC, datetime
from typing import Any

NODE_TYPES = (
    "input",
    "agent",
    "tool",
    "api",
    "knowledge",
    "condition",
    "merge",
    "auditor",
    "parallel",
    "output",
)
CONDITION_OPERATORS = ("contains", "not_contains", "equals", "not_equals", "not_empty", "empty")
# Auditor tool-verification outcomes that count as a passing check.
_AUDITOR_PASS = {"verified", "supported"}


def _iso() -> str:
    return datetime.now(UTC).isoformat()


_REFERENCE_RE = re.compile(r"\$(input|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)")


def _resolve_one(ref: str, task: str, outputs: dict[str, Any]) -> Any:
    if ref == "input":
        return task
    path = [part for part in ref.split(".") if part]
    if not path or path[0] not in outputs:
        raise ValueError(
            f"reference ${ref} is unavailable — step {path[0] if path else ref!r} has not produced an output yet"
        )
    current: Any = outputs[path[0]]
    for key in path[1:]:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            raise ValueError(f"reference ${ref} is unavailable — {key!r} not found in the output of step {path[0]}")
    return current


def resolve_reference(value: Any, task: str, outputs: dict[str, Any]) -> Any:
    """Resolve ``$input`` / ``$<node_id>.<path>`` references; pass literals through.

    A whole-string reference returns the typed output (e.g. ``$input`` in a
    condition source); references embedded in a longer string (the documented
    studio pattern, e.g. ``"Analyze: $n2.answer"``) are substituted in place.
    Unknown references raise instead of leaking literal ``$node`` text into a
    downstream prompt.
    """
    if not (isinstance(value, str) and "$" in value):
        return value
    whole = _REFERENCE_RE.fullmatch(value)
    if whole:
        return _resolve_one(whole.group(1), task, outputs)

    def _replace(match: re.Match[str]) -> str:
        resolved = _resolve_one(match.group(1), task, outputs)
        return resolved if isinstance(resolved, str) else json.dumps(resolved, ensure_ascii=False, default=str)

    return _REFERENCE_RE.sub(_replace, value)


def _compact(value: Any, limit: int = 1500) -> str:
    try:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def _invoke_tool(state: Any, tool_id: str, params: dict[str, Any], correlation_id: str) -> dict[str, Any]:
    """Execute one tool through its provider path (cache/offline/live/fallback)."""
    provider = state.providers.by_tool(tool_id)
    if provider is None:
        return {"tool_id": tool_id, "status": "failed", "error": f"Tool {tool_id} has no executable provider attached."}
    try:
        response = await provider.call(params, correlation_id=correlation_id)
    except Exception as exc:  # provider raised — record honestly, never mask
        return {"tool_id": tool_id, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    return {
        "tool_id": tool_id,
        "status": response.status,
        "source": response.source,
        "cached": response.cached,
        "latency_ms": response.latency_ms,
        "warning": response.warning or "",
        "error": response.error or "",
        "schema_valid": response.schema_valid,
        "data": response.data,
    }


def _node_label(state: Any, node: dict[str, Any], node_type: str, config: dict[str, Any], workspace_id: str) -> str:
    """Human label for a step (shown as ``agent`` in run records, for all types)."""
    if node_type == "agent":
        installed = state.platform.installation(str(node.get("installation_id", "")), workspace_id)
        if installed:
            return str(installed.get("name") or node.get("installation_id") or node.get("id"))
        return str(node.get("installation_id") or node.get("id") or "agent")
    if node_type in ("tool", "api"):
        tool_id = str(config.get("tool_id") or "")
        spec = state.graph.get(tool_id) if tool_id else None
        return str(spec.name) if spec is not None else (tool_id or "tool step")
    if node_type == "knowledge":
        collection_id = str(config.get("collection_id") or "")
        if collection_id:
            return f"knowledge:{collection_id}"
        return "knowledge lookup"
    if node_type == "condition":
        return f"if {config.get('operator') or 'not_empty'}"
    if node_type == "merge":
        return "merge inputs"
    if node_type == "auditor":
        return "verify outputs"
    if node_type == "parallel":
        return f"{len(config.get('operations') or [])} operation(s) in parallel"
    if node_type == "input":
        return "workflow input"
    if node_type == "output":
        return "final output"
    return node_type


def _finish(
    node: dict[str, Any],
    *,
    node_type: str,
    label: str,
    status: str,
    input_data: dict[str, Any],
    output_data: dict[str, Any],
    answer: str,
    error: str,
    started_at: str,
    t0: float,
    attempts: int = 1,
    max_attempts: int = 1,
    retries: int = 0,
    task_id: str = "",
    tokens: int = 0,
) -> dict[str, Any]:
    return {
        "step_id": str(node.get("id", "")),
        "type": node_type,
        "agent": label,
        "task_id": task_id,
        "status": status,
        "answer": answer,
        "error": error,
        "input": input_data,
        "output": output_data,
        "started_at": started_at,
        "finished_at": _iso(),
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "attempts": attempts,
        "max_attempts": max_attempts,
        "retries": retries,
        "tokens": int(tokens or 0),
    }


async def _run_input(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    return {
        "status": "completed",
        "answer": task,
        "error": "",
        "input": {"workflow_input": task},
        "output": {"node_type": "input", "input": task, "answer": task},
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


async def _run_agent(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    *, workspace_id: str, user_id: str, retries: int, **_: Any,
) -> dict[str, Any]:
    installed = state.platform.installation(str(node.get("installation_id", "")), workspace_id)
    if installed is None or not installed.get("enabled"):
        return {
            "status": "failed",
            "answer": "",
            "error": "Installed agent no longer available.",
            "input": {"task": task, "dependencies": {dep: outputs.get(dep, {}) for dep in deps}},
            "output": {"node_type": "agent", "error": "Installed agent no longer available."},
            "attempts": 0,
            "max_attempts": 1 + retries,
            "task_id": "",
        }
    configured_task = str(config.get("task") or "").strip()
    try:
        agent_task = (
            str(resolve_reference(configured_task, task, outputs))
            if configured_task
            else task
        )
    except ValueError as exc:
        return {
            "status": "failed",
            "answer": "",
            "error": str(exc),
            "input": {"task": task, "configured_task": configured_task},
            "output": {"node_type": "agent", "error": str(exc)},
            "attempts": 0,
            "max_attempts": 1 + retries,
            "task_id": "",
        }
    document_ids = [str(item) for item in (config.get("document_ids") or [])][:20]
    for document_id in document_ids:
        if not state.providers.document_store.can_access(
            document_id, str(user_id), workspace_id, True
        ):
            return {
                "status": "failed",
                "answer": "",
                "error": f"Selected knowledge source {document_id} is not accessible in this workspace.",
                "input": {"task": task, "document_ids": document_ids},
                "output": {"node_type": "agent", "error": "Selected knowledge source is not accessible."},
                "attempts": 0,
                "max_attempts": 1 + retries,
                "task_id": "",
            }
    # The configured task (or workflow input) is the execution intent. Agent
    # purpose and upstream outputs stay in the audit record, but are not
    # concatenated into the task: planner intent must reflect what this step
    # was asked to do, not words borrowed from a neighbouring agent's answer.
    # Steps that need an upstream value reference it explicitly with
    # ``$node.field`` in ``config.task`` and it is resolved above.
    prompt = agent_task
    max_attempts = 1 + retries
    attempts = 0
    result = None
    from app.core.events import reset_current_workspace, set_current_workspace

    workspace_token = set_current_workspace(workspace_id)
    try:
        while attempts < max_attempts:
            attempts += 1
            run_kwargs: dict[str, Any] = {"allowed_tool_ids": installed["capabilities"]}
            if document_ids:
                run_kwargs["document_ids"] = document_ids
            result = await state.client.run(prompt, **run_kwargs)
            if result.status.value == "completed":
                break
    finally:
        reset_current_workspace(workspace_token)
    status = result.status.value if result is not None else "failed"
    error = (result.error if result is not None else None) or ""
    answer = result.answer if result is not None else ""
    task_id = result.task_id if result is not None else ""
    if result is not None:
        state.traces.set_owner(result.task_id, user_id, workspace_id)
    return {
        "status": status,
        "answer": answer,
        "error": error,
        "input": {"task": agent_task, "prompt_dependencies": {dep: _compact(outputs.get(dep, {}), 800) for dep in deps}},
        "output": {"node_type": "agent", "answer": answer, "task_id": task_id},
        "attempts": attempts,
        "max_attempts": max_attempts,
        "task_id": task_id,
        "tokens": int(getattr(getattr(result, "metrics", None), "tokens", 0) or 0) if result is not None else 0,
    }


async def _run_tool(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    *, retries: int, node_type: str, **_: Any,
) -> dict[str, Any]:
    tool_id = str(config.get("tool_id") or "").strip()
    if not tool_id:
        return {
            "status": "failed", "answer": "", "error": "No tool selected for this step.",
            "input": {"tool_id": "", "params": {}},
            "output": {"node_type": node_type, "error": "No tool selected for this step."},
            "attempts": 0, "max_attempts": 1 + retries, "task_id": "",
        }
    raw_params = config.get("params") if isinstance(config.get("params"), dict) else {}
    try:
        params = {str(key): resolve_reference(value, task, outputs) for key, value in raw_params.items()}
    except ValueError as exc:
        return {
            "status": "failed", "answer": "", "error": str(exc),
            "input": {"tool_id": tool_id, "params": raw_params},
            "output": {"node_type": node_type, "error": str(exc)},
            "attempts": 0, "max_attempts": 1 + retries, "task_id": "",
        }
    max_attempts = 1 + retries
    attempts = 0
    last: dict[str, Any] = {}
    while attempts < max_attempts:
        attempts += 1
        last = await _invoke_tool(state, tool_id, params, f"workflow:{node.get('id', '')}:{attempts}")
        if last.get("status") == "success":
            break
    ok = last.get("status") == "success"
    answer = _compact(last.get("data")) if ok else str(last.get("error") or "Tool call failed.")
    return {
        "status": "completed" if ok else "failed",
        "answer": answer,
        "error": "" if ok else str(last.get("error") or f"Tool {tool_id} failed."),
        "input": {"tool_id": tool_id, "params": params},
        "output": {
            "node_type": node_type,
            "tool_id": tool_id,
            "provider_status": last.get("status"),
            "source": last.get("source"),
            "cached": last.get("cached"),
            "latency_ms": last.get("latency_ms"),
            "warning": last.get("warning", ""),
            "data": last.get("data"),
            "answer": answer,
        },
        "attempts": attempts,
        "max_attempts": max_attempts,
        "task_id": "",
    }


async def _run_parallel(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    *, retries: int, **_: Any,
) -> dict[str, Any]:
    operations = config.get("operations") if isinstance(config.get("operations"), list) else []
    shared_params = config.get("params") if isinstance(config.get("params"), dict) else {}
    prepared: list[tuple[str, dict[str, Any]]] = []
    for op in operations:
        if not isinstance(op, dict) or not str(op.get("tool_id") or "").strip():
            return {
                "status": "failed", "answer": "", "error": "A parallel operation has no tool selected.",
                "input": {"operations": operations},
                "output": {"node_type": "parallel", "error": "Operation without a tool."},
                "attempts": 0, "max_attempts": 1 + retries, "task_id": "",
            }
        op_params = op.get("params") if isinstance(op.get("params"), dict) else shared_params
        try:
            resolved = {str(k): resolve_reference(v, task, outputs) for k, v in op_params.items()}
        except ValueError as exc:
            return {
                "status": "failed", "answer": "", "error": str(exc),
                "input": {"operations": operations},
                "output": {"node_type": "parallel", "error": str(exc)},
                "attempts": 0, "max_attempts": 1 + retries, "task_id": "",
            }
        prepared.append((str(op["tool_id"]), resolved))
    if not prepared:
        return {
            "status": "failed", "answer": "", "error": "No operations configured for this parallel step.",
            "input": {"operations": []},
            "output": {"node_type": "parallel", "error": "No operations configured."},
            "attempts": 0, "max_attempts": 1 + retries, "task_id": "",
        }
    max_attempts = 1 + retries
    attempts = 0
    results: list[dict[str, Any]] = []
    while attempts < max_attempts:
        attempts += 1
        results = list(
            await asyncio.gather(
                *[
                    _invoke_tool(state, tool_id, params, f"workflow:{node.get('id', '')}:p{attempts}:{tool_id}")
                    for tool_id, params in prepared
                ]
            )
        )
        if all(item.get("status") == "success" for item in results):
            break
    failed_ops = [str(item.get("tool_id")) for item in results if item.get("status") != "success"]
    ok = not failed_ops
    answer = _compact([{"tool_id": item.get("tool_id"), "data": item.get("data")} for item in results]) if ok else ""
    return {
        "status": "completed" if ok else "failed",
        "answer": answer,
        "error": "" if ok else "Failed operation(s): " + ", ".join(failed_ops),
        "input": {"operations": [{"tool_id": t, "params": p} for t, p in prepared], "executed_concurrently": True},
        "output": {"node_type": "parallel", "count": len(results), "results": results, "answer": answer},
        "attempts": attempts,
        "max_attempts": max_attempts,
        "task_id": "",
    }


async def _run_knowledge(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    *, workspace_id: str, user_id: str, **_: Any,
) -> dict[str, Any]:
    query_raw = str(config.get("query") or "").strip()
    try:
        query = str(resolve_reference(query_raw, task, outputs) if query_raw else task).strip()
    except ValueError as exc:
        return {
            "status": "failed", "answer": "", "error": str(exc),
            "input": {"query": query_raw},
            "output": {"node_type": "knowledge", "error": str(exc)},
            "attempts": 1, "max_attempts": 1, "task_id": "",
        }
    if not query:
        query = task
    try:
        top_k = int(config.get("top_k") or 5)
    except (TypeError, ValueError):
        top_k = 5
    top_k = max(1, min(20, top_k))
    store = state.providers.document_store
    collection_id = str(config.get("collection_id") or "").strip()
    if collection_id:
        collection = state.platform.collection(collection_id, user_id, workspace_id)
        if collection is None:
            return {
                "status": "failed", "answer": "", "error": f"Knowledge collection {collection_id} not found.",
                "input": {"query": query, "collection_id": collection_id},
                "output": {"node_type": "knowledge", "error": "Collection not found."},
                "attempts": 1, "max_attempts": 1, "task_id": "",
            }
        doc_ids = [str(item) for item in (collection.get("document_ids") or [])]
        results = store.search_documents(query, top_k, document_ids=doc_ids) if doc_ids else []
    else:
        accessible = [str(item["document_id"]) for item in store.list_accessible(user_id, workspace_id, True)]
        results = store.search_documents(query, top_k, document_ids=accessible) if accessible else []
    passages = [
        {
            "document_id": item.get("document_id"),
            "name": item.get("name"),
            "chunk_index": item.get("chunk_index"),
            "score": item.get("score"),
            "snippet": item.get("snippet"),
        }
        for item in results
    ]
    answer = (
        "\n\n".join(f"[{p['name']} #{p['chunk_index']}] {p['snippet']}" for p in passages)
        if passages
        else "No passages matched the query."
    )
    return {
        "status": "completed",
        "answer": answer,
        "error": "",
        "input": {"query": query, "collection_id": collection_id, "top_k": top_k},
        "output": {"node_type": "knowledge", "query": query, "count": len(passages), "results": passages, "answer": answer},
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


async def _run_condition(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    operator = str(config.get("operator") or "not_empty")
    if operator not in CONDITION_OPERATORS:
        return {
            "status": "failed", "answer": "", "error": f"Unknown condition operator {operator!r}.",
            "input": {"operator": operator},
            "output": {"node_type": "condition", "error": "Unknown operator."},
            "attempts": 1, "max_attempts": 1, "task_id": "",
        }
    source = str(config.get("source") or "").strip() or (f"${deps[0]}.answer" if deps else "$input")
    try:
        actual = resolve_reference(source, task, outputs)
    except ValueError as exc:
        return {
            "status": "failed", "answer": "", "error": str(exc),
            "input": {"source": source, "operator": operator},
            "output": {"node_type": "condition", "error": str(exc)},
            "attempts": 1, "max_attempts": 1, "task_id": "",
        }
    actual_str = actual if isinstance(actual, str) else json.dumps(actual, ensure_ascii=False, default=str)
    try:
        expected = resolve_reference(config.get("value"), task, outputs)
    except ValueError as exc:
        return {
            "status": "failed", "answer": "", "error": str(exc),
            "input": {"source": source, "operator": operator},
            "output": {"node_type": "condition", "error": str(exc)},
            "attempts": 1, "max_attempts": 1, "task_id": "",
        }
    expect_str = "" if expected is None else (expected if isinstance(expected, str) else str(expected))
    text = actual_str.strip()
    if operator == "contains":
        matched = expect_str in actual_str
    elif operator == "not_contains":
        matched = expect_str not in actual_str
    elif operator == "equals":
        matched = text == expect_str.strip()
    elif operator == "not_equals":
        matched = text != expect_str.strip()
    elif operator == "not_empty":
        matched = bool(text)
    else:  # empty
        matched = not text
    answer = (
        f"Condition '{operator} {expect_str}' {'matched' if matched else 'did not match'} "
        f"(value: {_compact(actual_str, 160)})"
    )
    return {
        "status": "completed",
        "answer": answer,
        "error": "",
        "input": {"source": source, "operator": operator, "value": expect_str, "actual": _compact(actual_str, 600)},
        "output": {
            "node_type": "condition",
            "matched": matched,
            "operator": operator,
            "expect": expect_str,
            "actual": _compact(actual_str, 600),
            "source": source,
            "answer": answer,
        },
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


async def _run_merge(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    merged = {dep: outputs.get(dep, {}) for dep in deps}
    answers = [str((outputs.get(dep) or {}).get("answer", "")) for dep in deps]
    if config.get("synthesize"):
        return _synthesize(state, node, task, outputs, deps, config, merged)
    answer = " | ".join(item for item in answers if item) or "No upstream answers to merge."
    return {
        "status": "completed",
        "answer": answer,
        "error": "",
        "input": {"depends_on": list(deps)},
        "output": {"node_type": "merge", "count": len(merged), "merged": merged, "answer": answer},
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


def _synthesis_llm(state: Any) -> Any | None:
    return getattr(getattr(getattr(state, "client", None), "planner", None), "llm", None)


def _document_names(state: Any, document_ids: list[str]) -> list[str]:
    names: list[str] = []
    store = getattr(getattr(state, "providers", None), "document_store", None)
    if store is None:
        return names
    for document_id in document_ids:
        document = store.get(document_id) if hasattr(store, "get") else None
        name = str((document or {}).get("name") or "")
        if name:
            names.append(name)
    return names


def _synthesize(
    state: Any,
    node: dict[str, Any],
    task: str,
    outputs: dict[str, Any],
    deps: list[str],
    config: dict[str, Any],
    merged: dict[str, Any],
) -> dict[str, Any]:
    """Final-answer synthesis over the upstream specialist outputs.

    ``config.roles`` maps a dependency node id to ``document`` / ``database`` /
    ``external`` so the composer can place each finding in the right section.
    Nothing is invented: see ``app.agents.synthesis``.
    """
    from app.agents.synthesis import build_synthesis

    roles = config.get("roles") if isinstance(config.get("roles"), dict) else {}
    labels = config.get("labels") if isinstance(config.get("labels"), dict) else {}
    document_ids = [str(item) for item in (config.get("document_ids") or [])]
    document_names = _document_names(state, document_ids)
    contributions: list[dict[str, Any]] = []
    for dep in deps:
        output = outputs.get(dep) or {}
        node_type = str(output.get("node_type") or "")
        role = str(roles.get(dep) or ("document" if node_type == "knowledge" else "other"))
        answer = str(output.get("answer") or "")
        data = output.get("data")
        if role == "document" and document_names:
            data = {**(data if isinstance(data, dict) else {}), "document_names": document_names}
        if not answer and role == "document" and document_names:
            answer = ""
        contributions.append(
            {
                "node_id": dep,
                "role": role,
                "label": str(labels.get(dep) or ""),
                "agent": str((merged.get(dep) or {}).get("node_type") or dep),
                "answer": answer,
                "status": "completed" if answer or data else "failed",
                "data": data,
                "error": "" if answer or data else "No output from this specialist.",
            }
        )
    missing = [f"Upstream step {dep} is not part of this merge." for dep in config.get("expected_deps") or [] if dep not in deps]
    synthesis = build_synthesis(task, contributions, llm=_synthesis_llm(state), missing=missing)
    return {
        "status": "completed" if any(item["answer"] for item in contributions) else "failed",
        "answer": str(synthesis["answer"]),
        "error": "" if any(item["answer"] for item in contributions) else "No specialist output to synthesize.",
        "input": {"depends_on": list(deps), "roles": roles, "synthesize": True},
        "output": {
            "node_type": "merge",
            "synthesized": True,
            "mode": synthesis["mode"],
            "count": len(merged),
            "sections": synthesis["sections"],
            "sources": synthesis["sources"],
            "limitations": synthesis["limitations"],
            "contributions": contributions,
            "merged": merged,
            "answer": str(synthesis["answer"]),
        },
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


async def _run_auditor(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    passed = True
    answers = {dep: str((outputs.get(dep) or {}).get("answer", "")) for dep in deps}
    if config.get("require_nonempty", True):
        for dep, text in answers.items():
            ok = bool(text.strip())
            checks.append({"check": "non_empty", "target": dep, "passed": ok})
            passed = passed and ok
    must_contain = str(config.get("must_contain") or "").strip()
    if must_contain:
        for dep, text in answers.items():
            ok = must_contain in text
            checks.append({"check": "must_contain", "target": dep, "expect": must_contain, "passed": ok})
            passed = passed and ok
    must_not_contain = str(config.get("must_not_contain") or "").strip()
    if must_not_contain:
        for dep, text in answers.items():
            ok = must_not_contain not in text
            checks.append({"check": "must_not_contain", "target": dep, "forbid": must_not_contain, "passed": ok})
            passed = passed and ok
    verification: dict[str, Any] | None = None
    tool_id = str(config.get("tool_id") or "").strip()
    if tool_id:
        try:
            verification = await asyncio.to_thread(state.auditor.verify_tool, tool_id)
        except Exception as exc:
            checks.append({"check": "auditor_verify", "target": tool_id, "passed": False, "detail": str(exc)})
            passed = False
        else:
            overall = str(verification.get("app_overall") or "")
            ok = overall in _AUDITOR_PASS
            checks.append({"check": "auditor_verify", "target": tool_id, "overall": overall, "passed": ok})
            passed = passed and ok
    failed_checks = [item for item in checks if not item.get("passed")]
    answer = (
        f"All {len(checks)} check(s) passed."
        if passed and checks
        else f"{len(failed_checks)} of {len(checks)} check(s) failed: "
        + "; ".join(f"{c['check']}@{c.get('target', '?')}" for c in failed_checks)
    )
    return {
        "status": "completed" if passed else "failed",
        "answer": answer,
        "error": "" if passed else answer,
        "input": {
            "depends_on": list(deps),
            "require_nonempty": bool(config.get("require_nonempty", True)),
            "must_contain": must_contain,
            "must_not_contain": must_not_contain,
            "tool_id": tool_id,
        },
        "output": {
            "node_type": "auditor",
            "passed": passed,
            "checks": checks,
            "verification": verification,
            "answer": answer,
        },
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


async def _run_output(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], deps: list[str], config: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    sources = {
        dep: {"answer": str((outputs.get(dep) or {}).get("answer", "")), "node_type": (outputs.get(dep) or {}).get("node_type")}
        for dep in deps
    }
    answers = [item["answer"] for item in sources.values() if item["answer"]]
    final = "\n\n".join(answers) if answers else task
    return {
        "status": "completed",
        "answer": final,
        "error": "",
        "input": {"depends_on": list(deps), "workflow_input": task},
        "output": {"node_type": "output", "final": final, "sources": sources},
        "attempts": 1,
        "max_attempts": 1,
        "task_id": "",
    }


_RUNNERS = {
    "input": _run_input,
    "agent": _run_agent,
    "tool": _run_tool,
    "api": _run_tool,
    "knowledge": _run_knowledge,
    "condition": _run_condition,
    "merge": _run_merge,
    "auditor": _run_auditor,
    "parallel": _run_parallel,
    "output": _run_output,
}


async def execute_node(
    state: Any,
    node: dict[str, Any],
    task: str,
    outputs: dict[str, Any],
    *,
    workspace_id: str,
    user_id: str,
) -> dict[str, Any]:
    """Execute one workflow node and return its step record (never raises)."""
    node_type = str(node.get("type") or "agent")
    deps = [str(dep) for dep in (node.get("depends_on") or [])]
    config = node.get("config") if isinstance(node.get("config"), dict) else {}
    retries = max(0, min(3, int(node.get("retries", 0) or 0)))
    started_at = _iso()
    t0 = time.perf_counter()

    # A condition node that did not match — or any step already skipped —
    # closes every node downstream of it.
    closed = [
        dep
        for dep in deps
        if isinstance(outputs.get(dep), dict)
        and (
            (outputs[dep].get("node_type") == "condition" and outputs[dep].get("matched") is False)
            or outputs[dep].get("skipped") is True
        )
    ]
    if closed:
        reason = f"Upstream step {closed[0]} did not produce a result."
        return _finish(
            node,
            node_type=node_type,
            label=_node_label(state, node, node_type, config, workspace_id),
            status="skipped",
            input_data={"depends_on": list(deps), "closed_by": closed},
            output_data={
                "node_type": node_type,
                "skipped": True,
                "closed_by": closed,
                "reason": reason,
            },
            answer=f"Skipped — {reason}",
            error="",
            started_at=started_at,
            t0=t0,
            attempts=0,
            max_attempts=1 + retries,
            retries=retries,
        )

    runner = _RUNNERS.get(node_type)
    if runner is None:
        return _finish(
            node,
            node_type=node_type,
            label=_node_label(state, node, node_type, config, workspace_id),
            status="failed",
            input_data={"depends_on": list(deps)},
            output_data={"node_type": node_type, "error": f"Unknown node type {node_type!r}."},
            answer="",
            error=f"Unknown node type {node_type!r}.",
            started_at=started_at,
            t0=t0,
            attempts=0,
            max_attempts=1,
            retries=retries,
        )

    try:
        outcome = await runner(
            state,
            node,
            task,
            outputs,
            deps,
            config,
            workspace_id=workspace_id,
            user_id=user_id,
            retries=retries,
            node_type=node_type,
        )
    except Exception as exc:  # a node must never crash the whole run silently
        outcome = {
            "status": "failed",
            "answer": "",
            "error": f"{type(exc).__name__}: {exc}",
            "input": {"depends_on": list(deps)},
            "output": {"node_type": node_type, "error": f"{type(exc).__name__}: {exc}"},
            "attempts": 0,
            "max_attempts": 1 + retries,
            "task_id": "",
        }

    return _finish(
        node,
        node_type=node_type,
        label=_node_label(state, node, node_type, config, workspace_id),
        status=str(outcome.get("status") or "failed"),
        input_data=outcome.get("input") if isinstance(outcome.get("input"), dict) else {},
        output_data=outcome.get("output") if isinstance(outcome.get("output"), dict) else {},
        answer=str(outcome.get("answer") or ""),
        error=str(outcome.get("error") or ""),
        started_at=started_at,
        t0=t0,
        attempts=int(outcome.get("attempts") or 0),
        max_attempts=int(outcome.get("max_attempts") or 1),
        retries=retries,
        task_id=str(outcome.get("task_id") or ""),
        tokens=int(outcome.get("tokens") or 0),
    )
