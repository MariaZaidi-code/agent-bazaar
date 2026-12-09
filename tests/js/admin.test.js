import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import adminView from "../../app/web/static/views/admin.js";

globalThis.ABUtils = utils;

describe("isAdmin", () => {
  const active = { workspace_id: "ws_1" };

  it("accepts only the active workspace's administrator", () => {
    expect(
      adminView.isAdmin({
        authenticated: true,
        workspace: active,
        workspaces: [{ workspace_id: "ws_1", role: "admin" }],
      })
    ).toBe(true);
    expect(
      adminView.isAdmin({
        authenticated: true,
        workspace: active,
        workspaces: [{ workspace_id: "ws_1", role: "Admin" }],
      })
    ).toBe(true);
  });

  it("rejects guests, viewers and accounts without a matching membership", () => {
    expect(adminView.isAdmin(null)).toBe(false);
    expect(adminView.isAdmin(undefined)).toBe(false);
    expect(adminView.isAdmin({ authenticated: false, workspace: active, workspaces: [] })).toBe(false);
    expect(
      adminView.isAdmin({
        authenticated: true,
        workspace: active,
        workspaces: [{ workspace_id: "ws_1", role: "viewer" }],
      })
    ).toBe(false);
    expect(adminView.isAdmin({ authenticated: true, workspace: active, workspaces: [] })).toBe(false);
    expect(
      adminView.isAdmin({
        authenticated: true,
        workspace: active,
        workspaces: [{ workspace_id: "ws_other", role: "admin" }],
      })
    ).toBe(false);
    expect(adminView.isAdmin({ authenticated: true })).toBe(false);
  });
});

describe("uptimeLabel", () => {
  it("formats real uptimes", () => {
    expect(adminView.uptimeLabel(0)).toBe("0s");
    expect(adminView.uptimeLabel(5.7)).toBe("5s");
    expect(adminView.uptimeLabel(65)).toBe("1m 5s");
    expect(adminView.uptimeLabel(3599)).toBe("59m 59s");
    expect(adminView.uptimeLabel(3720)).toBe("1h 2m");
  });

  it("renders an em dash for missing or invalid values", () => {
    expect(adminView.uptimeLabel(undefined)).toBe("—");
    expect(adminView.uptimeLabel("abc")).toBe("—");
    expect(adminView.uptimeLabel(-3)).toBe("—");
    expect(adminView.uptimeLabel(null)).toBe("—");
  });
});

describe("statsCards", () => {
  const stats = {
    version: "1.2.3",
    uptime_seconds: 65,
    mode: "offline",
    requests: { requests: 42, errors: 2 },
    jobs: [{}, {}],
    webhooks: [{}],
    knowledge_available: true,
    rate_limit: { enabled: true, requests: 120, window_seconds: 60 },
  };

  it("renders only real fields without undefined or NaN", () => {
    const html = adminView.statsCards(stats);
    expect(html).toContain("1.2.3");
    expect(html).toContain("Offline");
    expect(html).toContain("1m 5s");
    expect(html).toContain("42");
    expect(html).toContain("2 errors recorded");
    expect(html).toContain("120 / 60s");
    expect(html).toContain("Available");
    expect(html).not.toContain("undefined");
    expect(html).not.toContain("NaN");
  });

  it("handles missing pieces honestly", () => {
    const html = adminView.statsCards(undefined);
    expect(html).toContain("—");
    expect(html).toContain("Off");
    expect(html).toContain("Not loaded");
    expect(html).not.toContain("undefined");
    expect(html).not.toContain("NaN");
    const off = adminView.statsCards({ rate_limit: { enabled: false } });
    expect(off).toContain(">Off<");
  });
});

describe("analyticsCards", () => {
  it("renders catalog counts and escaped recent tasks", () => {
    const html = adminView.analyticsCards({
      provider_count: 3,
      tool_count: 10,
      concept_count: 5,
      webhook_count: 1,
      job_count: 2,
      mode: "offline",
      recent_tasks: [
        { task_id: "task_1", task: "Summarise <img src=x onerror=alert(1)>", status: "completed" },
      ],
    });
    expect(html).toContain("Recent tasks");
    expect(html).toContain("/dashboard?task=task_1");
    expect(html).toContain("completed");
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;img src=x");
    expect(html).not.toContain("undefined");
    expect(html).not.toContain("NaN");
  });

  it("says so when there are no recent tasks", () => {
    const html = adminView.analyticsCards({ recent_tasks: [] });
    expect(html).toContain("No recent tasks recorded.");
    expect(adminView.analyticsCards(undefined)).toContain("No recent tasks recorded.");
  });
});

describe("taskRow", () => {
  it("truncates long titles and links only when a real id exists", () => {
    const long = "x".repeat(300);
    const linked = adminView.taskRow({ task_id: "task_9", task: long, status: "failed" });
    expect(linked).toContain("…");
    expect(linked).toContain("/dashboard?task=task_9");
    const bare = adminView.taskRow({ task: "short", status: "partial" });
    expect(bare).not.toContain("href=");
    expect(bare).toContain("partial");
    expect(adminView.taskRow(undefined)).toContain("Untitled task");
  });
});

describe("exportSummary", () => {
  it("counts exactly what the payload contains and links the endpoint", () => {
    const html = adminView.exportSummary({
      exported_at: "2026-12-06T10:00:00+00:00",
      mode: "offline",
      tasks: [{}, {}, {}],
      providers: [{}],
      tools: [{}, {}],
      trust: [],
      scheduled_runs: [],
      webhooks: [{}, {}],
    });
    expect(html).toContain("3 tasks · 1 providers · 2 tools · 0 trust records · 0 schedules · 2 webhooks");
    expect(html).toContain('href="/api/admin/export"');
    expect(html).toContain("2026-12-06T10:00:00+00:00");
    expect(html).toContain("Offline");
    expect(html).not.toContain("undefined");
    expect(html).not.toContain("NaN");
  });

  it("survives an empty payload", () => {
    const html = adminView.exportSummary(undefined);
    expect(html).toContain("0 tasks");
    expect(html).toContain('href="/api/admin/export"');
    expect(html).not.toContain("undefined");
    expect(html).not.toContain("NaN");
  });
});
