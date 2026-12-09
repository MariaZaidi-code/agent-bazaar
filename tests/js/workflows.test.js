import { beforeAll, describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import workflows from "../../app/web/static/views/workflows.js";

beforeAll(() => {
  globalThis.ABUtils = utils;
});

const nameOf = (id) => ({ a: "Alpha", b: "Beta", c: "Gamma" }[id] || "Unavailable agent");

describe("workflowDag", () => {
  it("renders empty and non-array graphs safely", () => {
    expect(workflows.workflowDag([], nameOf)).toContain("No steps");
    expect(workflows.workflowDag(null, nameOf)).toContain("No steps");
    expect(workflows.workflowDag(undefined, nameOf)).toContain("No steps");
    expect(workflows.workflowDag("junk", nameOf)).toContain("No steps");
    expect(workflows.workflowDag({}, nameOf)).toContain("No steps");
  });

  it("renders dependency edges with left-to-right direction markers", () => {
    const html = workflows.workflowDag(
      [
        { id: "a", installation_id: "a", depends_on: [] },
        { id: "b", installation_id: "b", depends_on: ["a"] },
      ],
      nameOf
    );
    expect(html).toContain("<svg");
    expect(html).toContain("wf-edge");
    expect(html).toContain("marker-end");
    expect(html.match(/wf-node/g).length).toBe(2);
    expect(html.match(/wf-edge/g).length).toBe(1);
  });

  it("places disconnected nodes", () => {
    const html = workflows.workflowDag(
      [
        { id: "a", installation_id: "a", depends_on: [] },
        { id: "b", installation_id: "b", depends_on: [] },
        { id: "c", installation_id: "c", depends_on: ["a"] },
      ],
      nameOf
    );
    expect(html.match(/wf-node/g).length).toBe(3);
    expect(html).toContain("starts the workflow");
  });

  it("renders a readable ordered-list fallback", () => {
    const html = workflows.workflowDag([{ id: "a", installation_id: "a", depends_on: [] }], nameOf);
    expect(html).toContain("<ol");
    expect(html).toContain("wf-list");
    expect(html).toContain("starts the workflow");
  });

  it("is keyboard and screen-reader accessible", () => {
    const html = workflows.workflowDag([{ id: "a", installation_id: "a", depends_on: [] }], nameOf);
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('aria-label');
    expect(html).toContain('role="img"');
    expect(html).toContain('role="listitem"');
  });

  it("escapes untrusted node ids and names", () => {
    const html = workflows.workflowDag(
      [{ id: '<img src=x onerror="alert(1)">', installation_id: "a", depends_on: [] }],
      () => '<script>alert("xss")</script>'
    );
    expect(html).not.toContain("<script>alert");
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;");
  });

  it("handles malformed node data without throwing", () => {
    const html = workflows.workflowDag(
      [
        { id: "a", installation_id: "a", depends_on: [] },
        null,
        { installation_id: "b" },
        { id: "c", installation_id: "c", depends_on: 5 },
        { id: "d", installation_id: "d", depends_on: ["missing"] },
      ],
      nameOf
    );
    expect(html).toContain("wf-node");
    expect(html).toContain("could not be displayed");
  });

  it("renders cyclic graphs without hanging", () => {
    const html = workflows.workflowDag(
      [
        { id: "a", installation_id: "a", depends_on: ["b"] },
        { id: "b", installation_id: "b", depends_on: ["a"] },
      ],
      nameOf
    );
    expect(html.match(/wf-node/g).length).toBe(2);
  });
});
