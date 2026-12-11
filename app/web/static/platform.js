const platformState = {
  me: null,
  favorites: new Set(),
  favoriteRows: [],
  notifications: [],
  sharingTaskId: "",
  shareUrl: "",
  authMode: "login",
  tourStep: 0,
  confirmAction: null,
  uploadTimer: null,
  installPrompt: null,
};

const platformQuery = (selector, root = document) => root.querySelector(selector);


function platformFormatPercent(value) {
  return window.ABUtils ? window.ABUtils.formatPercent(value) : `${Math.round(Number(value || 0) * 100)}%`;
}

function platformInitial(value) {
  const text = String(value || "D").trim();
  return (text.charAt(0) || "D").toUpperCase();
}

function platformAnnounce(message) {
  const live = $("#a11y-live");
  if (live) live.textContent = message;
}

async function platformLoadMe() {
  try {
    const payload = await api("/api/auth/me");
    platformState.me = payload;
    platformRenderIdentity();
    await Promise.allSettled([platformLoadFavorites(), platformLoadNotifications()]);
  } catch (error) {
    platformState.me = null;
  }
}

function platformRenderIdentity() {
  const payload = platformState.me;
  const user = payload?.user || { display_name: "Demo user", email: "" };
  const workspace = payload?.workspace || { name: "Demo workspace", role: "admin" };
  const authenticated = Boolean(payload?.authenticated);
  const documentUploadForm = $("#upload-form");
  const documentSignIn = $("#documents-signin");
  if (documentUploadForm) documentUploadForm.classList.toggle("hidden", !authenticated);
  if (documentSignIn) documentSignIn.classList.toggle("hidden", authenticated);
  const initials = platformInitial(user.display_name);
  const workspaceInitials = String(workspace.name || "AB").slice(0, 2).toUpperCase();
  const name = $("#sidebar-user-name");
  const role = $("#sidebar-user-role");
  const avatar = $("#sidebar-user-avatar");
  const toolbarUser = $("#toolbar-user");
  const accountButton = $("#account-button");
  const workspaceName = $("#workspace-name");
  const workspaceAvatar = $("#workspace-avatar");
  if (name) name.textContent = user.display_name || "Demo user";
  if (role) role.textContent = authenticated ? user.email || "Signed in" : "Demo mode";
  if (avatar) avatar.textContent = initials;
  if (toolbarUser) {
    toolbarUser.textContent = initials;
    toolbarUser.setAttribute("aria-label", authenticated ? `Account for ${user.display_name}` : "Sign in");
  }
  if (accountButton) accountButton.textContent = authenticated ? "Account" : "Sign in";
  if (workspaceName) workspaceName.textContent = workspace.name || "Demo workspace";
  if (workspaceAvatar) workspaceAvatar.textContent = workspaceInitials;
  const accountBadge = $("#settings-account-badge");
  if (accountBadge) accountBadge.textContent = authenticated ? "Signed in" : "Demo mode";
  const settingsAccount = $("#settings-account");
  if (settingsAccount) {
    settingsAccount.innerHTML = authenticated
      ? `<div class="api-note">${icon("user")}<div><strong>${esc(user.display_name)}</strong><p>${esc(user.email)}</p></div></div>
         <div class="settings-data-actions"><a class="btn secondary" href="/settings">Manage account</a><button class="btn danger" type="button" data-platform-logout>Sign out</button></div>`
      : `<p class="small muted">You are using a shared demo workspace. Create an account to keep saved tasks, favorites and settings.</p>
         <div class="settings-data-actions"><button class="btn primary" type="button" data-open-auth="register">Create an account</button><button class="btn secondary" type="button" data-open-auth="login">Sign in</button></div>`;
  }
  platformRenderWorkspaceMenu();
  platformRenderAuthModal();
  if (payload?.settings) platformApplySavedSettings(payload.settings);
}

function platformApplySavedSettings(settings) {
  if (!settings) return;
  if (!localStorage.getItem("agent-bazaar-theme") && ["light", "dark"].includes(settings.theme)) {
    applyTheme(settings.theme);
  }
  if (settings.high_contrast) platformSetContrast(true, false);
  const themeSelect = $("#settings-theme");
  if (themeSelect) themeSelect.value = settings.theme || "dark";
  const contrast = $("#settings-contrast");
  if (contrast) contrast.checked = Boolean(settings.high_contrast) || document.documentElement.dataset.contrast === "on";
  const notifications = $("#settings-notifications");
  if (notifications) notifications.checked = settings.notifications !== false;
  const emailNotifications = $("#settings-email-notifications");
  if (emailNotifications) emailNotifications.checked = settings.email_notifications === true;
}

function platformSetContrast(enabled, persist = true) {
  if (enabled) document.documentElement.dataset.contrast = "on";
  else delete document.documentElement.dataset.contrast;
  if (persist) {
    try {
      if (enabled) localStorage.setItem("agent-bazaar-contrast", "on");
      else localStorage.removeItem("agent-bazaar-contrast");
    } catch (error) {}
  }
  const toggle = $("#contrast-toggle");
  if (toggle) {
    toggle.setAttribute("aria-pressed", String(Boolean(enabled)));
    toggle.classList.toggle("active", Boolean(enabled));
  }
}

function platformResolveTheme(theme) {
  if (theme === "system") {
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  return theme === "light" ? "light" : "dark";
}

function platformBindTheme() {
  const toggle = $("#contrast-toggle");
  toggle?.addEventListener("click", () => {
    platformSetContrast(document.documentElement.dataset.contrast !== "on");
    platformAnnounce(document.documentElement.dataset.contrast === "on" ? "High contrast on" : "High contrast off");
  });
  if (document.documentElement.dataset.contrast === "on") platformSetContrast(true, false);
  try {
    if (localStorage.getItem("agent-bazaar-theme-preference") === "system") {
      applyTheme(platformResolveTheme("system"));
    }
  } catch (error) {}
  const media = window.matchMedia("(prefers-color-scheme: light)");
  media.addEventListener?.("change", () => {
    let preference = "dark";
    try {
      preference = localStorage.getItem("agent-bazaar-theme-preference") || "dark";
    } catch (error) {}
    if (preference === "system") applyTheme(platformResolveTheme("system"));
  });
}

async function platformLoadFavorites() {
  try {
    const payload = await api("/api/favorites");
    platformState.favoriteRows = payload.favorites || [];
    platformState.favorites = new Set(platformState.favoriteRows.map((row) => row.tool_id));
    if (typeof state !== "undefined") {
      state.savedTools = platformState.favorites;
      if (state.page === "marketplace") renderMarketplace();
    }
    if (document.body.dataset.page === "settings") platformRenderSavedWork();
    platformRefreshOpenToolFavorite();
  } catch (error) {}
}

async function platformSaveFavorite(toolId, note = "", tags = "") {
  try {
    await api("/api/favorites", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tool_id: toolId, note, tags }),
    });
    platformState.favorites.add(toolId);
    platformState.favoriteRows = platformState.favoriteRows.filter((row) => row.tool_id !== toolId);
    platformState.favoriteRows.unshift({ tool_id: toolId, note, tags });
    if (typeof state !== "undefined") {
      state.savedTools = platformState.favorites;
      if (state.page === "marketplace") renderMarketplace();
    }
    if (document.body.dataset.page === "settings") platformRenderSavedWork();
    platformRefreshOpenToolFavorite();
    return true;
  } catch (error) {
    toast(`Could not save tool: ${error.message}`, "bad");
    return false;
  }
}

