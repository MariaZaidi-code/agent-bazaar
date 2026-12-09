(function (root, factory) {
  var exports = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = exports;
  } else {
    root.AbzSearch = exports;
    // app.js hook: buildPaletteItems() appends these groups on every render.
    root.ABzPaletteExtras = exports.extras;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // U12 global search: the command palette also matches real resources —
  // published agents (GET /api/marketplace/agents), saved workflows
  // (GET /api/workflows/graph, exactly what the Workflows page lists) and
  // documents (GET /api/documents) — client-side over the lists fetched once
  // when the palette first opens. The graph route answers 401 without a
  // session, so it is fetched only after /api/auth/me confirms
  // authentication; the other two are guest-safe reads. Matching runs in the
  // browser and is labelled as such in the palette footer; a cross-resource
  // server search stays registered for a later phase of the spec.

  var SOURCES = [
    {
      key: "agents",
      path: "/api/marketplace/agents",
      group: "Agents",
      icon: "agent",
      href: "/agent-marketplace",
      limit: 4,
      pick: function (payload) {
        return payload && Array.isArray(payload.agents) ? payload.agents : [];
      },
      fields: function (row) {
        return [row.name, row.summary, row.category];
      },
      title: function (row) {
        return row.name || row.agent_id || "";
      },
      subtitle: function (row) {
        return "Published agent · " + (row.category || "marketplace");
      },
    },
    {
      key: "workflows",
      path: "/api/workflows/graph",
      requiresAuth: true,
      group: "Workflows",
      icon: "pulse",
      href: "/workflows",
      limit: 4,
      pick: function (payload) {
        return payload && Array.isArray(payload.workflows) ? payload.workflows : [];
      },
      fields: function (row) {
        return [row.name];
      },
      title: function (row) {
        return row.name || row.workflow_id || "";
      },
      subtitle: function (row) {
        var nodes = row.graph && row.graph.nodes;
        var count = Array.isArray(nodes) ? nodes.length : 0;
        return "Workflow · " + count + " step" + (count === 1 ? "" : "s");
      },
    },
    {
      key: "documents",
      path: "/api/documents",
      group: "Files",
      icon: "file",
      href: "/documents",
      limit: 4,
      pick: function (payload) {
        return payload && Array.isArray(payload.documents) ? payload.documents : [];
      },
      fields: function (row) {
        return [row.name, row.tags];
      },
      title: function (row) {
        return row.name || row.document_id || "";
      },
      subtitle: function (row) {
        var tags = Array.isArray(row.tags) && row.tags.length ? row.tags.slice(0, 3).join(", ") : "";
        return tags ? "File · " + tags : "Workspace file";
      },
    },
  ];

  var rows = { agents: [], workflows: [], documents: [] };
  var loadState = "cold"; // cold -> pending -> done (the lists never re-fetch)

  function fetchJson(path) {
    try {
      return globalThis.fetch(path, { credentials: "same-origin" }).then(function (response) {
        if (!response.ok) throw new Error("Request failed (" + response.status + ")");
        return response.json();
      });
    } catch (error) {
      return Promise.reject(error);
    }
  }

  function rerender() {
    try {
      if (loadState !== "done") return;
      if (typeof state === "undefined" || !state.paletteOpen) return;
      var input = globalThis.document ? globalThis.document.getElementById("command-input") : null;
      if (typeof renderPalette === "function") renderPalette(input ? input.value : "");
    } catch (error) {
      // app.js is not present (unit tests); cached lists wait for the next open.
    }
  }

  // Guests must never trigger the graph route's 401: confirm the session
  // first (platform.js normally has the answer ready by the time the palette
  // opens; otherwise one guest-safe /api/auth/me read decides).
  function authReady() {
    var me = globalThis.platformState && globalThis.platformState.me;
    if (me && typeof me.authenticated === "boolean") return Promise.resolve(me.authenticated);
    return fetchJson("/api/auth/me").then(function (payload) {
      return Boolean(payload && payload.authenticated);
    }).catch(function () {
      return false;
    });
  }

  function warm() {
    if (loadState !== "cold") return;
    loadState = "pending";
    var pending = SOURCES.map(function (source) {
      var gate = source.requiresAuth ? authReady() : Promise.resolve(true);
      return gate
        .then(function (allowed) {
          if (!allowed) {
            rows[source.key] = [];
            return null;
          }
          return fetchJson(source.path).then(function (payload) {
            rows[source.key] = source.pick(payload);
          });
        })
        .catch(function () {
          // Offline or the endpoint is unavailable: the palette skips that group.
          rows[source.key] = [];
        });
    });
    Promise.all(pending).then(function () {
      loadState = "done";
      rerender();
    });
  }

  // ---- pure helpers (exported for tests) ---------------------------------

  function resourceItems(source, list, matches) {
    return list
      .filter(function (row) {
        return Boolean(row) && matches.apply(null, source.fields(row));
      })
      .slice(0, source.limit)
      .map(function (row) {
        return {
          group: source.group,
          title: source.title(row),
          subtitle: source.subtitle(row),
          icon: source.icon,
          run: function () {
            globalThis.location.href = source.href;
          },
        };
      })
      .filter(function (item) {
        return Boolean(item.title);
      });
  }

  // Hook called by app.js buildPaletteItems() on every palette render: starts
  // the one-time fetch (even for an empty query) and returns matching items
  // once the lists are loaded. Nothing is invented: only the three routes
  // above are read, and groups appear only when their endpoint answered.
  function extras(normalized, matches) {
    if (loadState === "cold") warm();
    if (!normalized || typeof matches !== "function") return [];
    var items = [];
    SOURCES.forEach(function (source) {
      Array.prototype.push.apply(items, resourceItems(source, rows[source.key] || [], matches));
    });
    return items;
  }

  function status() {
    return loadState;
  }

  function reset() {
    rows = { agents: [], workflows: [], documents: [] };
    loadState = "cold";
  }

  return {
    SOURCES: SOURCES,
    resourceItems: resourceItems,
    extras: extras,
    warm: warm,
    status: status,
    reset: reset,
  };
});
