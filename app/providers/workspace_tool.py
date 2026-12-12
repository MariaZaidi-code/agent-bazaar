from __future__ import annotations

from typing import Any

from app.providers.base import BaseProvider, ProviderResponse
from app.schemas import ToolSpec

SPEC_ID_PREFIX = "wst_"


def build_workspace_spec(row: dict[str, Any], operation: ToolSpec) -> ToolSpec:
    """Derive a workspace tool spec from the operation it wraps.

    The workspace tool inherits the operation's capability and input/output
    schema so planners, agents and workflows treat it exactly like the
    underlying operation while keeping its own identity.
    """
    return ToolSpec(
        id=str(row["tool_id"]),
        name=str(row.get("name") or operation.name),
        provider_id=f"workspace-{row['tool_id']}",
        description=str(row.get("description") or f"Workspace tool wrapping {operation.name}."),
        capability=operation.capability,
        base_url=operation.base_url,
        spec_url=operation.spec_url,
        inputs=list(operation.inputs),
        outputs=list(operation.outputs),
        claims=list(operation.claims),
        keywords=sorted({*operation.keywords, "workspace"}),
        docs_url=operation.docs_url,
        price=operation.price,
        pricing_tier=operation.pricing_tier,
        access_requirement=operation.access_requirement,
        licence=operation.licence,
        is_executable=True,
        probe_eligible=False,
        execution=operation.execution,
        tags=sorted({*operation.tags, "workspace"}),
    )


class WorkspaceToolProvider(BaseProvider):
    """Execute a workspace-created tool by delegating to its operation provider.

    Parameters passed at call time are merged over the tool's saved defaults,
    then handed to the operation provider's normal ``call`` path so caching,
    offline fixtures, breaker handling and honest source labelling behave
    exactly as they do for the original operation.
    """

    def __init__(
        self,
        spec: ToolSpec,
        settings: Any,
        cache: Any,
        operation: BaseProvider,
        default_params: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(spec, settings, cache)
        self.operation = operation
        self.default_params: dict[str, Any] = dict(default_params or {})

    def status(self) -> dict[str, Any]:
        data = super().status()
        data["operation_tool_id"] = self.operation.tool_id
        data["workspace_tool"] = True
        return data

    def _merged(self, params: dict[str, Any] | None) -> dict[str, Any]:
        return {**self.default_params, **(params or {})}

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        return await self.operation.execute(self._merged(params))

    async def offline(self, params: dict[str, Any]) -> dict[str, Any]:
        return await self.operation.offline(self._merged(params))

    async def _call(
        self,
        params: dict[str, Any],
        correlation_id: str = "",
    ) -> ProviderResponse:
        return await self.operation.call(
            self._merged(params), correlation_id=correlation_id or f"workspace:{self.tool_id}"
        )


def register_workspace_tool(providers: Any, row: dict[str, Any]) -> WorkspaceToolProvider | None:
    """Register a persisted workspace tool on the live provider registry.

    Returns None when the wrapped operation is not executable (for example
    its provider failed to build); callers surface that honestly instead of
    pretending the tool works.
    """
    operation = providers.by_tool(str(row.get("operation_tool_id", "")))
    if operation is None:
        return None
    spec = build_workspace_spec(row, operation.spec)
    provider = WorkspaceToolProvider(
        spec,
        providers.settings,
        providers.cache,
        operation,
        row.get("default_params") or {},
    )
    providers.register(provider)
    return provider


def unregister_workspace_tool(providers: Any, graph: Any, tool_id: str) -> bool:
    provider = providers.by_tool(tool_id)
    if provider is None:
        return False
    provider_id = provider.provider_id
    providers.providers_by_tool.pop(tool_id, None)
    providers.providers.pop(provider_id, None)
    providers.validation.pop(tool_id, None)
    remover = getattr(graph, "remove", None)
    if callable(remover):
        remover(tool_id)
    return True