async function platformToggleFavorite(toolId, note = "", tags = "") {
  const saved = platformState.favorites.has(toolId);
  if (!saved) {
    if (await platformSaveFavorite(toolId, note, tags)) {
      toast("Saved. Find it under Find tools → Saved.", "ok");
    }
    return;
  }
  try {
    await api(`/api/favorites/${encodeURIComponent(toolId)}`, { method: "DELETE" });
    platformState.favorites.delete(toolId);
    platformState.favoriteRows = platformState.favoriteRows.filter((row) => row.tool_id !== toolId);
    if (typeof state !== "undefined") {
      state.savedTools = platformState.favorites;
      if (state.page === "marketplace") renderMarketplace();
    }
    if (document.body.dataset.page === "settings") platformRenderSavedWork();
    platformRefreshOpenToolFavorite();
    toast("Removed from saved tools.", "ok");
  } catch (error) {
    toast(`Could not update saved tools: ${error.message}`, "bad");
  }
}

function platformRefreshOpenToolFavorite() {
  const modal = $("#tool-modal");
  if (!modal?.classList.contains("is-open")) return;
  const route = $("#tool-modal-route")?.textContent || "";
  const toolId = route.replace(/^service \/ /, "").trim();
  if (toolId) platformEnhanceToolModal(toolId);
}

function platformEnhanceToolModal(toolId) {
  const body = $("#tool-modal-body");
  if (!body) return;
  body.querySelector("[data-favorite-panel]")?.remove();
  const row = platformState.favoriteRows.find((entry) => entry.tool_id === toolId);
  const saved = platformState.favorites.has(toolId);
  const tool = typeof toolById === "function" ? toolById(toolId) : null;
  if (tool && !body.querySelector("[data-tool-preview]")) {
    const preview = document.createElement("div");
    preview.className = "tool-preview";
    preview.dataset.toolPreview = "true";
    preview.innerHTML = `<div class="tool-preview-bar"><span>Example result</span><span class="badge verified">${icon("check")}Checked</span></div>
      <div class="tool-preview-body"><span class="tool-icon">${icon(capabilityIcon(tool.capability))}</span><div><strong>${esc(tool.name)}</strong><p>${esc(tool.description || "A short, plain description of this tool.")}</p><small>Inputs: ${esc((tool.inputs || []).map((input) => input.concept).join(", ") || "none")}</small></div></div>`;
    body.insertBefore(preview, body.querySelector(".detail-grid") || body.firstChild);
  }
  const panel = document.createElement("div");
  panel.className = "favorite-panel";
  panel.dataset.favoritePanel = "true";
  panel.innerHTML = `<div class="inline-head"><h3 class="m-0">${icon("star")}${saved ? "Saved tool" : "Save this tool"}</h3><button class="btn small ${saved ? "danger" : "secondary"}" type="button" data-toggle-tool-save>${saved ? "Remove" : "Save tool"}</button></div>
    <form class="form-stack" data-favorite-note-form>
      <label>Note<input name="note" maxlength="500" value="${esc(row?.note || "")}" placeholder="Why is this tool useful?"></label>
      <label>Tags<input name="tags" maxlength="200" value="${esc(row?.tags || "")}" placeholder="weather, free, keyless"></label>
      <button class="btn small secondary" type="submit">${saved ? "Update note and tags" : "Save with note"}</button>
    </form>`;
  const footer = body.querySelector(".tool-modal-footer");
  if (footer) body.insertBefore(panel, footer);
  else body.appendChild(panel);
  panel.querySelector("[data-toggle-tool-save]")?.addEventListener("click", () => platformToggleFavorite(toolId));
  panel.querySelector("[data-favorite-note-form]")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (await platformSaveFavorite(toolId, String(data.get("note") || ""), String(data.get("tags") || ""))) {
      toast("Tool saved with your note.", "ok");
    }
  });
}

function platformBindMarketplace() {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-favorite-tool]");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    platformToggleFavorite(button.dataset.favoriteTool);
  }, true);
  document.addEventListener("keydown", (event) => {
    const button = event.target.closest("[data-favorite-tool]");
    if (!button || !["Enter", " "].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    platformToggleFavorite(button.dataset.favoriteTool);
  }, true);
  document.addEventListener("platform:tool-opened", (event) => {
    platformEnhanceToolModal(event.detail.toolId);
  });
  document.addEventListener("platform:market-rendered", () => {
    document.querySelectorAll("[data-favorite-tool]").forEach((button) => {
      const saved = platformState.favorites.has(button.dataset.favoriteTool);
      button.classList.toggle("is-saved", saved);
      button.setAttribute("aria-pressed", String(saved));
      button.setAttribute("aria-label", saved ? "Remove from saved tools" : "Save tool");
    });
  });
}

async function platformLoadNotifications() {
  try {
    const payload = await api("/api/notifications?limit=30");
    platformState.notifications = payload.notifications || [];
    const button = $("#notification-button");
    const dot = button?.querySelector(".notification-dot");
    if (dot) dot.classList.toggle("hidden", !payload.unread);
    if (button) button.setAttribute("aria-label", payload.unread ? `Open notifications, ${payload.unread} unread` : "Open notifications");
    platformRenderNotifications();
  } catch (error) {}
}

function platformRenderNotifications() {
  const list = $("#notification-list");
  if (!list) return;
  list.innerHTML = platformState.notifications.length
    ? platformState.notifications
        .map(
          (item) => `<div class="notification-item ${item.read_at ? "" : "is-unread"}">
            ${item.read_at ? "" : '<span class="notification-dot" aria-hidden="true"></span>'}
            <div><strong>${esc(item.title)}</strong><p class="small">${esc(item.body)}</p><small>${formatDateTime(item.created_at)}</small></div>
          </div>`
        )
        .join("")
    : `<div class="empty-panel compact"><strong>No notifications yet</strong><p>Run a task or a scheduled job to see updates here.</p></div>`;
}

async function platformOpenNotifications() {
  await platformLoadNotifications();
  openModal("notifications-modal");
  $("#mark-notifications-read")?.focus();
}

async function platformMarkNotificationsRead() {
  try {
    await api("/api/notifications/read", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: [] }),
    });
    await platformLoadNotifications();
    toast("Notifications marked as read.", "ok");
  } catch (error) {
    toast(`Could not update notifications: ${error.message}`, "bad");
  }
}

function platformRenderWorkspaceMenu() {
  const list = $("#workspace-menu-list");
  if (!list) return;
  const workspaces = [...(platformState.me?.workspaces || [])];
  const currentId = platformState.me?.workspace?.workspace_id;
  if (currentId && !workspaces.some((workspace) => workspace.workspace_id === currentId)) {
    workspaces.unshift({ ...platformState.me.workspace, role: "Current" });
  }
  list.innerHTML = workspaces.length
    ? workspaces
        .map(
          (workspace) => `<button type="button" role="menuitem" data-platform-workspace="${esc(workspace.workspace_id)}" aria-current="${workspace.workspace_id === currentId}">
        <span><strong>${esc(workspace.name)}</strong><small>${esc(workspace.role || "Workspace")}</small></span>
      </button>`
        )
        .join("")
    : '<li class="empty-panel compact"><strong>No workspaces yet</strong></li>';
}

