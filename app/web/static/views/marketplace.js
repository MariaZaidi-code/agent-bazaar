(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).marketplace = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var bound = false;
  var providers = [];
  var filters = { tab: "explore", capability: "all", connection: "all", sort: "name", query: "" };
  var shownLimit = 20;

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

  function connectionOf(p) {
    var h = p.health || {};
    var calls = Number(h.calls) || 0;
    var score = Number(h.health_score);
    if (calls === 0) return { key: "idle", label: "Idle", cls: "neutral" };
    if (!Number.isFinite(score) || score >= 90) return { key: "operational", label: "Operational", cls: "supported" };
    if (score >= 50) return { key: "degraded", label: "Degraded", cls: "warning" };
    return { key: "degraded", label: "Degraded", cls: "failed" };
  }

  function primaries() {
    return providers.filter(function (p) { return !p.mirror_of; });
  }

  function backupOf(p) {
    if (!p.tool_id) return null;
    return providers.find(function (x) { return x.mirror_of === p.tool_id; }) || null;
  }

  function filtered() {
    var list = primaries().filter(function (p) {
      var conn = connectionOf(p);
      if (filters.tab === "connected" && !(Number((p.health || {}).calls) > 0)) return false;
      if (filters.capability !== "all" && String(p.capability || "") !== filters.capability) return false;
      if (filters.connection !== "all" && conn.key !== filters.connection) return false;
      if (filters.query) {
        var hay = [p.provider_id, p.tool_name, p.capability, p.tool_id].join(" ").toLowerCase();
        if (hay.indexOf(filters.query) < 0) return false;
      }
      return true;
    });
    if (filters.sort === "calls") {
      list = list.slice().sort(function (x, y) {
        return (Number((y.health || {}).calls) || 0) - (Number((x.health || {}).calls) || 0);
      });
    } else if (filters.sort === "health") {
      list = list.slice().sort(function (x, y) {
        return (Number((y.health || {}).health_score) || 0) - (Number((x.health || {}).health_score) || 0);
      });
    } else {
      list = list.slice().sort(function (x, y) {
        return String(x.provider_id || "").localeCompare(String(y.provider_id || ""));
      });
    }
    return list;
  }

  function toolDetail(label, p) {
    if (!p) return "";
    var h = p.health || {};
    var latency = Number(h.avg_latency_ms);
    return (
      "<dt>" + esc(label) + "</dt><dd><strong>" + esc(p.tool_name || p.tool_id || "") + "</strong> · " +
      esc(p.capability || "") + " · " + esc(p.execution || "") +
      " · calls " + esc(h.calls != null ? h.calls : 0) +
      " · errors " + esc(h.errors != null ? h.errors : 0) +
      (latency > 0 ? " · avg " + Math.round(latency) + " ms" : "") +
      " · health " + esc(h.health_score != null ? h.health_score : "—") + "</dd>"
    );
  }

  function render() {
    var host = q("provider-list");
    if (!host) return;
    var list = filtered();
    var count = q("providers-count");
    if (count) count.textContent = list.length + (list.length === 1 ? " provider" : " providers") + " · " + primaries().length + " primary integrations";

    if (!list.length) {
      host.innerHTML = '<p class="small muted table-empty">No providers match these filters.</p>';
      return;
    }

    var visible = list.slice(0, shownLimit);
    var rows = visible.map(function (p) {
      var conn = connectionOf(p);
      var backup = backupOf(p);
      var toolsText = (p.tool_name || p.tool_id || "") + (backup ? " + backup mirror" : "");
      return (
        "<tr>" +
        '<td><span class="dash-run-cell"><svg><use href="#i-box"></use></svg><span><strong>' + esc(p.provider_id) + '</strong><span class="dash-task-id">' + esc(toolsText) + "</span></span></span></td>" +
        "<td>" + esc(p.capability || "—") + "</td>" +
        "<td>" + esc(p.execution || "—") + "</td>" +
        '<td><span class="badge ' + conn.cls + '">' + conn.label + "</span></td>" +
        '<td class="approval-chev"><button type="button" class="approval-toggle" data-provider-toggle="' + esc(p.provider_id) + '" aria-expanded="false" aria-label="Toggle provider details"><svg><use href="#i-chevron-right"></use></svg></button></td>' +
        "</tr>" +
        '<tr class="provider-detail" data-provider-detail="' + esc(p.provider_id) + '" hidden><td colspan="5"><dl class="provider-facts">' +
        toolDetail("Primary tool", p) +
        toolDetail("Backup mirror", backup) +
        "</dl></td></tr>"
      );
    }).join("");

    host.innerHTML =
      '<div class="table-wrap"><table class="data-table providers-table"><thead><tr><th scope="col">Provider</th><th scope="col">Capability</th><th scope="col">Execution</th><th scope="col">Connection</th><th scope="col"><span class="sr-only">Details</span></th></tr></thead><tbody>' +
      rows +
      "</tbody></table></div>" +
      (list.length > shownLimit
        ? '<p class="table-empty"><button class="btn secondary" type="button" id="providers-more">Show more (' + (list.length - shownLimit) + " remaining)</button></p>"
        : "");
  }

  function populateCapabilities() {
    var select = q("provider-filter-capability");
    if (!select) return;
    var caps = [];
    primaries().forEach(function (p) {
      var c = String(p.capability || "");
      if (c && caps.indexOf(c) < 0) caps.push(c);
    });
    caps.sort();
    select.innerHTML = '<option value="all">All capabilities</option>' + caps.map(function (c) {
      return '<option value="' + esc(c) + '">' + esc(c) + "</option>";
    }).join("");
  }

  function init() {
    if (bound) return;
    bound = true;

    call("/api/providers")
      .then(function (data) {
        providers = (data && data.providers) || [];
        populateCapabilities();
        render();
      })
      .catch(function (error) {
        var host = q("provider-list");
        if (host) host.innerHTML = '<p class="small muted table-empty">' + esc(error.message) + "</p>";
      });

    document.querySelectorAll("[data-provider-tab]").forEach(function (tab) {
      tab.addEventListener("click", function () {
        filters.tab = tab.getAttribute("data-provider-tab");
        shownLimit = 20;
        document.querySelectorAll("[data-provider-tab]").forEach(function (other) {
          var on = other === tab;
          other.classList.toggle("is-active", on);
          other.setAttribute("aria-pressed", String(on));
        });
        render();
      });
    });

    var search = q("provider-search");
    if (search) search.addEventListener("input", function () {
      filters.query = search.value.trim().toLowerCase();
      shownLimit = 20;
      render();
    });

    var cap = q("provider-filter-capability");
    if (cap) cap.addEventListener("change", function () { filters.capability = cap.value; shownLimit = 20; render(); });
    var conn = q("provider-filter-connection");
    if (conn) conn.addEventListener("change", function () { filters.connection = conn.value; shownLimit = 20; render(); });
    var sort = q("provider-sort");
    if (sort) sort.addEventListener("change", function () { filters.sort = sort.value; render(); });

    document.addEventListener("click", function (event) {
      var more = event.target.closest ? event.target.closest("#providers-more") : null;
      if (more) {
        shownLimit += 20;
        render();
        return;
      }
      var toggle = event.target.closest ? event.target.closest("[data-provider-toggle]") : null;
      if (!toggle) return;
      var detail = document.querySelector('[data-provider-detail="' + toggle.getAttribute("data-provider-toggle") + '"]');
      if (detail) {
        detail.hidden = !detail.hidden;
        toggle.setAttribute("aria-expanded", String(!detail.hidden));
      }
    });

    var matchForm = q("provider-match-form");
    if (matchForm) {
      matchForm.addEventListener("submit", function (event) {
        event.preventDefault();
        var host = q("provider-match-results");
        var queryEl = q("provider-match-q");
        var capEl = q("provider-match-capability");
        var trustEl = q("provider-match-trust");
        var params = new URLSearchParams();
        if (capEl && capEl.value.trim()) params.set("capability", capEl.value.trim());
        if (queryEl && queryEl.value.trim()) params.set("q", queryEl.value.trim());
        if (trustEl && trustEl.value !== "0") params.set("min_trust", trustEl.value);
        if (!host) return;
        host.innerHTML = '<p class="small muted">Matching providers…</p>';
        call("/api/marketplace/match?" + params.toString())
          .then(function (data) {
            var matches = (data && data.matches) || [];
            if (!matches.length) {
              host.innerHTML = '<p class="small muted">No providers matched. Try a broader capability or query.</p>';
              return;
            }
            host.innerHTML =
              '<div class="table-wrap"><table class="data-table"><thead><tr><th scope="col">Provider</th><th scope="col">Trust</th><th scope="col">Score</th><th scope="col">Why</th><th scope="col">Evidence</th></tr></thead><tbody>' +
              matches.map(function (m) {
                return "<tr><td><strong>" + esc(m.provider) + '</strong><span class="dash-task-id">' + esc(m.capability || "") + "</span></td>" +
                  "<td>" + esc(m.trust != null ? m.trust : "—") + "</td><td>" + esc(m.score != null ? m.score : "—") + "</td>" +
                  "<td>" + esc((m.reasons || []).join("; ")) + "</td><td>" + esc((m.evidence || []).slice(0, 2).join("; ")) + "</td></tr>";
              }).join("") +
              "</tbody></table></div>";
          })
          .catch(function (error) {
            host.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
          });
      });
    }

    var connect = q("provider-connect");
    if (connect) {
      connect.addEventListener("click", function () {
        var details = document.querySelector(".builder-discovery");
        if (details) details.open = true;
        var onboard = q("onboard-button");
        if (onboard) onboard.click();
      });
    }
  }

  return { init: init };
});
