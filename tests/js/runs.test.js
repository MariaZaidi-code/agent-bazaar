import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import runs from "../../app/web/static/views/runs.js";

globalThis.ABUtils = utils;

describe("overviewStats", () => {
  it("computes counts, average duration and agent set from real rows", () => {
    const stats = runs.overviewStats(
      [
        { status: "completed", duration_ms: 100, capabilities: ["a"], tools: [] },
        { status: "completed", duration_ms: 300, capabilities: ["b"], tools: ["t1"] },
        { status: "failed", duration_ms: 0, capabilities: [], tools: [] },
      ],
      42
    );
    expect(stats.shown).toBe(3);
    expect(stats.total).toBe(42);
    expect(stats.counts.completed).toBe(2);
    expect(stats.counts.failed).toBe(1);
    expect(stats.avgMs).toBe(200);
    expect(stats.timed).toBe(2);
    expect(stats.agents).toEqual(["a", "b", "t1"]);
  });

  it("is safe with empty or malformed input", () => {
    expect(runs.overviewStats(null, undefined)).toMatchObject({ shown: 0, total: 0, avgMs: 0 });
    expect(runs.overviewStats("junk", "junk").shown).toBe(0);
    expect(runs.overviewStats([null, { status: "completed" }], 1).counts.completed).toBe(1);
  });
});

describe("mergeTimeline", () => {
  it("merges trace events and messages sorted by time with real deltas", () => {
    const items = runs.mergeTimeline(
      [
        { timestamp: "2026-01-01T00:00:00Z", event_type: "task.started", actor: "client", summary: "start" },
        { timestamp: "2026-01-01T00:00:02Z", event_type: "tool.called", actor: "planner", summary: "call" },
      ],
      [
        { timestamp: "2026-01-01T00:00:01Z", kind: "TaskRequest", sender: "client", recipient: "planner", correlation_id: "corr-1", payload: { task: "x" } },
      ]
    );
    expect(items).toHaveLength(3);
    expect(items.map((item) => item.source)).toEqual(["trace", "message", "trace"]);
    expect(items[0].delta).toBeNull();
    expect(items[1].delta).toBe(1000);
    expect(items[2].delta).toBe(1000);
    expect(items[1].correlationId).toBe("corr-1");
  });

  it("tolerates non-arrays, malformed entries and unparseable times", () => {
    expect(runs.mergeTimeline(null, undefined)).toEqual([]);
    const items = runs.mergeTimeline([null, "junk", { event_type: 5 }], [{}, { timestamp: "not-a-date" }]);
    expect(items.length).toBe(3);
    expect(items.every((item) => item.delta === null || item.delta >= 0)).toBe(true);
  });
});

describe("failureDetails", () => {
  it("collects non-completed plan steps and the stored error", () => {
    const failures = runs.failureDetails({
      status: "failed",
      error: "planner failed",
      plan: {
        steps: [
          { tool_name: "Weather", status: "completed" },
          { tool_name: "Currency", status: "failed", error: "timeout" },
          { capability: "SQL", status: "pending" },
        ],
      },
    });
    expect(failures.error).toBe("planner failed");
    expect(failures.steps).toEqual([
      { step: "Currency", status: "failed", error: "timeout" },
      { step: "SQL", status: "pending", error: "" },
    ]);
  });

  it("returns empty details for completed runs without errors", () => {
    expect(runs.failureDetails(null)).toEqual({ steps: [], error: "" });
    expect(runs.failureDetails({ status: "completed", plan: { steps: [] } })).toEqual({ steps: [], error: "" });
  });
});

describe("statusClass", () => {
  it("sanitizes unknown statuses to a safe class", () => {
    expect(runs.statusClass("completed")).toBe("completed");
    expect(runs.statusClass("failed")).toBe("failed");
    expect(runs.statusClass('x" onmouseover="alert(1)')).toBe("unknown");
    expect(runs.statusClass(undefined)).toBe("unknown");
  });
});
