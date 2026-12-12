(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).workflows = factory();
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

  var dagSeq = 0;

  // Renders a saved workflow graph as a layered SVG (one column per dependency
  // depth, edges flow left→right) plus a readable ordered-list fallback.
  // Defensive against null / non-array / malformed nodes and cyclic graphs.
  function workflowDag(nodes, nameOf) {
    var raw = Array.isArray(nodes) ? nodes : [];
    var label = typeof nameOf === "function" ? nameOf : function () { return "Unavailable agent"; };
    var valid = raw.filter(function (node) {
      return node && typeof node === "object" && typeof node.id === "string" && node.id;
    });
    var malformed = raw.length - valid.length;
    if (!valid.length) {
      return '<p class="small muted">' + (raw.length ? "This workflow has no readable steps." : "No steps.") + "</p>";
    }

    var byId = {};
    valid.forEach(function (node) { byId[node.id] = node; });

    // Dependency depth (column). Cycle-safe: an in-progress or runaway node
    // resolves to column 0 so a cyclic graph still renders instead of hanging.
    var depth = {};
    var pending = {};
    function depthOf(id, guard) {
      if (depth[id] !== undefined) return depth[id];
      if (pending[id] || guard > 64) return 0;
      pending[id] = true;
      var deps = Array.isArray(byId[id].depends_on) ? byId[id].depends_on : [];
      var best = 0;
      deps.forEach(function (dep) {
        if (typeof dep === "string" && dep in byId && dep !== id) {
          best = Math.max(best, depthOf(dep, guard + 1) + 1);
        }
      });
      pending[id] = false;
      depth[id] = best;
      return best;
    }
    valid.forEach(function (node) { depthOf(node.id, 0); });

    // Group into columns by depth, rows within a column.
    var columns = {};
    var columnOrder = [];
    valid.forEach(function (node) {
      var column = depth[node.id] || 0;
      if (!columns[column]) { columns[column] = []; columnOrder.push(column); }
      columns[column].push(node);
    });
    columnOrder.sort(function (a, b) { return a - b; });

    var COL = 210, ROW = 54, NODE_W = 176, NODE_H = 40, PAD = 16;
    var maxRows = 0;
    columnOrder.forEach(function (column) { maxRows = Math.max(maxRows, columns[column].length); });
    var width = PAD * 2 + columnOrder.length * COL;
    var height = PAD * 2 + maxRows * ROW;

    var position = {};
    columnOrder.forEach(function (column) {
      columns[column].forEach(function (node, index) {
        position[node.id] = { x: PAD + column * COL, y: PAD + index * ROW };
      });
    });

    var markerId = "wf-arrow-" + (++dagSeq);
    var edges = "";
    valid.forEach(function (node) {
      var to = position[node.id];
      if (!to) return;
      var deps = Array.isArray(node.depends_on) ? node.depends_on : [];
      deps.forEach(function (dep) {
        if (typeof dep !== "string" || dep === node.id) return;
        var from = position[dep];
        if (!from) return;
        var x1 = from.x + NODE_W, y1 = from.y + NODE_H / 2;
        var x2 = to.x, y2 = to.y + NODE_H / 2;
        var mid = (x1 + x2) / 2;
        edges += '<path class="wf-edge" d="M' + x1 + " " + y1 + " C " + mid + " " + y1 + ", " + mid + " " + y2 + ", " + x2 + " " + y2 + '" marker-end="url(#' + markerId + ')"/>';
      });
    });

    var shapes = valid
      .filter(function (node) { return position[node.id]; })
      .map(function (node) {
        var point = position[node.id];
        var name = clip(label(node.installation_id), 22);
        return (
          '<g class="wf-node" tabindex="0" role="listitem" data-step-id="' + esc(node.id) + '" data-deps="' + esc(Array.isArray(node.depends_on) ? node.depends_on.join(", ") : "") + '" aria-label="Step ' + esc(node.id) + ": " + esc(label(node.installation_id)) +
          '"><rect x="' + point.x + '" y="' + point.y + '" width="' + NODE_W + '" height="' + NODE_H + '" rx="8"/>' +
          '<text x="' + (point.x + 12) + '" y="' + (point.y + 25) + '">' + esc(name) + "</text></g>"
        );
      })
      .join("");

    var fallback = valid
      .filter(function (node) { return position[node.id]; })
      .map(function (node) {
        var deps = Array.isArray(node.depends_on)
          ? node.depends_on.filter(function (dep) { return typeof dep === "string" && dep in byId; })
          : [];
        var need = deps.length ? "needs " + deps.map(esc).join(", ") : "starts the workflow";
        return "<li>" + esc(node.id) + " — " + esc(label(node.installation_id)) + " (" + need + ")</li>";
      })
      .join("");

    var note = malformed > 0 ? '<p class="small muted">' + malformed + " step(s) could not be displayed (malformed data).</p>" : "";

    return (
      '<figure class="workflow-dag">' +
      '<svg viewBox="0 0 ' + width + " " + height + '" width="100%" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Workflow graph: ' +
      valid.length + " step(s) connected by dependency arrows, flowing left to right." +
      '"><defs><marker id="' + markerId + '" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">' +
      '<path class="wf-arrow" d="M0,0 L6,3 L0,6 z"/></marker></defs>' + edges + shapes + "</svg>" +
      '<ol class="wf-list" aria-label="Workflow steps and dependencies">' + fallback + "</ol>" + note +
      "</figure>"
    );
  }

  function runStepsHtml(steps) {
    if (!Array.isArray(steps) || !steps.length) {
      return '<p class="small muted">No step results were recorded for this run.</p>';
    }
    var maxMs = 0;
    steps.forEach(function (s) { maxMs = Math.max(maxMs, Number(s.duration_ms) || 0); });
    return (
      '<ol class="wf-steps">' +
      steps
        .map(function (step) {
          var body = step.answer || step.error || "No result";
          var meta = [];
          if (step.duration_ms != null) meta.push(step.duration_ms + "ms");
          if (step.attempts != null) meta.push("attempts " + step.attempts + (step.max_attempts ? "/" + step.max_attempts : ""));
          var metaHtml = meta.length ? ' <span class="agent-meta">· ' + esc(meta.join(" · ")) + "</span>" : "";
          var cls = String(step.status || "unknown").toLowerCase().replace(/[^a-z0-9]+/g, "-");
          return (
            '<li class="wf-step wf-step--' + esc(cls) + '"><strong>' + esc(step.agent || step.step_id || "Step") + " · " + esc(step.status || "unknown") +
            "</strong>" + metaHtml + "<br>" + esc(body) +
            (step.duration_ms != null && maxMs > 0
              ? '<span class="wf-step-bar" aria-hidden="true"><span data-fill="' + Math.max(4, Math.round((Number(step.duration_ms) / maxMs) * 100)) + '%" data-fill-prop="width"></span></span>'
              : "") +
            "</li>"
          );
        })
        .join("") +
      "</ol>"
    );
  }

  function runActionsHtml(run) {
    var id = run.workflow_run_id || "";
    var status = run.status || "";
    var checkpoint = run.checkpoint || {};
    var pending = checkpoint.pending_node_id || "";
    var buttons = [];
    function btn(action, label) {
      return '<button type="button" class="btn small secondary" data-run-action="' + action +
        '" data-run-id="' + esc(id) + '">' + label + "</button>";
    }
    if (status === "running") buttons.push(btn("pause", "Pause"));
    if (status === "paused") { buttons.push(btn("resume", "Resume")); buttons.push(btn("recover", "Recover")); }
    if (status === "failed" || status === "partial" || status === "canceled") buttons.push(btn("recover", "Recover"));
    if (status === "rejected") buttons.push(btn("recover", "Recover"));
    if (status === "failed" || status === "partial" || status === "rejected" || status === "canceled" || status === "completed") {
      buttons.push(btn("replay", "Replay"));
    }
    buttons.push(btn("refresh", "Refresh"));

    var approval = "";
    if (status === "awaiting_approval") {
      approval =
        '<div class="wf-approval">' +
        '<p class="small"><strong>Step ' + esc(pending || "") + "</strong> needs human approval before it runs.</p>" +
        '<input type="text" placeholder="Reviewer note (optional)" data-approval-note aria-label="Reviewer note">' +
        '<div class="agent-card-actions">' + btn("approve", "Approve") + btn("reject", "Reject") + "</div></div>";
    }
    var log = Array.isArray(checkpoint.approval_log) ? checkpoint.approval_log : [];
    var logHtml = log.length
      ? '<ul class="small muted">' + log.map(function (entry) {
          return "<li>" + esc(entry.action || "") + " · " + esc(entry.node_id || "") +
            (entry.note ? " · " + esc(entry.note) : "") + "</li>";
        }).join("") + "</ul>"
      : "";
    return '<div class="agent-card-actions">' + buttons.join("") + "</div>" + approval + logHtml;
  }

  async function renderRunDetail(box, runId, heading) {
    box.innerHTML = '<p class="small muted">Loading run…</p>';
    try {
      var data = await api("/api/workflow-runs/" + encodeURIComponent(runId));
      var run = data.run || {};
      var result = run.result || {};
      box.innerHTML =
        '<h3 class="wf-detail-title">' + esc(heading || "Run detail") + "</h3>" +
        '<p class="agent-meta">' + esc(run.status || "") + " · " + esc(run.created_at || "") +
        (run.finished_at ? " → " + esc(run.finished_at) : "") +
        (result.total_duration_ms != null ? " · " + result.total_duration_ms + "ms total" : "") + "</p>" +
        (run.input_text ? '<p class="wf-input"><strong>Request:</strong> ' + esc(run.input_text) + "</p>" : "") +
        runStepsHtml(result.steps) +
        runActionsHtml(run);
      if (typeof applyFills === "function") applyFills(box);
      var card = box.closest ? box.closest("[data-wf-card]") : null;
      if (card && Array.isArray(result.steps)) {
        result.steps.forEach(function (step) {
          if (!step.step_id) return;
          var node = card.querySelector('.wf-node[aria-label^="Step ' + step.step_id + ':"]');
          if (node) node.classList.add("wf-node--" + String(step.status || "unknown").toLowerCase().replace(/[^a-z0-9]+/g, "-"));
        });
      }
    } catch (error) {
      box.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
    }
  }

  async function loadRunDetail(runId, box) {
    return renderRunDetail(box, runId);
  }

  async function loadRunHistory(box, workflowId) {
    if (box.dataset.loaded === "1") {
      box.hidden = !box.hidden;
      return;
    }
    box.hidden = false;
    box.innerHTML = '<p class="small muted">Loading runs…</p>';
    try {
      var data = await api("/api/workflows/" + encodeURIComponent(workflowId) + "/runs");
      var runs = Array.isArray(data.runs) ? data.runs : [];
      box.dataset.loaded = "1";
      if (!runs.length) {
        box.innerHTML = '<p class="small muted">No runs yet. Run this workflow to build its history.</p>';
        return;
      }
      box.innerHTML =
        '<ul class="wf-run-list">' +
        runs
          .map(function (run) {
            return (
              '<li><button type="button" class="wf-run-item" data-run-detail="' + esc(run.workflow_run_id) + '">' +
              '<span class="agent-meta">' + esc(run.status) + " · " + esc(run.created_at || "") + "</span>" +
              "<strong>" + esc(run.input_text || "Workflow run") + "</strong></button></li>"
            );
          })
          .join("") +
        '</ul><div class="wf-run-detail" role="status"></div>';
    } catch (error) {
      box.dataset.loaded = "";
      box.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
    }
  }

  var stepInstallations = [];

  function stepRowHtml() {
    var options = stepInstallations
      .map(function (item) {
        return '<option value="' + esc(item.installation_id) + '">' + esc(item.name) + "</option>";
      })
      .join("");
    return (
      '<div class="wf-step-row" data-wf-step>' +
      '<select class="wf-step-agent" required aria-label="Step agent">' + options + "</select>" +
      '<label class="check-row"><input type="checkbox" class="wf-step-parallel"> Independent</label>' +
      '<label class="check-row"><input type="checkbox" class="wf-step-approval"> Approval</label>' +
      '<button class="btn small secondary" type="button" data-wf-step-remove>Remove</button>' +
      "</div>"
    );
  }

  function renderStepRows() {
    var host = document.getElementById("workflow-steps-builder");
    if (!host) return;
    host.innerHTML = stepRowHtml();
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

  function init() {
    var list = $("#workflow-list");
    var select = $("#workflow-installations");
    if (!list) return;

    list.innerHTML = '<p class="small muted">Loading workflows…</p>';

    (async function () {
      // Auth gate: a signed-out visit must not fire auth-gated calls (they
      // 401 into the console). Render the sign-in state and hide the create
      // form instead of leaving it live with an empty agent dropdown.
      var authenticated = true;
      try {
        var me = await api("/api/auth/me");
        authenticated = !!(me && me.authenticated);
      } catch (error) {
        authenticated = true;
      }
      if (!authenticated) {
        list.innerHTML =
          '<article class="card"><h2>Sign in to use workflows</h2><p>Sign in to view workspace agents.</p>' +
          '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button></article>';
        var formHost = document.getElementById("workflow-create-form");
        var formCard = formHost ? formHost.closest("article") : null;
        if (formCard) formCard.classList.add("hidden");
        return;
      }
      try {
        var results = await Promise.all([api("/api/installations"), api("/api/workflows/graph")]);
        var installations = (results[0].installations || []).filter(function (item) { return item.enabled; });
        stepInstallations = installations;
        renderStepRows();
        if (!installations.length) {
          // Nothing to build steps from yet: keep the form honest instead of
          // a Save button that can never succeed.
          var saveBtn = document.querySelector('#workflow-create-form button[type="submit"]');
          if (saveBtn) saveBtn.disabled = true;
          var hint = document.getElementById("workflow-create-message");
          if (hint) hint.textContent = "Add at least one agent from the marketplace before creating a workflow.";
        }

        var workflows = Array.isArray(results[1].workflows) ? results[1].workflows : [];
        var nameOf = function (id) {
          var found = installations.find(function (item) { return item.installation_id === id; });
          return found ? found.name : "Unavailable agent";
        };

        if (!workflows.length) {
          var emptyCount = document.getElementById("workflows-count");
          if (emptyCount) emptyCount.textContent = "0 definitions";
          list.innerHTML =
            '<article class="card"><h2>No saved workflows</h2><p>Add at least one agent to this workspace, then choose the steps to create a workflow.</p><a class="btn secondary" href="/agent-marketplace">Find an agent</a></article>';
          return;
        }

        var lastRuns = {};
        await Promise.all(workflows.map(async function (flow) {
          try {
            var data = await api("/api/workflows/" + encodeURIComponent(flow.workflow_id) + "/runs?limit=1");
            lastRuns[flow.workflow_id] = ((data.runs || [])[0]) || null;
          } catch (e) {
            lastRuns[flow.workflow_id] = null;
          }
        }));
        var countEl = document.getElementById("workflows-count");
        if (countEl) countEl.textContent = workflows.length + (workflows.length === 1 ? " definition" : " definitions");
        var rows = workflows
          .map(function (flow) {
            var nodes = flow.graph && flow.graph.nodes;
            var count = Array.isArray(nodes) ? nodes.length : 0;
            var last = lastRuns[flow.workflow_id];
            var status = last ? last.status : "";
            return (
              "<tr data-wf-row>" +
              "<td><strong>" + esc(flow.name) + '</strong><span class="dash-task-id">Version ' + esc(flow.version) + "</span></td>" +
              "<td>" + count + "</td>" +
              "<td>" + (last ? esc(fmtStamp(last.created_at)) : "—") + "</td>" +
              "<td>" + (status ? '<span class="badge ' + badgeClass(status) + '">' + esc(statusLabel(status)) + "</span>" : '<span class="badge neutral">No runs</span>') + "</td>" +
              '<td class="approval-chev"><button type="button" class="approval-toggle" data-wf-toggle="' + esc(flow.workflow_id) + '" aria-expanded="false" aria-label="Toggle workflow details"><svg><use href="#i-chevron-right"></use></svg></button></td>' +
              "</tr>" +
              '<tr class="wf-detail" data-wf-detail="' + esc(flow.workflow_id) + '" data-wf-card hidden><td colspan="5">' +
              '<div class="wf-dag-toolbar"><span class="small muted">Pipeline</span>' +
              '<button class="btn small secondary" type="button" data-wf-zoom="out">Zoom out</button>' +
              '<button class="btn small secondary" type="button" data-wf-zoom="fit">Fit</button>' +
              '<button class="btn small secondary" type="button" data-wf-zoom="in">Zoom in</button></div>' +
              '<div class="wf-dag-viewport" data-wf-viewport>' + workflowDag(nodes, nameOf) + "</div>" +
              '<p class="small muted wf-inspector" data-wf-inspector>Click a node to inspect its step, agent and dependencies.</p>' +
              '<div class="wf-actions">' +
              '<button class="btn small secondary" type="button" data-wf data-id="' + esc(flow.workflow_id) + '">Validate</button>' +
              '<button class="btn small secondary" type="button" data-wf-history data-id="' + esc(flow.workflow_id) + '">Run history</button>' +
              "</div>" +
              '<div class="wf-out" role="status" aria-live="polite"></div>' +
              '<div class="wf-history" data-history="' + esc(flow.workflow_id) + '" hidden></div>' +
              '<form class="agent-run-form" data-workflow-run="' + esc(flow.workflow_id) + '">' +
              '<label>Request<input name="input" required minlength="3" placeholder="What should these agents do?"></label>' +
              '<button class="btn primary" type="submit">Run workflow</button>' +
              '<button class="btn secondary" type="button" data-workflow-durable>Run durable</button>' +
              '<div class="agent-run-result" role="status" aria-live="polite"></div>' +
              "</form></td></tr>"
            );
          })
          .join("");
        list.innerHTML = '<div class="table-wrap"><table class="data-table workflows-table"><thead><tr><th scope="col">Workflow</th><th scope="col">Agents</th><th scope="col">Last execution</th><th scope="col">Status</th><th scope="col"><span class="sr-only">Details</span></th></tr></thead><tbody>' + rows + "</tbody></table></div>";
      } catch (error) {
        var message = String(error.message || "");
        var signIn = message.indexOf("Sign in") !== -1;
        list.innerHTML =
          '<article class="card"><h2>' + (signIn ? "Sign in to use workflows" : "Could not load workflows") +
          "</h2><p>" + esc(message) + "</p>" +
          (signIn ? '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button>' : "") +
          "</article>";
      }
    })();

    // Validate a saved workflow against the backend and show real results.
    list.addEventListener("click", async function (event) {
      var historyBtn = event.target.closest("[data-wf-history]");
      if (historyBtn) {
        var historyBox = historyBtn.closest("[data-wf-card]").querySelector(".wf-history");
        if (historyBox) await loadRunHistory(historyBox, historyBtn.dataset.id);
        return;
      }
      var runBtn = event.target.closest("[data-run-detail]");
      if (runBtn) {
        var detailBox = runBtn.closest(".wf-history").querySelector(".wf-run-detail");
        if (detailBox) await loadRunDetail(runBtn.dataset.runDetail, detailBox);
        return;
      }
      var checkBtn = event.target.closest("[data-wf]");
      if (!checkBtn) return;
      var out = checkBtn.closest("[data-wf-card]").querySelector(".wf-out");
      if (!out) return;
      out.textContent = "Validating…";
      try {
        var response = await api("/api/workflows/" + encodeURIComponent(checkBtn.dataset.id) + "/validate", { method: "POST" });
        out.innerHTML = response.valid
          ? '<span class="wf-valid">Valid.</span>'
          : '<span class="wf-invalid">Not valid.</span><br>' + (Array.isArray(response.errors) ? response.errors : []).map(esc).join("<br>");
      } catch (error) {
        out.textContent = error.message;
      }
    });

    list.addEventListener("click", function (event) {
      var toggle = event.target.closest("[data-wf-toggle]");
      if (!toggle) return;
      var detail = document.querySelector('[data-wf-detail="' + toggle.getAttribute("data-wf-toggle") + '"]');
      if (detail) {
        detail.hidden = !detail.hidden;
        toggle.setAttribute("aria-expanded", String(!detail.hidden));
      }
    });

    list.addEventListener("click", function (event) {
      var zoomBtn = event.target.closest("[data-wf-zoom]");
      if (zoomBtn) {
        var cardEl = zoomBtn.closest("[data-wf-card]");
        var viewport = cardEl && cardEl.querySelector("[data-wf-viewport]");
        if (viewport) {
          var current = Number(viewport.dataset.scale || 1);
          var mode = zoomBtn.getAttribute("data-wf-zoom");
          var next = mode === "fit" ? 1 : mode === "in" ? Math.min(2.5, current + 0.25) : Math.max(0.5, current - 0.25);
          viewport.dataset.scale = String(next);
          viewport.style.transform = "scale(" + next + ")";
          viewport.style.transformOrigin = "top left";
        }
        return;
      }
      var nodeEl = event.target.closest ? event.target.closest(".wf-node[data-step-id]") : null;
      if (nodeEl) {
        var cardEl2 = nodeEl.closest("[data-wf-card]");
        var inspector = cardEl2 && cardEl2.querySelector("[data-wf-inspector]");
        if (inspector) {
          inspector.textContent =
            "Step " + nodeEl.getAttribute("data-step-id") + " · " + (nodeEl.getAttribute("aria-label") || "") +
            " · depends on: " + (nodeEl.getAttribute("data-deps") || "nothing (starts the workflow)");
        }
      }
    });

    var wfSearch = document.getElementById("workflows-search");
    if (wfSearch) {
      wfSearch.addEventListener("input", function () {
        var needle = wfSearch.value.trim().toLowerCase();
        list.querySelectorAll("tr[data-wf-row]").forEach(function (row) {
          var show = !needle || row.textContent.toLowerCase().indexOf(needle) >= 0;
          row.hidden = !show;
          var detail = row.nextElementSibling;
          if (detail && detail.hasAttribute("data-wf-detail")) detail.hidden = !show;
        });
      });
    }

    var wfCreateBtn = document.getElementById("workflows-create");
    var wfCreatePanel = document.getElementById("workflow-create-panel");
    if (wfCreateBtn && wfCreatePanel) {
      wfCreateBtn.addEventListener("click", function () {
        wfCreatePanel.hidden = !wfCreatePanel.hidden;
        if (!wfCreatePanel.hidden) wfCreatePanel.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }

    // Durable run controls: pause / resume / recover / replay / approve / reject.
    list.addEventListener("click", async function (event) {
      var action = event.target.closest("[data-run-action]");
      if (!action) return;
      var id = action.getAttribute("data-run-id");
      var verb = action.getAttribute("data-run-action");
      var box = action.closest(".wf-run-detail") || action.closest(".agent-run-result");
      if (!id || !box) return;
      if (verb === "refresh") { await renderRunDetail(box, id); return; }
      var payload = {};
      var noteScope = action.closest(".wf-approval");
      var noteEl = noteScope && noteScope.querySelector("[data-approval-note]");
      if (noteEl) payload.note = noteEl.value;
      var actionResult = null;
      try {
        actionResult = await api("/api/workflow-runs/" + encodeURIComponent(id) + "/" + encodeURIComponent(verb), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (error) {
        var note = document.createElement("p");
        note.className = "small muted";
        note.textContent = error.message;
        box.insertBefore(note, box.firstChild);
        return;
      }
      if (verb === "replay" && actionResult && actionResult.run && actionResult.run.workflow_run_id) {
        await renderRunDetail(box, actionResult.run.workflow_run_id, "Replayed run");
      } else {
        await renderRunDetail(box, id);
      }
    });

    // Durable run launcher (separate button; keeps a single submit + testable).
    list.addEventListener("click", async function (event) {
      var trigger = event.target.closest("[data-workflow-durable]");
      if (!trigger) return;
      var form = trigger.closest("[data-workflow-run]");
      if (!form) return;
      event.preventDefault();
      if (!form.reportValidity()) return;
      var output = form.querySelector(".agent-run-result");
      trigger.disabled = true;
      output.textContent = "Starting durable run…";
      try {
        var started = await api("/api/workflows/" + encodeURIComponent(form.dataset.workflowRun) + "/runs/durable", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ input: form.elements.input.value }),
        });
        var runId = (started.run || {}).workflow_run_id;
        if (runId) await renderRunDetail(output, runId, "Durable run");
        else output.textContent = "Durable run did not start.";
        var card = form.closest("[data-wf-card]");
        var historyBox = card && card.querySelector(".wf-history");
        if (historyBox && historyBox.dataset.loaded === "1") {
          historyBox.dataset.loaded = "";
          await loadRunHistory(historyBox, form.dataset.workflowRun);
        }
      } catch (error) {
        output.textContent = error.message;
      } finally {
        trigger.disabled = false;
      }
    });

    var addStepBtn = document.getElementById("workflow-step-add");
    var builderHost = document.getElementById("workflow-steps-builder");
    if (addStepBtn && builderHost) {
      addStepBtn.addEventListener("click", function () {
        builderHost.insertAdjacentHTML("beforeend", stepRowHtml());
      });
      builderHost.addEventListener("click", function (event) {
        var remove = event.target.closest ? event.target.closest("[data-wf-step-remove]") : null;
        if (!remove) return;
        var row = remove.closest("[data-wf-step]");
        if (row && builderHost.querySelectorAll("[data-wf-step]").length > 1) row.remove();
      });
    }

    // Create a workflow: step rows become a DAG (chained or independent).
    $("#workflow-create-form")?.addEventListener("submit", async function (event) {
      event.preventDefault();
      var form = event.currentTarget;
      var rows = Array.from(document.querySelectorAll("#workflow-steps-builder [data-wf-step]"));
      var nodes = rows.map(function (row, index) {
        var agentSelect = row.querySelector(".wf-step-agent");
        var parallel = row.querySelector(".wf-step-parallel");
        var approval = row.querySelector(".wf-step-approval");
        return {
          id: "step-" + (index + 1),
          installation_id: agentSelect ? agentSelect.value : "",
          depends_on: index && !(parallel && parallel.checked) ? ["step-" + index] : [],
          require_approval: !!(approval && approval.checked),
        };
      }).filter(function (n) { return n.installation_id; });
      var message = $("#workflow-create-message");
      try {
        await api("/api/workflows/graph", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: new FormData(form).get("name"), graph: { nodes: nodes } }),
        });
        message.textContent = "Workflow saved. It is now listed below.";
        window.location.reload();
      } catch (error) {
        message.textContent = error.message;
      }
    });

    // Execute a workflow and render the real step results, then refresh history.
    list.addEventListener("submit", async function (event) {
      var form = event.target.closest("[data-workflow-run]");
      if (!form) return;
      event.preventDefault();
      var output = form.querySelector(".agent-run-result");
      var button = form.querySelector('button[type="submit"]');
      button.disabled = true;
      output.textContent = "Running steps in order…";
      try {
        var data = await api("/api/workflows/" + encodeURIComponent(form.dataset.workflowRun) + "/runs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ input: form.elements.input.value }),
        });
        var run = data.run || {};
        output.innerHTML = runStepsHtml(run.steps);
        var card = form.closest("[data-wf-card]");
        var historyBox = card && card.querySelector(".wf-history");
        if (historyBox && historyBox.dataset.loaded === "1") {
          historyBox.dataset.loaded = "";
          await loadRunHistory(historyBox, form.dataset.workflowRun);
        }
      } catch (error) {
        output.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    });
  }

  return { workflowDag: workflowDag, init: init };
});
