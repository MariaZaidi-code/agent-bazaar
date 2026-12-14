# Product Recovery Verification Log

Evidence-first record. A gate is only closed when its evidence row exists. Screenshots and JSON
evidence live in `C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\` (session evidence dir).

---

## Baseline (Gate 0) — 2026-12-13

| Check | Result | Evidence |
|---|---|---|
| Server ready | `{"ready":true,"providers":160,"mode":"live"}` | `/readyz` |
| Page inventory + routes | 23 nav + 4 detail + internal; all server paths HTTP 200 | audit §2; HTTP probe log |
| Browser pass (27 pages) | 0 pageerrors, 0 ≥400 (valid paths), 0 horizontal overflow @1440×900 | `gate0-pages.json` |
| pytest baseline | 111 files; last completed run 110 passed / 1 failed (old ontology-nav assertion — since fixed); final counts sealed at Gate 7 | audit §6 |
| Vitest | 12 files / 155 tests passed | prior run |
| Bundle budget | CSS 210,635 B / 36,755 B gz; JS 232,504 B / 60,600 B gz — OK | `scripts/check_bundle_budget.py` |
| Visual suite | `DIFF_LIMIT=0.006` passed after dashboard baseline refresh (frozen pages unchanged) | `tests/test_visual.py` |
| CSP | `app.js` inline `style="` count = 0 | grep |
| CSS debt | pages.css 1,079 lines / 614 `!important` (baseline for downward trend) | audit §5 |

## Gate 1 — Core functionality fixes (2026-12-13)

| Fix | Verification |
|---|---|
| Dashboard Groq labels removed + latency restored | API task times research 0.2 s / weather 0.3 s / transform 0.1 s with `llm_review` still present; browser scan `hasGroq=false, hasModel=false, hasLlmOffline=false`; submit → answer 1.0 s; screenshot `pres3\dashboard-fixed-no-groq.png` |
| Sync auditor judge removed from async app path | `tests/test_llm_judge_groq.py` asserts app client stays async-only; targeted suite pass |
| Workflow delete (404 → 500 → fixed) | `DELETE /api/workflows/wfg_2b8a840d13f54b1e` → 200; row absent from `/api/workflows/graph`; `tests/test_workflow_nodes.py` 17 passed |
| CSP style attributes → `.preline` | `grep style=" app.js` → 0; console error-free in Gate 0 pass |
| Multi-agent DAG with real data transfer (prior) | `multiagent-evidence.json`: `$n2.answer`/`$n3.answer` inside downstream inputs; messages n2=9/n3=9/n4=25; run completed |
| A2A real messages (prior) | coordinator `coord_d8b7fbf5d1af4db1` 6 messages; dashboard edges == API pairs `MATCH:True` |
| Groq live (prior) | `groq-evidence.json`: health + direct completions + agent-run reflection OK |

Open at Gate 1 exit: G1-8 (recovery messaging), G1-9 (Journey A on final code), G1-10 (blocked externals).

## Journey acceptance tracker (Part 10)

