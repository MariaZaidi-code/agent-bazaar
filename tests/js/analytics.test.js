import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import analytics from "../../app/web/static/views/analytics.js";

globalThis.ABUtils = utils;

const byDay = Array.from({ length: 14 }, (_unused, index) => ({
  date: `2026-11-${String(index + 1).padStart(2, "0")}`,
  tasks: index % 3,
}));

const totals = { tasks: 10, completed: 7, failed: 3, success_rate: 0.7, average_latency_ms: 120 };

describe("rangeDays", () => {
  it("returns the last 7 or 14 entries and defaults everything else to 14", () => {
    expect(analytics.rangeDays(byDay, 7)).toHaveLength(7);
    expect(analytics.rangeDays(byDay, 7)[0].date).toBe("2026-11-08");
    expect(analytics.rangeDays(byDay, 7)[6].date).toBe("2026-11-14");
    expect(analytics.rangeDays(byDay, 14)).toHaveLength(14);
    expect(analytics.rangeDays(byDay, 99)).toHaveLength(14);
    expect(analytics.rangeDays(byDay, "abc")).toHaveLength(14);
    expect(analytics.rangeDays(byDay, undefined)).toHaveLength(14);
    expect(analytics.rangeDays([], 7)).toEqual([]);
  });

  it("never invents days that the API did not return", () => {
    const short = [{ date: "2026-12-01", tasks: 2 }];
    expect(analytics.rangeDays(short, 14)).toEqual(short);
  });
});

describe("outcomeSegments", () => {
  it("splits the API totals without inventing a fourth bucket", () => {
    const segments = analytics.outcomeSegments(totals);
    expect(segments.map((segment) => segment.key)).toEqual(["completed", "failed", "other"]);
    expect(segments[0].value).toBe(7);
    expect(segments[1].value).toBe(3);
    expect(segments[2].value).toBe(0);
  });

  it("clamps negative or overflowing values", () => {
    const segments = analytics.outcomeSegments({ tasks: 5, completed: 4, failed: 4 });
    expect(segments[2].value).toBe(0); // completed + failed can never make "other" negative
    const empty = analytics.outcomeSegments(undefined);
    expect(empty.every((segment) => segment.value === 0)).toBe(true);
  });
});

describe("lineChartSvg", () => {
  it("draws one point per real day with an accessible label", () => {
    const svg = analytics.lineChartSvg(byDay);
    expect(svg).toBeTruthy();
    expect(svg).toContain('role="img"');
    expect(svg).toContain("aria-label=");
    expect(svg).toContain("2026-11-01: 0 tasks");
    expect(svg.match(/<circle /g)).toHaveLength(byDay.length);
    expect(svg).not.toContain("NaN");
    expect(svg).not.toContain("Infinity");
  });

  it("returns null for an empty series so the caller can show the zero state", () => {
    expect(analytics.lineChartSvg([])).toBeNull();
    expect(analytics.lineChartSvg(undefined)).toBeNull();
  });

  it("escapes dates before they reach the DOM", () => {
    const svg = analytics.lineChartSvg([{ date: '<img src=x onerror="alert(1)">', tasks: 2 }]);
    expect(svg).not.toContain("<img");
    expect(svg).toContain("&lt;img");
  });
});

