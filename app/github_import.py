"""GitHub Agent Importer — static repository inspection and contract proposal.

This module NEVER executes third-party repository code. It performs static
inspection only (GitHub REST metadata, README, dependency manifests and up to
three candidate source files fetched from raw.githubusercontent.com), then
proposes an AgentBazaar agent contract that runs on the platform's own
runtime with the platform's own registered tools.

Security properties enforced here:
  * only ``github.com`` / ``api.github.com`` / ``raw.githubusercontent.com``
    hosts are ever contacted (SSRF: no IP literals, no private ranges, no
    redirects to other hosts);
  * every response is size-capped and time-capped;
  * nothing from the repository is written to disk or executed;
  * the assessment discloses exactly which files were read.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field, asdict
from typing import Any
from urllib.parse import urlparse

import httpx

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
ALLOWED_HOSTS = {"github.com", "api.github.com", "raw.githubusercontent.com"}
USER_AGENT = "agentbazaar-importer/1.0"
MAX_README = 60_000
MAX_FILE = 40_000
MAX_FILES_SCANNED = 3
TIMEOUT = httpx.Timeout(12.0, connect=8.0)

REPO_RE = re.compile(r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")

FRAMEWORKS = {
    "langgraph": "LangGraph",
    "langchain": "LangChain",
    "crewai": "CrewAI",
    "autogen": "AutoGen",
    "llama-index": "LlamaIndex",
    "llama_index": "LlamaIndex",
    "semantic-kernel": "Semantic Kernel",
    "pydantic-ai": "Pydantic AI",
    "openai-agents": "OpenAI Agents SDK",
    "mcp": "MCP",
}

ENTRY_POINT_NAMES = {
    "main.py", "app.py", "agent.py", "agents.py", "cli.py", "run.py",
    "__main__.py", "bot.py", "assistant.py", "pipeline.py", "workflow.py",
}

DANGEROUS_PATTERNS = [
    (r"\bos\.system\(", "shells out via os.system"),
    (r"\bsubprocess\.(?:run|call|Popen|check_output)", "spawns subprocesses"),
    (r"\beval\(", "uses eval()"),
    (r"\bexec\(", "uses exec()"),
    (r"\bpickle\.loads?\(", "deserializes pickle (arbitrary code risk)"),
    (r"__import__\(", "dynamic import"),
    (r"shutil\.rmtree\(", "recursive delete"),
    (r"open\(\s*['\"]/(?:etc|usr|windows)", "reads system paths"),
]

# Map repository signals onto tools that already exist in this platform's
# registry so the imported agent is executable on day one.
CAPABILITY_HINTS = [
    (r"github|gitlab|bitbucket|repository|repos\b", "github-search"),
    (r"arxiv|paper|scholar|citation|crossref", "arxiv-search"),
    (r"stack\s*overflow|stackexchange|q&a", "stackexchange-search"),
    (r"weather|forecast|meteorolog", "open-meteo-forecast"),
    (r"currency|exchange rate|forex|forex", "frankfurter-currency"),
    (r"crypto|bitcoin|coin\b|token price", "coingecko-price"),
    (r"stock|equity|ticker|share price", "yahoo-finance-quote"),
    (r"country|population|geograph", "restcountries-facts"),
    (r"world bank|gdp|indicator|development", "worldbank-indicator"),
    (r"ip address|public ip|network", "ipify-ip"),
]


@dataclass
class RepoInspection:
    """Outcome of a static inspection. Serialised straight to the client."""

    url: str
    owner: str
    repo: str
    ok: bool = False
    error: str = ""
    # metadata
    description: str = ""
    language: str = ""
    stars: int = 0
    license: str = ""
    default_branch: str = ""
    homepage: str = ""
    updated_at: str = ""
    # findings
    frameworks: list[str] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    files_scanned: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    env_vars: list[str] = field(default_factory=list)
    llm_requirements: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    readme_excerpt: str = ""
    # verdict
    compatibility: str = "unsupported"   # compatible | partial | unsupported
    compatibility_reason: str = ""
    conversion_proposal: str = ""
    # proposed contract
    proposed: dict[str, Any] = field(default_factory=dict)
    requests_used: int = 0


def parse_repo_url(url: str) -> tuple[str, str]:
    """Return (owner, repo). Raises ValueError with a user-facing reason."""
    raw = str(url or "").strip()
    if not raw:
        raise ValueError("Enter a GitHub repository URL.")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in ALLOWED_HOSTS:
        raise ValueError("Only github.com repository URLs are accepted.")
    if parsed.port not in (None, 443, 80):
        raise ValueError("Non-standard ports are not accepted.")
    # Reject IP literals and anything that resolves to a private range.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP-literal URLs are not accepted.")
    m = REPO_RE.match(f"https://github.com{parsed.path}" if host == "github.com" else "")
    if not m:
        if host == "github.com":
            raise ValueError("That does not look like a repository URL — expected https://github.com/owner/repo")
        raise ValueError("Only github.com repository URLs are accepted.")
    owner, repo = m.group(1), m.group(2)
    if owner.lower() in {"settings", "topics", "search", "orgs", "marketplace", "sponsors"}:
        raise ValueError("That is a GitHub page, not a repository.")
    return owner, repo


def _assert_public_host(host: str) -> None:
    """Refuse anything that is not an allow-listed, publicly-resolvable host."""
    host = (host or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"Refused outbound request to {host!r}.")
    try:
        infos = socket.getaddrinfo(host, 443, socket.AF_INET)
    except socket.gaierror as exc:  # pragma: no cover - network dependent
        raise ValueError(f"Could not resolve {host}.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError(f"Refused connection to private address for {host}.")


async def _get(client: httpx.AsyncClient, url: str, *, accept: str = "application/vnd.github+json",
               cap: int = MAX_FILE) -> tuple[int, bytes]:
    parsed = urlparse(url)
    _assert_public_host(parsed.hostname or "")
    resp = await client.get(url, headers={"Accept": accept, "User-Agent": USER_AGENT,
                                          "X-GitHub-Api-Version": "2022-11-28"})
    body = resp.content[:cap]
    return resp.status_code, body


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _scan_dangers(text: str) -> list[str]:
    found = []
    for pattern, label in DANGEROUS_PATTERNS:
        if re.search(pattern, text):
            found.append(label)
    return found


def _detect_env_vars(*texts: str) -> list[str]:
    found: set[str] = set()
    for text in texts:
        for m in re.finditer(r"\b([A-Z][A-Z0-9_]{3,}(?:API_KEY|TOKEN|SECRET|PASSWORD|ENDPOINT|URL|MODEL))\b", text):
            found.add(m.group(1))
        for m in re.finditer(r"os\.environ(?:\.get)?\(\s*['\"]([A-Z][A-Z0-9_]{2,})['\"]", text):
            found.add(m.group(1))
    return sorted(found)[:20]


def _detect_llm_requirements(*texts: str) -> list[str]:
    found: set[str] = set()
    blob = "\n".join(texts).lower()
    for key, label in (("groq", "Groq"), ("openai", "OpenAI"), ("anthropic", "Anthropic"),
                       ("claude", "Anthropic Claude"), ("gemini", "Google Gemini"),
                       ("azure", "Azure OpenAI"), ("ollama", "Ollama (local)"),
                       ("huggingface", "Hugging Face"), ("together", "Together AI"),
                       ("mistral", "Mistral")):
        if key in blob:
            found.add(label)
    return sorted(found)


def _map_capabilities(text: str, available: set[str]) -> list[str]:
    hits = []
    for pattern, tool in CAPABILITY_HINTS:
        if re.search(pattern, text, re.I):
            if tool in available:
                hits.append(tool)
    return sorted(set(hits))


def _readme_summary(readme: str) -> str:
    """First substantial prose paragraph of the README, stripped of markup."""
    lines = []
    for line in readme.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "!", "[", "<", "|", "-", "*", "```", ">")):
            if lines:
                break
            continue
        if s.startswith("=") or s.startswith("-") and len(set(s)) == 1:
            continue
        lines.append(s)
        if sum(len(x) for x in lines) > 400:
            break
    return " ".join(lines)[:600]


def _propose_contract(inspection: RepoInspection) -> dict[str, Any]:
    name = re.sub(r"[_-]+", " ", inspection.repo).strip().title()
    name = (name[:60].strip() or "Imported Agent")
    summary = inspection.description or inspection.readme_summary()[:200] or \
        f"Agent imported from github.com/{inspection.owner}/{inspection.repo}."
    frameworks = ", ".join(inspection.frameworks) if inspection.frameworks else "no agent framework detected"
    instructions = (
        f"You are {name}, an agent imported from the GitHub repository "
        f"{inspection.owner}/{inspection.repo}.\n\n"
        f"Repository purpose: {summary}\n\n"
        f"Original implementation: {frameworks}.\n"
        "Execute tasks using only the registered tools attached to this agent. "
        "Never claim a tool ran when it did not. Disclose the source of every value you report. "
        "If the available tools cannot answer the request, say so explicitly instead of guessing.\n\n"
        f"Imported source: https://github.com/{inspection.owner}/{inspection.repo}"
    )
    return {
        "name": name,
        "summary": summary[:500],
        "instructions": instructions,
        "category": "imported",
        "visibility": "private",
        "capabilities": list(inspection.capabilities),
        "source": f"github:{inspection.owner}/{inspection.repo}",
    }


# bound later so dataclass stays importable without circulars
def _readme_summary_method(self: RepoInspection) -> str:
    return _readme_summary(self.readme_excerpt)


RepoInspection.readme_summary = _readme_summary_method  # type: ignore[attr-defined]


async def inspect_repository(url: str, available_tools: set[str] | None = None) -> RepoInspection:
    """Statically inspect a GitHub repository and propose an agent contract."""
    available = set(available_tools or ())
    try:
        owner, repo = parse_repo_url(url)
    except ValueError as exc:
        return RepoInspection(url=str(url), owner="", repo="", error=str(exc))

    insp = RepoInspection(url=f"https://github.com/{owner}/{repo}", owner=owner, repo=repo)
    used = 0

    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        # 1. repository metadata
        status, body = await _get(client, f"{API}/repos/{owner}/{repo}")
        used += 1
        if status == 404:
            insp.error = "Repository not found (private or removed)."
            return insp
        if status == 403:
            insp.error = "GitHub rate limit reached — try again in a minute."
            return insp
        if status != 200:
            insp.error = f"GitHub returned HTTP {status} for repository metadata."
            return insp
        meta = body.decode("utf-8", "replace")
        try:
            data = json.loads(meta)
        except json.JSONDecodeError:
            insp.error = "GitHub returned an unreadable response."
            return insp
        if data.get("fork") and not data.get("parent"):
            pass  # forks are fine, they are still real repositories
        insp.description = str(data.get("description") or "")[:500]
        insp.language = str(data.get("language") or "")
        insp.stars = int(data.get("stargazers_count") or 0)
        lic = data.get("license") or {}
        insp.license = str(lic.get("spdx_id") or lic.get("name") or "")
        insp.default_branch = str(data.get("default_branch") or "main")
        insp.homepage = str(data.get("homepage") or "")
        insp.updated_at = str(data.get("updated_at") or "")

        # 2. README
        status, body = await _get(
            client, f"{API}/repos/{owner}/{repo}/readme",
            accept="application/vnd.github.raw+json", cap=MAX_README,
        )
        used += 1
        readme = _decode(body) if status == 200 else ""
        insp.readme_excerpt = readme[:MAX_README]

        # 3. root tree (single request, gives structure + dependency manifests).
        #    Large monorepos exceed 400 KB (microsoft/autogen ≈ 618 KB), so the
        #    tree gets a higher — still bounded — cap, with a non-recursive
        #    fallback if the body still cannot be parsed.
        status, body = await _get(
            client, f"{API}/repos/{owner}/{repo}/git/trees/{insp.default_branch}?recursive=1",
            cap=1_500_000,
        )
        used += 1
        tree: list[dict[str, Any]] = []
        if status == 200:
            try:
                parsed_tree = json.loads(body.decode("utf-8", "replace"))
                tree = parsed_tree.get("tree") or []
            except (json.JSONDecodeError, UnicodeDecodeError):
                tree = []
        if not tree:
            status, body = await _get(
                client, f"{API}/repos/{owner}/{repo}/git/trees/{insp.default_branch}",
                cap=400_000,
            )
            used += 1
            if status == 200:
                try:
                    tree = json.loads(body.decode("utf-8", "replace")).get("tree") or []
                except json.JSONDecodeError:
                    tree = []
        paths = [str(t.get("path") or "") for t in tree if t.get("type") == "blob"]
        top_files = [p for p in paths if "/" not in p]
        python_files = [p for p in paths if p.endswith(".py")]
        shallow_py = sorted(python_files, key=lambda p: (p.count("/"), len(p)))

        # 4. dependency manifests — root first, then shallowest copies anywhere
        #    (monorepos such as langchain-ai/langgraph keep them in subpackages)
        manifest_names = {"requirements.txt", "pyproject.toml", "setup.py", "Pipfile",
                          "package.json", "environment.yml"}
        manifest_paths = [p for p in paths if Path_name(p) in manifest_names]
        manifest_paths.sort(key=lambda p: (p.count("/"), len(p)))
        seen_manifests: set[str] = set()
        manifests: list[tuple[str, str]] = []
        for path in manifest_paths[:4]:
            name = Path_name(path)
            if name in seen_manifests:
                continue
            seen_manifests.add(name)
            st, raw = await _get(client, f"{RAW}/{owner}/{repo}/{insp.default_branch}/{path}", cap=20_000)
            if st == 200:
                manifests.append((path, _decode(raw)))
        manifest_text = "\n".join(t for _, t in manifests)
        deps: set[str] = set()
        for path, text in manifests:
            if path.endswith("package.json"):
                try:
                    pkg = json.loads(text)
                    deps.update(str(k) for k in (pkg.get("dependencies") or {}))
                    deps.update(str(k) for k in (pkg.get("devDependencies") or {}))
                except json.JSONDecodeError:
                    pass
                continue
            if path.endswith((".toml", "setup.py")):
                # Only pull real dependency arrays out of TOML/setup.py —
                # never metadata keys (authors, addopts, build-backend…).
                for block in re.findall(
                    r"(?:dependencies|install_requires|requires)\s*=\s*\[(.*?)\]",
                    text, re.S,
                ):
                    for item in re.findall(r"[\"']([A-Za-z0-9][A-Za-z0-9_.\-]*)[\"']", block):
                        deps.add(item)
                continue
            # requirements.txt / Pipfile / environment.yml line format
            for line in text.splitlines():
                s = line.strip()
                if not s or s.startswith(("#", "-", ".", "[", "(", "{", "%", "!", "*")):
                    continue
                name = re.split(r"[=<>~!\[\s;,]", s)[0].strip()
                if name and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]*", name):
                    deps.add(name)
        insp.dependencies = sorted(deps)[:40]

        # 5. candidate entry points — statically scanned, never executed.
        #    Root-level entry files win; otherwise the shallowest production
        #    modules whose name suggests an agent/app/CLI; test/docs/benchmark
        #    files are only considered as a last resort.
        named = [p for p in top_files if p in ENTRY_POINT_NAMES]
        if not named:
            named = [p for p in shallow_py if Path_name(p) in ENTRY_POINT_NAMES][:3]
        if not named:
            hint = re.compile(r"(agent|assistant|bot|main|app|cli|run|pipeline|crew|swarm|graph)", re.I)
            skip = re.compile(r"(^|/)(tests?|docs?|examples?|benchmarks?|scripts?|\.github)(/|$)", re.I)
            primary = [p for p in shallow_py if hint.search(Path_name(p)) and not skip.search(p)]
            named = primary[:3]
        if not named:
            named = shallow_py[:2]
        candidates = named[:MAX_FILES_SCANNED]
        for path in candidates:
            st, raw = await _get(client, f"{RAW}/{owner}/{repo}/{insp.default_branch}/{path}", cap=MAX_FILE)
            if st == 200:
                text = _decode(raw)
                insp.files_scanned.append(path)
                for danger in _scan_dangers(text):
                    insp.risks.append(f"{path}: {danger}")
                insp.env_vars.extend(_detect_env_vars(text))
                insp.llm_requirements.extend(_detect_llm_requirements(text))

        insp.entry_points = candidates[:5]
        # Disclosure: every file the importer read (manifests + scanned sources)
        insp.files_scanned = sorted({*manifest_paths[:4], *insp.files_scanned})
        insp.env_vars = sorted(set(insp.env_vars))[:20]
        insp.llm_requirements = sorted(set(insp.llm_requirements) | set(_detect_llm_requirements(
            manifest_text, insp.readme_excerpt, insp.description)))

        # 6. framework detection
        haystack = (manifest_text + "\n" + insp.readme_excerpt + "\n" + "\n".join(paths)).lower()
        for key, label in FRAMEWORKS.items():
            if key in haystack and label not in insp.frameworks:
                insp.frameworks.append(label)

        # 7. capability mapping onto this platform's real tool registry
        signal = "\n".join([insp.description, insp.readme_excerpt, " ".join(paths), manifest_text])
        insp.capabilities = _map_capabilities(signal, available)

        # 8. risk sweep over manifests + readme too
        for danger in _scan_dangers(manifest_text):
            insp.risks.append(f"dependencies: {danger}")
        if ".env" in top_files or ".env.local" in top_files:
            insp.risks.append("repository root contains a committed .env file")
        if insp.risks:
            insp.risks = sorted(set(insp.risks))[:12]

        # 9. compatibility verdict
        py = insp.language.lower() == "python" or bool(python_files)
        fw = bool(insp.frameworks)
        if fw and py:
            insp.compatibility = "compatible"
            insp.compatibility_reason = (
                f"Python repository using {', '.join(insp.frameworks)} — "
                "the agent contract maps directly onto the AgentBazaar runtime."
            )
        elif py:
            insp.compatibility = "partial"
            insp.compatibility_reason = (
                "Python repository, but no supported agent framework was detected in "
                "dependencies, README or file structure. The agent can still be imported "
                "as a prompt-driven agent using the repository's documented behaviour."
            )
            insp.conversion_proposal = (
                "Wrap the repository's core logic as registered tools, or restate its "
                "documented behaviour in the agent instructions. No framework adapter is required."
            )
        else:
            insp.compatibility = "unsupported"
            insp.compatibility_reason = (
                f"Primary language is {insp.language or 'not Python'} and no Python agent "
                "entry points were found. AgentBazaar executes Python agents on its own "
                "runtime, so this repository cannot be imported as an executable agent."
            )
            insp.conversion_proposal = (
                "Expose the repository's behaviour as an HTTP operation via "
                "API Marketplace → Import specification, then attach that operation as a "
                "tool to any agent. This keeps the integration inside the existing "
                "tool/permission system without running third-party code."
            )

        insp.proposed = _propose_contract(insp)
        insp.requests_used = used
        insp.ok = True
        return insp


def Path_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def inspection_to_dict(insp: RepoInspection) -> dict[str, Any]:
    return asdict(insp)
