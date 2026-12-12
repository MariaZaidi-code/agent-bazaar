(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).tasks = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var bound = false;

  function stepState(n, label, badgeClass) {
    var li = document.querySelector('[data-plan-step="' + n + '"] .plan-state');
    if (!li) return;
    li.textContent = label;
    li.className = "badge plan-state " + badgeClass;
  }

  function resetPlan() {
    for (var i = 1; i <= 5; i += 1) stepState(i, "Pending", "neutral");
  }

  function init() {
    if (bound) return;
    bound = true;

    var input = document.getElementById("tasks-input");
    var form = document.getElementById("tasks-form");
    try {
      var promptParam = new URLSearchParams(window.location.search).get("prompt");
      if (promptParam && input) {
        input.value = promptParam;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    } catch (err) {
      /* ignore malformed query strings */
    }

    document.querySelectorAll("[data-task-sample]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (!input) return;
        input.value = btn.getAttribute("data-task-sample") || "";
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.focus();
      });
    });

    var reset = document.getElementById("tasks-reset");
    if (reset) {
      reset.addEventListener("click", function () {
        if (input) {
          input.value = "";
          input.dispatchEvent(new Event("input", { bubbles: true }));
          input.focus();
        }
        var status = document.getElementById("tasks-status");
        if (status) {
          status.innerHTML = "";
          status.className = "inline-result hidden";
        }
        resetPlan();
      });
    }

    if (form) {
      form.addEventListener("submit", function () {
        stepState(1, "Done", "supported");
        stepState(2, "Running", "running");
      });
    }

    loadNetwork();
    var netHostEl = document.getElementById("task-network-svg");
    if (netHostEl) {
      netHostEl.addEventListener("click", function (ev) {
        var node = ev.target.closest ? ev.target.closest("[data-agent-id]") : null;
        if (node) showAgentDetail(node.getAttribute("data-agent-id"));
      });
    }
    document.addEventListener("gateway:event", onGatewayEvent);
    document.addEventListener("gateway:events-down", function () {
      setLiveBadge("Reconnecting…");
    });
    document.addEventListener("platform:result", function (event) {
      var result = event.detail || {};
      if (result.plan) {
        stepState(2, "Done", "supported");
        stepState(3, "Done", "supported");
      }
      stepState(4, result.status === "completed" ? "Done" : result.status || "Done",
        result.status === "completed" ? "supported" : result.status === "failed" ? "failed" : "running");
    });
  }


  // ---- live agent network (real gateway events only) ---------------------

  var netAgents = [];
  var netJobs = [];
  var netPos = {};
  var netActiveUntil = {};

  function netCall(path) {
    if (typeof api === "function") return api(path);
    return fetch(path).then(function (res) {
      if (!res.ok) throw new Error("Request failed (" + res.status + ")");
      return res.json();
    });
  }

  function setLiveBadge(label) {
    var badge = document.getElementById("task-network-live");
    if (badge) badge.textContent = label;
  }

  function loadNetwork() {
    var host = document.getElementById("task-network-svg");
    if (!host) return;
    Promise.allSettled([netCall("/api/gateway/agents"), netCall("/api/gateway/jobs?limit=20")]).then(function (settled) {
      netAgents = settled[0].status === "fulfilled" ? (settled[0].value.agents || []) : [];
      netJobs = settled[1].status === "fulfilled" ? (settled[1].value.jobs || []) : [];
      renderNetwork();
    });
  }

  function netEsc(value) {
    return String(value == null ? "" : value).replace(/[<>&"']/g, function (c) {
      return { "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function renderNetwork() {
    var host = document.getElementById("task-network-svg");
    var status = document.getElementById("task-network-status");
    if (!host) return;
    var orch = { x: 400, y: 56 };
    netPos = { __orch: orch };
    var visibleAgents = netAgents.filter(function (a) { return a.connected; });
    if (!visibleAgents.length) visibleAgents = netAgents.slice(0, 6);
    var n = visibleAgents.length;
    visibleAgents.forEach(function (agent, i) {
      var frac = n === 1 ? 0.5 : i / (n - 1);
      var angle = Math.PI * (0.12 + 0.76 * frac);
      netPos[agent.agent_id] = { x: Math.round(400 + 330 * Math.cos(angle)), y: Math.round(120 + 130 * Math.sin(angle)) };
    });

    if (!n) {
      host.innerHTML =
        '<p class="small muted table-empty">No gateway agents yet. Register a worker (External Registries or the Python worker SDK) and it will appear here live.</p>';
      if (status) status.textContent = "No gateway agents connected yet";
      return;
    }

    var connected = netAgents.filter(function (a) { return a.connected; }).length;
    if (status) {
      status.textContent =
        netAgents.length + (netAgents.length === 1 ? " gateway agent" : " gateway agents") +
        " · " + connected + " connected" +
        (visibleAgents.length < netAgents.length ? " · showing " + visibleAgents.length + " live" : "");
    }

    var edges = "";
    var nowTs = Date.now();
    visibleAgents.forEach(function (agent) {
      var p = netPos[agent.agent_id];
      var active = (netActiveUntil[agent.agent_id] || 0) > nowTs;
      edges += '<line class="gw-edge' + (active ? " gw-edge--active" : "") + '" data-edge="' + netEsc(agent.agent_id) + '" x1="' + orch.x + '" y1="' + orch.y + '" x2="' + p.x + '" y2="' + p.y + '"/>';
    });
    netJobs.forEach(function (job) {
      if (!job.caller_agent_id || !netPos[job.caller_agent_id] || !netPos[job.agent_id]) return;
      var a = netPos[job.caller_agent_id];
      var b = netPos[job.agent_id];
      edges += '<line class="gw-edge gw-edge--job" x1="' + a.x + '" y1="' + a.y + '" x2="' + b.x + '" y2="' + b.y + '"/>';
    });

    var nodes = "";
    nodes +=
      '<g class="gw-node gw-node--connected" data-agent-id="__orch" tabindex="0" role="button" aria-label="Orchestrator">' +
      '<circle class="gw-node-halo" cx="' + orch.x + '" cy="' + orch.y + '" r="27"/>' +
      '<circle class="gw-node-core" cx="' + orch.x + '" cy="' + orch.y + '" r="21"/>' +
      '<text x="' + orch.x + '" y="' + (orch.y + 4) + '" text-anchor="middle">You</text>' +
      '<text class="gw-sub" x="' + orch.x + '" y="' + (orch.y + 42) + '" text-anchor="middle">orchestrator</text></g>';
    visibleAgents.forEach(function (agent) {
      var p = netPos[agent.agent_id];
      var label = String(agent.name || agent.agent_id).slice(0, 22);
      var sub = agent.connected ? "connected" : "offline";
      nodes +=
        '<g class="gw-node' + (agent.connected ? " gw-node--connected" : "") + '" data-agent-id="' + netEsc(agent.agent_id) + '" tabindex="0" role="button" aria-label="' + netEsc(agent.name || agent.agent_id) + '">' +
        '<circle class="gw-node-halo" cx="' + p.x + '" cy="' + p.y + '" r="25"/>' +
        '<circle class="gw-node-core" cx="' + p.x + '" cy="' + p.y + '" r="19"/>' +
        '<circle cx="' + (p.x + 14) + '" cy="' + (p.y - 14) + '" r="4" fill="' + (agent.connected ? "var(--green-text)" : "var(--faint)") + '"/>' +
        '<text x="' + p.x + '" y="' + (p.y - 30) + '" text-anchor="middle">' + netEsc(label) + "</text>" +
        '<text class="gw-sub" x="' + p.x + '" y="' + (p.y + 38) + '" text-anchor="middle">' + sub + "</text></g>";
    });

    host.innerHTML =
      '<svg id="task-network-canvas" viewBox="0 0 800 300" role="img" aria-label="Live agent network">' +
      '<g id="gw-edges">' + edges + "</g>" +
      '<g id="gw-packets"></g>' +
      "<g>" + nodes + "</g></svg>";
  }

  function showAgentDetail(agentId) {
    var box = document.getElementById("task-network-detail");
    if (!box) return;
    if (agentId === "__orch") {
      box.textContent = "Orchestrator — you, delegating work through the gateway. Gateway jobs and messages below are real backend events.";
      return;
    }
    var agent = netAgents.find(function (a) { return a.agent_id === agentId; });
    if (!agent) return;
    var caps = (agent.capabilities || []).join(", ") || "none declared";
    box.textContent =
      agent.name + " · " + (agent.connected ? "connected" : "offline") +
      " · capabilities: " + caps +
      " · delivery: " + (agent.delivery_mode || "ws") +
      " · capacity " + (agent.capacity_used || 0) + "/" + (agent.capacity_max || agent.capacity || 5) +
      (agent.last_seen_at ? " · last seen " + String(agent.last_seen_at).replace("T", " ").slice(0, 19) : "");
  }

  function feedItem(text) {
    var feed = document.getElementById("task-network-feed");
    if (!feed) return;
    var first = feed.firstElementChild;
    if (first && /Live communication events/.test(first.textContent || "")) first.remove();
    var li = document.createElement("li");
    var time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    li.innerHTML = "<time>" + netEsc(time) + "</time>" + netEsc(text);
    feed.prepend(li);
    while (feed.children.length > 30) feed.lastElementChild.remove();
  }

  function animatePacket(fromId, toId) {
    var a = netPos[fromId];
    var b = netPos[toId];
    var layer = document.getElementById("gw-packets");
    if (!a || !b || !layer) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var NS = "http://www.w3.org/2000/svg";
    var circle = document.createElementNS(NS, "circle");
    circle.setAttribute("r", "4");
    circle.setAttribute("class", "gw-packet");
    var anim = document.createElementNS(NS, "animateMotion");
    anim.setAttribute("dur", "1.1s");
    anim.setAttribute("fill", "remove");
    anim.setAttribute("path", "M " + a.x + " " + a.y + " L " + b.x + " " + b.y);
    circle.appendChild(anim);
    layer.appendChild(circle);
    window.setTimeout(function () { circle.remove(); }, 1300);
  }

  function onGatewayEvent(event) {
    var d = (event && event.detail) || {};
    setLiveBadge("Live");
    var agentName = function (id) {
      var a = netAgents.find(function (x) { return x.agent_id === id; });
      return a ? a.name : id;
    };
    if (d.type === "agent_connected") {
      feedItem(agentName(d.agent_id) + " connected");
      loadNetwork();
    } else if (d.type === "agent_disconnected") {
      feedItem(agentName(d.agent_id) + " disconnected");
      loadNetwork();
    } else if (d.type === "job_dispatched") {
      netActiveUntil[d.agent_id] = Date.now() + 8000;
      feedItem("Delegated job to " + agentName(d.agent_id));
      animatePacket("__orch", d.agent_id);
    } else if (d.type === "job_completed") {
      feedItem(agentName(d.agent_id) + " completed a job");
      animatePacket(d.agent_id, "__orch");
    } else if (d.type === "job_failed" || d.type === "job_timeout") {
      feedItem(agentName(d.agent_id) + " job " + d.type.replace("job_", ""));
    } else if (d.type === "job_progress") {
      feedItem(agentName(d.agent_id) + " progress " + (d.progress != null ? d.progress + "%" : ""));
    } else if (d.type === "message" && d.message) {
      var m = d.message;
      feedItem((m.from_agent_id ? agentName(m.from_agent_id) : "You") + " → " + agentName(m.to_agent_id) + ": " + String(m.content || "").slice(0, 60));
      animatePacket(m.from_agent_id || "__orch", m.to_agent_id || "__orch");
    }
  }

  return { init: init };
});
