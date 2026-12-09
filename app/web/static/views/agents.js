(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).agents = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var bound = false;
  var externalLoaded = false;
  var publishedLoaded = false;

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

  function signedIn() {
    try {
      return typeof isAuthenticatedSession === "function" && isAuthenticatedSession();
    } catch (err) {
      return false;
    }
  }

  function showPanel(name) {
    document.querySelectorAll("[data-agents-panel]").forEach(function (panel) {
      panel.hidden = panel.getAttribute("data-agents-panel") !== name;
    });
    document.querySelectorAll("[data-agents-tab]").forEach(function (tab) {
      var on = tab.getAttribute("data-agents-tab") === name;
      tab.classList.toggle("is-active", on);
      tab.setAttribute("aria-pressed", String(on));
    });
    if (name === "external") loadExternal();
    if (name === "published") loadPublished();
  }

  function loadExternal() {
    var host = q("my-agents-external-list");
    if (!host) return;
    if (!signedIn()) {
      host.innerHTML = '<p class="small muted">Sign in to view external agents.</p>';
      return;
    }
    call("/api/external-agents")
      .then(function (data) {
        var list = (data && data.agents) || [];
        if (!list.length) {
          host.innerHTML = '<p class="small muted">No external agents registered in this workspace. <a class="text-link" href="/external-registries">Open External Registries</a></p>';
          return;
        }
        host.innerHTML =
          '<div class="table-wrap"><table class="data-table"><thead><tr><th scope="col">Agent</th><th scope="col">Endpoint</th><th scope="col">Verification</th></tr></thead><tbody>' +
          list.map(function (a) {
            return "<tr><td><strong>" + esc(a.name || "External agent") + "</strong></td><td>" + esc(a.endpoint_url || a.endpoint || "") +
              '</td><td><span class="badge ' + (a.verification === "verified" ? "supported" : a.verification === "partial" ? "warning" : "neutral") + '">' +
              esc(a.verification || "unverified") + "</span></td></tr>";
          }).join("") + "</tbody></table></div>";
      })
      .catch(function () {
        host.innerHTML = '<p class="small muted">Unavailable</p>';
      });
  }

  function loadPublished() {
    var host = q("my-agents-published-list");
    var count = q("my-agents-published-count");
    if (!host) return;
    if (!signedIn()) {
      host.innerHTML = '<p class="small muted">Sign in to view published agents.</p>';
      if (count) count.textContent = "—";
      return;
    }
    call("/api/agents")
      .then(function (data) {
        var list = ((data && data.agents) || []).filter(function (a) { return a.version_status === "published"; });
        if (count) count.textContent = list.length + (list.length === 1 ? " record" : " records");
        if (!list.length) {
          host.innerHTML = '<p class="small muted">No published agents yet. Publish a draft to list it here.</p>';
          return;
        }
        host.innerHTML =
          '<div class="table-wrap"><table class="data-table"><thead><tr><th scope="col">Agent</th><th scope="col">Category</th><th scope="col">Version</th><th scope="col">Status</th></tr></thead><tbody>' +
          list.map(function (a) {
            return "<tr><td><strong>" + esc(a.name || "Agent") + "</strong></td><td>" + esc(a.category || "—") +
              "</td><td>v" + esc(a.version || 1) + '</td><td><span class="badge supported">Published</span></td></tr>';
          }).join("") + "</tbody></table></div>";
      })
      .catch(function () {
        host.innerHTML = '<p class="small muted">Unavailable</p>';
        if (count) count.textContent = "Unavailable";
      });
  }

  function updateInstalledCount() {
    var host = q("my-agents-list");
    var count = q("my-agents-count");
    if (!host || !count) return;
    var rows = host.querySelectorAll("tr[data-agent-row]").length;
    if (rows) count.textContent = rows + (rows === 1 ? " record" : " records");
  }

  function init() {
    if (bound) return;
    bound = true;

    document.querySelectorAll("[data-agents-tab]").forEach(function (tab) {
      tab.addEventListener("click", function () {
        showPanel(tab.getAttribute("data-agents-tab"));
      });
    });

    var register = q("agents-register");
    var panel = q("agent-create-panel");
    if (register && panel) {
      register.addEventListener("click", function () {
        panel.hidden = !panel.hidden;
        if (!panel.hidden) panel.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }

    var search = q("my-agents-search");
    if (search) {
      search.addEventListener("input", function () {
        var needle = search.value.trim().toLowerCase();
        document.querySelectorAll("#my-agents-list tr[data-agent-row]").forEach(function (row) {
          var show = !needle || row.textContent.toLowerCase().indexOf(needle) >= 0;
          row.hidden = !show;
          var detail = row.nextElementSibling;
          if (detail && detail.hasAttribute("data-agent-detail")) detail.hidden = !show;
        });
      });
    }

    document.addEventListener("click", function (event) {
      var toggle = event.target.closest ? event.target.closest("[data-agent-row-toggle]") : null;
      if (!toggle) return;
      var detail = document.querySelector('[data-agent-detail="' + toggle.getAttribute("data-agent-row-toggle") + '"]');
      if (detail) {
        detail.hidden = !detail.hidden;
        toggle.setAttribute("aria-expanded", String(!detail.hidden));
      }
    });

    var observer = new MutationObserver(updateInstalledCount);
    var host = q("my-agents-list");
    if (host) observer.observe(host, { childList: true });
    updateInstalledCount();
  }

  return { init: init };
});
