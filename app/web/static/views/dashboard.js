(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).dashboard = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var rangeDays = 7;
  var bound = false;
  var loadSeq = 0;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function q(id) {
    return document.getElementById(id);
  }

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function call(path) {
    if (typeof api === "function") return api(path);
    return fetch(path).then(function (res) {
      if (!res.ok) throw new Error("Request failed (" + res.status + ")");
      return res.json();
    });
  }

  function cached(key, path) {
    try {
      if (typeof state !== "undefined" && state && state[key]) return Promise.resolve(state[key]);
    } catch (err) {
      /* no shared state available */
    }
    return call(path);
  }

  function signedIn() {
    try {
      return typeof isAuthenticatedSession === "function" && isAuthenticatedSession();
    } catch (err) {
      return false;
    }
  }

  function isoDay(offset) {
    var d = new Date();
    d.setUTCDate(d.getUTCDate() + offset);
    return d.toISOString().slice(0, 10);
  }

  function fmtDay(iso) {
    var parts = String(iso || "").slice(0, 10).split("-");
    if (parts.length !== 3 || !parts[1] || !parts[2]) return "";
    return MONTHS[Number(parts[1]) - 1] + " " + Number(parts[2]);
  }

  function fmtStamp(iso) {
    var raw = String(iso || "");
    if (!raw) return "—";
    var day = fmtDay(raw);
    var time = raw.slice(11, 16);
    if (!day || !time) return day || "—";
    var hour = Number(time.slice(0, 2));
    if (!Number.isFinite(hour)) return day;
    var suffix = hour >= 12 ? "PM" : "AM";
    return day + ", " + (hour % 12 || 12) + ":" + time.slice(3) + " " + suffix;
  }

  function displayTaskText(text) {
    var s = String(text || "");
    var i = s.indexOf("Workflow input:");
    if (i >= 0) s = s.slice(i + "Workflow input:".length);
    var j = s.indexOf("Outputs from earlier steps:");
    if (j >= 0) s = s.slice(0, j);
    var cleaned = s.trim();
    return cleaned || String(text || "");
  }

  function fmtDuration(ms) {
    var value = Number(ms) || 0;
    if (value <= 0) return "—";
    var total = Math.round(value / 1000);
    var minutes = Math.floor(total / 60);
    var seconds = total % 60;
    if (minutes >= 60) return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
    if (minutes) return minutes + "m " + (seconds < 10 ? "0" : "") + seconds + "s";
    if (seconds) return seconds + "s";
    return Math.round(value) + " ms";
  }

  function badgeFor(status) {
    var s = String(status || "").toLowerCase();
    if (s === "completed") return "supported";
    if (s === "failed" || s === "rejected" || s === "canceled") return "failed";
    if (s === "running") return "running";
    if (s === "partial") return "warning";
    if (s.indexOf("approval") >= 0 || s === "pending" || s === "paused" || s === "awaiting_approval") return "pending";
    return "neutral";
  }

  function dotFor(status) {
    var s = String(status || "").toLowerCase();
    if (s === "completed") return "ok";
    if (s === "running") return "run";
    if (s === "failed" || s === "rejected" || s === "canceled") return "bad";
    if (s === "partial" || s.indexOf("approval") >= 0 || s === "pending" || s === "paused") return "warn";
    return "";
  }

  function labelFor(status) {
    var s = String(status || "").replace(/_/g, " ");
    if (!s) return "Unknown";
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  function niceStep(raw) {
    if (!(raw > 0)) return 1;
    var pow = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10));
    var frac = raw / pow;
    var nice = frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 5 ? 5 : 10;
    return nice * pow;
  }

  function setText(id, text) {
    var el = q(id);
    if (el) el.textContent = text;
  }

  function settledValue(settled) {
    return settled && settled.status === "fulfilled" ? settled.value : null;
  }

  function renderMetrics(data, isSignedIn) {
    var runs = data.runs || {};
    var total = Number(runs.total) || 0;
    var completed = data.completed ? Number(data.completed.total) || 0 : 0;
    var failed = data.failed ? Number(data.failed.total) || 0 : 0;
    var market = data.market && Array.isArray(data.market.agents) ? data.market.agents.length : null;
    var providers = data.monitoring && Array.isArray(data.monitoring.providers) ? data.monitoring.providers : null;

    setText("dash-m-runs", String(total));
    setText("dash-m-runs-sub", failed + (failed === 1 ? " failed run in this period" : " failed in this period"));
    setText("dash-m-rate", total ? ((completed / total) * 100).toFixed(1) + "%" : "—");
    setText("dash-m-rate-sub", completed + (completed === 1 ? " completed run" : " completed runs"));

    if (!isSignedIn) {
      setText("dash-m-agents", "—");
      setText("dash-m-agents-sub", market == null ? "Sign in to view installed agents" : market + " in the marketplace");
    } else if (data.installations && Array.isArray(data.installations.installations)) {
      setText("dash-m-agents", String(data.installations.installations.length));
      setText("dash-m-agents-sub", market == null ? "Installed in this workspace" : market + " in the marketplace");
    } else {
      setText("dash-m-agents", "—");
      setText("dash-m-agents-sub", "Unavailable");
    }

    if (providers && providers.length) {
      var seen = {};
      var count = 0;
      providers.forEach(function (row) {
        var key = String((row && (row.provider_id || row.provider)) || "");
        if (key && !seen[key]) {
          seen[key] = true;
          count += 1;
        }
      });
      setText("dash-m-providers", count ? String(count) : "—");
      setText("dash-m-providers-sub", count ? "Workspace integrations" : "Unavailable");
    } else {
      setText("dash-m-providers", "—");
      setText("dash-m-providers-sub", "Unavailable");
    }
  }

  function renderChart(data) {
    var host = q("dash-chart");
    if (!host) return;
    var runs = data.runs || {};
    var rows = Array.isArray(runs.tasks) ? runs.tasks : [];
    var total = Number(runs.total) || 0;
    setText("dash-chart-total", total + (total === 1 ? " run in this period" : " runs in this period"));

    if (!total) {
      host.innerHTML = '<p class="small muted">No runs in this period.</p>';
      return;
    }

    var days = [];
    var byDate = {};
    for (var i = 0; i < rangeDays; i += 1) {
      var slot = { date: isoDay(i - (rangeDays - 1)), completed: 0, other: 0 };
      days.push(slot);
      byDate[slot.date] = slot;
    }
    rows.forEach(function (row) {
      var slot = byDate[String(row.created_at || "").slice(0, 10)];
      if (!slot) return;
      if (row.status === "completed") slot.completed += 1;
      else slot.other += 1;
    });

    var peak = 0;
    days.forEach(function (slot) {
      peak = Math.max(peak, slot.completed + slot.other);
    });
    var step = niceStep(peak / 4);
    var top = step * 4;
    var labelStep = rangeDays <= 7 ? 1 : rangeDays <= 14 ? 2 : 5;

    var yaxis = "";
    for (var t = 4; t >= 0; t -= 1) yaxis += "<span>" + step * t + "</span>";

    var grid = "";
    for (var g = 0; g <= 4; g += 1) grid += '<i class="dash-gridline" style="bottom:' + g * 25 + '%"></i>';

    var bars = days
      .map(function (slot, index) {
        var done = Math.round((slot.completed / top) * 1000) / 10;
        var other = Math.round((slot.other / top) * 1000) / 10;
        var showLabel = index % labelStep === 0 || index === rangeDays - 1;
        return (
          '<div class="dash-day" title="' +
          esc(fmtDay(slot.date)) +
          " · " +
          slot.completed +
          " completed, " +
          slot.other +
          ' other">' +
          '<div class="dash-stack"><i class="ok" data-grow="' +
          slot.completed +
          '"></i><i class="other" data-grow="' +
          slot.other +
          '"></i><i class="gap" data-grow="' +
          Math.max(top - slot.completed - slot.other, 0) +
          '"></i></div>' +
          '<span class="dash-x">' +
          (showLabel ? esc(fmtDay(slot.date)) : "") +
          "</span></div>"
        );
      })
      .join("");

    host.innerHTML =
      '<div class="dash-yaxis">' +
      yaxis +
      '</div><div class="dash-plot"><div class="dash-gridlines">' +
      grid +
      '</div><div class="dash-bars">' +
      bars +
      "</div></div>";
    host.querySelectorAll(".dash-stack i[data-grow]").forEach(function (el) {
      el.style.flexGrow = el.getAttribute("data-grow");
    });
  }

  function renderRecent(data) {
    var body = q("dash-recent-rows");
    if (!body) return;
    var runs = data.runs || {};
    var rows = Array.isArray(runs.tasks) ? runs.tasks.slice(0, 5) : [];
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="muted">No runs in this period.</td></tr>';
      return;
    }
    body.innerHTML = rows
      .map(function (row) {
        var status = String(row.status || "");
        return (
          '<tr data-task-id="' +
          esc(row.task_id || "") +
          '" tabindex="0"><td><span class="dash-run-cell"><svg><use href="#i-flow"></use></svg><span><strong title="' +
          esc(displayTaskText(row.task) || "") +
          '">' +
          esc(displayTaskText(row.task) || row.task_id || "Untitled task") +
          '</strong><span class="dash-task-id">' +
          esc(row.task_id || "") +
          "</span></span></span></td>" +
          '<td><span class="badge ' +
          badgeFor(status) +
          '">' +
          esc(labelFor(status)) +
          "</span></td>" +
          "<td>" +
          esc(fmtStamp(row.created_at)) +
          '</td><td class="num">' +
          esc(fmtDuration(row.duration_ms)) +
          '</td><td class="dash-chev"><svg><use href="#i-chevron-right"></use></svg></td></tr>'
        );
      })
      .join("");
  }

  function statusRow(opts) {
    var tag = opts.modal ? "button" : "a";
    var attrs = opts.modal
      ? ' type="button" data-open-modal="' + esc(opts.modal) + '"'
      : ' href="' + esc(opts.href || "#") + '"';
    return (
      "<" + tag +
      ' class="dash-status-row"' +
      attrs +
      '><span class="dash-status-icon"><svg><use href="#' +
      opts.icon +
      '"></use></svg></span><span class="dash-status-copy"><strong>' +
      esc(opts.title) +
      '</strong><small class="' +
      (opts.subCls || "") +
      '">' +
      esc(opts.sub) +
      '</small></span><svg class="dash-row-arrow"><use href="#' +
      (opts.arrow || "i-chevron-right") +
      '"></use></svg></' +
      tag +
      ">"
    );
  }

  function renderStatus(data, isSignedIn) {
    var host = q("dash-status-rows");
    if (!host) return;
    var rows = [];

    if (!isSignedIn) {
      rows.push(statusRow({ modal: "auth-modal", icon: "i-shield", title: "Human approvals", sub: "Sign in to view", subCls: "signin" }));
    } else if (data.approvals) {
      var ap = data.approvals;
      var sub = ap.error
        ? "Unavailable"
        : ap.pending
          ? ap.pending + (ap.capped ? "+ pending" : ap.pending === 1 ? " pending" : " pending")
          : "All clear";
      rows.push(statusRow({ href: "/approvals", icon: "i-shield", title: "Human approvals", sub: sub, subCls: ap.error ? "" : ap.pending ? "warn" : "good" }));
    } else {
      rows.push(statusRow({ href: "/approvals", icon: "i-shield", title: "Human approvals", sub: "Unavailable" }));
    }

    var summary = data.ontology && data.ontology.summary;
    var violations = summary ? Number(summary.violations) || 0 : null;
    rows.push(
      statusRow({
        href: "/ontology",
        icon: "i-hex",
        title: "Ontology validation",
        sub: violations == null ? "Unavailable" : violations === 0 ? "Passed" : violations + (violations === 1 ? " violation" : " violations"),
        subCls: violations == null ? "" : violations === 0 ? "good" : "warn",
      })
    );

    if (!isSignedIn) {
      rows.push(statusRow({ modal: "auth-modal", icon: "i-globe", title: "Registry synchronization", sub: "Sign in to view", subCls: "signin" }));
    } else if (data.registries) {
      var rg = data.registries;
      var rsub = rg.error ? "Unavailable" : !rg.total ? "No registries yet" : rg.degraded ? rg.degraded + " degraded" : "All synced";
      rows.push(statusRow({ href: "/external-registries", icon: "i-globe", title: "Registry synchronization", sub: rsub, subCls: rg.error ? "" : rg.degraded ? "warn" : "good" }));
    } else {
      rows.push(statusRow({ href: "/external-registries", icon: "i-globe", title: "Registry synchronization", sub: "Unavailable" }));
    }

    var health = data.health;
    var healthOk = health && String(health.status || "") === "ok";
    rows.push(
      statusRow({
        href: "/monitor",
        icon: "i-pulse",
        title: "System health",
        sub: healthOk ? "Healthy" : health ? labelFor(health.status || "unknown") : "Unavailable",
        subCls: healthOk ? "good" : health ? "bad" : "",
        arrow: "i-arrow-right",
      })
    );

    host.innerHTML = rows.join("");
  }

  function renderActivity(data) {
    var host = q("dash-activity-rows");
    if (!host) return;
    var runs = data.runs || {};
    var rows = Array.isArray(runs.tasks) ? runs.tasks.slice(0, 3) : [];
    if (!rows.length) {
      host.innerHTML = '<p class="dash-empty small muted">No activity in this period.</p>';
      return;
    }
    host.innerHTML = rows
      .map(function (row) {
        return (
          '<div class="dash-activity"><i class="dash-dot ' +
          dotFor(row.status) +
          '"></i><div><strong>' +
          esc(displayTaskText(row.task) || row.task_id || "Task") +
          "</strong><span>" +
          esc(labelFor(row.status)) +
          " · " +
          esc(fmtStamp(row.created_at)) +
          "</span></div></div>"
        );
      })
      .join("");
  }

  function renderAgents(data, isSignedIn) {
    var host = q("dash-agents-rows");
    if (!host) return;
    if (!isSignedIn) {
      host.innerHTML =
        '<div class="dash-signin"><p class="small muted">Sign in to see the agents installed in this workspace.</p>' +
        '<button class="btn secondary small" type="button" data-open-modal="auth-modal">Sign in</button></div>';
      return;
    }
    if (!data.installations) {
      host.innerHTML = '<p class="dash-empty small muted">Unavailable</p>';
      return;
    }
    var rows = (Array.isArray(data.installations.installations) ? data.installations.installations : []).slice(0, 3);
    if (!rows.length) {
      host.innerHTML =
        '<p class="dash-empty small muted">No agents installed yet. <a class="text-link" href="/agent-marketplace">Browse the marketplace</a></p>';
      return;
    }
    host.innerHTML = rows
      .map(function (row) {
        var enabled = row.enabled !== false && row.enabled !== 0;
        return (
          '<div class="dash-agent"><svg><use href="#i-agent"></use></svg><strong>' +
          esc(row.name || row.agent_id || "Agent") +
          '</strong><span class="badge ' +
          (enabled ? "supported" : "neutral") +
          '">' +
          (enabled ? "Enabled" : "Paused") +
          "</span></div>"
        );
      })
      .join("");
  }

  function fetchApprovals() {
    return call("/api/workflows/graph")
      .then(function (graph) {
        var wfs = (graph && graph.workflows) || [];
        var capped = wfs.length > 8;
        var list = capped ? wfs.slice(0, 8) : wfs;
        if (!list.length) return { pending: 0, capped: false };
        return Promise.all(
          list.map(function (wf) {
            return call("/api/workflows/" + encodeURIComponent(wf.workflow_id) + "/runs?limit=50")
              .then(function (d) {
                return (d && d.runs) || [];
              })
              .catch(function () {
                return [];
              });
          })
        ).then(function (groups) {
          var pending = 0;
          groups.forEach(function (runs) {
            runs.forEach(function (run) {
              if (String((run && run.status) || "") === "awaiting_approval") pending += 1;
            });
          });
          return { pending: pending, capped: capped };
        });
      })
      .catch(function () {
        return { error: true, pending: 0 };
      });
  }

  function fetchRegistries() {
    return call("/api/external-agents")
      .then(function (data) {
        var list = (data && data.agents) || [];
        var degraded = list.filter(function (a) {
          return String((a && a.verification) || "") !== "verified";
        }).length;
        return { total: list.length, degraded: degraded };
      })
      .catch(function () {
        return { error: true };
      });
  }

  async function load() {
    if (!q("dash-overview")) return;
    var seq = ++loadSeq;
    var isSignedIn = signedIn();
    var from = isoDay(-(rangeDays - 1));

    var jobs = [
      call("/api/tasks/recent?date_from=" + from + "&limit=100"),
      call("/api/tasks/recent?date_from=" + from + "&status=completed&limit=1"),
      call("/api/tasks/recent?date_from=" + from + "&status=failed&limit=1"),
      call("/api/marketplace/agents"),
      cached("monitoring", "/api/monitoring"),
      cached("ontology", "/api/ontology"),
      call("/api/knowledge"),
      cached("health", "/api/health"),
    ];
    if (isSignedIn) {
      jobs.push(call("/api/installations"));
      jobs.push(fetchApprovals());
      jobs.push(fetchRegistries());
    }

    var settled = await Promise.allSettled(jobs);
    if (seq !== loadSeq) return;

    var data = {
      runs: settledValue(settled[0]),
      completed: settledValue(settled[1]),
      failed: settledValue(settled[2]),
      market: settledValue(settled[3]),
      monitoring: settledValue(settled[4]),
      ontology: settledValue(settled[5]),
      knowledge: settledValue(settled[6]),
      health: settledValue(settled[7]),
      installations: isSignedIn ? settledValue(settled[8]) : null,
      approvals: isSignedIn ? settledValue(settled[9]) : null,
      registries: isSignedIn ? settledValue(settled[10]) : null,
    };

    renderMetrics(data, isSignedIn);
    renderChart(data);
    renderRecent(data);
    renderStatus(data, isSignedIn);
    renderActivity(data);
    renderAgents(data, isSignedIn);
  }


  function loadGatewayPreview() {
    var host = q("dash-gateway-network");
    if (!host) return;
    Promise.allSettled([call("/api/gateway/agents"), call("/api/gateway/jobs?limit=8")]).then(function (settled) {
      var agents = settled[0].status === "fulfilled" ? (settled[0].value.agents || []) : [];
      var jobs = settled[1].status === "fulfilled" ? (settled[1].value.jobs || []) : [];
      renderGatewayPreview(agents, jobs);
    });
  }

  function renderGatewayPreview(agents, jobs) {
    var host = q("dash-gateway-network");
    if (!host) return;
    var visible = agents.filter(function (a) { return a.connected; });
    if (!visible.length) visible = agents.slice(0, 4);
    var orch = { x: 210, y: 42 };
    var pos = { __orch: orch };
    var n = visible.length;
    visible.forEach(function (agent, i) {
      var frac = n === 1 ? 0.5 : i / (n - 1);
      var angle = Math.PI * (0.15 + 0.7 * frac);
      pos[agent.agent_id] = { x: Math.round(210 + 165 * Math.cos(angle)), y: Math.round(88 + 62 * Math.sin(angle)) };
    });
    if (!n) {
      host.innerHTML = '<p class="small muted table-empty">No gateway agents connected. Register a worker to see live collaboration here.</p>';
    } else {
      var edges = "";
      visible.forEach(function (agent) {
        var p = pos[agent.agent_id];
        edges += '<line class="gw-edge" x1="' + orch.x + '" y1="' + orch.y + '" x2="' + p.x + '" y2="' + p.y + '"/>';
      });
      if (visible.length > 2) {
        visible.forEach(function (agent, i) {
          var a2 = pos[agent.agent_id];
          var b2 = pos[visible[(i + 1) % visible.length].agent_id];
          if (a2 && b2) edges += '<line class="gw-edge gw-edge--mesh" x1="' + a2.x + '" y1="' + a2.y + '" x2="' + b2.x + '" y2="' + b2.y + '"/>';
        });
      }
      (jobs || []).forEach(function (job) {
        if (job.caller_agent_id && pos[job.caller_agent_id] && pos[job.agent_id]) {
          var a = pos[job.caller_agent_id];
          var b = pos[job.agent_id];
          edges += '<line class="gw-edge gw-edge--job" x1="' + a.x + '" y1="' + a.y + '" x2="' + b.x + '" y2="' + b.y + '"/>';
        }
      });
      var nodes = "";
      nodes +=
        '<g class="gw-node gw-node--connected"><circle class="gw-node-halo" cx="' + orch.x + '" cy="' + orch.y + '" r="24"/>' +
        '<circle class="gw-node-core" cx="' + orch.x + '" cy="' + orch.y + '" r="18"/>' +
        '<text x="' + orch.x + '" y="' + (orch.y + 4) + '" text-anchor="middle">You</text>' +
        '<text class="gw-sub" x="' + orch.x + '" y="' + (orch.y + 36) + '" text-anchor="middle">orchestrator</text></g>';
      visible.forEach(function (agent) {
        var p = pos[agent.agent_id];
        nodes +=
          '<g class="gw-node' + (agent.connected ? " gw-node--connected" : "") + '">' +
          '<circle class="gw-node-halo" cx="' + p.x + '" cy="' + p.y + '" r="21"/>' +
          '<circle class="gw-node-core" cx="' + p.x + '" cy="' + p.y + '" r="16"/>' +
          '<circle cx="' + (p.x + 12) + '" cy="' + (p.y - 12) + '" r="3.5" fill="' + (agent.connected ? "var(--green-text)" : "var(--faint)") + '"/>' +
          '<text x="' + p.x + '" y="' + (p.y - 24) + '" text-anchor="middle">' + esc(String(agent.name || agent.agent_id).slice(0, 20)) + "</text>" +
          '<text class="gw-sub" x="' + p.x + '" y="' + (p.y + 32) + '" text-anchor="middle">' + (agent.connected ? "connected" : "offline") + "</text></g>";
      });
      host.innerHTML =
        '<svg id="dash-gateway-canvas" viewBox="0 0 420 190" role="img" aria-label="Live agent network preview">' +
        "<g>" + edges + "</g><g>" + nodes + "</g></svg>";
    }
    var onlineEl = q("hero-agents-online");
    if (onlineEl) onlineEl.textContent = String(agents.filter(function (a) { return a.connected; }).length);
    var doneEl = q("hero-jobs-done");
    if (doneEl) doneEl.textContent = String((jobs || []).filter(function (j) { return j.status === "completed"; }).length);
    var totalEl = q("hero-jobs-total");
    if (totalEl) totalEl.textContent = String((jobs || []).length);
    var feed = q("dash-gateway-feed");
    if (feed && jobs && jobs.length) {
      var byId = {};
      agents.forEach(function (a) { byId[a.agent_id] = a.name; });
      feed.innerHTML = jobs.slice(0, 4).map(function (job) {
        return "<li><strong>" + esc(byId[job.agent_id] || job.agent_id) + "</strong> \u00b7 " + esc(job.status || "") +
          (job.task ? " \u00b7 " + esc(String(job.task).slice(0, 48)) : "") + "</li>";
      }).join("");
    }
  }

  function onGatewayPreviewEvent(event) {
    var d = (event && event.detail) || {};
    var feed = q("dash-gateway-feed");
    if (!feed) return;
    if (d.type === "agent_connected" || d.type === "agent_disconnected") {
      loadGatewayPreview();
      return;
    }
    if (d.type !== "job_completed" && d.type !== "job_failed" && d.type !== "message") return;
    var first = feed.firstElementChild;
    if (first && /Live gateway activity/.test(first.textContent || "")) first.remove();
    var li = document.createElement("li");
    li.textContent =
      d.type === "message"
        ? "Message \u2192 " + ((d.message || {}).to_agent_id || "agent")
        : "Job " + d.type.replace("job_", "") + " \u00b7 " + (d.agent_id || "");
    feed.prepend(li);
    while (feed.children.length > 5) feed.lastElementChild.remove();
  }

  function bindRecentTable() {
    var body = q("dash-recent-rows");
    if (!body || body.dataset.dashBound) return;
    body.dataset.dashBound = "1";
    function openTask(row) {
      var id = row && row.getAttribute("data-task-id");
      if (id) window.location.href = "/dashboard?task=" + encodeURIComponent(id);
    }
    body.addEventListener("click", function (event) {
      var row = event.target.closest ? event.target.closest("tr[data-task-id]") : null;
      if (row) openTask(row);
    });
    body.addEventListener("keydown", function (event) {
      if (event.key !== "Enter") return;
      var row = event.target.closest ? event.target.closest("tr[data-task-id]") : null;
      if (row) {
        event.preventDefault();
        openTask(row);
      }
    });
  }

  function init() {
    if (!bound) {
      bound = true;
      loadGatewayPreview();
      document.addEventListener("gateway:event", onGatewayPreviewEvent);
      var strip = q("dash-task-form");
      if (strip) {
        strip.addEventListener("submit", function (event) {
          event.preventDefault();
          var input = q("dash-task-input");
          var prompt = input ? input.value.trim() : "";
          window.location.href = prompt ? "/tasks?prompt=" + encodeURIComponent(prompt) : "/tasks";
        });
      }
      var range = q("dash-range");
      if (range) {
        range.addEventListener("change", function () {
          rangeDays = Number(range.value) || 7;
          load();
        });
      }
      document.addEventListener("dash:refresh", function () {
        load();
      });
      bindRecentTable();
    }
    load();
  }

  return { init: init };
});
