(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).governance = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function byId(id) {
    return document.getElementById(id);
  }

  function text(value, fallback) {
    return value === null || value === undefined || value === "" ? fallback || "—" : String(value);
  }

  function date(value) {
    if (!value) return "—";
    var parsed = new Date(value);
    return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString();
  }

  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }

  function detailList(entries) {
    var items = entries
      .map(function (pair) {
        var label = pair[0];
        var value = pair[1];
        if (value === null || value === undefined || value === "") return "";
        return "<li>" + esc(label) + ": " + esc(value) + "</li>";
      })
      .filter(Boolean);
    if (!items.length) return '<ul class="detail-list"><li>No recorded values</li></ul>';
    return '<ul class="detail-list">' + items.join("") + "</ul>";
  }

  function evidenceList(refs) {
    var items = asArray(refs).map(function (ref) {
      if (typeof ref === "string" && /^https?:\/\//i.test(ref)) {
        return (
          '<li><a href="' +
          esc(ref) +
          '" target="_blank" rel="noopener noreferrer">' +
          esc(ref) +
          "</a></li>"
        );
      }
      return "<li>" + esc(text(ref)) + "</li>";
    });
    if (!items.length) return '<ul class="detail-list"><li>No evidence references</li></ul>';
    return '<ul class="detail-list">' + items.join("") + "</ul>";
  }

  // Pure helpers (kept unit-testable like the other view modules).
  function metricCard(label, value, detail) {
    return (
      '<div class="metric-card"><span>' +
      esc(label) +
      "</span><strong>" +
      esc(value) +
      "</strong><small>" +
      esc(detail || "") +
      "</small></div>"
    );
  }

  function lifecycleActionsHtml(p) {
    var state = p.state || p.review_status || "";
    var id = p.proposal_id || "";
    function btn(action, label, primary) {
      return (
        '<button type="button" class="btn small ' + (primary ? "primary" : "secondary") +
        '" data-gov-action="' + action + '" data-gov-id="' + esc(id) + '">' + label + "</button>"
      );
    }
    var buttons = "";
    if (state === "nvidia_generated") buttons = btn("normalize", "Normalize", true);
    else if (state === "ab_normalized") buttons = btn("validate", "Validate", true);
    else if (state === "validated_unreviewed") buttons = btn("audit", "Audit", true);
    else if (state === "auditor_verified") buttons = btn("approve", "Approve", true) + btn("reject", "Reject");
    else if (state === "human_approved") buttons = btn("promote", "Promote", true) + btn("reject", "Reject");
    else if (state === "promoted") buttons = '<span class="small muted">Promoted to KG</span>';
    else buttons = '<span class="small muted">Closed</span>';
    return '<div class="gov-actions">' + buttons + "</div>";
  }

  function proposalRowsHtml(items) {
    var rows = items.map(function (proposal) {
      var p = proposal && typeof proposal === "object" ? proposal : {};
      var provenance = p.provenance && typeof p.provenance === "object" ? p.provenance : {};
      var history = asArray(p.history);
      var modelIds = asArray(provenance.model_ids).join(", ");
      var confidence =
        provenance.confidence === null || provenance.confidence === undefined
          ? null
          : String(provenance.confidence);
      return (
        "<tr>" +
        '<td data-label="Proposal"><strong class="subject">' +
        esc(text(p.subject, "Untitled proposal")) +
        '</strong><small class="trust-sub">' +
        esc(text(p.kind, "unknown kind") + " · " + text(p.proposal_id, "no id")) +
        "</small></td>" +
        '<td data-label="Review state"><span class="run-status run-status--partial">' +
        esc(text(p.review_status || p.state, "unknown")) +
        "</span></td>" +
        '<td data-label="Provenance">' +
        detailList([
          ["Source", provenance.source_system],
          ["Locator", provenance.source_locator],
          ["Process", provenance.generation_process],
          ["Generation", provenance.generation_id],
          ["Models", modelIds],
          ["Confidence", confidence],
          ["Generated", provenance.generated_at ? date(provenance.generated_at) : null],
        ]) +
        "</td>" +
        '<td data-label="Evidence">' +
        evidenceList(provenance.evidence_refs) +
        "</td>" +
        '<td data-label="Lifecycle">' + lifecycleActionsHtml(p) +
        "</td>" +
        '<td data-label="Validation &amp; review">' +
        detailList([
          ["Verifier", provenance.verifier],
          ["Verified", provenance.verified_at ? date(provenance.verified_at) : null],
          ["Reviewer", provenance.reviewer],
          ["Reviewed", provenance.reviewed_at ? date(provenance.reviewed_at) : null],
          ["History events", history.length || null],
          ["Supersedes", provenance.supersedes],
          ["Superseded by", provenance.superseded_by],
        ]) +
        "</td>" +
        "</tr>"
      );
    });
    return (
      '<table class="data-table table-cards"><caption class="trust-caption">Proposal registry · ' +
      items.length +
      " record(s), read only.</caption>" +
      '<thead><tr><th scope="col">Proposal</th><th scope="col">Review state</th>' +
      '<th scope="col">Provenance</th><th scope="col">Evidence</th>' +
      '<th scope="col">Lifecycle</th>' +
      '<th scope="col">Validation &amp; review</th></tr></thead><tbody>' +
      rows.join("") +
      "</tbody></table>"
    );
  }

  function versionsHtml(items) {
    return (
      '<div class="version-list">' +
      items
        .map(function (version) {
          var v = version && typeof version === "object" ? version : {};
          var title = text(v.version || v.version_id || v.id, "Version");
          var badge = v.status
            ? ' <span class="badge neutral">' + esc(String(v.status)) + "</span>"
            : "";
          var details = Object.keys(v)
            .filter(function (key) {
              return !["version", "version_id", "id", "status"].includes(key) && v[key] !== null && v[key] !== undefined;
            })
            .map(function (key) {
              var value = v[key];
              var shown =
                typeof value === "object" ? JSON.stringify(value) : String(value);
              return esc(key.replaceAll("_", " ")) + ": " + esc(shown);
            })
            .join(" · ");
          return (
            '<div class="list-row"><span><strong>' +
            esc(title) +
            badge +
            "</strong>" +
            (details ? "<small>" + details + "</small>" : "") +
            "</span></div>"
          );
        })
        .join("") +
      "</div>"
    );
  }

  function ontologySummary() {
    // `state` is a global lexical binding from app.js (not on window); it is
    // populated by loadOntologyData() before any view module initialises.
    if (typeof state === "undefined" || !state || !state.ontology) return null;
    return state.ontology.summary || null;
  }

  function setStageText(id, value) {
    var el = byId(id);
    if (el) el.textContent = value;
  }

  function renderMetrics(health, proposals, versions) {
    var box = byId("governance-metrics");
    if (!box) return;
    var cards = [];
    if (health.status === "fulfilled") {
      var data = health.value || {};
      cards.push(
        metricCard(
          "Platform health",
          text(data.status || (data.ok ? "Healthy" : "Available")),
          [data.version && "Version " + data.version, data.mode]
            .filter(Boolean)
            .join(" · ") || "Health endpoint responded"
        )
      );
    } else {
      cards.push(metricCard("Platform health", "Unavailable", "Could not reach GET /api/health"));
    }
    if (proposals.status === "fulfilled") {
      var pData = proposals.value || {};
      cards.push(
        metricCard(
          "Ontology proposals",
          String(pData.count ?? asArray(pData.proposals).length),
          "Read-only proposal registry"
        )
      );
    } else {
      cards.push(metricCard("Ontology proposals", "Unavailable", "Could not reach GET /api/ontology/proposals"));
    }
    if (versions.status === "fulfilled") {
      var vData = versions.value || {};
      cards.push(
        metricCard(
          "Published versions",
          String(vData.count ?? asArray(vData.versions).length),
          "Recorded ontology releases"
        )
      );
    } else {
      cards.push(metricCard("Published versions", "Unavailable", "Could not reach GET /api/ontology/version"));
    }
    var summary = ontologySummary();
    if (summary) {
      var violations = Array.isArray(summary.violations) ? summary.violations.length : 0;
      cards.push(
        metricCard(
          "Validation violations",
          String(violations),
          violations
            ? "SHACL checks reported " + violations + " issue(s)"
            : "SHACL checks passed · " + (summary.concepts || 0) + " concepts mapped"
        )
      );
    } else {
      cards.push(metricCard("Validation violations", "Unavailable", "Could not reach GET /api/ontology"));
    }
    try {
      var ppc = proposals.status === "fulfilled" ? String((proposals.value || {}).count ?? asArray((proposals.value || {}).proposals).length) : null;
      if (ppc !== null) {
        setStageText("p-stage-mapper", ppc + " proposal(s) mapped");
        setStageText("p-stage-auditor", ppc + " proposal(s) audited");
        setStageText("p-stage-review", ppc + " proposal(s) in review pool");
      }
      var vvc = versions.status === "fulfilled" ? String((versions.value || {}).count ?? asArray((versions.value || {}).versions).length) : null;
      if (vvc !== null) setStageText("p-stage-promotion", vvc + " published version(s)");
      if (typeof violations !== "undefined") {
        setStageText("p-stage-shacl", violations ? violations + " violation(s) reported" : "0 violations");
      }
    } catch (err) {
      /* stage labels are decorative; metrics above remain authoritative */
    }
    box.innerHTML = cards.join("");
  }

  function renderProposals(result) {
    var box = byId("governance-proposals");
    var count = byId("governance-proposal-count");
    if (!box) return;
    if (result.status === "rejected") {
      if (count) count.textContent = "Could not load";
      box.innerHTML =
        '<div class="empty-panel" role="alert"><strong>Proposals unavailable</strong><p>' +
        esc(result.reason && result.reason.message) +
        "</p></div>";
      return;
    }
    var data = result.value || {};
    var items = asArray(data.proposals);
    if (count) {
      count.textContent =
        items.length + (items.length === 1 ? " proposal" : " proposals");
    }
    if (!items.length) {
      box.innerHTML =
        '<div class="empty-panel"><strong>No proposals are currently recorded</strong><p>Proposals appear once NVIDIA output passes through the Mapper, SHACL and Auditor stages.</p></div>';
      return;
    }
    box.innerHTML = proposalRowsHtml(items);
  }

  function renderVersions(result) {
    var box = byId("governance-versions");
    if (!box) return;
    if (result.status === "rejected") {
      box.innerHTML =
        '<div class="empty-panel" role="alert"><strong>Versions unavailable</strong><p>' +
        esc(result.reason && result.reason.message) +
        "</p></div>";
      return;
    }
    var data = result.value || {};
    var items = asArray(data.versions);
    if (!items.length) {
      box.innerHTML =
        '<div class="empty-panel"><strong>No published ontology versions</strong><p>Recorded releases appear here after an approved promotion.</p></div>';
      return;
    }
    box.innerHTML = versionsHtml(items);
  }

  function bindImpactForm() {
    var form = byId("governance-impact-form");
    if (!form || form.dataset.bound === "1") return;
    form.dataset.bound = "1";
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var input = byId("governance-subject");
      var button = byId("governance-impact-submit");
      var output = byId("governance-impact");
      if (!input || !output) return;
      var subject = input.value.trim();
      if (!subject) return;
      button.disabled = true;
      output.innerHTML = '<div class="loading-line inset">Analyzing impact…</div>';
      globalThis
        .api("/api/ontology/impact?subject=" + encodeURIComponent(subject))
        .then(function (result) {
          var report = result && result.impact ? result.impact : {};
          output.innerHTML =
            '<div class="run-trace">' +
            esc(JSON.stringify(report, null, 2)) +
            "</div>";
        })
        .catch(function (error) {
          output.innerHTML =
            '<div class="empty-panel" role="alert"><strong>Impact analysis failed</strong><p>' +
            esc(error && error.message) +
            "</p></div>";
        })
        .finally(function () {
          button.disabled = false;
        });
    });
  }

  var loading = false;

  function loadAll() {
    if (loading) return;
    loading = true;
    Promise.allSettled([
      globalThis.api("/api/health"),
      globalThis.api("/api/ontology/proposals"),
      globalThis.api("/api/ontology/version"),
    ]).then(function (results) {
      loading = false;
      renderMetrics(results[0], results[1], results[2]);
      renderProposals(results[1]);
      renderVersions(results[2]);
    });
  }

  function showGovError(message) {
    if (typeof toast === "function") {
      toast(message, "bad");
      return;
    }
    var box = byId("governance-proposals");
    if (box) {
      var note = document.createElement("p");
      note.className = "small muted";
      note.textContent = message;
      box.prepend(note);
    }
  }

  function bindLifecycleActions() {
    var box = byId("governance-proposals");
    if (box && !box.dataset.govBound) {
      box.dataset.govBound = "1";
      box.addEventListener("click", function (event) {
        var btn = event.target.closest ? event.target.closest("[data-gov-action]") : null;
        if (!btn) return;
        var action = btn.getAttribute("data-gov-action");
        var id = btn.getAttribute("data-gov-id");
        btn.disabled = true;
        globalThis
          .api("/api/ontology/proposals/" + encodeURIComponent(id) + "/" + action, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({}),
          })
          .then(function () {
            loadAll();
          })
          .catch(function (error) {
            btn.disabled = false;
            showGovError(error.message);
          });
      });
    }
    var gen = byId("governance-generate");
    if (gen && !gen.dataset.govBound) {
      gen.dataset.govBound = "1";
      gen.addEventListener("click", function () {
        gen.disabled = true;
        globalThis
          .api("/api/ontology/generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ databases: ["agent-capabilities"] }),
          })
          .then(function () {
            gen.disabled = false;
            loadAll();
          })
          .catch(function (error) {
            gen.disabled = false;
            showGovError(error.message);
          });
      });
    }
  }

  function init() {
    bindImpactForm();
    bindLifecycleActions();
    loadAll();
  }

  return {
    init: init,
    metricCard: metricCard,
    proposalRowsHtml: proposalRowsHtml,
    versionsHtml: versionsHtml,
  };
});
