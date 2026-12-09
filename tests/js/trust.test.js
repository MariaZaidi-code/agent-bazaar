import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import trust from "../../app/web/static/views/trust.js";

globalThis.ABUtils = utils;

const registry = [
  {
    provider_id: "prov-a",
    score: 0.8,
    successes: 6,
    failures: 2,
    evidence: 8,
    probes: 1,
    calls: 7,
    schema_pass: 5,
    ratings_sum: 4,
    ratings_count: 2,
    contradictions: 0,
    demoted: false,
    updated_at: "2026-12-01T10:00:00+00:00",
  },
  {
    provider_id: "prov-b",
    score: 0.2,
    successes: 1,
    failures: 9,
    evidence: 10,
    probes: 2,
    calls: 8,
    schema_pass: 1,
    ratings_sum: 1,
    ratings_count: 1,
    contradictions: 3,
    demoted: true,
    updated_at: "2026-11-01T10:00:00+00:00",
  },
  {
    provider_id: "prov-c",
    score: 0.5,
    successes: 0,
    failures: 0,
    evidence: 0,
    probes: 0,
    calls: 0,
    schema_pass: 0,
    ratings_sum: 0,
    ratings_count: 0,
    contradictions: 0,
    demoted: false,
    updated_at: null,
  },
];

describe("registryRows", () => {
  it("accepts the monitoring payload or a bare array, sorted by score desc", () => {
    expect(trust.registryRows({ trust: registry }).map((row) => row.provider_id)).toEqual([
      "prov-a",
      "prov-c",
      "prov-b",
    ]);
    expect(trust.registryRows(registry)).toHaveLength(3);
  });

  it("normalizes types and drops junk entries", () => {
    const rows = trust.registryRows({ trust: [null, "junk", { score: 1 }, ...registry] });
    expect(rows).toHaveLength(3);
    expect(rows.every((row) => typeof row.provider_id === "string")).toBe(true);
    expect(rows.every((row) => typeof row.demoted === "boolean")).toBe(true);
    expect(rows.every((row) => Number.isFinite(row.evidence))).toBe(true);
    expect(trust.registryRows(null)).toEqual([]);
    expect(trust.registryRows("junk")).toEqual([]);
  });
});

describe("statusOf", () => {
  it("distinguishes demoted, unevidenced and active states", () => {
    expect(trust.statusOf(registry[0])).toMatchObject({ key: "active", label: "Active" });
    expect(trust.statusOf(registry[1])).toMatchObject({ key: "demoted", label: "Demoted" });
    expect(trust.statusOf(registry[2])).toMatchObject({ key: "unevidenced", label: "No evidence yet" });
    expect(trust.statusOf(null).key).toBe("unevidenced");
  });
});

describe("evidenceLine", () => {
  it("summarizes the real evidence counts", () => {
    const line = trust.evidenceLine(registry[0]);
    expect(line).toContain("6.00 success / 2.00 failure weight");
    expect(line).toContain("8.00 evidence");
    expect(line).toContain("1 probe(s)");
    expect(line).toContain("7 call(s)");
    expect(trust.evidenceLine(null)).toContain("0.00 evidence");
  });
});

describe("scoreWhy", () => {
  it("explains an evidenced score from its real components", () => {
    const why = trust.scoreWhy(registry[0]);
    expect(why).toContain("Recomputed from 6.00 success / 2.00 failure weight (8.00 evidence)");
    expect(why).toContain("Last signal at 2026-12-01 10:00:00");
    expect(why).toContain("decay");
    expect(why).not.toContain("Demoted");
  });

  it("explains demotion, contradictions and time decay", () => {
    const why = trust.scoreWhy(registry[1]);
    expect(why).toContain("3 contradiction(s)");
    expect(why).toContain("Demoted");
    expect(why).toContain("2026-11-01 10:00:00");
  });

  it("never presents an unevidenced score as an observation", () => {
    expect(trust.scoreWhy(registry[2])).toContain("Default prior");
    expect(trust.scoreWhy(null)).toContain("Default prior");
  });
});

describe("historyWhy", () => {
  it("builds the why from signal, outcome, weight, source and reason", () => {
    const why = trust.historyWhy({
      signal: "call",
      success: true,
      weight: 1,
      source: "execution",
      reason: "service call for sub_1 (open-meteo-forecast)",
    });
    expect(why).toBe("call · success · weight 1.00 · via execution · service call for sub_1 (open-meteo-forecast)");
  });

  it("omits the reason when the backend stored none", () => {
    const why = trust.historyWhy({ signal: "probe", success: false, weight: 0.5, source: "auditor" });
    expect(why).toBe("probe · failure · weight 0.50 · via auditor");
    expect(trust.historyWhy(null)).toContain("unknown source");
  });
});

