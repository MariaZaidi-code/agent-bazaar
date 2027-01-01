# AgentOps Runbook (Lec 14)

## Observability
- Metrics: `/metrics` (Prometheus), request counters/latency, task metrics (latency, tokens, est. cost).
- Traces: task trace events and workflow step records.
- Logs: structured app logs/audit events.

## Monitoring
- `/api/monitoring` for service health/signals.
- Trust/drift/verification records in Trust Center.
- Evaluation runs for regression checks.

## Failure handling / incident response
1. Detect: failed task/workflow, 5xx spike, drift alert, or trust drop.
2. Triage: inspect execution trace, failing tool/provider, audit log.
3. Mitigate: disable/circuit-break provider, reroute/substitute tool, rollback agent version.
4. Recover: rerun failed task/workflow; verify with evaluation smoke suite.
5. Record: audit entry + incident note in report.

## Rollback
- Agent versions support publish/rollback (new draft copy promoted).
- Workflow definitions versioned by stored config; redeploy previous config.
- Git revert for code-level rollback.

## Scalability / cost controls
- Stateless API + worker-friendly design; rate limits; caching.
- Cost guardrails: max tokens/steps, tool allowlists, budget estimates in analytics.
- Use repeated-trial evaluation before promoting prompt/model changes.