function platformToggleWorkspaceMenu() {
  const menu = $("#workspace-menu");
  const switcher = $("#workspace-switcher");
  if (!menu) return;
  const open = menu.classList.toggle("hidden");
  switcher?.setAttribute("aria-expanded", String(!open));
  if (!open) {
    platformRenderWorkspaceMenu();
    menu.querySelector("button")?.focus();
  }
}

function platformBindWorkspace() {
  document.addEventListener("platform:workspace-menu", () => platformToggleWorkspaceMenu());
  $("#workspace-menu-list")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-platform-workspace]");
    if (!button) return;
    try {
      await api("/api/platform/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ workspace_id: button.dataset.platformWorkspace }),
      });
      window.location.reload();
    } catch (error) {
      toast(`Could not switch workspace: ${error.message}`, "bad");
    }
  });
  $("#workspace-create-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#workspace-create-name");
    const name = input?.value?.trim();
    if (!name) return;
    try {
      await api("/api/workspaces", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      window.location.reload();
    } catch (error) {
      toast(`Could not create workspace: ${error.message}`, "bad");
    }
  });
  document.addEventListener("click", (event) => {
    const menu = $("#workspace-menu");
    if (!menu || menu.classList.contains("hidden")) return;
    if (menu.contains(event.target) || event.target.closest("#workspace-switcher")) return;
    menu.classList.add("hidden");
    $("#workspace-switcher")?.setAttribute("aria-expanded", "false");
  });
}

function platformSetAuthMode(mode) {
  platformState.authMode = mode === "register" ? "register" : "login";
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.setAttribute("aria-selected", String(button.dataset.authMode === platformState.authMode));
  });
  $("#auth-name-row")?.classList.toggle("hidden", platformState.authMode !== "register");
  $("#auth-workspace-row")?.classList.toggle("hidden", platformState.authMode !== "register");
  const submit = $("#auth-submit");
  if (submit) submit.textContent = platformState.authMode === "register" ? "Create account" : "Sign in";
  const password = $("#auth-password");
  if (password) password.autocomplete = platformState.authMode === "register" ? "new-password" : "current-password";
}

function platformOpenAuth(mode = "login") {
  platformSetAuthMode(mode);
  platformRenderAuthModal();
  openModal("auth-modal");
  const focus = platformState.me?.authenticated
    ? $("#auth-logout")
    : $("#auth-email");
  focus?.focus();
}

function platformRenderAuthModal() {
  const signedIn = Boolean(platformState.me?.authenticated);
  $("#auth-form")?.classList.toggle("hidden", signedIn);
  document.querySelector(".segmented")?.classList.toggle("hidden", signedIn);
  $("#auth-signed-in")?.classList.toggle("hidden", !signedIn);
  const name = $("#auth-user-name");
  const email = $("#auth-user-email");
  if (name) name.textContent = platformState.me?.user?.display_name || "Signed in";
  if (email) email.textContent = platformState.me?.user?.email || "";
}

