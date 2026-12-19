# Customer Support Handbook

This handbook defines how AgentBazaar support tickets are classified,
prioritised and answered. Support agents in this workspace are grounded on
this document: their replies must follow these rules and cite the section
they applied.

## 1. Ticket categories

- **Billing** — charges, invoices, refunds, subscription changes.
- **Technical** — failed executions, timeouts, errors, performance.
- **Account** — sign-in, permissions, workspace and user management.
- **Integrations** — API keys, webhooks, external registries, A2A peering.

## 2. Priority levels

- **P1 — Critical.** Production executions failing repeatedly, data loss
  suspected, or a security issue. Response target: 1 hour, escalation
  immediate.
- **P2 — High.** A core feature is unusable for the reporter, no workaround
  available. Response target: 4 business hours.
- **P3 — Normal.** Degraded behaviour with a workaround, or a question
  blocking a non-urgent task. Response target: 1 business day.
- **P4 — Low.** Cosmetic issues, feature requests, general questions.
  Response target: 3 business days.

A priority is assigned from the impact described by the reporter, not from
their tone. Enterprise-plan customers reporting repeated failures on a
schedule-critical workflow are P1 regardless of wording.

## 3. Response rules

1. Acknowledge the specific problem in the first sentence — never open with a
   generic apology alone.
2. State the category and priority you assigned and the criterion that
   applied.
3. Give the next concrete action and its owner (customer action vs. support
   action).
4. Never promise a fix time that is not backed by an existing ticket or
   status page entry; say "we will update you within the P1 target" instead.
5. If the answer requires information the handbook does not contain, say so
   explicitly instead of guessing.

## 4. Escalation ladder

1. **Tier 1 — Support agent.** Classifies, drafts the grounded reply.
2. **Tier 2 — Technical escalation.** Execution failures, timeouts, tool
   errors: attach the execution ID and the failing step.
3. **Tier 3 — Platform on-call.** Suspected data loss, security issues,
   multi-workspace outages: escalate immediately after classification as P1.
4. **Account escalation.** Contract, billing disputes and enterprise SLA
   claims go to the account owner with the ticket history attached.

Every escalation must carry: original ticket, assigned category and priority,
execution IDs if any, and the reason for escalating.
