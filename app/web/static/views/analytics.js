(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).analytics = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // U9 Usage analytics: extends the existing platform.js renderer (which owns
  // #analytics-metrics/-chart/-tools/-capabilities) with SVG charts, a
  // client-side range filter, the admin overview and service metrics.
  // Every number rendered here comes from GET /api/analytics,
  // GET /api/admin/analytics or GET /api/metrics — never from local guesses.

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  function str(value) {
    return value == null ? "" : String(value);
  }

  function num(value, fallback) {
    var parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }

  function fmt(value, digits) {
    var n = num(value, 0);
    var scale = Math.pow(10, digits);
    return (Math.round(n * scale) / scale).toFixed(digits);
  }

  // ---- pure helpers (unit-tested) ----------------------------------------

  // The API returns at most the last 14 days, so the browser-side filter can
  // only choose 7 or 14; anything else falls back to the full window.
  function rangeDays(days, range) {
    var list = asArray(days);
    var n = Math.trunc(num(range, 14));
    if (n !== 7 && n !== 14) n = 14;
    return list.slice(-n);
  }

  // completed + failed == tasks by construction in analytics_payload; the
  // "other" segment only exists as a safety net for anomalous payloads.
  // Colours are applied via CSS classes (abz-arc-*/abz-swatch-*) because the
  // page ships a strict style-src 'self' CSP that blocks inline style attrs.
  function outcomeSegments(totals) {
    var source = totals && typeof totals === "object" ? totals : {};
    var tasks = Math.max(0, Math.trunc(num(source.tasks, 0)));
    var completed = Math.max(0, Math.trunc(num(source.completed, 0)));
    var failed = Math.max(0, Math.trunc(num(source.failed, 0)));
    var other = Math.max(0, tasks - completed - failed);
    return [
      { key: "completed", label: "Completed", value: completed },
      { key: "failed", label: "Failed or partial", value: failed },
      { key: "other", label: "Other", value: other },
    ];
  }

  // SVG line chart of tasks per day. Returns null for an empty series so the
  // caller can show the honest "no activity yet" state instead.
  function lineChartSvg(days) {
    var rows = asArray(days).filter(function (row) {
      return row && typeof row === "object" && str(row.date);
    });
    if (!rows.length) return null;
    var width = 640;
    var height = 240;
    var padL = 44;
    var padR = 14;
    var padT = 18;
    var padB = 36;
    var plotW = width - padL - padR;
    var plotH = height - padT - padB;
    var values = rows.map(function (row) {
      return Math.max(0, num(row.tasks, 0));
    });
    var max = Math.max(1, Math.max.apply(null, values));
    var count = rows.length;
    var xs = values.map(function (_value, index) {
      return count === 1 ? padL + plotW / 2 : padL + (index * plotW) / (count - 1);
    });
    var ys = values.map(function (value) {
      return padT + (1 - value / max) * plotH;
    });
    var points = xs
      .map(function (x, index) {
        return fmt(x, 1) + "," + fmt(ys[index], 1);
      })
      .join(" ");
    var dots = xs
      .map(function (x, index) {
        return (
          '<circle class="abz-dot" cx="' + fmt(x, 1) + '" cy="' + fmt(ys[index], 1) + '" r="3.5"></circle>'
        );
      })
      .join("");
    var step = Math.max(1, Math.ceil(count / 7));
    var xLabels = xs
      .map(function (x, index) {
        if (index % step !== 0 && index !== count - 1) return "";
        return (
          '<text x="' + fmt(x, 1) + '" y="' + (height - 12) + '" text-anchor="middle">' +
          esc(str(rows[index].date).slice(5)) +
          "</text>"
        );
      })
      .join("");
    var summary = rows
      .map(function (row, index) {
        return str(row.date) + ": " + values[index] + " task" + (values[index] === 1 ? "" : "s");
      })
      .join(". ");
    return (
      '<svg class="analytics-svg" viewBox="0 0 ' +
      width +
      " " +
      height +
      '" role="img" xmlns="http://www.w3.org/2000/svg" aria-label="' +
      esc("Tasks per day. " + summary) +
      '">' +
      '<line x1="' +
      padL +
      '" y1="' +
      (padT + plotH) +
      '" x2="' +
      (width - padR) +
      '" y2="' +
      (padT + plotH) +
      '" stroke="currentColor" opacity="0.35"></line>' +
      '<line x1="' +
      padL +
      '" y1="' +
      padT +
      '" x2="' +
      (width - padR) +
      '" y2="' +
      padT +
      '" stroke="currentColor" opacity="0.15"></line>' +
      '<text x="' +
      (padL - 8) +
      '" y="' +
      (padT + 4) +
      '" text-anchor="end">' +
      max +
      "</text>" +
      '<text x="' +
      (padL - 8) +
      '" y="' +
      (padT + plotH + 4) +
      '" text-anchor="end">0</text>' +
      '<polyline class="abz-line" fill="none" stroke-width="2.5" points="' +
      points +
      '"></polyline>' +
      dots +
      xLabels +
      "</svg>"
    );
  }

  function trendTable(days) {
    var rows = asArray(days);
    if (!rows.length) return "";
    var body = rows
      .map(function (row) {
        return (
          "<tr><td>" + esc(str(row.date)) + "</td><td>" + Math.max(0, Math.trunc(num(row.tasks, 0))) + "</td></tr>"
        );
      })
      .join("");
    return (
      '<table class="sr-only"><caption>Tasks per day</caption><thead><tr><th>Date</th><th>Tasks</th></tr></thead><tbody>' +
      body +
      "</tbody></table>"
    );
  }

  // SVG donut of task outcomes. Shares are normalised against the larger of
  // the API total and the segment sum so an anomalous payload can never make
  // the arcs overlap.
  function donutSvg(segments, total) {
    var size = 160;
    var cx = 80;
    var cy = 80;
    var r = 56;
    var stroke = 22;
    var circumference = 2 * Math.PI * r;
    var list = asArray(segments);
    var safeTotal = Math.max(0, num(total, 0));
    var sum = list.reduce(function (acc, segment) {
      return acc + Math.max(0, num(segment && segment.value, 0));
    }, 0);
    var denominator = Math.max(safeTotal, sum, 1);
    var offset = 0;
    var arcs = list
      .map(function (segment) {
        var value = Math.max(0, num(segment && segment.value, 0));
        var dash = (value / denominator) * circumference;
        var arc =
          '<circle class="abz-arc abz-arc-' +
          esc(str(segment && segment.key)) +
          '" cx="' +
          cx +
          '" cy="' +
          cy +
          '" r="' +
          r +
          '" fill="none" stroke-width="' +
          stroke +
          '" stroke-dasharray="' +
          fmt(dash, 2) +
          " " +
          fmt(circumference - dash, 2) +
          '" stroke-dashoffset="' +
          fmt(-offset, 2) +
          '" transform="rotate(-90 ' +
          cx +
          " " +
          cy +
          ')"></circle>';
        offset += dash;
        return arc;
      })
      .join("");
    var summary = list
      .map(function (segment) {
        return str(segment && segment.label) + " " + Math.max(0, num(segment && segment.value, 0));
      })
      .join(", ");
    return (
      '<svg class="analytics-svg analytics-donut" viewBox="0 0 ' +
      size +
      " " +
      size +
      '" role="img" xmlns="http://www.w3.org/2000/svg" aria-label="' +
      esc("Task outcomes. " + summary + ". Total " + safeTotal + " tasks.") +
      '">' +
      '<circle class="abz-arc-bg" cx="' +
      cx +
      '" cy="' +
      cy +
      '" r="' +
      r +
      '" fill="none" stroke-width="' +
      stroke +
      '"></circle>' +
      arcs +
      '<text class="donut-total" x="' +
      cx +
      '" y="' +
      (cy - 4) +
      '" text-anchor="middle">' +
      safeTotal +
      '<tspan class="donut-label" x="' +
      cx +
      '" dy="20">tasks</tspan></text></svg>'
    );
  }

  // Parse the Prometheus text served by GET /api/metrics into the counters the
  // service panel displays. Unknown metric families are ignored.
  function parseMetricsText(text) {
    var out = { requests: 0, errors: 0, tools: 0, statuses: [] };
    str(text)
      .split(/\r?\n/)
      .forEach(function (line) {
        if (!line || line.charAt(0) === "#") return;
        var match = line.match(/^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+(-?[0-9.eE+]+)\s*$/);
        if (!match) return;
        var name = match[1];
        var labels = match[2] || "";
        var value = Number(match[3]);
        if (!Number.isFinite(value)) return;
        if (name === "agent_bazaar_requests_total") out.requests = value;
        else if (name === "agent_bazaar_request_errors_total") out.errors = value;
        else if (name === "agent_bazaar_tools_total") out.tools = value;
        else if (name === "agent_bazaar_responses_total") {
          var status = labels.match(/status="([^"]*)"/);
          if (status) out.statuses.push({ status: status[1], count: value });
        }
      });
    out.statuses.sort(function (left, right) {
      return right.count - left.count || left.status.localeCompare(right.status);
    });
    return out;
  }

  // ---- markup builders (unit-tested) -------------------------------------

  function emptyState(title, message) {
    return (
      '<div class="empty-panel compact"><strong>' + esc(title) + "</strong><p>" + esc(message) + "</p></div>"
    );
  }

  function errorState(title, message, retryKey) {
    return (
      '<div class="empty-state inline" role="alert"><strong>' +
      esc(title) +
      "</strong><p>" +
      esc(message) +
      '</p><button type="button" class="btn secondary small" data-analytics-retry="' +
      esc(retryKey) +
      '">Retry</button></div>'
    );
  }

  function signInState(message) {
    return (
      '<article class="card"><h2>Sign in for the administrator overview</h2><p>' +
      esc(message) +
      '</p><button class="btn primary" type="button" data-open-modal="auth-modal">Sign in</button></article>'
    );
  }

  function trendMarkup(days, range) {
    var active = range === 7 ? 7 : 14;
    var buttons = [7, 14]
      .map(function (n) {
        var on = n === active;
        return (
          '<button class="btn small ' +
          (on ? "primary" : "secondary") +
          '" type="button" data-range="' +
          n +
          '" aria-pressed="' +
          (on ? "true" : "false") +
          '">' +
          n +
          " days</button>"
        );
      })
      .join("");
    var sliced = rangeDays(days, active);
    var chart = lineChartSvg(sliced);
    var body = chart || emptyState("No activity yet", "Run a task to start the chart.");
    return (
      '<div class="analytics-range" role="group" aria-label="Chart range">' +
      buttons +
      "</div>" +
      body +
      trendTable(sliced) +
      '<p class="small muted">Showing the last 14 days; this range filter runs in your browser.</p>'
    );
  }

  function outcomesMarkup(payload) {
    var totals = payload && typeof payload === "object" && payload.totals ? payload.totals : {};
    var tasks = Math.max(0, Math.trunc(num(totals.tasks, 0)));
    if (!tasks) return emptyState("No recorded tasks yet", "Outcomes appear after your first task run.");
    var segments = outcomeSegments(totals);
    var legend = segments
      .map(function (segment) {
        return (
          '<span><i class="abz-swatch abz-swatch-' +
          esc(str(segment.key)) +
          '"></i>' +
          esc(segment.label) +
          " " +
          segment.value +
          "</span>"
        );
      })
      .join("");
    var table =
      '<table class="sr-only"><caption>Task outcomes</caption><thead><tr><th>Outcome</th><th>Tasks</th></tr></thead><tbody>' +
      segments
        .map(function (segment) {
          return "<tr><td>" + esc(segment.label) + "</td><td>" + segment.value + "</td></tr>";
        })
        .join("") +
      "</tbody></table>";
    return donutSvg(segments, tasks) + '<div class="analytics-legend">' + legend + "</div>" + table;
  }

  function adminMarkup(stats) {
    var source = stats && typeof stats === "object" ? stats : {};
    var rows = [
      ["Providers", source.provider_count],
      ["Mapped tools", source.tool_count],
      ["Ontology concepts", source.concept_count],
      ["Webhooks", source.webhook_count],
      ["Scheduled jobs", source.job_count],
      ["Recent task records", asArray(source.recent_tasks).length],
      ["Trust registry entries", asArray(source.trust).length],
      ["Mode", source.mode],
    ];
    var list = rows
      .map(function (row) {
        var value =
          row[0] === "Mode"
            ? esc(str(row[1] || "unknown"))
            : String(Math.max(0, Math.trunc(num(row[1], 0))));
        return (
          '<div class="list-row"><span><strong>' + esc(row[0]) + '</strong></span><span class="badge neutral">' + value + "</span></div>"
        );
      })
      .join("");
    return '<p class="small muted pad-y-12">Counts are workspace-wide and refresh with the page.</p>' + list;
  }

  function serviceMarkup(parsed) {
    var source = parsed && typeof parsed === "object" ? parsed : {};
    var statuses = asArray(source.statuses);
    var requests = Math.max(0, num(source.requests, 0));
    if (!requests && !statuses.length) {
      return emptyState("No service counters yet", "The metrics endpoint reported no requests.");
    }
    var rows = [
      ["HTTP requests served", requests],
      ["5xx responses", Math.max(0, num(source.errors, 0))],
      ["Catalogue tools loaded", Math.max(0, num(source.tools, 0))],
    ].concat(
      statuses.map(function (row) {
        return ["Responses with status " + str(row.status), Math.max(0, num(row.count, 0))];
      })
    );
    return rows
      .map(function (row) {
        return (
          '<div class="list-row"><span><strong>' +
          esc(row[0]) +
          '</strong></span><span class="badge neutral">' +
          row[1] +
          "</span></div>"
        );
      })
      .join("");
  }

  // ---- page wiring --------------------------------------------------------

  var initialized = false;
  var trendPayload = null;
  var trendRange = 14;

  function fillPlatformFailures(message) {
    // platform.js only surfaces fetch errors in #analytics-chart; if its own
    // request also failed, its other containers would stay on their loading
    // placeholders forever. Fill them — but only while they still show the
    // skeleton, so a successful platform render is never overwritten.
    ["analytics-metrics", "analytics-tools", "analytics-capabilities"].forEach(function (id) {
      var element = document.getElementById(id);
      if (element && element.querySelector(".skeleton")) {
        element.innerHTML = errorState("Analytics unavailable", message, "trend");
      }
    });
  }

  async function loadTrend() {
    var trendBox = document.getElementById("analytics-trend");
    var outcomeBox = document.getElementById("analytics-outcomes");
    try {
      var payload = await api("/api/analytics");
      trendPayload = payload && typeof payload === "object" ? payload : {};
      if (trendBox) trendBox.innerHTML = trendMarkup(trendPayload.by_day || [], trendRange);
      if (outcomeBox) outcomeBox.innerHTML = outcomesMarkup(trendPayload);
    } catch (error) {
      var message = (error && error.message) || "The analytics feed did not respond.";
      if (trendBox) trendBox.innerHTML = errorState("Analytics unavailable", message, "trend");
      if (outcomeBox) outcomeBox.innerHTML = errorState("Analytics unavailable", message, "trend");
      fillPlatformFailures(message);
    }
  }

  async function loadAdmin() {
    var box = document.getElementById("analytics-admin");
    if (!box) return;
    try {
      var me = await api("/api/auth/me");
      if (!me || me.authenticated !== true) {
        box.innerHTML = signInState(
          "The administrator overview lists workspace-wide counts and is available to signed-in workspace administrators."
        );
        return;
      }
      var stats = await api("/api/admin/analytics");
      box.innerHTML = adminMarkup(stats);
    } catch (error) {
      box.innerHTML = errorState(
        "Administrator overview unavailable",
        (error && error.message) || "The request failed.",
        "admin"
      );
    }
  }

  async function loadService() {
    var box = document.getElementById("analytics-service");
    if (!box) return;
    try {
      var response = await fetch("/api/metrics", { credentials: "same-origin" });
      if (!response.ok) throw new Error("The metrics endpoint responded with " + response.status + ".");
      box.innerHTML = serviceMarkup(parseMetricsText(await response.text()));
    } catch (error) {
      box.innerHTML = errorState(
        "Service metrics unavailable",
        (error && error.message) || "The request failed.",
        "service"
      );
    }
  }

  function onTrendClick(event) {
    var target = event.target && event.target.closest ? event.target.closest("[data-range]") : null;
    if (!target) return;
    var next = Math.trunc(num(target.getAttribute("data-range"), 0));
    if (next !== 7 && next !== 14) return;
    trendRange = next;
    var box = document.getElementById("analytics-trend");
    if (box && trendPayload) box.innerHTML = trendMarkup(trendPayload.by_day || [], trendRange);
  }

  function onRetry(event) {
    var target = event.target && event.target.closest ? event.target.closest("[data-analytics-retry]") : null;
    if (!target) return;
    var key = target.getAttribute("data-analytics-retry");
    if (key === "trend") loadTrend();
    else if (key === "admin") loadAdmin();
    else if (key === "service") loadService();
  }

  async function init() {
    if (initialized) return;
    initialized = true;
    var trendBox = document.getElementById("analytics-trend");
    if (trendBox) trendBox.addEventListener("click", onTrendClick);
    document.addEventListener("click", onRetry);
    var exportBtn = document.getElementById("analytics-export");
    if (exportBtn) {
      exportBtn.addEventListener("click", async function () {
        exportBtn.disabled = true;
        try {
          var payload = await api("/api/analytics");
          var totals = (payload && payload.totals) || {};
          var cell = function (v) { return '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"'; };
          var lines = [["Metric", "Value"].map(cell).join(",")];
          Object.keys(totals).sort().forEach(function (k) { lines.push([cell(k), cell(totals[k])].join(",")); });
          ((payload && payload.by_day) || []).forEach(function (d) {
            lines.push([cell("tasks_on_" + d.date), cell(d.tasks)].join(","));
          });
          var blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
          var url = URL.createObjectURL(blob);
          var a = document.createElement("a");
          a.href = url;
          a.download = "agentbazaar-analytics.csv";
          a.click();
          URL.revokeObjectURL(url);
        } catch (error) {
          if (typeof toast === "function") toast(error.message, "bad");
        } finally {
          exportBtn.disabled = false;
        }
      });
    }
    await Promise.allSettled([loadTrend(), loadAdmin(), loadService()]);
  }

  return {
    init: init,
    rangeDays: rangeDays,
    outcomeSegments: outcomeSegments,
    lineChartSvg: lineChartSvg,
    donutSvg: donutSvg,
    parseMetricsText: parseMetricsText,
    trendMarkup: trendMarkup,
    outcomesMarkup: outcomesMarkup,
    adminMarkup: adminMarkup,
    serviceMarkup: serviceMarkup,
    emptyState: emptyState,
    errorState: errorState,
    signInState: signInState,
  };
});
