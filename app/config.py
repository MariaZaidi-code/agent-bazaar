from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AB_",
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Agent Bazaar"
    data_dir: Path = BASE_DIR / "app" / "data"
    runtime_dir: Path = BASE_DIR / "data" / "runtime"
    offline_mode: bool = False
    mcp_servers: list[str] = Field(default_factory=list)
    request_timeout_seconds: float = 15.0
    cache_ttl_seconds: int = 86_400
    seed_document: bool = True
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 120
    rate_limit_window_seconds: float = 60.0
    secret_key: str = "agent-bazaar-dev-secret"
    otel_enabled: bool = False
    sentry_dsn: str = ""
    scheduler_interval_seconds: float = 300.0
    code_workspaces_dir: Path | None = None
    code_test_timeout_seconds: int = 60
    code_max_iterations: int = 2

    knowledge_backend: str = "auto"
    knowledge_graph_file: Path = BASE_DIR / "data" / "out" / "graph.ttl"
    knowledge_ontology_file: Path = BASE_DIR / "data" / "out" / "ontology.ttl"
    vector_db_enabled: bool = False
    vector_db_provider: str = "qdrant"

    llm_provider: str = "none"
    llm_api_key: str | None = None
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    llm_timeout_seconds: float = 45.0
    reasoning_mode: str = "hybrid"
    reasoning_pattern: str = "react"  # zero_shot|one_shot|few_shot|react|cot|tot
    guardrails_enabled: bool = True
    cost_per_1k_tokens_usd: float = 0.0
    require_approval: bool = False
    ranking_top_k: int = 8
    graph_expansion: int = 3
    relevance_weight: float = 1.0
    trust_weight: float = 1.0
    contradicted_penalty: float = 0.6
    exclude_contradicted: bool = False

    pricing_policy: str = "prefer_free"
    tier_order: list[str] = Field(default_factory=lambda: ["free", "freemium", "paid", "unknown"])
    doc_quality_weight: float = 0.4
    mapping_coverage_weight: float = 0.3
    chain_fit_weight: float = 0.3
    latency_weight: float = 0.0
    freshness_weight: float = 0.0
    latency_normalizer_ms: float = 1000.0
    freshness_half_life_days: float = 30.0
    min_rating_count: int = 3
    rating_floor: float = 0.5
    require_known_licence: bool = False

    trust_signal_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "probe": 1.0,
            "call": 1.0,
            "schema": 0.5,
            "rating": 0.75,
            "contradiction": 2.0,
        }
    )
    trust_demotion_threshold: float = 0.40
    trust_min_evidence: int = 3

    breaker_failure_threshold: int = 2
    breaker_cooldown_seconds: int = 30

    auditor_live: bool = False
    auditor_persist: bool = True

    multi_agent_routing: bool = True
    use_ontology: bool = True
    use_auditor: bool = True
    use_trust: bool = True
    use_feedback: bool = True
    use_substitution: bool = True
    use_circuit_breaker: bool = True

    rate_limit_per_minute: int = 180
    session_cookie_secure: bool = True
    csrf_enabled: bool = True
    share_base_url: str = ""

    scheduler_enabled: bool = True
    schedule_poll_seconds: int = 60

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True

    @field_validator("data_dir", "runtime_dir", mode="after")
    @classmethod
    def resolve_path(cls, value: Path) -> Path:
        return value if value.is_absolute() else (BASE_DIR / value).resolve()

    @field_validator("code_workspaces_dir", mode="after")
    @classmethod
    def resolve_optional_path(cls, value: Path | None) -> Path | None:
        if value is None:
            return None
        return value if value.is_absolute() else (BASE_DIR / value).resolve()

    @model_validator(mode="after")
    def _bridge_groq_env(self) -> Settings:
        """Reuse the operator's existing GROQ_API_KEY (server-side env only).

        Rules (no new secret storage, key never leaves the process):
        * provider=groq with no AB_LLM_API_KEY -> fall back to GROQ_API_KEY.
        * provider unset (default "none"), not offline, no explicit
          AB_LLM_PROVIDER anywhere, and GROQ_API_KEY present -> groq with a
          currently served model. Explicit operator configuration always wins.
        Offline/test modes never auto-enable a network LLM.
        """
        provider = (self.llm_provider or "none").strip().lower()
        self.llm_provider = provider
        groq_key_env = (os.environ.get("GROQ_API_KEY") or "").strip() or None
        groq_key = groq_key_env
        gemini_key_env = (os.environ.get("GEMINI_API_KEY") or "").strip() or None

        def _read_env_file_value(name: str) -> str | None:
            env_path = BASE_DIR / ".env"
            if not env_path.exists():
                return None
            try:
                for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    stripped = line.strip()
                    if stripped.startswith(f"{name}="):
                        value = stripped.split("=", 1)[1].strip().strip("\"'")
                        return value or None
            except OSError:
                return None
            return None

        # Process environment wins; fall back to a filled-in .env value so the
        # key works whether it arrives as a project secret or in .env.
        if not groq_key:
            groq_key = _read_env_file_value("GROQ_API_KEY")
        gemini_key = gemini_key_env or _read_env_file_value("GEMINI_API_KEY")
        gemini_base = "https://generativelanguage.googleapis.com/v1beta/openai"

        def _apply_gemini_defaults() -> None:
            if (self.llm_model or "").strip() in {
                "",
                "meta-llama/llama-3.3-70b-instruct:free",
                "llama-3.3-70b-versatile",
            }:
                # gemini-2.5-flash is closed to new keys; this model answered
                # a real chat completion during the provider check.
                self.llm_model = "gemini-3.1-flash-lite"
            if self.llm_base_url.rstrip("/") == "https://openrouter.ai/api/v1":
                self.llm_base_url = gemini_base

        def _env_file_has(name: str) -> bool:
            env_path = BASE_DIR / ".env"
            if not env_path.exists():
                return False
            try:
                for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    stripped = line.strip()
                    if stripped.startswith(f"{name}="):
                        return True
            except OSError:
                return False
            return False

        def _apply_groq_defaults() -> None:
            if (self.llm_model or "").strip() in {
                "",
                "meta-llama/llama-3.3-70b-instruct:free",
                "llama-3.3-70b-versatile",
            }:
                self.llm_model = "qwen/qwen3.8-27b"
            if self.llm_base_url.rstrip("/") == "https://openrouter.ai/api/v1":
                self.llm_base_url = "https://api.groq.com/openai/v1"

        if provider == "groq":
            if not self.llm_api_key and groq_key:
                self.llm_api_key = groq_key
            _apply_groq_defaults()
        elif provider == "gemini":
            if not self.llm_api_key and gemini_key:
                self.llm_api_key = gemini_key
            _apply_gemini_defaults()
        elif provider in {"none", ""} and not self.offline_mode:
            explicit = "AB_LLM_PROVIDER" in os.environ or _env_file_has("AB_LLM_PROVIDER")
            if not explicit:
                # A GROQ_API_KEY exported by the process wins; otherwise a
                # GEMINI_API_KEY (env or .env) is preferred over a .env-only
                # Groq key when both are present in .env.
                if groq_key_env:
                    self.llm_provider = "groq"
                    self.llm_api_key = groq_key_env
                    _apply_groq_defaults()
                elif gemini_key:
                    self.llm_provider = "gemini"
                    self.llm_api_key = gemini_key
                    _apply_gemini_defaults()
                elif groq_key:
                    self.llm_provider = "groq"
                    self.llm_api_key = groq_key
                    _apply_groq_defaults()
        return self

    @property
    def uploads_dir(self) -> Path:
        return self.runtime_dir / "uploads"

    @property
    def auditor_dir(self) -> Path:
        return self.runtime_dir / "auditor"

    @property
    def cache_db(self) -> Path:
        return self.runtime_dir / "cache.db"

    @property
    def traces_db(self) -> Path:
        return self.runtime_dir / "traces.db"

    @property
    def trust_db(self) -> Path:
        return self.runtime_dir / "trust.db"

    @property
    def documents_db(self) -> Path:
        return self.runtime_dir / "documents.db"

    @property
    def platform_db(self) -> Path:
        return self.runtime_dir / "platform.db"

    @property
    def auth_db(self) -> Path:
        return self.runtime_dir / "auth.db"

    @property
    def sample_sql_db(self) -> Path:
        return self.runtime_dir / "sample_university.db"

    @property
    def sample_sales_db(self) -> Path:
        return self.runtime_dir / "sample_sales.db"

    @property
    def fixtures_dir(self) -> Path:
        return self.data_dir / "fixtures"

    @property
    def tools_file(self) -> Path:
        return self.data_dir / "tools.json"

    @property
    def ontology_file(self) -> Path:
        return self.data_dir / "ontology.json"

    @property
    def mcp_servers_file(self) -> Path:
        return BASE_DIR / "config" / "mcp_servers.yaml"
    def ensure_dirs(self) -> None:
        for path in (self.runtime_dir, self.uploads_dir):
            path.mkdir(parents=True, exist_ok=True)

    def ablate(self, **changes: bool) -> Settings:
        return self.model_copy(update=changes)