function platformBindAuth() {
  document.addEventListener("click", (event) => {
    const open = event.target.closest("[data-open-auth]");
    if (open) {
      event.preventDefault();
      platformOpenAuth(open.dataset.openAuth);
      return;
    }
    if (event.target.closest("[data-platform-logout]")) {
      event.preventDefault();
      platformLogout();
    }
  });
  $("#account-button")?.addEventListener("click", () => platformOpenAuth("login"));
  $("#toolbar-user")?.addEventListener("click", () => platformOpenAuth("login"));
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.addEventListener("click", () => platformSetAuthMode(button.dataset.authMode));
  });
  $("#auth-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = $("#auth-email")?.value?.trim() || "";
    const password = $("#auth-password")?.value || "";
    const displayName = $("#auth-name")?.value?.trim() || "";
    const workspaceName = $("#auth-workspace")?.value?.trim() || "";
    const result = $("#auth-result");
    const submit = $("#auth-submit");
    if (submit) submit.disabled = true;
    try {
      const payload =
        platformState.authMode === "register"
          ? { email, password, display_name: displayName, workspace_name: workspaceName }
          : { email, password, display_name: "", workspace_name: "" };
      await api(`/api/auth/${platformState.authMode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast(platformState.authMode === "register" ? "Account created." : "Signed in.", "ok");
      window.location.reload();
    } catch (error) {
      if (result) {
        result.className = "inline-result error";
        result.textContent = error.message;
      }
    } finally {
      if (submit) submit.disabled = false;
    }
  });
  $("#auth-logout")?.addEventListener("click", platformLogout);
}

async function platformLogout() {
  try {
    await api("/api/auth/logout", { method: "POST" });
    window.location.reload();
  } catch (error) {
    toast(`Could not sign out: ${error.message}`, "bad");
  }
}

async function platformLoadRecent() {
  const container = $("#recent-tasks");
  if (!container) return;
  try {
    const payload = await api("/api/tasks/recent?limit=5");
    const tasks = payload.tasks || [];
    container.innerHTML = tasks.length
      ? tasks
          .map(
            (task) => `<button class="recent-task" type="button" data-platform-recent="${esc(task.task_id)}">
              <span><strong>${esc(task.task)}</strong><small>${esc(task.status)} · ${formatDateTime(task.created_at)}</small></span>
              ${icon("chevron-right")}
            </button>`
          )
          .join("")
      : `<div class="empty-panel compact"><strong>No tasks yet</strong><p>Ask your first question above. It will appear here.</p></div>`;
  } catch (error) {
    container.innerHTML = `<div class="empty-panel compact"><strong>Recent tasks unavailable</strong><p>${esc(error.message)}</p></div>`;
  }
}

function platformBindRecent() {
  $("#recent-refresh")?.addEventListener("click", platformLoadRecent);
  $("#recent-tasks")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-platform-recent]");
    if (!button) return;
    await loadTask(button.dataset.platformRecent);
    window.history.replaceState(null, "", `/dashboard?task=${encodeURIComponent(button.dataset.platformRecent)}`);
    $("#results-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
    $("#answer-text")?.focus?.();
  });
  $("#starter-grid")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-starter]");
    if (!button) return;
    const input = $("#task-input");
    if (input) {
      input.value = button.dataset.starter;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    }
    runTask(button.dataset.starter);
  });
}

function platformTaskActions() {
  const actions = $("#task-actions");
  const result = typeof state !== "undefined" ? state.result : null;
  if (!actions || !result) return;
  const tools = [...new Set((result.plan?.steps || []).map((step) => step.tool_id).filter(Boolean))];
  actions.innerHTML = `
    <button class="btn small secondary" type="button" data-task-action="save">${icon("star")}Save task</button>
    <button class="btn small secondary" type="button" data-task-action="workflow">${icon("layers")}Save workflow</button>
    ${tools.length ? `<button class="btn small secondary" type="button" data-task-action="favorite">${icon("star")}Save source tools</button>` : ""}
    <button class="btn small secondary" type="button" data-task-action="share">${icon("external")}Share or export</button>
    <button class="btn small ghost" type="button" data-task-action="copy">${icon("copy")}Copy answer</button>`;
  actions.querySelector("[data-task-action='save']")?.addEventListener("click", platformSaveTask);
  actions.querySelector("[data-task-action='workflow']")?.addEventListener("click", platformSaveWorkflow);
  actions.querySelector("[data-task-action='favorite']")?.addEventListener("click", () => {
    tools.forEach((toolId) => {
      if (!platformState.favorites.has(toolId)) platformToggleFavorite(toolId);
    });
  });
  actions.querySelector("[data-task-action='share']")?.addEventListener("click", () => platformOpenShare(result.task_id));
  actions.querySelector("[data-task-action='copy']")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(result.answer || "");
      toast("Answer copied.", "ok");
    } catch (error) {
      toast("Copy was blocked by the browser.", "bad");
    }
  });
}

function platformRenderCalculation() {
  const body = $("#calc-body");
  const result = typeof state !== "undefined" ? state.result : null;
  if (!body || !result) return;
  const steps = result.plan?.steps || [];
  const warnings = result.warnings || [];
  body.innerHTML = steps.length
    ? steps
        .map(
          (step, index) => `<div class="calc-step">
            <strong>${index + 1}. ${esc(step.tool_name || step.tool_id)}</strong>
            <div>Did: ${esc(step.capability || "a step")} · Result: ${esc(step.status)}${step.cached ? " · reused a saved result" : ""}</div>
            ${step.error ? `<div class="small muted">Problem: ${esc(step.error)}</div>` : ""}
          </div>`
        )
        .join("") + (warnings.length ? `<div class="calc-step"><strong>Notes</strong><div>${warnings.map((warning) => esc(warning)).join("<br>")}</div></div>` : "")
    : "<p>No tools were needed for this answer.</p>";
}

async function platformSaveTask() {
  const result = typeof state !== "undefined" ? state.result : null;
  if (!result) return;
  try {
    await api("/api/saved-tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task_id: result.task_id, title: result.task.slice(0, 300) }),
    });
    toast("Task saved.", "ok");
  } catch (error) {
    toast(`Could not save task: ${error.message}`, "bad");
  }
}

async function platformSaveWorkflow() {
  const result = typeof state !== "undefined" ? state.result : null;
  if (!result) return;
  try {
    await api("/api/workflows", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: result.task.slice(0, 120),
        task: result.task,
        document_id: result.document_id || null,
        plan: { steps: result.plan?.steps || [] },
      }),
    });
    toast("Workflow saved. Replay it from Settings.", "ok");
  } catch (error) {
    toast(`Could not save workflow: ${error.message}`, "bad");
  }
}

async function platformOpenShare(taskId) {
  openModal("share-modal");
  const input = $("#share-url");
  const status = $("#share-status");
  const copy = $("#copy-share");
  platformState.sharingTaskId = taskId;
  platformState.shareUrl = "";
  if (input) input.value = "";
  if (copy) copy.disabled = true;
  if (status) status.textContent = "Creating a read-only link…";
  try {
    const payload = await api(`/api/tasks/${encodeURIComponent(taskId)}/share`, { method: "POST" });
    platformState.shareUrl = payload.url;
    if (input) input.value = payload.url;
    if (copy) copy.disabled = false;
    if (status) status.textContent = "Anyone with this link can read the answer and evidence.";
  } catch (error) {
    if (status) status.textContent = error.message;
  }
}

function platformBindShare() {
  $("#copy-share")?.addEventListener("click", async () => {
    if (!platformState.shareUrl) return;
    try {
      await navigator.clipboard.writeText(platformState.shareUrl);
      toast("Share link copied.", "ok");
    } catch (error) {
      const input = $("#share-url");
      input?.select();
      toast("Select the link and copy it manually.", "bad");
    }
  });
  $("#share-exports")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-export]");
    if (!button || !platformState.sharingTaskId) return;
    const url = `/api/tasks/${encodeURIComponent(platformState.sharingTaskId)}/export?format=${button.dataset.export}`;
    window.location.href = url;
  });
}

function platformBindResult() {
  document.addEventListener("platform:result", () => {
    platformTaskActions();
    platformRenderCalculation();
    platformLoadRecent();
    platformLoadNotifications();
  });
}

async function platformLoadFavoritesList() {
  const payload = await api("/api/favorites");
  platformState.favoriteRows = payload.favorites || [];
  platformState.favorites = new Set(platformState.favoriteRows.map((row) => row.tool_id));
}

function platformRenderSavedWork() {
  const container = $("#settings-saved");
  if (!container) return;
  container.innerHTML = `<div class="loading-line">Loading saved work…</div>`;
  Promise.all([platformLoadFavoritesList(), api("/api/saved-tasks"), api("/api/workflows")])
    .then(([, tasksPayload, workflowsPayload]) => {
      const favoriteRows = platformState.favoriteRows
        .map((row) => `<div class="list-row"><span><strong>${esc(row.tool_id)}</strong><small>${esc(row.tags || row.note || "Saved tool")}</small></span><button class="btn danger small" type="button" data-delete-favorite="${esc(row.tool_id)}">Remove</button></div>`)
        .join("");
      const taskRows = (tasksPayload.saved_tasks || [])
        .map((row) => `<div class="list-row"><span><strong>${esc(row.title)}</strong><small>Saved task</small></span><button class="btn secondary small" type="button" data-replay-task="${esc(row.task_id)}">Open</button><button class="btn danger small" type="button" data-delete-saved="${esc(row.task_id)}">Remove</button></div>`)
        .join("");
      const workflowRows = (workflowsPayload.workflows || [])
        .map((row) => `<div class="list-row"><span><strong>${esc(row.name)}</strong><small>${esc(row.task)}</small></span><button class="btn secondary small" type="button" data-run-workflow="${esc(row.task)}">Run</button><button class="btn danger small" type="button" data-delete-workflow="${esc(row.workflow_id)}">Remove</button></div>`)
        .join("");
      container.innerHTML =
        `<h3>Saved tools</h3>${favoriteRows || '<p class="small muted">No saved tools yet.</p>'}` +
        `<h3>Saved tasks</h3>${taskRows || '<p class="small muted">No saved tasks yet.</p>'}` +
        `<h3>Workflows</h3>${workflowRows || '<p class="small muted">No workflows yet.</p>'}`;
    })
    .catch((error) => {
      container.innerHTML = `<p class="small muted">Saved work unavailable: ${esc(error.message)}</p>`;
    });
}

async function platformLoadKeys() {
  const container = $("#settings-key-list");
  if (!container) return;
  try {
    const payload = await api("/api/api-keys");
    container.innerHTML = (payload.keys || [])
      .map((key) => `<div class="list-row"><span><strong>${esc(key.provider)}</strong><small>${esc(key.masked)} · updated ${formatDateTime(key.updated_at)}</small></span><button class="btn danger small" type="button" data-delete-key="${esc(key.provider)}">Remove</button></div>`)
      .join("") || '<p class="small muted pad-y-12">No saved credentials.</p>';
  } catch (error) {
    container.innerHTML = `<p class="small muted">Credentials unavailable: ${esc(error.message)}</p>`;
  }
}

function platformBindKeys() {
  $("#settings-key-list")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-delete-key]");
    if (!button) return;
    try {
      await api(`/api/api-keys/${encodeURIComponent(button.dataset.deleteKey)}`, { method: "DELETE" });
      await platformLoadKeys();
      toast("Credential removed.", "ok");
    } catch (error) {
      toast(`Could not remove credential: ${error.message}`, "bad");
    }
  });
}

async function platformRenderSettingsPage() {
  const workspaces = $("#settings-workspaces");
  if (workspaces) {
    const payload = await api("/api/workspaces");
    workspaces.innerHTML = (payload.workspaces || [])
      .map(
        (workspace) => `<div class="list-row"><span><strong>${esc(workspace.name)}</strong><small>${esc(workspace.role)}</small></span>${workspace.workspace_id === payload.active?.workspace_id ? '<span class="badge verified">Current</span>' : `<button class="btn secondary small" type="button" data-switch-workspace="${esc(workspace.workspace_id)}">Switch</button>`}</div>`
      )
      .join("");
  }
  await Promise.allSettled([platformLoadKeys(), platformRenderSavedWork()]);
  platformApplySavedSettings(platformState.me?.settings);
}

function platformMetric(label, value, detail) {
  return `<div class="metric-card"><span>${esc(label)}</span><strong>${esc(value)}</strong><small>${esc(detail)}</small></div>`;
}

async function platformRenderAnalytics() {
  const metrics = $("#analytics-metrics");
  const chart = $("#analytics-chart");
  const tools = $("#analytics-tools");
  const capabilities = $("#analytics-capabilities");
  try {
    const payload = await api("/api/analytics");
    const totals = payload.totals || {};
    if (metrics) {
      metrics.innerHTML =
        platformMetric("Tasks", totals.tasks ?? 0, "Recorded in this workspace") +
        platformMetric("Success rate", platformFormatPercent(totals.success_rate), `${totals.completed || 0} completed`) +
        platformMetric("Average time", `${Math.round(Number(totals.average_latency_ms || 0))} ms`, "Across recorded tasks") +
        (totals.latency_p95_ms != null
          ? platformMetric("p95 latency", `${Math.round(Number(totals.latency_p95_ms || 0))} ms`, "95th percentile of recorded tasks") +
            ""
          : "") +
        platformMetric("Needs attention", totals.failed ?? 0, "Partial or failed tasks");
    }
    const days = payload.by_day || [];
    if (chart) {
      const max = Math.max(1, ...days.map((day) => Number(day.tasks || 0)));
      const summary = days.map((day) => `${day.date}: ${day.tasks} task${day.tasks === 1 ? "" : "s"}`).join(". ");
      chart.innerHTML = days.length
        ? `<div class="chart-bars" role="img" aria-label="Tasks per day. ${esc(summary)}">${days
            .map(
              (day) => `<div class="chart-bar" aria-hidden="true"><span data-fill="${Math.max(6, Math.round((Number(day.tasks || 0) / max) * 120))}px" data-fill-prop="height" title="${esc(day.date)}: ${day.tasks} tasks"></span><small>${esc(day.date.slice(5))}</small></div>`
            )
            .join("")}</div><table class="sr-only"><caption>Tasks per day</caption><thead><tr><th>Date</th><th>Tasks</th></tr></thead><tbody>${days.map((day) => `<tr><td>${esc(day.date)}</td><td>${day.tasks}</td></tr>`).join("")}</tbody></table>`
        : `<div class="empty-panel compact"><strong>No activity yet</strong><p>Run a task to start the chart.</p></div>`;
    }
    const listMarkup = (rows, labelKey, valueKey) =>
      rows.length
        ? rows.map((row) => `<div class="list-row"><span><strong>${esc(row[labelKey])}</strong></span><span class="badge neutral">${row[valueKey]} task${row[valueKey] === 1 ? "" : "s"}</span></div>`).join("")
        : '<p class="small muted pad-y-12">No data yet.</p>';
    if (tools) tools.innerHTML = listMarkup(payload.top_tools || [], "tool_id", "tasks");
    if (capabilities) capabilities.innerHTML = listMarkup(payload.top_capabilities || [], "capability", "tasks");
  } catch (error) {
    if (chart) chart.innerHTML = `<div class="empty-panel compact"><strong>Analytics unavailable</strong><p>${esc(error.message)}</p></div>`;
  }
}

// Mirrors views/admin.js isAdmin(): /api/admin/* answers 401/403 for anyone
// else, and a failed request logs a console error, so non-admins must never
// fire those reads. platform.js is eager and cannot see the lazy view module.
function platformIsAdmin() {
  const me = platformState.me;
  if (!me || me.authenticated !== true) return false;
  const list = Array.isArray(me.workspaces) ? me.workspaces : [];
  const active = (me.workspace || {}).workspace_id;
  for (const row of list) {
    if (row && row.workspace_id === active) return String(row.role || "").toLowerCase() === "admin";
  }
  return false;
}

async function platformAdminLoad() {
  // Guests and non-admins see the locked panel from views/admin.js instead.
  if (!platformIsAdmin()) return;
  try {
    const [flags, overrides, webhooks, schedules, cache, audit] = await Promise.all([
      api("/api/admin/flags"),
      api("/api/admin/overrides"),
      api("/api/webhooks"),
      api("/api/schedules"),
      api("/api/cache"),
      api("/api/audit?limit=20"),
    ]);
    const flagsContainer = $("#admin-flags");
    if (flagsContainer) {
      flagsContainer.innerHTML = (flags.flags || [])
        .map(
          (flag) => `<label class="check-row"><input type="checkbox" data-admin-flag="${esc(flag.name)}" ${flag.enabled ? "checked" : ""}><span><strong>${esc(flag.name)}</strong><small>${esc(flag.description || "")}</small></span></label>`
        )
        .join("");
    }
    const overrideList = $("#admin-overrides");
    if (overrideList) {
      overrideList.innerHTML = (overrides.overrides || [])
        .map((row) => `<div class="list-row"><span><strong>${esc(row.tool_id)}</strong><small>${esc(row.field_name)} = ${esc(row.value)}</small></span></div>`)
        .join("") || '<p class="small muted pad-y-12">No overrides.</p>';
    }
    const webhookList = $("#admin-webhooks");
    if (webhookList) {
      webhookList.innerHTML = (webhooks.webhooks || [])
        .map((hook) => `<div class="list-row"><span><strong>${esc(hook.event)}</strong><small>${esc(hook.url)}</small></span><button class="btn danger small" type="button" data-delete-webhook="${esc(hook.webhook_id)}">Remove</button></div>`)
        .join("") || '<p class="small muted pad-y-12">No webhooks.</p>';
    }
    const scheduleList = $("#admin-schedules");
    if (scheduleList) {
      scheduleList.innerHTML = (schedules.schedules || [])
        .map((schedule) => `<div class="list-row"><span><strong>${esc(schedule.task)}</strong><small>${esc(schedule.cadence)} · next ${formatDateTime(schedule.next_run_at)}</small></span><button class="btn danger small" type="button" data-delete-schedule="${esc(schedule.schedule_id)}">Remove</button></div>`)
        .join("") || '<p class="small muted pad-y-12">No schedules.</p>';
    }
    const cacheContainer = $("#admin-cache");
    if (cacheContainer) {
      cacheContainer.innerHTML = `<p class="small muted">${cache.entries || 0} cached result${Number(cache.entries) === 1 ? "" : "s"}. Automatic expiry is ${cache.ttl_seconds || 0} seconds.</p>`;
    }
    const auditContainer = $("#admin-audit");
    if (auditContainer) {
      auditContainer.innerHTML = (audit.entries || [])
        .map((entry) => `<div class="list-row"><span><strong>${esc(entry.action)}</strong><small>${esc(entry.detail || "")}</small></span><small>${formatDateTime(entry.created_at)}</small></div>`)
        .join("") || '<p class="small muted pad-y-12">No audit entries yet.</p>';
    }
    const toolSelect = $("#admin-override-tool");
    if (toolSelect && !toolSelect.options.length) {
      const toolsPayload = state?.tools?.length ? { tools: state.tools } : await api("/api/tools");
      toolSelect.innerHTML = (toolsPayload.tools || []).map((tool) => `<option value="${esc(tool.id)}">${esc(tool.name)}</option>`).join("");
    }
  } catch (error) {
    toast(`Admin data unavailable: ${error.message}`, "bad");
  }
}

function platformBindAdmin() {
  $("#admin-refresh")?.addEventListener("click", platformAdminLoad);
  $("#admin-flags")?.addEventListener("change", async (event) => {
    const checkbox = event.target.closest("[data-admin-flag]");
    if (!checkbox) return;
    try {
      await api(`/api/admin/flags/${encodeURIComponent(checkbox.dataset.adminFlag)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: checkbox.checked }),
      });
      toast("Feature updated.", "ok");
    } catch (error) {
      checkbox.checked = !checkbox.checked;
      toast(`Could not update feature: ${error.message}`, "bad");
    }
  });
  $("#admin-override-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/admin/overrides", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tool_id: $("#admin-override-tool")?.value,
          field_name: $("#admin-override-field")?.value,
          value: $("#admin-override-value")?.value,
        }),
      });
      toast("Override saved.", "ok");
      await platformAdminLoad();
    } catch (error) {
      toast(`Could not save override: ${error.message}`, "bad");
    }
  });
  $("#admin-webhook-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/webhooks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: $("#admin-webhook-url")?.value,
          event: $("#admin-webhook-event")?.value,
        }),
      });
      toast("Webhook added.", "ok");
      await platformAdminLoad();
    } catch (error) {
      toast(`Could not add webhook: ${error.message}`, "bad");
    }
  });
  $("#admin-schedule-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/schedules", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task: $("#admin-schedule-task")?.value,
          cadence: $("#admin-schedule-cadence")?.value,
        }),
      });
      toast("Schedule added.", "ok");
      await platformAdminLoad();
    } catch (error) {
      toast(`Could not add schedule: ${error.message}`, "bad");
    }
  });
  $("#admin-run-due")?.addEventListener("click", async () => {
    try {
      const payload = await api("/api/schedules/run-due", { method: "POST" });
      toast(`Ran ${payload.ran?.length || 0} scheduled task${payload.ran?.length === 1 ? "" : "s"}.`, "ok");
      await platformAdminLoad();
    } catch (error) {
      toast(`Could not run schedules: ${error.message}`, "bad");
    }
  });
  $("#admin-clear-cache")?.addEventListener("click", () => {
    platformConfirm("Clear cached results?", "New tasks will run fresh. This does not delete tasks, files or saved work.", async () => {
      try {
        const payload = await api("/api/cache", { method: "DELETE" });
        toast(`Cleared ${payload.cleared || 0} cached result${payload.cleared === 1 ? "" : "s"}.`, "ok");
        await platformAdminLoad();
      } catch (error) {
        toast(`Could not clear cache: ${error.message}`, "bad");
      }
    });
  });
  document.querySelector(".admin-page")?.addEventListener("click", async (event) => {
    const webhook = event.target.closest("[data-delete-webhook]");
    const schedule = event.target.closest("[data-delete-schedule]");
    try {
      if (webhook) {
        await api(`/api/webhooks/${encodeURIComponent(webhook.dataset.deleteWebhook)}`, { method: "DELETE" });
        await platformAdminLoad();
      } else if (schedule) {
        await api(`/api/schedules/${encodeURIComponent(schedule.dataset.deleteSchedule)}`, { method: "DELETE" });
        await platformAdminLoad();
      }
    } catch (error) {
      toast(`Could not remove item: ${error.message}`, "bad");
    }
  });
}

