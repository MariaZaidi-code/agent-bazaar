(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).trust = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }

  function str(value) {
    return value == null ? "" : String(value);
  }

  function num(value, fallback) {
    var parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function fmt(value, digits) {
    var n = num(value, 0);
    var scale = Math.pow(10, digits);
    return (Math.round(n * scale) / scale).toFixed(digits);
  }

  // ---- pure helpers (unit-tested) ----------------------------------------

  // Normalize the trust rows from GET /api/monitoring (`trust` key).
  // Every field shown in the UI comes straight from the registry payload.
  function registryRows(payload) {
    var list = Array.isArray(payload) ? payload : asArray(payload && payload.trust);
    var rows = list
      .filter(function (row) {
        return row && typeof row === "object" && str(row.provider_id);
      })
      .map(function (row) {
        return {
          provider_id: str(row.provider_id),
          score: num(row.score, 0.5),
          successes: num(row.successes, 0),
          failures: num(row.failures, 0),
          evidence: num(row.evidence, 0),
          probes: Math.trunc(num(row.probes, 0)),
          calls: Math.trunc(num(row.calls, 0)),
          schema_pass: Math.trunc(num(row.schema_pass, 0)),
          ratings_count: Math.trunc(num(row.ratings_count, 0)),
          ratings_sum: num(row.ratings_sum, 0),
          contradictions: Math.trunc(num(row.contradictions, 0)),
          demoted: !!row.demoted,
          updated_at: str(row.updated_at),
        };
      });
    rows.sort(function (left, right) {
      return right.score - left.score || right.evidence - left.evidence || left.provider_id.localeCompare(right.provider_id);
    });
    return rows;
  }

  function statusOf(row) {
    if (!row || typeof row !== "object") return { key: "unevidenced", label: "No evidence yet", cls: "" };
    if (row.demoted) return { key: "demoted", label: "Demoted", cls: "run-status--failed" };
    if (num(row.evidence, 0) <= 0) return { key: "unevidenced", label: "No evidence yet", cls: "" };
    return { key: "active", label: "Active", cls: "run-status--completed" };
  }

  // Compact evidence summary — always rendered next to a score.
  function evidenceLine(row) {
    var item = row && typeof row === "object" ? row : {};
    return (
      fmt(item.successes, 2) + " success / " + fmt(item.failures, 2) + " failure weight · " +
      fmt(item.evidence, 2) + " evidence · " + Math.trunc(num(item.probes, 0)) + " probe(s) · " +
      Math.trunc(num(item.calls, 0)) + " call(s)"
    );
  }

  // "Why" for a registry score, built only from payload fields.
  function scoreWhy(row) {
    var item = row && typeof row === "object" ? row : {};
    if (num(item.evidence, 0) <= 0) {
      return "Default prior — no signals have been recorded for this provider yet, so this score is not an observation.";
    }
    var why =
      "Recomputed from " + fmt(item.successes, 2) + " success / " + fmt(item.failures, 2) +
      " failure weight (" + fmt(item.evidence, 2) + " evidence)";
    var contradictions = Math.trunc(num(item.contradictions, 0));
    if (contradictions > 0) why += ", including " + contradictions + " contradiction(s)";
    why += ".";
    if (item.demoted) {
      why += " Demoted: accumulated evidence crossed the registry's demotion threshold and the score fell below it.";
    }
    if (item.updated_at) {
      why +=
        " Last signal at " + str(item.updated_at).replace("T", " ").slice(0, 19) +
        "; registry scores decay over time, so older evidence weighs less.";
    }
    return why;
  }

  // "Why" for one recorded signal (trust_history row): outcome + weight +
  // source + the reason the backend stored with it.
  function historyWhy(row) {
    var item = row && typeof row === "object" ? row : {};
    var parts = [
      str(item.signal || "signal"),
      item.success ? "success" : "failure",
      "weight " + fmt(item.weight, 2),
      "via " + str(item.source || "unknown source"),
    ];
    var reason = str(item.reason).trim();
    if (reason) parts.push(reason);
    return parts.join(" · ");
  }

  // Normalize drift alerts from GET /api/monitoring (`drift_alerts` key).
  function alertRows(payload) {
    var list = Array.isArray(payload) ? payload : asArray(payload && payload.drift_alerts);
    var rows = list
      .filter(function (row) {
        return row && typeof row === "object";
      })
      .map(function (row) {
        return {
          alert_id: str(row.alert_id),
          tool_id: str(row.tool_id),
          provider_id: str(row.provider_id),
          severity: str(row.severity || "medium"),
          reasons: asArray(row.reasons)
            .map(str)
            .filter(Boolean),
          detected_at: str(row.detected_at || row.timestamp),
          correlation_id: str(row.correlation_id),
        };
      });
    rows.sort(function (left, right) {
      return right.detected_at.localeCompare(left.detected_at);
    });
    return rows;
  }

  function severityClass(severity) {
    var value = str(severity).toLowerCase();
    if (value === "high") return "run-status--failed";
    if (value === "low") return "run-status--completed";
    if (value === "medium") return "run-status--partial";
    return "run-status--partial";
  }

  // ---- rendering ----------------------------------------------------------

  function registryTableHtml(rows) {
    if (!rows.length) {
      return (
        '<div class="empty-state inline"><strong>No providers in the trust registry</strong>' +
        "<p>Scores appear after the first execution, probe or rating signal is recorded for a provider.</p></div>"
      );
    }
    var body = rows
      .map(function (row) {
        var status = statusOf(row);
        return (
          "<tr>" +
          '<td data-label="Provider"><button type="button" class="run-open" data-trust-provider="' +
          esc(row.provider_id) + '">' + esc(row.provider_id) + "</button></td>" +
          '<td data-label="Score"><strong class="trust-score">' + fmt(row.score, 3) +
          '</strong><small class="trust-sub">' + fmt(row.successes, 2) + " / " + fmt(row.failures, 2) + " weight</small></td>" +
          '<td data-label="Evidence"><strong class="trust-score">' + fmt(row.evidence, 2) +
          '</strong><small class="trust-sub">' + row.probes + " probes · " + row.calls + " calls</small></td>" +
          '<td data-label="Signals"><small class="trust-sub">schema ' + row.schema_pass +
          " · ratings " + row.ratings_count + " · contradictions " + row.contradictions + "</small></td>" +
          '<td data-label="Status"><span class="run-status ' + status.cls + '">' + esc(status.label) + "</span></td>" +
          "</tr>"
        );
      })
      .join("");
    return (
      '<table class="data-table"><caption class="trust-caption">Trust registry · ' + rows.length +
      " provider(s), score descending. Every score is shown with the evidence behind it.</caption>" +
      '<thead><tr><th scope="col">Provider</th><th scope="col">Score</th><th scope="col">Evidence</th>' +
      '<th scope="col">Signals</th><th scope="col">Status</th></tr></thead><tbody>' + body + "</tbody></table>"
    );
  }

  function detailCell(label, value) {
    return "<div><span>" + esc(label) + "</span><strong>" + esc(value) + "</strong></div>";
  }

  function detailHtml(stateRow, history, replay) {
    var row = stateRow && typeof stateRow === "object" ? stateRow : {};
    var providerId = str(row.provider_id);
    var status = statusOf(row);
    var items = asArray(history).filter(function (item) {
      return item && typeof item === "object";
    });
    var parts = [];

    parts.push(
      '<div class="trust-detail-head"><span class="run-status ' + status.cls + '">' + esc(status.label) + "</span>" +
      "<strong>" + esc(providerId || "provider") + "</strong>" +
      '<span class="trust-score">score ' + fmt(num(row.score, 0.5), 3) +
      " · evidence " + fmt(num(row.evidence, 0), 2) + "</span></div>"
    );
    parts.push('<p class="trust-why"><strong>Why this score:</strong> ' + esc(scoreWhy(row)) + "</p>");
    parts.push(
      '<div class="trust-detail-grid">' +
      detailCell("Successes", fmt(row.successes, 2)) +
      detailCell("Failures", fmt(row.failures, 2)) +
      detailCell("Evidence", fmt(row.evidence, 2)) +
      detailCell("Probes", Math.trunc(num(row.probes, 0))) +
      detailCell("Calls", Math.trunc(num(row.calls, 0))) +
      detailCell("Schema passes", Math.trunc(num(row.schema_pass, 0))) +
      detailCell("Ratings", Math.trunc(num(row.ratings_count, 0)) + " (" + fmt(row.ratings_sum, 2) + ")") +
      detailCell("Contradictions", Math.trunc(num(row.contradictions, 0))) +
      "</div>"
    );

    if (replay && typeof replay === "object" && Number.isFinite(Number(replay.updates))) {
      var matches = !!replay.matches;
      parts.push(
        '<div class="replay-line' + (matches ? "" : " bad") + '"><span>Replayed ' +
        fmt(replay.replayed_score, 3) + " from " + Math.trunc(num(replay.updates, 0)) + " update(s) (" +
        fmt(replay.replayed_successes, 2) + " success / " + fmt(replay.replayed_failures, 2) +
        " failure weight). " +
        (matches ? "Ledger and live state agree." : "Ledger replay does not match the live score.") +
        "</span></div>"
      );
    }

    if (items.length) {
      var shown = items.slice(0, 30);
      parts.push(
        '<p class="small muted">Recorded signals, newest first — each with the reason and source behind it' +
        (items.length > shown.length ? " (showing " + shown.length + " of " + items.length + ")" : "") + ".</p>"
      );
      parts.push(
        '<div class="trust-history">' +
        shown
          .map(function (item) {
            var time = str(item.created_at).replace("T", " ").slice(0, 19);
            return (
              '<div class="trust-history-row"><time>' + esc(time || "—") + "</time>" +
              "<span>" + esc(historyWhy(item)) + "</span>" +
              "<strong>" + fmt(num(item.score, 0.5), 3) + "</strong></div>"
            );
          })
          .join("") +
        "</div>"
      );
    } else {
      parts.push(
        '<div class="empty-state inline"><strong>No trust signals yet</strong>' +
        "<p>This provider has no recorded execution or probe evidence. Its score is the default prior, not an observation.</p></div>"
      );
    }

    if (providerId) {
      parts.push(
        '<button type="button" class="btn secondary small mt-10" data-open-trust-history="' +
        esc(providerId) + '">View in Trust history</button>'
      );
    }
    return parts.join("");
  }

  function alertsHtml(alerts) {
    if (!alerts.length) {
      return (
        '<div class="empty-state inline"><strong>No audit findings recorded</strong>' +
        "<p>The Auditor records a finding when a verification or monitor pass detects drift. " +
        "Run a check in the verification console to establish a fresh baseline.</p></div>"
      );
    }
    return (
      '<ul class="trust-alerts">' +
      alerts
        .map(function (alert) {
          var reasons = alert.reasons.length
            ? '<ul class="wf-steps">' +
              alert.reasons
                .map(function (reason) {
                  return "<li>" + esc(reason) + "</li>";
                })
                .join("") +
              "</ul>"
            : "";
          var time = alert.detected_at.replace("T", " ").slice(0, 19);
          return (
            '<li class="trust-alert"><div class="trust-detail-head">' +
            '<span class="run-status ' + severityClass(alert.severity) + '">' + esc(alert.severity) + "</span>" +
            "<strong>" + esc(alert.tool_id || "tool") + "</strong>" +
            '<span class="trust-sub trust-inline">' + esc(alert.provider_id) + "</span>" +
            '<span class="trust-sub trust-inline">' + esc(time || "—") + "</span></div>" +
            reasons +
            '<div class="trust-sub">alert ' + esc(alert.alert_id || "—") +
            (alert.correlation_id ? " · correlation " + esc(alert.correlation_id) : "") + "</div>" +
            "</li>"
          );
        })
        .join("") +
      "</ul>"
    );
  }

  // ---- init ---------------------------------------------------------------

  async function init() {
    var listBox = document.getElementById("trust-registry-list");
    var detailBox = document.getElementById("trust-registry-detail");
    var countBadge = document.getElementById("trust-registry-count");
    var auditBox = document.getElementById("trust-audit-list");
    var auditBadge = document.getElementById("trust-audit-count");
    if (!listBox) return;

    var stateRef = typeof state !== "undefined" ? state : null;
    var selectedId = "";
    var lastPayload = null;

    function monitoring() {
      return stateRef && stateRef.monitoring && typeof stateRef.monitoring === "object" ? stateRef.monitoring : null;
    }

    function render() {
      var data = monitoring();
      if (!data) {
        var message = (stateRef && stateRef.monitoringError) || "Monitoring data is unavailable.";
        var errorHtml =
          '<div class="empty-state inline" role="alert"><strong>Trust registry unavailable</strong><p>' +
          esc(message) + '</p><button type="button" class="btn secondary small" data-trust-retry>Retry</button></div>';
        listBox.innerHTML = errorHtml;
        if (auditBox) auditBox.innerHTML = errorHtml;
        if (countBadge) countBadge.textContent = "—";
        if (auditBadge) auditBadge.textContent = "—";
        return;
      }
      var rows = registryRows(data);
      if (countBadge) countBadge.textContent = rows.length + " provider" + (rows.length === 1 ? "" : "s");
      listBox.innerHTML = registryTableHtml(rows);
      var alerts = alertRows(data);
      if (auditBadge) auditBadge.textContent = alerts.length + " finding" + (alerts.length === 1 ? "" : "s");
      if (auditBox) auditBox.innerHTML = alertsHtml(alerts);
      if (lastPayload && selectedId && detailBox) {
        detailBox.innerHTML = detailHtml(
          lastPayload.state || { provider_id: selectedId },
          lastPayload.history,
          lastPayload.replay || {}
        );
      }
    }

    render();

    if (!monitoring()) {
      var attempts = 0;
      var pollTimer = window.setInterval(function () {
        attempts += 1;
        render();
        if (monitoring() || attempts >= 12) window.clearInterval(pollTimer);
      }, 800);
    }

    // Re-render these panels whenever the Trust Center refreshes its data
    // (the Refresh evidence button and post-verification reloads both end in
    // renderTrustCenterData, so wrapping it keeps everything in sync).
    var baseRender = globalThis.renderTrustCenterData;
    if (typeof baseRender === "function" && !baseRender.__abzTrustRegistry) {
      var wrapped = function () {
        var out = baseRender.apply(this, arguments);
        render();
        return out;
      };
      wrapped.__abzTrustRegistry = true;
      globalThis.renderTrustCenterData = wrapped;
    }

    listBox.addEventListener("click", async function (event) {
      var retry = event.target.closest("[data-trust-retry]");
      if (retry) {
        if (typeof globalThis.loadMonitoringData === "function") {
          await globalThis.loadMonitoringData();
        }
        render();
        return;
      }
      var button = event.target.closest("[data-trust-provider]");
      if (!button || !detailBox) return;
      var providerId = button.getAttribute("data-trust-provider") || "";
      if (!providerId) return;
      detailBox.innerHTML = '<p class="small muted">Loading trust detail for ' + esc(providerId) + "…</p>";
      try {
        var payload = await api("/api/trust/" + encodeURIComponent(providerId));
        lastPayload = payload && typeof payload === "object" ? payload : {};
        selectedId = providerId;
        detailBox.innerHTML = detailHtml(
          lastPayload.state || { provider_id: providerId },
          lastPayload.history,
          lastPayload.replay || {}
        );
      } catch (error) {
        lastPayload = null;
        selectedId = "";
        detailBox.innerHTML =
          '<div class="empty-state inline" role="alert"><strong>Trust detail unavailable</strong><p>' +
          esc((error && error.message) || "unknown error") + "</p></div>";
      }
    });

    if (detailBox) {
      detailBox.addEventListener("click", function (event) {
        var link = event.target.closest("[data-open-trust-history]");
        if (!link) return;
        var providerId = link.getAttribute("data-open-trust-history") || "";
        var select = document.getElementById("trust-provider");
        if (!select || !providerId) return;
        var exists = false;
        for (var i = 0; i < select.options.length; i += 1) {
          if (select.options[i].value === providerId) {
            exists = true;
            break;
          }
        }
        if (!exists) {
          var option = document.createElement("option");
          option.value = providerId;
          option.textContent = providerId;
          select.appendChild(option);
        }
        select.value = providerId;
        select.dispatchEvent(new Event("change"));
        var panel = select.closest(".panel");
        if (panel && typeof panel.scrollIntoView === "function") panel.scrollIntoView({ block: "nearest" });
      });
    }
  }

  return {
    init: init,
    registryRows: registryRows,
    statusOf: statusOf,
    evidenceLine: evidenceLine,
    scoreWhy: scoreWhy,
    historyWhy: historyWhy,
    alertRows: alertRows,
    severityClass: severityClass,
    registryTableHtml: registryTableHtml,
    detailHtml: detailHtml,
    alertsHtml: alertsHtml,
  };
});
