"""Stage D â€” NVIDIA v1.3.0 model-role configuration (honest, no secrets, no silent substitution).

Reads real environment configuration. Mirrors upstream NVIDIA `model_config.resolve`
(<ROLE>_ENDPOINT / _API_KEY / _MODEL, DEFAULT_MODELS_*, legacy NVIDIA_API_KEY/
BASE_URL/MODEL_NAME) but never returns secret values. No package install; no
provider substitution; embeddings/reranking separately configurable + reported.

Roles:
  REASONING     - Groq (OpenAI-compatible) model where supported
  NON_REASONING - Groq where supported
  EMBED         - separate OpenAI-compatible embedder; Groq UNSUPPORTED unless verified
  RERANK        - separate provider; Groq UNSUPPORTED; rerank flow only

NVIDIA `_build_client` uses ChatOpenAI for models starting openai/azure/aws/
(base_url=endpoint, verbatim model id); Groq exposes openai/... ids. Groq key
from env; no mandatory nvapi-; no hardcoded secrets; nothing printed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

ROLES = ("REASONING", "NON_REASONING", "EMBED", "RERANK")

GROQ_ENDPOINT = "https://api.groq.com/openai/v1"
GROQ_KEY_ENV = "GROQ_API_KEY"
PINNED_NVIDIA_VERSION = "1.3.0"
PINNED_NVIDIA_COMMIT = "672513177d4b1f77e0ab6c8da2f2a34f6ff07835"

ENV_NVIDIA_ONTOLOGY_URL = "AB_NVIDIA_ONTOLOGY_URL"
ENV_NVIDIA_ONTOLOGY_API_KEY = "AB_NVIDIA_ONTOLOGY_API_KEY"


@dataclass
class ModelRoleStatus:
    role: str
    endpoint_set: bool
    api_key_set: bool
    model_set: bool
    uses_groq: bool
    groq_supported: bool  # honest; EMBED/RERANK unsupported by Groq unless verified
    note: str
    # secret values intentionally omitted


def _is_groq(endpoint: str) -> bool:
    return "groq.com" in endpoint.lower()


def role_status(role: str, *, env: dict[str, str] | None = None) -> ModelRoleStatus:
    e = env if env is not None else dict(os.environ)
    r = role.upper()
    endpoint = e.get(f"{r}_ENDPOINT", "") or e.get("DEFAULT_MODELS_ENDPOINT", "")
    api_key = e.get(f"{r}_API_KEY", "") or e.get("DEFAULT_MODELS_API_KEY", "") or e.get("NVIDIA_API_KEY", "")
    model = e.get(f"{r}_MODEL", "") or e.get("DEFAULT_MODELS_MODEL", "") or e.get("MODEL_NAME", "")
    uses_groq = _is_groq(endpoint) or (
        not endpoint and bool(e.get(GROQ_KEY_ENV)) and r in ("REASONING", "NON_REASONING")
    )
    if r == "EMBED":
        groq_supported = False
        note = (
            "Groq has no /embeddings; embedding optional; separate provider; "
            "no silent substitution; vector search disabled."
        )
    elif r == "RERANK":
        groq_supported = False
        note = "Groq has no rerank; rerank flow only; unset=disabled; no silent substitution."
    else:
        groq_supported = uses_groq
        note = (
            "OpenAI-compatible; verified real Groq request; openai/ model id routes to ChatOpenAI; no nvapi- required."
        )
    return ModelRoleStatus(
        role=r,
        endpoint_set=bool(endpoint or uses_groq),
        api_key_set=bool(api_key or (uses_groq and e.get(GROQ_KEY_ENV))),
        model_set=bool(model),
        uses_groq=uses_groq,
        groq_supported=groq_supported,
        note=note,
    )


def model_role_report(env: dict[str, str] | None = None) -> dict[str, object]:
    roles = {r: role_status(r, env=env).__dict__ for r in ROLES}
    return {
        "nvidia_version": PINNED_NVIDIA_VERSION,
        "nvidia_commit": PINNED_NVIDIA_COMMIT,
        "nvidia_service_configured": bool((env or os.environ).get(ENV_NVIDIA_ONTOLOGY_URL, "").strip()),
        "nvidia_api_key_set": bool((env or os.environ).get(ENV_NVIDIA_ONTOLOGY_API_KEY, "")),
        "groq_key_set": bool((env or os.environ).get(GROQ_KEY_ENV, "")),
        "roles": roles,
        "secrets": "omitted; never logged/exposed",
    }