function platformConfirm(title, copy, action) {
  const titleElement = $("#confirm-title");
  const copyElement = $("#confirm-copy");
  if (titleElement) titleElement.textContent = title;
  if (copyElement) copyElement.textContent = copy;
  platformState.confirmAction = action;
  openModal("confirm-modal");
}

function platformBindConfirm() {
  $("#confirm-action")?.addEventListener("click", async () => {
    const action = platformState.confirmAction;
    platformState.confirmAction = null;
    closeModal($("#confirm-modal"));
    if (action) await action();
  });
}

function platformBindDocumentDelete() {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("#document-delete");
    if (!button) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    platformConfirm(
      "Remove this file?",
      "The file and its extracted text will be removed from this workspace. You can upload it again later.",
      async () => {
        if (typeof deleteDocument === "function") await deleteDocument();
      }
    );
  }, true);
}

function platformBindDocuments() {
  platformBindDocumentDelete();
  const zone = $("#document-dropzone");
  const input = $("#document-file");
  const form = $("#upload-form");
  if (!zone || !input || !form) return;
  ["dragenter", "dragover"].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add("is-dragging");
    })
  );
  ["dragleave", "drop"].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.remove("is-dragging");
    })
  );
  zone.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (!file) return;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
    form.requestSubmit();
  });
  input.addEventListener("change", () => {
    const label = zone.querySelector("strong");
    if (label && input.files?.[0]) label.textContent = input.files[0].name;
  });
  form.addEventListener("submit", () => {
    const bar = $("#upload-progress");
    const fill = bar?.querySelector("span");
    if (!bar || !fill) return;
    bar.classList.remove("hidden", "is-done");
    bar.setAttribute("aria-valuenow", "15");
    fill.style.width = "15%";
    window.clearInterval(platformState.uploadTimer);
    let progress = 15;
    platformState.uploadTimer = window.setInterval(() => {
      progress = Math.min(85, progress + 9);
      fill.style.width = `${progress}%`;
      bar.setAttribute("aria-valuenow", String(progress));
    }, 220);
  });
  const result = $("#upload-result");
  if (result) {
    new MutationObserver(() => {
      if (result.classList.contains("hidden")) return;
      window.clearInterval(platformState.uploadTimer);
      const bar = $("#upload-progress");
      const fill = bar?.querySelector("span");
      if (fill) fill.style.width = "100%";
      if (bar) bar.setAttribute("aria-valuenow", "100");
      window.setTimeout(() => {
        const label = $("#document-dropzone")?.querySelector("strong");
        if (label) label.textContent = "Drop a file here or choose one";
        if (input) input.value = "";
      }, 900);
    }).observe(result, { attributes: true, attributeFilter: ["class"] });
  }
}