| Journey | Status | Evidence / gap |
|---|---|---|
| A — Create agent (create→configure→tool→test→install→execute) | **Verified on final code at Gate 3**: browser UI 8/8 PASS (`qa-browser\journey-a-ui-evidence.json` — wizard register with tool search → publish → install → readiness checks → test run "Passed", 2.1 s, real SQL answer) + API run 8/8 (`journey-a-evidence.json`, agent `agent_e9b079cc6ee360d2`) | **verified Gate 3** |
| E — Document intelligence | **Verified on final code at Gate 3**: 3/3 PASS (`qa-browser\journey-e-evidence.json` — retrieval 16 ms / 2 chunks / score 0.526 → grounded answer 24.3 s citing `qa-sales.xlsx`, `qa-operations-report.pdf`); screenshots `gate3\after-rag-*.png` | **verified Gate 3** |
| B — Connect API | **Keyless leg verified at Gate 5**: 14/14 (`qa-browser\journey-b\journey-b-keyless-evidence.json` — discover via Tools search → credentials state `credential: no key` with placeholder-only key form (no secret in DOM) → test console ran `mode live` → console IP **cross-checked against an independent `POST /api/tools/ipify-ip/invoke`** (identical `116.90.119.2`) → attached `ipify-ip` to `agent_55535bbbc74c91c0`, server persisted). Credentialed leg **BLOCKED** (no secrets) — recorded, never faked | **verified Gate 5 (keyless)** |
| C — Execute workflow | **Verified on final code at Gate 4 (strict)**: durable run started from the Workflows page via UI → appears in Workflow Runs → `completed` in 2 s with **5 steps**, final answer **1158 chars**, execution DAG SVG rendered; strict check confirms the run detail carries **my own input text** (no stale row) — 7/7 PASS in `qa-browser\journey-cd-strict-evidence.json` (part 1: `journey-cd-evidence.json` C1–C6) | **verified Gate 4** |
| D — Multi-agent collaboration | **Verified on final code at Gate 4 (strict)**: new coordinator run `coord_0b4fe0d15b04489c` → `completed`; selected by **task_id footer** (not a pre-filled panel); final answer carries the real 4-row SQL result (AI 8 / CS 5 / SE 4 / DS 3) with **no mangled fragment**; 3 stream rows + 2 graph nodes; **`● LIVE` badge observed during the request**; SSE `executions/events` 200 `text/event-stream` — 7/7 PASS, `all_ok: true` in `qa-browser\journey-cd-strict-evidence.json` | **verified Gate 4** |
| F — Recovery (controlled failures) | **Verified at Gate 6**: `qa-browser\journey-f\journey-f-evidence.json` **19/19** — workflow `wfg_fc737c80096e2487`: independent success + deterministic failure (`coingecko-price` no params → real `asset is required`) with `retries=2` + dependent step. Both engines: `completed/failed/blocked` contract, **attempts 3/3 exhausted**, real error persisted, blocker named (`Blocked: upstream step t2`); details identical on re-fetch, survive full page reload, run-detail DOM shows `attempt 3/3` pill; screenshots `journey-f\f1-run-detail-failure.png`, `f2-after-reload.png`. Earlier failure-isolation proof (`failure-path/`) covers sync+durable+recover without duplicating completed work | **verified Gate 6** |
| J — Final answer (Phase 1 priority: real answer generation) | **Verified at Gate 7**: `qa-browser\journey-j\journey-j-evidence.json` **18/18** — installed agent run (`inst_128055c883f96c94`) reached `completed` with a real market answer; the answer's values appear in the **executed `coingecko-price` step output** (grounded, not free-form), source disclosed (`Source disclosure: … CoinGecko Crypto Price`), answer persisted identically on a second task fetch, task record discloses `mode=live`/`reasoning=hybrid` + executed plan step. Durable DAG run `wrun_26642fc558e689bf` **completed** with a non-empty final answer equal to the agent step answer; Studio **Final answer** section renders it and it survives a full page reload; screenshots `journey-j\j1-run-detail-final-answer.png`, `j2-after-reload.png`; 0 page errors | **verified Gate 7** |

## Gate completion log

| Gate | Closed | Notes |
|---|---|---|
| Gate 0 | 2026-12-13 | Audit, plan, TODO, this log delivered; browser baseline captured |
| Gate 1 | 2026-12-13 | Core fixes G1-1…G1-10 (Groq labels, auditor, workflow delete, CSP styles, recovery messaging, Journey A) |
| Gate 2 | 2026-12-13 | Design system: tokens, component kit, SVG sprite, `--ab-*` palette; bundle budget + Vitest green |
| Gate 3 | 2026-12-13/14 | Marketplace, My Agents, Agent Creation, Documents, RAG redesigned; Journeys A + E verified; dropzone D-12 fixed |
| Gate 4 | 2026-12-14 | Execution/Collaboration/Schedules (+detail pages); Journeys C + D strict 7/7; coordinator SQL-mangling hacks removed |
| Gate 5 | 2026-12-14 | Catalogue consolidation (nav 23→19; Marketplace `Agents\|Skills`, API Marketplace `Discover\|Provider inventory\|Tools`); provider detail 14/14, tabs 36/36, Journey B keyless 14/14, `/registries` alias (R-04 fixed) |
| Gate 6 | 2026-12-14 | Distinct ops hierarchies (G6-1), groundedness scoring D-11 (G6-2, `tests/test_groundedness.py` 9/9), one config shell (G6-3), Approvals/Help/Docs in shell (G6-4), Journey F 19/19 (G6-5); evidence `gate6-shell/` 40/40 |
| Gate 7 | 2026-12-14 | **CLOSED** — full pytest 1,210 passed/1 skipped/0 failed, visual 20/20 (`DIFF_LIMIT` untouched), Vitest 155, JS 41/41, budget OK, resolutions 18/18, Groq live `GROQ_OK`, Journeys A–F + J sealed, diffstat + evidence pack in report §G/§I |

