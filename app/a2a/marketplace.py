"""Phase 10 — capability marketplace + task routing (retrieval/evidence-aware).

A lightweight in-process marketplace over agents/tools. `match` returns ranked
listings by capability + trust + evidence; `route` delegates to the Phase-8
`Broker`. NVIDIA-derived capabilities may be listed but remain governed
(approved) proposals; this does NOT bypass KgStore/SHACL/trust. No external
service; no KG writes here. Retrieval keeps evidence with each result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.a2a.broker import Broker
from app.a2a.messages import A2AMessage, A2ATask


@dataclass
class Listing:
    provider: str
    capability: str
    description: str = ""
    trust: float = 0.0  # AgentBazaar trust score [0,1]; not invented
    evidence: list[str] = field(default_factory=list)  # provenance refs
    kind: str = "agent"  # "agent" | "tool"


@dataclass
class Match:
    listing: Listing
    score: float
    reasons: list[str]


class CapabilityMarketplace:
    def __init__(self, broker: Broker | None = None) -> None:
        self._listings: dict[str, Listing] = {}
        self.broker = broker

    def list(self, listing: Listing) -> None:
        self._listings[f"{listing.provider}::{listing.capability}"] = listing

    def listings(self) -> list[Listing]:
        return list(self._listings.values())

    def match(self, capability: str, *, min_trust: float = 0.0, require_evidence: bool = False) -> list[Match]:
        """Ranked match; trust + evidence honest; never fabricates providers."""
        matches: list[Match] = []
        cap = capability.strip().lower()
        for listing in self._listings.values():
            if listing.capability.strip().lower() != cap:
                continue
            if listing.trust < min_trust:
                continue
            if require_evidence and not listing.evidence:
                continue
            reasons = []
            score = listing.trust
            if listing.evidence:
                score += 0.01 * min(len(listing.evidence), 10)
                reasons.append(f"{len(listing.evidence)} evidence ref(s)")
            else:
                reasons.append("no evidence")
            reasons.append(f"trust={listing.trust}")
            matches.append(Match(listing=listing, score=round(score, 4), reasons=reasons))
        matches.sort(key=lambda m: m.score, reverse=True)
        return matches

    def route(self, task: A2ATask) -> A2AMessage:
        """Route a task: prefer named recipient; else best match by capability."""
        if self.broker is None:
            raise RuntimeError("no broker configured")
        if task.recipient is None:
            best = self.match(task.capability)
            if best:
                task = task.model_copy(update={"recipient": best[0].listing.provider})
        return self.broker.route(task)


def marketplace_listings_from_capabilities(
    provider: str, capabilities: list[str], *, trust: float = 0.0, evidence: list[str] | None = None
) -> list[Listing]:
    return [Listing(provider=provider, capability=c, trust=trust, evidence=list(evidence or [])) for c in capabilities]