const PLATFORM_TOUR = [
  { title: "Ask in your own words", copy: "No menus or tool names needed. Describe the outcome and press Get answer." },
  { title: "See why the answer is trustworthy", copy: "Open How this was calculated to see each tool, input and check used for the answer." },
  { title: "Keep what matters", copy: "Save a task or workflow, then replay it later. Everything stays in your workspace." },
];

function platformShowTour(step = 0) {
  platformState.tourStep = step;
  const tour = $("#tour");
  if (!tour) return;
  tour.classList.remove("hidden");
  $("#tour-step").textContent = `Step ${step + 1} of ${PLATFORM_TOUR.length}`;
  $("#tour-title").textContent = PLATFORM_TOUR[step].title;
  $("#tour-copy").textContent = PLATFORM_TOUR[step].copy;
  $("#tour-next").textContent = step === PLATFORM_TOUR.length - 1 ? "Start asking" : "Next";
  $("#tour-next")?.focus();
}

function platformCloseTour() {
  $("#tour")?.classList.add("hidden");
  try {
    localStorage.setItem("agent-bazaar-tour-done", "1");
  } catch (error) {}
}

function platformBindTour() {
  if (document.body.dataset.page !== "dashboard") return;
  let seen = false;
  try {
    seen = localStorage.getItem("agent-bazaar-tour-done") === "1";
  } catch (error) {}
  if (!seen) window.setTimeout(() => platformShowTour(0), 900);
  $("#tour-next")?.addEventListener("click", () => {
    if (platformState.tourStep >= PLATFORM_TOUR.length - 1) {
      platformCloseTour();
      $("#task-input")?.focus();
      return;
    }
    platformShowTour(platformState.tourStep + 1);
  });
  $("#tour-skip")?.addEventListener("click", platformCloseTour);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("#tour")?.classList.contains("hidden")) platformCloseTour();
  });
}

