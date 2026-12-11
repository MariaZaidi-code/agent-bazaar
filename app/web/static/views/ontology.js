(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).ontology = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function clip(text, max) {
    var value = String(text == null ? "" : text);
    return value.length > max ? value.slice(0, max - 1) + "…" : value;
  }

  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }

  function conceptNames(payload) {
    var source = Array.isArray(payload) ? payload : asArray(payload && payload.concepts);
    return source.filter(function (item) {
      return item && typeof item === "object" && typeof item.concept === "string" && item.concept;
    });
  }

  function parentNames(concept) {
    return asArray(concept.parents).filter(function (parent) {
      return typeof parent === "string" && parent;
    });
  }

  // ---- pure helpers (unit-tested) ----------------------------------------

  // Depth of each concept in the inheritance hierarchy (roots = 0).
  // Cycle-safe: in-progress or runaway nodes resolve to 0 instead of hanging.
  function conceptDepths(concepts) {
    var byName = {};
    concepts.forEach(function (concept) {
      byName[concept.concept] = concept;
    });
    var depth = {};
    var pending = {};
    function depthOf(name, guard) {
      if (depth[name] !== undefined) return depth[name];
      if (pending[name] || guard > 64) return 0;
      pending[name] = true;
      var best = 0;
      parentNames(byName[name] || {}).forEach(function (parent) {
        if (parent in byName && parent !== name) {
          best = Math.max(best, depthOf(parent, guard + 1) + 1);
        }
      });
      pending[name] = false;
      depth[name] = best;
      return best;
    }
    concepts.forEach(function (concept) {
      depthOf(concept.concept, 0);
    });
    return depth;
  }

  // Layered layout: one row per inheritance level, arrows point child → parent.
  function graphLayout(concepts) {
    var list = conceptNames(concepts);
    if (!list.length) return { nodes: [], edges: [], width: 0, height: 0 };
    var depth = conceptDepths(list);
    var rows = {};
    list.forEach(function (concept) {
      var level = depth[concept.concept] || 0;
      (rows[level] = rows[level] || []).push(concept);
    });
    var NODE_W = 168,
      NODE_H = 34,
      GAP_X = 18,
      GAP_Y = 46,
      PAD = 14;
    var maxCols = 0;
    Object.keys(rows).forEach(function (level) {
      maxCols = Math.max(maxCols, rows[level].length);
    });
    var position = {};
    Object.keys(rows)
      .map(Number)
      .sort(function (a, b) {
        return a - b;
      })
      .forEach(function (level) {
        rows[level].forEach(function (concept, index) {
          position[concept.concept] = {
            x: PAD + index * (NODE_W + GAP_X),
            y: PAD + level * (NODE_H + GAP_Y),
            depth: level,
          };
        });
      });
    var levels = Object.keys(rows).map(Number);
    var maxLevel = levels.length ? Math.max.apply(null, levels) : 0;
    var nodes = list.map(function (concept) {
      var point = position[concept.concept];
      return {
        name: concept.concept,
        x: point.x,
        y: point.y,
        depth: point.depth,
        description: String(concept.description || ""),
      };
    });
    var edges = [];
    list.forEach(function (concept) {
      var child = position[concept.concept];
      parentNames(concept).forEach(function (parent) {
        var target = position[parent];
        if (!target || !child) return;
        edges.push({
          from: { x: child.x + NODE_W / 2, y: child.y },
          to: { x: target.x + NODE_W / 2, y: target.y + NODE_H },
          child: concept.concept,
          parent: parent,
        });
      });
    });
    return {
      nodes: nodes,
      edges: edges,
      nodeW: NODE_W,
      nodeH: NODE_H,
      width: PAD * 2 + maxCols * NODE_W + Math.max(0, maxCols - 1) * GAP_X,
      height: PAD * 2 + (maxLevel + 1) * NODE_H + maxLevel * GAP_Y,
    };
  }

  // Client-side filter over the fetched graph — name, description or field
  // match, optionally restricted to roots or leaves. No inference involved.
  function filterConcepts(concepts, query, shape) {
    var list = conceptNames(concepts);
    var text = String(query || "")
      .trim()
      .toLowerCase();
    return list.filter(function (concept) {
      if (shape === "roots") {
        var hasKnownParent = parentNames(concept).some(function (parent) {
          return list.some(function (item) {
            return item.concept === parent;
          });
        });
        if (hasKnownParent) return false;
      }
      if (shape === "leaves") {
        var isParent = list.some(function (item) {
          return parentNames(item).indexOf(concept.concept) !== -1;
        });
        if (isParent) return false;
      }
      if (!text) return true;
      var haystack = [concept.concept, String(concept.description || "")]
        .concat(asArray(concept.fields).map(String))
        .join(" ")
        .toLowerCase();
      return haystack.indexOf(text) !== -1;
    });
  }

  // Parent relationships with provenance: capabilities that reference the
  // child concept in their inputs or outputs (real registry data).
  function relationshipRows(concepts, capabilities) {
    var list = conceptNames(concepts);
    var capMap = {};
    if (capabilities && typeof capabilities === "object" && !Array.isArray(capabilities)) {
      Object.keys(capabilities).forEach(function (name) {
        capMap[name] = capabilities[name];
      });
    } else if (Array.isArray(capabilities)) {
      capabilities.forEach(function (name) {
        capMap[String(name)] = {};
      });
    }
    var rows = [];
    list.forEach(function (concept) {
      parentNames(concept).forEach(function (parent) {
        var referencedBy = Object.keys(capMap)
          .filter(function (capability) {
            var view = capMap[capability] || {};
            var inputs = asArray(view.inputs).map(String);
            var outputs = asArray(view.outputs).map(String);
            return inputs.indexOf(concept.concept) !== -1 || outputs.indexOf(concept.concept) !== -1;
          })
          .sort();
        rows.push({ child: concept.concept, parent: parent, referencedBy: referencedBy });
      });
    });
    rows.sort(function (a, b) {
      return a.child.localeCompare(b.child) || a.parent.localeCompare(b.parent);
    });
    return rows;
  }

  function childrenOf(concepts, name) {
    return conceptNames(concepts)
      .filter(function (concept) {
        return parentNames(concept).indexOf(name) !== -1;
      })
      .map(function (concept) {
        return concept.concept;
      })
      .sort();
  }

  function referencingCapabilities(capabilities, name) {
    var capMap = capabilities && typeof capabilities === "object" && !Array.isArray(capabilities) ? capabilities : {};
    return Object.keys(capMap)
      .filter(function (capability) {
        var view = capMap[capability] || {};
        return (
          asArray(view.inputs).map(String).indexOf(name) !== -1 ||
          asArray(view.outputs).map(String).indexOf(name) !== -1
        );
      })
      .sort();
  }

  // ---- rendering ----------------------------------------------------------

  var arrowSeq = 0;

  function graphHtml(layout, matches) {
    if (!layout.nodes.length) {
      return '<p class="small muted">No concepts are registered in this ontology.</p>';
    }
    var markerId = "onto-arrow-" + ++arrowSeq;
    var edges = layout.edges
      .map(function (edge) {
        var midY = (edge.from.y + edge.to.y) / 2;
        return (
          '<path class="onto-edge" d="M' + edge.from.x + " " + edge.from.y +
          " C " + edge.from.x + " " + midY + ", " + edge.to.x + " " + midY + ", " + edge.to.x + " " + edge.to.y +
          '" marker-end="url(#' + markerId + ')"/>'
        );
      })
      .join("");
    var nodes = layout.nodes
      .map(function (node) {
        var dim = matches && !matches[node.name] ? " onto-node--dim" : "";
        return (
          '<g class="onto-node' + dim + '" tabindex="0" role="listitem" data-onto-node="' + esc(node.name) +
          '" aria-label="' + esc(node.name) + (node.description ? ": " + esc(clip(node.description, 80)) : "") + '">' +
          '<rect x="' + node.x + '" y="' + node.y + '" width="' + layout.nodeW + '" height="' + layout.nodeH + '" rx="7"/>' +
          '<text x="' + (node.x + 10) + '" y="' + (node.y + 22) + '">' + esc(clip(node.name, 22)) + "</text></g>"
        );
      })
      .join("");
    return (
      '<div class="onto-graph-scroll"><svg class="onto-graph" viewBox="0 0 ' + layout.width + " " + layout.height +
      '" width="' + layout.width + '" role="img" aria-label="Concept graph: ' + layout.nodes.length +
      " concepts in " + (layout.nodes.reduce(function (max, node) { return Math.max(max, node.depth); }, 0) + 1) +
      ' inheritance levels, arrows point from a concept to its parent.">' +
      '<defs><marker id="' + markerId + '" markerWidth="7" markerHeight="7" refX="5" refY="2.5" orient="auto">' +
      '<path class="onto-arrow" d="M0,0 L5,2.5 L0,5 z"/></marker></defs>' + edges + nodes + "</svg></div>"
    );
  }

  function overviewHtml(summary) {
    var chips = [];
    chips.push('<span class="stat-chip"><strong>v' + esc(String(summary.version || "unknown")) + "</strong> version</span>");
    chips.push('<span class="stat-chip"><strong>' + esc(Number(summary.concepts) || 0) + "</strong> concepts</span>");
    chips.push('<span class="stat-chip"><strong>' + esc(Number(summary.units) || 0) + "</strong> units</span>");
    chips.push('<span class="stat-chip"><strong>' + esc(Number(summary.capabilities) || 0) + "</strong> capabilities</span>");
    if (summary.external_concepts !== undefined) {
      chips.push('<span class="stat-chip"><strong>' + esc(Number(summary.external_concepts) || 0) + "</strong> external concept(s)</span>");
    }
    var violations = asArray(summary.violations);
    if (!violations.length) {
      chips.push('<span class="stat-chip stat-chip--completed"><strong>0</strong> validation violations</span>');
    } else {
      chips.push('<span class="stat-chip stat-chip--failed"><strong>' + violations.length + "</strong> validation violation(s)</span>");
    }
    var note = violations.length
      ? '<ul class="wf-steps onto-violations">' + violations.map(function (item) { return "<li>" + esc(item) + "</li>"; }).join("") + "</ul>"
      : "";
    return '<p class="execution-stats-label">Overview · from GET /api/ontology</p><div class="execution-stats">' + chips.join("") + "</div>" + note;
  }

  function conceptsListHtml(concepts, matches) {
    var list = conceptNames(concepts);
    if (matches) {
      list = list.filter(function (concept) {
        return matches[concept.concept];
      });
    }
    if (!list.length) {
      return '<p class="small muted">No concepts match this filter.</p>';
    }
    return (
      '<ul class="onto-list">' +
      list
        .map(function (concept) {
          var childCount = childrenOf(concepts, concept.concept).length;
          return (
            '<li><button type="button" class="onto-concept" data-onto-concept="' + esc(concept.concept) + '">' +
            "<strong>" + esc(concept.concept) + "</strong>" +
            (concept.label && concept.label !== concept.concept ? ' <span class="agent-meta">' + esc(concept.label) + "</span>" : "") +
            '<span class="agent-meta">' + childCount + " child concept(s)</span>" +
            (concept.description ? "<span class=\"onto-desc\">" + esc(clip(concept.description, 110)) + "</span>" : "") +
            "</button></li>"
          );
        })
        .join("") +
      "</ul>"
    );
  }

  function detailHtml(concepts, capabilities, name) {
    var concept = conceptNames(concepts).find(function (item) {
      return item.concept === name;
    });
    if (!concept) {
      return '<p class="small muted">Concept not found.</p>';
    }
    var parents = parentNames(concept);
    var children = childrenOf(concepts, name);
    var usedBy = referencingCapabilities(capabilities, name);
    var fields = asArray(concept.fields).map(String);
    var lines = [];
    lines.push('<h3 class="onto-detail-title">' + esc(name) + "</h3>");
    if (concept.label && concept.label !== name) lines.push('<p class="agent-meta">Label: ' + esc(concept.label) + "</p>");
    lines.push("<p>" + esc(concept.description || "No description was recorded for this concept.") + "</p>");
    if (concept.data_type) lines.push('<p class="agent-meta">Data type: ' + esc(concept.data_type) + "</p>");
    if (concept.unit_family) lines.push('<p class="agent-meta">Unit family: ' + esc(concept.unit_family) + "</p>");
    lines.push(
      "<p><strong>Parents:</strong> " +
        (parents.length ? esc(parents.join(", ")) : "none (root concept)") + "</p>"
    );
    lines.push(
      "<p><strong>Children:</strong> " + (children.length ? esc(children.join(", ")) : "none") + "</p>"
    );
    lines.push(
      "<p><strong>Fields:</strong> " + (fields.length ? esc(fields.join(", ")) : "none") + "</p>"
    );
    lines.push(
      "<p><strong>Referenced by capability:</strong> " +
        (usedBy.length ? esc(usedBy.join(", ")) : "none") + "</p>"
    );
    lines.push('<div class="onto-impact" data-onto-impact="' + esc(name) + '"><p class="small muted">Loading impact…</p></div>');
    return lines.join("");
  }

  function impactHtml(report) {
    var affectedTools = asArray(report.affected_tools);
    var affectedMappings = asArray(report.affected_mappings);
    var affectedCapabilities = asArray(report.affected_capabilities);
    var notes = asArray(report.notes);
    if (!affectedTools.length && !affectedMappings.length && !affectedCapabilities.length && !notes.length) {
      return '<p class="small muted">No registered tools, mappings or capabilities depend on this concept.</p>';
    }
    var severity = String(report.severity || "low");
    var parts = [];
    parts.push(
      '<span class="run-status run-status--' + (severity === "high" ? "failed" : severity === "medium" ? "partial" : "completed") +
        '">Impact: ' + esc(severity) + "</span>"
    );
    if (affectedTools.length) parts.push("<p><strong>Affected tools:</strong> " + esc(affectedTools.join(", ")) + "</p>");
    if (affectedMappings.length) parts.push("<p><strong>Affected mappings:</strong> " + esc(affectedMappings.join(", ")) + "</p>");
    if (affectedCapabilities.length) parts.push("<p><strong>Affected capabilities:</strong> " + esc(affectedCapabilities.join(", ")) + "</p>");
    if (notes.length) parts.push('<ul class="wf-steps">' + notes.map(function (note) { return "<li>" + esc(note) + "</li>"; }).join("") + "</ul>");
    return parts.join("");
  }

  function relationsHtml(rows) {
    if (!rows.length) {
      return '<p class="small muted">No parent relationships are declared in this ontology.</p>';
    }
    return (
      '<table class="run-table onto-relations"><thead><tr><th scope="col">Concept</th><th scope="col">Parent</th>' +
      '<th scope="col">Referenced by capabilities</th></tr></thead><tbody>' +
      rows
        .map(function (row) {
          return (
            "<tr><td data-label=\"Concept\">" + esc(row.child) + '</td><td data-label="Parent">' + esc(row.parent) +
            '</td><td data-label="Referenced by">' +
            (row.referencedBy.length ? esc(row.referencedBy.join(", ")) : '<span class="small muted">none</span>') +
            "</td></tr>"
          );
        })
        .join("") +
      "</tbody></table>"
    );
  }

  function versionsHtml(versions) {
    if (!versions.length) {
      return '<p class="small muted">No published ontology versions are recorded in the governance ledger yet.</p>';
    }
    return (
      '<ul class="onto-list">' +
      versions
        .map(function (version) {
          var artifacts = version.artifact_hashes && typeof version.artifact_hashes === "object"
            ? Object.keys(version.artifact_hashes).length
            : 0;
          var proposals = asArray(version.proposal_ids);
          return (
            "<li><div class=\"onto-version\">" +
            "<strong>" + esc(clip(version.version_id, 28)) + "</strong> " +
            '<span class="agent-meta">' + esc(String(version.created_at || "").replace("T", " ").slice(0, 19)) + "</span>" +
            (version.based_on ? '<span class="agent-meta">based on ' + esc(clip(version.based_on, 24)) + "</span>" : '<span class="agent-meta">initial version</span>') +
            (version.description ? '<span class="onto-desc">' + esc(version.description) + "</span>" : "") +
            '<span class="agent-meta">' + artifacts + " artifact hash(es) · " + proposals.length + " proposal(s)</span>" +
            "</div></li>"
          );
        })
        .join("") +
      "</ul>"
    );
  }

  // ---- init ---------------------------------------------------------------

  async function init() {
    var overview = document.getElementById("ontology-overview");
    var graphBox = document.getElementById("ontology-graph");
    var conceptsBox = document.getElementById("ontology-concepts");
    var detailBox = document.getElementById("ontology-concept-detail");
    var relationsBox = document.getElementById("ontology-relations");
    var versionsBox = document.getElementById("ontology-versions");
    var search = document.getElementById("ontology-search");
    var shapeFilter = document.getElementById("ontology-shape-filter");
    if (!overview || !graphBox || !conceptsBox) return;

    var concepts = [];
    var capabilities = {};
    var summary = {};
    var layout = { nodes: [], edges: [], width: 0, height: 0, nodeW: 0, nodeH: 0 };
    var selected = "";

    function currentMatches() {
      var query = search ? search.value : "";
      var shape = shapeFilter ? shapeFilter.value : "";
      var visible = filterConcepts(concepts, query, shape);
      var matches = {};
      visible.forEach(function (concept) {
        matches[concept.concept] = true;
      });
      return matches;
    }

    function renderAll() {
      var matches = currentMatches();
      graphBox.innerHTML = graphHtml(layout, matches);
      conceptsBox.innerHTML = conceptsListHtml(concepts, matches);
      relationsBox.innerHTML = relationsHtml(
        relationshipRows(
          conceptNames(concepts).filter(function (concept) {
            return matches[concept.concept];
          }),
          capabilities
        )
      );
    }

    async function loadImpact(box, name) {
      try {
        var data = await api("/api/ontology/impact?subject=" + encodeURIComponent(name));
        box.innerHTML = impactHtml((data && data.impact) || {});
      } catch (error) {
        box.innerHTML = '<p class="small muted">Impact analysis unavailable: ' + esc(error.message) + "</p>";
      }
    }

    function selectConcept(name) {
      selected = name;
      document.querySelectorAll(".onto-node--selected").forEach(function (el) {
        el.classList.remove("onto-node--selected");
      });
      var nodeEl = document.querySelector('[data-onto-node="' + String(name).replace(/"/g, "") + '"]');
      if (nodeEl) nodeEl.classList.add("onto-node--selected");
      if (!detailBox) return;
      detailBox.innerHTML = detailHtml(concepts, capabilities, name);
      var box = detailBox.querySelector("[data-onto-impact]");
      if (box) loadImpact(box, name);
    }

    overview.innerHTML = '<p class="small muted">Loading ontology…</p>';
    try {
      var data =
        typeof state !== "undefined" && state.ontology && Array.isArray(state.ontology.concepts)
          ? state.ontology
          : await api("/api/ontology");
      summary = (data && data.summary) || {};
      concepts = conceptNames(data);
      capabilities = data && data.capabilities && typeof data.capabilities === "object" ? data.capabilities : {};
      layout = graphLayout(concepts);

      var versions = [];
      try {
        var versionData = await api("/api/ontology/version");
        versions = asArray(versionData && versionData.versions);
      } catch (error) {
        versions = [];
        if (versionsBox) versionsBox.innerHTML = '<p class="small muted">Version history unavailable: ' + esc(error.message) + "</p>";
      }

      overview.innerHTML = overviewHtml(summary);
      renderAll();
      if (versionsBox && versionsBox.innerHTML.indexOf("unavailable") === -1) {
        versionsBox.innerHTML = versionsHtml(versions);
      }

      if (concepts.length && detailBox) selectConcept(concepts[0].concept);
    } catch (error) {
      overview.innerHTML = "";
      graphBox.innerHTML = '<article class="card"><h2>Could not load the ontology</h2><p>' + esc(error.message) + "</p></article>";
      conceptsBox.innerHTML = "";
      if (relationsBox) relationsBox.innerHTML = "";
      if (versionsBox) versionsBox.innerHTML = "";
      return;
    }

    function scheduleRender() {
      renderAll();
      if (selected && detailBox) selectConcept(selected);
    }
    if (search) search.addEventListener("input", scheduleRender);
    if (shapeFilter) shapeFilter.addEventListener("change", scheduleRender);

    document.addEventListener("click", function (event) {
      var target = event.target.closest("[data-onto-concept], [data-onto-node]");
      if (!target) return;
      var name = target.getAttribute("data-onto-concept") || target.getAttribute("data-onto-node");
      if (name) selectConcept(name);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" && event.key !== " ") return;
      var node = event.target.closest && event.target.closest("[data-onto-node]");
      if (!node) return;
      event.preventDefault();
      selectConcept(node.getAttribute("data-onto-node"));
    });
  }

  return {
    init: init,
    conceptDepths: conceptDepths,
    graphLayout: graphLayout,
    filterConcepts: filterConcepts,
    relationshipRows: relationshipRows,
    childrenOf: childrenOf,
    referencingCapabilities: referencingCapabilities,
    graphHtml: graphHtml,
    overviewHtml: overviewHtml,
    conceptsListHtml: conceptsListHtml,
    detailHtml: detailHtml,
    impactHtml: impactHtml,
    relationsHtml: relationsHtml,
    versionsHtml: versionsHtml,
  };
});