describe("alertRows", () => {
  it("normalizes drift alerts and sorts newest first", () => {
    const rows = trust.alertRows({
      drift_alerts: [
        { alert_id: "a1", tool_id: "t1", provider_id: "p1", severity: "low", reasons: ["r1"], detected_at: "2026-01-01T00:00:00" },
        { alert_id: "a2", tool_id: "t2", provider_id: "p2", severity: "high", reasons: ["r2", ""], detected_at: "2026-02-01T00:00:00" },
        null,
        "junk",
      ],
    });
    expect(rows.map((row) => row.alert_id)).toEqual(["a2", "a1"]);
    expect(rows[0].reasons).toEqual(["r2"]);
    expect(rows[0].severity).toBe("high");
    expect(trust.alertRows(null)).toEqual([]);
    expect(trust.alertRows([])).toEqual([]);
  });
});

describe("severityClass", () => {
  it("maps severities to safe status classes", () => {
    expect(trust.severityClass("high")).toBe("run-status--failed");
    expect(trust.severityClass("medium")).toBe("run-status--partial");
    expect(trust.severityClass("low")).toBe("run-status--completed");
    expect(trust.severityClass('x" onload="alert(1)')).toBe("run-status--partial");
  });
});

describe("registryTableHtml", () => {
  it("renders an honest empty state", () => {
    expect(trust.registryTableHtml([])).toContain("No providers in the trust registry");
  });

  it("shows every score next to its evidence and links the row", () => {
    const html = trust.registryTableHtml(trust.registryRows(registry));
    expect(html).toContain('data-trust-provider="prov-a"');
    expect(html).toContain("0.800");
    expect(html).toContain("6.00 / 2.00 weight");
    expect(html).toContain('<th scope="col">Evidence</th>');
    expect(html).toContain('data-label="Evidence"><strong class="trust-score">8.00</strong>');
    expect(html).toContain("1 probes · 7 calls");
    expect(html).toContain("Demoted");
    expect(html).toContain("No evidence yet");
    expect(html).toContain("evidence behind it");
  });

  it("escapes provider ids", () => {
    const html = trust.registryTableHtml([
      { provider_id: '<script>alert(1)</script>', score: 0.5, successes: 0, failures: 0, evidence: 0, probes: 0, calls: 0, schema_pass: 0, ratings_count: 0, contradictions: 0, demoted: false },
    ]);
    expect(html).not.toContain("<script>alert");
    expect(html).toContain("&lt;script&gt;");
  });
});

describe("detailHtml", () => {
  it("explains the score, shows evidence cells, replay and per-signal reasons", () => {
    const html = trust.detailHtml(
      registry[1],
      [
        {
          signal: "call",
          success: false,
          weight: 1,
          score: 0.31,
          reason: "service call for sub_2 (currency)",
          source: "execution",
          created_at: "2026-11-01T10:00:00+00:00",
        },
      ],
      { replayed_score: 0.2, replayed_successes: 1, replayed_failures: 9, current_score: 0.2, matches: false, updates: 10 }
    );
    expect(html).toContain("Why this score:");
    expect(html).toContain("Demoted");
    expect(html).toContain("Contradictions");
    expect(html).toContain("Ledger replay does not match the live score.");
    expect(html).toContain("service call for sub_2 (currency)");
    expect(html).toContain('data-open-trust-history="prov-b"');
  });

  it("renders honest states for missing history or replay", () => {
    const html = trust.detailHtml({ provider_id: "prov-c", evidence: 0, score: 0.5 }, [], {});
    expect(html).toContain("No trust signals yet");
    expect(html).toContain("Default prior");
    expect(html).not.toContain("replay-line");
    expect(trust.detailHtml(null, null, null)).toContain("provider");
  });

  it("escapes every user-controlled value", () => {
    const html = trust.detailHtml(
      { provider_id: "<img src=x onerror=alert(1)>", evidence: 1, score: 0.6, updated_at: "x" },
      [{ signal: "<script>alert(2)</script>", success: true, weight: 1, reason: "<b>bad</b>", source: "s", created_at: "y" }],
      {}
    );
    expect(html).not.toContain("<img src=x");
    expect(html).not.toContain("<script>alert");
    expect(html).not.toContain("<b>bad</b>");
    expect(html).toContain("&lt;");
  });
});

describe("alertsHtml", () => {
  it("renders an honest empty state", () => {
    expect(trust.alertsHtml([])).toContain("No audit findings recorded");
  });

  it("renders severity, reasons and correlation for real findings", () => {
    const html = trust.alertsHtml([
      {
        alert_id: "drift_1",
        tool_id: "open-meteo-forecast",
        provider_id: "open-meteo",
        severity: "high",
        reasons: ["response no longer matches the mapped schema"],
        detected_at: "2026-12-01T10:00:00",
        correlation_id: "corr-9",
      },
    ]);
    expect(html).toContain("run-status--failed");
    expect(html).toContain("open-meteo-forecast");
    expect(html).toContain("response no longer matches the mapped schema");
    expect(html).toContain("corr-9");
  });

  it("escapes alert fields and reasons", () => {
    const html = trust.alertsHtml([
      { alert_id: "<script>x</script>", tool_id: "<img src=x>", provider_id: "p", severity: "high", reasons: ["<b>no</b>"], detected_at: "2026-01-01T00:00:00" },
    ]);
    expect(html).not.toContain("<script>x");
    expect(html).not.toContain("<img src=x>");
    expect(html).not.toContain("<b>no</b>");
  });
});
