from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from agent_bazaar.ontology.governance import OntologyGovernanceStore
from app.a2a.broker import Broker
from app.a2a.marketplace import CapabilityMarketplace, Listing
from app.agents.agent_registry import AgentRegistry, AgentSpec
from app.agents.auditor_bridge import AuditorBridge
from app.agents.client import ClientAgent
from app.agents.mapper_stub import MapperStub
from app.agents.planner import TaskPlanner
from app.baselines.b1 import B1ToolCalling
from app.baselines.b2 import B2RagOnly
from app.config import BASE_DIR, Settings
from app.core.auth import AuthManager
from app.core.cache import Cache
from app.core.circuit_breaker import CircuitBreakerRegistry
from app.core.jobs import JobManager
from app.core.llm import LLMClient
from app.core.events import ExecutionEventHub
from app.core.message_bus import MessageBus
from app.core.scheduled_runs import ScheduledRunManager
from app.core.scheduler import BackgroundScheduler
from app.core.tracing import TraceStore
from app.core.trust_registry import TrustRegistry
from app.core.webhooks import WebhookRegistry
from app.discovery.staging import StagingRegistry
from app.integration.graph_adapter import RdfToolGraph
from app.integration.mapper_adapter import KnowledgeMapper
from app.integration.ontology_bridge import KnowledgeOntology
from app.integration.runtime import KnowledgeLayer, build_knowledge_layer
from app.knowledge.graph import ToolKnowledgeGraph
from app.knowledge.ontology import Ontology
from app.knowledge.retrieval import GraphRAGRetriever
from app.mcp.manager import McpManager, McpTool
from app.mcp.registry import MCPServerRegistry
from app.platform import PlatformStore, analytics_payload
from app.providers.registry import ProviderRegistry
from src.agent_bazaar_auditor.llm_judge import LLMJudgement

log = logging.getLogger(__name__)


