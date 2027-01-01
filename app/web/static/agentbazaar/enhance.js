/* Answer intelligence layer: structured insights, sources, confidence,
   share/export, schedule, save-as-workflow, repaired retry and mode compare.
   Every value comes from real persisted executions through the API. */
(() => {
  const API = (window.AGENTBAZAAR_API_BASE || '').replace(/\/$/, '');
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const csrf = () => { const m = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/); return m ? decodeURIComponent(m[1]) : ''; };
  const cache = new Map();
  const MAX_CACHE = 40;

  function toast(msg, error = false) {
    const host = $('#toast-region');
    if (!host) return;
    const node = document.createElement('div');
    node.className = 'toast' + (error ? ' error' : '');
    node.textContent = msg;
    host.append(node);
    setTimeout(() => node.remove(), 3600);
  }

  async function api(path, options = {}) {
    const method = options.method || 'GET';
    const headers = { Accept: 'application/json', ...(options.headers || {}) };
    if (method !== 'GET') { headers['Content-Type'] = 'application/json'; headers['X-CSRF-Token'] = csrf(); }
    const r = await fetch(API + path, { method, credentials: 'same-origin', headers, body: options.body ? JSON.stringify(options.body) : undefined });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const d = data.detail;
      throw new Error(typeof d === 'string' ? d : (d && d.message ? d.message + (d.errors ? ': ' + d.errors.join('; ') : '') : (data.message || ('Request failed (' + r.status + ')'))));
    }
    return data;
  }

  function getInsights(id) {
    if (cache.has(id)) return cache.get(id);
    const pending = api('/api/tasks/' + encodeURIComponent(id) + '/insights').catch((err) => { cache.delete(id); throw err; });
    cache.set(id, pending);
    if (cache.size > MAX_CACHE) cache.delete(cache.keys().next().value);
    return pending;
  }

  function confClass(label) { return label === 'high' ? 'enh-conf-high' : label === 'medium' ? 'enh-conf-med' : 'enh-conf-low'; }

  function actionRow(id, ins) {
    const disabled = ins.status === 'completed' ? '' : '';
    return `<div class="enh-actions" role="group" aria-label="Answer actions">
      <button class="btn subtle" data-enh="copy" data-id="${esc(id)}">${disabled}Copy answer</button>
      <button class="btn subtle" data-enh="export" data-format="md" data-id="${esc(id)}">Export Markdown</button>
      <button class="btn subtle" data-enh="export" data-format="pdf" data-id="${esc(id)}">Export PDF</button>
      <button class="btn subtle" data-enh="share" data-id="${esc(id)}">Share link</button>
      <button class="btn subtle" data-enh="schedule" data-id="${esc(id)}">Schedule daily</button>
      ${ins.can_save_workflow ? `<button class="btn subtle" data-enh="workflow" data-id="${esc(id)}">Save as workflow</button>` : ''}
      ${ins.can_retry ? `<button class="btn subtle" data-enh="retry" data-id="${esc(id)}">Repair &amp; retry</button>` : ''}
      <span class="enh-share-host" data-share-host="${esc(id)}"></span>
    </div>`;
  }

  function followUpsHtml(ins) {
    if (!ins.follow_ups || !ins.follow_ups.length) return '';
    return `<div class="enh-block"><h4>Suggested follow-ups</h4><div class="enh-chips">${ins.follow_ups.map((q) => `<button type="button" class="enh-chip" data-enh="followup" data-q="${esc(q)}">${esc(q)}</button>`).join('')}</div></div>`;
  }

  function insightsHtml(id, ins, compact) {
    const c = ins.confidence || { score: 0, label: 'low', reasons: [] };
    const facts = (ins.answer_facts && ins.answer_facts.length ? ins.answer_facts : (ins.output_facts || []).slice(0, 4).map((f) => `${f.label}: ${f.value}`));
    const steps = ins.steps || [];
    const sources = ins.sources || [];
    const links = ins.links || [];
    return `<div class="enh-card" data-enh-card="${esc(id)}">
      <div class="enh-head">
        <div><span class="enh-eyebrow">Answer intelligence</span><b class="enh-title">${compact ? 'What this result contains' : 'Evidence, confidence and next actions'}</b></div>
        <span class="enh-conf ${confClass(c.label)}" title="${esc((c.reasons || []).join(' '))}"><i class="enh-conf-bar" data-enh-conf="${Number(c.score) || 0}"></i><em>${esc(String(c.score))}% · ${esc(c.label)} confidence</em></span>
      </div>
      ${facts.length ? `<div class="enh-block"><h4>Key facts</h4><ul class="enh-facts">${facts.map((f) => `<li>${esc(f)}</li>`).join('')}</ul></div>` : ''}
      ${steps.length ? `<div class="enh-block"><h4>Steps · ${steps.filter((s) => s.status === 'completed' || s.status === 'substituted').length} of ${steps.length} completed</h4><div class="enh-steps">${steps.map((s) => `<div class="enh-step"><span class="enh-step-num">${s.index}</span><div><b>${esc(s.tool_name || s.tool_id || 'step')}</b><small>${esc(s.capability || '')} · ${esc(s.source || '')}${s.cached ? ' · cached' : ''}${s.substituted_from ? ' · substitute for ' + esc(s.substituted_from) : ''}${s.latency_ms ? ' · ' + Math.round(s.latency_ms) + ' ms' : ''}</small>${s.error ? `<small class="enh-err">${esc(s.error)}</small>` : ''}</div><span class="enh-step-state ${s.status === 'completed' || s.status === 'substituted' ? 'is-ok' : (s.status === 'failed' ? 'is-fail' : 'is-wait')}">${esc(s.status)}</span></div>`).join('')}</div></div>` : ''}
      ${sources.length ? `<div class="enh-block"><h4>Sources</h4><div class="enh-chips">${sources.map((s) => `<span class="enh-source">${esc(s.tool_name || s.tool_id)} <em>${esc(s.source || 'unknown')}</em></span>`).join('')}</div>${links.length ? `<div class="enh-links">${links.slice(0, 5).map((u) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.length > 64 ? u.slice(0, 61) + '…' : u)}</a>`).join('')}</div>` : ''}</div>` : ''}
      <div class="enh-block enh-why"><h4>Why this confidence</h4><p>${esc((c.reasons || []).join(' '))}</p></div>
      ${followUpsHtml(ins)}
      ${actionRow(id, ins)}
    </div>`;
  }

  function applyConfidence(root) {
    root.querySelectorAll('[data-enh-conf]').forEach((bar) => {
      const v = Math.max(0, Math.min(100, Number(bar.dataset.enhConf) || 0));
      bar.style.setProperty('--v', v + '%');
    });
  }

  function followUpTaskId(btn) {
    const card = btn && btn.closest('[data-enh-card]');
    if (card && card.dataset.enhCard) return card.dataset.enhCard;
    const form = $('#exec-followup-form') || $('#dash-followup-form');
    if (form && form.dataset.prev) return form.dataset.prev;
    const m = location.pathname.match(/^\/executions\/([^/?#]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  let followUpBusy = false;
  async function fillFollowUp(question, btn) {
    const q = String(question || '').trim();
    const form = (btn && btn.closest('form')) || $('#exec-followup-form') || $('#dash-followup-form');
    const input = form ? form.querySelector('input[name="followup"]') : null;
    if (input) input.value = q;
    if (!q) { toast('This suggested question is empty. Type it in the follow-up box.', true); return; }
    if (followUpBusy) return;
    followUpBusy = true;
    const oldText = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = 'Asking follow-up…'; }
    try {
      const result = await api('/api/tasks', { method: 'POST', body: { task: q, follow_up_task_id: followUpTaskId(btn) || undefined } });
      toast('Follow-up submitted: ' + (result.status || 'done'), result.status === 'failed');
      const newId = result.task_id;
      if (newId) {
        history.pushState({ page: 'executionDetail' }, '', '/executions/' + encodeURIComponent(newId));
        window.dispatchEvent(new PopStateEvent('popstate'));
      }
    } catch (err) {
      toast('Follow-up could not be submitted: ' + String(err.message || err), true);
    } finally {
      followUpBusy = false;
      if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = oldText; }
    }
  }

  async function enhanceDashboard() {
    const panel = $('.dash-answer');
    if (!panel) return;
    const btn = panel.querySelector('[data-action="nav-exec"][data-id]');
    const id = btn && btn.dataset.id;
    if (!id) return;
    const body = panel.querySelector('.panel-body');
    if (!body) return;
    /* Render once per task. The old guard looked for an attribute the host
       never had, so every page mutation rebuilt the card. That replaced the
       chips under the pointer and a real click sent nothing. */
    if (body.querySelector('.enh-dash-host[data-enh-dash="' + id + '"] .enh-card')) return;
    try {
      const ins = await getInsights(id);
      if (!body.isConnected) return;
      let host = body.querySelector('.enh-dash-host');
      if (host && host.dataset.enhDash === id && host.querySelector('.enh-card')) return;
      if (host) host.remove();
      host = document.createElement('div');
      host.className = 'enh-dash-host';
      host.dataset.enhDash = id;
      host.innerHTML = insightsHtml(id, ins, true);
      applyConfidence(host);
      const anchor = body.querySelector('.tag-row');
      if (anchor) body.insertBefore(host, anchor); else body.append(host);
    } catch (err) { /* the base answer stays usable if insights fail */ }
  }

  async function enhanceExecution() {
    const match = location.pathname.match(/^\/executions\/([^/]+)/);
    const host = $('#execution-detail-host');
    if (!match || !host || !host.querySelector('.kv-grid')) return;
    const id = decodeURIComponent(match[1]);
    /* Skip only when the panel for this task is still in the page. A refresh
       can replace the host content while the data attribute stays behind. */
    if (host.dataset.enhFor === id && host.querySelector('.enh-exec-panel')) return;
    host.dataset.enhFor = id;
    try {
      const ins = await getInsights(id);
      if (!host.isConnected || host.dataset.enhFor !== id || host.querySelector('.enh-exec-panel')) return;
      const section = document.createElement('section');
      section.className = 'panel enh-exec-panel';
      section.innerHTML = insightsHtml(id, ins, false);
      host.insertBefore(section, host.firstChild);
      applyConfidence(section);
    } catch (err) { host.dataset.enhFor = ''; }
  }

  function comparePanelHtml() {
    return `<section class="panel enh-compare-panel" id="enh-compare-panel">
      <div class="panel-head"><h3>Compare reasoning modes</h3><span class="pill">runs the task twice on the real backend</span></div>
      <div class="panel-body">
        <p class="small-note">Run one request under two reasoning modes and compare the real answers, steps, sources, confidence and speed.</p>
        <form id="enh-compare-form" class="enh-compare-form">
          <textarea name="task" rows="2" required placeholder="Task to compare, e.g. What is the weather in Lahore and the USD to PKR rate?" aria-label="Task to compare"></textarea>
          <div class="tag-row">
            <label>Mode A <select name="modeA"><option value="hybrid">hybrid (default)</option><option value="none">none (deterministic)</option><option value="llm">llm</option></select></label>
            <label>Mode B <select name="modeB"><option value="none">none (deterministic)</option><option value="hybrid">hybrid (default)</option><option value="llm">llm</option></select></label>
            <button class="btn primary" type="submit">Compare modes</button>
          </div>
        </form>
        <div id="enh-compare-result" aria-live="polite"></div>
      </div>
    </section>`;
  }

  function renderCompare(data) {
    const out = $('#enh-compare-result');
    if (!out) return;
    const runs = data.runs || [];
    const diff = data.difference || {};
    out.innerHTML = `<div class="enh-compare-grid">${runs.map((r) => {
      const c = r.confidence || { score: 0, label: 'low', reasons: [] };
      const completed = (r.steps || []).filter((s) => s.status === 'completed' || s.status === 'substituted').length;
      return `<article class="enh-compare-col">
        <header><b>${esc(r.reasoning_mode)}</b><span class="status ${r.status === 'completed' ? '' : 'warn'}">${esc(r.status)}</span></header>
        <div class="enh-compare-meta"><span>${esc(String(Math.round(r.duration_ms || 0)))} ms</span><span>${completed}/${(r.steps || []).length} steps</span><span class="enh-conf ${confClass(c.label)}">${esc(String(c.score))}% ${esc(c.label)}</span></div>
        <p class="preline">${esc(String(r.answer || r.error || 'No answer').slice(0, 700))}</p>
        <div class="tag-row"><button class="btn subtle" data-action="nav-exec" data-id="${esc(r.task_id)}">Open execution</button></div>
      </article>`;
    }).join('')}</div>
    <p class="small-note enh-compare-diff">${diff.answer_changed ? 'Answers differ between modes.' : 'Answers are the same in both modes.'} Faster: <b>${esc(diff.faster === 'a' ? (runs[0] && runs[0].reasoning_mode) : (runs[1] && runs[1].reasoning_mode))}</b> · more confident: <b>${esc(diff.more_confident === 'a' ? (runs[0] && runs[0].reasoning_mode) : (runs[1] && runs[1].reasoning_mode))}</b>${diff.duration_delta_ms != null ? ` · speed gap ${Math.abs(Math.round(diff.duration_delta_ms))} ms` : ''}.</p>`;
  }

  function ensureComparePanel() {
    if (location.pathname !== '/executions') return;
    const page = $('#page-content');
    if (!page || $('#enh-compare-panel')) return;
    const heading = page.querySelector('.page-heading');
    const wrap = document.createElement('div');
    wrap.innerHTML = comparePanelHtml();
    const panel = wrap.firstElementChild;
    if (heading && heading.nextSibling) page.insertBefore(panel, heading.nextSibling); else page.prepend(panel);
  }

  let scanning = false;
  function scan() {
    if (scanning) return;
    scanning = true;
    try {
      if (location.pathname === '/executions' || location.pathname === '/executions/') ensureComparePanel();
      enhanceDashboard();
      enhanceExecution();
    } finally { scanning = false; }
  }
  let timer = null;
  function schedule() { clearTimeout(timer); timer = setTimeout(scan, 140); }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise((resolve, reject) => {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.className = 'enh-clip';
      document.body.append(ta);
      ta.select();
      try { document.execCommand('copy'); resolve(); } catch (e) { reject(e); }
      ta.remove();
    });
  }

  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-enh]');
    if (!btn) return;
    const action = btn.dataset.enh;
    const id = btn.dataset.id || '';
    try {
      if (action === 'followup') { event.preventDefault(); await fillFollowUp(btn.dataset.q || '', btn); return; }
      event.preventDefault();
      event.stopPropagation();
      if (action === 'copy') {
        const full = await api('/api/tasks/' + encodeURIComponent(id));
        await copyText(String(full.answer || full.error || ''));
        toast('Answer copied to clipboard');
      } else if (action === 'export') {
        const a = document.createElement('a');
        a.href = API + '/api/tasks/' + encodeURIComponent(id) + '/export?format=' + encodeURIComponent(btn.dataset.format || 'md');
        a.download = 'agent-bazaar-' + id + '.' + (btn.dataset.format || 'md');
        document.body.append(a); a.click(); a.remove();
        toast('Download started (' + (btn.dataset.format || 'md') + ')');
      } else if (action === 'share') {
        const data = await api('/api/tasks/' + encodeURIComponent(id) + '/share', { method: 'POST' });
        const url = location.origin + '/share/' + data.token;
        const host = document.querySelector('[data-share-host="' + id + '"]');
        if (host) {
          host.innerHTML = `<span class="enh-share-link"><a href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a><button class="btn subtle" data-enh="copy-link" data-url="${esc(url)}">Copy link</button><button class="btn subtle" data-enh="close-link">Close</button></span>`;
        } else {
          await copyText(url); toast('Share link copied: ' + url);
        }
      } else if (action === 'copy-link') {
        await copyText(btn.dataset.url || ''); toast('Share link copied');
      } else if (action === 'close-link') {
        const host = btn.closest('.enh-share-host'); if (host) host.innerHTML = '';
      } else if (action === 'schedule') {
        const full = await api('/api/tasks/' + encodeURIComponent(id));
        const res = await api('/api/schedules', { method: 'POST', body: { task: String(full.task || ''), cadence: 'daily' } });
        toast('Daily schedule created: ' + ((res.schedule && res.schedule.schedule_id) || 'ok'));
      } else if (action === 'workflow') {
        const res = await api('/api/tasks/' + encodeURIComponent(id) + '/save-as-workflow', { method: 'POST' });
        const wf = res.workflow || {};
        toast('Workflow saved: ' + (wf.name || wf.workflow_id || 'ok'));
        const nav = document.querySelector('.nav-item[data-page="workflows"]');
        if (nav) nav.click();
      } else if (action === 'retry') {
        btn.disabled = true; btn.textContent = 'Retrying…';
        const res = await api('/api/tasks/' + encodeURIComponent(id) + '/retry', { method: 'POST' });
        const newId = res.result && res.result.task_id;
        toast('Repaired retry finished: ' + ((res.result && res.result.status) || 'done'));
        if (newId) { history.pushState({ page: 'executionDetail' }, '', '/executions/' + encodeURIComponent(newId)); window.dispatchEvent(new PopStateEvent('popstate')); }
      }
    } catch (err) {
      toast(String(err.message || err), true);
      if (action === 'retry') { btn.disabled = false; btn.textContent = 'Repair & retry'; }
    }
  }, true);

  document.addEventListener('submit', async (event) => {
    if (event.target.id !== 'enh-compare-form') return;
    event.preventDefault();
    const form = event.target;
    const fd = new FormData(form);
    const task = String(fd.get('task') || '').trim();
    if (!task) return;
    const out = $('#enh-compare-result');
    const submit = form.querySelector('button[type="submit"]');
    if (out) out.innerHTML = '<div class="enh-loading"><i></i><i></i><i></i><span>Running both modes for real…</span></div>';
    if (submit) submit.disabled = true;
    try {
      const data = await api('/api/compare', { method: 'POST', body: { task, modes: [String(fd.get('modeA') || 'hybrid'), String(fd.get('modeB') || 'none')] } });
      renderCompare(data);
    } catch (err) {
      if (out) out.innerHTML = '<p class="small-note">' + esc(String(err.message || err)) + '</p>';
    } finally { if (submit) submit.disabled = false; }
  });

  function ensureProgressHost() {
    const main = document.querySelector('.dash2-hero-main');
    if (!main) return null;
    let host = main.querySelector('#enh-progress');
    if (!host) {
      host = document.createElement('div');
      host.id = 'enh-progress';
      host.className = 'enh-progress';
      host.hidden = true;
      const form = main.querySelector('#task-form');
      if (form && form.nextSibling) main.insertBefore(host, form.nextSibling); else main.append(host);
    }
    return host;
  }

  async function runWithProgress(payload) {
    const host = ensureProgressHost();
    if (host) {
      host.hidden = false;
      host.innerHTML = '<div class="enh-progress-head"><i class="enh-spin"></i><b>Running task…</b><span class="enh-elapsed">0.0s</span></div><div class="enh-progress-steps" aria-live="polite"><p class="small-note">Connecting to the live trace…</p></div>';
    }
    const started = performance.now();
    const timer = setInterval(() => {
      const el = host && host.querySelector('.enh-elapsed');
      if (el) el.textContent = ((performance.now() - started) / 1000).toFixed(1) + 's';
    }, 100);
    const stop = () => { clearInterval(timer); if (host) host.hidden = true; };
    let start;
    try {
      start = await api('/api/tasks/start', { method: 'POST', body: payload });
    } catch (err) {
      stop();
      if (err && /401|Sign in/.test(String(err.message))) return api('/api/tasks', { method: 'POST', body: payload });
      throw err;
    }
    const taskId = start.task_id;
    for (let i = 0; i < 600; i++) {
      await new Promise((r) => setTimeout(r, 450));
      let prog;
      try { prog = await api('/api/tasks/' + encodeURIComponent(taskId) + '/progress'); } catch (err) { stop(); throw err; }
      if (host && host.isConnected) {
        const box = host.querySelector('.enh-progress-steps');
        if (box) {
          const list = (prog.events || []).slice(-8);
          box.innerHTML = list.length ? list.map((e, idx) => {
            const done = e.event_type === 'task_completed' || e.event_type === 'provider_call' || e.event_type === 'provider_result';
            const last = idx === list.length - 1;
            return `<div class="enh-pstep ${done ? 'is-done' : ''}"><span class="enh-pmark">${last && !prog.done ? '<i class="enh-spin sm"></i>' : '✓'}</span><div><b>${esc(e.actor || 'client')}</b> · ${esc(e.summary || e.event_type)}</div></div>`;
          }).join('') : '<p class="small-note">Waiting for the first step…</p>';
        }
      }
      if (prog.done) {
        try {
          const full = await api('/api/tasks/' + encodeURIComponent(taskId));
          stop();
          return full;
        } catch (err) { stop(); throw err; }
      }
    }
    stop();
    throw new Error('The task is still running. Open Execution Center to see it when it finishes.');
  }

  let deferredInstall = null;
  function addInstallButton() {
    if (document.getElementById('enh-install')) return;
    const top = document.querySelector('.top-actions');
    if (!top) return;
    const b = document.createElement('button');
    b.id = 'enh-install';
    b.type = 'button';
    b.className = 'btn subtle enh-install';
    b.textContent = 'Install app';
    b.addEventListener('click', async () => {
      if (!deferredInstall) return;
      deferredInstall.prompt();
      const choice = await deferredInstall.userChoice.catch(() => null);
      deferredInstall = null;
      b.remove();
      toast(choice && choice.outcome === 'accepted' ? 'App install accepted' : 'App install dismissed');
    });
    top.prepend(b);
  }
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredInstall = event;
    addInstallButton();
  });
  window.addEventListener('appinstalled', () => {
    const b = document.getElementById('enh-install');
    if (b) b.remove();
    toast('AgentBazaar installed');
  });

  window.addEventListener('popstate', schedule);
  window.addEventListener('enhance:refresh', schedule);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', schedule); else schedule();
  const page = $('#page-content');
  if (page) new MutationObserver(schedule).observe(page, { childList: true, subtree: true });
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
  window.ABENH = { refresh: schedule, getInsights, runWithProgress };
})();
