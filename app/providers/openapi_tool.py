"""OpenAPI operation provider (integration E).

A converted OpenAPI operation becomes a normal AgentBazaar tool in two layers:

* ``OpenApiOperationProvider`` (this module) — the *operation* provider. It
  executes one parsed operation against the API's server, applying the
  per-spec credential (``api_keys`` provider ``openapi:{spec_id}``, encrypted
  at rest, decrypted server-side per call). Its ``_call`` override replaces
  the BaseProvider fixture-fallback: OpenAPI tools have no deterministic
  fixture, so live failures and offline mode are reported honestly instead of
  being masked as fixture successes.
* a ``workspace_tools`` row wrapping it (Scenario C mechanism) — the identity
  users/agents/workflows actually reference.

Operation identity: ``openapi:{spec_id}:{operation_id}`` (spec ids contain no
colons, so the split is unambiguous). Operation providers are (re)built at
startup for every converted operation referenced by a workspace tool, and
immediately at conversion time.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from app.openapi_ingest import OpenApiError, execute_operation
from app.providers.base import BaseProvider, ProviderResponse
from app.schemas import ConceptSpec, ToolSpec

__all__ = [
    "OPERATION_TOOL_PREFIX",
    "OpenApiOperationProvider",
    "build_operation_provider",
    "map_operation_capability",
    "operation_tool_id",
    "parse_operation_tool_id",
    "register_openapi_operation_providers",
]

OPERATION_TOOL_PREFIX = "openapi:"
_DATATYPE_MAP = {
    "string": "string",
    "integer": "number",
    "number": "number",
    "boolean": "string",
    "array": "array",
    "object": "object",
}


def operation_tool_id(spec_id: str, operation_id: str) -> str:
    return f"{OPERATION_TOOL_PREFIX}{spec_id}:{operation_id}"


def _concept_tokens(text: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text or "")
    return {token.lower() for token in re.split(r"[^a-zA-Z0-9]+", spaced) if token}


# "get"-only overlaps are meaningless (nearly every capability starts with a
# verb); version noise ("v1") and function words carry no semantics either.
_MAPPING_STOPWORDS = {"get", "v1", "v2", "v3", "api", "the", "for", "and", "of", "a", "an"}


def map_operation_capability(operation: dict[str, Any], known_capabilities: Any) -> str:
    """Map an OpenAPI operation to the closest known ontology capability concept.

    Deterministic token overlap between the operation's id/summary/path/
    parameter names and known capability concept names. Returns the
    operation_id itself when nothing matches (honestly unmapped) — the
    planner only discovers converted operations whose capability aligns with
    an ontology concept, exactly like native provider tools.
    """
    op_id = str(operation.get("operation_id") or "")
    tokens = _concept_tokens(op_id) | _concept_tokens(str(operation.get("summary") or "")) | _concept_tokens(
        str(operation.get("path") or "")
    )
    for param in operation.get("parameters") or []:
        tokens |= _concept_tokens(str(param.get("name") or ""))
    tokens -= _MAPPING_STOPWORDS
    best_capability, best_score = op_id, 0
    for capability in sorted({str(c) for c in (known_capabilities or []) if c}):
        score = len(tokens & (_concept_tokens(capability) - _MAPPING_STOPWORDS))
        if score > best_score:
            best_capability, best_score = capability, score
    return best_capability


def parse_operation_tool_id(value: str) -> tuple[str, str] | None:
    if not value.startswith(OPERATION_TOOL_PREFIX):
        return None
    rest = value[len(OPERATION_TOOL_PREFIX):]
    spec_id, sep, op_id = rest.partition(":")
    if not sep or not spec_id or not op_id:
        return None
    return spec_id, op_id


def _default_client_factory(timeout: float) -> Any:
    from app.a2a.sdk_client import guarded_async_http_client

    return guarded_async_http_client(timeout)


def _operation_inputs(
    operation: dict[str, Any], ontology: Any = None, capability: str = ""
) -> list[ConceptSpec]:
    """Map OpenAPI parameters onto ontology concepts (capability inputs first).

    Unmapped parameters fall back to the ontology root concept ``Entity`` —
    honest generic typing that passes validation without inventing semantics.
    """

    def _best_concept(param_name: str, candidates: list[str]) -> str:
        tokens = _concept_tokens(param_name)
        best, best_score = "", 0
        for concept in candidates:
            data = (getattr(ontology, "concepts", {}) or {}).get(concept) or {}
            haystack = _concept_tokens(concept) | _concept_tokens(str(data.get("description") or ""))
            for field in data.get("fields") or []:
                haystack |= _concept_tokens(str(field))
            score = len(tokens & haystack)
            if score > best_score:
                best, best_score = concept, score
        return best

    capability_inputs: list[str] = []
    if ontology is not None and capability:
        capability_inputs = list(((getattr(ontology, "capabilities", {}) or {}).get(capability) or {}).get("inputs") or [])
    all_concepts = sorted((getattr(ontology, "concepts", {}) or {}).keys()) if ontology is not None else []

    def _concept_for(param_name: str) -> str:
        if capability_inputs:
            picked = _best_concept(param_name, capability_inputs)
            if picked:
                return picked
        if all_concepts:
            picked = _best_concept(param_name, all_concepts)
            if picked:
                return picked
        return "Entity"

    inputs: list[ConceptSpec] = []
    for param in operation.get("parameters") or []:
        schema = param.get("schema") or {}
        param_name = str(param.get("name") or "")
        inputs.append(
            ConceptSpec(
                concept=_concept_for(param_name),
                name=param_name,
                datatype=_DATATYPE_MAP.get(str(schema.get("type") or "string"), "string"),
                required=bool(param.get("required")),
                description=str(param.get("description") or ""),
            )
        )
    body = operation.get("request_body") or {}
    if body.get("content"):
        inputs.append(
            ConceptSpec(concept=_concept_for("body"), name="body", datatype="object",
                        required=bool(body.get("required")), description="JSON request body")
        )
    return inputs


def build_operation_spec(
    spec_row: dict[str, Any],
    operation: dict[str, Any],
    capability_concepts: Any = None,
    ontology: Any = None,
) -> ToolSpec:
    spec_id = str(spec_row["spec_id"])
    op_id = str(operation["operation_id"])
    capability = map_operation_capability(operation, capability_concepts or [])
    capability_outputs: list[str] = []
    if ontology is not None:
        capability_outputs = list(
            ((getattr(ontology, "capabilities", {}) or {}).get(capability) or {}).get("outputs") or []
        )
    outputs = [
        ConceptSpec(concept=concept, name=concept.lower(), datatype="object", required=True,
                    description=f"{concept} from {op_id}")
        for concept in capability_outputs
    ] or [
        ConceptSpec(concept="Entity", name="result", datatype="object", required=True,
                    description="Parsed JSON response body (or {text} for non-JSON)")
    ]
    servers = spec_row.get("servers") or []
    base_url = str(servers[0].get("url") or "") if servers else ""
    keywords = ["openapi", str(spec_row.get("source") or ""), op_id]
    if capability != op_id:
        keywords.append(f"ontology:{capability}")
    return ToolSpec(
        id=operation_tool_id(spec_id, op_id),
        name=f"{spec_row.get('title') or 'API'} · {op_id}",
        provider_id=f"openapi-{spec_id}",
        description=str(operation.get("summary") or f"{operation.get('method')} {operation.get('path')}"),
        capability=capability,
        base_url=base_url,
        spec_url=str(spec_row.get("spec_url") or ""),
        inputs=_operation_inputs(operation, ontology, capability),
        outputs=outputs,
        keywords=keywords,
        is_executable=True,
        probe_eligible=False,
        execution="live",
        tags=["openapi", str(spec_row.get("source") or "api")],
    )


class OpenApiOperationProvider(BaseProvider):
    """Executes one OpenAPI operation with the spec's configured credential."""

    def __init__(
        self,
        spec: ToolSpec,
        settings: Any,
        cache: Any,
        platform: Any,
        spec_row: dict[str, Any],
        operation: dict[str, Any],
        *,
        client_factory: Any = None,
        timeout: float = 20.0,
    ) -> None:
        super().__init__(spec, settings, cache)
        self.platform = platform
        self.spec_row = spec_row
        self.operation = operation
        self._factory = client_factory or _default_client_factory
        self._timeout = timeout

    # -- credential resolution (server-side only; owner fallback documented) --
    def _credential_for(self, params: dict[str, Any]) -> str | None:
        user_id = params.get("_user_id") or params.get("user_id") or self.spec_row.get("owner_user_id")
        if not user_id or self.platform is None:
            return None
        return self.platform.api_key_value(str(user_id), f"openapi:{self.spec_row['spec_id']}")

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        api_key = self._credential_for(params)
        client = self._factory(self._timeout)
        try:
            result = await execute_operation(
                spec=self.spec_row,
                operation=self.operation,
                params=dict(params),
                api_key=api_key,
                client=client,
            )
        finally:
            closer = getattr(client, "aclose", None)
            if closer is not None:
                await closer()
        if not result["ok"]:
            snippet = json.dumps(result["data"], default=str)[:300]
            raise OpenApiError(
                f"{self.operation.get('method')} {self.operation.get('path')} "
                f"returned HTTP {result['status_code']}: {snippet}"
            )
        payload = result["data"]
        if isinstance(payload, dict):
            wrapped = payload
        elif isinstance(payload, list):
            wrapped = {"items": payload}
        else:
            wrapped = {"value": payload}
        data: dict[str, Any] = {"result": wrapped, "status_code": result["status_code"], "operation_id": self.operation.get("operation_id")}
        # Alias the primary ontology output name (e.g. "temperature") to the
        # same payload so schema validation and downstream bindings find it.
        if self.spec.outputs:
            primary = self.spec.outputs[0].name or "result"
            data.setdefault(primary, wrapped)
        return data

    async def offline(self, params: dict[str, Any]) -> dict[str, Any]:
        # No deterministic fixture exists for arbitrary third-party APIs;
        # claiming one would fabricate data. _call below never routes here.
        raise OpenApiError(
            "Offline mode: live OpenAPI execution is disabled and no fixture exists for this API."
        )

    async def _call(self, params: dict[str, Any], correlation_id: str = "") -> ProviderResponse:
        started = time.perf_counter()
        latency = lambda: round((time.perf_counter() - started) * 1000, 2)  # noqa: E731
        if self.fail_next > 0:
            self.fail_next -= 1
            return ProviderResponse(
                status="error",
                error="Injected provider outage for the demonstration.",
                latency_ms=latency(), source="mock", schema_valid=False,
            )
        if self.settings.offline_mode or self.offline_forced:
            return ProviderResponse(
                status="error",
                error="Offline mode: live OpenAPI execution is disabled and no fixture exists for this API.",
                latency_ms=latency(), source="openapi", schema_valid=False,
            )
        try:
            data = await self.execute(params)
        except Exception as exc:  # noqa: BLE001 - honest error, no fixture masking
            return ProviderResponse(
                status="error", error=str(exc), latency_ms=latency(), source="live", schema_valid=False,
            )
        valid, errors = self.validate_schema(data)
        return ProviderResponse(
            status="success", data=data, latency_ms=latency(), source="live",
            schema_valid=valid, schema_errors=errors,
        )


