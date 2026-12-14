#!/usr/bin/env python3
"""Initialize the AgentBazaar SUPERVISOR DEMO environment.

Creates (idempotently) everything the supervisor needs for a live walkthrough:

* one dedicated demo account + isolated demo workspace
* six specialist agents (created, published, installed, test-executed)
* five business documents generated from ``data/runtime/sample_sales.db`` so
  the documents, the SQL database and every answer agree on the same figures
* four real DAG workflows (saved, validated, executed, history persisted)
* five RAG questions answered through real TF-IDF retrieval + citations
* one real A2A coordinator run with persisted broker handoffs
* a manifest of the evidence (``data/demo/manifest.json``)

Nothing here fakes an execution: every run goes through the same HTTP API the
browser UI uses, against a running AgentBazaar server.

Usage
-----
    python scripts/init_demo.py                 # ensure everything exists
    python scripts/init_demo.py --rerun         # re-execute agents/workflows/RAG
    python scripts/init_demo.py --no-exec       # seed structure only, no runs
    python scripts/init_demo.py --base-url http://127.0.0.1:8011

Credentials are never committed: override them with ``AB_DEMO_EMAIL`` /
``AB_DEMO_PASSWORD`` or ``--email`` / ``--password``.  The documented default
password below is a *demo-only* password for a throwaway account — change it
before sharing the login with anyone.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
SALES_DB = ROOT / "data" / "runtime" / "sample_sales.db"
MANIFEST_PATH = ROOT / "data" / "demo" / "manifest.json"

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_EMAIL = "supervisor-demo@example.test"
# Demo-only password for a throwaway demo account (NOT a production secret).
# Override with AB_DEMO_PASSWORD or --password; see docs/DEMO_GUIDE.md.
DEFAULT_PASSWORD = "Supervisor-Demo-2026!"
DEFAULT_DISPLAY_NAME = "Supervisor Demo"
DEFAULT_WORKSPACE_NAME = "Demo Workspace"


# --------------------------------------------------------------------------- #
# HTTP session (cookies + CSRF handled exactly like the browser client)
# --------------------------------------------------------------------------- #
class ApiError(RuntimeError):
    def __init__(self, status: int, detail: Any, path: str) -> None:
        super().__init__(f"{path} -> HTTP {status}: {detail}")
        self.status = status
        self.detail = detail
        self.path = path


class Session:
    """Minimal cookie-aware JSON client with the app's CSRF convention."""

    def __init__(self, base_url: str, timeout: float = 600.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.cookies: dict[str, str] = {}

    # -- cookies -----------------------------------------------------------
    def _cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())

    @staticmethod
    def _absorb_cookies(response: Any) -> dict[str, str]:
        got: dict[str, str] = {}
        for header in (response.headers.get_all("Set-Cookie") or []):
            first = header.split(";", 1)[0]
            if "=" not in first:
                continue
            name, value = first.split("=", 1)
            name, value = name.strip(), value.strip()
            if not value or "Max-Age=0" in header:
                got[name] = ""  # deletion marker
            else:
                got[name] = value
        return got

    # -- request -----------------------------------------------------------
    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        raw: bytes | None = None,
        content_type: str | None = None,
        ok_only: bool = True,
    ) -> Any:
        url = self.base_url + path
        headers: dict[str, str] = {"Accept": "application/json"}
        body: bytes | None = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw is not None:
            body = raw
            if content_type:
                headers["Content-Type"] = content_type
        if method in {"POST", "PUT", "PATCH", "DELETE"} and "csrf_token" in self.cookies:
            headers["X-CSRF-Token"] = self.cookies["csrf_token"]
        if self.cookies:
            headers["Cookie"] = self._cookie_header()

        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                for name, value in self._absorb_cookies(response).items():
                    if value:
                        self.cookies[name] = value
                    else:
                        self.cookies.pop(name, None)
                payload = response.read().decode("utf-8", errors="replace")
                data = json.loads(payload) if payload.strip() else {}
                if ok_only and not (200 <= response.status < 300):
                    raise ApiError(response.status, data, path)
                return data
        except urllib.error.HTTPError as exc:  # noqa: BLE001 - surfaced as ApiError
            for name, value in self._absorb_cookies(exc).items():
                if value:
                    self.cookies[name] = value
                else:
                    self.cookies.pop(name, None)
            try:
                detail = json.loads(exc.read().decode("utf-8", errors="replace") or "{}")
            except Exception:  # noqa: BLE001 - non-JSON error body
                detail = {}
            if ok_only:
                raise ApiError(exc.code, detail, path) from None
            return {"__status__": exc.code, **(detail if isinstance(detail, dict) else {})}

    def get(self, path: str, ok_only: bool = True) -> Any:
        return self.request("GET", path, ok_only=ok_only)

    def post(self, path: str, body: Any | None = None, ok_only: bool = True) -> Any:
        return self.request("POST", path, json_body=body if body is not None else {}, ok_only=ok_only)

    def patch(self, path: str, body: Any, ok_only: bool = True) -> Any:
        return self.request("PATCH", path, json_body=body, ok_only=ok_only)

    def delete(self, path: str, ok_only: bool = True) -> Any:
        return self.request("DELETE", path, ok_only=ok_only)

    def upload(self, path: str, fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> Any:
        boundary = "----ABDemo" + uuid.uuid4().hex
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
            )
        for name, (filename, content, ctype) in files.items():
            chunks.append(
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                    f'filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'
                ).encode("utf-8")
                + content
                + b"\r\n"
            )
        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        return self.request(
            "POST",
            path,
            raw=b"".join(chunks),
            content_type=f"multipart/form-data; boundary={boundary}",
        )


# --------------------------------------------------------------------------- #
# Reporting helpers
# --------------------------------------------------------------------------- #
class Reporter:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.t0 = time.time()

    def step(self, label: str) -> None:
        print(f"\n=== {label}", flush=True)

    def ok(self, label: str, detail: str = "") -> None:
        self.checks.append({"name": label, "passed": True, "detail": detail})
        print(f"  [ok] {label}" + (f" — {detail}" if detail else ""), flush=True)

    def warn(self, label: str, detail: str = "") -> None:
        self.checks.append({"name": label, "passed": False, "detail": detail, "severity": "warning"})
        print(f"  [warn] {label}" + (f" — {detail}" if detail else ""), flush=True)

    def fail(self, label: str, detail: str = "") -> None:
        self.checks.append({"name": label, "passed": False, "detail": detail, "severity": "error"})
        print(f"  [FAIL] {label}" + (f" — {detail}" if detail else ""), flush=True)


def excerpt(text: Any, limit: int = 700) -> str:
    value = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# Business dataset -> documents (figures always come from the real sales DB)
