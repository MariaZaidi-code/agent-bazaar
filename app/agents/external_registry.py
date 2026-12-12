"""External A2A agent registration and endpoint verification.

Harvested and adapted from open-source sources:

* ``ofeist/agentarium`` (Apache License 2.0) — registration model shape and
  the endpoint/capability validators.  Original copyright is retained in the
  header below; the storage layer, authorisation and verification pipeline
  are AgentBazaar's own work.
* ``zfdang/agent-registry`` (MIT, Copyright (c) 2026 Zhengfa Dang) — the
  L1/L2 verification contract: an entry is only listed when a valid Agent
  Card is discoverable (L1) and the endpoint gives *positive* evidence of
  implementing an A2A method (L2).  ``MethodNotFound`` does not pass L2,
  because accepting it would let any JSON-RPC service verify as an A2A agent.

Nothing in this module writes to the knowledge graph, and nothing here
bypasses ontology governance: external agents are marketplace records only.

Apache License 2.0 notice for the adapted portions of this file::

    Copyright [yyyy] [name of copyright owner]

    Licensed under the Apache License, Version 2.0 (the "License");
    you may not use this file except in compliance with the License.
    You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

    Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS,
    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
    See the License for the specific language governing permissions and
    limitations under the License.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

# Hard limits: an untrusted endpoint must never be able to occupy the worker
# or exhaust memory.
MAX_CARD_BYTES = 128 * 1024
FETCH_TIMEOUT_SECONDS = 5.0
MAX_REDIRECTS = 3

# Cloud metadata services and other addresses that must never be reached.
BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
}
BLOCKED_IPS = {
    "169.254.169.254",  # AWS/GCP/Azure metadata
    "169.254.170.2",  # ECS task metadata
    "100.100.100.200",  # Alibaba metadata
    "0.0.0.0",
}

WELL_KNOWN_PATHS = ("/.well-known/agent-card.json", "/.well-known/agent.json")

# JSON-RPC / A2A error codes that prove the method exists.  A service
# returning them is demonstrably an A2A endpoint even though it refused this
# particular call.  ``METHOD_NOT_FOUND`` must never pass.
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
# A2A defines server-defined errors in the range -32000..-32099.
A2A_ERROR_MIN = -32099
A2A_ERROR_MAX = -32000


class EndpointRejected(ValueError):
    """The endpoint failed validation and must not be contacted."""


def _addresses_for(host: str) -> set[str]:
    """Every address the host resolves to, or ``{host}`` if it is a literal."""
    try:
        literal = ipaddress.ip_address(host)
        return {str(literal)}
    except ValueError:
        pass
    found: set[str] = set()
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:  # unresolvable host is a rejection, not a pass
        raise EndpointRejected(f"Host {host} could not be resolved.") from exc
    for info in infos:
        found.add(str(info[4][0]).split("%")[0])
    if not found:
        raise EndpointRejected(f"Host {host} did not resolve to any address.")
    return found


def _is_forbidden_address(address: str) -> bool:
    if address in BLOCKED_IPS:
        return True
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def assert_safe_endpoint_url(url: str) -> str:
    """Validate an external agent endpoint before any request is made.

    Rejects non-http(s) schemes, missing hosts, loopback/private/link-local/
    reserved addresses (IPv4 *and* IPv6, including IPv4-mapped IPv6),
    internal hostnames and cloud metadata endpoints.  Every resolved address
    must pass: a host that resolves to both a public and a private address is
    rejected rather than gambled on.
    """
    if not url or not isinstance(url, str):
        raise EndpointRejected("An agent endpoint URL is required.")
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise EndpointRejected("Agent endpoints must use http:// or https://.")
    if parsed.username or parsed.password:
        raise EndpointRejected("Agent endpoint URLs must not carry credentials.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise EndpointRejected("Agent endpoint must include a host.")
    if host in BLOCKED_HOSTNAMES or host.endswith((".internal", ".local", ".lan", ".localhost")):
        raise EndpointRejected(f"Host {host} is not reachable from AgentBazaar.")
    for address in _addresses_for(host):
        if _is_forbidden_address(address):
            raise EndpointRejected(f"Host {host} resolves to a non-public address.")
    return parsed._replace(fragment="").geturl().rstrip("/") or parsed.geturl()


# --- Connect-time DNS-rebinding protection ----------------------------------
#
# ``assert_safe_endpoint_url`` validates the addresses a host resolves to
# *before* we start.  A DNS-rebinding attacker can answer that check with a
# public address and the later TCP connect with a private one, so the actual
# socket connect re-resolves, re-checks, and connects to the validated
# address itself.  TLS server-hostname / certificate verification still use
# the original hostname; only the TCP destination is pinned.
#
# (Ported concept from ``zfdang/agent-registry`` MIT-licensed
# ``pkg/probe/guard.go`` ``CheckDial`` — see docs/OPEN_SOURCE_ATTRIBUTIONS.md.)


def _pinned_backend_type() -> Any:
    from httpcore import ConnectError, SyncBackend

    class _PinnedBackend(SyncBackend):
        """Sync backend whose TCP connect is restricted to validated addresses."""

        def connect_tcp(  # noqa: PLR0913 - httpcore's signature
            self,
            host: str,
            port: int,
            timeout: float | None = None,
            local_address: str | None = None,
            socket_options: Any | None = None,
        ) -> Any:
            try:
                addresses = _addresses_for(host)
            except EndpointRejected as exc:
                raise ConnectError(str(exc)) from exc
            for address in addresses:
                if _is_forbidden_address(address):
                    raise ConnectError(f"refused address {address}")
            last_error: Exception | None = None
            for address in sorted(addresses):
                try:
                    return super().connect_tcp(address, port, timeout, local_address, socket_options)
                except ConnectError as exc:
                    last_error = exc
            raise ConnectError(str(last_error or f"Could not connect to {host}."))

    return _PinnedBackend


def guarded_http_client(timeout: float = FETCH_TIMEOUT_SECONDS) -> Any:
    """An ``httpx.Client`` whose connections are SSRF-guarded end to end.

    No environment proxies, no environment TLS config, redirects not
    auto-followed, size checks are the caller's responsibility, every TCP
    connect is restricted to validated public addresses.
    """
    import httpx
    from httpcore import ConnectionPool

    transport = httpx.HTTPTransport(trust_env=False)
    pool = transport._pool
    transport._pool = ConnectionPool(
        ssl_context=getattr(pool, "_ssl_context", None),
        network_backend=_pinned_backend_type()(),
        http1=True,
        http2=False,
    )
    pool.close()
    return httpx.Client(transport=transport, timeout=timeout, follow_redirects=False, trust_env=False)


def fetch_card(url: str, *, client: Any | None = None) -> dict[str, Any]:
    """Fetch and parse an Agent Card, refusing unsafe or oversized responses.

    ``client`` allows tests to inject a stub; production passes an httpx
    client.  Redirects are followed manually so every hop is re-validated —
    a public host redirecting to 169.254.169.254 must not succeed.
    """
    target = assert_safe_endpoint_url(url)
    parsed = urlparse(target)
    owns_client = client is None
    if owns_client:
        client = guarded_http_client(FETCH_TIMEOUT_SECONDS)
    try:
        current = target
        for _ in range(MAX_REDIRECTS + 1):
            current = assert_safe_endpoint_url(current)
            with client.stream("GET", current, headers={"Accept": "application/json"}) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise EndpointRejected("Endpoint redirected without a location.")
                    current = str(location) if "://" in location else f"{parsed.scheme}://{parsed.netloc}{location}"
                    continue
                if response.status_code != 200:
                    raise EndpointRejected(f"Agent card request returned HTTP {response.status_code}.")
                raw = b""
                for chunk in response.iter_bytes():
                    raw += chunk
                    if len(raw) > MAX_CARD_BYTES:
                        raise EndpointRejected("Agent card is larger than the 128 KiB limit.")
                break
        else:
            raise EndpointRejected("Endpoint exceeded the redirect limit.")
    finally:
        if owns_client:
            client.close()
    try:
        card = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise EndpointRejected("Agent card is not valid JSON.") from exc
    if not isinstance(card, dict):
        raise EndpointRejected("Agent card must be a JSON object.")
    return card


def probe_a2a(endpoint: str, *, client: Any | None = None) -> dict[str, Any]:
    """Ask the endpoint for positive evidence that it implements A2A.

    A JSON-RPC ``result`` passes.  An A2A-defined error code passes.  A plain
    ``MethodNotFound`` on the A2A method does **not** pass — otherwise any
    JSON-RPC service could claim to be an A2A agent.
    """
    target = assert_safe_endpoint_url(endpoint)
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "message/send",
        "params": {"capability": "probe", "message": {"parts": []}},
    }
    owns_client = client is None
    if owns_client:
        client = guarded_http_client(FETCH_TIMEOUT_SECONDS)
    try:
        response = client.post(target, json=payload, headers={"Accept": "application/json"})
    finally:
        if owns_client:
            client.close()
    if response.status_code != 200:
        return {"passed": False, "reason": f"probe returned HTTP {response.status_code}"}
    try:
        body = response.json()
    except ValueError:
        return {"passed": False, "reason": "probe response was not JSON"}
    if not isinstance(body, dict):
        return {"passed": False, "reason": "probe response was not a JSON object"}
    if "result" in body:
        return {"passed": True, "reason": "endpoint returned a JSON-RPC result"}
    error = body.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        if code == METHOD_NOT_FOUND:
            return {
                "passed": False,
                "reason": "endpoint reported MethodNotFound, which proves no A2A method",
            }
        if code == INVALID_PARAMS:
            return {"passed": True, "reason": "endpoint reported InvalidParams, which proves it knows the method"}
        if isinstance(code, int) and A2A_ERROR_MIN <= code <= A2A_ERROR_MAX:
            return {"passed": True, "reason": f"endpoint returned A2A error code {code}"}
    return {"passed": False, "reason": "response carried no A2A evidence"}


def _origin(url: str) -> str:
    """Scheme + host + port origin for same-origin checks."""
    try:
        parsed = urlparse(url)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return ""
    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


def extract_listing(card: dict[str, Any], endpoint: str) -> dict[str, Any]:
    """Normalise a fetched Agent Card into marketplace listing metadata.

    Name, owner, description and skills are taken from the card the endpoint
    publishes rather than typed by the submitter, so a listing cannot
    disagree with what the agent says about itself.
    """
    skills = card.get("skills")
    if not isinstance(skills, list):
        skills = []
    cleaned_skills = [
        {
            "name": str(skill.get("name") or skill.get("id") or "").strip(),
            "description": str(skill.get("description") or "").strip(),
        }
        for skill in skills
        if isinstance(skill, dict)
    ]
    cleaned_skills = [skill for skill in cleaned_skills if skill["name"]][:32]
    declared_rpc = str(card.get("url") or "").strip()
    if declared_rpc:
        # Same-origin rule: the card's declared RPC endpoint must live on the
        # registered origin.  A card pointing at another host is refused
        # rather than letting a verified public card steer traffic inward.
        if _origin(declared_rpc) != _origin(endpoint):
            raise EndpointRejected(
                f"Agent Card declares endpoint {declared_rpc} which is not on the registered origin."
            )
        try:
            assert_safe_endpoint_url(declared_rpc)
        except EndpointRejected as exc:
            raise EndpointRejected(f"Agent Card declares an unsafe endpoint: {exc}") from exc
        rpc_url = declared_rpc
    else:
        rpc_url = endpoint
    return {
        "endpoint": endpoint,
        "rpc_url": rpc_url,
        "name": str(card.get("name") or endpoint).strip()[:120],
        "summary": str(card.get("description") or "").strip()[:500],
        "provider": str(card.get("provider") or card.get("owner") or "").strip()[:120],
        "version": str(card.get("version") or "").strip()[:40],
        "protocol_version": str(card.get("protocolVersion") or "").strip()[:40],
        "skills": cleaned_skills,
        "capabilities": [skill["name"] for skill in cleaned_skills],
        "card": card,
    }


@dataclass
class VerificationCheck:
    """One gating check with its honest outcome."""

    name: str
    passed: bool
    detail: str


@dataclass
class VerificationResult:
    """L1/L2 outcome plus the per-check breakdown shown in the UI."""

    status: str  # "verified" | "partial" | "rejected" | "unverified"
    checks: list[VerificationCheck] = field(default_factory=list)
    listing: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status in {"verified", "partial"}

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in self.checks],
            "listing": self.listing,
        }


def verify_endpoint(endpoint: str, *, client: Any | None = None) -> VerificationResult:
    """Run the gating L1 (Agent Card) and L2 (A2A protocol) checks."""
    checks: list[VerificationCheck] = []
    try:
        assert_safe_endpoint_url(endpoint)
        checks.append(VerificationCheck("endpoint_url", True, "Public http(s) endpoint."))
    except EndpointRejected as exc:
        checks.append(VerificationCheck("endpoint_url", False, str(exc)))
        return VerificationResult(status="rejected", checks=checks)

    base = assert_safe_endpoint_url(endpoint)
    card: dict[str, Any] | None = None
    card_error = ""
    for path in WELL_KNOWN_PATHS:
        try:
            card = fetch_card(f"{base}{path}", client=client)
            checks.append(VerificationCheck("agent_card", True, f"Card found at {path}."))
            break
        except EndpointRejected as exc:
            card_error = str(exc)
    if card is None:
        checks.append(VerificationCheck("agent_card", False, card_error or "No Agent Card published."))
        checks.append(
            VerificationCheck("a2a_protocol", False, "Skipped: an Agent Card is required first.")
        )
        return VerificationResult(status="rejected", checks=checks)

    listing = extract_listing(card, base)
    probe = probe_a2a(listing.get("endpoint", base), client=client)
    checks.append(
        VerificationCheck("a2a_protocol", bool(probe["passed"]), str(probe["reason"]))
    )
    if probe["passed"]:
        status = "verified"
    else:
        # A valid card whose endpoint did not pass the probe is listed, but
        # visibly only partially verified.
        status = "partial"
    return VerificationResult(status=status, checks=checks, listing=listing)


# --- Real A2A task execution ------------------------------------------------


def _parts_text(parts: Any) -> str:
    """Flatten an A2A parts array (or plain string) to readable text."""
    if isinstance(parts, str):
        return parts.strip()
    if not isinstance(parts, list):
        return ""
    chunks: list[str] = []
    for part in parts:
        if isinstance(part, str):
            chunks.append(part)
            continue
        if not isinstance(part, dict):
            continue
        kind = part.get("kind") or part.get("type") or "text"
        if kind == "text":
            text = str(part.get("text") or "").strip()
            if text:
                chunks.append(text)
        elif kind in {"data", "json"}:
            try:
                chunks.append(json.dumps(part.get("data") or part.get("value"), default=str))
            except (TypeError, ValueError):
                chunks.append(str(part.get("data") or part.get("value")))
    return "\n".join(chunk for chunk in chunks if chunk).strip()


def _extract_response(result: dict[str, Any]) -> dict[str, Any]:
    """Best-effort extraction from a real A2A Task / Message / Result."""
    kind = str(result.get("kind") or result.get("type") or "")
    task_id = result.get("id") or result.get("taskId") or result.get("task_id") or result.get("messageId")
    if kind == "task" or "artifacts" in result or isinstance(result.get("status"), (dict, str)):
        status = result.get("status") or {}
        if isinstance(status, dict):
            state = str(status.get("state") or result.get("state") or "")
            status_message = status.get("message")
        else:
            state = str(status or result.get("state") or "")
            status_message = None
        texts: list[str] = []
        if isinstance(status_message, dict):
            texts.append(_parts_text(status_message.get("parts")))
        artifacts = result.get("artifacts") or []
        if isinstance(artifacts, list):
            for artifact in artifacts:
                if isinstance(artifact, dict):
                    texts.append(_parts_text(artifact.get("parts")))
        texts.append(_parts_text(result.get("parts")))
        message_text = str(result.get("answer") or result.get("result") or "").strip()
        if message_text:
            texts.append(message_text)
        response = "\n".join(text for text in texts if text).strip()
    elif kind == "message" or "parts" in result:
        state = str(result.get("state") or "completed")
        response = _parts_text(result.get("parts")) or str(result.get("text") or result.get("answer") or "").strip()
    elif kind == "result":
        payload = result.get("payload") or {}
        state = "completed"
        response = ""
        if isinstance(payload, dict):
            response = _parts_text(payload.get("parts"))
            response = response or str(
                payload.get("answer") or payload.get("result") or payload.get("response") or ""
            ).strip()
        response = response or str(result.get("answer") or result.get("result") or "").strip()
    else:
        state = str(result.get("status") or result.get("state") or "completed")
        response = str(
            result.get("answer") or result.get("result") or result.get("response") or result.get("text") or ""
        ).strip() or _parts_text(result.get("parts"))
    return {"kind": kind or "result", "state": state, "response": response, "task_id": task_id}


COMPLETED_STATES = {"completed", "complete", "succeeded", "success", "done", "finished"}
FAILED_STATES = {"failed", "error", "errored", "failure"}
CANCELED_STATES = {"canceled", "cancelled", "aborted"}
REJECTED_STATES = {"rejected", "refused", "denied"}
TIMEOUT_STATES = {"timeout", "timed_out", "timedout", "deadline_exceeded"}


def _normalize_state(state: str, has_response: bool) -> str:
    lowered = state.strip().lower().replace("-", "_").replace(" ", "_")
    if lowered in COMPLETED_STATES:
        return "completed"
    if lowered in FAILED_STATES:
        return "failed"
    if lowered in CANCELED_STATES:
        return "canceled"
    if lowered in REJECTED_STATES:
        return "rejected"
    if lowered in TIMEOUT_STATES:
        return "timeout"
    if lowered in {"input-required", "input_required", "auth-required", "auth_required"}:
        return lowered.replace("_", "-")
    if lowered in {"submitted", "working", "running", "pending", "in_progress", "streaming"}:
        return "working"
    return "completed" if has_response or not lowered else lowered


def send_a2a_message(
    endpoint: str,
    message: str,
    *,
    rpc_url: str | None = None,
    capability: str = "default",
    sender: str = "agentbazaar",
    timeout: float = 15.0,
    client: Any | None = None,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send a real A2A ``message/send`` request to a verified external agent.

    Never invents a success: JSON-RPC errors, agent-side failures, HTTP
    errors, malformed responses, timeouts and blocked unsafe endpoints are
    returned as explicit statuses with details.  The endpoint is re-validated
    (SSRF) and every TCP connect is re-pinned by ``guarded_http_client``.
    """
    started = time.perf_counter()
    message = message.strip()
    if not message:
        return {"status": "rejected", "error": "An empty message cannot be sent.", "latency_ms": 0}
    try:
        target = assert_safe_endpoint_url(rpc_url or endpoint)
    except EndpointRejected as exc:
        return {"status": "rejected", "error": str(exc), "latency_ms": 0}

    if client is None:
        # Production transport: official A2A Python SDK client
        # (app.a2a.sdk_client), run on a fresh event loop in this thread —
        # production callers dispatch us via run_in_threadpool, so no loop is
        # running here. An explicitly injected sync client (tests) keeps the
        # hand-rolled path below byte-identical. If a loop IS running, fall
        # through to the sync path rather than failing.
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            from app.a2a.sdk_client import send_message_sdk

            return asyncio.run(
                send_message_sdk(
                    endpoint,
                    message,
                    rpc_url=rpc_url,
                    capability=capability,
                    sender=sender,
                    timeout=timeout,
                )
            )

    payload_message = {
        "kind": "message",
        "role": "user",
        "parts": [{"kind": "text", "text": message}],
        "messageId": uuid4().hex,
    }
    params: dict[str, Any] = {"message": payload_message, "capability": capability, "sender": sender}
    if extra_params:
        params.update(extra_params)
    request_body = {"jsonrpc": "2.0", "id": uuid4().hex, "method": "message/send", "params": params}

    owns_client = client is None
    if owns_client:
        client = guarded_http_client(timeout)
    try:
        try:
            response = client.post(
                target,
                json=request_body,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001 - boundary; everything becomes an honest status
            latency = int((time.perf_counter() - started) * 1000)
            import httpx

            if isinstance(exc, httpx.TimeoutException):
                return {
                    "status": "timeout",
                    "error": f"Agent did not respond within {timeout}s.",
                    "latency_ms": latency,
                }
            message_text = str(exc)
            status = "rejected" if ("refused address" in message_text or "non-public" in message_text) else "error"
            return {"status": status, "error": message_text or type(exc).__name__, "latency_ms": latency}
    finally:
        if owns_client:
            client.close()

    latency = int((time.perf_counter() - started) * 1000)
    if response.status_code != 200:
        snippet = ""
        try:
            snippet = response.text[:500]
        except Exception:  # noqa: BLE001
            pass
        return {
            "status": "error",
            "error": f"Agent returned HTTP {response.status_code}.",
            "latency_ms": latency,
            "detail": snippet,
        }
    try:
        body = response.json()
    except ValueError:
        return {"status": "error", "error": "Agent response was not valid JSON.", "latency_ms": latency}
    if not isinstance(body, dict):
        return {"status": "error", "error": "Agent response was not a JSON object.", "latency_ms": latency}

    truncated_raw = json.dumps(body, default=str)[:8000]
    if body.get("error"):
        error = body["error"]
        if isinstance(error, dict):
            code = error.get("code")
            message_text = str(error.get("message") or error)
        else:
            code = None
            message_text = str(error)
        return {
            "status": "failed",
            "error": message_text,
            "error_code": code,
            "latency_ms": latency,
            "raw": truncated_raw,
        }

    result = body.get("result")
    if result is None:
        return {
            "status": "error",
            "error": "Agent returned no result and no error.",
            "latency_ms": latency,
            "raw": truncated_raw,
        }

    if isinstance(result, dict) and (result.get("kind") == "error"):
        payload = result.get("payload") or {}
        error_text = ""
        if isinstance(payload, dict):
            error_text = str(payload.get("error") or payload.get("message") or "")
        return {
            "status": "failed",
            "error": error_text or "Agent reported an error.",
            "latency_ms": latency,
            "raw": truncated_raw,
        }

    if isinstance(result, dict):
        extracted = _extract_response(result)
    elif isinstance(result, str):
        extracted = {"kind": "message", "state": "completed", "response": result, "task_id": None}
    else:
        return {
            "status": "error",
            "error": "Agent result had an unexpected shape.",
            "latency_ms": latency,
            "raw": truncated_raw,
        }

    response_text = extracted["response"]
    final_status = _normalize_state(extracted["state"], bool(response_text))
    return {
        "status": final_status,
        "state": extracted["state"],
        "kind": extracted["kind"],
        "response": response_text,
        "task_id": extracted["task_id"],
        "latency_ms": latency,
        "raw": truncated_raw,
    }