@dataclass
class AppServices:
    settings: Settings
    cache: Cache
    traces: TraceStore
    trust: TrustRegistry
    breakers: CircuitBreakerRegistry
    ontology: Ontology | KnowledgeOntology
    graph: ToolKnowledgeGraph | RdfToolGraph
    retriever: GraphRAGRetriever
    llm: LLMClient
    providers: ProviderRegistry
    auditor: AuditorBridge
    mapper: MapperStub | KnowledgeMapper
    planner: TaskPlanner
    bus: MessageBus
    client: ClientAgent
    b1: B1ToolCalling
    b2: B2RagOnly
    platform: PlatformStore
    knowledge: KnowledgeLayer | None = None
    mcp: MCPServerRegistry | None = None
    mcp_manager: McpManager | None = None
    auth: AuthManager | None = None
    scheduled_runs: ScheduledRunManager | None = None
    agents: AgentRegistry | None = None
    scheduler: BackgroundScheduler | None = None
    webhooks: WebhookRegistry = field(default_factory=WebhookRegistry)
    llm_judge: LLMJudgement | None = None
    jobs: JobManager = field(default_factory=JobManager)
    discovery: StagingRegistry | None = None
    ontology_governance: OntologyGovernanceStore | None = None
    marketplace: CapabilityMarketplace | None = None
    broker: Broker | None = None
    events: ExecutionEventHub | None = None

    def _integrate_discovered_providers(self) -> int:
        """Register verified discovery providers into the ProviderRegistry.

        This connects the discovery pipeline to the executable provider registry.
        Only VERIFIED providers are registered for execution.
        """
        if not self.discovery:
            return 0

        registered = 0
        for provider_def in self.discovery.verified():
            try:
                # Check if already registered
                if self.providers.by_tool(provider_def.tool_id):
                    continue

                # Create a GenericProvider for this verified definition
                from app.discovery.runtime import GenericProvider

                generic_provider = GenericProvider(
                    provider_def,
                    self.settings,
                    self.cache,
                )

                # Register with the graph and validation
                self.providers.register(generic_provider)
                registered += 1
            except Exception as e:
                logging.warning("Failed to integrate provider %s: %s", provider_def.tool_id, e)

        if registered:
            logging.info("Integrated %d verified discovery providers", registered)

        return registered

    async def start_mcp(self) -> None:
        if self.mcp is None:
            return
        entries = []
        from pathlib import Path

        candidate = self.settings.mcp_servers_file
        if not candidate.is_absolute():
            candidate = Path(__file__).resolve().parent.parent / "config" / "mcp_servers.yaml"
        if candidate.exists():
            try:
                import yaml

                data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
                servers = data.get("servers", data if isinstance(data, list) else [])
                for s in servers:
                    entries.append(s)
            except Exception:
                entries = []
        if not entries and self.settings.mcp_servers:
            for entry in self.settings.mcp_servers:
                parts = entry.split("|")
                name = parts[0].strip()
                command = parts[1].strip().split() if len(parts) > 1 else []
                entries.append({"name": name, "command": command})
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            url = entry.get("url")
            command = entry.get("command")
            if isinstance(command, str):
                command = command.split()
            env = entry.get("env") or {}
            scopes = entry.get("scopes") or entry.get("allowed_tools")
            if not url and not command:
                continue
            try:
                self.mcp.register(name, command=command, env=env, url=url, scopes=scopes)
            except Exception:
                continue
        # per-client startup
        for name in list(self.mcp.clients.keys()):
            client = self.mcp.clients[name]
            try:
                await client.start()
            except Exception:
                continue
        from app.mcp.adapter import MCPToolProvider, mcp_tool_to_spec

        try:
            tools = await self.mcp.discover_tools()
        except Exception:
            tools = []
        for tool in tools:
            server = tool.get("_server", "")
            try:
                spec = mcp_tool_to_spec(server, tool)
            except Exception:
                continue
            try:
                self.graph.add(spec)
            except Exception:
                continue
            provider = MCPToolProvider(spec, self.settings, self.cache, self.mcp, server, tool.get("name", ""))
            try:
                self.providers.register(provider)
            except Exception:
                pass
        try:
            self.retriever.rebuild()
        except Exception:
            pass

    def export_graph(self) -> bool:
        trust = {item["provider_id"]: item for item in self.trust.all()}
        return self.graph.export_turtle(self.settings.runtime_dir / "knowledge_graph.ttl", trust=trust)

    def export_graph_jsonld(self) -> bool:
        trust = {item["provider_id"]: item for item in self.trust.all()}
        path = self.settings.runtime_dir / "knowledge_graph.jsonld"
        exporter = getattr(self.graph, "export_jsonld", None)
        if callable(exporter):
            try:
                return bool(exporter(path, trust=trust))
            except TypeError:
                return bool(exporter(path))
        return False

    def monitoring(self) -> dict[str, Any]:
        trust_rows = {item["provider_id"]: item for item in self.trust.all()}
        tool_providers = {tool.id: tool.provider_id for tool in self.graph.all()}
        health = {
            row["provider_id"]: row
            for row in analytics_payload(
                self.traces.result_rows(limit=2000), self.trust.all(), tool_providers
            )["providers"]
        }
        providers = []
        for provider in self.providers.all():
            trust = trust_rows.get(provider.provider_id, {})
            stats = health.get(provider.provider_id, {})
            providers.append(
                {
                    "provider_id": provider.provider_id,
                    "tool_id": provider.tool_id,
                    "tool_name": provider.spec.name,
                    "capability": provider.spec.capability,
                    "execution": provider.spec.execution,
                    "trust": trust.get("score", 0.5),
                    "demoted": trust.get("demoted", False),
                    "contradictions": trust.get("contradictions", 0),
                    "calls": trust.get("calls", 0),
                    "probes": trust.get("probes", 0),
                    "uptime": stats.get("uptime", 1.0),
                    "error_rate": stats.get("error_rate", 0.0),
                    "latency_p50_ms": stats.get("latency_p50_ms", 0.0),
                    "latency_p95_ms": stats.get("latency_p95_ms", 0.0),
                    "failure_mode": ("offline" if (self.settings.offline_mode or provider.offline_forced) else "live"),
                    "fail_next": provider.fail_next,
                }
            )
        return {
            "trust": self.trust.all(),
            "breakers": self.breakers.snapshot(),
            "drift_alerts": self.auditor.snapshot(),
            "auditor": self.auditor.status(),
            "providers": providers,
            "mode": "offline" if self.settings.offline_mode else "live",
        }

    def reset_demo(self) -> None:
        self.trust.reset()
        self.breakers.reset()
        self.auditor.reset()
        self.mapper.reset()
        self.providers.reset_demo()
        self.cache.clear()

    def shutdown(self) -> None:
        if self.scheduler is not None:
            try:
                self.scheduler.stop()
            except Exception:
                pass
        self.jobs.shutdown()


