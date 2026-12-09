(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {})["knowledge-graph"] = factory();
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

  var CLASSES = [
    ["all", "All classes"],
    ["concept", "Concepts"],
    ["tool", "Tools"],
    ["capability", "Capabilities"],
    ["unit", "Units"],
  ];
  var MAX_ROWS = 60;

  var knowledge = null;
  var ontology = null;
  var selected = null;
  var currentClass = "all";
  var kgQuery = "";

  function pct(value) {
    if (value == null || value === "") return "—";
    var n = Number(value);
    if (!isFinite(n)) return "—";
    return (n <= 1 ? n * 100 : n).toFixed(0) + "%";
  }

  function statTile(label, value, note) {
    return (
      '<div class="kg-stat"><span>' + esc(label) + "</span><strong>" +
      esc(value == null ? "—" : value) + "</strong>" +
      (note ? "<small>" + esc(note) + "</small>" : "") +
      "</div>"
    );
  }

  function buildRows(cls) {
    if (!knowledge || !ontology) return [];
    if (cls === "all") {
      return buildRows("concept").concat(buildRows("tool"), buildRows("capability"), buildRows("unit"));
    }
    if (cls === "tool") {
      return (knowledge.tools || []).map(function (tool) {
        return {
          type: "tool",
          id: tool.tool_id,
          title: tool.name || tool.tool_id,
          meta: tool.provider_id || "unassigned provider",
          payload: tool,
        };
      });
    }
    if (cls === "capability") {
      var caps = ontology.capabilities || {};
      return Object.keys(caps)
        .sort()
        .map(function (name) {
          var cap = caps[name] || {};
          return {
            type: "capability",
            id: name,
            title: name,
            meta: (cap.inputs || []).join(", ") || "no declared inputs",
            payload: cap,
          };
        });
    }
    if (cls === "unit") {
      return (ontology.units || []).map(function (unit) {
        return {
          type: "unit",
          id: unit.unit,
          title: unit.unit,
          meta: unit.dimension || "unscoped",
          payload: unit,
        };
      });
    }
    return (ontology.concepts || []).map(function (concept) {
      return {
        type: "concept",
        id: concept.concept,
        title: concept.concept,
        meta: (concept.parents || []).join(", ") || "root concept",
        payload: concept,
      };
    });
  }

  function relationshipLine(row) {
    if (row.type === "concept") {
      var parents = (row.payload.parents || []).map(function (p) {
        return "extends " + p;
      });
      return parents.length ? parents.join(" · ") : "root of the hierarchy";
    }
    if (row.type === "tool") {
      return "mapped to " + pct(row.payload.mapping_coverage) + " of ontology classes";
    }
    if (row.type === "capability") {
      return (row.payload.inputs || []).join(", ") + " → " + (row.payload.outputs || []).join(", ");
    }
    return "convertible: " + ((row.payload.convertible || []).join(", ") || "none declared");
  }

  function inspector(row) {
    if (!row) {
      return '<p class="small muted">Nothing selected yet.</p>';
    }
    var facts = [];
    if (row.type === "concept") {
      facts.push(["Type", "Concept (class)"]);
      facts.push(["Description", row.payload.description || "—"]);
      facts.push(["Parents", (row.payload.parents || []).join(", ") || "—"]);
      facts.push(["Fields", (row.payload.fields || []).join(", ") || "—"]);
    } else if (row.type === "tool") {
      facts.push(["Type", "Tool instance"]);
      facts.push(["Provider", row.payload.provider_id || "—"]);
      facts.push(["Capabilities", (row.payload.capabilities || []).join(", ") || "—"]);
      facts.push(["Mapping coverage", pct(row.payload.mapping_coverage)]);
      facts.push(["Executable", row.payload.is_executable ? "Yes" : "No"]);
      facts.push(["Access", row.payload.access_requirement || "—"]);
      facts.push(["IRI", row.payload.iri || "—"]);
    } else if (row.type === "capability") {
      facts.push(["Type", "Capability"]);
      facts.push(["Description", row.payload.description || "—"]);
      facts.push(["Inputs", (row.payload.inputs || []).join(", ") || "—"]);
      facts.push(["Outputs", (row.payload.outputs || []).join(", ") || "—"]);
    } else {
      facts.push(["Type", "Unit"]);
      facts.push(["Dimension", row.payload.dimension || "—"]);
      facts.push(["Convertible", (row.payload.convertible || []).join(", ") || "—"]);
    }
    return (
      '<div class="kg-inspector-head"><strong>' + esc(row.title) + "</strong>" +
      '<span class="badge neutral">' + esc(row.type) + "</span></div>" +
      '<dl class="kg-facts">' +
      facts
        .map(function (pair) {
          return "<dt>" + esc(pair[0]) + "</dt><dd>" + esc(pair[1]) + "</dd>";
        })
        .join("") +
      "</dl>" +
      '<p class="small muted">' + esc(relationshipLine(row)) + "</p>"
    );
  }

  function rowList(rows) {
    if (!rows.length) return '<p class="small muted">No entities of this class are recorded yet.</p>';
    var shown = rows.slice(0, MAX_ROWS);
    var html =
      '<ul class="kg-entities">' +
      shown
        .map(function (row) {
          var active = selected && selected.type === row.type && selected.id === row.id;
          return (
            '<li><button type="button" class="kg-entity' + (active ? " is-active" : "") +
            '" data-kg-type="' + esc(row.type) + '" data-kg-id="' + esc(row.id) + '">' +
            "<strong>" + esc(row.title) + "</strong><span>" + esc(row.meta) + "</span></button></li>"
          );
        })
        .join("") +
      "</ul>";
    if (rows.length > shown.length) {
      html += '<p class="small muted">Showing ' + shown.length + " of " + rows.length + " entities.</p>";
    }
    return html;
  }

  async function render() {
    var app = document.getElementById("knowledge-graph-app");
    if (!app) return;
    if (!knowledge) app.innerHTML = '<p class="small muted">Loading knowledge graph…</p>';
    try {
      if (!knowledge || !ontology) {
        var results = await Promise.all([api("/api/knowledge"), api("/api/ontology")]);
        knowledge = results[0];
        ontology = results[1];
      }
      if (!knowledge.available) {
        app.innerHTML =
          '<article class="card"><h2>Knowledge layer unavailable</h2><p>' +
          esc(knowledge.reason || "knowledge layer artifacts are not available") +
          "</p><p class=\"small muted\">Backend: " + esc(knowledge.backend || "unknown") + "</p></article>";
        var insp0 = document.getElementById("kg-inspector-app");
        if (insp0) insp0.innerHTML = '<p class="small muted">Nothing to inspect while the layer is unavailable.</p>';
        return;
      }

      var select = document.getElementById("kg-class");
      if (select && select.options.length <= 1) {
        CLASSES.forEach(function (pair) {
          var option = document.createElement("option");
          option.value = pair[0];
          option.textContent = pair[1];
          select.appendChild(option);
        });
        select.value = currentClass;
        select.addEventListener("change", function () {
          currentClass = select.value;
          selected = null;
          render();
        });
      }

      var graph = knowledge.graph || {};
      var rows = buildRows(currentClass);
      if (kgQuery) {
        rows = rows.filter(function (r) {
          return (String(r.title || "") + " " + String(r.meta || "")).toLowerCase().indexOf(kgQuery) >= 0;
        });
      }
      if (!selected && rows.length) selected = rows[0];
      var nodes = (graph.concepts || 0) + (graph.tools || 0);

      app.innerHTML =
        '<div class="kg-stats">' +
        statTile("Graph nodes", nodes, "concepts and tools") +
        statTile("Mapped edges", graph.mappings != null ? graph.mappings : "—", "ontology mappings") +
        statTile("Claims", graph.claims != null ? graph.claims : "—", "evidence claims") +
        "</div>" +
        '<div class="kg-list-head"><h3>' + esc((CLASSES.find(function (p) { return p[0] === currentClass; }) || ["", "Entities"])[1]) +
        "</h3><span class=\"small muted\">" + rows.length + " records</span></div>" +
        rowList(rows);

      var insp = document.getElementById("kg-inspector-app");
      if (insp) insp.innerHTML = inspector(selected);
    } catch (error) {
      app.innerHTML =
        '<article class="card"><h2>Could not load the knowledge graph</h2><p>' + esc(error.message) + "</p>" +
        (/^sign in/i.test(String(error.message || ""))
          ? '<button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button>'
          : "") +
        "</article>";
    }
  }

  function init() {
    render();
    var kgSearch = document.getElementById("kg-search");
    if (kgSearch) {
      kgSearch.addEventListener("input", function () {
        kgQuery = kgSearch.value.trim().toLowerCase();
        selected = null;
        render();
      });
    }
    var refresh = document.getElementById("kg-refresh");
    if (refresh) {
      refresh.addEventListener("click", function () {
        knowledge = null;
        ontology = null;
        selected = null;
        render();
      });
    }
    document.addEventListener("click", function (event) {
      var row = event.target.closest("[data-kg-type]");
      if (row) {
        var type = row.getAttribute("data-kg-type");
        var id = row.getAttribute("data-kg-id");
        var rows = buildRows(currentClass);
        selected = rows.find(function (item) { return item.type === type && item.id === id; }) || null;
        var app = document.getElementById("knowledge-graph-app");
        if (app) {
          var buttons = app.querySelectorAll(".kg-entity");
          buttons.forEach(function (button) {
            button.classList.toggle(
              "is-active",
              button.getAttribute("data-kg-type") === type && button.getAttribute("data-kg-id") === id
            );
          });
        }
        var insp = document.getElementById("kg-inspector-app");
        if (insp) insp.innerHTML = inspector(selected);
        return;
      }
      var open = event.target.closest("[data-open-modal]");
      if (open && typeof globalThis.openModal === "function") globalThis.openModal(open.getAttribute("data-open-modal"));
    });
  }

  return { init: init, render: render };
});
