(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).approvals = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var WATCHED = ["awaiting_approval", "paused", "failed", "partial", "rejected", "canceled", "completed"];
  var FINISHED = ["completed", "failed", "partial", "rejected", "canceled"];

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

  function statusLabel(status) {
    if (status === "awaiting_approval") return "Waiting for approval";
    var s = String(status || "").replace(/_/g, " ");
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : "Unknown";
  }

  function badgeClass(status) {
    if (status === "awaiting_approval" || status === "paused") return "pending";
    if (status === "failed" || status === "rejected" || status === "canceled") return "failed";
    if (status === "completed") return "supported";
    if (status === "partial") return "warning";
    if (status === "running") return "running";
    return "neutral";
  }

  function runRows(run, workflowName) {
    var id = esc(run.workflow_run_id || "");
    var status = run.status || "";
    var checkpoint = run.checkpoint || {};
    var pending = checkpoint.pending_node_id || "";
    var steps = (run.result && run.result.steps) || [];
    var result = run.result || {};
    var rejection = result.rejection || {};
    var log = Array.isArray(checkpoint.approval_log) ? checkpoint.approval_log : [];
    var agentName = (steps[0] && steps[0].agent) || "—";

    var buttons = [];
    function btn(action, label, extra) {
      return '<button type="button" class="btn small secondary" data-approval-action="' + action +
        '" data-run-id="' + id + '"' + (extra || "") + ">" + label + "</button>";
    }
    if (status === "awaiting_approval") { buttons.push(btn("approve", "Approve")); buttons.push(btn("reject", "Reject")); }
    if (status === "running") buttons.push(btn("pause", "Pause"));
    if (status === "paused") { buttons.push(btn("resume", "Resume")); buttons.push(btn("recover", "Recover")); }
    if (status === "failed" || status === "partial" || status === "rejected" || status === "canceled") {
      buttons.push(btn("recover", "Recover"));
      buttons.push(btn("replay", "Replay"));
    }
    if (status === "completed") buttons.push(btn("replay", "Replay"));
    buttons.push(btn("refresh", "Refresh"));

    var approvalNote = "";
    if (status === "awaiting_approval") {
      approvalNote =
        '<p class="small"><strong>Step ' + esc(pending || "") + "</strong> awaits human approval.</p>" +
        '<input type="text" placeholder="Reviewer note (optional)" data-approval-note aria-label="Reviewer note">';
    }
    var stepsSummary = steps.length
      ? steps.length + " step(s) recorded"
      : "no steps recorded";
    var rejectionLine = rejection.node_id
      ? '<p class="small">Rejected at <strong>' + esc(rejection.node_id) + "</strong>" +
        (rejection.note ? " — " + esc(rejection.note) : "") + "</p>"
      : "";
    var logHtml = log.length
      ? '<ul class="small muted">' + log.map(function (entry) {
          return "<li>" + esc(entry.action || "") + " · " + esc(entry.node_id || "") +
            (entry.note ? " · " + esc(entry.note) : "") + "</li>";
        }).join("") + "</ul>"
      : "";

    return (
      "<tr>" +
      '<td><strong class="approval-request" title="' + esc(run.input_text || "") + '">' + esc(run.input_text || "Workflow run") + "</strong></td>" +
      "<td>" + esc(workflowName || run.workflow_id || "Workflow") + "</td>" +
      "<td>" + esc(agentName) + "</td>" +
      "<td>" + esc(fmtStamp(run.created_at)) + "</td>" +
      '<td><span class="badge ' + badgeClass(status) + '">' + esc(statusLabel(status)) + "</span></td>" +
      '<td class="approval-chev"><button type="button" class="approval-toggle" data-approval-toggle="' + id + '" aria-expanded="false" aria-label="Toggle run details"><svg><use href="#i-chevron-right"></use></svg></button></td>' +
      "</tr>" +
      '<tr class="approval-detail" data-approval-detail="' + id + '" hidden><td colspan="6">' +
      '<div data-approval-card data-status="' + esc(status) + '">' +
      '<p class="small muted">' + esc(stepsSummary) + " · " + esc(run.workflow_run_id || "") + "</p>" +
      rejectionLine +
      approvalNote +
      '<div class="approval-actions">' + buttons.join("") + "</div>" +
      logHtml +
      "</div></td></tr>"
    );
  }

  async function render() {
    var app = document.getElementById("approvals-app");
    if (!app) return;
    if (typeof isAuthenticatedSession === "function" && !isAuthenticatedSession()) {
      app.innerHTML =
        '<article class="card"><h2>Sign in to review approvals</h2>' +
        "<p>Workflow runs waiting on a human decision appear here after you sign in.</p>" +
        '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button></article>';
      return;
    }
    app.innerHTML = '<p class="small muted">Loading workflow runs…</p>';
    try {
      var workflows = (await api("/api/workflows/graph")).workflows || [];
      var names = {};
      var collected = [];
      var wanted = [];
      var filter = document.getElementById("approvals-filter");
      var mode = filter ? filter.value : "pending";
      WATCHED.forEach(function (s) { wanted.push(s); });
      for (var i = 0; i < workflows.length; i++) {
        var wf = workflows[i];
        names[wf.workflow_id] = wf.name;
        var summaries = (await api("/api/workflows/" + encodeURIComponent(wf.workflow_id) + "/runs?limit=50")).runs || [];
        var runs = [];
        for (var r = 0; r < summaries.length; r++) {
          var summary = summaries[r];
          try {
            var detail = (await api("/api/workflow-runs/" + encodeURIComponent(summary.workflow_run_id))).run || summary;
            detail._workflowName = wf.name;
            runs.push(detail);
          } catch (error) { runs.push(summary); }
        }
        collected = collected.concat(runs);
      }
      var filtered;
      if (mode === "all") {
        filtered = collected;
      } else if (mode === "decided") {
        filtered = collected.filter(function (run) { return FINISHED.indexOf(run.status) !== -1; });
      } else {
        filtered = collected.filter(function (run) { return run.status === "awaiting_approval" || run.status === "paused" || run.status === "failed" || run.status === "partial" || run.status === "rejected"; });
      }
      // awaiting approval first
      filtered.sort(function (a, b) { return (a.status === "awaiting_approval" ? -1 : 0) - (b.status === "awaiting_approval" ? -1 : 0); });
      if (!filtered.length) {
        app.innerHTML = '<article class="card"><h2>No runs in this view</h2><p>Runs awaiting human approval, paused, failed or rejected runs appear under “Pending”. Finished runs appear under “Decided”, and every run under “Overview”.</p></article>';
        return;
      }
      app.innerHTML = '<div class="table-wrap"><table class="data-table approvals-table"><thead><tr><th scope="col">Request</th><th scope="col">Workflow</th><th scope="col">Agent</th><th scope="col">Submitted</th><th scope="col">Status</th><th scope="col"><span class="sr-only">Details</span></th></tr></thead><tbody>' + filtered.slice(0, 50).map(function (run) { return runRows(run, run._workflowName); }).join("") + "</tbody></table></div>";
    } catch (error) {
      var signIn = /^sign in/i.test(String(error.message || ""));
      app.innerHTML =
        '<article class="card"><h2>' + (signIn ? "Sign in to review approvals" : "Could not load runs") + "</h2><p>" + esc(error.message) + "</p>" +
        (signIn ? '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button>' : "") +
        "</article>";
    }
  }

  async function act(runId, verb, payload, box) {
    try {
      var result = await api("/api/workflow-runs/" + encodeURIComponent(runId) + "/" + encodeURIComponent(verb), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload || {}),
      });
      if (verb === "replay" && result.run && result.run.workflow_run_id) { /* rendered list refresh */ }
    } catch (error) {
      if (box) {
        var note = document.createElement("p");
        note.className = "small muted";
        note.textContent = error.message;
        box.insertBefore(note, box.firstChild);
      }
      return;
    }
    await render();
  }

  function init() {
    render();
    var filter = document.getElementById("approvals-filter");
    if (filter) filter.addEventListener("change", render);
    var refresh = document.getElementById("approvals-refresh");
    if (refresh) refresh.addEventListener("click", render);

    var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-approvals-view]"));
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        var value = tab.getAttribute("data-approvals-view");
        if (filter) filter.value = value;
        tabs.forEach(function (other) {
          var on = other === tab;
          other.classList.toggle("is-active", on);
          other.setAttribute("aria-pressed", String(on));
        });
        render();
      });
    });

    document.addEventListener("click", async function (event) {
      var toggle = event.target.closest("[data-approval-toggle]");
      if (toggle) {
        var detail = document.querySelector('[data-approval-detail="' + toggle.getAttribute("data-approval-toggle") + '"]');
        if (detail) {
          detail.hidden = !detail.hidden;
          toggle.setAttribute("aria-expanded", String(!detail.hidden));
        }
        return;
      }
      var action = event.target.closest("[data-approval-action]");
      if (!action) return;
      var id = action.getAttribute("data-run-id");
      var verb = action.getAttribute("data-approval-action");
      var box = action.closest("[data-approval-card]");
      if (!id) return;
      if (verb === "refresh") { await render(); return; }
      var payload = {};
      var noteScope = action.closest("[data-approval-card]");
      var noteEl = noteScope && noteScope.querySelector("[data-approval-note]");
      if (noteEl) payload.note = noteEl.value;
      var noteScope2 = action.parentElement && action.parentElement.querySelector("[data-approval-note]");
      if (noteScope2) payload.note = noteScope2.value;
      var open = event.target.closest("[data-open-modal]");
      if (open && typeof globalThis.openModal === "function") { globalThis.openModal(open.getAttribute("data-open-modal")); return; }
      await act(id, verb, payload, box);
    });
    // sign-in button inside error panel
    document.addEventListener("click", function (event) {
      var open = event.target.closest("[data-open-modal]");
      if (open && typeof globalThis.openModal === "function") globalThis.openModal(open.getAttribute("data-open-modal"));
    });
  }

  return { init: init, render: render };
});
