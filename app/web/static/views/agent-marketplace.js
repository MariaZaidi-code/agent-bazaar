(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {})["agent-marketplace"] = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var bound = false;
  var agents = [];
  var installedIds = {};
  var rendering = false;
  var lastHtml = "";
  var filters = { category: "all", capability: "all", tab: "explore", sort: "name" };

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

  function toolName(id) {
    try {
      var tools = (typeof state !== "undefined" && state && state.tools) || [];
      var found = tools.find(function (t) { return t.id === id; });
      return found ? found.name : id;
    } catch (err) {
      return id;
    }
  }

  function filtered() {
    var list = agents.filter(function (a) {
      if (filters.tab === "installed" && !installedIds[a.agent_id]) return false;
      if (filters.category !== "all" && String(a.category || "") !== filters.category) return false;
      if (filters.capability !== "all" && (a.capabilities || []).indexOf(filters.capability) < 0) return false;
      return true;
    });
    if (filters.sort === "newest") {
      list = list.slice().sort(function (x, y) {
        return String(y.created_at || "").localeCompare(String(x.created_at || ""));
      });
    } else {
      list = list.slice().sort(function (x, y) {
        return String(x.name || "").localeCompare(String(y.name || ""));
      });
    }
    return list;
  }

  function render() {
    var host = q("agent-marketplace-list");
    if (!host || typeof agentCard !== "function") return;
    var list = filtered();
    rendering = true;
    host.innerHTML = list.length
      ? list.map(function (a) { return agentCard(a); }).join("")
      : '<article class="card"><h2>No matching agents</h2><p>No published agents match these filters.</p></article>';
    lastHtml = host.innerHTML;
    rendering = false;
    var total = q("agent-marketplace-total");
    if (total) total.textContent = list.length + (list.length === 1 ? " agent" : " agents");
    var count = q("agent-marketplace-count");
    if (count) count.textContent = String(agents.length).padStart(2, "0") + " packages";
  }

  function populateFilters() {
    var cat = q("agent-filter-category");
    var cap = q("agent-filter-capability");
    if (cat) {
      var cats = [];
      agents.forEach(function (a) {
        var c = String(a.category || "");
        if (c && cats.indexOf(c) < 0) cats.push(c);
      });
      cats.sort();
      cat.innerHTML = '<option value="all">All categories</option>' + cats.map(function (c) {
        return '<option value="' + esc(c) + '">' + esc(c) + "</option>";
      }).join("");
    }
    if (cap) {
      var caps = [];
      agents.forEach(function (a) {
        (a.capabilities || []).forEach(function (c) {
          if (caps.indexOf(c) < 0) caps.push(c);
        });
      });
      caps.sort();
      cap.innerHTML = '<option value="all">All capabilities</option>' + caps.map(function (c) {
        return '<option value="' + esc(c) + '">' + esc(toolName(c)) + "</option>";
      }).join("");
    }
  }

  function load() {
    Promise.allSettled([
      call("/api/marketplace/agents"),
      call("/api/installations").catch(function () { return { installations: [] }; }),
    ]).then(function (settled) {
      var m = settled[0].status === "fulfilled" ? settled[0].value : null;
      var inst = settled[1].status === "fulfilled" ? settled[1].value : null;
      agents = (m && m.agents) || [];
      installedIds = {};
      ((inst && inst.installations) || []).forEach(function (i) {
        if (i.agent_id) installedIds[i.agent_id] = true;
      });
      populateFilters();
      render();
    });
  }

  function init() {
    if (bound) return;
    bound = true;

    document.querySelectorAll("[data-agent-catalogue-tab]").forEach(function (tab) {
      tab.addEventListener("click", function () {
        filters.tab = tab.getAttribute("data-agent-catalogue-tab");
        document.querySelectorAll("[data-agent-catalogue-tab]").forEach(function (other) {
          var on = other === tab;
          other.classList.toggle("is-active", on);
          other.setAttribute("aria-pressed", String(on));
        });
        render();
      });
    });

    var cat = q("agent-filter-category");
    if (cat) cat.addEventListener("change", function () { filters.category = cat.value; render(); });
    var cap = q("agent-filter-capability");
    if (cap) cap.addEventListener("change", function () { filters.capability = cap.value; render(); });
    var sort = q("agent-sort");
    if (sort) sort.addEventListener("change", function () { filters.sort = sort.value; render(); });

    var reset = q("agent-filters-reset");
    if (reset) {
      reset.addEventListener("click", function () {
        filters.category = "all";
        filters.capability = "all";
        if (cat) cat.value = "all";
        if (cap) cap.value = "all";
        render();
      });
    }

    var host = q("agent-marketplace-list");
    if (host) {
      new MutationObserver(function () {
        if (!rendering && agents.length && host.innerHTML !== lastHtml) render();
      }).observe(host, { childList: true });
    }

    load();
  }

  return { init: init };
});