def _live_capability_concepts(providers: Any) -> list[str]:
    """Ontology capability concepts from native (non-OpenAPI) provider specs."""
    concepts: set[str] = set()
    try:
        registered = providers.all()
    except Exception:  # noqa: BLE001 - registry shape guard
        return []
    for provider in registered:
        spec = getattr(provider, "spec", None)
        if spec is None or str(getattr(spec, "provider_id", "")).startswith("openapi-"):
            continue
        capability = str(getattr(spec, "capability", "") or "")
        if capability:
            concepts.add(capability)
    return sorted(concepts)


def build_operation_provider(
    providers: Any,
    platform: Any,
    spec_row: dict[str, Any],
    operation: dict[str, Any],
    *,
    client_factory: Any = None,
    capability_concepts: Any = None,
) -> OpenApiOperationProvider:
    concepts = capability_concepts if capability_concepts is not None else _live_capability_concepts(providers)
    ontology = getattr(getattr(providers, "graph", None), "ontology", None)
    spec = build_operation_spec(spec_row, operation, concepts, ontology=ontology)
    return OpenApiOperationProvider(
        spec,
        providers.settings,
        providers.cache,
        platform,
        spec_row,
        operation,
        client_factory=client_factory,
    )


def register_openapi_operation_providers(providers: Any, platform: Any, *, client_factory: Any = None) -> int:
    """(Re)build operation providers for converted OpenAPI workspace tools."""
    registered = 0
    specs_by_id: dict[str, dict[str, Any]] = {}
    for row in platform.workspace_tools_all():
        parsed = parse_operation_tool_id(str(row.get("operation_tool_id") or ""))
        if parsed is None:
            continue
        spec_id, op_id = parsed
        if providers.by_tool(operation_tool_id(spec_id, op_id)) is not None:
            continue
        spec_row = specs_by_id.get(spec_id)
        if spec_row is None:
            spec_row = platform.api_spec(spec_id)
            if spec_row is None:
                continue
            specs_by_id[spec_id] = spec_row
        operation = next(
            (op for op in spec_row.get("operations") or [] if str(op.get("operation_id")) == op_id),
            None,
        )
        if operation is None:
            continue
        providers.register(
            build_operation_provider(providers, platform, spec_row, operation, client_factory=client_factory)
        )
        registered += 1
    return registered