function platformBindSwipe() {
  let startX = 0;
  let startY = 0;
  let startedAtEdge = false;
  document.addEventListener(
    "touchstart",
    (event) => {
      const touch = event.touches[0];
      startX = touch.clientX;
      startY = touch.clientY;
      startedAtEdge = startX < 32;
    },
    { passive: true }
  );
  document.addEventListener(
    "touchend",
    (event) => {
      const touch = event.changedTouches[0];
      const deltaX = touch.clientX - startX;
      const deltaY = Math.abs(touch.clientY - startY);
      if (deltaY > 60 || Math.abs(deltaX) < 70) return;
      if (startedAtEdge && deltaX > 0 && !document.body.classList.contains("sidebar-open")) {
        $("#mobile-menu")?.click();
      } else if (deltaX < 0 && document.body.classList.contains("sidebar-open")) {
        $("#mobile-menu")?.click();
      }
    },
    { passive: true }
  );
}

function platformShowErrorBoundary(error) {
  const main = $("#console-content");
  if (!main) return;
  main.innerHTML = `<div class="error-boundary" role="alert">
    <div class="empty-panel">
      <svg><use href="#i-alert"></use></svg>
      <strong>Something went wrong</strong>
      <p>We could not finish loading this page. You can refresh or return to the start.</p>
      <div class="task-actions">
        <button class="btn primary" type="button" id="error-boundary-reload">Refresh page</button>
        <a class="btn secondary" href="/dashboard">Go to start</a>
      </div>
      <details class="calc-details"><summary>Technical details</summary><div>${esc(error?.message || error || "Unknown error")}</div></details>
    </div>
  </div>`;
  $("#error-boundary-reload")?.addEventListener("click", () => window.location.reload());
}

function platformRouteFocus() {
  if (!document.referrer.startsWith(window.location.origin)) return;
  const main = $("#console-content");
  if (!main) return;
  main.setAttribute("tabindex", "-1");
  main.focus({ preventScroll: true });
}

function platformRunFromQuery() {
  const params = new URLSearchParams(window.location.search);
  const taskId = params.get("task");
  const task = params.get("run");
  if (taskId) {
    window.setTimeout(() => loadTask(taskId), 250);
  } else if (task) {
    window.setTimeout(() => runTask(task), 350);
  }
}

function platformBindPwa() {
  const button = $("#install-app");
  const ready = $("#install-ready");
  const hint = $("#install-hint");
  const standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  if (standalone) {
    button?.classList.add("hidden");
    ready?.classList.remove("hidden");
    if (hint) hint.textContent = "Agent Bazaar is installed on this device.";
  }
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    platformState.installPrompt = event;
    if (button && !standalone) button.hidden = false;
  });
  button?.addEventListener("click", async () => {
    const prompt = platformState.installPrompt;
    if (!prompt) {
      toast("Use your browser menu and choose Install app.", "info");
      return;
    }
    prompt.prompt();
    const choice = await prompt.userChoice.catch(() => ({ outcome: "dismissed" }));
    if (choice.outcome === "accepted") {
      ready?.classList.remove("hidden");
      button.hidden = true;
      if (hint) hint.textContent = "Agent Bazaar is installed on this device.";
    }
    platformState.installPrompt = null;
  });
  window.addEventListener("appinstalled", () => {
    ready?.classList.remove("hidden");
    if (button) button.hidden = true;
  });
  if ("serviceWorker" in navigator && window.location.protocol.startsWith("http")) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
}

function platformBindGlobal() {
  platformBindTheme();
  platformBindWorkspace();
  platformBindAuth();
  platformBindRecent();
  platformBindResult();
  platformBindShare();
  platformBindMarketplace();
  platformBindKeys();
  platformBindAdmin();
  platformBindConfirm();
  platformBindDocuments();
  platformBindTour();
  platformBindSwipe();
  platformBindPwa();
  document.addEventListener("platform:notifications", platformOpenNotifications);
  $("#mark-notifications-read")?.addEventListener("click", platformMarkNotificationsRead);
}

window.addEventListener("error", (event) => {
  platformShowErrorBoundary(event.error || event.message);
});

window.addEventListener("unhandledrejection", (event) => {
  platformShowErrorBoundary(event.reason);
});

async function platformBootstrap() {
  try {
    platformBindGlobal();
    await platformLoadMe();
    platformRouteFocus();
    const page = document.body.dataset.page;
    if (page === "dashboard") {
      await Promise.allSettled([platformLoadRecent(), platformRunFromQuery()]);
      if (typeof state !== "undefined" && state.result) {
        platformTaskActions();
        platformRenderCalculation();
      }
    }
    if (page === "settings") await platformRenderSettingsPage();
    if (page === "analytics") await platformRenderAnalytics();
    if (page === "admin") await platformAdminLoad();
    if (page === "tasks") await platformInitTasks();
  } catch (error) {
    platformShowErrorBoundary(error);
  }
}

