(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).audit = factory();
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

  var ACTION_LABELS = {
    "account.signed_in": "Signed in",
    "skill.created": "Skill created",
    "skill.installed": "Skill installed",
    "workflow.durable_started": "Durable workflow started",
    "workflow.graph_created": "Workflow created",
    "workflow.run": "Workflow run",
  };

  function friendlyAction(action) {
    var raw = String(action || "");
    if (ACTION_LABELS[raw]) return ACTION_LABELS[raw];
    var s = raw.replace(/\./g, " · ").replace(/_/g, " ");
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : "Event";
  }

  async function render() {
    var app = document.getElementById("audit-app");
    if (!app) return;
    var filter = document.getElementById("audit-filter");
    var q = filter ? filter.value.trim().toLowerCase() : "";
    app.innerHTML = '<p class="small muted">Loading audit log…</p>';
    try {
      var data = await api("/api/audit?limit=200");
      var entries = data.entries || [];
      if (q) {
        entries = entries.filter(function (e) {
          return JSON.stringify(e).toLowerCase().indexOf(q) !== -1;
        });
      }
      var countEl = document.getElementById("audit-count");
      if (countEl) countEl.textContent = entries.length + (entries.length === 1 ? " record" : " records");
      var rows = entries
        .map(function (e) {
          var action = e.action || e.event_type || e.type || "";
          return (
            "<tr><td><strong>" + esc(friendlyAction(action)) + "</strong>" +
            (action ? '<span class="dash-task-id">' + esc(action) + "</span>" : "") + "</td>" +
            "<td>" + esc(e.detail ? String(e.detail).slice(0, 120) : e.summary || e.message || "") + "</td>" +
            "<td>" + esc(fmtStamp(e.created_at || e.timestamp || "")) + "</td></tr>"
          );
        })
        .join("");
      app.innerHTML =
        '<table class="data-table"><thead><tr>' +
        '<th scope="col">Event</th><th scope="col">Detail</th><th scope="col">Timestamp</th>' +
        "</tr></thead><tbody>" + (rows || '<tr><td colspan="3" class="muted">No audit events match.</td></tr>') + "</tbody></table>";
    } catch (error) {
      app.innerHTML =
        '<article class="card"><h2>Could not load audit log</h2><p>' + esc(error.message) + "</p>" +
        (/^sign in/i.test(String(error.message || "")) ? '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button>' : "") +
        "</article>";
    }
  }

  function init() {
    render();
    var filter = document.getElementById("audit-filter");
    if (filter) filter.addEventListener("input", render);
    var refresh = document.getElementById("audit-refresh");
    if (refresh) refresh.addEventListener("click", render);

    var exportBtn = document.getElementById("audit-export");
    if (exportBtn) {
      exportBtn.addEventListener("click", async function () {
        exportBtn.disabled = true;
        try {
          var data = await api("/api/audit?limit=200");
          var entries = data.entries || [];
          if (!entries.length) {
            if (typeof toast === "function") toast("No audit entries to export yet.", "bad");
            return;
          }
          var cols = [
            ["When", function (e) { return e.created_at || e.timestamp || ""; }],
            ["Action", function (e) { return e.action || e.event_type || e.type || ""; }],
            ["Actor", function (e) { return e.user_id || e.actor || e.actor_user_id || ""; }],
            ["Detail", function (e) { return e.detail || e.summary || e.message || ""; }],
          ];
          function cell(value) {
            return '"' + String(value == null ? "" : value).replace(/"/g, '""') + '"';
          }
          var csv =
            cols.map(function (c) { return cell(c[0]); }).join(",") +
            "\r\n" +
            entries
              .map(function (entry) {
                return cols.map(function (c) { return cell(c[1](entry)); }).join(",");
              })
              .join("\r\n");
          var blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
          var url = URL.createObjectURL(blob);
          var link = document.createElement("a");
          link.href = url;
          link.download = "audit-log.csv";
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
          if (typeof toast === "function") toast("Audit log exported.", "ok");
        } catch (error) {
          if (typeof toast === "function") toast("Could not export the audit log: " + error.message, "bad");
        } finally {
          exportBtn.disabled = false;
        }
      });
    }

    document.addEventListener("click", function (event) {
      var open = event.target.closest("[data-open-modal]");
      if (open && typeof globalThis.openModal === "function") globalThis.openModal(open.getAttribute("data-open-modal"));
    });
  }

  return { init: init, render: render };
});
