import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import documents from "../../app/web/static/views/documents.js";

globalThis.ABUtils = utils;

describe("validateUploadFile", () => {
  it("accepts the documented types within the stated 10 MB limit", () => {
    expect(documents.validateUploadFile({ name: "notes.txt", size: 100 }).ok).toBe(true);
    expect(documents.validateUploadFile({ name: "report.PDF", size: 5_000 }).ok).toBe(true);
    expect(documents.validateUploadFile({ name: "policy doc.docx", size: 1 }).ok).toBe(true);
    expect(documents.validateUploadFile({ name: "rows.csv", size: 42 }).ok).toBe(true);
    // the limit itself is inclusive, mirroring the server's >10 MB rejection
    expect(documents.validateUploadFile({ name: "limit.md", size: 10 * 1024 * 1024 }).ok).toBe(true);
  });

  it("rejects unsupported extensions, empty files and oversized files", () => {
    const exe = documents.validateUploadFile({ name: "payload.exe", size: 100 });
    expect(exe.ok).toBe(false);
    expect(exe.message).toContain("TXT, Markdown, CSV, PDF or DOCX");
    expect(documents.validateUploadFile({ name: "big.txt", size: 10 * 1024 * 1024 + 1 }).ok).toBe(false);
    expect(documents.validateUploadFile({ name: "empty.txt", size: 0 }).ok).toBe(false);
    expect(documents.validateUploadFile({ name: "noextension", size: 5 }).ok).toBe(false);
    expect(documents.validateUploadFile({ name: ".hidden", size: 5 }).ok).toBe(false);
    expect(documents.validateUploadFile({ name: "", size: 5 }).ok).toBe(false);
    expect(documents.validateUploadFile(null).ok).toBe(false);
    expect(documents.validateUploadFile(undefined).ok).toBe(false);
  });

  it("returns an actionable message for every rejection", () => {
    for (const file of [
      { name: "payload.exe", size: 100 },
      { name: "big.txt", size: 10 * 1024 * 1024 + 1 },
      { name: "empty.txt", size: 0 },
      null,
    ]) {
      const result = documents.validateUploadFile(file);
      expect(result.ok).toBe(false);
      expect(result.message.length).toBeGreaterThan(0);
    }
  });
});

describe("nameMatches", () => {
  const docs = [
    { name: "Vendor List.csv", tags: ["supply"] },
    { name: "Notes.md", tags: ["Personal"] },
    { name: "Plain.txt", tags: [] },
  ];

  it("filters by name or tag, case-insensitively", () => {
    expect(documents.nameMatches(docs, "vendor").map((item) => item.name)).toEqual(["Vendor List.csv"]);
    expect(documents.nameMatches(docs, "personal").map((item) => item.name)).toEqual(["Notes.md"]);
    expect(documents.nameMatches(docs, "plain").map((item) => item.name)).toEqual(["Plain.txt"]);
  });

  it("returns everything for an empty query and nothing for a miss", () => {
    expect(documents.nameMatches(docs, "")).toHaveLength(3);
    expect(documents.nameMatches(docs, "   ")).toHaveLength(3);
    expect(documents.nameMatches(docs, "nonexistent-term")).toHaveLength(0);
    expect(documents.nameMatches(undefined, "x")).toEqual([]);
    expect(documents.nameMatches(null, "")).toEqual([]);
  });

  it("skips malformed entries instead of throwing", () => {
    expect(documents.nameMatches([null, "string", { name: "ok.txt" }], "ok").map((item) => item.name)).toEqual([
      "ok.txt",
    ]);
  });
});

describe("sectionLabel", () => {
  it("escapes the label text and wraps it in the section class", () => {
    expect(documents.sectionLabel('<img src=x onerror=alert(1)>')).toBe(
      '<div class="search-section-label">&lt;img src=x onerror=alert(1)&gt;</div>'
    );
    expect(documents.sectionLabel("Matching passages")).toContain("Matching passages");
  });
});