def build_services(settings: Settings | None = None) -> AppServices:
    resolved = settings or Settings()
    resolved.ensure_dirs()
    local_ontology = Ontology.load(resolved.ontology_file)
    local_graph = ToolKnowledgeGraph(local_ontology)
    local_mapper = MapperStub(local_graph, local_ontology)
    knowledge = None
    if resolved.knowledge_backend in ("auto", "rdf"):
        knowledge = build_knowledge_layer(
            resolved,
            local_ontology=local_ontology,
            local_graph=local_graph,
            local_mapper=local_mapper,
        )
    if knowledge is not None and resolved.knowledge_backend == "rdf":
        ontology = knowledge.ontology
        graph = knowledge.graph
        mapper = knowledge.mapper
    else:
        ontology = local_ontology
        graph = local_graph
        mapper = knowledge.mapper if knowledge is not None else local_mapper
    cache = Cache(resolved.cache_db, ttl_seconds=resolved.cache_ttl_seconds)
    traces = TraceStore(resolved.traces_db)
    platform = PlatformStore(
        resolved.platform_db,
        smtp={
            "host": resolved.smtp_host,
            "port": resolved.smtp_port,
            "user": resolved.smtp_user,
            "password": resolved.smtp_password,
            "from": resolved.smtp_from,
            "starttls": resolved.smtp_starttls,
        },
    )
    traces.recover_legacy_owners(platform.completed_task_owners())
    trust = TrustRegistry(
        resolved.trust_db,
        signal_weights=resolved.trust_signal_weights,
        demotion_threshold=resolved.trust_demotion_threshold,
        min_evidence=resolved.trust_min_evidence,
    )
    breakers = CircuitBreakerRegistry(
        failure_threshold=resolved.breaker_failure_threshold,
        cooldown_seconds=resolved.breaker_cooldown_seconds,
    )
    llm = LLMClient(resolved, cache)
    providers = ProviderRegistry(resolved, cache, graph)
    try:
        from app.providers.openapi_tool import register_openapi_operation_providers
        from app.providers.workspace_tool import register_workspace_tool

        register_openapi_operation_providers(providers, platform)
        for row in platform.workspace_tools_all():
            try:
                register_workspace_tool(providers, row)
            except Exception:
                log.exception(
                    "Failed to register workspace tool %s; continuing",
                    row.get("id") if isinstance(row, dict) else type(row).__name__,
                )
                continue
    except Exception:
        log.exception(
            "OpenAPI/workspace tool registration failed; continuing startup without them"
        )
    scheduled_runs = ScheduledRunManager(resolved.runtime_dir / 'scheduled_runs.db')
    scheduler = BackgroundScheduler(resolved.scheduler_interval_seconds)
    scheduled_run_state = {"services": None}
    def _run_scheduled() -> None:
        if scheduled_run_state["services"] is not None:
            import asyncio

            asyncio.run(scheduled_runs.execute_due(scheduled_run_state["services"]))

    scheduler.register(_run_scheduled)
    # The auditor judge protocol is synchronous (complete_json); the app
    # LLMClient is async-only, so Groq powers planning/reflection while the
    # auditor keeps its fast deterministic evidence judge. Wrapping the async
    # client in the sync judge would add a blocking LLM call per claim.
    llm_judge = LLMJudgement(llm) if llm.enabled and hasattr(llm, "complete_json") else None
    auth = AuthManager(resolved.auth_db, secret=resolved.secret_key)
    mcp = McpManager(resolved)
    def _synonym_provider() -> dict[str, str]:
        if knowledge is None or getattr(knowledge, "store", None) is None:
            return {}
        out: dict[str, str] = {}
        for concept in knowledge.store.list_concepts():
            local = str(concept.iri).rsplit("#", 1)[-1] if getattr(concept, "iri", "") else concept.label
            for alias in getattr(concept, "aliases", []) or []:
                key = str(alias).strip().lower()
                if key:
                    out[key] = f"{local} {concept.label}"
        return out

    retriever = GraphRAGRetriever(
        graph,
        top_k=resolved.ranking_top_k,
        expansion=resolved.graph_expansion,
        synonym_provider=_synonym_provider,
    )
    auditor = AuditorBridge(
        graph,
        trust,
        resolved.auditor_dir,
        live=resolved.auditor_live,
        persist=resolved.auditor_persist,
        llm_judge=llm_judge,
        breakers=breakers,
    )
    planner = TaskPlanner(ontology, llm, resolved)
    bus = MessageBus(traces)
    events_hub = ExecutionEventHub()

    async def _forward_execution_message(message):
        events_hub.publish_from_message(message)

    bus.subscribe("*", _forward_execution_message)
    client = ClientAgent(
        resolved,
        ontology,
        graph,
        retriever,
        trust,
        breakers,
        providers,
        auditor,
        planner,
        bus,
        traces,
        mapper=mapper,
    )
    b1 = B1ToolCalling(resolved, graph, providers, planner, llm)
    b2 = B2RagOnly(resolved, graph, providers, planner, llm)
    from app.discovery.staging import StagingRegistry as _StagingRegistry

    mcp_registry = MCPServerRegistry()
    discovery_registry = _StagingRegistry(
        staging_dir=resolved.runtime_dir / "discovery" / "staging",
        specs_dir=BASE_DIR / "data" / "specs",
        overrides_path=BASE_DIR / "data" / "overrides" / "pricing.yaml",
    )
    services = AppServices(
        settings=resolved,
        cache=cache,
        traces=traces,
        trust=trust,
        breakers=breakers,
        ontology=ontology,
        graph=graph,
        retriever=retriever,
        llm=llm,
        llm_judge=llm_judge,
        providers=providers,
        auditor=auditor,
        mapper=mapper,
        planner=planner,
        bus=bus,
        events=events_hub,
        client=client,
        b1=b1,
        b2=b2,
        platform=platform,
        knowledge=knowledge,
        mcp=mcp_registry,
        mcp_manager=mcp,
        auth=auth,
        scheduled_runs=scheduled_runs,
        scheduler=scheduler,
        discovery=discovery_registry,
        ontology_governance=OntologyGovernanceStore(resolved.runtime_dir / "ontology_governance" / "ledger.json"),
    )
    scheduled_run_state["services"] = services

    # Expose the executable provider catalogue through the local MCP server so
    # the /api/mcp endpoints and JSON-RPC bridge can list and call tools.
    local_tools: list[McpTool] = []
    for provider in providers.all():

        def handler(arguments: dict[str, Any], provider=provider) -> dict[str, Any]:
            import asyncio

            async def _call() -> dict[str, Any]:
                response = await provider.call(arguments or {}, correlation_id="mcp")
                return {
                    "status": response.status,
                    "data": response.data,
                    "latency_ms": response.latency_ms,
                    "cached": response.cached,
                    "source": response.source,
                }

            return asyncio.run(_call())

        local_tools.append(
            McpTool(
                server_id="local",
                name=provider.tool_id,
                description=provider.spec.description,
                input_schema={"type": "object", "properties": {}},
                handler=handler,
            )
        )
    mcp.register_local_tools(local_tools)

    def _op_planner(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        if not task.strip():
            raise ValueError("task is required")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            subgoals, warnings = asyncio.run(services.planner.decompose(task))
        else:
            # Inside a running loop (Broker via HTTP): deterministic path,
            # which is the same first stage decompose() always tries.
            subgoals = services.planner._deterministic(task)  # noqa: SLF001
            warnings = []
        return {"subgoals": [s.model_dump(mode="json") for s in subgoals], "warnings": warnings}

    def _op_retriever(payload: dict[str, Any]) -> dict[str, Any]:
        query = str(payload.get("query") or payload.get("task") or "")
        if not query.strip():
            raise ValueError("query is required")
        matches = services.retriever.search(
            query,
            top_k=max(1, min(int(payload.get("limit") or 8), 25)),
            capability=str(payload["capability"]) if payload.get("capability") else None,
        )
        return {
            "tools": [
                {
                    "tool_id": tool.id,
                    "name": tool.name,
                    "provider_id": tool.provider_id,
                    "capability": tool.capability,
                    "relevance": round(score, 4),
                    "reasons": reasons,
                }
                for tool, score, reasons in matches
            ]
        }

    def _op_verifier(payload: dict[str, Any]) -> dict[str, Any]:
        tool_id = str(payload.get("tool_id") or "")
        if not tool_id:
            raise ValueError("tool_id is required")
        return {"verification": services.auditor.verify_tool(tool_id)}

    def _op_executor(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        capability = str(payload.get("capability") or "")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            if task:
                result = asyncio.run(services.client.run(task))
                return {"mode": "executed", "result": result.model_dump(mode="json")}
        if capability:
            return {"mode": "selected", "selection": services.providers.select_provider(capability)}
        if task:
            return {"mode": "selected", "selection": {"task": task, "note": "async context: call run_task to execute"}}
        raise ValueError("task or capability is required")

    def _op_synthesizer(payload: dict[str, Any]) -> dict[str, Any]:
        raw = payload.get("results") or payload.get("result") or payload.get("parts") or []
        if isinstance(raw, (str, dict)):
            raw = [raw]
        texts: list[str] = []
        for item in raw if isinstance(raw, list) else []:
            if isinstance(item, dict):
                text = item.get("answer") or item.get("result") or item.get("text") or ""
                if isinstance(text, dict):
                    text = text.get("result") or text.get("answer") or ""
                text = str(text)
            else:
                text = str(item)
            text = text.strip()
            if text and text not in texts:
                texts.append(text)
        return {"answer": "\n\n".join(texts), "sources": len(texts)}

    def _op_repair(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        error = str(payload.get("error") or "")
        try:
            subgoals = services.planner._deterministic(task) if task else []  # noqa: SLF001
        except Exception:
            subgoals = []
        candidates: list[str] = []
        if task:
            candidates = [tool.id for tool, _s, _r in services.retriever.search(task, top_k=5)]
        return {
            "strategy": "replan" if (subgoals or candidates) else "none",
            "error": error,
            "subgoals": [s.model_dump(mode="json") for s in subgoals],
            "candidates": candidates,
        }

    def _op_trust(payload: dict[str, Any]) -> dict[str, Any]:
        provider_id = str(payload.get("provider_id") or "")
        capability = str(payload["capability"]) if payload.get("capability") else None
        if provider_id:
            return {"trust": services.trust.get(provider_id, capability)}
        rows = services.trust.all()
        if capability:
            rows = [r for r in rows if capability in str(r.get("capabilities") or "")]
        return {"providers": rows}

    def _op_drift(payload: dict[str, Any]) -> dict[str, Any]:
        tool_id = str(payload.get("tool_id") or "")
        if tool_id:
            return {"drift": services.auditor.monitor_tool(tool_id)}
        return {"alerts": services.auditor.snapshot()}

    def _run_specialist_sync(
        task: str,
        allowed_tool_ids: list[str],
        document_ids: list[str] | None = None,
        context: str = "",
    ) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            result = await services.client.run(
                task,
                document_ids=document_ids or [],
                allowed_tool_ids=allowed_tool_ids,
                context=context,
            )
            return result.model_dump(mode="json")

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-specialist") as pool:
            return pool.submit(asyncio.run, _run()).result(timeout=300)

    def _op_research_agent(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        if not task:
            raise ValueError("task is required")
        return _run_specialist_sync(
            task,
            ["arxiv-search", "semanticscholar-search", "openalex-search", "crossref-works", "wikipedia-summary", "wikidata-search"],
            context=str(payload.get("context") or ""),
        )

    def _op_data_agent(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        if not task:
            raise ValueError("task is required")
        return _run_specialist_sync(
            task, ["university-sql", "data-transform"], context=str(payload.get("context") or "")
        )

    def _op_api_agent(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        if not task:
            raise ValueError("task is required")
        return _run_specialist_sync(
            task,
            ["github-search", "stackexchange-search", "rss-feed", "email-validate", "data-transform"],
            context=str(payload.get("context") or ""),
        )

    def _op_document_agent(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        document_ids = [str(item) for item in (payload.get("document_ids") or [])]
        if not task:
            raise ValueError("task is required")
        if not document_ids:
            raise ValueError("document_ids are required")
        return _run_specialist_sync(
            task, ["document-qa"], document_ids, context=str(payload.get("context") or "")
        )

    def _op_code_agent(payload: dict[str, Any]) -> dict[str, Any]:
        task = str(payload.get("task") or "")
        if not task:
            raise ValueError("task is required")
        return _run_specialist_sync(
            task, ["code-workspace"], context=str(payload.get("context") or "")
        )

    agent_registry = AgentRegistry()
    agent_registry.register(AgentSpec("planner", "plan", "Decompose a task into sub-goals", _op_planner))
    agent_registry.register(AgentSpec("retriever", "retrieve", "Retrieve candidate tools", _op_retriever))
    agent_registry.register(AgentSpec("verifier", "verify", "Verify tool claims", _op_verifier))
    agent_registry.register(AgentSpec("executor", "execute", "Execute provider calls", _op_executor))
    agent_registry.register(AgentSpec("synthesizer", "synthesize", "Synthesize final answers", _op_synthesizer))
    agent_registry.register(AgentSpec("repair", "repair", "Repair failed tool chains", _op_repair))
    agent_registry.register(AgentSpec("trust", "trust", "Update trust scores", _op_trust))
    agent_registry.register(AgentSpec("drift", "drift", "Detect schema drift", _op_drift))
    agent_registry.register(
        AgentSpec(
            "research-agent",
            "Research",
            "Search academic and reference sources and synthesize evidence",
            _op_research_agent,
        )
    )
    agent_registry.register(
        AgentSpec(
            "data-analyst-agent",
            "DataAnalysis",
            "Query and transform structured data",
            _op_data_agent,
        )
    )
    agent_registry.register(
        AgentSpec(
            "api-integration-agent",
            "APIIntegration",
            "Discover and execute approved API-backed tools",
            _op_api_agent,
        )
    )
    agent_registry.register(
        AgentSpec(
            "document-intelligence-agent",
            "DocumentIntelligence",
            "Retrieve and cite selected workspace documents",
            _op_document_agent,
        )
    )
    agent_registry.register(
        AgentSpec(
            "code-agent",
            "Programming",
            "Analyze, modify and test code in an explicitly selected workspace",
            _op_code_agent,
        )
    )
    services.agents = agent_registry
    services.broker = Broker(agent_registry)
    # The top-level Client Agent routes multi-specialist plans through this broker.
    client.broker = services.broker
    marketplace = CapabilityMarketplace(services.broker)
    _trust_rows = {r["provider_id"]: r for r in services.trust.all()}
    for _entry in services.providers.status():
        _pid = _entry.get("provider_id")
        _cap = _entry.get("capability")
        if not _pid or not _cap:
            continue
        _trow = _trust_rows.get(_pid)
        _evidence = [
            str(c.get("text") or "")[:60]
            for c in (_entry.get("claims") or [])
            if isinstance(c, dict) and c.get("text")
        ][:5]
        marketplace.list(
            Listing(
                provider=_pid,
                capability=str(_cap),
                description=str(_entry.get("tool_name") or ""),
                trust=float(_trow["score"]) if _trow else 0.0,
                evidence=_evidence,
                kind="tool",
            )
        )
    services.marketplace = marketplace

    services.export_graph()
    services.export_graph_jsonld()

    # Integrate any verified discovery providers
    if services.discovery:
        services._integrate_discovered_providers()

    return services
