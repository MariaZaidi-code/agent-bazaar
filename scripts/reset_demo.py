#!/usr/bin/env python3
"""Reset the AgentBazaar SUPERVISOR DEMO environment back to a clean slate.

Deletes ONLY what ``scripts/init_demo.py`` created for the demo account:

* the demo team(s)
* the demo agent runs (task records, messages and traces)
* the installations of the six demo agents
* the six demo agents (archived, never another account's agent)
* the five demo documents
* the four demo workflows (runs cascade with them)
* ``data/demo/manifest.json``

The demo **account and workspace are kept** (never delete accounts), and no
other user's data is ever touched: every call is made while signed in as the
demo user, so the server's own owner/workspace scoping does the isolation.

Usage
-----
    python scripts/reset_demo.py                # reset, then re-run init_demo.py
    python scripts/reset_demo.py --no-init      # reset only
    python scripts/reset_demo.py --dry-run      # show what would be removed

Credentials come from the same place as ``init_demo.py`` (``AB_DEMO_EMAIL`` /
``AB_DEMO_PASSWORD`` or ``--email`` / ``--password``).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "demo" / "manifest.json"

sys.path.insert(0, str(ROOT / "scripts"))
from init_demo import (  # noqa: E402  (reuse the exact HTTP client init_demo uses)
    DEFAULT_BASE_URL,
    DEFAULT_EMAIL,
    DEFAULT_PASSWORD,
    Session,
    first_list,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reset the AgentBazaar demo environment.")
    parser.add_argument("--base-url", default=os.environ.get("AB_DEMO_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--email", default=os.environ.get("AB_DEMO_EMAIL", DEFAULT_EMAIL))
    parser.add_argument("--password", default=os.environ.get("AB_DEMO_PASSWORD", DEFAULT_PASSWORD))
    parser.add_argument("--manifest", default=str(MANIFEST_PATH))
    parser.add_argument("--no-init", action="store_true", help="Do not re-run init_demo.py afterwards.")
    parser.add_argument("--dry-run", action="store_true", help="List actions without calling DELETE.")
    return parser.parse_args(argv)


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a corrupt manifest is still removable
        return {}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest_path = Path(args.manifest)
    manifest = load_manifest(manifest_path)

    session = Session(args.base_url, timeout=300.0)

    # --- sign in as the demo user -------------------------------------
    try:
        auth = session.post("/api/auth/login", {"email": args.email, "password": args.password})
    except Exception as exc:  # noqa: BLE001
        print(f"Cannot sign in to {args.email} at {args.base_url}: {exc}")
        return 2
    if not auth.get("authenticated"):
        print(f"Sign-in failed for {args.email}")
        return 1
    user_id = str((auth.get("user") or {}).get("user_id") or (auth.get("user") or {}).get("id") or "")
    workspace_id = str((auth.get("workspace") or {}).get("workspace_id") or "")
    print(f"Signed in as {args.email} (user={user_id} workspace={workspace_id})")

    actions: list[tuple[str, str, str]] = []  # (kind, id, label)

    # --- teams ---------------------------------------------------------
    for team in first_list(session.get("/api/teams"), "teams"):
        team_id = str(team.get("team_id") or "")
        if team_id:
            actions.append(("team", team_id, str(team.get("name") or team_id)))

    # --- tasks (runs recorded in the manifest + anything still listed) --
    task_ids: list[str] = []
    for agent in manifest.get("agents") or []:
        if agent.get("test_task_id"):
            task_ids.append(str(agent["test_task_id"]))
    for wf in manifest.get("workflows") or []:
        for step in wf.get("steps") or []:
            if step.get("task_id"):
                task_ids.append(str(step["task_id"]))
    for entry in manifest.get("rag") or []:
        if entry.get("answer_task_id"):
            task_ids.append(str(entry["answer_task_id"]))
    if (manifest.get("a2a") or {}).get("task_id"):
        task_ids.append(str(manifest["a2a"]["task_id"]))
    for task_id in dict.fromkeys(task_ids):  # de-duplicate, keep order
        actions.append(("task", task_id, "demo run"))

    # --- installations + agents ----------------------------------------
    demo_agent_ids = {str(a.get("agent_id")) for a in manifest.get("agents") or [] if a.get("agent_id")}
    demo_names = {str(a.get("name")) for a in manifest.get("agents") or [] if a.get("name")}
    workspace_agents = [
        item
        for item in first_list(session.get("/api/agents"), "agents")
        if isinstance(item, dict)
        and str(item.get("workspace_id") or "") == workspace_id
        and str(item.get("owner_user_id") or "") == user_id
    ]
    if not demo_agent_ids:
        demo_agent_ids = {
            str(item["agent_id"]) for item in workspace_agents if str(item.get("name") or "") in demo_names
        }
    if not demo_names:
        demo_names = {str(item.get("name") or "") for item in workspace_agents}

    for inst in first_list(session.get("/api/installations"), "installations"):
        if not isinstance(inst, dict):
            continue
        if str(inst.get("agent_id")) in demo_agent_ids:
            actions.append(("installation", str(inst["installation_id"]), str(inst.get("name") or "")))
    for item in workspace_agents:
        if str(item.get("agent_id")) in demo_agent_ids:
            actions.append(("agent", str(item["agent_id"]), str(item.get("name") or "")))

    # --- documents ------------------------------------------------------
    for doc in first_list(session.get("/api/documents"), "documents"):
        if not isinstance(doc, dict):
            continue
        doc_id = str(doc.get("document_id") or "")
        name = str(doc.get("name") or "")
        manifest_docs = {str(d.get("document_id")) for d in manifest.get("documents") or []}
        manifest_names = {str(d.get("name") or d.get("key") or "") for d in manifest.get("documents") or []}
        if doc_id in manifest_docs or name in manifest_names:
            actions.append(("document", doc_id, name))

    # --- workflows -------------------------------------------------------
    manifest_workflows = {str(w.get("workflow_id")) for w in manifest.get("workflows") or [] if w.get("workflow_id")}
    manifest_wf_names = {str(w.get("name") or "") for w in manifest.get("workflows") or []}
    for wf in first_list(session.get("/api/workflows/graph"), "workflows", "graphs"):
        if not isinstance(wf, dict):
            continue
        wf_id = str(wf.get("workflow_id") or "")
        if wf_id in manifest_workflows or str(wf.get("name") or "") in manifest_wf_names:
            actions.append(("workflow", wf_id, str(wf.get("name") or wf_id)))

    # --- report ----------------------------------------------------------
    print(f"\n{len(actions)} object(s) selected for removal:")
    for kind, ident, label in actions:
        print(f"  {kind:14s} {ident:28s} {label}")

    if args.dry_run:
        print("\nDry run: nothing was deleted.")
        return 0

    # --- delete (order matters: dependents first) ------------------------
    order = {"team": 0, "task": 1, "installation": 2, "agent": 3, "document": 4, "workflow": 5}
    removed = 0
    skipped = 0
    for kind, ident, label in sorted(actions, key=lambda item: order.get(item[0], 9)):
        path = {
            "team": f"/api/teams/{ident}",
            "task": f"/api/tasks/{ident}",
            "installation": f"/api/installations/{ident}",
            "agent": f"/api/agents/{ident}",
            "document": f"/api/documents/{ident}",
            "workflow": f"/api/workflows/{ident}",
        }[kind]
        try:
            session.delete(path)
            removed += 1
            print(f"  [deleted] {kind:14s} {label}")
        except Exception as exc:  # noqa: BLE001 - already gone is fine
            skipped += 1
            print(f"  [skip]    {kind:14s} {label} — {exc}")

    # --- manifest --------------------------------------------------------
    if manifest_path.exists():
        manifest_path.unlink()
        print(f"  [deleted] manifest       {manifest_path}")

    print(f"\nReset complete: {removed} removed, {skipped} already gone.")
    print("The demo account and workspace were kept.")

    if args.no_init:
        return 0

    # --- re-seed ---------------------------------------------------------
    print("\nRe-running scripts/init_demo.py ...")
    from init_demo import main as init_main  # imported late: init writes the manifest

    return init_main(["--base-url", args.base_url, "--email", args.email, "--password", args.password])


if __name__ == "__main__":
    raise SystemExit(main())