describe("passageResultsMarkup", () => {
  const rows = [
    {
      document_id: "doc-1",
      name: "Policy <b>doc</b>",
      chunk_index: 0,
      snippet: "The limit is <10MB> & rising.",
      score: 0.512345,
    },
    { document_id: "doc-2", name: "Other", chunk_index: 2, snippet: "second", score: 1 },
  ];

  it("renders selectable passage rows with escaping and human labels", () => {
    const html = documents.passageResultsMarkup(rows);
    expect(html).toContain('data-document-id="doc-1"');
    expect(html).toContain("Policy &lt;b&gt;doc&lt;/b&gt;");
    expect(html).toContain("The limit is &lt;10MB&gt; &amp; rising.");
    expect(html).toContain("Passage 1"); // chunk_index 0 → first passage
    expect(html).toContain("Passage 3"); // chunk_index 2 → third passage
    expect(html).toContain("relevance 0.512");
    expect(html).not.toContain('style="');
  });

  it("shows an honest empty state and skips malformed rows", () => {
    expect(documents.passageResultsMarkup([])).toMatch(/No matching passages/);
    expect(documents.passageResultsMarkup(undefined)).toMatch(/No matching passages/);
    expect(documents.passageResultsMarkup([{}, { document_id: "" }])).toMatch(/No matching passages/);
  });

  it("labels unparseable scores without inventing a number", () => {
    const html = documents.passageResultsMarkup([{ document_id: "d", score: "not-a-number" }]);
    expect(html).toContain("relevance —");
    const missing = documents.passageResultsMarkup([{ document_id: "d" }]);
    expect(missing).toContain("relevance —");
    expect(missing).toContain("Passage ?"); // unknown chunk position stays unknown
  });
});

describe("chunksMarkup", () => {
  it("orders passages by chunk_index and escapes their text", () => {
    const html = documents.chunksMarkup([
      { chunk_index: 2, text: "third <tag>" },
      { chunk_index: 0, text: "first" },
      { chunk_index: 1, text: "second" },
    ]);
    expect(html.indexOf("Passage 1")).toBeLessThan(html.indexOf("Passage 2"));
    expect(html.indexOf("Passage 2")).toBeLessThan(html.indexOf("Passage 3"));
    expect(html).toContain("first");
    expect(html).toContain("third &lt;tag&gt;");
    expect(html).not.toContain('style="');
  });

  it("falls back to positional labels for missing indexes", () => {
    const weird = documents.chunksMarkup([{ text: "orphan" }, null]);
    expect(weird).toContain("Passage 1");
    // a null entry is not a passage: it is dropped, never invented as one
    expect(weird).not.toContain("Passage 2");
    expect(weird).toContain("orphan");
    const positional = documents.chunksMarkup([{ chunk_index: null, text: "no index" }]);
    expect(positional).toContain("Passage 1");
  });

  it("shows an honest empty state when nothing is indexed", () => {
    expect(documents.chunksMarkup([])).toMatch(/No indexed passages/);
    expect(documents.chunksMarkup(undefined)).toMatch(/No indexed passages/);
  });
});

describe("CSP safety", () => {
  it("never emits inline style attributes (style-src 'self' blocks them)", () => {
    const samples = [
      documents.sectionLabel("x"),
      documents.passageResultsMarkup([]),
      documents.passageResultsMarkup([
        { document_id: "d", name: "n", chunk_index: 0, snippet: "s", score: 0.1 },
      ]),
      documents.chunksMarkup([]),
      documents.chunksMarkup([{ chunk_index: 0, text: "t" }]),
    ];
    for (const html of samples) {
      expect(html).not.toContain('style="');
    }
  });
});

describe("platform delete contract", () => {
  it("exposes a working global deleteDocument for platform.js's confirm modal", () => {
    // platform.js intercepts #document-delete, confirms via #confirm-modal,
    // then calls the global deleteDocument(); a missing global would make the
    // Remove control a silent no-op.
    expect(typeof globalThis.deleteDocument).toBe("function");
  });
});