# --------------------------------------------------------------------------- #
def sales_figures(db_path: Path = SALES_DB) -> dict[str, Any]:
    if not db_path.exists():
        raise SystemExit(f"Sample sales database not found: {db_path}")
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        months = [r["month"] for r in con.execute("SELECT DISTINCT month FROM sales ORDER BY month")]
        by_product = [
            {
                "product": r["product"],
                "revenue": float(r["revenue"]),
                "units": int(r["units"]),
                "records": int(r["records"]),
                "avg_line": float(r["avg_line"]),
            }
            for r in con.execute(
                "SELECT product, SUM(revenue) AS revenue, SUM(units) AS units, COUNT(*) AS records, "
                "ROUND(AVG(revenue),2) AS avg_line FROM sales GROUP BY product ORDER BY revenue DESC"
            )
        ]
        by_month = [
            {"month": r["month"], "revenue": float(r["revenue"]), "units": int(r["units"])}
            for r in con.execute(
                "SELECT month, SUM(revenue) AS revenue, SUM(units) AS units "
                "FROM sales GROUP BY month ORDER BY month"
            )
        ]
        total_revenue = float(con.execute("SELECT SUM(revenue) FROM sales").fetchone()[0])
        total_units = int(con.execute("SELECT SUM(units) FROM sales").fetchone()[0])
        rows = int(con.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
    finally:
        con.close()

    q1 = sum(m["revenue"] for m in by_month if m["month"] <= "2026-03")
    q2 = sum(m["revenue"] for m in by_month if m["month"] >= "2026-04")
    peak = max(by_month, key=lambda m: m["revenue"])
    trough = min(by_month, key=lambda m: m["revenue"])
    for item in by_product:
        item["share"] = item["revenue"] / total_revenue * 100.0
        item["avg_price"] = item["revenue"] / item["units"] if item["units"] else 0.0
    return {
        "months": months,
        "rows": rows,
        "total_revenue": total_revenue,
        "total_units": total_units,
        "by_product": by_product,
        "by_month": by_month,
        "q1_revenue": q1,
        "q2_revenue": q2,
        "qoq_growth_pct": (q2 - q1) / q1 * 100.0 if q1 else 0.0,
        "peak_month": peak,
        "trough_month": trough,
        "top_product": by_product[0],
        "lowest_product": by_product[-1],
        "top2_share_pct": sum(p["share"] for p in by_product[:2]),
    }


def money(value: float) -> str:
    return f"{value:,.0f}"


def build_documents(fig: dict[str, Any]) -> list[tuple[str, str]]:
    """Five internally consistent demo documents derived from the sales DB."""
    top = fig["top_product"]
    low = fig["lowest_product"]
    peak = fig["peak_month"]
    trough = fig["trough_month"]

    monthly_rows = "\n".join(
        f"| {m['month']} | {money(m['revenue'])} | {m['units']:,} |" for m in fig["by_month"]
    )
    product_rows = "\n".join(
        f"| {p['product']} | {money(p['revenue'])} | {p['units']:,} | "
        f"{p['share']:.1f}% | {p['avg_price']:.2f} |"
        for p in fig["by_product"]
    )

    docs: list[tuple[str, str]] = []

    docs.append((
        "Northwind Business Overview 2026.md",
        f"""# Northwind Industrial Systems — Business Overview 2026

> Fictional demonstration company. Every figure below is generated from the
> AgentBazaar sample sales dataset ({fig['rows']} order lines,
> {fig['months'][0]} to {fig['months'][-1]}) so the documents, the SQL database
> and any answer derived from them stay consistent.

## Who we are

Northwind Industrial Systems is a fictional mid-size industrial equipment
manufacturer serving water treatment, factory automation and process
instrumentation customers. The company operates five product lines from a
single demonstration dataset covering the first half of 2026.

## Product lines

- **Alpha Widget** — high-volume consumable fitting; entry price point,
  bought in bulk by maintenance teams.
- **Beta Gadget** — mid-range control accessory bundled with larger systems.
- **Delta Valve** — engineered flow-control component with longer lead times.
- **Epsilon Pump** — flagship rotating-equipment line and the revenue anchor
  of the portfolio.
- **Gamma Sensor** — instrumentation line sold as an attach to pumps and
  valves.

## Trading period covered

First half of 2026 ({fig['months'][0]} to {fig['months'][-1]}):
**{fig['total_units']:,} units** shipped across **{fig['rows']} order lines**
for **USD {money(fig['total_revenue'])}** in total revenue.

## Strategic priorities for H2 2026

1. **Reduce concentration risk.** {top['product']} alone contributes
   {top['share']:.1f}% of H1 revenue; the top two lines together account for
   {fig['top2_share_pct']:.1f}%.
2. **Recover the February softness.** {trough['month']} closed at
   USD {money(trough['revenue'])}, the weakest month of the half.
3. **Grow instrumentation attach.** {low['product']} is the smallest revenue
   contributor at USD {money(low['revenue'])} despite shipping
   {low['units']:,} units, which points at price rather than volume.
"""))

    docs.append((
        "Sales Performance H1 2026.md",
        f"""# Northwind Industrial Systems — Sales Performance, H1 2026

Source: AgentBazaar demonstration sales database
(`sales` table, {fig['rows']} rows, {fig['months'][0]}–{fig['months'][-1]}).
All revenue figures are in USD.

## Headline results

| Measure | Value |
| --- | --- |
| Total revenue (H1 2026) | USD {money(fig['total_revenue'])} |
| Total units shipped | {fig['total_units']:,} |
| Order lines | {fig['rows']} |
| Months covered | {len(fig['months'])} |
| Average revenue per month | USD {money(fig['total_revenue'] / len(fig['months']))} |

## Monthly revenue

| Month | Revenue (USD) | Units |
| --- | --- | --- |
{monthly_rows}

- **Peak month:** {peak['month']} at USD {money(peak['revenue'])}
  ({peak['units']:,} units).
- **Weakest month:** {trough['month']} at USD {money(trough['revenue'])}
  ({trough['units']:,} units).
- The peak month is {peak['revenue'] / trough['revenue']:.1f}× the weakest
  month, so demand is highly seasonal inside the half.

## Quarter on quarter

| Quarter | Revenue (USD) |
| --- | --- |
| Q1 2026 ({fig['months'][0]}–{fig['months'][2]}) | USD {money(fig['q1_revenue'])} |
| Q2 2026 ({fig['months'][3]}–{fig['months'][5]}) | USD {money(fig['q2_revenue'])} |

Q2 revenue was **{fig['qoq_growth_pct']:.1f}%** higher than Q1, driven almost
entirely by the {peak['month']} spike.

## What this means

Growth is real but uneven: {fig['q2_revenue'] / fig['q1_revenue']:.2f}×
quarter-on-quarter, with one month carrying the half. Any H2 plan has to
smooth {trough['month']}-style troughs rather than chase the peak.
"""))

    docs.append((
        "Product Portfolio and Unit Economics.md",
        f"""# Northwind Industrial Systems — Product Portfolio and Unit Economics

Source: AgentBazaar demonstration sales database (`sales` table,
{fig['rows']} rows, H1 2026). Revenue in USD; average price is revenue
divided by units shipped.

## Portfolio table (ranked by revenue)

| Product | Revenue (USD) | Units | Share of revenue | Avg price / unit (USD) |
| --- | --- | --- | --- | --- |
{product_rows}

## Observations

1. **{top['product']} leads on revenue, not on volume.** It generated
   USD {money(top['revenue'])} ({top['share']:.1f}% of the half) from
   {top['units']:,} units at an average of {top['avg_price']:.2f} per unit —
   the highest average price in the portfolio.
2. **{low['product']} is the opposite case.** It shipped
   {low['units']:,} units but earned only USD {money(low['revenue'])}
   ({low['share']:.1f}% share) at {low['avg_price']:.2f} per unit, the lowest
   average price of the five lines.
3. **Concentration is material.** The top two lines account for
   {fig['top2_share_pct']:.1f}% of H1 revenue, leaving
   {100 - fig['top2_share_pct']:.1f}% across the remaining three.
4. **Volume and value are decoupled.** Unit totals range from
   {min(p['units'] for p in fig['by_product']):,} to
   {max(p['units'] for p in fig['by_product']):,}, a spread of only
   {max(p['units'] for p in fig['by_product']) - min(p['units'] for p in fig['by_product']):,}
   units, while revenue spans USD
   {money(fig['by_product'][-1]['revenue'])} to USD {money(top['revenue'])} —
   a {top['revenue'] / fig['by_product'][-1]['revenue']:.1f}× spread. Pricing,
   not unit movement, is what separates the lines.
"""))

    docs.append((
        "Q2 2026 Financial Summary.md",
        f"""# Northwind Industrial Systems — Q2 2026 Financial Summary

Scope: April–June 2026 from the AgentBazaar demonstration sales database.
Revenue in USD. Figures are quarter aggregates of the same order lines
reported in *Sales Performance H1 2026*.

## Results

| Measure | Q1 2026 | Q2 2026 | Change |
| --- | --- | --- | --- |
| Revenue (USD) | {money(fig['q1_revenue'])} | {money(fig['q2_revenue'])} | +{money(fig['q2_revenue'] - fig['q1_revenue'])} |
| Revenue growth | — | — | +{fig['qoq_growth_pct']:.1f}% |

| Month | Revenue (USD) |
| --- | --- |
{monthly_rows}

## Quarter detail

- Q2 revenue: **USD {money(fig['q2_revenue'])}** across
  {fig['months'][3]}, {fig['months'][4]} and {fig['months'][5]}.
- Q1 revenue: **USD {money(fig['q1_revenue'])}**.
- Quarter-on-quarter growth: **+{fig['qoq_growth_pct']:.1f}%**, a gain of
  USD {money(fig['q2_revenue'] - fig['q1_revenue'])}.
- {peak['month']} alone delivered USD {money(peak['revenue'])}
  ({peak['revenue'] / fig['q2_revenue'] * 100:.1f}% of the quarter), and the
  quarter closed softer at USD {money(fig['by_month'][-1]['revenue'])} in
  {fig['by_month'][-1]['month']}.

## Read-out

Q2 was the stronger quarter, but the shape matters: revenue rose
{fig['qoq_growth_pct']:.1f}% quarter on quarter while the final month of the
half fell {100 - fig['by_month'][-1]['revenue'] / peak['revenue'] * 100:.1f}%
below the {peak['month']} peak. Momentum entering H2 is positive but decelerating.
"""))

    docs.append((
        "Operational Risks and Recommendations H1 2026.md",
        f"""# Northwind Industrial Systems — Operational Risks and Recommendations

Period: H1 2026. Evidence base: the AgentBazaar demonstration sales database
({fig['rows']} order lines) and the companion H1/Q2 performance documents in
this knowledge base. Revenue in USD.

## Risks

### R1 — Revenue concentration
{top['product']} contributes USD {money(top['revenue'])}
({top['share']:.1f}%) and the top two lines contribute
{fig['top2_share_pct']:.1f}% of the half. A single-line disruption would put
roughly a third of revenue at risk immediately.

### R2 — Intra-half volatility
Revenue swung from USD {money(trough['revenue'])} in {trough['month']} to
USD {money(peak['revenue'])} in {peak['month']} — a
{peak['revenue'] / trough['revenue']:.1f}× range inside six months. Capacity
and cash planning built on the average (USD
{money(fig['total_revenue'] / len(fig['months']))}/month) will mis-read both
the trough and the peak.

### R3 — Low-value volume on {low['product']}
{low['product']} moved {low['units']:,} units for USD {money(low['revenue'])}
at {low['avg_price']:.2f} per unit, the lowest average price in the
portfolio, yet it consumes production capacity proportional to its volume.

### R4 — Decelerating exit rate
The half closed at USD {money(fig['by_month'][-1]['revenue'])} in
{fig['by_month'][-1]['month']}, down
{100 - fig['by_month'][-1]['revenue'] / peak['revenue'] * 100:.1f}% from the
{peak['month']} peak even though Q2 overall beat Q1 by
{fig['qoq_growth_pct']:.1f}%.

## Recommendations

1. **Diversify the top of the portfolio.** Grow {fig['by_product'][1]['product']}
   (USD {money(fig['by_product'][1]['revenue'])},
   {fig['by_product'][1]['share']:.1f}% share) into a second anchor so the
   top-two concentration falls below 55%.
2. **Smooth {trough['month']}.** Investigate the
   {100 - trough['revenue'] / peak['revenue'] * 100:.0f}% gap to the peak month
   with targeted promotions and inventory pre-build ahead of
   {peak['month']}-style demand.
3. **Reprice or reposition {low['product']}.** At {low['avg_price']:.2f} per
   unit it needs either a price increase or a bundle attach to justify its
   {low['units']:,} units of capacity consumption.
4. **Plan capacity on the peak, cash on the trough.** Use
   USD {money(peak['revenue'])} ({peak['month']}) for capacity sizing and
   USD {money(trough['revenue'])} ({trough['month']}) for the cash floor.
"""))

    return docs


# --------------------------------------------------------------------------- #
# Demo content definitions
# --------------------------------------------------------------------------- #
AGENTS: list[dict[str, Any]] = [
    {
        "key": "research",
        "name": "Research Agent",
        "summary": "Finds real, citable evidence in open research sources and returns structured findings with links.",
        "instructions": (
            "You are the research specialist. Search live research indexes "
            "(arXiv, OpenAlex, Semantic Scholar, Crossref) and return structured "
            "findings: for every claim give the source title, year and a working "
            "URL. Never invent a paper, a statistic or a link. If a source cannot "
            "be reached, say so explicitly instead of guessing."
        ),
        "category": "research",
        "capabilities": [
            "arxiv-search",
            "openalex-search",
            "semanticscholar-search",
            "crossref-works",
            "wikipedia-summary",
        ],
        "test_task": (
            "Find two recent research papers about retrieval-augmented generation. "
            "For each, give the title, the publication year and the URL."
        ),
        "role": "Evidence gathering",
        "capability_label": "SearchResearchPapers",
    },
    {
        "key": "data",
        "name": "Data Analyst",
        "summary": "Runs read-only SQL against the demonstration database and returns real aggregates, tables and comparisons.",
        "instructions": (
            "You are the data analyst. Inspect the available schema first, then "
            "run read-only SQL against the demonstration database. Always show "
            "the SQL you used next to the numbers. Report only values the query "
            "actually returned — never estimate, never round a figure you did "
            "not compute."
        ),
        "category": "analytics",
        "capabilities": ["university-sql", "data-transform"],
        "test_task": (
            "How many sales records are in the demonstration database and what is "
            "the total revenue? Show the SQL you used."
        ),
        "role": "Quantitative analysis",
        "capability_label": "QueryStructuredData",
    },
    {
        "key": "documents",
        "name": "Document Intelligence",
        "summary": "Retrieves passages from uploaded documents and answers with explicit document and chunk citations.",
        "instructions": (
            "You are the document specialist. Answer strictly from retrieved "
            "passages. Cite the document name and chunk number for every "
            "figure or claim. If the retrieved evidence does not support an "
            "answer, state that the evidence is insufficient instead of filling "
            "the gap."
        ),
        "category": "knowledge",
        "capabilities": ["document-qa", "data-transform"],
        "test_task": (
            "What was the total revenue in the first half of 2026 according to "
            "the uploaded documents? Cite the document and chunk you used."
        ),
        "role": "Document retrieval",
        "capability_label": "AnswerFromDocument",
    },
    {
        "key": "api",
        "name": "API Integration",
        "summary": "Discovers and executes configured API operations, returning real responses with honest failure reporting.",
        "instructions": (
            "You are the integration specialist. Choose the API operation that "
            "matches the request, execute it, and return the actual response "
            "fields with their source. Report timeouts, rate limits and error "
            "codes verbatim; never substitute a plausible value for a failed "
            "call."
        ),
        "category": "integration",
        "capabilities": [
            "nominatim-geocode",
            "open-meteo-forecast",
            "yahoo-finance-quote",
            "worldbank-indicator",
            "restcountries-facts",
            "nager-holidays",
            "sunrise-sunset-times",
            "exchangerate-latest",
            "ipify-ip",
            "email-validate",
            "uuid-generate",
        ],
        "test_task": (
            "What is the forecast high temperature in Berlin tomorrow? Give the "
            "value in Celsius and name the source you called."
        ),
        "role": "API operations",
        "capability_label": "GetWeatherForecast",
    },
    {
        "key": "coordinator",
        "name": "Workflow Coordinator",
        "summary": "Decomposes multi-step requests, delegates to specialists and synthesises one coherent, sourced answer.",
        "instructions": (
            "You are the coordinator. Break a multi-step request into explicit "
            "subtasks, decide which specialist owns each one, then synthesise a "
            "single answer that keeps every specialist's evidence separated by "
            "source. Disclose any subtask that could not be completed rather "
            "than silently dropping it."
        ),
        "category": "orchestration",
        # The coordinator DELEGATES quantitative work: it deliberately has no
        # SQL tool in its allowlist, so a coordinator step can never inject an
        # unrelated database answer into a report it is synthesising.
        "capabilities": ["document-qa", "arxiv-search", "data-transform"],
        "test_task": (
            "According to the uploaded documents, compare total revenue by product and "
            "recommend which product line deserves more investment. Show the figures with "
            "their document citations."
        ),
        "document_grounding": True,
        "role": "Orchestration",
        "capability_label": "AnswerFromDocument",
    },
    {
        "key": "knowledge",
        "name": "Knowledge Assistant",
        "summary": "Answers grounded questions from the workspace knowledge base and flags insufficient evidence.",
        "instructions": (
            "You are the knowledge assistant. Ground every answer in the "
            "workspace knowledge index, quote the supporting passage, and give "
            "the document name and chunk number. When the index has nothing "
            "relevant, say so plainly — do not answer from general knowledge "
            "and present it as retrieved."
        ),
        "category": "knowledge",
        "capabilities": ["document-qa", "wikipedia-summary"],
        "test_task": (
            "Which product generated the highest revenue in H1 2026? Answer only "
            "from the uploaded documents and cite them."
        ),
        "role": "Grounded Q&A",
        "capability_label": "AnswerFromDocument",
    },
]

RAG_QUESTIONS = [
    "What was Northwind's total revenue in the first half of 2026?",
    "Which product generated the highest revenue in H1 2026 and how much was it?",
    "Which month had the peak revenue in H1 2026 and what was the figure?",
    "What were the main operational risks identified for H1 2026?",
    "How did Q2 2026 revenue compare with Q1 2026?",
]


# --------------------------------------------------------------------------- #
# Workflow graphs
# --------------------------------------------------------------------------- #
def _node(
    node_id: str,
    node_type: str,
    deps: list[str],
    *,
    config: dict[str, Any] | None = None,
    installation_id: str = "",
    retries: int = 0,
    pos: tuple[int, int] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": node_id,
        "type": node_type,
        "installation_id": installation_id,
        "config": config or {},
        "depends_on": deps,
        "retries": retries,
        "require_approval": False,
    }
    if pos is not None:
        entry["position"] = {"x": pos[0], "y": pos[1]}
    return entry


def workflow_a(install: dict[str, str], document_ids: list[str]) -> list[dict[str, Any]]:
    """Workflow A — multi-agent research report."""
    return [
        _node("request", "input", [], pos=(40, 200)),
        _node(
            "plan",
            "agent",
            ["request"],
            installation_id=install["coordinator"],
            config={
                "task": (
                    "Research the latest developments in demand forecasting, then list "
                    "the sub-questions you must answer for this request: $input"
                )
            },
            pos=(260, 60),
        ),
        _node(
            "evidence",
            "agent",
            ["request"],
            installation_id=install["research"],
            config={
                "task": (
                    "Research the latest developments in demand forecasting, then give "
                    "the title, year and URL for every source you use: $input"
                )
            },
            retries=1,
            pos=(260, 200),
        ),
        _node(
            "compare",
            "agent",
            ["evidence"],
            installation_id=install["documents"],
            config={
                "task": (
                    "Compare the findings below against the uploaded knowledge base and "
                    "list the key points with their document citations: "
                    "$evidence.answer"
                ),
                "document_ids": document_ids,
            },
            retries=1,
            pos=(500, 200),
        ),
        _node("validate", "auditor", ["evidence", "compare"], config={"require_nonempty": True}, pos=(740, 130)),
        _node(
            "synthesize",
            "agent",
            ["validate", "plan", "compare"],
            installation_id=install["coordinator"],
            config={
                "task": (
                    "According to the uploaded documents, write a concise evidence-based "
                    "report answering the original request. Keep every source reference. "
                    "Comparison: $compare.answer\n\nOriginal request: $input"
                ),
                "document_ids": document_ids,
            },
            retries=1,
            pos=(980, 130),
        ),
        _node("report", "output", ["synthesize"], pos=(1220, 200)),
    ]


def workflow_b(install: dict[str, str], document_ids: list[str]) -> list[dict[str, Any]]:
    """Workflow B — document intelligence + RAG retrieval."""
    return [
        _node("question", "input", [], pos=(40, 160)),
        _node(
            "retrieve",
            "knowledge",
            ["question"],
            config={"query": "$input", "top_k": 6},
            pos=(260, 160),
        ),
        _node(
            "answer",
            "agent",
            ["retrieve"],
            installation_id=install["documents"],
            config={
                "task": (
                    "Answer the question using ONLY the retrieved passages below. "
                    "Cite document name and chunk number for every figure. "
                    "Question: $question.answer\n\nRetrieved passages:\n$retrieve.answer"
                ),
                "document_ids": document_ids,
            },
            retries=1,
            pos=(520, 160),
        ),
        _node("verify", "auditor", ["retrieve", "answer"], config={"require_nonempty": True}, pos=(780, 90)),
        _node("final", "output", ["verify", "answer"], pos=(1020, 160)),
    ]


def workflow_c(install: dict[str, str]) -> list[dict[str, Any]]:
    """Workflow C — sales data analysis (tool node + agents)."""
    return [
        _node("request", "input", [], pos=(40, 200)),
        _node(
            "sql",
            "tool",
            ["request"],
            config={"tool_id": "university-sql", "params": {"question": "$input"}},
            retries=1,
            pos=(260, 200),
        ),
        _node(
            "explain",
            "agent",
            ["sql"],
            installation_id=install["data"],
            config={
                "task": (
                    "Explain the major trends, the top-performing products and the "
                    "monthly revenue pattern in three short paragraphs. Quote the "
                    "exact numbers returned by the query below and do not invent any "
                    "others.\n\nQuery result:\n$sql.answer\n\nRequest: $input"
                )
            },
            retries=1,
            pos=(520, 200),
        ),
        _node(
            "checks",
            "auditor",
            ["sql", "explain"],
            config={"require_nonempty": True},
            pos=(780, 120),
        ),
        _node("report", "output", ["checks", "explain"], pos=(1020, 200)),
    ]


def workflow_d(install: dict[str, str], document_ids: list[str]) -> list[dict[str, Any]]:
    """Workflow D — full multi-agent collaboration with parallel branches."""
    return [
        _node("request", "input", [], pos=(40, 220)),
        _node(
            "docs",
            "agent",
            ["request"],
            installation_id=install["documents"],
            config={
                "task": (
                    "Retrieve the business findings, revenue figures, risks and "
                    "recommendations from the uploaded documents for this request: $input"
                ),
                "document_ids": document_ids,
            },
            retries=1,
            pos=(280, 60),
        ),
        _node(
            "numbers",
            "agent",
            ["request"],
            installation_id=install["data"],
            config={
                "task": (
                    "Query the demonstration sales database for total revenue, "
                    "revenue by product and revenue by month, and return the table "
                    "with the SQL used."
                )
            },
            retries=1,
            pos=(280, 220),
        ),
        _node(
            "context",
            "agent",
            ["request"],
            installation_id=install["research"],
            config={
                "task": (
                    "Find two recent research papers about demand forecasting or "
                    "inventory planning for industrial equipment. Give title, year "
                    "and URL for each."
                )
            },
            retries=1,
            pos=(280, 380),
        ),
        _node("combine", "merge", ["docs", "numbers", "context"], pos=(560, 220)),
        _node(
            "recommend",
            "agent",
            ["combine", "docs", "numbers"],
            installation_id=install["coordinator"],
            config={
                "task": (
                    "According to the uploaded documents, identify the top business "
                    "problems and produce recommendations supported by the evidence "
                    "below. Every recommendation must cite the figure or passage that "
                    "supports it. Disclose anything the evidence does not cover.\n\n"
                    "Evidence:\n$combine.answer"
                ),
                "document_ids": document_ids,
            },
            retries=1,
            pos=(800, 220),
        ),
        _node("audit", "auditor", ["recommend", "docs", "numbers"], config={"require_nonempty": True}, pos=(1040, 140)),
        _node("final", "output", ["audit", "recommend"], pos=(1280, 220)),
    ]


WORKFLOWS: list[dict[str, Any]] = [
    {
        "key": "A",
        "name": "A · Multi-Agent Research Report",
        "description": (
            "Coordinator plans, Research gathers evidence, Document Intelligence "
            "compares it against the knowledge base, auditor validates, coordinator "
            "synthesises the report."
        ),
        "input": (
            "Research the latest developments in demand forecasting, compare them "
            "with our H1 2026 sales performance, and prepare a concise "
            "evidence-based report."
        ),
        "builder": "A",
    },
    {
        "key": "B",
        "name": "B · Document Intelligence and RAG",
        "description": "Knowledge node retrieves passages, Document Intelligence answers with citations, auditor verifies evidence.",
        "input": (
            "Read the uploaded business report and tell me its main findings, "
            "revenue figures, risks and recommendations."
        ),
        "builder": "B",
    },
    {
        "key": "C",
        "name": "C · Sales Data Analysis",
        "description": (
            "A real SQL tool node queries the sales database, the Data Analyst "
            "explains the trends, auditor checks the output."
        ),
        "input": (
            "Analyze the demonstration sales database, identify the top-performing "
            "products, compare monthly revenue, and explain the major trends."
        ),
        "builder": "C",
    },
    {
        "key": "D",
        "name": "D · Full Multi-Agent Collaboration",
        "description": "Three parallel specialist branches (documents, database, research) merge into one coordinator recommendation.",
        "input": (
            "Analyze the business performance using the uploaded documents and the "
            "sales database, identify problems, and prepare recommendations "
            "supported by evidence."
        ),
        "builder": "D",
    },
]


# --------------------------------------------------------------------------- #
# Small API helpers
# --------------------------------------------------------------------------- #
def first_list(payload: Any, *keys: str) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return []


def find_by(items: list[Any], field: str, value: str) -> dict[str, Any] | None:
    for item in items:
        if isinstance(item, dict) and str(item.get(field, "")) == value:
            return item
    return None


def graph_signature(graph: Any) -> str:
    """Canonical signature of a workflow graph (canvas layout is ignored)."""
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return ""
    keys = ("id", "type", "installation_id", "config", "depends_on", "retries")
    return json.dumps(
        [{key: node.get(key) for key in keys} for node in nodes if isinstance(node, dict)],
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )


def load_manifest() -> dict[str, Any]:
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a corrupt manifest is simply replaced
            return {}
    return {}


def save_manifest(manifest: dict[str, Any]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Initialize the AgentBazaar supervisor demo environment.")
    parser.add_argument("--base-url", default=os.environ.get("AB_DEMO_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--email", default=os.environ.get("AB_DEMO_EMAIL", DEFAULT_EMAIL))
    parser.add_argument("--password", default=os.environ.get("AB_DEMO_PASSWORD", DEFAULT_PASSWORD))
    parser.add_argument("--display-name", default=DEFAULT_DISPLAY_NAME)
    parser.add_argument("--workspace-name", default=DEFAULT_WORKSPACE_NAME)
    parser.add_argument("--manifest", default=str(MANIFEST_PATH))
    parser.add_argument("--rerun", action="store_true", help="Re-execute agents, workflows and RAG questions.")
    parser.add_argument("--no-exec", action="store_true", help="Seed structure only; run nothing.")
    parser.add_argument("--timeout", type=float, default=600.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global MANIFEST_PATH
    args = parse_args(argv)
    MANIFEST_PATH = Path(args.manifest)

    rep = Reporter()
    session = Session(args.base_url, timeout=args.timeout)
    prior = load_manifest()  # evidence from an earlier run (idempotency)
    manifest: dict[str, Any] = {}
    execute = not args.no_exec

    # -- 0. server --------------------------------------------------------
    rep.step("0 · Server")
    try:
        health = session.get("/api/health")
    except ApiError as exc:
        print(f"Cannot reach AgentBazaar at {args.base_url}: {exc}")
        print("Start it with:  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000")
        return 2
    provider = str(health.get("llm_provider") or "none")
    model = str(health.get("llm_model") or "")
    rep.ok("server reachable", f"mode={health.get('mode')} tools={health.get('tools')}")
    llm_live = provider != "none" and bool(health.get("llm_enabled"))
    if llm_live:
        rep.ok("LLM provider configured", f"{provider} · {model}")
    else:
        rep.warn("LLM provider not configured", "answers will use the non-LLM fallback path")

    # -- 1. account -------------------------------------------------------
    rep.step("1 · Demo account")
    created = False
    try:
        auth = session.post(
            "/api/auth/register",
            {
                "email": args.email,
                "password": args.password,
                "display_name": args.display_name,
                "workspace_name": args.workspace_name,
            },
        )
        created = True
        rep.ok("demo account created", args.email)
    except ApiError as exc:
        if exc.status != 409:
            raise
        auth = session.post("/api/auth/login", {"email": args.email, "password": args.password})
        rep.ok("demo account already exists — signed in", args.email)
    if not auth.get("authenticated"):
        rep.fail("sign-in", str(auth)[:200])
        return 1

    user = auth.get("user") or {}
    workspace = auth.get("workspace") or {}
    workspace_id = str(workspace.get("workspace_id") or workspace.get("id") or "")
    if not workspace_id:
        workspaces = first_list(auth.get("workspaces"), "workspaces")
        workspace_id = str((workspaces[0] or {}).get("workspace_id", "")) if workspaces else ""
    user_id = str(user.get("user_id") or user.get("id") or "")
    rep.ok("session active", f"user={user_id} workspace={workspace_id}")

    manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
    manifest["base_url"] = args.base_url
    manifest["account"] = {
        "email": args.email,
        "user_id": user_id,
        "workspace_id": workspace_id,
        "display_name": args.display_name,
        "created_this_run": created,
        "password_source": (
            "env" if os.environ.get("AB_DEMO_PASSWORD") else ("arg" if "--password" in (argv or sys.argv) else "default")
        ),
    }
    manifest["llm"] = {"provider": provider, "model": model, "enabled": llm_live}

    # -- 2. agents --------------------------------------------------------
    rep.step("2 · Specialist agents")
    all_agents = first_list(session.get("/api/agents"), "agents")
    # The platform also lists GLOBAL marketplace agents (owner/workspace = None)
    # that every account can see. Only agents owned by this demo user in this
    # demo workspace are ours: they are the ones that can be team members and
    # the ones the reset script is allowed to manage.
    existing_agents = [
        item
        for item in all_agents
        if isinstance(item, dict)
        and str(item.get("workspace_id") or "") == workspace_id
        and str(item.get("owner_user_id") or "") == user_id
    ]
    owned_ids = {str(item.get("agent_id")) for item in existing_agents}
    owned_names = {str(item.get("name") or "") for item in existing_agents}

    spec_names = {spec["name"] for spec in AGENTS}
    existing_installs = first_list(session.get("/api/installations"), "installations")
    # Clean up stray installations left by an earlier run that attached a global
    # marketplace agent under one of our demo agent names. Installations the
    # supervisor added themselves (or our own agents) are never touched.
    for inst in existing_installs:
        if not isinstance(inst, dict):
            continue
        if str(inst.get("agent_id")) in owned_ids:
            continue
        if str(inst.get("name") or "") in spec_names and str(inst.get("name") or "") not in owned_names:
            try:
                session.delete(f"/api/installations/{inst['installation_id']}")
                rep.ok("stray installation removed", str(inst.get("name")))
            except ApiError as exc:
                rep.warn("stray installation", str(exc.detail))
    existing_installs = first_list(session.get("/api/installations"), "installations")
    install_by_agent: dict[str, str] = {
        str(item.get("agent_id")): str(item.get("installation_id"))
        for item in existing_installs
        if isinstance(item, dict)
    }

    agent_records: list[dict[str, Any]] = []
    install_ids: dict[str, str] = {}
    # Agents / workflows whose definition changed in this run must be executed
    # again even without --rerun, otherwise the manifest would keep evidence
    # produced by the previous definition.
    force_agents: set[str] = set()
    force_workflows: set[str] = set()
    for spec in AGENTS:
        agent = find_by(existing_agents, "name", spec["name"])
        if agent is None:
            created_agent = session.post(
                "/api/agents",
                {
                    "name": spec["name"],
                    "summary": spec["summary"],
                    "instructions": spec["instructions"],
                    "capabilities": spec["capabilities"],
                    "category": spec["category"],
                    "visibility": "private",
                },
            ).get("agent") or {}
            agent = created_agent
            rep.ok("agent created", spec["name"])
            force_agents.add(spec["key"])
        else:
            rep.ok("agent exists", spec["name"])

        agent_id = str(agent.get("agent_id") or "")
        if not agent_id:
            rep.fail("agent id missing", spec["name"])
            continue

        # Idempotent sync: push a changed capability list to the server.
        desired_caps = [str(item) for item in spec["capabilities"]]
        current_caps = [str(item) for item in (agent.get("capabilities") or [])]
        if sorted(current_caps) != sorted(desired_caps):
            agent = session.patch(f"/api/agents/{agent_id}", {"capabilities": desired_caps}).get("agent") or agent
            rep.ok("agent capabilities synced", f"{spec['name']} -> {', '.join(desired_caps)}")
            force_agents.add(spec["key"])

        if str(agent.get("version_status") or agent.get("status") or "") != "published":
            published = session.post(f"/api/agents/{agent_id}/publish").get("agent") or {}
            agent = {**agent, **published}
            rep.ok("agent published", spec["name"])

        installation_id = install_by_agent.get(agent_id, "")
        if installation_id:
            # An installation pins one agent VERSION, and version_id is what
            # supplies its capability allowlist at run time. After a capability
            # edit + publish the pinned version is stale, so the installation
            # must be re-made against the current version.
            installed_row = find_by(existing_installs, "installation_id", installation_id)
            pinned_version = str((installed_row or {}).get("version_id") or "")
            current_version = str(agent.get("version_id") or "")
            if pinned_version and current_version and pinned_version != current_version:
                try:
                    session.delete(f"/api/installations/{installation_id}")
                    rep.ok("stale installation removed", f"{spec['name']} ({pinned_version} -> {current_version})")
                except ApiError as exc:
                    rep.warn("stale installation", str(exc.detail))
                installation_id = ""
                force_agents.add(spec["key"])
        if not installation_id:
            result = session.post(f"/api/agents/{agent_id}/install", {})
            installation_id = str((result.get("installation") or {}).get("installation_id") or "")
            rep.ok("agent installed", f"{spec['name']} -> {installation_id}")
        else:
            rep.ok("already installed", f"{spec['name']} -> {installation_id}")

        install_ids[spec["key"]] = installation_id
        agent_records.append(
            {
                "key": spec["key"],
                "name": spec["name"],
                "agent_id": agent_id,
                "version_id": str(agent.get("version_id") or ""),
                "installation_id": installation_id,
                "capabilities": spec["capabilities"],
                "role": spec["role"],
                "capability_label": spec["capability_label"],
                "test_task": spec["test_task"],
                "document_grounding": bool(spec.get("document_grounding")),
            }
        )

    manifest["agents"] = agent_records

    # -- 3. documents -----------------------------------------------------
    rep.step("3 · Business documents (figures read from the sales database)")
    fig = sales_figures()
    docs = build_documents(fig)
    existing_docs = first_list(session.get("/api/documents"), "documents")
    document_ids: list[str] = []
    document_records: list[dict[str, Any]] = []
    for filename, text in docs:
        doc = find_by(existing_docs, "name", filename)
        if doc is None:
            uploaded = session.upload(
                "/api/documents",
                {"scope": "workspace", "agent_id": ""},
                {"file": (filename, text.encode("utf-8"), "text/markdown")},
            ).get("document") or {}
            doc = uploaded
            rep.ok("document uploaded", filename)
        else:
            rep.ok("document exists", filename)
        document_id = str(doc.get("document_id") or "")
        document_ids.append(document_id)
        document_records.append(
            {
                "key": filename,
                "document_id": document_id,
                "name": filename,
                "chunks": doc.get("chunks"),
                "text_chars": doc.get("text_chars") or len(text),
            }
        )
    manifest["documents"] = document_records
    manifest["dataset"] = {
        "source": str(SALES_DB.relative_to(ROOT)),
        "rows": fig["rows"],
        "total_revenue": fig["total_revenue"],
        "total_units": fig["total_units"],
        "months": fig["months"],
    }

    # Bind the knowledge base to the two document-grounded installations so
    # their runs retrieve from the demo documents by default.
    for key in ("documents", "knowledge"):
        installation_id = install_ids.get(key, "")
        if installation_id:
            try:
                session.patch(
                    f"/api/installations/{installation_id}",
                    {"config": {"document_ids": document_ids}},
                )
            except ApiError as exc:
                rep.warn("knowledge binding", f"{key}: {exc.detail}")

    # -- 4. team ----------------------------------------------------------
    rep.step("4 · Specialist team (real A2A handoffs)")
    teams = first_list(session.get("/api/teams"), "teams")
    team_name = "Northwind Analysis Team"
    team = find_by(teams, "name", team_name)
    if team is None and all(install_ids.get(a["key"]) for a in agent_records):
        by_key = {a["key"]: a for a in agent_records}
        members = [
            {
                "agent_id": by_key[key]["agent_id"],
                "capability": by_key[key]["capability_label"],
                "role": by_key[key]["role"],
            }
            for key in ("research", "data", "documents", "api", "knowledge")
            if key in by_key
        ]
        if members and "coordinator" in by_key:
            team = session.post(
                "/api/teams",
                {
                    "name": team_name,
                    "description": (
                        "Demo team used for the supervisor walkthrough: real A2A "
                        "handoffs between the coordinator and five specialists."
                    ),
                    "coordinator_agent_id": by_key["coordinator"]["agent_id"],
                    "members": members,
                },
            ).get("team") or {}
            rep.ok("team created", f"{team_name} ({len(members)} members)")
    elif team is not None:
        rep.ok("team exists", team_name)
    manifest["team"] = {
        "team_id": str((team or {}).get("team_id") or ""),
        "name": team_name,
        "members": len((team or {}).get("members") or []),
    }

    # -- 5. workflows -----------------------------------------------------
    rep.step("5 · DAG workflows")
    graphs = first_list(session.get("/api/workflows/graph"), "workflows", "graphs")
    workflow_records: list[dict[str, Any]] = []
    for spec in WORKFLOWS:
        if spec["builder"] == "A":
            nodes = workflow_a(install_ids, document_ids)
        elif spec["builder"] == "B":
            nodes = workflow_b(install_ids, document_ids)
        elif spec["builder"] == "C":
            nodes = workflow_c(install_ids)
        else:
            nodes = workflow_d(install_ids, document_ids)

        workflow = find_by(graphs, "name", spec["name"])
        # A saved workflow whose stored graph no longer matches this spec (for
        # example because an installation id changed) is replaced, so the demo
        # always runs exactly the graphs documented in the manifest.
        if workflow is not None and graph_signature(workflow.get("graph")) != graph_signature({"nodes": nodes}):
            try:
                session.delete(f"/api/workflows/{workflow.get('workflow_id')}")
                rep.ok("stale workflow replaced", spec["name"])
                force_workflows.add(spec["key"])
                workflow = None
            except ApiError as exc:
                rep.warn("stale workflow", f"{spec['name']}: {exc.detail}")
        if workflow is None:
            try:
                workflow = session.post(
                    "/api/workflows/graph", {"name": spec["name"], "graph": {"nodes": nodes}}
                ).get("workflow") or {}
                rep.ok("workflow saved", spec["name"])
                force_workflows.add(spec["key"])
            except ApiError as exc:
                rep.fail("workflow save", f"{spec['name']}: {exc.detail}")
                workflow_records.append(
                    {"key": spec["key"], "name": spec["name"], "error": str(exc.detail)}
                )
                continue
        else:
            rep.ok("workflow exists", spec["name"])

        workflow_id = str(workflow.get("workflow_id") or "")
        validation = session.post(f"/api/workflows/{workflow_id}/validate", {}, ok_only=False)
        errors = validation.get("errors") if isinstance(validation, dict) else None
        if validation.get("__status__"):
            rep.fail("workflow validation", f"{spec['name']}: HTTP {validation['__status__']}")
            errors = [f"HTTP {validation['__status__']}"]
        elif errors:
            rep.fail("workflow validation", f"{spec['name']}: {errors}")
        else:
            rep.ok("workflow validated", spec["name"])

        record: dict[str, Any] = {
            "key": spec["key"],
            "name": spec["name"],
            "workflow_id": workflow_id,
            "version_id": str(workflow.get("version_id") or ""),
            "description": spec["description"],
            "demo_input": spec["input"],
            "node_count": len(nodes),
            "node_ids": [n["id"] for n in nodes],
            "validation_errors": errors or [],
        }
        workflow_records.append(record)

    manifest["workflows"] = workflow_records

    # -- 6. executions ----------------------------------------------------
    if execute:
        rep.step("6 · Agent test executions")
        previous_runs = {a.get("key"): a for a in prior.get("agents", [])}
        for record in agent_records:
            prev_agent = previous_runs.get(record["key"]) or {}
            if not args.rerun and record["key"] not in force_agents and prev_agent.get("test_status") == "completed":
                rep.ok("agent run already recorded", f"{record['name']} -> {prev_agent.get('test_task_id')}")
                record["test_task_id"] = prev_agent.get("test_task_id")
                record["test_status"] = prev_agent.get("test_status")
                record["test_answer"] = prev_agent.get("test_answer")
                record["test_duration_ms"] = prev_agent.get("test_duration_ms")
                continue
            run_payload: dict[str, Any] = {"task": record["test_task"]}
            if record.get("document_grounding") and document_ids:
                run_payload["document_ids"] = document_ids
            try:
                result = session.post(
                    f"/api/installations/{record['installation_id']}/runs",
                    run_payload,
                ).get("run") or {}
            except ApiError as exc:
                rep.fail("agent run", f"{record['name']}: {exc.detail}")
                record["test_status"] = "error"
                record["test_error"] = str(exc.detail)
                continue
            status = str(result.get("status") or "")
            record["test_task_id"] = str(result.get("task_id") or "")
            record["test_status"] = status
            record["test_duration_ms"] = result.get("duration_ms")
            record["test_answer"] = excerpt(result.get("answer"))
            if status == "completed":
                rep.ok(
                    "agent run",
                    f"{record['name']} · {record['test_task_id']} · "
                    f"{result.get('duration_ms')} ms",
                )
            else:
                rep.fail("agent run", f"{record['name']} · {status} · {excerpt(result.get('error'), 200)}")
        manifest["agents"] = agent_records

        rep.step("6b · Workflow executions")
        prior_workflows = {w.get("key"): w for w in prior.get("workflows", [])}
        for record in workflow_records:
            if "workflow_id" not in record:
                continue
            prev_wf = prior_workflows.get(record["key"]) or {}
            if (
                not args.rerun
                and record["key"] not in force_workflows
                and prev_wf.get("run_status") in {"completed", "partial"}
            ):
                rep.ok("workflow run already recorded", f"{record['name']} -> {prev_wf.get('run_id')}")
                for field in ("run_id", "run_status", "total_duration_ms", "steps", "final_answer"):
                    if field in prev_wf:
                        record[field] = prev_wf[field]
                continue
            try:
                run = session.post(
                    f"/api/workflows/{record['workflow_id']}/runs",
                    {"input": record["demo_input"]},
                ).get("run") or {}
            except ApiError as exc:
                rep.fail("workflow run", f"{record['name']}: {exc.detail}")
                record["run_status"] = "error"
                record["run_error"] = str(exc.detail)
                continue
            steps = run.get("steps") or []
            record["run_id"] = str(run.get("workflow_run_id") or "")
            record["run_status"] = str(run.get("status") or "")
            record["total_duration_ms"] = run.get("total_duration_ms")
            record["steps"] = [
                {
                    "step_id": s.get("step_id"),
                    "type": s.get("type"),
                    "agent": s.get("agent"),
                    "status": s.get("status"),
                    "duration_ms": s.get("duration_ms"),
                    "task_id": s.get("task_id"),
                    "answer": excerpt(s.get("answer"), 400),
                    "error": excerpt(s.get("error"), 200),
                }
                for s in steps
            ]
            final_outputs = run.get("outputs") or {}
            final_node = next(
                (s for s in reversed(steps) if s.get("type") == "output"), None
            )
            record["final_answer"] = excerpt(
                (final_node or {}).get("answer") or final_outputs.get("final") or "", 1200
            )
            statuses = [s.get("status") for s in steps]
            if record["run_status"] == "completed":
                rep.ok(
                    "workflow run",
                    f"{record['name']} · {record['run_id']} · "
                    f"{len(steps)} steps · {record['total_duration_ms']} ms",
                )
            else:
                rep.warn(
                    "workflow run",
                    f"{record['name']} · {record['run_id']} · {record['run_status']} · "
                    f"steps={statuses}",
                )
        manifest["workflows"] = workflow_records

        # -- 7. RAG -------------------------------------------------------
        rep.step("7 · RAG retrieval + grounded answers")
        prior_rag = prior.get("rag") or []
        if not args.rerun and len(prior_rag) >= len(RAG_QUESTIONS) and all(
            item.get("answer_task_id") for item in prior_rag
        ):
            rep.ok("RAG evidence already recorded", f"{len(prior_rag)} questions")
            manifest["rag"] = prior_rag
        else:
            rag_records: list[dict[str, Any]] = []
            doc_install = install_ids.get("documents", "")
            for question in RAG_QUESTIONS:
                search = session.get(
                    "/api/documents/search?q=" + urllib.parse.quote(question) + "&top_k=5"
                )
                results = first_list(search.get("results"), "results")
                entry: dict[str, Any] = {
                    "question": question,
                    "retrieval": "workspace TF-IDF index (no embedding provider configured)",
                    "chunks": [
                        {
                            "document": r.get("name") or r.get("document_name"),
                            "chunk_index": r.get("chunk_index"),
                            "score": r.get("score"),
                            "snippet": excerpt(r.get("snippet"), 300),
                        }
                        for r in results[:5]
                        if isinstance(r, dict)
                    ],
                }
                if results:
                    rep.ok("retrieval", f"{question[:60]}… -> {len(results)} chunks")
                else:
                    rep.warn("retrieval", f"{question[:60]}… -> 0 chunks")
                if doc_install:
                    try:
                        answer_run = session.post(
                            f"/api/installations/{doc_install}/runs",
                            {"task": question, "document_ids": document_ids},
                        ).get("run") or {}
                        entry["answer_task_id"] = str(answer_run.get("task_id") or "")
                        entry["answer_status"] = str(answer_run.get("status") or "")
                        entry["answer"] = excerpt(answer_run.get("answer"), 900)
                        if entry["answer_status"] == "completed":
                            rep.ok("grounded answer", f"{entry['answer_task_id']}")
                        else:
                            rep.warn("grounded answer", f"{entry['answer_status']}")
                    except ApiError as exc:
                        rep.fail("grounded answer", str(exc.detail))
                rag_records.append(entry)
            manifest["rag"] = rag_records

        # -- 8. A2A coordinator ------------------------------------------
        rep.step("8 · Real A2A coordinator run")
        prior_a2a = prior.get("a2a") or {}
        coordinator_task = (
            "Using the uploaded Northwind documents and the demonstration sales "
            "database, identify the biggest business problem in H1 2026 and "
            "recommend two actions supported by evidence."
        )
        if not args.rerun and prior_a2a.get("task_id") and prior_a2a.get("handoffs"):
            rep.ok("A2A run already recorded", str(prior_a2a.get("task_id")))
            manifest["a2a"] = prior_a2a
        else:
            payload: dict[str, Any] = {"task": coordinator_task, "document_ids": document_ids}
            if manifest.get("team", {}).get("team_id"):
                payload["team_id"] = manifest["team"]["team_id"]
            try:
                a2a = session.post("/api/coordinator/run", payload)
            except ApiError as exc:
                rep.fail("coordinator run", str(exc.detail))
                a2a = {}
            task_id = str(a2a.get("task_id") or "")
            handoffs = a2a.get("handoffs") or []
            messages: list[dict[str, Any]] = []
            if task_id:
                try:
                    messages = first_list(
                        session.get(f"/api/tasks/{task_id}/messages"), "messages"
                    )
                except ApiError:
                    messages = []
            manifest["a2a"] = {
                "task_id": task_id,
                "status": str(a2a.get("status") or ""),
                "handoff_count": len(handoffs),
                "handoffs": [
                    {
                        "recipient": h.get("recipient"),
                        "capability": h.get("capability"),
                        "status": h.get("status"),
                        "member_name": h.get("member_name"),
                        "answer": excerpt(h.get("answer"), 400),
                        "error": excerpt(h.get("error"), 200),
                    }
                    for h in handoffs
                    if isinstance(h, dict)
                ],
                "persisted_message_count": len(messages),
                "message_kinds": sorted({str(m.get("kind")) for m in messages if isinstance(m, dict)}),
                "answer": excerpt(a2a.get("answer") or a2a.get("combined_answer"), 1200),
            }
            if task_id and handoffs:
                rep.ok(
                    "coordinator run",
                    f"{task_id} · {len(handoffs)} handoff(s) · "
                    f"{len(messages)} persisted message(s)",
                )
            else:
                rep.warn("coordinator run", f"{task_id or 'no task'} · {len(handoffs)} handoff(s)")
    else:
        rep.step("6 · Executions skipped (--no-exec)")
        # Keep previously recorded evidence so a structure-only run never
        # discards the executions it did not perform.
        manifest["rag"] = prior.get("rag") or []
        manifest["a2a"] = prior.get("a2a") or {}

    # -- 9. summary -------------------------------------------------------
    rep.step("9 · Summary")
    passed = sum(1 for c in rep.checks if c["passed"])
    failed = [c for c in rep.checks if not c["passed"]]
    rep.ok("checks", f"{passed}/{len(rep.checks)} passed")
    for check in failed:
        print(f"    ! {check['name']}: {check['detail']}")

    manifest["checks"] = rep.checks
    manifest["summary"] = {
        "checks_total": len(rep.checks),
        "checks_passed": passed,
        "checks_failed": len(failed),
        "agents": len(manifest.get("agents") or []),
        "documents": len(manifest.get("documents") or []),
        "workflows": len(manifest.get("workflows") or []),
        "workflow_runs": sum(
            1 for w in manifest.get("workflows") or [] if w.get("run_id")
        ),
        "rag_questions": len(manifest.get("rag") or []),
        "a2a_handoffs": (manifest.get("a2a") or {}).get("handoff_count", 0),
        "elapsed_seconds": round(time.time() - rep.t0, 1),
    }
    save_manifest(manifest)
    print(f"\nManifest written to {MANIFEST_PATH}")
    print(
        f"Account: {args.email}  (workspace {workspace_id})\n"
        f"Agents: {len(manifest.get('agents') or [])} · "
        f"Documents: {len(manifest.get('documents') or [])} · "
        f"Workflows: {len(manifest.get('workflows') or [])} · "
        f"RAG: {len(manifest.get('rag') or [])} · "
        f"A2A handoffs: {(manifest.get('a2a') or {}).get('handoff_count', 0)}"
    )
    return 0 if not any(c.get("severity") == "error" for c in failed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
