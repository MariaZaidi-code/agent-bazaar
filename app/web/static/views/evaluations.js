(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).evaluations = factory();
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

  var storedRows = [];

  function paint(query) {
    var app = document.getElementById("evaluations-app");
    if (!app) return;
    var q = String(query || "").trim().toLowerCase();
    var rows = storedRows.filter(function (r) {
      return !q || (r.name + " " + r.score + " " + r.mode).toLowerCase().indexOf(q) >= 0;
    });
    var count = document.getElementById("evaluations-count");
    if (count) count.textContent = storedRows.length + (storedRows.length === 1 ? " record" : " records");
    if (!rows.length) {
      app.innerHTML = '<p class="small muted">No evaluations match.</p>';
      return;
    }
    app.innerHTML =
      '<table class="data-table"><thead><tr>' +
      '<th scope="col">Evaluation</th><th scope="col">Mode</th><th scope="col">When</th>' +
      "</tr></thead><tbody>" + rows.map(function (r) {
        return "<tr><td><strong>" + esc(r.name) + "</strong>" +
          (r.score ? '<span class="dash-task-id">' + esc(r.score) + "</span>" : "") +
          '</td><td><span class="badge neutral">' + esc(r.mode || "—") + "</span></td>" +
          "<td>" + esc(r.when) + "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  async function render() {
    var app = document.getElementById("evaluations-app");
    if (!app) return;
    app.innerHTML = '<p class="small muted">Loading evaluations…</p>';
    try {
      var data = await api("/api/evaluations");
      var evals = Array.isArray(data) ? data : data.reports || data.evaluations || data.results || data.runs || [];
      if (!evals.length) {
        storedRows = [];
        var c0 = document.getElementById("evaluations-count");
        if (c0) c0.textContent = "0 records";
        app.innerHTML = '<article class="card"><h2>No evaluations recorded</h2><p>Evaluation results appear here when real evaluation runs are recorded. No fabricated metrics are shown.</p></article>';
        return;
      }
      storedRows = evals.slice(0, 200).map(function (item) {
        var summary = item.summary || {};
        var metrics = summary.metrics || {};
        var metricKeys = Object.keys(metrics).slice(0, 4);
        return {
          name: item.name || summary.suite || "Evaluation",
          mode: summary.mode || "",
          score: metricKeys.length ? metricKeys.map(function (k) { return k + "=" + metrics[k]; }).join(" · ") : "",
          when: fmtStamp(summary.generated_at || summary.created_at || item.created_at || ""),
        };
      });
      var search = document.getElementById("evaluations-search");
      paint(search ? search.value : "");
    } catch (error) {
      app.innerHTML = '<article class="card"><h2>Could not load evaluations</h2><p>' + esc(error.message) + "</p></article>";
    }
  }

  function init() {
    render();
    var search = document.getElementById("evaluations-search");
    if (search) search.addEventListener("input", function () { paint(search.value); });
  }

  return { init: init, render: render };
});