describe("donutSvg", () => {
  it("renders real shares and a total in the accessible label", () => {
    const svg = analytics.donutSvg(analytics.outcomeSegments(totals), 10);
    expect(svg).toContain('role="img"');
    expect(svg).toContain("Completed 7");
    expect(svg).toContain("Failed or partial 3");
    expect(svg).toContain(">10<"); // centre total comes from the API
    expect(svg).not.toContain("NaN");
    const arcs = svg.match(/stroke-dasharray="[0-9.]+ [0-9.]+"/g) || [];
    expect(arcs.length).toBeGreaterThanOrEqual(3);
  });

  it("never overlaps arcs when a payload is anomalous", () => {
    const svg = analytics.donutSvg(analytics.outcomeSegments({ tasks: 5, completed: 4, failed: 4 }), 5);
    expect(svg).not.toContain("NaN");
    // dasharray values stay inside the circle circumference (2*pi*56 ~ 351.86)
    const values = [...svg.matchAll(/stroke-dasharray="([0-9.]+) /g)].map((match) => Number(match[1]));
    expect(values.every((value) => value >= 0 && value <= 351.87)).toBe(true);
  });
});

describe("parseMetricsText", () => {
  const text = [
    "# HELP agent_bazaar_requests_total Total HTTP requests served.",
    "# TYPE agent_bazaar_requests_total counter",
    "agent_bazaar_requests_total 42",
    "agent_bazaar_request_errors_total 2",
    "agent_bazaar_http_requests_total 42",
    "agent_bazaar_tools_total 17",
    'agent_bazaar_responses_total{status="200"} 40',
    'agent_bazaar_responses_total{status="500"} 2',
    'agent_bazaar_trust_score{provider="prov-a"} 0.8123',
    "not a metric line",
  ].join("\n");

  it("extracts only the counters the service panel displays", () => {
    const parsed = analytics.parseMetricsText(text);
    expect(parsed.requests).toBe(42);
    expect(parsed.errors).toBe(2);
    expect(parsed.tools).toBe(17);
    expect(parsed.statuses).toEqual([
      { status: "200", count: 40 },
      { status: "500", count: 2 },
    ]);
  });

  it("tolerates empty or malformed input", () => {
    expect(analytics.parseMetricsText("")).toEqual({ requests: 0, errors: 0, tools: 0, statuses: [] });
    expect(analytics.parseMetricsText(undefined).requests).toBe(0);
  });
});

describe("trendMarkup", () => {
  it("labels the browser-side range filter honestly and keeps a table fallback", () => {
    const html = analytics.trendMarkup(byDay, 14);
    expect(html).toContain('data-range="7"');
    expect(html).toContain('data-range="14"');
    expect(html).toContain('aria-pressed="true"');
    expect(html).toContain("runs in your browser");
    expect(html).toContain('class="sr-only"');
    expect(html.match(/<tr>/g)).toHaveLength(byDay.length + 1); // header row
  });

  it("marks 7 days as active when selected", () => {
    const html = analytics.trendMarkup(byDay, 7);
    expect(html).toContain('data-range="7" aria-pressed="true"');
    expect(html).toContain('data-range="14" aria-pressed="false"');
    expect(html.match(/<tr>/g)).toHaveLength(8); // 7 days + header
  });

  it("shows the zero state (not an error) when there is no activity", () => {
    const html = analytics.trendMarkup([], 14);
    expect(html).toContain("No activity yet");
    expect(html).not.toContain('role="alert"');
  });
});

describe("states distinguish unavailable data from zero data", () => {
  it("uses different copy and roles for error vs empty", () => {
    const error = analytics.errorState("Analytics unavailable", "boom", "trend");
    const empty = analytics.emptyState("No activity yet", "Run a task.");
    expect(error).toContain('role="alert"');
    expect(error).toContain("Analytics unavailable");
    expect(error).toContain('data-analytics-retry="trend"');
    expect(empty).toContain("No activity yet");
    expect(empty).not.toContain('role="alert"');
    expect(empty).not.toContain("Analytics unavailable");
  });
});

describe("outcomesMarkup", () => {
  it("renders the donut, legend and table from real totals", () => {
    const html = analytics.outcomesMarkup({ totals });
    expect(html).toContain("<svg");
    expect(html).toContain("analytics-legend");
    expect(html).toContain("Completed 7");
    expect(html).toContain("Failed or partial 3");
    expect(html).toContain('class="sr-only"');
  });

  it("shows an honest zero state when no tasks were recorded", () => {
    const html = analytics.outcomesMarkup({ totals: { tasks: 0, completed: 0, failed: 0 } });
    expect(html).toContain("No recorded tasks yet");
    expect(html).not.toContain("<svg");
  });
});

describe("adminMarkup", () => {
  it("shows only counts present in the admin payload", () => {
    const html = analytics.adminMarkup({
      provider_count: 3,
      tool_count: 12,
      concept_count: 5,
      webhook_count: 1,
      job_count: 2,
      recent_tasks: [{}, {}],
      trust: [{}],
      mode: "live",
    });
    expect(html).toContain("Providers");
    expect(html).toContain("Recent task records");
    expect(html).toContain("Trust registry entries");
    expect(html).toContain("live");
    expect(html).toContain("12");
  });

  it("escapes payload strings before they reach the DOM", () => {
    const html = analytics.adminMarkup({ mode: '<script>alert("x")</script>', recent_tasks: [], trust: [] });
    expect(html).not.toContain("<script>");
    expect(html).toContain("&lt;script&gt;");
  });
});

describe("serviceMarkup", () => {
  it("renders parsed Prometheus counters", () => {
    const html = analytics.serviceMarkup({
      requests: 42,
      errors: 2,
      tools: 17,
      statuses: [
        { status: "200", count: 40 },
        { status: "500", count: 2 },
      ],
    });
    expect(html).toContain("HTTP requests served");
    expect(html).toContain("Responses with status 200");
    expect(html).toContain("42");
  });

  it("shows an empty state when the endpoint reported nothing", () => {
    const html = analytics.serviceMarkup({ requests: 0, errors: 0, tools: 0, statuses: [] });
    expect(html).toContain("No service counters yet");
  });
});

describe("signInState", () => {
  it("offers the existing auth modal instead of a dead control", () => {
    const html = analytics.signInState("Sign-in required.");
    expect(html).toContain('data-open-modal="auth-modal"');
    expect(html).toContain("Sign-in required.");
  });
});

describe("CSP safety", () => {
  it("never emits inline style attributes (style-src 'self' blocks them)", () => {
    const samples = [
      analytics.trendMarkup(byDay, 14),
      analytics.outcomesMarkup({ totals }),
      analytics.lineChartSvg(byDay),
      analytics.donutSvg(analytics.outcomeSegments(totals), 10),
      analytics.adminMarkup({ mode: "live", recent_tasks: [], trust: [] }),
      analytics.serviceMarkup({ requests: 3, errors: 0, tools: 1, statuses: [] }),
      analytics.errorState("Analytics unavailable", "x", "trend"),
      analytics.signInState("Sign in."),
    ];
    for (const html of samples) {
      expect(html).not.toContain('style="');
    }
    // colours come from classes the stylesheet defines
    const donut = analytics.donutSvg(analytics.outcomeSegments(totals), 10);
    expect(donut).toContain("abz-arc-completed");
    expect(donut).toContain("abz-arc-failed");
  });
});