## Final seal (Gate 7)

**Automated suites (final code)**

- Full pytest (**115 files / 1,211 tests** excl. visual): **1,210 passed, 1 skipped
  (`test_visual.py` auto-skip), 0 failed, exit 0** — `qa-browser/g7-pytest.log`;
  sealed in `FINAL_PRODUCT_VERIFICATION_REPORT.md` §F, `COMPREHENSIVE_PRODUCT_GAP_REPORT.md` §15.4.
- Visual Playwright (`RUN_VISUAL=1`, `DIFF_LIMIT = 0.006` unchanged): **20 snapshots passed,
  exit 0** — only the 8 non-frozen snapshots whose baselines predated the Gate 5/6 redesign were
  refreshed (Marketplace tabs, config-shell rail); `dashboard-*`/`monitor-*` baselines byte-untouched.
- Frontend Vitest: **12 files / 155 tests passed** (rerun 2026-12-14 on final code).
- JS syntax sweep: **41 files, 0 failures**; `python -m compileall -q app tests run_fresh_pytest.py`
  exit 0; bundle budget **OK** (CSS 210,635 B raw / 36,755 B gzip; JS 232,504 B / 60,600 B).
- Immutable gates verified unmodified vs HEAD: `scripts/check_bundle_budget.py`,
  `tests/test_visual.py` (`DIFF_LIMIT = 0.006`), CSP `script-src 'self'`,
  `pages.css` `!important` count 540 (baseline 614), zero `style="` attributes in `app.js`.

**Browser / resolution matrix**

- Gate 7 resolutions: `gate7-resolutions/` **18/18** — 1366×768 / 1440×900 / 1536×864 / 1920×1080
  × 26 pages: no horizontal overflow, no clipping, no sidebar overlap, hover changes nav style,
  keyboard focus ring visible, reduced-motion zeroes animation/transition.
- Journeys: A 8/8 · B keyless 14/14 · C+D strict 7/7 · E 3/3 · F 19/19 · **J (final answers) 18/18**.
- Groq live evidence: `gate7-groq-evidence.json` — provider `groq`, model `qwen/qwen3.8-27b`,
  `GROQ_OK`, 2,349 ms; key presence recorded as booleans only (no key material).
- Evidence pack: `qa-browser/` **349 PNGs + 65 JSONs** (root 150 + 49; gate dirs 199 + 16;
  `ui-before/` 23 vs `ui-after/` 26; manual tour 17).

**Files changed (working tree, no commit made)**

- 92 changed paths: **74 modified** (`74 files changed, 4959 insertions(+), 1682 deletions(-)`) +
  **18 new/untracked** (13 docs, `run_fresh_pytest.py`, `app/evaluation/groundedness.py`,
  3 new test files).

**Outstanding TODO (carried, not closed by this seal)**

- Blocked externals: credentialed API legs, external A2A success path, NVIDIA proposal→promotion,
  gateway workers (0/0).
- Known defects: D-01 `llm_review` None · D-02 transient `/messages` 404 · D-03 discovery chips
  ranking · D-04 gibberish relevance · D-05 RAG multi-doc attribution · D-06 no member management ·
  D-07 no workflow templates · minor: `/agents/<unknown-id>` falls back to the landing page.
- Post-Gate-7 product roadmap (user vision): `FRONTEND_FULL_REDESIGN_PLAN.md` §9 — recorded, not built.
