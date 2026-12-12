(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).registries = factory();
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

  var agents = [];
  var formOpen = false;
  var expanded = {};

  function humanError(error) {
    var raw = String((error && error.message) || error || "");
    try {
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        return [parsed.message, parsed.reason].filter(Boolean).join(" — ") || raw;
      }
    } catch (ignored) { /* not JSON */ }
    return raw;
  }

  function originOf(endpoint) {
    try {
      return new URL(endpoint).origin;
    } catch (error) {
      return String(endpoint || "");
    }
  }

  function hostOf(endpoint) {
    try {
      return new URL(endpoint).host;
    } catch (error) {
      return String(endpoint || "");
    }
  }

  function statusBadge(status) {
    if (status === "verified") return '<span class="badge verified">Connected</span>';
    if (status === "partial") return '<span class="badge warning">Degraded</span>';
    return '<span class="badge neutral">Unverified</span>';
  }

  function when(value) {
    var raw = String(value || "");
    if (!raw) return "—";
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var parts = raw.slice(0, 10).split("-");
    var time = raw.slice(11, 16);
    if (parts.length !== 3 || !time) return raw.replace("T", " ").slice(0, 16);
    var hour = Number(time.slice(0, 2));
    var suffix = hour >= 12 ? "PM" : "AM";
    return months[Number(parts[1]) - 1] + " " + Number(parts[2]) + ", " + (hour % 12 || 12) + ":" + time.slice(3) + " " + suffix;
  }

  function directoryAgents(items) {
    var map = new Map();
    items.forEach(function (agent) {
      var origin = originOf(agent.endpoint_url || "");
      if (!map.has(origin)) map.set(origin, []);
      map.get(origin).push(agent);
    });
    return Array.from(map.entries()).sort(function (a, b) {
      return a[0].localeCompare(b[0]);
    });
  }

  function agentLine(agent) {
    var skills = Array.isArray(agent.skills) && agent.skills.length ? agent.skills.join(", ") : "no published skills";
    return (
      '<div class="registry-agent">' +
      "<div><strong>" + esc(agent.name || agent.endpoint_url || "Unnamed agent") + "</strong>" +
      '<span class="small muted">' + esc(agent.endpoint_url || "") + "</span>" +
      '<span class="small muted">' + esc(skills) + "</span></div>" +
      "<div>" + statusBadge(agent.verification) +
      '<span class="small muted">' + esc(when(agent.updated_at)) + "</span>" +
      '<button class="btn small secondary" type="button" data-external-reverify="' + esc(agent.endpoint_url || "") + '">Re-verify</button>' +
      '<button class="btn small secondary" type="button" data-external-remove="' + esc(agent.endpoint_url || "") + '">Remove</button>' +
      "</div></div>"
    );
  }

  function directoryRow(entry) {
    var origin = entry[0];
    var items = entry[1];
    var host = hostOf(items[0] && items[0].endpoint_url ? items[0].endpoint_url : origin);
    var worst = items.some(function (a) { return a.verification === "verified"; })
      ? "verified"
      : items.some(function (a) { return a.verification === "partial"; })
        ? "partial"
        : "unverified";
    var lastSync = items
      .map(function (a) { return a.updated_at || a.verified_at || ""; })
      .sort()
      .pop();
    var open = Boolean(expanded[origin]);
    return (
      '<tr><td><strong>' + esc(host) + '</strong><span class="small muted">' + esc(origin) + "</span></td>" +
      "<td>A2A</td>" +
      "<td>" + statusBadge(worst) + "</td>" +
      "<td>" + esc(when(lastSync)) + "</td>" +
      "<td>" + items.length + "</td>" +
      '<td><button class="btn small secondary" type="button" data-registry-open="' + esc(origin) + '">' +
      (open ? "Close" : "Open") + "</button></td></tr>" +
      (open
        ? '<tr class="registry-detail"><td colspan="6">' + items.map(agentLine).join("") + "</td></tr>"
        : "")
    );
  }

  function addForm() {
    return (
      '<form class="registry-add-form" id="registry-add-form">' +
      '<label class="search-field"><svg><use href="#i-globe"></use></svg>' +
      '<input id="registry-endpoint" type="url" required placeholder="https://registry.example/agent" aria-label="Registry endpoint URL" autocomplete="off"></label>' +
      '<button class="btn primary" type="submit" id="registry-submit">Connect directory</button>' +
      '<p class="small muted">AgentBazaar fetches the agent card, verifies the A2A endpoint (L1 card, L2 method evidence) and stores it for this workspace.</p>' +
      '<p class="small" id="registry-form-message" role="status"></p>' +
      "</form>"
    );
  }

  async function render() {
    var app = document.getElementById("registries-app");
    if (!app) return;
    var count = document.getElementById("registries-count");
    if (typeof isAuthenticatedSession === "function" && !isAuthenticatedSession()) {
      if (count) count.textContent = "Sign in required";
      app.innerHTML =
        '<article class="card"><h2>Sign in to view registries</h2>' +
        "<p>Connected external agent directories for this workspace appear here after you sign in.</p>" +
        '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button></article>';
      return;
    }
    app.innerHTML = '<p class="small muted">Loading registries…</p>';
    try {
      var data = await api("/api/external-agents");
      agents = (data && data.agents) || [];
      var entries = directoryAgents(agents);
      if (count) {
        count.textContent =
          entries.length +
          " configured registr" + (entries.length === 1 ? "y" : "ies");
      }
      if (!entries.length) {
        app.innerHTML =
          '<div class="registries-empty"><p class="small muted">No external directories are connected yet. Add a registry to discover and contact agents outside this workspace.</p>' +
          (formOpen ? addForm() : "") +
          "</div>";
        return;
      }
      var rows = entries.map(directoryRow).join("");
      app.innerHTML =
        (formOpen ? addForm() : "") +
        '<table class="data-table"><thead><tr><th scope="col">Registry</th><th scope="col">Protocol</th><th scope="col">Connection</th>' +
        "<th scope=\"col\">Last sync</th><th scope=\"col\">Agents</th><th scope=\"col\"><span class=\"sr-only\">Actions</span></th></tr></thead>" +
        "<tbody>" + rows + "</tbody></table>";
    } catch (error) {
      if (count) count.textContent = "Unavailable";
      var message = humanError(error);
      var signIn = /^sign in/i.test(message);
      app.innerHTML =
        '<article class="card"><h2>' + (signIn ? "Sign in to view registries" : "Could not load registries") + "</h2><p>" + esc(message) + "</p>" +
        (signIn
          ? '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button>'
          : "") +
        "</article>";
    }
  }

  function openForm() {
    if (typeof isAuthenticatedSession === "function" && !isAuthenticatedSession()) {
      if (typeof globalThis.openModal === "function") globalThis.openModal("auth-modal");
      return;
    }
    formOpen = true;
    render().then(function () {
      var input = document.getElementById("registry-endpoint");
      if (input) input.focus();
    });
  }

  function init() {
    render();

    var add = document.getElementById("registries-add");
    if (add) add.addEventListener("click", openForm);

    var refresh = document.getElementById("registries-refresh");
    if (refresh) refresh.addEventListener("click", function () { render(); });

    document.addEventListener("click", async function (event) {
      if (event.target.closest("[data-registry-add-open]")) {
        openForm();
        return;
      }
      var toggle = event.target.closest("[data-registry-open]");
      if (toggle) {
        var origin = toggle.getAttribute("data-registry-open");
        expanded[origin] = !expanded[origin];
        render();
        return;
      }
      var reverify = event.target.closest("[data-external-reverify]");
      var remove = event.target.closest("[data-external-remove]");
      if (!reverify && !remove) return;
      try {
        if (reverify) {
          var endpoint = reverify.getAttribute("data-external-reverify");
          reverify.disabled = true;
          reverify.textContent = "Verifying…";
          await api("/api/external-agents", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ endpoint: endpoint }),
          });
          if (typeof toast === "function") toast("Directory re-verified.", "ok");
        } else {
          var target = remove.getAttribute("data-external-remove");
          remove.disabled = true;
          await api("/api/external-agents/" + encodeURIComponent(target), { method: "DELETE" });
          if (typeof toast === "function") toast("Agent removed from this workspace.", "ok");
        }
      } catch (error) {
        if (typeof toast === "function") toast("Could not update the directory: " + humanError(error), "bad");
      }
      await render();
    });

    document.addEventListener("submit", async function (event) {
      var form = event.target.closest("#registry-add-form");
      if (!form) return;
      event.preventDefault();
      var input = form.querySelector("#registry-endpoint");
      var button = form.querySelector("#registry-submit");
      var message = form.querySelector("#registry-form-message");
      var endpoint = input ? String(input.value || "").trim() : "";
      if (!endpoint) return;
      if (button) { button.disabled = true; button.textContent = "Verifying…"; }
      if (message) message.textContent = "";
      try {
        await api("/api/external-agents", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ endpoint: endpoint }),
        });
        if (typeof toast === "function") toast("Directory connected.", "ok");
        formOpen = false;
        await render();
      } catch (error) {
        var reason = humanError(error);
        if (message) message.textContent = reason;
        if (button) { button.disabled = false; button.textContent = "Connect directory"; }
        if (/^sign in/i.test(reason) && typeof globalThis.openModal === "function") {
          globalThis.openModal("auth-modal");
        }
      }
    });

    document.addEventListener("click", function (event) {
      var open = event.target.closest("[data-open-modal]");
      if (open && typeof globalThis.openModal === "function") globalThis.openModal(open.getAttribute("data-open-modal"));
    });
  }

  return { init: init, render: render };
});
