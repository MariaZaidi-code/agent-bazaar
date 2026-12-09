(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).documents = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // U10 Knowledge sources: this module owns the documents page. The render,
  // upload, tag, visibility and delete logic moved here from app.js (spec §6:
  // new/moved view JS lives outside the eager bundle), and U10 adds the real
  // server search (GET /api/documents/search), the indexed-passage viewer
  // (GET /api/documents/{id}/chunks), client upload validation and real
  // upload progress. Permissions are enforced server-side; the UI only reflects
  // the can_edit flag the server returned.

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  // icon() is an app.js global; delegate to it when loaded (browser) and fall
  // back to an empty string under unit tests, where app.js is absent.
  function icon(name, className) {
    var globalIcon = globalThis.icon;
    if (typeof globalIcon === "function") return globalIcon(name, className || "");
    return "";
  }

  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }

  // ---- pure helpers (unit-tested) ----------------------------------------

  // Mirrors the upload contract: the dropzone accept list, the UI copy and the
  // server's 10 MB / extraction rules.
  var ALLOWED_EXTENSIONS = ["txt", "md", "csv", "pdf", "docx"];
  var MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

  function validateUploadFile(file) {
    var name = file && file.name ? String(file.name) : "";
    var size = file && file.size != null ? Number(file.size) : NaN;
    if (!name) return { ok: false, message: "Choose a file to upload." };
    if (!Number.isFinite(size) || size <= 0) {
      return { ok: false, message: "This file is empty." };
    }
    if (size > MAX_UPLOAD_BYTES) {
      return { ok: false, message: "This file is larger than the 10 MB limit." };
    }
    var dot = name.lastIndexOf(".");
    var extension = dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
    if (ALLOWED_EXTENSIONS.indexOf(extension) === -1) {
      return { ok: false, message: "Unsupported type. Use TXT, Markdown, CSV, PDF or DOCX." };
    }
    return { ok: true };
  }

  // Local name/tag matching over the fetched list (instant, labelled as a
  // source-name filter; passage matches come from the server search).
  function nameMatches(documents, query) {
    var needle = String(query || "")
      .trim()
      .toLowerCase();
    if (!needle) return asArray(documents);
    return asArray(documents).filter(function (item) {
      if (!item || typeof item !== "object") return false;
      if (String(item.name || "").toLowerCase().indexOf(needle) !== -1) return true;
      return asArray(item.tags).some(function (tag) {
        return String(tag).toLowerCase().indexOf(needle) !== -1;
      });
    });
  }

  function sectionLabel(text) {
    return '<div class="search-section-label">' + esc(text) + "</div>";
  }

  function localEmpty(title, message) {
    return (
      '<div class="empty-panel compact"><strong>' + esc(title) + "</strong><p>" + esc(message) + "</p></div>"
    );
  }

  // Server passage results from GET /api/documents/search. Each row selects
  // its document through the existing data-document-id list delegation.
  function passageResultsMarkup(results) {
    // Malformed rows are dropped up front: a label with nothing under it is
    // worse than an honest empty state.
    var rows = asArray(results).filter(function (row) {
      return row && typeof row === "object" && row.document_id;
    });
    if (!rows.length) {
      return localEmpty(
        "No matching passages",
        "No indexed passage in your accessible sources contains that text."
      );
    }
    return rows
      .map(function (row) {
        var documentId = String(row.document_id);
        var chunk = row.chunk_index == null ? NaN : Number(row.chunk_index);
        var chunkLabel = Number.isFinite(chunk) && chunk >= 0 ? String(Math.trunc(chunk) + 1) : "?";
        var score = Number(row.score);
        var scoreLabel = Number.isFinite(score) ? score.toFixed(3) : "—";
        var snippet = String(row.snippet || row.text || "");
        return (
          '<button class="document-row" type="button" data-document-id="' +
          esc(documentId) +
          '">' +
          '<span class="document-row-icon">' +
          icon("search") +
          "</span>" +
          '<span class="document-row-copy"><strong>' +
          esc(row.name || documentId) +
          "</strong><small>Passage " +
          chunkLabel +
          " · relevance " +
          scoreLabel +
          '</small><span class="document-row-snippet">' +
          esc(snippet) +
          "</span></span>" +
          icon("chevron-right") +
          "</button>"
        );
      })
      .join("");
  }

  // Indexed passages from GET /api/documents/{id}/chunks, ordered by index.
  function chunksMarkup(chunks) {
    var rows = asArray(chunks)
      .filter(function (row) {
        return row && typeof row === "object";
      })
      .sort(function (left, right) {
        var leftIndex = left.chunk_index == null ? 0 : Number(left.chunk_index);
        var rightIndex = right.chunk_index == null ? 0 : Number(right.chunk_index);
        return leftIndex - rightIndex;
      });
    if (!rows.length) {
      return localEmpty("No indexed passages", "This source has no indexed passages yet.");
    }
    return (
      '<div class="document-chunk-list">' +
      rows
        .map(function (row, position) {
          // Number(null) is 0, so only a present numeric index may label a
          // passage; everything else falls back to its position.
          var raw = row.chunk_index;
          var index = raw == null ? NaN : Number(raw);
          var label =
            Number.isFinite(index) && index >= 0 ? "Passage " + (Math.trunc(index) + 1) : "Passage " + (position + 1);
          return (
            '<div class="document-chunk"><strong>' +
            esc(label) +
            "</strong>" +
            esc(String(row.text || "")) +
            "</div>"
          );
        })
        .join("") +
      "</div>"
    );
  }

  // ---- page state ---------------------------------------------------------

  var documentQuery = "";
  var searchTimer = null;
  var searchSeq = 0;
  var searchState = "idle"; // idle | loading | done | error
  var searchResults = [];
  var searchError = "";
  var chunksCache = {};

  // ---- moved from app.js (documents page renderer) ------------------------

  function rowsMarkup(items) {
    return items
      .map(function (item) {
        return (
          '<button class="document-row ' +
          (item.document_id === state.selectedDocument ? "is-selected" : "") +
          '" type="button" data-document-id="' +
          esc(item.document_id) +
          '" aria-pressed="' +
          (item.document_id === state.selectedDocument) +
          '">' +
          '<span class="document-row-icon">' +
          icon("file-text") +
          "</span>" +
          '<span class="document-row-copy"><strong>' +
          esc(item.name) +
          "</strong><small>" +
          formatFileSize(item.size_bytes) +
          " · " +
          formatNumber(item.text_chars, 0) +
          " characters · " +
          formatNumber(item.chunks, 0) +
          " passages · " +
          esc(item.visibility || "private") +
          "</small>" +
          (asArray(item.tags).length
            ? '<span class="document-row-tags">' +
              asArray(item.tags)
                .map(function (tag) {
                  return '<span class="badge neutral">' + esc(tag) + "</span>";
                })
                .join("") +
              "</span>"
            : "") +
          "</span>" +
          icon("chevron-right") +
          "</button>"
        );
      })
      .join("");
  }

  function renderDocumentList() {
    var list = document.getElementById("document-list");
    var count = document.getElementById("documents-count");
    if (count) {
      count.textContent = state.documents.length
        ? state.documents.length + " file" + (state.documents.length === 1 ? "" : "s") + " in this sandbox"
        : "No files uploaded yet";
    }
    if (!list) return;
    var query = documentQuery.trim();
    if (!query) {
      // An empty library must say so — a blank list looks broken.
      list.innerHTML = state.documents.length
        ? rowsMarkup(state.documents)
        : emptyMarkup(
            "No documents yet",
            "Upload a text, Markdown, CSV, PDF or DOCX file to start a grounded question.",
            "file-text"
          );
      return;
    }
    // Query active: instant source-name/tag filter plus the server passage
    // search, each in its own honestly-labelled section.
    var matches = nameMatches(state.documents, query);
    var html = sectionLabel("Sources matching name or tag");
    html += matches.length
      ? rowsMarkup(matches)
      : localEmpty("No matching sources", "No source name or tag contains that text.");
    html += sectionLabel("Matching passages · GET /api/documents/search");
    if (searchState === "loading") {
      html += '<div class="loading-line">Searching indexed passages…</div>';
    } else if (searchState === "error") {
      html +=
        '<div class="empty-state inline" role="alert"><strong>Passage search unavailable</strong><p>' +
        esc(searchError) +
        '</p><button type="button" class="btn secondary small" data-documents-search-retry>Retry</button></div>';
    } else {
      html += passageResultsMarkup(searchResults);
    }
    list.innerHTML = html;
  }

  function clearDocumentDetail(message, detail) {
    var empty = document.getElementById("document-empty");
    var panel = document.getElementById("document-detail");
    if (panel) panel.classList.add("hidden");
    if (empty) {
      empty.classList.remove("hidden");
      empty.innerHTML =
        "<svg><use href=\"#i-file-text\"></use></svg><strong>" +
        esc(message) +
        "</strong><p>" +
        esc(detail || "") +
        "</p>";
    }
    var tags = document.getElementById("document-tags");
    if (tags) tags.value = "";
    var saveTags = document.getElementById("document-save-tags");
    if (saveTags) saveTags.disabled = true;
    var visibilityToggle = document.getElementById("document-visibility-toggle");
    if (visibilityToggle) visibilityToggle.disabled = true;
    var visibilityLabel = document.getElementById("document-visibility-label");
    if (visibilityLabel) visibilityLabel.textContent = "Visibility: private";
    var status = document.getElementById("document-knowledge-status");
    if (status) status.textContent = "Select a source";
    var useButton = document.getElementById("document-use-in-task");
    if (useButton) useButton.classList.add("disabled");
    var deleteButton = document.getElementById("document-delete");
    if (deleteButton) deleteButton.disabled = true;
    resetChunksPanel();
    state.documentDetail = null;
  }

  function resetChunksPanel() {
    var toggle = document.getElementById("document-chunks-toggle");
    var panel = document.getElementById("document-chunks");
    if (toggle) {
      toggle.setAttribute("aria-expanded", "false");
      toggle.disabled = true;
    }
    if (panel) {
      panel.classList.add("hidden");
      panel.innerHTML = "";
    }
  }

  async function selectDocument(documentId) {
    if (!documentId) {
      state.selectedDocument = "";
      renderDocumentList();
      clearDocumentDetail("No document selected", "Choose a document from the library to preview it.");
      return;
    }
    state.selectedDocument = documentId;
    renderDocumentList();
    var empty = document.getElementById("document-empty");
    var panel = document.getElementById("document-detail");
    if (empty) {
      empty.classList.remove("hidden");
      empty.innerHTML = '<div class="loading-line">' + icon("loader") + "Loading document…</div>";
    }
    if (panel) panel.classList.add("hidden");
    resetChunksPanel();
    try {
      var payload = await api("/api/documents/" + encodeURIComponent(documentId));
      if (state.selectedDocument !== documentId) return;
      var doc = payload.document;
      state.documentDetail = doc;
      if (empty) empty.classList.add("hidden");
      if (panel) panel.classList.remove("hidden");
      var name = document.getElementById("document-detail-name");
      if (name) name.textContent = doc.name;
      var meta = document.getElementById("document-detail-meta");
      if (meta) {
        meta.textContent =
          formatFileSize(doc.size_bytes) +
          " · " +
          formatNumber(doc.text_chars, 0) +
          " characters · Added " +
          formatDateTime(doc.created_at) +
          " · " +
          doc.document_id;
      }
      var preview = document.getElementById("document-preview");
      if (preview) preview.textContent = doc.text || "No text could be extracted.";
      var tags = document.getElementById("document-tags");
      if (tags) tags.value = asArray(doc.tags).join(", ");
      var saveTags = document.getElementById("document-save-tags");
      if (saveTags) saveTags.disabled = false;
      var visibility = doc.visibility || "private";
      var visibilityLabel = document.getElementById("document-visibility-label");
      if (visibilityLabel) visibilityLabel.textContent = "Visibility: " + visibility;
      var visibilityToggle = document.getElementById("document-visibility-toggle");
      if (visibilityToggle) {
        visibilityToggle.disabled = !doc.can_edit;
        visibilityToggle.textContent = visibility === "public" ? "Make private" : "Make public";
      }
      // The server said whether this account may edit; reflect it instead of
      // trusting markup that happens to be in the DOM.
      var deleteButton = document.getElementById("document-delete");
      if (deleteButton) deleteButton.disabled = !doc.can_edit;
      var chunksToggle = document.getElementById("document-chunks-toggle");
      if (chunksToggle) chunksToggle.disabled = false;
      var status = document.getElementById("document-knowledge-status");
      if (status) {
        status.className = "badge supported";
        status.textContent = formatNumber(doc.chunks || 0, 0) + " evidence passages indexed";
      }
      var useButton = document.getElementById("document-use-in-task");
      if (useButton) useButton.classList.remove("disabled");
    } catch (error) {
      if (state.selectedDocument !== documentId) return;
      clearDocumentDetail("Document unavailable", error.message);
      var statusBox = document.getElementById("document-knowledge-status");
      if (statusBox) {
        statusBox.className = "badge contradicted";
        statusBox.textContent = "Source unavailable";
      }
    }
  }

  async function loadDocuments(preferredId) {
    var list = document.getElementById("document-list");
    var count = document.getElementById("documents-count");
    if (list) list.innerHTML = '<div class="loading-line">' + icon("loader") + "Loading documents…</div>";
    if (count) count.textContent = "Checking library…";
    try {
      var data = await api("/api/documents");
      state.documents = data.documents || [];
      var target = preferredId || state.selectedDocument || (state.documents[0] && state.documents[0].document_id) || "";
      var exists = state.documents.some(function (item) {
        return item.document_id === target;
      });
      renderDocumentList();
      if (target && exists) await selectDocument(target);
      else if (state.documents.length) await selectDocument(state.documents[0].document_id);
      else {
        state.selectedDocument = "";
        renderDocumentList();
        clearDocumentDetail(
          "Upload your first document",
          "Add a source to make its passages available for selected agent tasks."
        );
      }
      return state.documents;
    } catch (error) {
      state.documents = [];
      state.selectedDocument = "";
      if (count) count.textContent = "Library unavailable";
      if (list) list.innerHTML = noticeMarkup("error", "Documents unavailable.", error.message);
      clearDocumentDetail("Document library unavailable", error.message);
      return state.documents;
    }
  }

  // ---- upload with real progress (XHR) ------------------------------------

  function uploadWithProgress(form, onProgress) {
    return new Promise(function (resolve, reject) {
      var xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/documents");
      var csrf = document.cookie
        .split(";")
        .map(function (part) {
          return part.trim();
        })
        .find(function (part) {
          return part.indexOf("csrf_token=") === 0;
        });
      if (csrf) xhr.setRequestHeader("X-CSRF-Token", decodeURIComponent(csrf.slice("csrf_token=".length)));
      xhr.upload.addEventListener("progress", function (event) {
        if (event.lengthComputable && typeof onProgress === "function") {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      });
      xhr.addEventListener("load", function () {
        var payload = null;
        try {
          payload = JSON.parse(xhr.responseText);
        } catch (parseError) {
          payload = null;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          if (payload) resolve(payload);
          else reject(new Error("Upload succeeded but the response could not be read."));
        } else {
          var detail = payload && payload.detail;
          reject(new Error(typeof detail === "string" ? detail : "Upload failed (" + xhr.status + ")."));
        }
      });
      xhr.addEventListener("error", function () {
        reject(new Error("Network error while uploading."));
      });
      xhr.addEventListener("abort", function () {
        reject(new Error("Upload cancelled."));
      });
      xhr.send(form);
    });
  }

  async function uploadDocument(event) {
    event.preventDefault();
    var input = document.getElementById("document-file");
    var file = input && input.files && input.files[0];
    var output = document.getElementById("upload-result");
    var submit = event.currentTarget.querySelector('button[type="submit"]');
    var progress = document.getElementById("upload-progress");
    if (!file || !output) return;
    var check = validateUploadFile(file);
    if (!check.ok) {
      output.classList.remove("hidden", "good");
      output.classList.add("bad");
      output.textContent = check.message;
      return;
    }
    var form = new FormData();
    form.append("file", file);
    output.classList.add("hidden");
    if (progress) {
      progress.value = 0;
      progress.classList.remove("hidden");
    }
    if (submit) {
      submit.disabled = true;
      submit.innerHTML = icon("loader") + "Uploading… 0%";
    }
    try {
      var result = await uploadWithProgress(form, function (percent) {
        if (progress) progress.value = percent;
        if (submit) submit.innerHTML = icon("loader") + "Uploading… " + percent + "%";
      });
      output.classList.remove("hidden", "bad");
      output.classList.add("good");
      output.textContent =
        "Uploaded " + result.document.name + " · " + formatNumber(result.document.text_chars, 0) + " characters extracted.";
      if (input) input.value = "";
      await loadDocuments(result.document.document_id);
      toast("Document uploaded and selected.", "ok");
    } catch (error) {
      output.classList.remove("hidden", "good");
      output.classList.add("bad");
      output.textContent = error.message;
      toast("We couldn't upload that file: " + error.message, "bad");
    } finally {
      if (progress) progress.classList.add("hidden");
      if (submit) {
        submit.disabled = false;
        submit.innerHTML = icon("upload") + "Upload document";
      }
    }
  }

  // ---- server search ------------------------------------------------------

  async function runServerSearch(query) {
    var token = ++searchSeq;
    searchState = "loading";
    searchError = "";
    renderDocumentList();
    try {
      var payload = await api(
        "/api/documents/search?q=" + encodeURIComponent(query) + "&top_k=10"
      );
      if (token !== searchSeq) return;
      searchResults = asArray(payload.results);
      searchState = "done";
    } catch (error) {
      if (token !== searchSeq) return;
      searchResults = [];
      searchState = "error";
      searchError = error.message || "The search request failed.";
    }
    if (token === searchSeq) renderDocumentList();
  }

  function handleSearchInput(event) {
    documentQuery = String(event.target.value || "").trim();
    if (searchTimer) clearTimeout(searchTimer);
    if (!documentQuery) {
      searchSeq += 1;
      searchState = "idle";
      searchResults = [];
      searchError = "";
      renderDocumentList();
      return;
    }
    searchTimer = setTimeout(function () {
      runServerSearch(documentQuery);
    }, 300);
  }

  function retrySearch() {
    if (documentQuery) runServerSearch(documentQuery);
  }

  // ---- indexed passage viewer ---------------------------------------------

  async function toggleDocumentChunks() {
    var toggle = document.getElementById("document-chunks-toggle");
    var panel = document.getElementById("document-chunks");
    if (!toggle || !panel) return;
    var expanded = toggle.getAttribute("aria-expanded") === "true";
    if (expanded) {
      toggle.setAttribute("aria-expanded", "false");
      panel.classList.add("hidden");
      panel.innerHTML = "";
      return;
    }
    toggle.setAttribute("aria-expanded", "true");
    panel.classList.remove("hidden");
    var documentId = state.selectedDocument;
    if (!documentId) return;
    if (chunksCache[documentId]) {
      panel.innerHTML = chunksMarkup(chunksCache[documentId]);
      return;
    }
    panel.innerHTML = '<div class="loading-line">Loading indexed passages…</div>';
    try {
      var payload = await api("/api/documents/" + encodeURIComponent(documentId) + "/chunks");
      if (state.selectedDocument !== documentId) return;
      chunksCache[documentId] = asArray(payload.chunks);
      panel.innerHTML = chunksMarkup(chunksCache[documentId]);
    } catch (error) {
      if (state.selectedDocument !== documentId) return;
      panel.innerHTML =
        '<div class="empty-state inline" role="alert"><strong>Passages unavailable</strong><p>' +
        esc(error.message || "The request failed.") +
        "</p></div>";
    }
  }

  // ---- moved actions ------------------------------------------------------

  async function deleteDocument(skipConfirm) {
    var documentId = state.selectedDocument;
    var documentName = (state.documentDetail && state.documentDetail.name) || "this document";
    if (!documentId) return;
    // platform.js's capture-phase handler owns the confirmation when it
    // intercepts the click (its #confirm-modal is the primary path); this
    // native confirm only guards the fallback where that handler is absent.
    if (
      !skipConfirm &&
      !window.confirm("Remove “" + documentName + "”? The uploaded file and its extracted text will be deleted.")
    ) {
      return;
    }
    var button = document.getElementById("document-delete");
    if (button) button.disabled = true;
    try {
      await api("/api/documents/" + encodeURIComponent(documentId), { method: "DELETE" });
      state.selectedDocument = "";
      state.documentDetail = null;
      state.selectedTaskDocumentIds = state.selectedTaskDocumentIds.filter(function (item) {
        return item !== documentId;
      });
      persistTaskDocumentSelection();
      // A query may still be active: drop this document's stale passage rows
      // immediately, then refresh the server-side results so the section
      // reflects what the index actually holds now.
      searchSeq += 1;
      searchResults = searchResults.filter(function (row) {
        return !row || row.document_id !== documentId;
      });
      await loadDocuments();
      if (documentQuery) runServerSearch(documentQuery);
      toast("Document removed.", "ok");
    } catch (error) {
      toast("Could not remove the document: " + error.message, "bad");
    } finally {
      // Re-enable only if the currently displayed source may actually be
      // edited — after a delete the auto-selected source may be read-only.
      if (button) button.disabled = !(state.documentDetail && state.documentDetail.can_edit);
    }
  }

  async function saveDocumentTags() {
    var documentId = state.selectedDocument;
    var input = document.getElementById("document-tags");
    var button = document.getElementById("document-save-tags");
    if (!documentId || !input || !button) return;
    var tags = Array.from(
      new Set(
        input.value
          .split(",")
          .map(function (tag) {
            return tag.trim();
          })
          .filter(Boolean)
      )
    ).slice(0, 20);
    button.disabled = true;
    try {
      var result = await api("/api/documents/" + encodeURIComponent(documentId) + "/tags", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tags: tags }),
      });
      state.documents = state.documents.map(function (item) {
        return item.document_id === documentId ? Object.assign({}, item, { tags: tags }) : item;
      });
      state.documentDetail = Object.assign({}, state.documentDetail || {}, result.document || {}, { tags: tags });
      renderDocumentList();
      toast("Knowledge source tags saved.", "ok");
    } catch (error) {
      toast("Couldn't save source tags: " + error.message, "bad");
    } finally {
      button.disabled = false;
    }
  }

  async function toggleDocumentVisibility() {
    var documentId = state.selectedDocument;
    var current = (state.documentDetail && state.documentDetail.visibility) || "private";
    if (!documentId || !(state.documentDetail && state.documentDetail.can_edit)) return;
    var visibility = current === "public" ? "private" : "public";
    if (
      visibility === "public" &&
      !window.confirm(
        "Publish this source so other AgentBazaar visitors can read and use it in agent tasks?"
      )
    ) {
      return;
    }
    var button = document.getElementById("document-visibility-toggle");
    if (button) button.disabled = true;
    try {
      var result = await api("/api/documents/" + encodeURIComponent(documentId) + "/visibility", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visibility: visibility }),
      });
      state.documentDetail = Object.assign({}, state.documentDetail || {}, result.document || {}, {
        can_edit: true,
      });
      await loadDocuments(documentId);
      toast(
        visibility === "public"
          ? "Source published to the public knowledge library."
          : "Source is private again.",
        "ok"
      );
    } catch (error) {
      toast("Couldn't update source visibility: " + error.message, "bad");
    } finally {
      if (button) button.disabled = false;
    }
  }

  function useDocumentInTask() {
    if (!state.selectedDocument) return;
    state.selectedTaskDocumentIds = [state.selectedDocument];
    persistTaskDocumentSelection();
    window.location.href = "/dashboard";
  }

  // ---- wiring -------------------------------------------------------------

  function bindDocuments() {
    var uploadForm = document.getElementById("upload-form");
    if (uploadForm) uploadForm.addEventListener("submit", uploadDocument);
    var list = document.getElementById("document-list");
    if (list) {
      list.addEventListener("click", function (event) {
        var row = event.target.closest("[data-document-id]");
        if (row) selectDocument(row.getAttribute("data-document-id"));
        else if (event.target.closest("[data-documents-search-retry]")) retrySearch();
      });
    }
    var search = document.getElementById("document-search");
    if (search) search.addEventListener("input", handleSearchInput);
    var saveTags = document.getElementById("document-save-tags");
    if (saveTags) saveTags.addEventListener("click", saveDocumentTags);
    var visibilityToggle = document.getElementById("document-visibility-toggle");
    if (visibilityToggle) visibilityToggle.addEventListener("click", toggleDocumentVisibility);
    var useButton = document.getElementById("document-use-in-task");
    if (useButton) {
      useButton.addEventListener("click", function (event) {
        event.preventDefault();
        useDocumentInTask();
      });
    }
    var deleteButton = document.getElementById("document-delete");
    if (deleteButton) {
      deleteButton.addEventListener("click", function () {
        deleteDocument();
      });
    }
    var chunksToggle = document.getElementById("document-chunks-toggle");
    if (chunksToggle) chunksToggle.addEventListener("click", toggleDocumentChunks);

    // The label is styled as a drop area, so accept drops here (the browser
    // default would navigate away from the app) and mirror the selected-file
    // label. platform.js's equivalent handlers never bound because the
    // template has no #document-dropzone.
    var input = document.getElementById("document-file");
    var zone = uploadForm && uploadForm.querySelector(".dropzone");
    var zoneLabel = zone && zone.querySelector("strong");
    var defaultLabel = zoneLabel ? zoneLabel.textContent : "";
    if (input) {
      input.addEventListener("change", function () {
        if (zoneLabel) {
          zoneLabel.textContent = (input.files && input.files[0] && input.files[0].name) || defaultLabel;
        }
      });
    }
    if (zone) {
      ["dragenter", "dragover"].forEach(function (name) {
        zone.addEventListener(name, function (event) {
          event.preventDefault();
          zone.classList.add("is-dragging");
        });
      });
      ["dragleave", "drop"].forEach(function (name) {
        zone.addEventListener(name, function (event) {
          event.preventDefault();
          zone.classList.remove("is-dragging");
        });
      });
      zone.addEventListener("drop", function (event) {
        var file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (!file || !input) return;
        var transfer = new DataTransfer();
        transfer.items.add(file);
        input.files = transfer.files;
        if (zoneLabel) zoneLabel.textContent = file.name;
        if (uploadForm) uploadForm.requestSubmit();
      });
    }
  }

  async function init() {
    bindDocuments();
    return loadDocuments();
  }

  // platform.js intercepts #document-delete clicks in the capture phase
  // (stopping the button's own listener), opens the confirmation modal, then
  // calls the global deleteDocument(). Expose a wrapper so that live path
  // always reaches a working delete; the modal already confirmed, so the
  // fallback native confirm is skipped there.
  globalThis.deleteDocument = function () {
    return deleteDocument(true);
  };

  return {
    init: init,
    validateUploadFile: validateUploadFile,
    nameMatches: nameMatches,
    sectionLabel: sectionLabel,
    passageResultsMarkup: passageResultsMarkup,
    chunksMarkup: chunksMarkup,
  };
});