async function platformInitTasks() {
  const form = $("#tasks-form");
  if (!form) return;
  const input = $("#tasks-input");
  const status = $("#tasks-status");
  const button = $("#tasks-run-button");
  const options = $("#tasks-context-options");
  const say = (html, cls) => {
    status.innerHTML = html;
    status.className = `inline-result ${cls}`.trim();
    status.classList.remove("hidden");
  };
  try {
    const { documents = [] } = await api("/api/documents");
    if (options) {
      options.innerHTML = documents.length
        ? documents.map((d) => `<label class="check"><input type="checkbox" value="${esc(d.document_id)}"> <span>${esc(d.name)}</span></label>`).join("")
        : `<span class="small muted">No workspace documents yet.</span>`;
    }
  } catch {
    if (options) options.innerHTML = `<span class="small muted">Workspace documents unavailable.</span>`;
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const task = String(input?.value || "").trim();
    if (task.length < 3) return say("Enter a task of at least 3 characters.", "bad");
    const document_ids = options ? [...options.querySelectorAll("input[type=checkbox]:checked")].map((b) => b.value) : [];
    if (button) button.disabled = true;
    say("Running task…", "neutral");
    try {
      const result = await api("/api/tasks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task, document_ids }) });
      say(`Task <code>${esc(result.task_id)}</code> returned <strong>${esc(result.status)}</strong>. Opening execution detail…`, result.status === "completed" ? "ok" : "neutral");
      window.location.href = `/dashboard?task=${encodeURIComponent(result.task_id)}`; // execution detail; understanding/plan only if present
    } catch (error) {
      say(`Couldn't run that task: ${esc(error.message)}`, "bad");
      if (button) button.disabled = false;
    }
  });
}

document.addEventListener("DOMContentLoaded", platformBootstrap);

function renderTrustDetail(payload) {
  const container = $("#trust-detail");
  const badge = $("#trust-replay-badge");
  if (!container) return;
  if (!payload) {
    container.innerHTML = `<div class="empty-state inline"><strong>No provider selected</strong><p>Choose a provider to inspect its signals and replay consistency.</p></div>`;
    if (badge) {
      badge.className = "badge neutral";
      badge.textContent = "—";
    }
    return;
  }
  const stateRow = payload.state || {};
  const history = payload.history || [];
  const replay = payload.replay || {};
  if (badge) {
    badge.className = `badge ${replay.matches ? "supported" : "contradicted"}`;
    badge.innerHTML = `${icon(replay.matches ? "check" : "alert")}${replay.matches ? "Replay matches" : "Replay differs"}`;
  }
  container.innerHTML = `
    <div class="trust-detail-grid">
      <div><span>Current score</span><strong>${formatTrust(stateRow.score)}</strong></div>
      <div><span>Observed calls</span><strong>${Number(stateRow.calls || 0)}</strong></div>
      <div><span>Probes</span><strong>${Number(stateRow.probes || 0)}</strong></div>
      <div><span>Contradictions</span><strong>${Number(stateRow.contradictions || 0)}</strong></div>
    </div>
    <div class="replay-line ${replay.matches ? "" : "bad"}">
      ${icon(replay.matches ? "check-circle" : "alert")}
      <span>Replayed ${formatTrust(replay.replayed_score)} from ${replay.updates || 0} update${replay.updates === 1 ? "" : "s"} (${formatNumber(replay.replayed_successes || 0, 2)} success / ${formatNumber(replay.replayed_failures || 0, 2)} failure weight). ${replay.matches ? "Ledger and live state agree." : "Ledger replay does not match the live score."}</span>
    </div>
    ${
      history.length
        ? `<div class="trust-history">${history
            .slice(0, 12)
            .map(
              (row) => `<div class="trust-history-row">
                <time>${formatDateTime(row.created_at)}</time>
                <span><strong>${esc(row.signal || "signal")}</strong> · ${row.success ? "success" : "failure"} · weight ${formatNumber(row.weight || 0, 2)} · ${esc(row.source || "")}</span>
                <strong>${formatTrust(row.score)}</strong>
              </div>`
            )
            .join("")}</div>`
        : emptyMarkup("No trust signals yet", "This provider has no recorded execution or probe evidence. Its score is the default prior, not an observation.", "clock")
    }`;
}

async function loadTrustDetail(providerId) {
  const container = $("#trust-detail");
  const badge = $("#trust-replay-badge");
  if (!providerId) {
    state.trustProvider = "";
    renderTrustDetail(null);
    return;
  }
  state.trustProvider = providerId;
  if (container) container.innerHTML = `<div class="loading-line">${icon("loader")}Loading trust history for ${esc(providerId)}…</div>`;
  if (badge) {
    badge.className = "badge neutral";
    badge.textContent = "…";
  }
  try {
    const payload = await api(`/api/trust/${encodeURIComponent(providerId)}`);
    renderTrustDetail(payload);
  } catch (error) {
    if (container) container.innerHTML = noticeMarkup("error", "Trust history unavailable.", error.message);
    if (badge) {
      badge.className = "badge contradicted";
      badge.textContent = "offline";
    }
  }
}

function workflowDag(nodes, nameOf) {
  const list = Array.isArray(nodes) ? nodes : [];
  if (!list.length) return `<p class="small muted">No steps.</p>`;
  const H = 50, W = 210, PAD = 8;
  const nid = (n) => (typeof n?.id === "string" ? n.id : "");
  const y = Object.fromEntries(list.filter((n) => nid(n)).map((n, i) => [nid(n), PAD + i * H]));
  const edges = list.flatMap((n) => (Array.isArray(n?.depends_on) ? n.depends_on : []).filter((d) => typeof d === "string").map((d) => d in y && nid(n) in y ? `<path class="wf-edge" d="M34 ${y[d] + 18} C 18 ${y[d] + 18}, 18 ${y[nid(n)] + 18}, 34 ${y[nid(n)] + 18}"/>` : "")).join("");
  const shapes = list.map((n) => `<g class="wf-node" tabindex="0" aria-label="Step ${esc(nid(n))}: ${esc(nameOf(n?.installation_id))}"><rect x="34" y="${y[nid(n)] ?? PAD}" width="${W - 42}" height="36" rx="8"/><text x="42" y="${(y[nid(n)] ?? PAD) + 23}">${esc(nameOf(n?.installation_id))}</text></g>`).join("");
  const fallback = list.map((n) => `<li>${esc(nid(n))} — ${esc(nameOf(n?.installation_id))}; ${(Array.isArray(n?.depends_on) ? n.depends_on : []).length ? `needs ${(n.depends_on || []).map(esc).join(", ")}` : "starts"}</li>`).join("");
  return `<figure class="workflow-dag" aria-label="Workflow graph"><svg viewBox="0 0 ${W} ${PAD * 2 + list.length * H}" width="100%">${edges}${shapes}</svg><ol class="wf-list">${fallback}</ol></figure>`;
}

// Live gateway events over SSE: presence, jobs and messages published by the
// gateway hub are re-dispatched as `gateway:event` CustomEvents so views can
// animate real backend activity (never simulated activity).
(function () {
  function connectGatewayEvents() {
    if (document.body.dataset.authenticated !== "true") return;
    if (typeof EventSource === "undefined") return;
    var source = new EventSource("/api/gateway/events");
    source.onmessage = function (ev) {
      try {
        var detail = JSON.parse(ev.data);
        document.dispatchEvent(new CustomEvent("gateway:event", { detail: detail }));
      } catch (err) {
        /* ignore malformed frames */
      }
    };
    source.onerror = function () {
      document.dispatchEvent(new CustomEvent("gateway:events-down"));
    };
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", connectGatewayEvents);
  } else {
    connectGatewayEvents();
  }
})();
