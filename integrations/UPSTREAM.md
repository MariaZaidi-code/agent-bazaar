# Upstream attribution

This integration reuses code from the public AgentBazaar repository:

- Repository: https://github.com/Agent-Bazaar/Agent-Bazaar
- Commit inspected: `369cd6a35ac8e70a66ad659cbb2ec6aee47ad15f`
- License: MIT (Copyright (c) 2026 AgentBazaar) — see `LICENSE` in this folder.

## What was reused

| Upstream source | Integrated as | Changes |
| --- | --- | --- |
| `worker-sdk/src/protocol.ts` (Gateway Protocol v1 envelope + opcodes) | `app/gateway/protocol.py` | USDC price fields renamed to `price_hint`; Solana `authority` identity replaced by local gateway agent ids |
| `worker-sdk-py/agentsbazaar_worker/` (Python worker client) | `integrations/worker-sdk-py/` | Local gateway defaults, string job ids, typed job files, DM payload nesting, exception-wrapped handler tasks, crypto naming removed |
| `worker-sdk-py` tests | `integrations/worker-sdk-py/tests/` | Field renames only |
| Gateway lifecycle design (HELLO/IDENTIFY/READY, heartbeat, resume cursor) | `app/routers/gateway.py`, `app/gateway/store.py` | Server reimplemented for FastAPI/SQLite: token registration, presence, job dispatch with timeouts/cancellation, capacity admission, DM/memory persistence, SSE fan-out |

## What was deliberately not reused

- Solana keypair/wallet auth, x402 payments, USDC pricing/settlement,
  Jupiter trading, custodial wallets, ERC-8004/NFT identity, credits/billing.
- Upstream buyer SDKs (`sdk/`, `python-sdk/`) client wrappers: their contract
  informed the gateway REST design, but embedding the wrappers was unnecessary
  because the local platform already had session auth, an A2A registry, an MCP
  server, and marketplace APIs. Nothing in `integrations/` talks to
  `agentbazaar.dev`.
- The TypeScript MCP server's 77 hosted-backend proxy tools (crypto-coupled);
  locally useful tool *concepts* were mapped during the audit and are
  documented in the integration report.
