(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).runs = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function clip(text, max) {
    var value = String(text == null ? "" : text);
    return value.length > max ? value.slice(0, max - 1) + "…" : value;
  }

  function fmtDuration(ms) {
    var number = Number(ms);
    if (!Number.isFinite(number) || number <= 0) return "—";
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.formatDuration === "function") return utils.formatDuration(number);
    return Math.round(number) + " ms";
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

  function fmtStamp(iso) {
    var raw = String(iso || "");
    if (!raw) return "—";
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var parts = raw.slice(0, 10).split("-");
    var time = raw.slice(11, 16);
    if (parts.length !== 3 || !time) return raw.replace("T", " ").slice(0, 16);
    var hour = Number(time.slice(0, 2));
    var suffix = hour >= 12 ? "PM" : "AM";
    return months[Number(parts[1]) - 1] + " " + Number(parts[2]) + ", " + (hour % 12 || 12) + ":" + time.slice(3) + " " + suffix;
  }

  function statusPill(status) {
    var s = String(status || "unknown");
    var cls = "neutral";
    if (s === "completed") cls = "supported";
    else if (s === "failed" || s === "rejected" || s === "canceled") cls = "failed";
    else if (s === "running") cls = "running";
    else if (s === "partial") cls = "warning";
    else if (s === "pending" || s === "awaiting_approval" || s === "paused") cls = "pending";
    var label = s.replace(/_/g, " ");
    label = label.charAt(0).toUpperCase() + label.slice(1);
    return '<span class="badge ' + cls + '">' + esc(label) + "</span>";
  }

  function statusClass(status) {
    var value = String(status || "unknown").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    var known = ["completed", "failed", "partial", "running", "pending", "unknown"];
    return known.indexOf(value) >= 0 ? value : "unknown";
  }

  function isSignIn(message) {
    return String(message || "").indexOf("Sign in") !== -1;
  }

  function signInCard(message) {
    return (
      '<article class="card"><h2>Sign in to review executions</h2><p>' + esc(message) +
      '</p><button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button></article>'
    );
  }

  function errorCard(title, message) {
    return '<article class="card"><h2>' + esc(title) + "</h2><p>" + esc(message) + "</p></article>";
  }

  // ---- pure helpers (unit-tested) ----------------------------------------

  // Honest overview stats computed only from the records the server returned.
  function overviewStats(tasks, total) {
    var rows = Array.isArray(tasks) ? tasks : [];
    var counts = {};
    var ms = 0;
    var timed = 0;
    var agents = {};
    rows.forEach(function (row) {
      if (!row || typeof row !== "object") return;
      var status = String(row.status || "unknown");
      counts[status] = (counts[status] || 0) + 1;
      var duration = Number(row.duration_ms);
      if (Number.isFinite(duration) && duration > 0) {
        ms += duration;
        timed += 1;
      }
      (Array.isArray(row.capabilities) ? row.capabilities : []).forEach(function (capability) {
        agents[String(capability)] = true;
      });
      (Array.isArray(row.tools) ? row.tools : []).forEach(function (tool) {
        agents[String(tool)] = true;
      });
    });
    var reportedTotal = Number(total);
    return {
      shown: rows.length,
      total: Number.isFinite(reportedTotal) ? reportedTotal : rows.length,
      counts: counts,
      avgMs: timed ? Math.round(ms / timed) : 0,
      timed: timed,
      agents: Object.keys(agents).sort(),
    };
  }

  // Merge trace events + A2A messages into one time-ordered timeline with
  // real deltas between consecutive entries.
  function mergeTimeline(trace, messages) {
    var items = [];
    (Array.isArray(trace) ? trace : []).forEach(function (event) {
      if (!event || typeof event !== "object") return;
      items.push({
        source: "trace",
        time: String(event.timestamp || ""),
        label: String(event.event_type || "event"),
        actor: String(event.actor || ""),
        detail: String(event.summary || ""),
        data: event.data && typeof event.data === "object" ? event.data : {},
      });
    });
    (Array.isArray(messages) ? messages : []).forEach(function (message) {
      if (!message || typeof message !== "object") return;
      var payload = message.payload && typeof message.payload === "object" ? message.payload : {};
      var detail = typeof payload.answer === "string" ? payload.answer : JSON.stringify(payload);
      items.push({
        source: "message",
        time: String(message.timestamp || ""),
        label: String(message.kind || "message"),
        actor: [message.sender, message.recipient].filter(Boolean).join(" → "),
        detail: clip(detail || "", 240),
        correlationId: message.correlation_id == null ? "" : String(message.correlation_id),
      });
    });
    items.sort(function (a, b) {
      return String(a.time).localeCompare(String(b.time));
    });
    items.forEach(function (item, index) {
      if (index === 0) {
        item.delta = null;
        return;
      }
      var current = Date.parse(item.time);
      var previous = Date.parse(items[index - 1].time);
      item.delta = Number.isFinite(current) && Number.isFinite(previous) ? Math.max(0, current - previous) : null;
    });
    return items;
  }

  // Real failure info: plan steps that did not complete + the stored error.
  function failureDetails(result) {
    var payload = result && typeof result === "object" ? result : {};
    var steps = (payload.plan && Array.isArray(payload.plan.steps) ? payload.plan.steps : []).filter(Boolean);
    var failures = steps
      .filter(function (step) {
        return String(step.status || "") !== "completed";
      })
      .map(function (step) {
        return {
          step: String(step.tool_name || step.capability || step.tool_id || step.id || "step"),
          status: String(step.status || "unknown"),
          error: String(step.error || ""),
        };
      });
    return { steps: failures, error: String(payload.error || "") };
  }

  // ---- rendering ----------------------------------------------------------

  function statsHtml(stats) {
    var chips = [];
    chips.push('<span class="stat-chip"><strong>' + stats.total + "</strong> matching run(s)</span>");
    chips.push('<span class="stat-chip"><strong>' + stats.shown + "</strong> shown</span>");
    Object.keys(stats.counts)
      .sort()
      .forEach(function (status) {
        chips.push(
          '<span class="stat-chip stat-chip--' + statusClass(status) + '"><strong>' +
            stats.counts[status] + "</strong> " + esc(status) + "</span>"
        );
      });
    chips.push('<span class="stat-chip"><strong>' + esc(fmtDuration(stats.avgMs)) + "</strong> avg duration" +
      (stats.timed ? " (" + stats.timed + " timed)" : "") + "</span>");
    chips.push('<span class="stat-chip"><strong>' + stats.agents.length + "</strong> agent capability(ies)</span>");
    return (
      '<p class="execution-stats-label">Overview · real records for the current filters, most recent first</p>' +
      '<div class="execution-stats">' + chips.join("") + "</div>"
    );
  }

  function rowsHtml(tasks, total) {
    if (!tasks.length) {
      return (
        '<article class="card"><h2>No runs found</h2><p>Runs you start from the dashboard or an installed agent ' +
        'appear here. Adjust the filters to widen the search.</p><a class="btn secondary" href="/dashboard">Start a task</a></article>'
      );
    }
    var rows = tasks
      .map(function (run) {
        var status = String(run.status || "unknown");
        var capabilities = Array.isArray(run.capabilities) ? run.capabilities : [];
        var tools = Array.isArray(run.tools) ? run.tools : [];
        var agents = capabilities.concat(tools).join(", ") || "Task orchestration";
        return (
          "<tr>" +
          '<td data-label="Task"><button type="button" class="run-open" data-run-id="' + esc(run.task_id) + '" title="' + esc(displayTaskText(run.task) || "Task run") + '">' +
          esc(clip(displayTaskText(run.task) || "Task run", 90)) + "</button></td>" +
          '<td data-label="Status">' + statusPill(status) + "</td>" +
          '<td data-label="Started">' + esc(fmtStamp(run.created_at)) + "</td>" +
          '<td data-label="Duration">' + esc(fmtDuration(run.duration_ms)) + "</td>" +
          '<td data-label="Agents">' + esc(clip(agents, 70)) + "</td>" +
          '<td class="dash-chev"><svg><use href="#i-chevron-right"></use></svg></td>' +
          "</tr>"
        );
      })
      .join("");
    var note =
      total > tasks.length
        ? '<p class="small muted">Showing the most recent ' + tasks.length + " of " + total + " matching runs.</p>"
        : "";
    return (
      '<div class="table-wrap"><table class="data-table runs-table"><thead><tr>' +
      '<th scope="col">Task</th><th scope="col">Status</th><th scope="col">Started</th>' +
      '<th scope="col">Duration</th><th scope="col">Agents</th><th scope="col"><span class="sr-only">Open run</span></th></tr></thead><tbody>' +
      rows + "</tbody></table></div>" + note
    );
  }

  function planningHtml(result) {
    var plan = result.plan;
    if (!plan || !Array.isArray(plan.steps) || !plan.steps.length) {
      return '<p class="small muted">No execution plan was recorded for this run.</p>';
    }
    var maxMs = 0;
    plan.steps.forEach(function (s) { maxMs = Math.max(maxMs, Number(s.latency_ms ?? s.duration_ms) || 0); });
    var steps = plan.steps
      .map(function (step) {
        var label = step.tool_name || step.capability || step.tool_id || step.id || "Step";
        return (
          "<li><strong>" + esc(label) + "</strong> · " + esc(step.status || "unknown") +
          (step.capability && step.tool_name ? ' <span class="agent-meta">' + esc(step.capability) + "</span>" : "") +
          (Number(step.latency_ms) > 0 ? ' <span class="agent-meta">' + esc(fmtDuration(step.latency_ms)) + "</span>" : "") +
          (step.error ? "<br>" + esc(step.error) : "") +
          (step.substituted_from ? '<br><span class="agent-meta">Substituted from ' + esc(step.substituted_from) + "</span>" : "") +
          (Number(step.latency_ms ?? step.duration_ms) > 0 && maxMs > 0
            ? '<span class="wf-step-bar" aria-hidden="true"><span data-fill="' + Math.max(4, Math.round((Number(step.latency_ms ?? step.duration_ms) / maxMs) * 100)) + '%" data-fill-prop="width"></span></span>'
            : "") +
          "</li>"
        );
      })
      .join("");
    var planErrors = Array.isArray(plan.errors) && plan.errors.length
      ? '<p class="wf-invalid">' + plan.errors.map(esc).join("<br>") + "</p>"
      : "";
    return '<ol class="wf-steps">' + steps + "</ol>" + planErrors;
  }

  function selectionHtml(result) {
    var subgoals = Array.isArray(result.subgoals) ? result.subgoals : [];
    if (!subgoals.length) {
      return '<p class="small muted">No agent-selection reasoning was recorded for this run.</p>';
    }
    var items = subgoals
      .map(function (goal) {
        if (!goal || typeof goal !== "object") return "";
        var deps = Array.isArray(goal.depends_on) && goal.depends_on.length
          ? " · depends on " + goal.depends_on.map(esc).join(", ")
          : "";
        return (
          "<li><strong>" + esc(goal.capability || goal.id || "subgoal") + "</strong>" +
          (goal.branch ? ' <span class="agent-meta">' + esc(goal.branch) + "</span>" : "") +
          (goal.intent ? ' <span class="agent-meta">intent: ' + esc(goal.intent) + "</span>" : "") + deps +
          (goal.description ? "<br>" + esc(goal.description) : "") +
          "</li>"
        );
      })
      .join("");
    return '<ol class="wf-steps">' + items + "</ol>";
  }

  function timelineHtml(items) {
    if (!items.length) {
      return '<p class="small muted">No trace events or messages were recorded for this run.</p>';
    }
    var rows = items
      .map(function (item) {
        var delta = item.delta == null ? "" : '<span class="tl-delta">+' + esc(fmtDuration(item.delta)) + "</span>";
        return (
          '<li class="tl-item">' +
          '<span class="tl-time">' + esc(item.time ? item.time.replace("T", " ").slice(0, 19) : "—") + "</span>" + delta +
          '<span class="tl-src tl-src--' + esc(item.source) + '">' + esc(item.source) + "</span>" +
          '<div class="tl-body"><strong>' + esc(item.label) + "</strong>" +
          (item.actor ? ' <span class="agent-meta">' + esc(item.actor) + "</span>" : "") +
          (item.detail ? "<p>" + esc(clip(item.detail, 300)) + "</p>" : "") +
          "</div></li>"
        );
      })
      .join("");
    return '<ol class="run-timeline">' + rows + "</ol>";
  }

  function evidenceHtml(result) {
    var lists = Array.isArray(result.candidate_lists) ? result.candidate_lists : [];
    if (!lists.length) {
      return '<p class="small muted">No candidate evidence was recorded for this run.</p>';
    }
    var blocks = lists
      .map(function (list) {
        if (!list || typeof list !== "object") return "";
        var candidates = (Array.isArray(list.candidates) ? list.candidates : []).slice(0, 5);
        var rows = candidates
          .map(function (candidate) {
            if (!candidate || typeof candidate !== "object") return "";
            var tool = candidate.tool && typeof candidate.tool === "object" ? candidate.tool : {};
            var reasons = Array.isArray(candidate.reasons) ? candidate.reasons : [];
            return (
              "<li><strong>" + esc(tool.name || tool.id || "tool") + "</strong>" +
              (Number.isFinite(Number(candidate.score)) ? ' · score ' + esc(Number(candidate.score).toFixed(3)) : "") +
              (Number.isFinite(Number(candidate.rank)) && Number(candidate.rank) > 0 ? " · rank " + esc(candidate.rank) : "") +
              (reasons.length ? "<br>" + esc(clip(reasons.join("; "), 220)) : "") +
              "</li>"
            );
          })
          .join("");
        return (
          '<div class="run-evidence"><p class="agent-meta">' + esc(list.capability || list.subgoal_id || "candidates") +
          (Array.isArray(list.candidates) && list.candidates.length > 5
            ? " · top 5 of " + list.candidates.length
            : "") + "</p>" +
          (rows ? '<ul class="wf-steps">' + rows + "</ul>" : '<p class="small muted">Candidate list was empty.</p>') +
          "</div>"
        );
      })
      .join("");
    return blocks;
  }

  function failureHtml(result) {
    var failures = failureDetails(result);
    if (!failures.steps.length && !failures.error) {
      if (String(result.status || "") === "completed") return "";
      return '<p class="small muted">The run did not complete, but no step-level error was recorded.</p>';
    }
    var rows = failures.steps
      .map(function (failure) {
        return (
          "<li><strong>" + esc(failure.step) + "</strong> · " + esc(failure.status) +
          (failure.error ? "<br>" + esc(failure.error) : "") + "</li>"
        );
      })
      .join("");
    return (
      (failures.error ? '<p class="wf-invalid">' + esc(failures.error) + "</p>" : "") +
      (rows ? '<ol class="wf-steps">' + rows + "</ol>" : "")
    );
  }

  function correlationHtml(messages) {
    var ids = [];
    (Array.isArray(messages) ? messages : []).forEach(function (message) {
      var id = message && message.correlation_id != null ? String(message.correlation_id) : "";
      if (id && ids.indexOf(id) === -1) ids.push(id);
    });
    if (!ids.length) return "";
    return (
      '<section class="run-section"><h3>Correlation</h3>' +
      '<p class="agent-meta">' + ids.length + " correlation id(s) across " +
      (Array.isArray(messages) ? messages.length : 0) + " message(s)</p>" +
      '<ul class="run-corr">' + ids.map(function (id) { return "<li>" + esc(id) + "</li>"; }).join("") + "</ul></section>"
    );
  }

  function collabStage(label, state, detail) {
    return (
      '<li class="collab-stage collab-stage--' + state + '"><strong>' + esc(label) + "</strong><small>" + esc(detail) + "</small></li>"
    );
  }

  function collabHtml(result) {
    var subgoals = Array.isArray(result.subgoals) ? result.subgoals : [];
    var plan = result.plan && typeof result.plan === "object" ? result.plan : {};
    var steps = Array.isArray(plan.steps) ? plan.steps : [];
    var lists = Array.isArray(result.candidate_lists) ? result.candidate_lists : [];
    var tools = [];
    steps.forEach(function (s) {
      if (s && s.tool_name && tools.indexOf(s.tool_name) < 0) tools.push(s.tool_name);
    });
    var completed = steps.filter(function (s) { return s && s.status === "completed"; }).length;
    var hasClaims = lists.some(function (l) {
      return asArraySafe(l && l.candidates).some(function (c) {
        return c && c.tool && Array.isArray(c.tool.claims) && c.tool.claims.length;
      });
    });
    var failed = String(result.status || "") === "failed";
    return (
      '<section class="run-section"><h3>Collaboration</h3><ol class="collab-strip">' +
      collabStage("Client Agent", "done", clip(result.task || "Task received", 48)) +
      collabStage(
        "Planner Agent",
        subgoals.length ? "done" : "pending",
        subgoals.length ? subgoals.length + " sub-goal(s) decomposed" : "No decomposition recorded"
      ) +
      collabStage(
        "Mapper Agent",
        steps.length ? "done" : "pending",
        steps.length ? "Compatibility checked for " + steps.length + " step(s)" : "No mapping checks recorded"
      ) +
      collabStage(
        "Broker Agent",
        lists.length ? "done" : steps.length ? "done" : "pending",
        tools.length
          ? "Selected: " + clip(tools.join(", "), 60)
          : lists.length
            ? "Ranked candidates for " + lists.length + " subgoal(s)"
            : "No selection recorded"
      ) +
      collabStage(
        "Auditor Agent",
        hasClaims ? "done" : "pending",
        hasClaims ? "Claims verified against evidence" : "No claim verification recorded"
      ) +
      collabStage(
        "Provider execution",
        failed && steps.length ? "failed" : steps.length ? "done" : "pending",
        steps.length ? completed + "/" + steps.length + " step(s) completed" : "No provider execution recorded"
      ) +
      "</ol></section>"
    );
  }

  function asArraySafe(value) {
    return Array.isArray(value) ? value : [];
  }

  function detailHtml(result, messages, messageError) {
    var trace = Array.isArray(result.trace) ? result.trace : [];
    var status = String(result.status || "unknown");
    var metrics = result.metrics && typeof result.metrics === "object" ? result.metrics : {};
    var warnings = Array.isArray(result.warnings) ? result.warnings : [];
    var head =
      '<div class="agent-meta"><span class="run-status run-status--' + statusClass(status) + '">' + esc(status) +
      "</span> · " + esc(result.task_id) + " · " + esc(String(result.created_at || "").replace("T", " ").slice(0, 19)) +
      " · " + esc(fmtDuration(result.duration_ms)) +
      (result.mode ? " · mode " + esc(result.mode) : "") +
      (result.reasoning_mode ? " · " + esc(result.reasoning_mode) : "") +
      (Number(metrics.tokens) > 0 ? " · " + esc(metrics.tokens) + " tokens" : "") +
      "</div>";
    var answer =
      '<section class="run-section"><h3>Result</h3><p>' + esc(result.task) + "</p>" +
      '<div class="run-answer">' + esc(result.answer || result.error || "No answer was saved.") + "</div>" +
      (warnings.length
        ? '<ul class="wf-steps">' + warnings.map(function (warning) { return "<li>" + esc(warning) + "</li>"; }).join("") + "</ul>"
        : "") +
      "</section>";
    var failure = failureHtml(result);
    var timeline = mergeTimeline(trace, messages);
    var messageNote = messageError
      ? '<p class="small muted">Messages unavailable: ' + esc(messageError) + "</p>"
      : "";
    return (
      head +
      collabHtml(result) +
      '<div class="exec-grid">' +
      '<section class="run-section"><h3>Timeline</h3>' + messageNote + timelineHtml(timeline) + "</section>" +
      "<div>" +
      '<section class="run-section"><h3>Planning</h3>' + planningHtml(result) + "</section>" +
      '<section class="run-section"><h3>Agent selection</h3>' + selectionHtml(result) + "</section>" +
      "</div>" +
      '<section class="run-section"><h3>Evidence</h3>' + evidenceHtml(result) + "</section>" +
      "</div>" +
      answer +
      (failure ? '<section class="run-section run-section--failure"><h3>Failure details</h3>' + failure + "</section>" : "") +
      correlationHtml(messages) +
      '<details class="run-raw"><summary>Raw trace events (' + trace.length + ")</summary>" +
      '<pre class="run-trace">' + esc(JSON.stringify(trace, null, 2)) + "</pre></details>"
    );
  }

  function workflowRunsDetailHtml(run) {
    var result = run.result && typeof run.result === "object" ? run.result : {};
    var steps = Array.isArray(result.steps) ? result.steps : [];
    var stepRows = steps.length
      ? steps
          .map(function (step) {
            if (!step || typeof step !== "object") return "";
            var body = step.error || step.answer || "No result recorded.";
            return (
              "<li><strong>" + esc(step.agent || step.step_id || "Step") + " · " + esc(step.status || "unknown") +
              "</strong><br>" + esc(clip(body, 400)) +
              (step.task_id ? '<br><span class="agent-meta">task ' + esc(step.task_id) + "</span>" : "") +
              "</li>"
            );
          })
          .join("")
      : '<p class="small muted">No step results were recorded for this run.</p>';
    return (
      '<div class="agent-meta"><span class="run-status run-status--' + statusClass(run.status) + '">' +
      esc(String(run.status || "unknown")) + "</span> · " + esc(String(run.created_at || "")) +
      (run.finished_at ? " → " + esc(String(run.finished_at)) : "") + "</div>" +
      (run.input_text ? '<p class="wf-input"><strong>Request:</strong> ' + esc(run.input_text) + "</p>" : "") +
      '<ol class="wf-steps">' + stepRows + "</ol>"
    );
  }

  // ---- init ---------------------------------------------------------------

  async function init() {
    var list = document.getElementById("execution-run-list");
    var detail = document.getElementById("execution-run-detail");
    var stats = document.getElementById("execution-stats");
    if (!list || !detail) return;

    var search = document.getElementById("run-search");
    var statusFilter = document.getElementById("run-status-filter");
    var agentFilter = document.getElementById("run-agent-filter");
    var dateFrom = document.getElementById("run-date-from");
    var dateTo = document.getElementById("run-date-to");
    var dateRange = document.getElementById("run-date-range");
    var runsCount = document.getElementById("runs-count");
    var wfSelect = document.getElementById("workflow-runs-select");
    var wfList = document.getElementById("workflow-runs-list");
    var wfDetail = document.getElementById("workflow-runs-detail");

    // Auth gate: /api/auth/me answers 200 with an authenticated flag, so a
    // signed-out visit shows sign-in states without firing auth-gated calls.
    var authenticated = true;
    try {
      var me = await api("/api/auth/me");
      authenticated = !!(me && me.authenticated);
    } catch (error) {
      authenticated = true;
    }
    if (!authenticated) {
      if (stats) stats.innerHTML = "";
      list.innerHTML = signInCard("Sign in to review your task runs.");
      if (wfList) wfList.innerHTML = signInCard("Sign in to review workflow runs.");
      if (wfSelect) {
        wfSelect.innerHTML = '<option value="">Sign in required</option>';
        wfSelect.disabled = true;
      }
      if (wfDetail) wfDetail.innerHTML = "";
      return;
    }

    function mergeAgentOptions(rows) {
      if (!agentFilter) return;
      var seen = {};
      Array.from(agentFilter.options).forEach(function (option) {
        if (option.value) seen[option.value] = true;
      });
      var found = [];
      rows.forEach(function (row) {
        var values = (Array.isArray(row.capabilities) ? row.capabilities : [])
          .concat(Array.isArray(row.tools) ? row.tools : []);
        values.forEach(function (value) {
          var key = String(value);
          if (key && !seen[key]) {
            seen[key] = true;
            found.push(key);
          }
        });
      });
      found.sort().forEach(function (value) {
        var option = document.createElement("option");
        option.value = value;
        option.textContent = value;
        agentFilter.appendChild(option);
      });
    }

    var loadSeq = 0;
    async function load() {
      var seq = ++loadSeq;
      var params = new URLSearchParams({ limit: "100" });
      var q = search && search.value ? search.value.trim() : "";
      if (q) params.set("q", q);
      if (statusFilter && statusFilter.value) params.set("status", statusFilter.value);
      if (agentFilter && agentFilter.value) params.set("capability", agentFilter.value);
      if (dateFrom && dateFrom.value) params.set("date_from", dateFrom.value);
      if (dateTo && dateTo.value) params.set("date_to", dateTo.value);
      if (dateRange && dateRange.value && dateRange.value !== "0" && !params.has("date_from")) {
        var days = Number(dateRange.value);
        if (days === 1) {
          params.set("date_from", new Date(Date.now() - 86400000).toISOString().slice(0, 19));
        } else {
          var from = new Date();
          from.setUTCDate(from.getUTCDate() - (days - 1));
          params.set("date_from", from.toISOString().slice(0, 10));
        }
      }
      list.innerHTML = '<p class="small muted">Loading runs…</p>';
      try {
        var data = await api("/api/tasks/recent?" + params.toString());
        if (seq !== loadSeq) return;
        var rows = Array.isArray(data.tasks) ? data.tasks : [];
        var total = Number(data.total);
        if (stats) stats.innerHTML = statsHtml(overviewStats(rows, Number.isFinite(total) ? total : rows.length));
        if (runsCount) runsCount.textContent = (Number.isFinite(total) ? total : rows.length) + " matching runs";
        mergeAgentOptions(rows);
        list.innerHTML = rowsHtml(rows, Number.isFinite(total) ? total : rows.length);
      } catch (error) {
        if (seq !== loadSeq) return;
        if (stats) stats.innerHTML = "";
        list.innerHTML = isSignIn(error.message)
          ? signInCard(error.message)
          : errorCard("Could not load runs", error.message);
      }
    }

    await load();

    var debounce = null;
    function scheduleLoad() {
      if (debounce) window.clearTimeout(debounce);
      debounce = window.setTimeout(load, 250);
    }
    if (search) search.addEventListener("input", scheduleLoad);
    [statusFilter, agentFilter, dateFrom, dateTo, dateRange].forEach(function (control) {
      if (control) control.addEventListener("change", load);
    });

    list.addEventListener("click", async function (event) {
      var button = event.target.closest("[data-run-id]");
      if (!button) return;
      detail.innerHTML = '<p class="small muted">Loading run…</p>';
      var taskId = button.dataset.runId;
      var settled = await Promise.allSettled([
        api("/api/tasks/" + encodeURIComponent(taskId)),
        api("/api/tasks/" + encodeURIComponent(taskId) + "/messages"),
      ]);
      if (settled[0].status === "rejected") {
        var reason = settled[0].reason;
        detail.innerHTML = isSignIn(reason && reason.message)
          ? signInCard(reason && reason.message)
          : errorCard("Run details unavailable", reason && reason.message);
        return;
      }
      var result = settled[0].value;
      var messages = [];
      var messageError = "";
      if (settled[1].status === "fulfilled" && settled[1].value && Array.isArray(settled[1].value.messages)) {
        messages = settled[1].value.messages;
      } else if (settled[1].status === "rejected") {
        messageError = String((settled[1].reason && settled[1].reason.message) || "unknown error");
      }
      detail.innerHTML = detailHtml(result, messages, messageError);
      if (typeof applyFills === "function") applyFills(detail);
    });

    // Workflow runs: integrated per-workflow until a global list is registered.
    if (wfSelect && wfList) {
      wfList.innerHTML = '<p class="small muted">Loading workflows…</p>';
      try {
        var data = await api("/api/workflows/graph");
        var workflows = Array.isArray(data.workflows) ? data.workflows : [];
        if (!workflows.length) {
          wfSelect.innerHTML = '<option value="">No saved workflows</option>';
          wfList.innerHTML =
            '<p class="small muted">No saved workflows yet. Create one on the Workflows page, then its runs appear here.</p>';
        } else {
          wfSelect.innerHTML =
            '<option value="">Choose a workflow</option>' +
            workflows
              .map(function (flow) {
                return '<option value="' + esc(flow.workflow_id) + '">' + esc(flow.name) + "</option>";
              })
              .join("");
          wfList.innerHTML = '<p class="small muted">Choose a workflow to list its runs.</p>';
        }
      } catch (error) {
        wfSelect.innerHTML = '<option value="">Unavailable</option>';
        wfList.innerHTML = isSignIn(error.message)
          ? signInCard(error.message)
          : errorCard("Could not load workflows", error.message);
      }

      wfSelect.addEventListener("change", async function () {
        var workflowId = wfSelect.value;
        if (wfDetail) wfDetail.innerHTML = "";
        if (!workflowId) {
          wfList.innerHTML = '<p class="small muted">Choose a workflow to list its runs.</p>';
          return;
        }
        wfList.innerHTML = '<p class="small muted">Loading runs…</p>';
        try {
          var history = await api("/api/workflows/" + encodeURIComponent(workflowId) + "/runs");
          var runs = Array.isArray(history.runs) ? history.runs : [];
          if (!runs.length) {
            wfList.innerHTML = '<p class="small muted">No runs yet for this workflow.</p>';
            return;
          }
          wfList.innerHTML =
            '<ul class="wf-run-list">' +
            runs
              .map(function (run) {
                return (
                  '<li><button type="button" class="wf-run-item" data-wf-run="' + esc(run.workflow_run_id) + '">' +
                  '<span class="agent-meta">' + esc(run.status) + " · " + esc(String(run.created_at || "")) +
                  "</span><strong>" + esc(clip(run.input_text || "Workflow run", 90)) + "</strong></button></li>"
                );
              })
              .join("") +
            "</ul>";
        } catch (error) {
          wfList.innerHTML = isSignIn(error.message)
            ? signInCard(error.message)
            : errorCard("Could not load workflow runs", error.message);
        }
      });

      wfList.addEventListener("click", async function (event) {
        var button = event.target.closest("[data-wf-run]");
        if (!button || !wfDetail) return;
        wfDetail.innerHTML = '<p class="small muted">Loading run…</p>';
        try {
          var data = await api("/api/workflow-runs/" + encodeURIComponent(button.dataset.wfRun));
          wfDetail.innerHTML = workflowRunsDetailHtml((data && data.run) || {});
        } catch (error) {
          wfDetail.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
        }
      });
    }
  }

  return {
    init: init,
    overviewStats: overviewStats,
    mergeTimeline: mergeTimeline,
    failureDetails: failureDetails,
    statusClass: statusClass,
  };
});
