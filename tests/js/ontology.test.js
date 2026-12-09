import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import ontology from "../../app/web/static/views/ontology.js";

globalThis.ABUtils = utils;

const concepts = [
  { concept: "Entity", parents: [], description: "Root of everything" },
  { concept: "Agent", parents: ["Entity"], description: "An acting party", fields: ["role"] },
  { concept: "Task", parents: ["Entity"], description: "Unit of work" },
  { concept: "SubTask", parents: ["Task"], description: "Part of a task" },
  { concept: "Orphan", parents: ["Missing"], description: "points nowhere" },
];

describe("conceptDepths", () => {
  it("assigns inheritance levels from the roots", () => {
    const depth = ontology.conceptDepths(concepts);
    expect(depth.Entity).toBe(0);
    expect(depth.Agent).toBe(1);
    expect(depth.Task).toBe(1);
    expect(depth.SubTask).toBe(2);
  });

  it("is safe with unknown parents and cyclic graphs", () => {
    const depth = ontology.conceptDepths([
      { concept: "A", parents: ["B"] },
      { concept: "B", parents: ["A"] },
      { concept: "C", parents: ["Nope"] },
    ]);
    expect(Number.isFinite(depth.A)).toBe(true);
    expect(Number.isFinite(depth.B)).toBe(true);
    expect(depth.C).toBe(0);
  });
});

describe("graphLayout", () => {
  it("lays out every concept and every known parent edge", () => {
    const layout = ontology.graphLayout(concepts);
    expect(layout.nodes).toHaveLength(5);
    expect(layout.edges).toHaveLength(3); // Agent→Entity, Task→Entity, SubTask→Task
    expect(layout.width).toBeGreaterThan(0);
    expect(layout.height).toBeGreaterThan(0);
  });

  it("points edges upward from child to parent", () => {
    const layout = ontology.graphLayout(concepts);
    const edge = layout.edges.find((item) => item.child === "SubTask");
    expect(edge.parent).toBe("Task");
    expect(edge.from.y).toBeGreaterThan(edge.to.y); // child below parent
  });

  it("handles empty and malformed payloads without throwing", () => {
    expect(ontology.graphLayout([])).toMatchObject({ nodes: [], edges: [] });
    expect(ontology.graphLayout(null)).toMatchObject({ nodes: [] });
    const layout = ontology.graphLayout([null, "junk", { parents: "x" }, { concept: "Solo" }]);
    expect(layout.nodes).toHaveLength(1);
    expect(layout.nodes[0].name).toBe("Solo");
  });
});

describe("filterConcepts", () => {
  it("matches name, description and fields case-insensitively", () => {
    expect(ontology.filterConcepts(concepts, "agent", "").map((c) => c.concept)).toEqual(["Agent"]);
    expect(ontology.filterConcepts(concepts, "WORK", "").map((c) => c.concept)).toEqual(["Task"]);
    expect(ontology.filterConcepts(concepts, "role", "").map((c) => c.concept)).toEqual(["Agent"]);
    expect(ontology.filterConcepts(concepts, "", "")).toHaveLength(5);
    expect(ontology.filterConcepts(concepts, "zzz-nothing", "")).toEqual([]);
  });

  it("filters by graph position (roots / leaves)", () => {
    const roots = ontology.filterConcepts(concepts, "", "roots").map((c) => c.concept);
    expect(roots).toContain("Entity");
    expect(roots).toContain("Orphan"); // unknown parent behaves as root
    expect(roots).not.toContain("Agent");
    const leaves = ontology.filterConcepts(concepts, "", "leaves").map((c) => c.concept);
    expect(leaves).toContain("SubTask");
    expect(leaves).toContain("Orphan");
    expect(leaves).not.toContain("Task"); // Task has a child
  });
});

describe("relationshipRows", () => {
  it("lists parent links with the capabilities that reference the child", () => {
    const rows = ontology.relationshipRows(concepts, {
      "cap-a": { inputs: ["Agent"], outputs: ["Task"] },
      "cap-b": { inputs: ["Nothing"], outputs: [] },
    });
    const agentRow = rows.find((row) => row.child === "Agent");
    expect(agentRow.parent).toBe("Entity");
    expect(agentRow.referencedBy).toEqual(["cap-a"]);
    const orphanRow = rows.find((row) => row.child === "Orphan");
    expect(orphanRow.referencedBy).toEqual([]); // unknown parent kept, honest empty provenance
  });

  it("tolerates malformed capabilities shapes", () => {
    const rows = ontology.relationshipRows(concepts, null);
    expect(rows.length).toBe(4); // all declared parent links, incl. unknown targets
    expect(rows.every((row) => Array.isArray(row.referencedBy))).toBe(true);
    expect(ontology.relationshipRows("junk", [])).toEqual([]);
  });
});

describe("renderers escape user-controlled values", () => {
  const evil = [
    { concept: '<img src=x onerror="alert(1)">', parents: [], description: "<script>alert('x')</script>" },
  ];

  it("graphHtml escapes concept names", () => {
    const html = ontology.graphHtml(ontology.graphLayout(evil), null);
    expect(html).not.toContain("<img src=x");
    expect(html).not.toContain("<script>alert");
    expect(html).toContain("&lt;");
  });

  it("list, detail, relations and versions escape values", () => {
    const list = ontology.conceptsListHtml(evil, null);
    expect(list).not.toContain("<img src=x");
    const detail = ontology.detailHtml(evil, { "<b>cap</b>": { inputs: ["<img>"] } }, evil[0].concept);
    expect(detail).not.toContain("<img src=x");
    expect(detail).toContain("&lt;");
    expect(detail).not.toContain("<script>alert");
    const rel = ontology.relationsHtml([{ child: "<script>x</script>", parent: "Entity", referencedBy: ["<b>"] }]);
    expect(rel).not.toContain("<script>x");
    const versions = ontology.versionsHtml([
      { version_id: "<script>v</script>", created_at: "2026-01-01T00:00:00", description: "<i>desc</i>" },
    ]);
    expect(versions).not.toContain("<script>v");
    expect(versions).not.toContain("<i>desc</i>");
  });

  it("renders empty and malformed inputs safely", () => {
    expect(ontology.graphHtml({ nodes: [], edges: [] })).toContain("No concepts");
    expect(ontology.conceptsListHtml([], null)).toContain("No concepts match");
    expect(ontology.relationsHtml([])).toContain("No parent relationships");
    expect(ontology.versionsHtml([])).toContain("No published ontology versions");
    expect(ontology.impactHtml({})).toContain("No registered tools");
    expect(ontology.overviewHtml({})).toContain("validation violations");
  });
});
