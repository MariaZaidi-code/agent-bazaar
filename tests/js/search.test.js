import { afterEach, describe, expect, it } from "vitest";

import search from "../../app/web/static/views/search.js";

const match = (needle) => (...values) => values.join(" ").toLowerCase().includes(needle);

describe("palette resource sources", () => {
  it("reads only the existing read-only endpoints", () => {
    expect(search.SOURCES.map((source) => source.path)).toEqual([
      "/api/marketplace/agents",
      "/api/workflows/graph",
      "/api/documents",
    ]);
  });

  it("gates the session-only graph route behind an auth check", () => {
    const byKey = Object.fromEntries(search.SOURCES.map((source) => [source.key, source]));
    expect(byKey.workflows.requiresAuth).toBe(true);
    expect(byKey.agents.requiresAuth).toBeUndefined();
    expect(byKey.documents.requiresAuth).toBeUndefined();
  });

  it("labels every group, destination and payload picker", () => {
    for (const source of search.SOURCES) {
      expect(source.group).toBeTruthy();
      expect(source.icon).toBeTruthy();
      expect(source.href.startsWith("/")).toBe(true);
      expect(source.limit).toBeGreaterThan(0);
      expect(typeof source.pick).toBe("function");
      expect(typeof source.fields).toBe("function");
      expect(typeof source.title).toBe("function");
      expect(typeof source.subtitle).toBe("function");
    }
    expect(search.SOURCES.map((source) => source.key)).toEqual(["agents", "workflows", "documents"]);
  });

  it("ignores payloads that do not carry the expected list", () => {
    for (const source of search.SOURCES) {
      expect(source.pick(null)).toEqual([]);
      expect(source.pick({})).toEqual([]);
      expect(source.pick({ [source.key]: "not-a-list" })).toEqual([]);
    }
  });
});

describe("resourceItems", () => {
  const agents = search.SOURCES[0];
  const rows = [
    { agent_id: "a1", name: "Local Weather Guide", summary: "Forecast for a place", category: "research" },
    { agent_id: "a2", name: "News Reader", summary: "Summarise headlines", category: "research" },
  ];

  it("matches on name, summary and category and keeps the group label", () => {
    const items = search.resourceItems(agents, rows, match("weather"));
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ group: "Agents", title: "Local Weather Guide", icon: "agent" });
    expect(items[0].subtitle).toContain("research");
    expect(typeof items[0].run).toBe("function");
  });

  it("caps each group and drops rows without a title", () => {
    const many = Array.from({ length: 9 }, (_, index) => ({ agent_id: `a${index}`, name: `Agent ${index}` }));
    expect(search.resourceItems(agents, many, match("agent"))).toHaveLength(agents.limit);
    expect(search.resourceItems(agents, [{ agent_id: "" }, ...rows], match("guide"))).toHaveLength(1);
    expect(search.resourceItems(agents, rows, match("nothing-matches"))).toEqual([]);
  });

  it("never invents a title for rows that only carry ids", () => {
    const workflows = search.SOURCES[1];
    const items = search.resourceItems(workflows, [{ workflow_id: "w1", name: "" }], match("w1"));
    expect(items).toEqual([]);
  });
});

describe("extras hook", () => {
  afterEach(() => search.reset());

  it("returns nothing for an empty query but starts the one-time fetch", () => {
    search.reset();
    expect(search.extras("", match("anything"))).toEqual([]);
    expect(search.status()).not.toBe("cold");
  });

  it("returns nothing when app.js passes no matcher", () => {
    search.reset();
    expect(search.extras("weather", null)).toEqual([]);
  });

  it("surfaces loaded workflow rows through the hook", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async (path) => ({
      ok: true,
      json: async () =>
        path === "/api/auth/me"
          ? { authenticated: true }
          : path === "/api/workflows/graph"
            ? { workflows: [{ workflow_id: "w1", name: "Daily brief", graph: { nodes: [{ id: "s1" }] } }] }
            : path === "/api/marketplace/agents"
              ? { agents: [] }
              : { documents: [] },
    });
    try {
      search.reset();
      search.warm();
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(search.status()).toBe("done");
      const items = search.extras("brief", match("brief"));
      expect(items).toHaveLength(1);
      expect(items[0]).toMatchObject({ group: "Workflows", title: "Daily brief" });
      expect(search.extras("unrelated", match("unrelated"))).toEqual([]);
    } finally {
      globalThis.fetch = original;
    }
  });

  it("stays empty and quiet when every endpoint fails", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async () => {
      throw new Error("offline");
    };
    try {
      search.reset();
      search.warm();
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(search.status()).toBe("done");
      expect(search.extras("weather", match("weather"))).toEqual([]);
    } finally {
      globalThis.fetch = original;
    }
  });
});
