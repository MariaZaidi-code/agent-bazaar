(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).health = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var bound = false;

  function q(id) { return document.getElementById(id); }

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

  function settledValue(s) {
    return s && s.status === "fulfilled" ? s.value : null;
  }

  function badge(label, cls) {
    return '<span class="badge ' + cls + '">' + esc(label) + "</span>";
  }

  function row(name, component, statusHtml) {
    return (
      "<tr><td><span class=\"dash-run-cell\"><svg><use href=\"#i-pulse\"></use></svg><span><strong>" + esc(name) +
      '</strong><span class="dash-task-id">' + esc(component) + "</span></span></span></td>" +
      "<td>Just now</td><td>" + statusHtml + "</td></tr>"
    );
  }

  async function load() {
    var host = q("service-status-app");
    var count = q("service-status-count");
    if (!host) return;
    var settled = await Promise.allSettled([
      call("/api/health"),
      call("/api/ontology"),
      call("/api/knowledge"),
      call("/api/external-agents"),
    ]);
    var health = settledValue(settled[0]);
    var ontology = settledValue(settled[1]);
    var knowledge = settledValue(settled[2]);
    var registries = settledValue(settled[3]);

    var violations = ontology && ontology.summary ? Number(ontology.summary.violations) : null;
    if (ontology && ontology.summary && Array.isArray(ontology.summary.violations)) {
      violations = ontology.summary.violations.length;
    }
    var regAgents = registries && Array.isArray(registries.agents) ? registries.agents : null;
    var regStatus;
    if (!registries) regStatus = badge("Unavailable", "neutral");
    else if (!regAgents.length) regStatus = badge("No registries yet", "neutral");
    else {
      var degraded = regAgents.filter(function (a) { return String(a.verification || "") !== "verified"; }).length;
      regStatus = degraded ? badge(degraded + " degraded", "warning") : badge("Operational", "supported");
    }

    host.innerHTML =
      '<div class="table-wrap"><table class="data-table service-table"><thead><tr><th scope="col">Service</th><th scope="col">Last check</th><th scope="col">Status</th></tr></thead><tbody>' +
      row("Execution engine", "Orchestration", health ? (String(health.status || "") === "ok" ? badge("Operational", "supported") : badge(String(health.status || "Unknown"), "warning")) : badge("Unavailable", "neutral")) +
      row("Ontology validation", "SHACL service", violations == null ? badge("Unavailable", "neutral") : violations === 0 ? badge("Operational", "supported") : badge(violations + " violations", "warning")) +
      row("Registry synchronization", "Background worker", regStatus) +
      row("Knowledge storage", "Graph database", knowledge ? (knowledge.available ? badge("Operational", "supported") : badge("Unavailable", "neutral")) : badge("Unavailable", "neutral")) +
      "</tbody></table></div>";
    if (count) count.textContent = "4 records";
  }

  function init() {
    if (bound) return;
    bound = true;
    load();

    var refresh = q("service-refresh");
    if (refresh) refresh.addEventListener("click", load);

    var search = q("service-search");
    if (search) {
      search.addEventListener("input", function () {
        var needle = search.value.trim().toLowerCase();
        document.querySelectorAll("#service-status-app tbody tr").forEach(function (r) {
          r.hidden = !!needle && r.textContent.toLowerCase().indexOf(needle) < 0;
        });
      });
    }
  }

  return { init: init };
});
