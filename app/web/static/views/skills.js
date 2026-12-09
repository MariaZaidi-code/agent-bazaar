(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    (root.AbzViews = root.AbzViews || {}).skills = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function esc(value) {
    var utils = globalThis.ABUtils;
    if (utils && typeof utils.escapeHtml === "function") return utils.escapeHtml(value);
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function authenticated() { return document.body.dataset.authenticated === "true"; }

  function skillCard(skill) {
    var tags = Array.isArray(skill.tags) ? skill.tags : [];
    var id = esc(skill.skill_id || "");
    var vis = String(skill.visibility || "private");
    return (
      '<article class="agent-product-card">' +
      '<div class="agent-card-top"><span class="agent-icon-chip"><svg><use href="#i-layers"></use></svg></span>' +
      '<span class="badge ' + (vis === "public" ? "supported" : "neutral") + '">' + esc(vis) + "</span></div>" +
      "<h2>" + esc(skill.name) + "</h2>" +
      '<p class="agent-card-meta">' + esc(skill.category || "custom") + " · v" + esc(skill.version || "1.0.0") + "</p>" +
      "<p>" + esc(skill.summary || "") + "</p>" +
      (tags.length ? '<div class="tag-row">' + tags.map(function (tag) { return '<span class="tag">' + esc(tag) + "</span>"; }).join("") + "</div>" : "") +
      '<div class="agent-card-actions">' +
      '<button class="btn primary" type="button" data-skill-install="' + id + '" data-version="' + esc(skill.version || "") + '">Install</button>' +
      '<button class="btn secondary" type="button" data-skill-create-agent="' + id + '">Create agent draft</button>' +
      "</div></article>"
    );
  }

  function installedRow(item) {
    var id = esc(item.installation_id || "");
    var on = Boolean(item.enabled);
    return (
      '<article class="agent-product-card">' +
      '<div class="agent-meta">Skill · v' + esc(item.version || "") + (on ? " · enabled" : " · disabled") + "</div>" +
      "<h2>" + esc(item.name) + "</h2>" +
      "<p>" + esc(item.summary || "") + "</p>" +
      '<div class="agent-card-actions">' +
      '<button class="btn secondary" type="button" data-skill-upgrade="' + esc(item.skill_id || "") + '">Upgrade to latest</button>' +
      '<button class="btn secondary" type="button" data-skill-toggle="' + id + '" data-enabled="' + (on ? "true" : "false") + '">' +
      (on ? "Disable" : "Enable") + "</button>" +
      '<button class="btn secondary" type="button" data-skill-uninstall="' + id + '">Remove</button>' +
      "</div></article>"
    );
  }

  var SHELL =
    '<div class="catalogue-search">' +
    '<form id="skill-search-form" class="market-controls catalogue-search-form" role="search"><label class="search-field">' +
    '<svg><use href="#i-search"></use></svg><input id="skill-search" type="search" placeholder="Find a skill, capability, or use case…" maxlength="300" aria-label="Search skills"></label>' +
    '<button class="btn secondary" type="submit">Search</button></form>' +
    '<span class="catalogue-count" id="skills-count">— packages</span></div>' +
    '<div class="catalogue-layout">' +
    '<aside class="panel catalogue-filters"><div class="panel-head"><div><h2>Refine catalogue</h2></div></div>' +
    '<div class="panel-body">' +
    '<label class="control-field"><span>Category</span><select id="skill-filter-category" aria-label="Filter by category"><option value="all">All categories</option></select></label>' +
    '<label class="control-field"><span>Tag</span><select id="skill-filter-tag" aria-label="Filter by tag"><option value="all">All tags</option></select></label>' +
    '<button class="btn secondary" type="button" id="skill-filters-reset">Reset filters</button>' +
    "</div></aside>" +
    '<div class="catalogue-main">' +
    '<div class="page-tabs" role="group" aria-label="Skills view">' +
    '<button class="filter-chip is-active" type="button" data-skills-tab="explore" aria-pressed="true">Explore</button>' +
    '<button class="filter-chip" type="button" data-skills-tab="installed" aria-pressed="false">Installed</button>' +
    "</div>" +
    '<div class="catalogue-toolbar"><strong id="skills-total">— skills</strong>' +
    '<label class="select-button"><select id="skill-sort" aria-label="Sort skills"><option value="name">Name A–Z</option><option value="newest">Newest first</option></select></label></div>' +
    '<div id="skills-list" class="agent-product-grid catalogue-grid"><p class="small muted">Loading skills…</p></div>' +
    '<div id="skills-installed" class="agent-product-grid catalogue-grid" hidden></div>' +
    "</div></div>" +
    '<article class="panel" id="skill-create-panel" hidden>' +
    '<div class="panel-head"><div><h2>Create a skill</h2><p>Publish a reusable skill to this workspace.</p></div></div>' +
    '<div class="panel-body">' +
    '<form class="agent-create-form" id="skill-create-form">' +
    "<label>Name <input name=\"name\" required maxlength=\"120\" placeholder=\"e.g. Concise research summary\"></label>" +
    "<label>What does it do? <input name=\"summary\" maxlength=\"500\" placeholder=\"Short summary\"></label>" +
    "<label>Instructions <textarea name=\"instructions\" required rows=\"4\" maxlength=\"20000\" placeholder=\"Instructions this skill injects into an agent\"></textarea></label>" +
    "<label>Category <input name=\"category\" maxlength=\"60\" value=\"custom\"></label>" +
    "<label>Tags (comma separated) <input name=\"tags\" maxlength=\"300\" placeholder=\"research, summary\"></label>" +
    "<label>Required services (comma separated ids) <input name=\"capabilities\" maxlength=\"600\" placeholder=\"Optional service ids\"></label>" +
    '<label>Version <input name="version" value="1.0.0" pattern="[0-9]+\.[0-9]+\.[0-9]+.*" maxlength="32"></label>' +
    '<label>Visibility <select name="visibility"><option value="private">Private</option><option value="workspace">Workspace</option><option value="public">Public</option></select></label>' +
    '<button class="btn primary" type="submit">Publish skill</button>' +
    '<div class="agent-run-result small" id="skill-message" role="status"></div>' +
    "</form></div></article>";

  var allSkills = [];
  var allInstalled = [];
  var skillFilters = { category: "all", tag: "all", tab: "explore", sort: "name" };

  function applySkillFilters() {
    var listBox = document.getElementById("skills-list");
    var installedBox = document.getElementById("skills-installed");
    if (!listBox) return;
    var list = allSkills.filter(function (skill) {
      if (skillFilters.category !== "all" && String(skill.category || "") !== skillFilters.category) return false;
      if (skillFilters.tag !== "all" && (skill.tags || []).indexOf(skillFilters.tag) < 0) return false;
      return true;
    });
    list = list.slice().sort(function (x, y) {
      if (skillFilters.sort === "newest") return String(y.created_at || "").localeCompare(String(x.created_at || ""));
      return String(x.name || "").localeCompare(String(y.name || ""));
    });
    listBox.innerHTML = list.length
      ? list.map(skillCard).join("")
      : '<p class="small muted">No matching skills yet.</p>';
    if (installedBox) {
      installedBox.innerHTML = allInstalled.length
        ? allInstalled.map(installedRow).join("")
        : '<p class="small muted">No skills installed yet.</p>';
      installedBox.hidden = skillFilters.tab !== "installed";
    }
    listBox.hidden = skillFilters.tab === "installed";
    var total = document.getElementById("skills-total");
    if (total) {
      total.textContent = skillFilters.tab === "installed"
        ? allInstalled.length + (allInstalled.length === 1 ? " installed skill" : " installed skills")
        : list.length + (list.length === 1 ? " skill" : " skills");
    }
    var count = document.getElementById("skills-count");
    if (count) count.textContent = String(allSkills.length).padStart(2, "0") + " packages";
  }

  function populateSkillFilters() {
    var cat = document.getElementById("skill-filter-category");
    var tag = document.getElementById("skill-filter-tag");
    if (cat) {
      var cats = [];
      allSkills.forEach(function (s) {
        var c = String(s.category || "");
        if (c && cats.indexOf(c) < 0) cats.push(c);
      });
      cats.sort();
      cat.innerHTML = '<option value="all">All categories</option>' + cats.map(function (c) {
        return '<option value="' + esc(c) + '">' + esc(c) + "</option>";
      }).join("");
    }
    if (tag) {
      var tags = [];
      allSkills.forEach(function (s) {
        (s.tags || []).forEach(function (tg) {
          if (tags.indexOf(tg) < 0) tags.push(tg);
        });
      });
      tags.sort();
      tag.innerHTML = '<option value="all">All tags</option>' + tags.map(function (tg) {
        return '<option value="' + esc(tg) + '">' + esc(tg) + "</option>";
      }).join("");
    }
  }

  async function renderLists(query) {
    var listBox = document.getElementById("skills-list");
    var installedBox = document.getElementById("skills-installed");
    if (!listBox) return;
    try {
      var params = query ? "?q=" + encodeURIComponent(query) : "";
      var data = await api("/api/skills" + params);
      allSkills = data.skills || [];
      populateSkillFilters();
    } catch (error) {
      allSkills = [];
      listBox.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
    }
    if (installedBox && authenticated()) {
      try {
        var installedData = await api("/api/skills/installed");
        allInstalled = installedData.installed || [];
      } catch (error) {
        allInstalled = [];
        installedBox.innerHTML = '<p class="small muted">' + esc(error.message) + "</p>";
      }
    } else if (installedBox) {
      installedBox.innerHTML = '<p class="small muted">Sign in to install and manage skills.</p>';
    }
    applySkillFilters();
  }

  async function action(request, okMessage, output) {
    try {
      await request();
      if (output) output.textContent = okMessage;
      await renderLists(currentQuery());
    } catch (error) {
      if (output) output.textContent = error.message;
      else throw error;
    }
  }

  function currentQuery() {
    var input = document.getElementById("skill-search");
    return input ? input.value.trim() : "";
  }

  function init() {
    var app = document.getElementById("skills-app");
    if (!app) return;
    if (!authenticated()) {
      app.innerHTML = SHELL;
      var guestPanel = document.getElementById("skill-create-panel");
      if (guestPanel) guestPanel.remove();
      var guestToggle = document.getElementById("skills-my-toggle");
      if (guestToggle) guestToggle.remove();
      document.querySelectorAll("[data-skills-tab]").forEach(function (tab) {
        tab.addEventListener("click", function () {
          skillFilters.tab = tab.getAttribute("data-skills-tab");
          document.querySelectorAll("[data-skills-tab]").forEach(function (other) {
            var on = other === tab;
            other.classList.toggle("is-active", on);
            other.setAttribute("aria-pressed", String(on));
          });
          applySkillFilters();
        });
      });
      var guestSearch = document.getElementById("skill-search-form");
      if (guestSearch) guestSearch.addEventListener("submit", function (event) {
        event.preventDefault();
        renderLists(currentQuery());
      });
      var guestCat = document.getElementById("skill-filter-category");
      if (guestCat) guestCat.addEventListener("change", function () { skillFilters.category = guestCat.value; applySkillFilters(); });
      var guestTag = document.getElementById("skill-filter-tag");
      if (guestTag) guestTag.addEventListener("change", function () { skillFilters.tag = guestTag.value; applySkillFilters(); });
      var guestSort = document.getElementById("skill-sort");
      if (guestSort) guestSort.addEventListener("change", function () { skillFilters.sort = guestSort.value; applySkillFilters(); });
      var guestReset = document.getElementById("skill-filters-reset");
      if (guestReset) guestReset.addEventListener("click", function () {
        skillFilters.category = "all";
        skillFilters.tag = "all";
        if (guestCat) guestCat.value = "all";
        if (guestTag) guestTag.value = "all";
        applySkillFilters();
      });
      app.addEventListener("click", function (event) {
        var open = event.target.closest("[data-open-modal]");
        if (open && typeof globalThis.openModal === "function") globalThis.openModal(open.getAttribute("data-open-modal"));
      });
      renderLists();
      return;
    }

    app.innerHTML = SHELL;
    document.querySelectorAll("[data-skills-tab]").forEach(function (tab) {
      tab.addEventListener("click", function () {
        skillFilters.tab = tab.getAttribute("data-skills-tab");
        document.querySelectorAll("[data-skills-tab]").forEach(function (other) {
          var on = other === tab;
          other.classList.toggle("is-active", on);
          other.setAttribute("aria-pressed", String(on));
        });
        applySkillFilters();
      });
    });
    var skillCat = document.getElementById("skill-filter-category");
    if (skillCat) skillCat.addEventListener("change", function () { skillFilters.category = skillCat.value; applySkillFilters(); });
    var skillTag = document.getElementById("skill-filter-tag");
    if (skillTag) skillTag.addEventListener("change", function () { skillFilters.tag = skillTag.value; applySkillFilters(); });
    var skillSort = document.getElementById("skill-sort");
    if (skillSort) skillSort.addEventListener("change", function () { skillFilters.sort = skillSort.value; applySkillFilters(); });
    var skillReset = document.getElementById("skill-filters-reset");
    if (skillReset) skillReset.addEventListener("click", function () {
      skillFilters.category = "all";
      skillFilters.tag = "all";
      if (skillCat) skillCat.value = "all";
      if (skillTag) skillTag.value = "all";
      applySkillFilters();
    });
    renderLists();

    var skillsToggle = document.getElementById("skills-my-toggle");
    var createPanel = document.getElementById("skill-create-panel");
    if (skillsToggle && createPanel) {
      skillsToggle.addEventListener("click", function () {
        createPanel.hidden = !createPanel.hidden;
        if (!createPanel.hidden) createPanel.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }

    document.getElementById("skill-create-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      var form = event.currentTarget;
      var output = document.getElementById("skill-message");
      var tags = String(form.elements.tags.value || "").split(",").map(function (t) { return t.trim(); }).filter(Boolean);
      var caps = String(form.elements.capabilities.value || "").split(",").map(function (t) { return t.trim(); }).filter(Boolean);
      await action(
        function () {
          return api("/api/skills", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              name: form.elements.name.value,
              instructions: form.elements.instructions.value,
              summary: form.elements.summary.value,
              category: form.elements.category.value || "custom",
              tags: tags,
              capabilities: caps,
              version: form.elements.version.value || "1.0.0",
              visibility: form.elements.visibility.value || "private",
            }),
          });
        },
        "Skill published.",
        output
      );
      form.reset();
      if (form.elements.version) form.elements.version.value = "1.0.0";
    });

    document.getElementById("skill-search-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      await renderLists(currentQuery());
    });

    app.addEventListener("click", async function (event) {
      var output = document.getElementById("skill-message");
      var install = event.target.closest("[data-skill-install]");
      if (install) {
        await action(
          function () {
            return api("/api/skills/" + encodeURIComponent(install.getAttribute("data-skill-install")) + "/install", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ version: install.getAttribute("data-version") || "" }),
            });
          },
          "Skill installed.",
          output
        );
        return;
      }
      var createAgent = event.target.closest("[data-skill-create-agent]");
      if (createAgent) {
        var id = createAgent.getAttribute("data-skill-create-agent");
        try {
          var created = await api("/api/skills/" + encodeURIComponent(id) + "/create-agent", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({}),
          });
          if (output) output.textContent = "Agent draft created: " + ((created.agent || {}).name || id);
        } catch (error) { if (output) output.textContent = error.message; }
        return;
      }
      var upgrade = event.target.closest("[data-skill-upgrade]");
      if (upgrade) {
        await action(
          function () {
            return api("/api/skills/" + encodeURIComponent(upgrade.getAttribute("data-skill-upgrade")) + "/upgrade", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ version: "" }),
            });
          },
          "Skill upgraded.",
          output
        );
        return;
      }
      var toggle = event.target.closest("[data-skill-toggle]");
      if (toggle) {
        var enabled = toggle.getAttribute("data-enabled") !== "true";
        await action(
          function () {
            return api("/api/skills/installations/" + encodeURIComponent(toggle.getAttribute("data-skill-toggle")), {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ enabled: enabled }),
            });
          },
          enabled ? "Skill enabled." : "Skill disabled.",
          output
        );
        return;
      }
      var remove = event.target.closest("[data-skill-uninstall]");
      if (remove) {
        await action(
          function () {
            return api("/api/skills/installations/" + encodeURIComponent(remove.getAttribute("data-skill-uninstall")), {
              method: "DELETE",
            });
          },
          "Skill removed.",
          output
        );
      }
    });
  }

  return { init: init, renderLists: renderLists };
});
