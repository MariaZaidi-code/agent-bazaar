(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).settings = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // U11 Settings: persists preferences (PUT /api/platform/settings), wires
  // the workspace switch, API-key creation (POST /api/api-keys) and the
  // saved-work actions that platform.js renders but never binds. Guests keep
  // working preference controls (the server accepts them) while every action
  // that would answer 401 is disabled up front with an honest note.

  var bound = false;

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value);
  }

  // ---- pure helpers (exported for tests) ---------------------------------

  function preferencePayload(field, value) {
    if (field === "theme") {
      if (value !== "dark" && value !== "light" && value !== "contrast" && value !== "system") return null;
      var themePatch = { theme: value };
      // The stored "contrast" theme is only visible when the high-contrast
      // flag is on, so save both together.
      if (value === "contrast") themePatch.high_contrast = true;
      return themePatch;
    }
    if (field === "high_contrast" || field === "notifications" || field === "email_notifications") {
      var patch = {};
      patch[field] = Boolean(value);
      return patch;
    }
    return null;
  }

  function roleLabel(me) {
    if (!me || me.authenticated !== true) return "Guest";
    var list = Array.isArray(me.workspaces) ? me.workspaces : [];
    var active = (me.workspace || {}).workspace_id;
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && list[i].workspace_id === active) {
        var role = String(list[i].role || "").toLowerCase();
        if (role === "admin") return "Administrator";
        if (role === "viewer") return "Viewer";
        if (!role) return "Member";
        return role.charAt(0).toUpperCase() + role.slice(1);
      }
    }
    return "No role in this workspace";
  }

  function providerOptionIds(payload) {
    var rows = payload && Array.isArray(payload.providers) ? payload.providers : [];
    var ids = [];
    rows.forEach(function (row) {
      var id = row && row.provider_id ? String(row.provider_id) : "";
      if (id && ids.indexOf(id) === -1) ids.push(id);
    });
    return ids;
  }

  // ---- preferences --------------------------------------------------------

  function setStatus(text) {
    var status = document.getElementById("settings-save-status");
    if (status) status.textContent = text;
  }

  function applyThemeLocally(theme) {
    var apply = globalThis.applyTheme;
    if (typeof apply === "function") apply(theme);
  }

  function applyContrastLocally(enabled) {
    var setContrast = globalThis.platformSetContrast;
    if (typeof setContrast === "function") setContrast(Boolean(enabled));
  }

  async function savePreference(patch) {
    if (!patch) return false;
    try {
      var payload = await api("/api/platform/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      // Re-sync every control from the server's answer, so a coerced value
      // (for example an invalid theme) is reflected honestly in the UI.
      if (payload && payload.settings && typeof globalThis.platformApplySavedSettings === "function") {
        globalThis.platformApplySavedSettings(payload.settings);
      }
      setStatus("Saved at " + new Date().toLocaleTimeString() + ".");
      return true;
    } catch (error) {
      setStatus("Could not save that preference: " + ((error && error.message) || "The request failed."));
      return false;
    }
  }

  function bindPreferences() {
    var theme = document.getElementById("settings-theme");
    if (theme) {
      theme.addEventListener("change", function () {
        var value = theme.value;
        var patch = preferencePayload("theme", value);
        if (!patch) return;
        if (value === "contrast") {
          applyThemeLocally("high-contrast");
          applyContrastLocally(true);
        } else if (value === "system") {
          var resolve = globalThis.platformResolveTheme;
          applyThemeLocally(typeof resolve === "function" ? resolve("system") : "dark");
        } else {
          applyThemeLocally(value);
        }
        savePreference(patch);
      });
    }
    var contrast = document.getElementById("settings-contrast");
    if (contrast) {
      contrast.addEventListener("change", function () {
        var patch = preferencePayload("high_contrast", contrast.checked);
        // Unchecking contrast while the theme reads "High contrast" would
        // leave contradictory stored values, so fall back to dark.
        var themeSelect = document.getElementById("settings-theme");
        if (!contrast.checked && themeSelect && themeSelect.value === "contrast") {
          patch.theme = "dark";
          themeSelect.value = "dark";
          applyThemeLocally("dark");
        }
        applyContrastLocally(contrast.checked);
        savePreference(patch);
      });
    }
    [
      ["settings-notifications", "notifications"],
      ["settings-email-notifications", "email_notifications"],
    ].forEach(function (pair) {
      var input = document.getElementById(pair[0]);
      if (!input) return;
      input.addEventListener("change", function () {
        savePreference(preferencePayload(pair[1], input.checked));
      });
    });
  }

  // ---- saved-work and workspace actions -----------------------------------

  function rerenderSavedWork() {
    if (typeof globalThis.platformRenderSavedWork === "function") globalThis.platformRenderSavedWork();
  }

  async function removeRow(basePath, id, message) {
    try {
      await api(basePath + encodeURIComponent(id), { method: "DELETE" });
      rerenderSavedWork();
      toast(message, "ok");
    } catch (error) {
      toast("Could not remove that item: " + ((error && error.message) || "The request failed."), "bad");
    }
  }

  function bindActions() {
    document.addEventListener("click", async function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") return;

      var switchButton = target.closest("[data-switch-workspace]");
      if (switchButton) {
        event.preventDefault();
        try {
          await api("/api/platform/settings", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ workspace_id: switchButton.getAttribute("data-switch-workspace") }),
          });
          window.location.reload();
        } catch (error) {
          toast("Could not switch workspace: " + ((error && error.message) || "The request failed."), "bad");
        }
        return;
      }

      var favorite = target.closest("[data-delete-favorite]");
      if (favorite) {
        await removeRow("/api/favorites/", favorite.getAttribute("data-delete-favorite"), "Saved tool removed.");
        return;
      }
      var savedTask = target.closest("[data-delete-saved]");
      if (savedTask) {
        await removeRow("/api/saved-tasks/", savedTask.getAttribute("data-delete-saved"), "Saved task removed.");
        return;
      }
      var savedWorkflow = target.closest("[data-delete-workflow]");
      if (savedWorkflow) {
        await removeRow("/api/workflows/", savedWorkflow.getAttribute("data-delete-workflow"), "Workflow removed.");
        return;
      }
      var openTask = target.closest("[data-replay-task]");
      if (openTask) {
        window.location.href = "/dashboard?task=" + encodeURIComponent(openTask.getAttribute("data-replay-task"));
        return;
      }
      var runWorkflow = target.closest("[data-run-workflow]");
      if (runWorkflow) {
        // Saved workflows store the original task text; replaying runs it
        // through the standard task pipeline on the dashboard.
        window.location.href = "/dashboard?run=" + encodeURIComponent(runWorkflow.getAttribute("data-run-workflow"));
      }
    });
  }

  // ---- API keys -----------------------------------------------------------

  function bindKeyForm() {
    var form = document.getElementById("settings-key-form");
    if (!form) return;
    var busy = false; // U12: a double-click must not create the credential twice.
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (busy) return;
      var providerInput = document.getElementById("settings-key-provider");
      var keyInput = document.getElementById("settings-key-value");
      var provider = providerInput ? String(providerInput.value).trim() : "";
      var key = keyInput ? String(keyInput.value).trim() : "";
      if (!provider || !key) {
        toast("Choose a provider and enter a key.", "bad");
        return;
      }
      busy = true;
      try {
        await api("/api/api-keys", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: provider, key: key }),
        });
        if (keyInput) keyInput.value = "";
        if (typeof globalThis.platformLoadKeys === "function") globalThis.platformLoadKeys();
        toast("Credential saved. It stays masked in this list.", "ok");
      } catch (error) {
        toast("Could not save credential: " + ((error && error.message) || "The request failed."), "bad");
      } finally {
        busy = false;
      }
    });
  }

  async function loadProviderOptions() {
    var list = document.getElementById("settings-provider-options");
    if (!list) return;
    try {
      var payload = await api("/api/providers");
      var ids = providerOptionIds(payload);
      list.innerHTML = ids
        .map(function (id) {
          return '<option value="' + esc(id) + '"></option>';
        })
        .join("");
    } catch (error) {
      // Suggestions are optional; the field stays free text.
    }
  }

  // ---- access gating ------------------------------------------------------

  function setFormDisabled(formId, disabled) {
    var form = document.getElementById(formId);
    if (!form) return;
    var controls = form.querySelectorAll("input, select, button");
    controls.forEach(function (control) {
      control.disabled = disabled;
    });
  }

  function applyAccessState(me) {
    var signedIn = Boolean(me && me.authenticated === true);
    var role = document.getElementById("settings-role");
    if (role) role.textContent = roleLabel(me);

    var workspaceNote = document.getElementById("settings-workspaces-note");
    var keysNote = document.getElementById("settings-keys-note");
    if (signedIn) {
      if (workspaceNote) workspaceNote.classList.add("hidden");
      if (keysNote) keysNote.classList.add("hidden");
      setFormDisabled("workspace-create-form", false);
      setFormDisabled("settings-key-form", false);
    } else {
      if (workspaceNote) workspaceNote.classList.remove("hidden");
      if (keysNote) keysNote.classList.remove("hidden");
      setFormDisabled("workspace-create-form", true);
      setFormDisabled("settings-key-form", true);
    }
  }

  async function init() {
    if (bound) return;
    bound = true;
    bindPreferences();
    bindActions();
    bindKeyForm();
    var me = null;
    try {
      me = await api("/api/auth/me");
    } catch (error) {
      me = null;
    }
    applyAccessState(me);
    if (me && me.authenticated === true) loadProviderOptions();
  }

  return {
    init: init,
    preferencePayload: preferencePayload,
    roleLabel: roleLabel,
    providerOptionIds: providerOptionIds,
  };
});
