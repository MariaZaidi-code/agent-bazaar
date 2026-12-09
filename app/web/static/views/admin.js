(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).admin = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // U11 Admin: platform.js owns the flags/overrides/webhooks/schedules/
  // cache/audit renderers; this module adds the overview from
  // GET /api/admin/stats, the export summary from GET /api/admin/export and
  // the catalog counts from GET /api/admin/analytics. Admin-only requests
  // run only after /api/auth/me confirms workspace-admin membership, so
  // guests and non-admins never trigger an administrator 401/403 from here.

  var bound = false;

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function num(value) {
    var parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }

  // ---- pure helpers (exported for tests) ---------------------------------

  function isAdmin(me) {
    if (!me || me.authenticated !== true) return false;
    var list = Array.isArray(me.workspaces) ? me.workspaces : [];
    var active = (me.workspace || {}).workspace_id;
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && list[i].workspace_id === active) {
        return String(list[i].role || "").toLowerCase() === "admin";
      }
    }
    return false;
  }

  function uptimeLabel(seconds) {
    if (seconds == null || seconds === "") return "—";
    var total = Number(seconds);
    if (!Number.isFinite(total) || total < 0) return "—";
    total = Math.floor(total);
    if (total < 60) return total + "s";
    if (total < 3600) return Math.floor(total / 60) + "m " + (total % 60) + "s";
    return Math.floor(total / 3600) + "h " + Math.floor((total % 3600) / 60) + "m";
  }

  function card(label, value, detail) {
    return (
      '<div class="metric-card"><span>' +
      esc(label) +
      "</span><strong>" +
      esc(value) +
      "</strong><small>" +
      esc(detail || "") +
      "</small></div>"
    );
  }

  function modeLabel(mode) {
    if (mode === "offline") return "Offline";
    if (mode === "live") return "Live";
    return "—";
  }

  function statsCards(stats) {
    stats = stats || {};
    var requests = stats.requests || {};
    var rate = stats.rate_limit || {};
    var jobs = Array.isArray(stats.jobs) ? stats.jobs.length : 0;
    var hooks = Array.isArray(stats.webhooks) ? stats.webhooks.length : 0;
    var cards =
      card("Version", stats.version || "—", "Server build") +
      card("Uptime", uptimeLabel(stats.uptime_seconds), "Since server start") +
      card("Mode", modeLabel(stats.mode), "Provider mode") +
      card("Requests", num(requests.requests), num(requests.errors) + " errors recorded") +
      card("Jobs", jobs, "Background jobs listed") +
      card("Webhooks", hooks, "Event subscriptions listed") +
      card("Knowledge base", stats.knowledge_available ? "Available" : "Not loaded", "Local retrieval") +
      card(
        "Rate limit",
        rate.enabled ? num(rate.requests) + " / " + num(rate.window_seconds) + "s" : "Off",
        "Per client window"
      );
    return (
      '<p class="small muted">Live snapshot from GET /api/admin/stats.</p><div class="settings-grid">' +
      cards +
      "</div>"
    );
  }

  function taskRow(row) {
    row = row || {};
    var id = row.task_id ? String(row.task_id) : "";
    var title = row.task ? String(row.task) : "Untitled task";
    if (title.length > 120) title = title.slice(0, 120) + "…";
    var status = row.status ? String(row.status) : "unknown";
    var when = "";
    if (row.created_at && typeof globalThis.formatDateTime === "function") {
      when = globalThis.formatDateTime(row.created_at);
    }
    var action = id
      ? '<a class="btn secondary small" href="/dashboard?task=' + encodeURIComponent(id) + '">Open</a>'
      : "";
    return (
      '<div class="list-row"><span><strong>' +
      esc(title) +
      "</strong><small>" +
      esc(status) +
      (when ? " · " + esc(when) : "") +
      "</small></span>" +
      action +
      "</div>"
    );
  }

  function analyticsCards(data) {
    data = data || {};
    var cards =
      card("Providers", num(data.provider_count), "Registered in the catalogue") +
      card("Tools", num(data.tool_count), "Mapped tool definitions") +
      card("Concepts", num(data.concept_count), "Ontology concepts") +
      card("Webhooks", num(data.webhook_count), "Event subscriptions") +
      card("Jobs", num(data.job_count), "Background jobs") +
      card("Mode", modeLabel(data.mode), "Provider mode");
    var rows = Array.isArray(data.recent_tasks) ? data.recent_tasks : [];
    var recent = rows.length
      ? rows.map(taskRow).join("")
      : '<p class="small muted">No recent tasks recorded.</p>';
    return (
      '<div class="metric-grid">' +
      cards +
      "</div>" +
      '<h3>Recent tasks</h3>' +
      recent +
      '<p class="small muted">Counts from GET /api/admin/analytics.</p>'
    );
  }

  function exportSummary(payload) {
    payload = payload || {};
    function count(key) {
      return Array.isArray(payload[key]) ? payload[key].length : 0;
    }
    var summary =
      count("tasks") +
      " tasks · " +
      count("providers") +
      " providers · " +
      count("tools") +
      " tools · " +
      count("trust") +
      " trust records · " +
      count("scheduled_runs") +
      " schedules · " +
      count("webhooks") +
      " webhooks";
    return (
      '<p class="small muted">Exported ' +
      esc(payload.exported_at || "—") +
      " · " +
      esc(modeLabel(payload.mode)) +
      " mode.</p>" +
      "<p>" +
      esc(summary) +
      '</p><div class="settings-data-actions"><a class="btn secondary" href="/api/admin/export" target="_blank" rel="noopener">Open full JSON export</a></div>'
    );
  }

  // ---- rendering ----------------------------------------------------------

  function fill(id, html) {
    var element = document.getElementById(id);
    if (element) element.innerHTML = html;
  }

  function errorPanel(title, error) {
    return (
      '<div class="empty-panel" role="alert"><strong>' +
      esc(title) +
      "</strong><p>" +
      esc((error && error.message) || "The request failed.") +
      "</p></div>"
    );
  }

  var LOCKED_CONTAINERS = [
    "admin-flags",
    "admin-overrides",
    "admin-webhooks",
    "admin-schedules",
    "admin-cache",
    "admin-audit",
    "admin-analytics",
    "admin-export-result",
  ];

  function setAdminControlsDisabled(disabled) {
    ["admin-refresh", "admin-export", "admin-run-due", "admin-clear-cache"].forEach(function (id) {
      var element = document.getElementById(id);
      if (element) element.disabled = disabled;
    });
    document.querySelectorAll(".admin-page form").forEach(function (form) {
      form.querySelectorAll("input, select, textarea, button").forEach(function (control) {
        control.disabled = disabled;
      });
    });
    document.querySelectorAll("#admin-flags input").forEach(function (input) {
      input.disabled = disabled;
    });
  }

  function renderLocked(me) {
    var guest = !me || me.authenticated !== true;
    var headline = guest ? "Sign in to use administrator controls" : "Administrator access required";
    var copy = guest
      ? "These controls manage workspace-wide settings and are available to signed-in workspace administrators."
      : "Your account does not have an administrator role in this workspace.";
    fill(
      "admin-stats",
      '<div class="empty-panel" role="alert"><strong>' +
        esc(headline) +
        "</strong><p>" +
        esc(copy) +
        "</p></div>"
    );
    var note = '<p class="small muted">' + esc(copy) + "</p>";
    LOCKED_CONTAINERS.forEach(function (id) {
      fill(id, note);
    });
    setAdminControlsDisabled(true);
  }

  function enableAdminControls() {
    setAdminControlsDisabled(false);
  }

  async function loadStats() {
    try {
      var stats = await api("/api/admin/stats");
      fill("admin-stats", statsCards(stats));
    } catch (error) {
      fill("admin-stats", errorPanel("Overview unavailable", error));
    }
  }

  async function loadAnalytics() {
    try {
      var payload = await api("/api/admin/analytics");
      fill("admin-analytics", analyticsCards(payload));
    } catch (error) {
      fill("admin-analytics", errorPanel("Catalog counts unavailable", error));
    }
  }

  async function showExport() {
    var box = document.getElementById("admin-export-result");
    if (!box) return;
    box.classList.remove("hidden");
    box.innerHTML = '<div class="loading-line">Preparing export summary…</div>';
    try {
      var payload = await api("/api/admin/export");
      box.innerHTML = exportSummary(payload);
    } catch (error) {
      box.innerHTML = errorPanel("Export unavailable", error);
    }
  }

  function roleLabelFromMe(me) {
    if (!me || !Array.isArray(me.workspaces)) return "Member";
    var current = me.workspace && me.workspace.workspace_id;
    var entry = me.workspaces.find(function (w) { return w.workspace_id === current; }) || me.workspaces[0];
    var role = String((entry && entry.role) || "").toLowerCase();
    if (role === "admin") return "Administrator";
    if (role === "viewer") return "Viewer";
    if (!role) return "Member";
    return role.charAt(0).toUpperCase() + role.slice(1);
  }

  function renderMembers(me) {
    var host = document.getElementById("users-members-list");
    var count = document.getElementById("users-members-count");
    if (!host) return;
    var user = me && me.user ? me.user : null;
    if (!user) {
      host.innerHTML = '<p class="small muted" style="padding:14px 18px">Sign in to view workspace members.</p>';
      if (count) count.textContent = "—";
      return;
    }
    if (count) count.textContent = "1 record · member directory unavailable in this build";
    host.innerHTML =
      '<div class="table-wrap"><table class="data-table"><thead><tr><th scope="col">Member</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">Access</th></tr></thead><tbody>' +
      "<tr><td><strong>" + esc(user.display_name || user.email || "Member") + "</strong></td><td>" + esc(user.email || "") +
      "</td><td>" + esc(roleLabelFromMe(me)) + '</td><td><span class="badge supported">Active</span></td></tr>' +
      "</tbody></table></div>";
  }

  async function init() {
    if (bound) return;
    bound = true;
    var me = null;
    try {
      me = await api("/api/auth/me");
    } catch (error) {
      me = null;
    }
    renderMembers(me);
    var usersSearch = document.getElementById("users-search");
    if (usersSearch) {
      usersSearch.addEventListener("input", function () {
        var needle = usersSearch.value.trim().toLowerCase();
        document.querySelectorAll("#users-members-list tbody tr").forEach(function (r) {
          r.hidden = !!needle && r.textContent.toLowerCase().indexOf(needle) < 0;
        });
      });
    }
    if (!isAdmin(me)) {
      renderLocked(me);
      return;
    }
    enableAdminControls();
    // platform.js already bound #admin-refresh to platformAdminLoad; this
    // second listener keeps the overview and counts in sync as well.
    var refresh = document.getElementById("admin-refresh");
    if (refresh) {
      refresh.addEventListener("click", function () {
        loadStats();
        loadAnalytics();
      });
    }
    var exportButton = document.getElementById("admin-export");
    if (exportButton) exportButton.addEventListener("click", showExport);
    await Promise.allSettled([loadStats(), loadAnalytics()]);
  }

  return {
    init: init,
    isAdmin: isAdmin,
    uptimeLabel: uptimeLabel,
    statsCards: statsCards,
    analyticsCards: analyticsCards,
    exportSummary: exportSummary,
    taskRow: taskRow,
  };
});
