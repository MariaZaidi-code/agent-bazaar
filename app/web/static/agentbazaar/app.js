/* API-first frontend. Set window.AGENTBAZAAR_API_BASE before this file if needed. */
(() => {
  const API = (window.AGENTBAZAAR_API_BASE || '').replace(/\/$/, '');
  const $ = (s, root=document) => root.querySelector(s);
  const state = { page:'dashboard', data:{}, apiOnline:false, agents:[], providers:[], runs:[], query:'' };
  const routes = {
    dashboard:'Dashboard', marketplace:'Agent marketplace', 'my-agents':'My agents',
    providers:'Provider marketplace', ontology:'Ontology explorer', executions:'Execution center',
    trust:'Trust & verification', analytics:'Analytics', settings:'Settings', admin:'Admin',workflows:'Workflows',skills:'Skills',documents:'Documents','workflow-runs':'Workflow runs',evaluations:'Evaluations',rag:'RAG workspace','provider-catalog':'Provider catalog','tool-catalog':'Tool catalog',collaboration:'Collaboration center',monitoring:'Monitoring',audit:'Audit log',registries:'External registries',schedules:'Schedules','api-keys':'API keys',agentDetail:'Agent details',providerDetail:'Provider details',executionDetail:'Execution details',workflowRunDetail:'Workflow run'
  };
  const endpoints = {
    health:['/api/health'], agents:['/api/marketplace/agents?page_size=100','/api/agents','/api/marketplace'], 
    providers:['/api/providers','/api/tools'], runs:['/api/tasks/recent','/api/tasks'],
    ontology:['/api/ontology'], analytics:['/api/analytics'],
    trust:['/api/providers/health']
  };
  async function getAny(paths) {
    for (const path of paths) {
      try { const r=await fetch(API+path,{credentials:'same-origin',headers:{'Accept':'application/json'}}); if(r.ok) return await r.json(); }
      catch(e) {}
    }
    return null;
  }
  const csrf=()=>{const m=document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);return m?decodeURIComponent(m[1]):''};
  async function post(path, body) {
    const r=await fetch(API+path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','Accept':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify(body)});
    const data=await r.json().catch(()=>({}));
    if(!r.ok){const d=data.detail;throw new Error(typeof d==='string'?d:(d&&d.message?d.message+(d.errors?': '+d.errors.join('; '):''):(data.message||('Request failed ('+r.status+')'))))}
    return data;
  }
  const arr = x => Array.isArray(x)?x:(Array.isArray(x?.items)?x.items:(Array.isArray(x?.results)?x.results:(Array.isArray(x?.agents)?x.agents:(Array.isArray(x?.providers)?x.providers:(Array.isArray(x?.tasks)?x.tasks:(Array.isArray(x?.concepts)?x.concepts:(Array.isArray(x?.proposals)?x.proposals:(Array.isArray(x?.skills)?x.skills:(Array.isArray(x?.installed)?x.installed:(Array.isArray(x?.workflows)?x.workflows:(Array.isArray(x?.runs)?x.runs:(Array.isArray(x?.documents)?x.documents:(Array.isArray(x?.installations)?x.installations:(Array.isArray(x?.reports)?x.reports:(Array.isArray(x?.entries)?x.entries:(Array.isArray(x?.jobs)?x.jobs:(Array.isArray(x?.schedules)?x.schedules:(Array.isArray(x?.api_keys)?x.api_keys:(Array.isArray(x?.events)?x.events:(Array.isArray(x?.sources)?x.sources:(Array.isArray(x?.messages)?x.messages:(Array.isArray(x?.collections)?x.collections:[]))))))))))))))))))))));
  const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const toast = (msg, error=false) => {const n=document.createElement('div');n.className='toast'+(error?' error':'');n.textContent=msg;$('#toast-region').append(n);setTimeout(()=>n.remove(),3200)};
  const heading=(title,desc,action='')=>`<div class="page-heading"><div><div class="eyebrow">AgentBazaar workspace</div><h1>${title}</h1><p>${desc}</p></div><div class="actions">${action}</div></div>`;
  const btn=(label,action,primary=true)=>`<button class="btn ${primary?'primary':''}" data-action="${action}">${label}</button>`;
  const panel=(title,body,extra='')=>`<section class="panel"><div class="panel-head"><h3>${title}</h3>${extra}</div><div class="panel-body">${body}</div></section>`;
  const metric=(label,value,sub,icon='◈')=>`<div class="panel metric"><span class="metric-icon">${icon}</span><label>${label}</label><strong>${value??'—'}</strong><small>${sub||'Live data unavailable'}</small></div>`;
  function hero(){return `<div class="hero"><div class="hero-copy"><div class="eyebrow hero-eyebrow">INTELLIGENT AGENT ECOSYSTEM</div><h2>Discover, collaborate and execute with <em>intelligent agents.</em></h2><p>Bring agents, tools and trusted providers together. Describe an outcome and let AgentBazaar coordinate the work.</p><button class="btn hero-btn" data-page="marketplace">Explore capabilities&nbsp; →</button></div><div class="hero-art"><i class="orb o1"></i><i class="orb o2"></i><i class="orb o3"></i><i class="orb o4"></i><div class="hero-core"><span>A</span></div></div></div>`}
  function collaboration(){return `<div class="collab"><div class="network-lines"></div><div class="agent-node core" data-action="collab-role" data-role="orchestrator"><i>A</i>Orchestrator</div><div class="agent-node n1" data-action="collab-role" data-role="planner"><i>▤</i>Planner</div><div class="agent-node n2" data-action="collab-role" data-role="mapper"><i>◎</i>Mapper</div><div class="agent-node n3" data-action="collab-role" data-role="broker"><i>⬡</i>Broker</div><div class="agent-node n4" data-action="collab-role" data-role="auditor"><i>✓</i>Auditor</div><div class="agent-node n5" data-action="collab-role" data-role="provider"><i>⌘</i>Provider</div></div>`}
  function activity(items){if(!items.length)return `<div class="empty"><b>No activity returned by the backend</b>Activity will appear here when execution events are available.</div>`;return `<div class="activity-list">${items.slice(0,6).map((x,i)=>{const title=String(x.task||x.title||x.name||x.event||x.status||'Platform event');const sub=String(x.status||x.description||x.message||x.detail||'');return `<div class="activity ${x.task_id?'clickable-row':''}" ${x.task_id?`data-action="nav-exec" data-id="${esc(x.task_id)}"`:''}><span class="activity-icon">${['✓','◈','◎','⇄','⌘'][i%5]}</span><div><b title="${esc(title)}">${esc(title.length>120?title.slice(0,120)+'…':title)}</b><p>${esc(sub.length>140?sub.slice(0,140)+'…':sub)}</p></div><time>${esc(x.time_ago||(x.created_at||'').slice(0,16).replace('T',' ')||'')}</time></div>`}).join('')}</div>`}
  function executionsTable(items,limit){if(!items.length)return `<div class="empty"><b>No executions yet</b>Start a task to see execution history here.</div>`;return `<table class="table"><thead><tr><th>TASK</th><th>STATUS</th><th>STARTED</th><th></th></tr></thead><tbody>${items.slice(0,limit||6).map(x=>{const label=String(x.task||x.title||x.name||x.input||'Untitled task');return `<tr class="row-link" data-action="nav-exec" data-id="${esc(x.task_id||x.id||'')}"><td title="${esc(label)}">${esc(label.length>110?label.slice(0,110)+'…':label)}</td><td><span class="status ${/fail|error/i.test(x.status||'')?'fail':/run|pending/i.test(x.status||'')?'info':''}">${esc(x.status||'Unknown')}</span></td><td>${esc((x.created_at||x.started_at||'—').slice(0,16).replace('T',' '))}</td><td>→</td></tr>`}).join('')}</tbody></table>`}
  function dashboard(){
    const runs=arr(state.runs);
    const t=(state.data.analytics||{}).totals||{};
    const gw=state.data.gatewayAgents||[];const gwOn=gw.filter(a=>a.connected);
    const health=state.data.health||{};
    const onto=(state.data.ontology||{}).summary||{};
    const provs=arr(state.data.providerList);
    const avgHealth=provs.length?Math.round(provs.reduce((s,p)=>s+((p.health&&p.health.health_score)||0),0)/provs.length):null;
    const qa=(page,label)=>`<button class="btn subtle" data-page="${page}">${label}</button>`;
    const presence=gw.length?gw.slice(0,6).map(a=>`<div class="setting-row"><span><b><span class="presence-dot ${a.connected?'on':''}"></span>${esc(a.name||a.agent_id)}</b><small>${esc((a.capabilities||[]).join(', ')||'gateway worker')}</small></span><span class="status ${a.connected?'':'warn'}">${a.connected?'online':'offline'}</span></div>`).join(''):'<p class="small-note">No gateway workers registered. Workers connect with the SDK demo and appear here live.</p>';
    const platformRows=
      `<div class="setting-row"><span><b><span class="presence-dot stream-dot"></span>Event stream</b><small>executions SSE (replay + live)</small></span><span class="status stream-status-text">connecting…</span></div>`+
      `<div class="setting-row"><span><b>Backend</b><small>${esc(health.mode||'—')} mode · LLM ${health.llm_enabled?'enabled':'offline'}</small></span><span class="status ${state.apiOnline?'':'warn'}">${state.apiOnline?'online':'offline'}</span></div>`+
      `<div class="setting-row"><span><b>Tool catalogue</b><small>${health.tools??provs.length} tools from providers</small></span></div>`+
      `<div class="setting-row"><span><b>Provider health</b><small>average across catalogue</small></span><span class="status">${avgHealth!=null?avgHealth+'%':'—'}</span></div>`+
      `<div class="setting-row"><span><b>Ontology</b><small>v${esc(onto.version||'—')} · ${(onto.violations||[]).length} SHACL violation(s)</small></span><button class="btn subtle" data-page="ontology">Open</button></div>`+
      `<div class="setting-row"><span><b>Gateway workers</b><small>${gwOn.length} connected of ${gw.length} registered</small></span><button class="btn subtle" data-page="admin">Status</button></div>`+
      `<div class="setting-row"><span><b>Skills</b><small>${(state.data.skills||[]).length} published · ${(state.data.skillsInstalled||[]).length} installed</small></span><button class="btn subtle" data-page="skills">Browse</button></div>`;
    const selOpts=runs.map(x=>`<option value="${esc(x.task_id)}">${esc(String(x.task||'').slice(0,44))} · ${esc(x.status||'')}</option>`).join('');
    return `${hero()}<form class="taskbar" id="task-form"><label class="task-input"><span>✧</span><input name="task" required placeholder='Try: "Find the best tools to analyze customer churn"'></label><button class="btn primary" type="submit">Run task&nbsp; →</button><div class="quick-links"><button type="button" class="btn" data-page="marketplace">Explore agents</button><button type="button" class="btn" data-page="providers">Browse APIs</button></div></form><div class="tag-row mb16">${qa('marketplace','Discover agents')}${qa('my-agents','My agents')}${qa('providers','Browse providers')}${qa('workflows','Inspect workflows')}${qa('ontology','Explore ontology')}</div><div class="stat-strip"><div class="stat-cell"><label>Tasks recorded</label><strong>${t.tasks??'—'}</strong><small>this workspace</small></div><div class="stat-cell"><label>Success rate</label><strong>${t.success_rate!=null?Math.round(t.success_rate*100)+'%':'—'}</strong><small>${t.completed||0} completed</small></div><div class="stat-cell"><label>Average latency</label><strong>${t.average_latency_ms!=null?Math.round(t.average_latency_ms)+' ms':'—'}</strong><small>recorded tasks</small></div><div class="stat-cell"><label>Providers</label><strong>${provs.length||'—'}</strong><small>${health.tools??'—'} tools</small></div><div class="stat-cell"><label>Workers online</label><strong>${gwOn.length}</strong><small>gateway agents</small></div></div><div class="grid-collab mb16"><section class="panel"><div class="panel-head"><h3>Agent collaboration</h3><span id="dash-mode" class="live-label mode-hist">HISTORICAL</span></div><div class="panel-body"><div class="dash-controls"><label class="select-button"><select id="dash-task-select" aria-label="Execution to visualize">${selOpts||'<option value="">No executions yet</option>'}</select></label><button class="btn subtle" data-action="dash-replay">Replay execution</button><button class="btn subtle" id="dash-open-trace" data-action="nav-exec" data-id="">Open full trace</button></div><div id="dash-comm-host" class="comm-host"><p class="small-note">Loading communication…</p></div><div id="dash-comm-inspector"><p class="small-note">Select a node or connection to inspect messages. Live events animate packets as they occur; historical runs can be replayed.</p></div></div></section><div><section class="panel"><div class="panel-head"><h3>Live activity</h3><span class="tag-row"><span class="presence-dot stream-dot"></span><span class="small-note stream-status-text">connecting…</span></span></div><div class="panel-body"><div class="filter-row mb16"><label class="select-button"><select id="feed-source" aria-label="Filter feed source"><option value="">All sources</option><option value="task">Tasks</option><option value="gateway">Gateway</option></select></label><label class="searchbox"><input id="feed-agent" placeholder="Filter by agent"></label></div><div id="live-feed" class="activity-list"><p class="small-note">Execution and gateway events stream here in real time.</p></div></div></section><section class="panel"><div class="panel-head"><h3>Gateway agents</h3></div><div class="panel-body">${presence}</div></section></div></div><div class="grid three mb16">${panel('Recent executions',executionsTable(runs),'<button class="btn subtle" data-page="executions">All executions</button>')}${panel('Platform health',platformRows)}${panel('Ontology status',`<div class="setting-row"><span><b>Ontology service</b><small>${esc(onto.concepts??'—')} concepts · ${esc(onto.capabilities??'—')} capabilities</small></span><span class="status ${state.data.ontology?'':'warn'}">${state.data.ontology?'Available':'Not connected'}</span></div><p class="small-note">Governed by the mandatory NVIDIA pipeline: generation → normalization → mapper → SHACL → auditor → human approval → promotion.</p><button class="link" data-page="ontology">Open ontology explorer →</button>`)}</div>${panel('Recent activity',activity(runs))}`;}
  function agentCards(items,mode){if(!items.length)return `<div class="panel empty"><b>No agent records available</b>Connect the marketplace endpoint to populate this catalogue. No sample agents are being presented as real listings.</div>`;return `<div class="agent-grid">${items.map((a,i)=>`<article class="agent-card"><div class="agent-top"><div class="agent-icon">${['◈','✧','▤','◎','⬡'][i%5]}</div><div><h3>${esc(a.name||a.title||a.id||'Unnamed agent')}</h3><small>${esc(a.category||a.type||a.provider||'Agent')}</small></div></div><p>${esc(a.summary||a.description||'No description supplied by the backend.')}</p><div class="tag-row">${(a.capabilities||a.tags||[]).slice(0,3).map(t=>`<span class="tag">${esc(typeof t==='string'?t:t.name)}</span>`).join('')}</div><div class="agent-foot"><span class="rating">${esc(a.version_status||'Capability listing')}${(state.data.installations||[]).some(i=>i.agent_id===a.agent_id)?' · Installed':''}</span>${mode==='manage'?(a.version_status==='published'?`<span class="status">Published</span>`:`<button class="btn subtle" data-action="publish-agent" data-id="${esc(a.agent_id||a.id||a.name||'')}">Publish</button>`):`<button class="btn subtle" data-action="install-agent" data-id="${esc(a.agent_id||a.id||a.name||'')}">Install</button>`}<button class="btn subtle" data-action="nav-agent" data-id="${esc(a.agent_id||a.id||a.name||'')}">View details</button></div></article>`).join('')}</div>`}
  function mktState(){if(!state.mkt)state.mkt={q:'',category:'',capability:'',provider:'',sort:'updated',page:1,page_size:9,view:'grid',compare:[],discover:null,loading:false,error:'',data:null,featured:null};return state.mkt}
  function mktTrustLabel(a){const t=a.trust_summary||{};if(a.evidence_level==='none'||t.overall_score==null||t.evidence_level==='none')return 'Not evaluated yet';return `Trust ${Number(t.overall_score).toFixed(2)} · ${esc(t.evidence_level)} evidence (${t.evidence||0})`}
  function mktIcon(a){const icons={'research':'◎','data':'▥','document':'▤','knowledge':'⬡','automation':'⇄','coding':'⌘','business':'◈','productivity':'✦'};const k=Object.keys(icons).find(x=>String(a.category||'').toLowerCase().includes(x));return k?icons[k]:'◈'}
  function mktDepsLine(a){const deps=a.dependencies||[];if(!deps.length)return 'No tool dependencies declared';const provs=[...new Set(deps.map(d=>d.provider_id).filter(Boolean))];return deps.length+' tool(s)'+(provs.length?' · '+provs.join(', '):'')+(a.missing_dependencies&&a.missing_dependencies.length?' · '+a.missing_dependencies.length+' unavailable':'')}
  function mktCard(a,extra){
    const inst=a.install_status||{};const installed=inst.installed||a.installed;
    const inCompare=mktState().compare.includes(a.agent_id);
    const caps=(a.capabilities||[]).slice(0,4).map(c=>`<span class="tag">${esc(c)}</span>`).join('')+((a.capabilities||[]).length>4?`<span class="tag">+${a.capabilities.length-4} more</span>`:'');
    return `<article class="agent-card mkt-card"><div class="agent-top"><div class="agent-icon">${mktIcon(a)}</div><div><h3>${esc(a.name||a.agent_id)}</h3><small>${esc(a.category||'custom')} · v${esc(a.version??'—')} · ${esc(a.visibility||'')}</small></div></div><p>${esc(a.summary||'No description supplied.')}</p><div class="tag-row">${caps}</div><p class="small-note">${esc(mktDepsLine(a))}<br>${esc(mktTrustLabel(a))}</p>${extra||''}<div class="agent-foot"><span class="rating">${installed?'Installed':'Catalogue agent'}</span><span class="tag-row"><button class="btn subtle" data-action="mkt-compare-toggle" data-id="${esc(a.agent_id)}" aria-pressed="${inCompare}">${inCompare?'✓ Comparing':'Compare'}</button><button class="btn subtle" data-action="nav-agent" data-id="${esc(a.agent_id)}">View details</button>${installed?`<button class="btn primary" data-page="my-agents">Open in My Agents</button>`:`<button class="btn primary" data-action="mkt-install" data-id="${esc(a.agent_id)}">Install agent</button>`}</span></div></article>`;
  }
  function mktListRow(a){
    const inst=a.install_status||{};const installed=inst.installed||a.installed;
    return `<div class="setting-row mkt-list-row"><span><b>${esc(mktIcon(a))} ${esc(a.name||a.agent_id)}</b><small>${esc(a.summary||'')} · ${esc((a.capabilities||[]).slice(0,3).join(', '))} · ${esc(mktTrustLabel(a))}</small></span><span class="tag-row"><span class="pill">${installed?'Installed':esc(a.category||'Agent')}</span><button class="btn subtle" data-action="mkt-compare-toggle" data-id="${esc(a.agent_id)}">Compare</button><button class="btn subtle" data-action="nav-agent" data-id="${esc(a.agent_id)}">Details</button>${installed?`<button class="btn primary" data-page="my-agents">My Agents</button>`:`<button class="btn primary" data-action="mkt-install" data-id="${esc(a.agent_id)}">Install</button>`}</span></div>`;
  }
  function mktCompareBarHTML(){
    const m=mktState();const n=m.compare.length;
    if(!n)return '';
    return `<div class="mkt-compare-bar panel"><div class="panel-body tag-row"><b>Compare ${n} agent(s)</b><span class="small-note">${n<2?'Select at least one more agent.':'Side-by-side capabilities, tools, providers, trust and install status.'}</span><span class="tag-row"><button class="btn subtle" data-action="mkt-compare-clear">Clear</button><button class="btn primary" data-action="mkt-compare-open" ${n<2?'disabled':''}>Compare agents</button></span></div></div>`;
  }
  function marketplace(){
    const m=mktState();
    const cats=(m.data&&m.data.categories)||[];
    return `${heading('Agent marketplace','Discover the right specialist for the outcome you want — search the catalogue, describe your task in plain language, compare evidence, then install into your workspace.','<button class="btn primary" data-page="my-agents">My agents</button>'+btn('Refresh catalogue','refresh-agents',false))}
    <section class="panel mkt-discover mb16"><div class="panel-head"><h3>Describe your task</h3><span class="pill">Natural-language discovery</span></div><div class="panel-body">
      <form id="mkt-discover-form"><label class="searchbox mkt-discover-input"><span>✧</span><input id="mkt-discover-q" value="${esc(m.discoverQuery||'')}" placeholder='e.g. "I need an agent that can analyze sales data, identify revenue trends and generate reports"' /></label><button class="btn primary" type="submit">Find agents for my task</button></form>
      <p class="small-note">Ranking uses the platform discovery formula over real agent/tool metadata, measured trust evidence, and governed ontology synonyms — no invented scores.</p>
      <div id="mkt-discover-results">${m.discover?mktDiscoverHTML(m.discover):'<p class="small-note">Matching agents, matched and missing capabilities, required tools and provider evidence will appear here.</p>'}</div>
    </div></section>
    <div class="tag-row mb16" id="mkt-cats">${cats.map(c=>`<button class="btn subtle ${m.category===c.name?'primary':''}" data-action="mkt-cat" data-cat="${esc(c.name)}">${esc(c.name)} · ${c.count}</button>`).join('')||'<span class="pill">Categories load from the catalogue</span>'}</div>
    <div class="toolbar"><label class="searchbox">⌕ <input id="mkt-q" placeholder="Search agents, summaries, capabilities, providers" value="${esc(m.q)}" /></label>
      <label class="select-button"><select id="mkt-category" aria-label="Category"><option value="">All categories</option></select></label>
      <label class="select-button"><select id="mkt-capability" aria-label="Capability"><option value="">Any capability</option></select></label>
      <label class="select-button"><select id="mkt-provider" aria-label="Provider"><option value="">Any provider</option></select></label>
      <label class="select-button"><select id="mkt-sort" aria-label="Sort"><option value="updated" ${m.sort==='updated'?'selected':''}>Recently updated</option><option value="name" ${m.sort==='name'?'selected':''}>Name</option><option value="trust" ${m.sort==='trust'?'selected':''}>Trust score</option><option value="evidence" ${m.sort==='evidence'?'selected':''}>Most evidence</option><option value="capabilities" ${m.sort==='capabilities'?'selected':''}>Most capabilities</option></select></label>
      <span class="tag-row"><button class="btn subtle ${m.view==='grid'?'primary':''}" data-action="mkt-view" data-view="grid">Grid</button><button class="btn subtle ${m.view==='list'?'primary':''}" data-action="mkt-view" data-view="list">List</button><button class="btn subtle" data-action="mkt-clear">Clear filters</button></span>
      <span class="pill" id="mkt-total">${m.data?m.data.total+' agents':'…'}</span></div>
    <div id="mkt-compare-bar">${mktCompareBarHTML()}</div>
    <div id="mkt-install-host"></div>
    <div id="mkt-featured"></div>
    <div id="mkt-results"><div class="panel empty"><b>Loading catalogue…</b>Fetching agents from /api/marketplace/agents.</div></div>
    <div id="mkt-pagination"></div>
    <div id="mkt-compare-host"></div>`;
  }
  function mktDiscoverHTML(d){
    const agents=(d.agents||[]).filter(a=>a.query_fit==null||a.query_fit>0);
    const concepts=(d.concepts||[]).map(c=>`<span class="tag" title="${esc((c.reasons||[]).join('; '))}">${esc(c.capability||c.name||c.tool_id)}</span>`).join('');
    const providers=(d.provider_matches||[]).map(p=>`<div class="setting-row"><span><b>${esc(p.provider)}</b><small>${esc(p.capability||'')} · trust ${esc(p.trust??'—')} · ${esc((p.reasons||[]).join('; '))}</small></span></div>`).join('');
    if(!agents.length)return `<div class="empty"><b>No agents matched that task yet</b>Try describing the outcome differently, or browse categories below. Interpreted terms: ${esc((d.interpreted_terms||[]).join(', ')||'—')}${concepts?`<div class="tag-row mt8">${concepts}</div>`:''}</div>`;
    return `<p class="small-note">Task: “${esc(d.query)}” · Interpreted terms: ${(d.interpreted_terms||[]).map(t=>`<span class="tag">${esc(t)}</span>`).join(' ')}</p>
      ${concepts?`<p class="small-note">Relevant capabilities from the retriever / ontology synonyms:</p><div class="tag-row mb16">${concepts}</div>`:''}
      <div class="agent-grid">${agents.map(a=>mktCard(a,`<p class="small-note"><b>Why this match:</b> ${esc((a.reasoning||[]).join(' · '))}</p><p class="small-note">${(a.matched_terms||[]).length?'Matched: '+esc(a.matched_terms.join(', ')):''} ${(a.missing_terms||[]).length?'· Missing: '+esc(a.missing_terms.join(', ')):''}</p>`)).join('')}</div>
      ${providers?`<div class="panel-head mt16"><h3>Provider matches for the top capability</h3></div>${providers}`:''}`;
  }
  async function mktFetchListing(){
    const m=mktState();const p=new URLSearchParams({page:String(m.page),page_size:String(m.page_size),sort:m.sort});
    if(m.q)p.set('q',m.q);if(m.category)p.set('category',m.category);if(m.capability)p.set('capability',m.capability);if(m.provider)p.set('provider',m.provider);
    const r=await fetch(API+'/api/marketplace/agents?'+p.toString(),{credentials:'same-origin',headers:{Accept:'application/json'}});
    if(!r.ok)throw new Error('Marketplace catalogue failed ('+r.status+')');
    return r.json();
  }
  function mktFillFacets(data){
    const m=mktState();
    const fill=(id,firstLabel,items,val)=>{const el=$(id);if(!el)return;const cur=val||'';el.innerHTML=`<option value="" ${!cur?'selected':''}>${esc(firstLabel)}</option>`+items.map(x=>`<option value="${esc(x.id||x)}" ${((x.id||x)===cur)?'selected':''}>${esc((x.id||x)+(x.count!=null?' ('+x.count+')':''))}</option>`).join('')};
    fill('#mkt-category','All categories',(data&&data.categories)||[],m.category);
    fill('#mkt-capability','Any capability',(data&&data.capabilities)||[],m.capability);
    fill('#mkt-provider','Any provider',(data&&data.providers)||[],m.provider);
    const host=$('#mkt-cats');
    if(host&&(data.categories||[]).length)host.innerHTML=`<button class="btn subtle ${!m.category?'primary':''}" data-action="mkt-cat" data-cat="">All</button>`+data.categories.map(c=>`<button class="btn subtle ${m.category===c.name?'primary':''}" data-action="mkt-cat" data-cat="${esc(c.name)}">${esc(c.name)} · ${c.count}</button>`).join('');
  }
  function mktRenderResults(data){
    const m=mktState();const host=$('#mkt-results');if(!host)return;
    m.data=data;
    const total=$('#mkt-total');if(total)total.textContent=data.total+' agent(s)';
    if(m.error){host.innerHTML=`<div class="panel empty"><b>Catalogue unavailable</b><p>${esc(m.error)}</p><button class="btn primary" data-action="mkt-retry">Retry</button></div>`;return}
    if(!data.agents.length){host.innerHTML=`<div class="panel empty"><b>No agents match these filters</b>Try a broader search or clear the filters.<div class="tag-row mt8"><button class="btn primary" data-action="mkt-clear">Clear filters</button></div></div>`}
    else if(m.view==='list'){host.innerHTML=`<section class="panel"><div class="panel-body">${data.agents.map(mktListRow).join('')}</div></section>`}
    else{host.innerHTML=`<div class="agent-grid">${data.agents.map(a=>mktCard(a)).join('')}</div>`}
    const pg=$('#mkt-pagination');
    if(pg)pg.innerHTML=data.pages>1?`<div class="toolbar"><button class="btn subtle" data-action="mkt-page-prev" ${data.page<=1?'disabled':''}>← Previous</button><span class="pill">Page ${data.page} of ${data.pages} · ${data.total} agents</span><button class="btn subtle" data-action="mkt-page-next" ${data.page>=data.pages?'disabled':''}>Next →</button></div>`:'';
    const bar=$('#mkt-compare-bar');if(bar)bar.innerHTML=mktCompareBarHTML();
  }
  async function mktFetch(retry){
    const m=mktState();const host=$('#mkt-results');
    if(host&&!m.data)host.innerHTML='<div class="panel empty"><b>Loading catalogue…</b>Fetching agents…</div>';
    m.error='';
    try{const data=await mktFetchListing();mktFillFacets(data);mktRenderResults(data);
      if(!m.q&&!m.category&&!m.capability&&!m.provider&&state.page==='marketplace'){
        try{if(!m.featured){const fr=await fetch(API+'/api/marketplace/agents?sort=evidence&page_size=3&page=1',{credentials:'same-origin',headers:{Accept:'application/json'}});if(fr.ok)m.featured=await fr.json()}
        const fh=$('#mkt-featured');const ev=(m.featured&&m.featured.agents||[]).filter(a=>(a.evidence_count||0)>0);
        if(fh&&ev.length)fh.innerHTML=`<div class="panel-head"><h3>With evaluation evidence</h3><span class="pill">measured trust from recorded calls/probes</span></div><div class="agent-grid mb16">${ev.map(a=>mktCard(a)).join('')}</div>`;
        else if(fh)fh.innerHTML='';
        }catch(e){}
      } else {const fh=$('#mkt-featured');if(fh)fh.innerHTML=''}
    }catch(err){m.error=err.message;mktRenderResults({agents:[],total:0,pages:1,page:m.page})}
  }
  async function mountMarketplace(){
    if(!$('#mkt-results'))return;
    await mktFetch(false);
    if(location.pathname.endsWith('/compare')&&mktState().compare.length>=2)await mktOpenCompare();
  }
  function mktToggleCompare(id,btn){
    const m=mktState();const i=m.compare.indexOf(id);
    if(i>=0)m.compare.splice(i,1);
    else{if(m.compare.length>=4){toast('Compare up to 4 agents at a time',true);return}m.compare.push(id)}
    if(btn){btn.textContent=m.compare.includes(id)?'✓ Comparing':'Compare';btn.setAttribute('aria-pressed',String(m.compare.includes(id)))}
    const bar=$('#mkt-compare-bar');if(bar)bar.innerHTML=mktCompareBarHTML();
  }
  async function mktOpenCompare(){
    const m=mktState();const host=$('#mkt-compare-host');if(!host)return;
    host.innerHTML='<div class="panel empty"><b>Loading comparison…</b></div>';host.scrollIntoView({behavior:'smooth',block:'start'});
    try{
      const r=await fetch(API+'/api/marketplace/compare?ids='+encodeURIComponent(m.compare.join(',')),{credentials:'same-origin',headers:{Accept:'application/json'}});
      if(!r.ok)throw new Error('Comparison failed ('+r.status+')');
      const d=await r.json();const agents=d.agents||[];
      const fmt=v=>Array.isArray(v)?(v.length?v.map(x=>typeof x==='string'?x:(x.tool_id||x.name||JSON.stringify(x))).join(', '):'—'):(v&&typeof v==='object'?Object.entries(v).filter(([,x])=>x!=null).map(([k,x])=>k+': '+x).join(' · ')||'—':String(v??'—'));
      host.innerHTML=`<section class="panel mt16"><div class="panel-head"><h3>Agent comparison</h3><span class="pill">${agents.length} agents · differences highlighted</span></div><div class="panel-body"><div class="table-wrap"><table class="table mkt-compare-table"><thead><tr><th></th>${agents.map(a=>`<th>${esc(a.name||a.agent_id)}<br><small>${esc(a.category||'')} · v${esc(a.version??'—')}</small></th>`).join('')}</tr></thead><tbody>${(d.comparison||[]).map(row=>`<tr class="${row.differs?'mkt-diff':''}"><td><b>${esc(row.label)}</b></td>${agents.map(a=>`<td>${esc(fmt(row.values[a.agent_id]))}</td>`).join('')}</tr>`).join('')}</tbody></table></div><div class="tag-row mt8">${agents.map(a=>`<button class="btn subtle" data-action="nav-agent" data-id="${esc(a.agent_id)}">Open ${esc(a.name||'agent')}</button>`).join('')}</div></div></section>`;
    }catch(err){host.innerHTML=`<div class="panel empty"><b>Comparison unavailable</b><p>${esc(err.message)}</p></div>`}
  }
  async function mktInstall(id){
    const host=$('#mkt-install-host');
    if(!host){await mktInstallConfirm(id,'');return}
    host.innerHTML='<div class="panel empty"><b>Checking installation…</b>Validating availability and dependencies.</div>';host.scrollIntoView({behavior:'smooth',block:'center'});
    try{
      const r=await fetch(API+'/api/marketplace/agents/'+encodeURIComponent(id)+'/install-check',{credentials:'same-origin',headers:{Accept:'application/json'}});
      const d=await r.json().catch(()=>({}));
      if(r.status===401){host.innerHTML=`<div class="panel empty"><b>Sign in required</b><p>Sign in to add an agent to your workspace.</p></div>`;return}
      if(!r.ok)throw new Error((d.detail&&d.detail.message)||d.detail||('Install check failed ('+r.status+')'));
      const deps=(d.dependencies||[]).map(x=>`<div class="setting-row"><span><b>${esc(x.name||x.tool_id)}</b><small>${esc(x.tool_id)} · ${esc(x.provider_id||'')} · ${esc(x.capability||'')}</small></span><span class="status ${x.status==='available'?'':'warn'}">${esc(x.status)}</span></div>`).join('')||'<p class="small-note">No tool dependencies declared.</p>';
      host.innerHTML=`<section class="panel mkt-install-panel"><div class="panel-head"><h3>Install agent</h3><span class="pill">${d.already_installed?'Already installed':'Ready to install'}</span></div><div class="panel-body"><p>${esc(d.message||'')}</p>${deps}${(d.missing_dependencies||[]).length?`<p class="small-note">Missing dependencies are reported honestly above; the agent may still install, but unavailable tools will not run.</p>`:''}<div class="tag-row mt8"><button class="btn subtle" data-action="mkt-install-cancel">Cancel</button>${d.already_installed?`<button class="btn primary" data-page="my-agents">Open in My Agents</button>`:`<button class="btn primary" data-action="mkt-install-confirm" data-id="${esc(id)}" data-version="${esc(d.version_id||'')}">Confirm install</button>`}</div></div></section>`;
    }catch(err){host.innerHTML=`<div class="panel empty"><b>Install check failed</b><p>${esc(err.message)}</p><button class="btn subtle" data-action="mkt-install-cancel">Dismiss</button></div>`}
  }
  async function mktInstallConfirm(id,version){
    const host=$('#mkt-install-host');
    try{
      const res=await post('/api/agents/'+encodeURIComponent(id)+'/install',version?{version_id:version}:{});
      await loadData();
      const already=res.already_installed;
      if(host)host.innerHTML=`<section class="panel mkt-handoff"><div class="panel-body"><b>${already?'Already installed — no duplicate created':'Agent added to your workspace'}</b><p class="small-note">Installation ${esc((res.installation||{}).installation_id||'')} is saved with its workspace association. Installation alone does not make an agent usable: configure its tools, validate readiness, then run a test.</p><div class="tag-row"><button class="btn primary" data-action="mkt-open-agent" data-id="${esc(id)}" data-tab="tools">1 · Configure agent</button><button class="btn subtle" data-action="mkt-open-agent" data-id="${esc(id)}" data-tab="overview">2 · Validate agent</button><button class="btn subtle" data-action="mkt-open-agent" data-id="${esc(id)}" data-tab="executions">3 · Test agent</button><button class="btn subtle" data-page="my-agents">Open in My Agents</button><button class="btn subtle" data-action="mkt-install-cancel">Dismiss</button></div></div></section>`;
      toast(already?'Agent already installed in this workspace':'Agent installed — find it in My Agents');
      if(state.page==='marketplace')await mktFetch(false);else render(state.page);
    }catch(err){
      if(host)host.innerHTML=`<section class="panel"><div class="panel-body"><b>Installation failed</b><p class="small-note">${esc(err.message)}</p><div class="tag-row"><button class="btn primary" data-action="mkt-install" data-id="${esc(id)}">Retry install check</button><button class="btn subtle" data-action="mkt-install-cancel">Dismiss</button></div></div></section>`;
      toast(err.message,true);
    }
  }
  function mktEvidenceHTML(agent){
    if(!agent)return '';
    const t=agent.trust_summary||{};
    const trustHTML=(t.evidence_level==='none'||t.overall_score==null)
      ? '<p class="small-note">This agent has not been evaluated yet — no recorded calls, probes or ratings for its providers. No score is shown.</p>'
      : `<div class="kv-grid"><span><label>Measured trust</label><b>${Number(t.overall_score).toFixed(2)}</b></span><span><label>Evidence level</label><b>${esc(t.evidence_level)}</b></span><span><label>Observations</label><b>${esc(t.evidence||0)}</b></span><span><label>Contradictions</label><b>${esc(t.contradictions||0)}</b></span></div>`;
    const depRows=(agent.dependencies||[]).filter(d=>d.provider_id).map(d=>`<div class="setting-row"><span><b>${esc(d.provider_id)} · ${esc(d.capability||'')}</b><small>${esc(d.name||d.tool_id)}</small></span><span class="pill">${d.trust!=null?'trust '+Number(d.trust).toFixed(2):'no measured trust'}</span></div>`).join('');
    const exRows=(agent.examples||agent.supported_operations||[]).map(x=>`<div class="setting-row"><span><b>${esc(x.name||x.title||x.tool_id)}</b><small>${esc(x.description||'')} · ${esc(x.capability||'')} · ${esc(x.provider_id||'')}</small></span><span class="pill">${esc(x.status||'available')}</span></div>`).join('');
    return `<h3>Marketplace compatibility</h3><p class="small-note">${esc((agent.compatibility||{}).suitable_for||agent.summary||'')}</p>${(agent.limitations||[]).map(l=>`<div class="setting-row"><span><b>Limitation</b><small>${esc(l)}</small></span></div>`).join('')}<div class="kv-grid"><span><label>Missing dependencies</label><b>${esc((agent.missing_dependencies||[]).join(', ')||'None')}</b></span><span><label>Providers</label><b>${esc((agent.providers||[]).join(', ')||'—')}</b></span></div><h3>Trust &amp; evaluation evidence</h3>${trustHTML}${depRows}<h3>Supported operations &amp; examples</h3>${exRows||'<p class="small-note">No declared operations.</p>'}`;
  }
  function myAgents(){
    const toolsById=agentToolsMap();
    const allMine=state.myAgents||[];
    const statusF=state.myStatus||'';
    const source=statusF==='archived'?(state.archivedAgents||[]):allMine;
    const enriched=source.map(a=>{const lc=agentLifecycle(a,toolsById);const caps=a.capabilities||[];const healthy=caps.filter(c=>toolsById[c]&&toolsById[c].health&&toolsById[c].health.health_score>=50).length;const last=lastAgentRun(a);return{a,lc,inst:(state.data.installations||[]).find(i=>i.agent_id===a.agent_id),caps,unresolved:caps.filter(c=>!toolsById[c]).length,healthy,last}});
    const counts={registered:allMine.length,active:enriched.filter(x=>x.lc.key==='active'||x.lc.key==='executing').length,needs:enriched.filter(x=>x.lc.key==='needs_config').length,executing:enriched.filter(x=>x.lc.key==='executing').length,failed:enriched.filter(x=>x.lc.key==='failed').length};
    const q=(state.myQuery||'').toLowerCase();const cat=state.myCategory||'';const capq=(state.myCapQuery||'').toLowerCase();
    let rows=enriched.filter(x=>{
      if(statusF&&statusF!=='archived'&&x.lc.key!==statusF)return false;
      if(cat&&x.a.category!==cat)return false;
      if(capq&&!x.caps.join(' ').toLowerCase().includes(capq))return false;
      if(q&&!(x.a.name+' '+(x.a.summary||'')+' '+x.caps.join(' ')).toLowerCase().includes(q))return false;
      return true;
    });
    const sort=state.mySort||'updated';
    if(sort==='name')rows.sort((x,y)=>String(x.a.name||'').localeCompare(String(y.a.name||'')));
    else if(sort==='status'){const rank={executing:0,failed:1,needs_config:2,active:3,disabled:4,ready:5,draft:6,archived:7};rows.sort((x,y)=>(rank[x.lc.key]??9)-(rank[y.lc.key]??9))}
    const view=state.myView||'grid';const perPage=view==='grid'?9:12;
    const pages=Math.max(1,Math.ceil(rows.length/perPage));
    if(state.myPage==null)state.myPage=0;
    if(state.myPage>=pages)state.myPage=pages-1;
    if(state.myPage<0)state.myPage=0;
    const pageRows=rows.slice(state.myPage*perPage,(state.myPage+1)*perPage);
    const stCls=k=>({active:'',executing:'',failed:'fail',needs_config:'warn',archived:'warn'}[k]||'');
    const card=x=>`<article class="agent-card"><div class="agent-top"><div class="agent-icon">${esc(String(x.a.name||'A').trim().charAt(0).toUpperCase()||'A')}</div><div><h3 class="clickable-row" data-action="nav-agent" data-id="${esc(x.a.agent_id)}">${esc(x.a.name||x.a.agent_id)}</h3><small>${esc(x.a.category||'custom')} · v${esc(x.a.version??'—')} · ${esc((x.a.updated_at||'').slice(0,10))}</small></div></div><p>${esc(x.a.summary||'')}</p><div class="tag-row"><span class="status ${stCls(x.lc.key)}" title="${esc(x.lc.reason)}">${esc(x.lc.label)}</span>${x.caps.slice(0,3).map(c=>`<span class="tag">${esc(c)}</span>`).join('')}${x.caps.length>3?`<span class="tag">+${x.caps.length-3}</span>`:''}</div><p class="small-note">${esc(x.lc.reason)} · ${x.healthy}/${x.caps.length} tools healthy${x.last?(' · last run '+esc((x.last.created_at||'').slice(0,10))+' ('+esc(x.last.status||'')+')'):' · never run'}</p><div class="agent-foot"><span class="rating">${esc(x.a.version_status||'')}</span><span class="tag-row">${x.inst?`<button class="btn subtle" data-action="inst-toggle" data-id="${esc(x.inst.installation_id)}" data-enabled="${x.inst.enabled?1:0}">${x.inst.enabled?'Disable':'Enable'}</button>`:''}${x.a.archived_at?`<button class="btn subtle" data-action="agent-restore" data-id="${esc(x.a.agent_id)}">Restore</button>`:`<button class="btn subtle" data-action="nav-agent" data-id="${esc(x.a.agent_id)}">Manage</button>`}</span></div></article>`;
    const tableRows=pageRows.map(x=>`<tr><td><b class="clickable-row" data-action="nav-agent" data-id="${esc(x.a.agent_id)}">${esc(x.a.name||x.a.agent_id)}</b><br><small>${esc(x.a.summary||'')}</small></td><td><span class="status ${stCls(x.lc.key)}">${esc(x.lc.label)}</span><br><small>${esc(x.lc.reason)}</small></td><td>${esc(x.a.category||'')}</td><td>${esc(x.caps.slice(0,3).join(', '))}${x.caps.length>3?(' +'+(x.caps.length-3)):''}</td><td>${x.healthy}/${x.caps.length}</td><td>${x.last?esc((x.last.created_at||'').slice(0,10))+' ('+esc(x.last.status||'')+')':'—'}</td><td>${x.inst?`<button class="btn subtle" data-action="inst-toggle" data-id="${esc(x.inst.installation_id)}" data-enabled="${x.inst.enabled?1:0}">${x.inst.enabled?'Disable':'Enable'}</button>`:`<button class="btn subtle" data-action="nav-agent" data-id="${esc(x.a.agent_id)}">Manage</button>`}</td></tr>`).join('');
    const cats=[...new Set(allMine.map(a=>a.category).filter(Boolean))];
    const pager=pages>1?`<div class="pager"><button class="btn subtle" data-action="my-prev" ${state.myPage===0?'disabled':''}>← Prev</button><span class="small-note">Page ${state.myPage+1} of ${pages} · ${rows.length} agent(s)</span><button class="btn subtle" data-action="my-next" ${state.myPage>=pages-1?'disabled':''}>Next →</button></div>`:'';
    const body=view==='grid'
      ?(pageRows.length?`<div class="agent-grid">${pageRows.map(card).join('')}</div>${pager}`:`<div class="panel empty"><b>No agents match</b>Register an agent or adjust your filters.</div>`)
      :(pageRows.length?`<div class="panel"><div class="panel-body"><div class="table-wrap"><table class="table"><thead><tr><th>Agent</th><th>Status</th><th>Category</th><th>Capabilities</th><th>Tools healthy</th><th>Last run</th><th></th></tr></thead><tbody>${tableRows}</tbody></table></div>${pager}</div></div>`:`<div class="panel empty"><b>No agents match</b>Register an agent or adjust your filters.</div>`);
    return `${heading('My agents','Register, configure, test and manage the agents in your workspace.',btn('Register agent','open-create-agent',false)+btn('Explore marketplace','marketplace',true))}<div class="stat-strip"><div class="stat-cell"><label>Registered</label><strong>${counts.registered}</strong><small>owned agents</small></div><div class="stat-cell"><label>Active</label><strong>${counts.active}</strong><small>installed & enabled</small></div><div class="stat-cell"><label>Needs configuration</label><strong>${counts.needs}</strong><small>tools missing/unresolved</small></div><div class="stat-cell"><label>Executing</label><strong>${counts.executing}</strong><small>in running workflows</small></div><div class="stat-cell"><label>Failed recently</label><strong>${counts.failed}</strong><small>last run failed</small></div></div><div class="toolbar"><label class="searchbox">⌕ <input id="my-search" placeholder="Search agents, capabilities" value="${esc(state.myQuery||'')}"></label><label class="select-button"><select id="my-status-filter" aria-label="Filter by status"><option value="">All statuses</option><option value="active"${statusF==='active'?' selected':''}>Active</option><option value="executing"${statusF==='executing'?' selected':''}>Executing</option><option value="needs_config"${statusF==='needs_config'?' selected':''}>Configuration required</option><option value="failed"${statusF==='failed'?' selected':''}>Failed recently</option><option value="ready"${statusF==='ready'?' selected':''}>Ready</option><option value="draft"${statusF==='draft'?' selected':''}>Draft</option><option value="disabled"${statusF==='disabled'?' selected':''}>Disabled</option><option value="archived"${statusF==='archived'?' selected':''}>Archived</option></select></label><label class="select-button"><select id="my-category-filter" aria-label="Filter by category"><option value="">All categories</option>${cats.map(c=>`<option${cat===c?' selected':''}>${esc(c)}</option>`).join('')}</select></label><label class="searchbox"><input id="my-cap-filter" placeholder="Capability (e.g. open-meteo)" value="${esc(state.myCapQuery||'')}"></label><label class="select-button"><select id="my-sort" aria-label="Sort agents"><option value="updated"${sort==='updated'?' selected':''}>Recently updated</option><option value="name"${sort==='name'?' selected':''}>Name A–Z</option><option value="status"${sort==='status'?' selected':''}>Status</option></select></label><span class="tag-row"><button class="btn subtle ${view==='grid'?'primary':''}" data-action="my-view" data-view="grid">Grid</button><button class="btn subtle ${view==='list'?'primary':''}" data-action="my-view" data-view="list">List</button></span></div>${body}`;}
  function providers(){
    const all=arr(state.data.providerList||state.providers);
    const byProv={};all.forEach(p=>{(byProv[p.provider_id]=byProv[p.provider_id]||[]).push(p)});
    let provs=Object.entries(byProv).map(([pid,tools])=>{
      const avg=tools.reduce((s,p)=>s+((p.health&&p.health.health_score)||0),0)/Math.max(1,tools.length);
      return{pid,tools,avg,caps:[...new Set(tools.map(p=>p.capability).filter(Boolean))],modes:[...new Set(tools.map(p=>p.execution||p.mode).filter(Boolean))]};
    });
    const q=(state.providerQuery||'').toLowerCase();const f=state.providerFilter||'';const hf=state.providerHealth||'';
    provs=provs.filter(p=>{
      if(f&&!p.modes.join(' ').toLowerCase().includes(f))return false;
      if(hf==='healthy'&&p.avg<80)return false;
      if(hf==='degraded'&&p.avg>=80)return false;
      if(q&&!(p.pid+' '+p.tools.map(t=>t.tool_name+' '+t.tool_id+' '+(t.capability||'')).join(' ')).toLowerCase().includes(q))return false;
      return true;
    }).sort((a,b)=>b.avg-a.avg);
    if(state.providerPage==null)state.providerPage=0;
    const perPage=9;const pages=Math.max(1,Math.ceil(provs.length/perPage));
    if(state.providerPage>=pages)state.providerPage=pages-1;
    if(state.providerPage<0)state.providerPage=0;
    const pageItems=provs.slice(state.providerPage*perPage,(state.providerPage+1)*perPage);
    const tab=(k,l)=>`<button class="tab ${f===k?'active':''}" data-action="provider-tab" data-filter="${k}">${l}</button>`;
    const cards=pageItems.map(p=>`<article class="agent-card"><div class="agent-top"><div class="agent-icon">⌘</div><div><h3>${esc(p.pid)}</h3><small>${p.tools.length} tool(s) · ${esc(p.modes.join(' / '))}</small></div></div><p>${esc((p.tools[0].claims&&p.tools[0].claims[0]&&p.tools[0].claims[0].text)||'Provider catalogue entry.')}</p><div class="tag-row">${p.caps.slice(0,4).map(c=>`<span class="tag">${esc(c)}</span>`).join('')}</div><div class="agent-foot"><span class="status ${p.avg<50?'warn':''}">${Math.round(p.avg)}% avg health</span><button class="btn subtle" data-action="nav-provider" data-id="${esc(p.tools[0].tool_id)}">View tools</button></div></article>`).join('');
    const pager=pages>1?`<div class="pager"><button class="btn subtle" data-action="provider-prev" ${state.providerPage===0?'disabled':''}>← Prev</button><span class="small-note">Page ${state.providerPage+1} of ${pages} · ${provs.length} provider(s)</span><button class="btn subtle" data-action="provider-next" ${state.providerPage>=pages-1?'disabled':''}>Next →</button></div>`:'';
    return `${heading('Provider marketplace','Connect the models, APIs and tools your agents can use.',btn('Refresh providers','refresh-providers',false))}<div class="toolbar"><label class="searchbox">⌕ <input id="provider-filter" placeholder="Search providers, tools, capabilities" value="${esc(state.providerQuery||'')}"></label><div class="tabs">${tab('','All')}${tab('live','Live')}${tab('offline','Offline')}${tab('mock','Mock')}</div><label class="select-button"><select id="provider-health-filter" aria-label="Filter by health"><option value="">Any health</option><option value="healthy"${hf==='healthy'?' selected':''}>Healthy ≥80%</option><option value="degraded"${hf==='degraded'?' selected':''}>Degraded &lt;80%</option></select></label><span class="pill">${all.length} tools · ${Object.keys(byProv).length} providers</span></div>${pageItems.length?`<div class="agent-grid">${cards}</div>${pager}`:`<div class="panel empty"><b>No providers match</b>Try broadening your search or filters.</div>`}${providerMatchPanel()}`;}
  function ontology(){
    const o=state.data.ontology||{};
    const summary=o.summary||{};
    const allConcepts=arr(o);
    const roots=allConcepts.filter(c=>((c.parents||[]).includes('Concept')||!(c.parents||[]).length)).slice(0,9);
    const shownRoots=roots.length?roots:allConcepts.slice(0,9);
    const cx=300,cy=160;
    const focus=state.ontoFocus?allConcepts.find(c=>c.concept===state.ontoFocus):null;
    let graph;
    if(focus){
      const kids=allConcepts.filter(c=>(c.parents||[]).includes(focus.concept));
      const parents=(focus.parents||[]).map(p=>allConcepts.find(c=>c.concept===p)).filter(Boolean);
      const ring=[...parents,...kids].slice(0,12);
      const cx=320,cy=160;
      const fnodes=ring.map((c,i)=>{const a=(i/Math.max(1,ring.length))*Math.PI*2-Math.PI/2;return{c:c,x:Math.round(cx+Math.cos(a)*330),y:Math.round(cy+Math.sin(a)*118)}});
      const fedges=fnodes.map(n=>`<line class="graph-edge" x1="${cx}" y1="${cy}" x2="${n.x}" y2="${n.y}"/>`).join('');
      const fnodes2=fnodes.map(n=>`<g class="onto-node-link" data-action="onto-focus" data-name="${esc(n.c.concept)}"><circle class="graph-node" cx="${n.x}" cy="${n.y}" r="15"/><text class="graph-label" x="${n.x}" y="${n.y-20}" text-anchor="middle">${esc(n.c.concept)}</text></g>`).join('');
      graph=`<svg viewBox="0 0 640 320" role="img" aria-label="Ontology neighborhood graph">${fedges}<circle class="graph-node" cx="${cx}" cy="${cy}" r="26"/><text class="graph-label" x="${cx}" y="${cy+4}" text-anchor="middle">${esc(focus.concept)}</text>${fnodes2}</svg>`;
    }else{
    const nodes=shownRoots.map((c,i)=>{const a=(i/Math.max(1,shownRoots.length))*Math.PI*2-Math.PI/2;return{c:c,x:Math.round(cx+Math.cos(a)*235),y:Math.round(cy+Math.sin(a)*105)}});
    const edges=nodes.map(n=>`<line class="graph-edge" x1="${cx}" y1="${cy}" x2="${n.x}" y2="${n.y}"/>`).join('');
    const nodeEls=nodes.map(n=>`<g class="onto-node-link" data-action="onto-focus" data-name="${esc(n.c.concept)}"><circle class="graph-node" cx="${n.x}" cy="${n.y}" r="15"/><text class="graph-label" x="${n.x}" y="${n.y-20}" text-anchor="middle">${esc(n.c.concept)}</text></g>`).join('');
    graph=`<svg viewBox="0 0 640 320" role="img" aria-label="Ontology concept graph">${edges}<circle class="graph-node" cx="${cx}" cy="${cy}" r="24"/><text class="graph-label" x="${cx}" y="${cy+4}" text-anchor="middle">Concept</text>${nodeEls}</svg>`;
    }
    const proposals=state.data.proposals||[];
    const versions=state.data.ontologyVersion||{versions:[],count:0};
    return `${heading('Ontology explorer','Understand the knowledge model that gives agent discovery its semantic context.',btn('Generate proposal','ontology-generate'))}<div class="grid four mb16">${metric('Concepts',summary.concepts??'—','Governed knowledge graph','◎')}${metric('Capabilities',summary.capabilities??'—','Mapped capabilities','⌘')}${metric('Units',summary.units??'—','Canonical units','◈')}${metric('SHACL violations',(summary.violations||[]).length,'Latest validation result','⬡')}</div>${ontoStepper()}<div class="detail-layout"><section class="panel"><div class="panel-head"><h3>Knowledge graph</h3><span class="pill">${esc(summary.version||'Version not reported')}</span></div><div class="panel-body"><div class="graph-canvas">${graph}</div><div id="onto-inspector"></div><p class="small-note">Live graph rendered from the governed concept registry (${allConcepts.length} concepts). Click a node for details. Lifecycle: NVIDIA generation → Adapter → Normalization → Mapper → SHACL → Auditor → Human review → KG promotion.</p></div></section><div class="panel"><div class="panel-head"><h3>Concept index</h3></div><div class="panel-body"><label class="searchbox">⌕ <input id="onto-filter" placeholder="Filter concepts"></label><div class="onto-list" id="onto-list">${conceptRows(allConcepts.slice(0,40))}</div><p class="small-note">Showing first 40 of ${allConcepts.length}. Use the filter to narrow.</p></div></div></div><div class="grid two">${panel('Governance proposals',proposals.length?`<div class="activity-list">${proposals.map(p=>proposalRow(p)).join('')}</div>`:`<div class="empty"><b>No proposals in the governance store</b>Generate a proposal to start the governed ontology lifecycle.</div>`,'<span class="pill">NVIDIA lifecycle</span>')}${panel('Published versions',versions.count?versions.versions.map(v=>`<div class="setting-row"><span><b>${esc(v.version||v.id||'Version')}</b><small>${esc(v.created_at||'')}</small></span><span class="status">Published</span></div>`).join(''):`<div class="empty"><b>No published versions</b>Versions appear here after a proposal completes human approval and promotion.</div>`)}</div>`}

  function executions(){
    const all=state.execRows||arr(state.runs);
    const st=state.execStatus||'';const q=(state.execQuery||'').toLowerCase();
    const rows=all.filter(r=>(!st||r.status===st)&&(!q||JSON.stringify(r).toLowerCase().includes(q)));
    const done=rows.filter(r=>r.status==='completed').length;const failed=rows.filter(r=>r.status==='failed').length;
    const opt=(v,l)=>`<option value="${v}"${st===v?' selected':''}>${l}</option>`;
    return `${heading('Execution center','Inspect task runs, agent handoffs and execution evidence.',btn('Refresh runs','refresh-runs',false))}<div class="stat-strip"><div class="stat-cell"><label>Loaded executions</label><strong>${all.length}</strong><small>most recent 100</small></div><div class="stat-cell"><label>Completed (filtered)</label><strong>${done}</strong><small>current filter</small></div><div class="stat-cell"><label>Failed (filtered)</label><strong>${failed}</strong><small>current filter</small></div><div class="stat-cell"><label>Showing</label><strong>${rows.length}</strong><small>after filters</small></div><div class="stat-cell"><label>Gateway workers</label><strong>${(state.data.gatewayAgents||[]).filter(a=>a.connected).length}</strong><small>online now</small></div></div><div class="toolbar"><label class="select-button"><select id="exec-status-filter" aria-label="Filter by status"><option value="">All statuses</option>${opt('completed','Completed')}${opt('failed','Failed')}${opt('running','Running')}${opt('pending','Pending')}</select></label><label class="searchbox"><input id="exec-search" placeholder="Search task, tool, capability…" value="${esc(state.execQuery||'')}"></label></div><div class="grid two mb16"><section class="panel"><div class="panel-head"><h3>Agent collaboration trace</h3><span class="live-label">● persisted runs</span></div><div class="panel-body"><div class="collab"><div class="network-lines"></div><div class="agent-node core" data-action="collab-role" data-role="orchestrator"><i>A</i>Orchestrator</div><div class="agent-node n1" data-action="collab-role" data-role="planner"><i>▤</i>Planner</div><div class="agent-node n2" data-action="collab-role" data-role="mapper"><i>◎</i>Mapper</div><div class="agent-node n3" data-action="collab-role" data-role="broker"><i>⬡</i>Broker</div><div class="agent-node n4" data-action="collab-role" data-role="auditor"><i>✓</i>Auditor</div><div class="agent-node n5" data-action="collab-role" data-role="provider"><i>⌘</i>Provider</div></div><p class="small-note">Open a run below for its communication graph, subgoal DAG, messages and trace waterfall.</p></div></section>${panel('Execution timeline',activity(rows))}</div>${panel('Recent runs',executionsTable(rows,30))}`;}
  function trust(){const list=arr(state.data.trust);const scores=list.map(p=>p.trust_score).filter(v=>typeof v==='number');const avg=scores.length?(scores.reduce((a,b)=>a+b,0)/scores.length):null;const high=scores.filter(v=>v>=0.8).length;const rows=[...list].sort((a,b)=>(b.trust_score||0)-(a.trust_score||0)).slice(0,6);return `${heading('Trust & verification','Review provider reliability, evidence and audit outcomes.',btn('Run verification','trust-probe'))}<div class="grid three mb16">${metric('Trust records',list.length||'—','Providers with trust evidence','⬡')}${metric('Average trust score',avg!=null?avg.toFixed(2):'—','Across scored providers','✓')}${metric('High trust ≥ 0.8',high,'Providers meeting the bar','◎')}</div><div class="grid two">${panel('Verification results',rows.length?`<div class="activity-list">${rows.map(p=>`<div class="activity"><span class="activity-icon">⬡</span><div><b>${esc(p.tool_name||p.provider_id)}</b><p>${esc(p.capability||'')} · ${(p.claims||[]).length} claim(s) · ${p.calls||0} call(s)</p></div><time>${p.trust_score!=null?p.trust_score.toFixed(2):'—'}</time></div>`).join('')}</div>`:`<div class="empty"><b>No trust data returned</b>Provider trust evidence will appear here once the health endpoint reports scores.</div>`)}${panel('Trust policy',`<div class="setting-row"><span><b>Evidence required</b><small>Claims must be supported by verifiable evidence.</small></span><span class="status">Policy</span></div><div class="setting-row"><span><b>Audit before promotion</b><small>Ontology proposals require an audit stage.</small></span><span class="status">Policy</span></div><div class="setting-row"><span><b>Human approval</b><small>Governed graph promotion requires review.</small></span><span class="status">Policy</span></div>`)}</div>`}
  function analytics(){const a=state.data.analytics||{};const t=a.totals||{};const days=a.by_day||[];const tools=a.top_tools||[];const maxDay=Math.max(1,...days.map(d=>Number(d.tasks||0)));const maxTool=Math.max(1,...tools.map(x=>Number(x.tasks||0)));const bars=(items,label,val,max)=>items.map(x=>`<div class="bar-row"><span>${esc(label(x))}</span><svg class="bar-svg" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="2" width="100" height="6" rx="3" class="bar-track"/><rect x="0" y="2" width="${Math.round((Number(val(x))/max)*100)}" height="6" rx="3" class="bar-fill"/></svg><b>${esc(val(x))}</b></div>`).join('');
    return `${heading('Analytics','Understand platform usage, execution quality and agent performance.',btn('Refresh','refresh-all',false))}<div class="grid four mb16">${metric('Total executions',t.tasks??'—','Recorded tasks','⇄')}${metric('Success rate',t.success_rate!=null?`${Math.round(t.success_rate*100)}%`:'—',`${t.completed||0} completed`,'✓')}${metric('Active agents',state.agents.length,'Catalogue records','◈')}${metric('Average latency',t.average_latency_ms!=null?`${Math.round(t.average_latency_ms)} ms`:'—','Across recorded tasks','◷')}</div><div class="grid two">${panel('Execution volume',days.length?bars(days,d=>d.date,d=>d.tasks,maxDay):`<div class="empty"><b>No executions recorded</b>Volume will appear here after tasks run.</div>`)}${panel('Top tools',tools.length?bars(tools,x=>x.tool_id,x=>x.tasks,maxTool):`<div class="empty"><b>No tool usage yet</b>Tool usage will appear here after tasks run.</div>`)}${panel('Gateway workers',`<div class="setting-row"><span><b>Connected workers</b><small>Gateway-registered agents currently connected</small></span><span class="status">${(state.data.gatewayAgents||[]).filter(a=>a.connected).length}</span></div>`)}${panel('Notes',`<p class="small-note">All figures come from the live analytics endpoint for this workspace.</p>`)}</div>`}
  function settings(){const me=state.me||{};const s=me.settings||{};const u=me.user||{};const ws=me.workspace||{};const sw=(k,on)=>`<span class="switch ${on?'on':''}" data-setting="${k}"></span>`;return `${heading('Settings','Configure your workspace preferences and platform connections.',btn('Save settings','save-settings'))}<div class="detail-layout"><div class="panel"><div class="panel-head"><h3>Workspace preferences</h3></div><div class="panel-body"><div class="field"><label>Workspace</label><input value="${esc(ws.name||'Personal workspace')}" id="workspace-name" readonly></div><div class="field"><label>Signed in as</label><input value="${esc(u.email||'')}" readonly></div><div class="setting-row"><span><b>Execution notifications</b><small>Notify when a task finishes or fails.</small></span>${sw('notifications',s.notifications!==false)}</div><div class="setting-row"><span><b>Email notifications</b><small>Email summaries of finished tasks.</small></span>${sw('email_notifications',!!s.email_notifications)}</div><div class="setting-row"><span><b>Offline mode</b><small>Use deterministic offline provider fixtures.</small></span>${sw('offline_mode',!!s.offline_mode)}</div><div class="setting-row"><span><b>Theme preference</b><small>Saved to your account (this shell is light).</small></span><select id="setting-theme"><option value="light"${s.theme==='light'?' selected':''}>Light</option><option value="dark"${s.theme==='dark'?' selected':''}>Dark</option></select></div><div class="setting-row"><span><b>Session</b><small>Sign out of this workspace.</small></span><button class="btn subtle" data-action="sign-out">Sign out</button></div></div></div><div class="panel"><div class="panel-head"><h3>API connection</h3></div><div class="panel-body"><div class="field"><label>Backend base URL</label><input id="api-base" placeholder="Same origin (default)" value="${esc(API)}"></div><p class="small-note">The application uses same-origin API requests by default. Set a backend URL only when your deployment separates frontend and API hosts.</p><button class="btn primary" data-action="save-api">Apply connection</button></div></div></div>`}
  function admin(){return `${heading('Administration','Monitor platform services and manage operational access.',btn('Refresh status','refresh-all',false))}<div class="grid three mb16">${metric('Backend status',state.apiOnline?'Online':'Unavailable','Health endpoint','◉')}${metric('Agent records',state.agents.length,'Loaded from API','◈')}${metric('Provider records',state.providers.length,'Loaded from API','⌘')}</div><div class="grid two">${panel('Service connectivity',`<div class="setting-row"><span><b>API service</b><small>Application backend</small></span><span class="status ${state.apiOnline?'':'warn'}">${state.apiOnline?'Connected':'Unavailable'}</span></div><div class="setting-row"><span><b>Agent marketplace</b><small>${state.agents.length} records loaded</small></span><span class="status ${state.agents.length?'':'warn'}">${state.agents.length?'Data loaded':'No data'}</span></div><div class="setting-row"><span><b>Provider catalogue</b><small>${state.providers.length} records loaded</small></span><span class="status ${state.providers.length?'':'warn'}">${state.providers.length?'Data loaded':'No data'}</span></div><div class="setting-row"><span><b>Gateway workers</b><small>${(state.data.gatewayAgents||[]).filter(a=>a.connected).length} connected</small></span><span class="status">Live</span></div>`)}${panel('Operational note',`<p class="small-note">All counts on this page are live readings from the health, catalogue and gateway endpoints. Administrative write actions remain behind the backend's authorized admin endpoints.</p>`)}</div>`}
  function providerMatchPanel(){return panel('Ranked provider matches',`<form id="provider-match-form" class="toolbar match-form"><label class="searchbox">⌕ <input id="provider-match-q" placeholder="Describe the capability you need…"></label><label class="field cap-field"><span>Capability</span><input id="provider-match-capability" placeholder="GetWeatherForecast"></label><button class="btn primary" type="submit">Find matches</button></form><div id="provider-match-results"><p class="small-note">Matches appear here with ranking reasons and evidence from the capability marketplace.</p></div>`)}
  function conceptRows(list){return list.length?list.map(c=>`<div class="setting-row onto-row" data-action="onto-focus" data-name="${esc(c.concept)}"><span><b>${esc(c.concept)}</b><small>${esc(c.description||'')}</small></span><span class="pill">${esc((c.parents||[]).join(', ')||'root')}</span></div>`).join(''):`<p class="small-note">No concepts match.</p>`}
  function proposalRow(p){const id=p.proposal_id||p.id||'';const st=p.state||p.status||'unknown';const acts=['normalize','validate','audit','approve','reject','promote'].map(op=>`<button class="btn subtle" data-action="onto-act" data-op="${op}" data-id="${esc(id)}">${op}</button>`).join(' ');return `<div class="activity"><span class="activity-icon">⬡</span><div><b>${esc(p.title||p.name||id||'Proposal')}</b><p>${esc(p.summary||p.description||'')}</p><div class="tag-row">${acts}</div></div><span class="status">${esc(st)}</span></div>`}
  function showDetail(title,body){document.querySelector('.detail-overlay')?.remove();const d=document.createElement('div');d.className='detail-overlay';d.innerHTML=`<div class="panel detail-box"><div class="panel-head"><h3>${esc(title)}</h3><button class="btn subtle" data-close-detail>Close</button></div><div class="panel-body">${body}</div></div>`;d.addEventListener('click',e=>{if(e.target===d||e.target.closest('[data-close-detail]'))d.remove()});document.body.appendChild(d)}
  async function showAgentDetail(id){try{const r=await fetch(API+'/api/agents/'+encodeURIComponent(id),{credentials:'same-origin',headers:{Accept:'application/json'}});const a=r.ok?await r.json():{};const c=(state.agents.concat(state.myAgents||[])).find(x=>(x.agent_id||x.id)===id)||a.agent||a;showDetail(c.name||id,`<p>${esc(c.summary||c.description||'')}</p><div class="setting-row"><span><b>Category</b><small>${esc(c.category||'Agent')}</small></span><span class="status">${esc(c.version_status||'—')}</span></div><div class="tag-row">${(c.capabilities||[]).map(t=>`<span class="tag">${esc(typeof t==='string'?t:t.name)}</span>`).join('')}</div>${c.instructions?`<p class="small-note">${esc(c.instructions)}</p>`:''}<div class="tag-row"><button class="btn subtle" data-action="install-agent" data-id="${esc(c.agent_id||id)}">Install</button></div>`+(()=>{const inst=(state.data.installations||[]).find(i=>i.agent_id===(c.agent_id||id)&&i.enabled);return inst?`<form id="agent-run-form" class="toolbar"><input name="task" required placeholder="Describe the task for this agent…"><input type="hidden" name="inst" value="${esc(inst.installation_id)}"><button class="btn primary" type="submit">Run agent</button></form><div id="agent-run-result"></div>`:`<p class="small-note">Install this agent to run it with your data and tools.</p>`})())}catch(e){toast(e.message,true)}}
  async function showProviderDetail(id){const p=arr(state.data.providerList).find(x=>x.provider_id===id);if(!p){toast('Provider not found in catalogue',true);return}let trustInfo='';try{const r=await fetch(API+'/api/trust/'+encodeURIComponent(id),{credentials:'same-origin'});if(r.ok){const t=await r.json();trustInfo=`<div class="setting-row"><span><b>Trust endpoint</b><small>${esc(JSON.stringify(t).slice(0,220))}</small></span></div>`}}catch(e){}showDetail(p.tool_name||id,`<div class="setting-row"><span><b>${esc(p.capability||'')}</b><small>${esc(p.tool_id||'')} · ${esc(p.mode||'')} · ${esc(p.execution||'')}</small></span><span class="status">${p.health?('Health '+Math.round(p.health.health_score||0)+'%'):'—'}</span></div>${(p.claims||[]).map(c=>`<div class="setting-row"><span><b>${esc(c.label||'Claim')}</b><small>${esc(c.text||'')}</small></span><span class="pill">${esc(c.evidence||'')}</span></div>`).join('')}${trustInfo}`)}
  async function showRunDetail(id){try{const r=await fetch(API+'/api/tasks/'+encodeURIComponent(id),{credentials:'same-origin',headers:{Accept:'application/json'}});if(!r.ok)throw new Error('Run not found ('+r.status+')');const t=await r.json();let msgs='';try{const mr=await fetch(API+'/api/tasks/'+encodeURIComponent(id)+'/messages',{credentials:'same-origin'});if(mr.ok){const list=arr(await mr.json());msgs=list.length?activity(list):''}}catch(e){}showDetail('Run — '+(t.status||''),`<p>${esc(t.task||'')}</p><div class="setting-row"><span><b>Status</b><small>${esc(t.created_at||'')}</small></span><span class="status">${esc(t.status||'—')}</span></div>${t.answer?`<p class="small-note">${esc(String(t.answer).slice(0,600))}</p>`:''}${msgs}`)}catch(e){toast(e.message,true)}}
  function showConceptDetail(name){const c=arr(state.data.ontology).find(x=>x.concept===name);if(!c){toast('Concept not found',true);return}showDetail(c.concept,`<p>${esc(c.description||'')}</p><div class="setting-row"><span><b>Parents</b><small>${esc((c.parents||[]).join(', ')||'—')}</small></span></div><div class="setting-row"><span><b>Fields</b><small>${esc((c.fields||[]).join(', ')||'—')}</small></span></div>`)}
  async function loadWfRuns(wid){try{const r=await fetch(API+'/api/workflows/'+encodeURIComponent(wid)+'/runs',{credentials:'same-origin',headers:{Accept:'application/json'}});state.workflowRuns=r.ok?arr(await r.json()):[];if(state.data)state.data.workflowRuns=state.workflowRuns}catch(e){state.workflowRuns=[]}}
  function stepRow(){return `<div class="step-row"><label class="field"><span>Agent installation</span><select class="wf-inst">${(state.data.installations||[]).map(i=>`<option value="${esc(i.installation_id)}">${esc(i.name||i.installation_id)}</option>`).join('')||'<option value="">No installations</option>'}</select></label><label class="field"><span>Depends on</span><select class="wf-dep"></select></label><label class="chk-row"><input type="checkbox" class="wf-approval"> Require approval</label><button type="button" class="btn subtle" data-action="wf-remove-step">Remove</button></div>`}
  function refreshStepDeps(){document.querySelectorAll('#wf-steps .step-row').forEach((row,idx)=>{const sel=row.querySelector('.wf-dep');if(!sel)return;const cur=sel.value;sel.innerHTML=`<option value="">Start</option>`+Array.from({length:idx},(_,k)=>`<option value="${k}">After step ${k+1}</option>`).join('');if(cur!==''&&Number(cur)<idx)sel.value=cur})}
  function wfChain(w,instById){
    const nodes=((w.graph||{}).nodes)||[];
    if(!nodes.length)return '<p class="small-note">No steps saved.</p>';
    const bw=118,gap=30,pitch=bw+gap;
    const boxes=nodes.map((n,i)=>{const x=i*pitch+gap/2;const label=String((instById[n.installation_id]||{}).name||n.id);return `<rect x="${x}" y="12" width="${bw}" height="42" rx="10" class="graph-node"/><text class="graph-label" x="${x+bw/2}" y="31" text-anchor="middle">${esc(label.length>16?label.slice(0,15)+'…':label)}</text><text class="graph-label" x="${x+bw/2}" y="46" text-anchor="middle">${esc(n.id)}${n.require_approval?' · approval':''}</text>`}).join('');
    const arrows=nodes.slice(1).map((n,i)=>{const x1=i*pitch+gap/2+bw;const x2=(i+1)*pitch+gap/2;return `<line class="graph-edge" x1="${x1}" y1="33" x2="${x2}" y2="33"/>`}).join('');
    return `<svg class="wf-svg" viewBox="0 0 ${nodes.length*pitch-gap/2} 66" role="img" aria-label="Workflow execution order">${arrows}${boxes}</svg>`;
  }
  function showCreateAgent(){
    const tools=[...new Set(arr(state.data.providerList).map(p=>p.tool_id).filter(Boolean))].slice(0,60);
    showDetail('Register agent',`<form id="create-agent-form"><div class="field"><label>Name</label><input name="name" required placeholder="e.g. Weather Comparison Agent"></div><div class="field"><label>Category</label><input name="category" value="custom"></div><div class="field"><label>Summary</label><input name="summary" required placeholder="What this agent does"></div><div class="field"><label>Instructions</label><textarea name="instructions" rows="3" required placeholder="How the agent should work (required by the backend)"></textarea></div><div class="field"><label>Visibility</label><select name="visibility"><option value="private">Private</option><option value="public">Public</option></select></div><div class="field"><label>Capabilities (provider tools)</label><div class="cap-list">${tools.map(t=>`<label><input type="checkbox" class="cap-check" value="${esc(t)}"> ${esc(t)}</label>`).join('')||'<p class="small-note">No provider tools loaded.</p>'}</div><p class="small-note">Unknown tool IDs are rejected by the backend.</p></div><button class="btn primary" type="submit">Register agent</button></form>`);
  }
  function showWfRunForm(wid,name){showDetail('Run workflow — '+(name||''),`<form id="wf-run-form"><input type="hidden" name="wid" value="${esc(wid)}"><div class="field"><label>Task for the workflow to execute</label><textarea name="input" rows="2" required placeholder="Describe what the workflow should do…"></textarea></div><p class="small-note">Runs as a durable, checkpointed execution in the background. Steps requiring approval will pause for your review.</p><button class="btn primary" type="submit">Start durable run</button></form>`)}
  async function showWfRunDetail(id){
    try{const r=await fetch(API+'/api/workflow-runs/'+encodeURIComponent(id),{credentials:'same-origin',headers:{Accept:'application/json'}});if(!r.ok)throw new Error('Run not found ('+r.status+')');const run=(await r.json()).run||{};
    const steps=(run.result&&run.result.steps)||[];
    const acts=run.status==='awaiting_approval'?`<div class="tag-row"><button class="btn primary" data-action="wf-approve" data-id="${esc(id)}">Approve step</button><button class="btn subtle" data-action="wf-reject" data-id="${esc(id)}">Reject</button></div>`:run.status==='running'?`<div class="tag-row"><button class="btn subtle" data-action="wf-pause" data-id="${esc(id)}">Pause</button><button class="btn subtle" data-action="wf-run-refresh" data-id="${esc(id)}">Refresh</button></div>`:run.status==='paused'?`<div class="tag-row"><button class="btn primary" data-action="wf-resume" data-id="${esc(id)}">Resume</button></div>`:'';
    showDetail('Workflow run — '+esc(run.status||''),`<p>${esc(run.input_text||'')}</p><div class="setting-row"><span><b>Status</b><small>${esc((run.created_at||'').slice(0,16).replace('T',' '))}</small></span><span class="status">${esc(run.status||'—')}</span></div>${steps.length?`<div class="activity-list">${steps.map(s=>`<div class="activity"><span class="activity-icon">${s.status==='completed'?'✓':s.status==='failed'?'✕':'◈'}</span><div><b>${esc(s.step_id)} — ${esc(s.agent||'')}</b><p>${esc(String(s.error||s.answer||'').slice(0,220))}</p></div><time>${s.duration_ms!=null?Math.round(s.duration_ms)+' ms':''}</time></div>`).join('')}</div>`:'<p class="small-note">Step results will appear as execution progresses.</p>'}${acts}`)}catch(e){toast(e.message,true)}
  }
  function workflows(){
    const list=state.data.workflows||[];
    const instById={};(state.data.installations||[]).forEach(i=>{instById[i.installation_id]=i});
    const sel=state.selectedWorkflow||(list[0]&&list[0].workflow_id);
    const selW=list.find(w=>w.workflow_id===sel);
    const runs=state.workflowRuns||[];
    const runRows=runs.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Status</th><th>Input</th><th>Created</th><th></th></tr></thead><tbody>${runs.slice(0,10).map(r=>`<tr class="row-link" data-action="wf-detail" data-id="${esc(r.workflow_run_id||r.id||'')}"><td><span class="status ${r.status==='awaiting_approval'?'warn':''}">${esc(r.status||'—')}</span></td><td title="${esc(r.input_text||'')}">${esc(String(r.input_text||'').length>80?String(r.input_text).slice(0,80)+'…':(r.input_text||''))}</td><td>${esc((r.created_at||'').slice(0,16).replace('T',' '))}</td><td>→</td></tr>`).join('')}</tbody></table></div>`:`<div class="empty"><b>No runs yet</b>Start a durable run to see step-level execution here.</div>`;
    return `${heading('Workflows','Chain installed agents into validated, checkpointed pipelines with optional human approval at sensitive steps.',btn('Refresh','refresh-all',false))}<div class="panel mb16"><div class="panel-head"><h3>Workflow studio</h3><span class="tag-row"><button type="button" class="btn subtle" data-action="studio-zoom-out">Zoom −</button><button type="button" class="btn subtle" data-action="studio-zoom-in">Zoom +</button></span></div><div class="panel-body"><div class="field"><label>Workflow name</label><input id="studio-name" placeholder="e.g. Forecast approval pipeline"></div><div class="tag-row mb16"><button type="button" class="btn subtle" data-action="studio-add-node">+ Agent node</button><span class="small-note">Drag nodes to arrange. Click a node's right port, then another node's left port to connect a dependency. Click an edge to remove it. The backend validates cycles and installations on save; saving always creates a new workflow.</span></div><div id="studio-canvas" class="studio-canvas"><div id="studio-stage" class="studio-stage"><svg id="studio-edges" class="studio-edges" viewBox="0 0 1400 560"></svg><div id="studio-nodes"></div></div></div><div id="studio-config" class="mt8"><p class="small-note">No node selected. Click a node to configure it.</p></div><div class="tag-row"><button type="button" class="btn primary" data-action="studio-save">Save workflow</button><button type="button" class="btn subtle" data-action="studio-clear">Clear canvas</button></div></div></div>${list.length?`<div class="panel mb16"><div class="panel-head"><h3>Saved workflows</h3></div><div class="panel-body">${list.map(w=>`<div class="setting-row"><span><b>${esc(w.name||w.workflow_id)}</b><small>${esc((((w.graph||{}).nodes)||[]).length+' step(s) · v'+(w.version||1)+' · '+(w.created_at||'').slice(0,10))}</small></span><span class="tag-row"><button class="btn subtle" data-action="wf-select" data-id="${esc(w.workflow_id)}">Runs</button><button class="btn subtle" data-action="wf-validate" data-id="${esc(w.workflow_id)}">Validate</button><button class="btn subtle" data-action="wf-run-open" data-id="${esc(w.workflow_id)}" data-name="${esc(w.name||'')}">Run…</button><button class="btn subtle" data-action="studio-load" data-id="${esc(w.workflow_id)}">Edit in studio</button><button class="btn subtle" data-action="wf-delete" data-id="${esc(w.workflow_id)}">Delete</button></span></div>`).join('')}${selW?`<div>${wfDag(selW,instById)}<p class="small-note">Execution order: ${esc((((selW.graph||{}).nodes)||[]).map(n=>n.id+(n.require_approval?' (approval)':'')).join(' → '))}</p></div>`:''}</div></div>`:`<div class="panel mb16"><div class="panel-body"><div class="empty"><b>No saved workflows</b>Build one above from your installed agents to get started.</div></div></div>`}<div class="panel"><div class="panel-head"><h3>Workflow runs${selW?(' — '+esc(selW.name||'')):''}</h3></div><div class="panel-body">${sel?runRows:'<p class="small-note">Select a workflow to view its runs.</p>'}</div></div>`}
  function skills(){
    const list=state.data.skills||[];
    const inst=new Set((state.data.skillsInstalled||[]).map(i=>i.skill_id));
    return `${heading('Skills','Reusable instruction packs that teach agents how to perform a capability reliably.',btn('Refresh','refresh-all',false))}<div class="grid two mb16">${metric('Skill catalogue',list.length,'Published skills','✦')}${metric('Installed',inst.size,'In this workspace','✓')}</div>${list.length?`<div class="agent-grid">${list.map((sk,i)=>`<article class="agent-card"><div class="agent-top"><div class="agent-icon">${['✦','◈','◎','⬡','⌘'][i%5]}</div><div><h3>${esc(sk.name||sk.skill_id)}</h3><small>${esc(sk.category||'skill')} · v${esc(sk.version||'1.0.0')}</small></div></div><p>${esc(sk.summary||'')}</p><div class="tag-row">${(sk.tags||[]).map(t=>`<span class="tag">${esc(t)}</span>`).join('')}${(sk.capabilities||[]).map(t=>`<span class="tag">${esc(t)}</span>`).join('')}</div><div class="agent-foot"><span class="rating">${esc(sk.visibility||'')}</span>${inst.has(sk.skill_id)?'<span class="status">Installed</span>':`<button class="btn subtle" data-action="install-skill" data-id="${esc(sk.skill_id)}">Install</button>`}</div></article>`).join('')}</div>`:`<div class="panel empty"><b>No skills published</b>Skills appear here once they are published to the catalogue.</div>`}`}
  function documents(){
    const list=state.data.documents||[];
    const cols=state.data.collections||[];
    const stageChips=d=>{const n=d.chunk_count??d.chunks??0;return `<span class="tag-row"><span class="pill">uploaded</span><span class="pill">${n>0?('chunked · '+n):'no chunks'}</span><span class="pill">${n>0&&d.text_chars>0?'searchable':'not indexed'}</span></span>`};
    const rows=list.map(d=>`<tr><td><b>${esc(d.name||d.document_id)}</b><br>${stageChips(d)}</td><td>${d.size_bytes?Math.round(d.size_bytes/102.4)/10:0} KB</td><td>${esc(d.chunk_count??d.chunks??'—')}</td><td>${esc(d.visibility||'—')}</td><td>${esc((d.created_at||'').slice(0,16).replace('T',' '))}</td><td><span class="tag-row"><button class="btn subtle" data-action="doc-chunks" data-id="${esc(d.document_id)}">Chunks</button><button class="btn subtle" data-action="delete-document" data-id="${esc(d.document_id)}">Delete</button></span></td></tr>`).join('');
    return `${heading('Documents','Knowledge sources your agents can ground answers in — chunked, indexed and searchable.',btn('Refresh','refresh-all',false))}<div class="panel mb16"><div class="panel-head"><h3>Upload document</h3></div><div class="panel-body"><form id="document-upload-form" class="toolbar match-form"><input type="file" name="file" required><button class="btn primary" type="submit">Upload</button></form><p class="small-note">Text is chunked and indexed for retrieval. Maximum 10 MB. Then test it in the RAG workspace.</p></div></div><div class="panel mb16"><div class="panel-head"><h3>Knowledge collections</h3></div><div class="panel-body"><form id="collection-form"><div class="field"><label>Collection name</label><input name="name" required placeholder="e.g. Geography notes"></div><div class="field"><label>Description</label><input name="description" placeholder="What this collection covers"></div><div class="field"><label>Documents</label><div class="cap-list">${list.map(d=>`<label><input type="checkbox" class="coll-doc-check" value="${esc(d.document_id)}"> ${esc(d.name||d.document_id)}</label>`).join('')||'<p class="small-note">Upload a document first.</p>'}</div></div><button class="btn primary" type="submit">Create collection</button></form>${cols.length?cols.map(c=>`<div class="setting-row"><span><b>${esc(c.name)}</b><small>${esc(c.description||'')} · ${(c.document_ids||[]).length} document(s)</small></span><button class="btn subtle" data-action="coll-delete" data-id="${esc(c.collection_id)}">Delete</button></div>`).join(''):'<p class="small-note">No collections yet. Attach a collection to an installed agent in its Tools & configuration tab.</p>'}</div></div><div class="panel"><div class="panel-head"><h3>Documents</h3><button class="btn subtle" data-page="rag">Test retrieval</button></div><div class="panel-body">${list.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Document</th><th>Size</th><th>Chunks</th><th>Visibility</th><th>Created</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`:'<div class="empty"><b>No documents yet</b>Upload a document to ground agent answers in your sources.</div>'}</div></div>`;}
  state.dagData=state.dagData||{};
  function dagGraph(dagId,nodes,edges){
    const NW=176,NH=54,GX=64,GY=22;
    const byId={};nodes.forEach(n=>{byId[n.id]=n});
    const incoming={};nodes.forEach(n=>{incoming[n.id]=[]});
    edges.forEach(([a,b])=>{if(incoming[b])incoming[b].push(a)});
    const depth={},seen={};
    function dep(id){if(depth[id]!=null)return depth[id];if(seen[id])return 0;seen[id]=1;const d=(incoming[id]||[]).reduce((m,p)=>Math.max(m,dep(p)+1),0);depth[id]=d;return d}
    nodes.forEach(n=>dep(n.id));
    const levels={};nodes.forEach(n=>{(levels[depth[n.id]]=levels[depth[n.id]]||[]).push(n)});
    const levelKeys=Object.keys(levels).map(Number);
    const maxCount=Math.max(1,...Object.values(levels).map(l=>l.length));
    const W=(Math.max(...levelKeys)+1)*(NW+GX)-GX+12;
    const H=Math.max(150,maxCount*(NH+GY)-GY+20);
    const pos={};
    Object.entries(levels).forEach(([d,arr])=>{const totalH=arr.length*(NH+GY)-GY;const y0=(H-totalH)/2;arr.forEach((n,i)=>{pos[n.id]={x:Number(d)*(NW+GX)+6,y:y0+i*(NH+GY)}})});
    state.dagData[dagId]={nodesById:byId,fit:{w:W,h:H}};
    const edgePaths=edges.filter(([a,b])=>pos[a]&&pos[b]).map(([a,b])=>{const p1=pos[a],p2=pos[b];const x1=p1.x+NW,y1=p1.y+NH/2,x2=p2.x,y2=p2.y+NH/2;const mx=(x1+x2)/2;return `<path class="dag-edge" marker-end="url(#${dagId}-arrow)" d="M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2-8} ${y2}"/>`}).join('');
    const nodeEls=nodes.map(n=>{const p=pos[n.id];return `<g class="dag-node ${n.status?'dag-node--'+esc(n.status):''}" data-action="dag-node" data-dag="${esc(dagId)}" data-node="${esc(n.id)}"><rect x="${p.x}" y="${p.y}" width="${NW}" height="${NH}" rx="12"/><text x="${p.x+12}" y="${p.y+22}">${esc(String(n.title||n.id).slice(0,26))}</text><text class="dag-sub" x="${p.x+12}" y="${p.y+39}">${esc(String(n.sub||n.status||'').slice(0,34))}</text></g>`}).join('');
    return `<div class="dag-tools"><button type="button" class="btn subtle" data-action="dag-zoom-out" data-dag="${esc(dagId)}">Zoom −</button><button type="button" class="btn subtle" data-action="dag-zoom-in" data-dag="${esc(dagId)}">Zoom +</button><button type="button" class="btn subtle" data-action="dag-fit" data-dag="${esc(dagId)}">Fit</button><span class="small-note">Drag to pan · scroll to zoom · click a node to inspect</span></div><div class="dag-viewport" data-dag="${esc(dagId)}"><svg class="dag-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Execution graph"><defs><marker id="${esc(dagId)}-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6" fill="none" stroke="#8fa0d8" stroke-width="1.4"/></marker></defs>${edgePaths}${nodeEls}</svg></div><div class="dag-inspector" id="${esc(dagId)}-inspector"><p class="small-note">Select a node to inspect its inputs, outputs and status.</p></div>`;
  }
  function dagInspect(dagId,nodeId){
    const d=state.dagData[dagId];const host=document.getElementById(dagId+'-inspector');if(!d||!host)return;
    const n=d.nodesById[nodeId];if(!n)return;
    const meta=n.meta||[['Status',n.status||'recorded'],['Details',n.sub||'']];
    host.innerHTML=`<div class="panel"><div class="panel-head"><h3>${esc(n.title||n.id)}</h3><span class="status">${esc(n.status||'recorded')}</span></div><div class="panel-body"><div class="kv-grid">${meta.map(([k,v])=>`<span><label>${esc(k)}</label><b>${esc(v==null||v===''?'—':String(v))}</b></span>`).join('')}</div></div></div>`;
  }
  function dagViewport(dagId){return document.querySelector('.dag-viewport[data-dag="'+dagId+'"]')}
  function dagVB(vp){const svg=vp.querySelector('svg');let vb=(vp.dataset.vb||'').split(' ').map(Number);if(vb.length!==4||vb.some(isNaN))vb=(svg.getAttribute('viewBox')||'0 0 600 300').split(' ').map(Number);return vb}
  function dagApply(vp,vb){vp.dataset.vb=vb.join(' ');const svg=vp.querySelector('svg');if(svg)svg.setAttribute('viewBox',vb.join(' '))}
  document.addEventListener('pointerdown',e=>{const vp=e.target.closest('.dag-viewport');if(!vp)return;vp._drag={x:e.clientX,y:e.clientY,vb:dagVB(vp),moved:false}});
  document.addEventListener('pointermove',e=>{document.querySelectorAll('.dag-viewport').forEach(vp=>{const d=vp._drag;if(!d)return;const r=vp.getBoundingClientRect();const sx=d.vb[2]/Math.max(1,r.width);const sy=d.vb[3]/Math.max(1,r.height);if(Math.abs(e.clientX-d.x)+Math.abs(e.clientY-d.y)>4){d.moved=true;if(!d.captured){d.captured=true;try{vp.setPointerCapture(e.pointerId)}catch(err){}}}dagApply(vp,[d.vb[0]-(e.clientX-d.x)*sx,d.vb[1]-(e.clientY-d.y)*sy,d.vb[2],d.vb[3]])});});
  document.addEventListener('pointerup',e=>{const vp=e.target.closest&&e.target.closest('.dag-viewport');if(vp&&vp._drag){vp._justDragged=vp._drag.moved;delete vp._drag}});
  document.addEventListener('wheel',e=>{const vp=e.target.closest('.dag-viewport');if(!vp||!e.ctrlKey)return;e.preventDefault();const vb=dagVB(vp);const r=vp.getBoundingClientRect();const px=(e.clientX-r.left)/r.width,py=(e.clientY-r.top)/r.height;const f=e.deltaY>0?1.15:0.87;const nw=Math.min(6000,Math.max(120,vb[2]*f));const s=nw/vb[2];const nh=vb[3]*s;dagApply(vp,[vb[0]+px*vb[2]-px*nw,vb[1]+py*vb[3]-py*nh,nw,nh])},{passive:false});
  function agentDetailPage(){return `<div class="tag-row mb16"><button class="btn subtle" data-page="my-agents">← My agents</button><button class="btn subtle" data-page="marketplace">Marketplace</button></div><div id="agent-detail-host" class="panel"><div class="panel-body"><p class="small-note">Loading agent…</p></div></div>`}
  async function fillAgentDetail(id){
    const host=$('#agent-detail-host');if(!host)return;
    state.agentTab=state.agentTab||'overview';state.archiveArm=false;
    try{
      const [ar,rdr,rr,mr0]=await Promise.all([
        fetch(API+'/api/agents/'+encodeURIComponent(id)+'?archived=1',{credentials:'same-origin',headers:{Accept:'application/json'}}),
        fetch(API+'/api/agents/'+encodeURIComponent(id)+'/readiness',{credentials:'same-origin',headers:{Accept:'application/json'}}),
        fetch(API+'/api/agents/'+encodeURIComponent(id)+'/runs?limit=50',{credentials:'same-origin',headers:{Accept:'application/json'}}),
        fetch(API+'/api/marketplace/agents/'+encodeURIComponent(id),{credentials:'same-origin',headers:{Accept:'application/json'}}).catch(()=>null)
      ]);
      const a=ar.ok?await ar.json():{};
      const agent=a.agent||a;
      if(!agent||!(agent.agent_id||agent.id)){host.innerHTML='<div class="panel-body"><div class="empty"><b>Agent not found</b>It may have been deleted, archived under a different filter, or is not visible to your workspace.</div></div>';return}
      state.agentDetail={agent,readiness:rdr.ok?await rdr.json():null,runs:rr.ok?(await rr.json()).runs||[]:[],messages:null,market:mr0&&mr0.ok?(await mr0.json()).agent||null:null};
      renderAgentDetail();
    }catch(e){host.innerHTML='<div class="panel-body"><p class="small-note">'+esc(e.message)+'</p></div>'}
  }
  function renderAgentDetail(){
    const host=$('#agent-detail-host');if(!host||!state.agentDetail)return;
    const {agent}=state.agentDetail;
    const inst=(state.data.installations||[]).find(i=>i.agent_id===agent.agent_id);
    const mine=(state.myAgents||[]).some(x=>x.agent_id===agent.agent_id);
    const archived=!!agent.archived_at;
    const lc=agentLifecycle(agent,agentToolsMap());
    const tabBtn=(k,l)=>`<button class="btn subtle ${state.agentTab===k?'primary':''}" data-action="agent-tab" data-tab="${k}">${l}</button>`;
    const stCls={failed:'fail',needs_config:'warn',archived:'warn'}[lc.key]||'';
    const actions=[];
    if(mine&&agent.version_status!=='published'&&!archived)actions.push(`<button class="btn subtle" data-action="publish-agent" data-id="${esc(agent.agent_id)}">Publish</button>`);
    if(!inst&&agent.version_status==='published'&&!archived)actions.push(`<button class="btn subtle" data-action="install-agent-direct" data-id="${esc(agent.agent_id)}" data-version="${esc(agent.version_id||'')}">Install</button>`);
    if(inst&&agent.version_id&&inst.version_id!==agent.version_id&&agent.version_status==='published'&&!archived)actions.push(`<button class="btn subtle" data-action="install-agent-direct" data-id="${esc(agent.agent_id)}" data-version="${esc(agent.version_id||'')}">Update to latest version</button>`);
    if(inst&&!archived)actions.push(`<button class="btn subtle" data-action="inst-toggle" data-id="${esc(inst.installation_id)}" data-enabled="${inst.enabled?1:0}">${inst.enabled?'Disable':'Enable'}</button>`);
    if(inst&&!archived)actions.push(`<button class="btn subtle" data-action="inst-remove" data-id="${esc(inst.installation_id)}">Remove from workspace</button>`);
    if(mine&&!archived)actions.push(state.archiveArm?`<button class="btn subtle" data-action="agent-archive" data-id="${esc(agent.agent_id)}">Confirm archive</button>`:`<button class="btn subtle" data-action="agent-archive-arm">Archive</button>`);
    if(archived)actions.push(`<button class="btn primary" data-action="agent-restore" data-id="${esc(agent.agent_id)}">Restore agent</button>`);
    host.innerHTML=`<div class="panel-body"><div class="panel-head"><h3>${esc(agent.name||agent.agent_id)}</h3><span class="tag-row"><span class="status ${stCls}">${esc(lc.label)}</span><span class="pill">${esc(agent.category||'custom')}</span><span class="pill">v${esc(agent.version??'—')} · ${esc(agent.version_status||'')}</span></span></div><p>${esc(agent.summary||'')}</p><p class="small-note">${esc(lc.reason)}${archived?(' · archived '+esc(String(agent.archived_at).slice(0,10))):''}</p><div class="tag-row">${actions.join('')}</div></div><div class="panel-body"><div class="tabs">${tabBtn('overview','Overview')}${tabBtn('capabilities','Capabilities')}${tabBtn('tools','Tools & configuration')}${tabBtn('executions','Executions')}${tabBtn('communication','Communication')}${tabBtn('logs','Logs & health')}</div><div id="agent-tab-body"></div></div>`;
    renderAgentTab();
  }
  function renderAgentTab(){
    const body=$('#agent-tab-body');if(!body||!state.agentDetail)return;
    const {agent,readiness,runs}=state.agentDetail;
    const tab=state.agentTab||'overview';
    const toolsById=agentToolsMap();
    const inst=(state.data.installations||[]).find(i=>i.agent_id===agent.agent_id);
    const mine=(state.myAgents||[]).some(x=>x.agent_id===agent.agent_id);
    if(tab==='overview'){
      const issues=(readiness&&readiness.issues)||[];const checks=(readiness&&readiness.checks)||{};
      const lc=agentLifecycle(agent,toolsById);
      body.innerHTML=`<div class="kv-grid"><span><label>Agent ID</label><b>${esc(agent.agent_id)}</b></span><span><label>Category</label><b>${esc(agent.category||'—')}</b></span><span><label>Visibility</label><b>${esc(agent.visibility||'—')}</b></span><span><label>Version</label><b>v${esc(agent.version??'—')} (${esc(agent.version_status||'—')})</b></span><span><label>Registered</label><b>${esc((agent.created_at||'').slice(0,16).replace('T',' '))}</b></span><span><label>Last updated</label><b>${esc((agent.updated_at||'').slice(0,16).replace('T',' '))}</b></span><span><label>Owner</label><b>${mine?'Your workspace':'Another workspace (public)'}</b></span><span><label>Lifecycle</label><b>${esc(lc.label)} — ${esc(lc.reason)}</b></span></div>${agent.instructions?`<h3>Instructions</h3><p>${esc(agent.instructions)}</p>`:''}<div class="panel-head"><h3>Readiness</h3><button class="btn subtle" data-action="agent-revalidate">Re-validate</button></div>${readiness?`<p class="small-note">${readiness.ready?'No blocking issues. Warnings below are advisory.':'Blocking issues must be resolved before this agent is ready.'}</p>${issues.length?issues.map(i=>`<div class="setting-row"><span><b>${esc(i.code)}</b><small>${esc(i.message)}</small></span><span class="status ${i.severity==='error'?'fail':'warn'}">${esc(i.severity)}</span></div>`).join(''):'<p class="small-note">All checks passed.</p>'}<p class="small-note">Published: ${checks.published?'yes':'no'} · Installed: ${checks.installed?'yes':'no'} · Enabled: ${checks.enabled?'yes':'no'} · Capabilities: ${checks.capabilities_total??'—'} (${(checks.capabilities_unresolved||[]).length} unresolved)</p>`:'<p class="small-note">Readiness report unavailable.</p>'}`;
    }
    else if(tab==='capabilities'){
      const caps=agent.capabilities||[];
      const rows=caps.map(cid=>{const t=toolsById[cid];const h=(t&&t.health)||{};return `<div class="setting-row"><span><b>${esc(t?t.tool_name:cid)}</b><small>${esc(cid)}${t?(' · '+esc(t.provider_id)+' · '+esc(t.capability||'')):''}</small></span>${t?`<span class="tag-row"><span class="status ${h.health_score!=null&&h.health_score<50?'warn':''}">${h.health_score!=null?Math.round(h.health_score)+'% health':'—'}</span><button class="btn subtle" data-action="nav-provider" data-id="${esc(cid)}">Provider</button></span>`:'<span class="status fail">unresolved</span>'}</div>`}).join('');
      const schema=o=>{const s=typeof o==='string'?o:JSON.stringify(o||{});return s&&s!=='{}'&&s!=='[]'?`<pre class="small-note">${esc(s)}</pre>`:'<p class="small-note">No schema declared — free-text task input.</p>'};
      body.innerHTML=`${rows||'<p class="small-note">No capabilities declared. Attach tools in Tools & configuration.</p>'}<h3>Input schema</h3>${schema(agent.input_schema)}<h3>Output schema</h3>${schema(agent.output_schema)}<p class="small-note">Capability changes create a new draft version (max 30 tools, backend-validated against the catalogue).</p>${typeof mktEvidenceHTML==='function'?mktEvidenceHTML(state.agentDetail.market):''}`;
    }
    else if(tab==='tools'){
      const all=arr(state.data.providerList);
      const q=(state.agentToolQuery||'').toLowerCase();
      const caps=new Set(agent.capabilities||[]);
      const keysByProv={};(state.data.apiKeys||[]).forEach(k=>{keysByProv[k.provider]=true});
      const list=all.filter(p=>!q||JSON.stringify(p).toLowerCase().includes(q)).slice(0,40);
      const docs=(state.data.documents||[]);
      const defDocs=(inst&&inst.config&&inst.config.document_ids)||[];
      body.innerHTML=`<h3>Attached tools</h3>${mine?`<label class="searchbox"><input id="agent-tool-search" placeholder="Search tools to attach" value="${esc(state.agentToolQuery||'')}"></label><div class="cap-list cap-list-lg">${list.map(p=>`<label><input type="checkbox" class="agent-tool-check" value="${esc(p.tool_id)}" ${caps.has(p.tool_id)?'checked':''}> <span><b>${esc(p.tool_name||p.tool_id)}</b><small>${esc(p.provider_id)} · ${esc(p.capability||'')} · ${p.health&&p.health.health_score!=null?Math.round(p.health.health_score)+'%':'—'} · ${keysByProv[p.provider_id]?'key saved':'no key'}</small></span></label>`).join('')||'<p class="small-note">No tools match.</p>'}</div><div class="tag-row"><button class="btn primary" data-action="agent-save-tools">Save tools (new draft version)</button></div>`:'<p class="small-note">Only the workspace owner can change tool attachments.</p>'}<h3>Installation configuration</h3>${inst?`<p class="small-note">Default knowledge sources applied to runs that do not specify documents (max 20):</p><div class="cap-list">${docs.map(d=>`<label><input type="checkbox" class="agent-doc-check" value="${esc(d.document_id)}" ${defDocs.includes(d.document_id)?'checked':''}> ${esc(d.name||d.document_id)}</label>`).join('')||'<p class="small-note">No documents uploaded yet.</p>'}</div><div class="tag-row"><button class="btn subtle" data-action="agent-save-instconfig" data-id="${esc(inst.installation_id)}">Save default documents</button></div>`:'<p class="small-note">Install this agent to configure default documents.</p>'}${mine?`<h3>Definition</h3><form id="agent-config-form"><div class="field"><label>Name</label><input name="name" value="${esc(agent.name||'')}"></div><div class="field"><label>Purpose</label><input name="summary" value="${esc(agent.summary||'')}"></div><div class="field"><label>Category</label><input name="category" value="${esc(agent.category||'custom')}"></div><div class="field"><label>Visibility</label><select name="visibility"><option value="private"${agent.visibility==='private'?' selected':''}>Private</option><option value="public"${agent.visibility==='public'?' selected':''}>Public</option></select></div><div class="field"><label>Instructions</label><textarea name="instructions" rows="3">${esc(agent.instructions||'')}</textarea></div><button class="btn primary" type="submit">Save definition</button><p class="small-note">Saving instructions creates a new draft version — publish to make it live; existing installations keep their pinned version until updated.</p></form>`:''}`;
    }
    else if(tab==='executions'){
      const checks=(readiness&&readiness.checks)||{};
      const checkRow=(label,ok)=>`<div class="setting-row"><span><b>${esc(label)}</b></span><span class="status ${ok?'':'warn'}">${ok?'ok':'missing'}</span></div>`;
      const canRun=!!(inst&&inst.enabled&&!agent.archived_at);
      const tr=state.agentTestResult;
      body.innerHTML=`<h3>Test agent</h3>${checkRow('Published version',checks.published)}${checkRow('Installed in workspace',checks.installed)}${checkRow('Installation enabled',checks.enabled)}${checkRow('All tools resolved',!(checks.capabilities_unresolved||[]).length)}${canRun?`<form id="agent-test-form" class="toolbar"><input name="task" required placeholder="Test task for this agent…"><input type="hidden" name="inst" value="${esc(inst.installation_id)}"><button class="btn primary" type="submit">Run test</button></form>`:`<p class="small-note">Install (published) and enable this agent to run a real test execution.</p>`}<div id="agent-test-result">${tr?`<div class="setting-row"><span><b>${esc(tr.classification)}</b><small>${esc(tr.text||'')}</small></span><span class="status ${tr.classification==='Passed'?'':'fail'}">${esc(tr.status||'')}</span></div>${tr.taskId?`<button class="btn subtle" data-action="nav-exec" data-id="${esc(tr.taskId)}">Open execution trace</button>`:''}`:''}</div><h3>Execution history (${runs.length})</h3>${runs.length?runs.map(r=>`<div class="setting-row clickable-row" data-action="${r.kind==='workflow-step'?'nav-wfrun':'nav-exec'}" data-id="${esc(r.workflow_run_id||r.task_id||'')}"><span><b>${esc(r.kind==='workflow-step'?'Workflow step '+String(r.step_id||''):'Task')}</b><small>${esc(String(r.input||'').slice(0,110))}</small></span><span class="tag-row"><span class="status ${r.status==='failed'?'fail':r.status==='completed'?'':'warn'}">${esc(r.status||'—')}</span><span class="pill">${r.duration_ms!=null?Math.round(r.duration_ms)+' ms':''}</span></span></div>`).join(''):'<p class="small-note">No executions recorded for this agent yet.</p>'}`;
    }
    else if(tab==='communication'){
      body.innerHTML='<p class="small-note">Loading communication…</p>';
      (async()=>{
        let msgs=state.agentDetail.messages;
        if(!msgs){try{const r=await fetch(API+'/api/agents/'+encodeURIComponent(agent.agent_id)+'/messages?limit=200',{credentials:'same-origin',headers:{Accept:'application/json'}});msgs=r.ok?(await r.json()).messages||[]:[];state.agentDetail.messages=msgs}catch(e){msgs=[]}}
        const byTask={};msgs.forEach(m=>{(byTask[m.task_id]=byTask[m.task_id]||[]).push(m)});
        const groups=Object.entries(byTask).map(([tid,ms])=>`<div class="setting-row"><span><b>Task ${esc(String(tid).slice(0,18))}</b><small>${ms.length} message(s)</small></span><button class="btn subtle" data-action="nav-exec" data-id="${esc(tid)}">Open trace</button></div>${ms.map(m=>`<div class="activity"><span class="activity-icon">⇄</span><div><b>${esc(m.sender||'?')} → ${esc(m.recipient||'?')}</b><p>${esc(String(m.excerpt||'').slice(0,180))}</p></div><span class="pill">${esc(m.kind||'')}</span><time>${esc((m.timestamp||'').slice(11,19))}</time></div>`).join('')}`).join('');
        const wfSteps=runs.filter(r=>r.kind==='workflow-step');
        body.innerHTML=`${groups||'<p class="small-note">No inter-agent messages recorded for this agent runs yet (direct executions may still go through the runtime roles — open an execution trace to inspect).</p>'}${wfSteps.length?`<h3>Workflow delegations</h3>${wfSteps.map(r=>`<div class="setting-row clickable-row" data-action="nav-wfrun" data-id="${esc(r.workflow_run_id||'')}"><span><b>Step ${esc(r.step_id||'')}</b><small>${esc(String(r.output||r.error||'').slice(0,140))}</small></span><span class="status ${r.status==='failed'?'fail':''}">${esc(r.status||'')}</span></div>`).join('')}`:''}`;
      })();
    }
    else if(tab==='logs'){
      const caps=agent.capabilities||[];
      const healthRows=caps.map(cid=>{const t=toolsById[cid];if(!t)return `<div class="setting-row"><span><b>${esc(cid)}</b><small>unresolved in catalogue</small></span><span class="status fail">missing</span></div>`;const h=t.health||{};return `<div class="setting-row"><span><b>${esc(t.tool_name||cid)}</b><small>uptime ${h.uptime!=null?Math.round(h.uptime*100)+'%':'—'} · ${h.calls??0} calls · ${h.errors??0} errors · ${h.avg_latency_ms!=null?Math.round(h.avg_latency_ms)+' ms':'—'}</small></span><span class="status ${h.health_score!=null&&h.health_score<50?'warn':''}">${h.health_score!=null?Math.round(h.health_score)+'%':'—'}</span></div>`}).join('');
      const errors=runs.filter(r=>r.error);
      const audit=(state.data.auditEntries||[]).filter(e=>String(e.detail||'').includes(agent.agent_id)||String(e.action||'').startsWith('agent.'));
      body.innerHTML=`<h3>Dependency health</h3>${healthRows||'<p class="small-note">No tools attached.</p>'}<h3>Recent errors</h3>${errors.length?errors.map(r=>`<div class="setting-row"><span><b>${esc(r.kind==='workflow-step'?'Workflow step ':'Task ')}</b><small>${esc(String(r.error).slice(0,200))}</small></span></div>`).join(''):'<p class="small-note">No execution errors recorded.</p>'}<h3>Audit trail</h3>${audit.length?audit.slice(0,20).map(e=>`<div class="setting-row"><span><b>${esc(e.action||'')}</b><small>${esc(String(e.detail||'').slice(0,120))}</small></span><time>${esc((e.created_at||'').slice(0,16).replace('T',' '))}</time></div>`).join(''):'<p class="small-note">No audit entries for this agent in the recent window.</p>'}`;
    }
  }
  function providerDetailPage(){return `<button class="btn subtle mb16" data-page="providers">← Provider marketplace</button><div id="provider-detail-host" class="panel"><div class="panel-body"><p class="small-note">Loading provider…</p></div></div>`}
  async function fillProviderDetail(toolId){
    const host=$('#provider-detail-host');if(!host)return;
    const all=arr(state.data.providerList);
    const tool=all.find(p=>p.tool_id===toolId)||all.find(p=>p.provider_id===toolId);
    if(!tool){host.innerHTML='<div class="panel-body"><div class="empty"><b>Provider tool not found</b>It is not in the current catalogue.</div></div>';return}
    const siblings=all.filter(p=>p.provider_id===tool.provider_id);
    const healthEntry=arr(state.data.trust).find(p=>p.tool_id===tool.tool_id);
    const trustScore=healthEntry&&healthEntry.trust_score!=null?healthEntry.trust_score:tool.trust_score;
    const keys=(state.data.apiKeys||[]).filter(k=>k.provider===tool.provider_id);
    const h=tool.health||{};
    host.innerHTML=`<div class="panel-body"><div class="panel-head"><h3>${esc(tool.tool_name||tool.tool_id)}</h3><span class="tag-row"><span class="pill">${esc(tool.provider_id)}</span><span class="status ${h.health_score!=null&&h.health_score<50?'warn':''}">${h.health_score!=null?Math.round(h.health_score)+'% health':'—'}</span></span></div><div class="kv-grid"><span><label>Capability</label><b>${esc(tool.capability||'—')}</b></span><span><label>Tool ID</label><b>${esc(tool.tool_id)}</b></span><span><label>Mode</label><b>${esc(tool.mode||'—')}</b></span><span><label>Execution</label><b>${esc(tool.execution||'—')}</b></span><span><label>Trust score</label><b>${trustScore!=null?Number(trustScore).toFixed(2):'—'}</b></span><span><label>Uptime</label><b>${h.uptime!=null?Math.round(h.uptime*100)+'%':'—'}</b></span><span><label>Calls / errors</label><b>${h.calls??0} / ${h.errors??0}</b></span><span><label>Latency</label><b>${h.avg_latency_ms!=null?Math.round(h.avg_latency_ms)+' ms':'—'}</b></span></div><div class="tag-row"><button class="btn subtle" data-action="provider-verify" data-id="${esc(tool.tool_id)}">Verify with auditor</button><button class="btn subtle" data-action="refresh-all">Refresh health</button></div></div><div class="panel-body"><div class="panel-head"><h3>Tools from ${esc(tool.provider_id)}</h3></div><div class="panel-body">${siblings.map(s=>`<div class="setting-row clickable-row" data-action="nav-provider" data-id="${esc(s.tool_id)}"><span><b>${esc(s.tool_name||s.tool_id)}</b><small>${esc(s.tool_id)} · ${esc(s.capability||'')}</small></span><span class="status">${s.health&&s.health.health_score!=null?Math.round(s.health.health_score)+'%':'—'}</span></div>`).join('')}</div></div><div class="panel-body"><div class="panel-head"><h3>Claims & evidence</h3></div><div class="panel-body">${(tool.claims||[]).length?tool.claims.map(c=>`<div class="setting-row"><span><b>${esc(c.label||'Claim')}</b><small>${esc(c.text||'')}</small></span><span class="pill">${esc(c.evidence||'')}</span></div>`).join(''):'<p class="small-note">No claims recorded for this tool.</p>'}</div></div><div class="panel-body"><div class="panel-head"><h3>API key for ${esc(tool.provider_id)}</h3></div><div class="panel-body"><form id="provider-key-form" class="toolbar match-form"><input type="hidden" name="provider" value="${esc(tool.provider_id)}"><input type="password" name="value" required placeholder="Paste API key" autocomplete="off"><button class="btn primary" type="submit">Save key</button></form>${keys.length?keys.map(k=>`<div class="setting-row"><span><b>${esc(k.provider)}</b><small>${esc(k.masked||k.preview||'saved')}</small></span><button class="btn subtle" data-action="delete-key" data-id="${esc(k.provider)}">Delete</button></div>`).join(''):'<p class="small-note">No key saved for this provider. Keys are stored server-side and never shown again.</p>'}</div></div>`;
    $('#crumb')&&($('#crumb').textContent='Provider details');
  }
  function executionDetailPage(){return `<button class="btn subtle mb16" data-page="executions">← Execution center</button><div id="execution-detail-host"><div class="panel"><div class="panel-body"><p class="small-note">Loading execution…</p></div></div></div>`}
  async function fillExecutionDetail(taskId){
    const host=$('#execution-detail-host');if(!host)return;
    try{
      const [tr,mr]=await Promise.all([fetch(API+'/api/tasks/'+encodeURIComponent(taskId),{credentials:'same-origin',headers:{Accept:'application/json'}}),fetch(API+'/api/tasks/'+encodeURIComponent(taskId)+'/messages',{credentials:'same-origin',headers:{Accept:'application/json'}})]);
      if(!tr.ok)throw new Error('Execution not found ('+tr.status+')');
      const t=await tr.json();
      const messages=mr.ok?arr(await mr.json()):[];
      const goals=t.subgoals||[];
      const nodeStatus=t.status==='completed'?'completed':(t.status==='failed'?'failed':'recorded');
      const nodes=goals.map(g=>({id:g.id,title:g.capability||g.id,sub:`${g.intent||''}${g.description?(' — '+String(g.description).slice(0,40)):''}`,status:nodeStatus,meta:[['Status',t.status],['Capability',g.capability],['Intent',g.intent],['Branch',g.branch],['Depends on',(g.depends_on||[]).join(', ')||'—'],['Slots',JSON.stringify(g.slots||{})],['Description',g.description]]}));
      const edges=[];goals.forEach(g=>(g.depends_on||[]).forEach(d=>edges.push([d,g.id])));
      const dag=goals.length?dagGraph('exec-dag',nodes,edges):'';
      const userTask=String(t.task||'').includes('User request:')?String(t.task).split('User request:').pop().trim():String(t.task||'');
      const msgRows=messages.length?messages.map(m=>{const body=String(m.content||m.message||m.task||m.body||'').slice(0,180);return `<div class="activity"><span class="activity-icon">⇄</span><div><b>${esc(m.sender||'?')} → ${esc(m.recipient||'?')}</b><p>${esc(body)}</p></div><span class="pill">${esc(m.kind||'')}</span><time>${esc((m.timestamp||'').slice(11,19))}</time></div>`}).join(''):'<p class="small-note">No inter-agent messages recorded for this execution.</p>';
      host.innerHTML=`<section class="panel"><div class="panel-head"><h3>${esc(userTask.length>110?userTask.slice(0,110)+'…':userTask)}</h3><span class="status">${esc(t.status||'—')}</span></div><div class="panel-body"><div class="kv-grid"><span><label>Task ID</label><b>${esc(t.task_id||taskId)}</b></span><span><label>Created</label><b>${esc((t.created_at||'').slice(0,16).replace('T',' '))}</b></span><span><label>Duration</label><b>${t.duration_ms!=null?Math.round(t.duration_ms)+' ms':'—'}</b></span><span><label>Mode</label><b>${esc(t.mode||'—')} · ${esc(t.reasoning_mode||'')}</b></span></div>${(t.warnings||[]).length?'<p class="small-note">'+esc((t.warnings||[]).join('; '))+'</p>':''}${t.error?'<p class="small-note">'+esc(String(t.error))+'</p>':''}</div></section>${t.answer?`<section class="panel"><div class="panel-head"><h3>Answer</h3></div><div class="panel-body"><p>${esc(String(t.answer).slice(0,1200))}</p></div></section>`:''}${goals.length?`<section class="panel"><div class="panel-head"><h3>Execution DAG — ${goals.length} sub-goal(s)</h3></div><div class="panel-body">${dag}</div></section>`:''}${t.trace&&t.trace.length?`<section class="panel"><div class="panel-head"><h3>Execution trace</h3><span class="pill">${t.trace.length} event(s)</span></div><div class="panel-body">${traceBars(t)}</div></section>`:``}<section class="panel"><div class="panel-head"><h3>Communication graph</h3></div><div class="panel-body"><div id="exec-comm-host" class="comm-host">${commGraphHtml('exec',messages)}</div><div id="exec-comm-inspector"><p class="small-note">Select a node or connection to inspect messages.</p></div></div></section><section class="panel"><div class="panel-head"><h3>Agent communication</h3><span class="pill">${messages.length} message(s)</span></div><div class="panel-body"><div class="activity-list">${msgRows}</div></div></section>${(t.candidate_lists&&t.candidate_lists.length)?`<section class="panel"><div class="panel-head"><h3>Candidate tools considered</h3></div><div class="panel-body"><p class="small-note">${esc(JSON.stringify(t.candidate_lists).slice(0,600))}</p></div></section>`:''}`;
    }catch(e){host.innerHTML='<div class="panel"><div class="panel-body"><p class="small-note">'+esc(e.message)+'</p></div></div>'}
  }
  function workflowRunDetailPage(){return `<button class="btn subtle mb16" data-page="workflows">← Workflows</button><div id="wfrun-detail-host"><div class="panel"><div class="panel-body"><p class="small-note">Loading workflow run…</p></div></div></div>`}
  async function fillWorkflowRunDetail(runId){
    const host=$('#wfrun-detail-host');if(!host)return;
    try{
      const r=await fetch(API+'/api/workflow-runs/'+encodeURIComponent(runId),{credentials:'same-origin',headers:{Accept:'application/json'}});
      if(!r.ok)throw new Error('Workflow run not found ('+r.status+')');
      const run=(await r.json()).run||{};
      const wf=(state.data.workflows||[]).find(w=>w.workflow_id===run.workflow_id);
      const instById={};(state.data.installations||[]).forEach(i=>{instById[i.installation_id]=i});
      const gnodes=((wf&&wf.graph)||{}).nodes||[];
      const steps=(run.result&&run.result.steps)||[];
      const stepById={};steps.forEach(s=>{stepById[s.step_id]=s});
      const nodes=gnodes.map(n=>{const s=stepById[n.id];const st=s?s.status:(run.status==='completed'?'completed':'pending');return{id:n.id,title:(instById[n.installation_id]||{}).name||n.installation_id||n.id,sub:n.require_approval?'approval gate':(s?s.agent||'':'waiting'),status:st,meta:[['Step',n.id],['Agent',s?s.agent:(instById[n.installation_id]||{}).name||'—'],['Status',st],['Duration',s&&s.duration_ms!=null?Math.round(s.duration_ms)+' ms':'—'],['Attempts',s?(s.attempts+'/'+s.max_attempts):'—'],['Depends on',(n.depends_on||[]).join(', ')||'—'],['Require approval',n.require_approval?'yes':'no'],['Answer / error',s?String(s.error||s.answer||'').slice(0,300):'']]}});
      const edges=[];gnodes.forEach(n=>(n.depends_on||[]).forEach(d=>edges.push([d,n.id])));
      const dag=nodes.length?dagGraph('wfrun-dag',nodes,edges):'<p class="small-note">No graph definition available for this run.</p>';
      const acts=run.status==='awaiting_approval'?`<button class="btn primary" data-action="wf-approve" data-id="${esc(runId)}">Approve step</button><button class="btn subtle" data-action="wf-reject" data-id="${esc(runId)}">Reject run</button>`:run.status==='running'?`<button class="btn subtle" data-action="wf-pause" data-id="${esc(runId)}">Pause</button><button class="btn subtle" data-action="wf-run-refresh" data-id="${esc(runId)}">Refresh</button>`:run.status==='paused'?`<button class="btn primary" data-action="wf-resume" data-id="${esc(runId)}">Resume</button>`:'';
      const stepRows=steps.length?steps.map(s=>`<div class="activity"><span class="activity-icon">${s.status==='completed'?'✓':s.status==='failed'?'✕':'◈'}</span><div><b>${esc(s.step_id)} — ${esc(s.agent||'')}</b><p>${esc(String(s.error||s.answer||'').slice(0,240))}</p></div><time>${s.duration_ms!=null?Math.round(s.duration_ms)+' ms':''}</time></div>`).join(''):'<p class="small-note">No step results recorded yet.</p>';
      const total=run.result&&run.result.total_duration_ms!=null?Math.round(run.result.total_duration_ms)+' ms':'—';
      host.innerHTML=`<section class="panel"><div class="panel-head"><h3>${esc(wf?wf.name:run.workflow_id||'Workflow run')}</h3><span class="status ${run.status==='awaiting_approval'?'warn':''}">${esc(run.status||'—')}</span></div><div class="panel-body"><p>${esc(run.input_text||'')}</p><div class="kv-grid"><span><label>Run ID</label><b>${esc(run.workflow_run_id||runId)}</b></span><span><label>Created</label><b>${esc((run.created_at||'').slice(0,16).replace('T',' '))}</b></span><span><label>Finished</label><b>${run.finished_at?esc(String(run.finished_at).slice(0,16).replace('T',' ')):'—'}</b></span><span><label>Total duration</label><b>${total}</b></span></div>${acts?`<div class="tag-row">${acts}</div>`:''}</div></section><section class="panel"><div class="panel-head"><h3>Execution DAG</h3></div><div class="panel-body">${dag}</div></section><section class="panel"><div class="panel-head"><h3>Steps</h3></div><div class="panel-body"><div class="activity-list">${stepRows}</div></div></section>`;
    }catch(e){host.innerHTML='<div class="panel"><div class="panel-body"><p class="small-note">'+esc(e.message)+'</p></div></div>'}
  }
  function workflowRunsPage(){return `${heading('Workflow runs','Every durable and synchronous run across your saved workflows.',btn('Refresh','refresh-all',false))}<div class="panel"><div class="panel-body"><div id="wfruns-host"><p class="small-note">Loading runs…</p></div></div></div>`}
  async function mountWorkflowRuns(){
    const host=$('#wfruns-host');if(!host)return;
    const wfs=state.data.workflows||[];let all=[];
    for(const w of wfs){try{const r=await fetch(API+'/api/workflows/'+encodeURIComponent(w.workflow_id)+'/runs',{credentials:'same-origin',headers:{Accept:'application/json'}});if(r.ok){arr(await r.json()).forEach(x=>{x._wfName=w.name;all.push(x)})}}catch(e){}}
    all.sort((a,b)=>String(b.created_at||'').localeCompare(String(a.created_at||'')));
    state.allWfRuns=all;
    host.innerHTML=all.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Workflow</th><th>Status</th><th>Input</th><th>Created</th><th></th></tr></thead><tbody>${all.slice(0,30).map(r=>`<tr class="row-link" data-action="nav-wfrun" data-id="${esc(r.workflow_run_id||r.id||'')}"><td>${esc(r._wfName||r.workflow_id||'')}</td><td><span class="status ${r.status==='awaiting_approval'?'warn':''}">${esc(r.status||'—')}</span></td><td title="${esc(r.input_text||'')}">${esc(String(r.input_text||'').length>70?String(r.input_text).slice(0,70)+'…':(r.input_text||''))}</td><td>${esc((r.created_at||'').slice(0,16).replace('T',' '))}</td><td>→</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty"><b>No workflow runs yet</b>Start a run from the Workflows page.</div>';
  }
  function mountPage(page){
    if(page==='marketplace')mountMarketplace();
    else if(page==='agentDetail')fillAgentDetail(state.routeParam);
    else if(page==='providerDetail')fillProviderDetail(state.routeParam);
    else if(page==='executionDetail')fillExecutionDetail(state.routeParam);
    else if(page==='workflowRunDetail')fillWorkflowRunDetail(state.routeParam);
    else if(page==='workflow-runs')mountWorkflowRuns();
    else if(page==='my-agents')mountMyAgents();
    else if(page==='dashboard')initDashboard();
    else if(page==='collaboration')initCollab();
    else if(page==='executions')mountExecutions();
    else if(page==='workflows')renderStudio();
    else if(page==='monitoring')fillMetrics();
    else if(page==='ontology'&&typeof ontoMount==='function')ontoMount();
  }
  function collabRoleInfo(role){
    const runs=arr(state.runs);const latest=runs[0];
    const gw=state.data.gatewayAgents||[];const gwOn=gw.filter(a=>a.connected);
    const trust=arr(state.data.trust);const topTrust=trust.slice().sort((a,b)=>(b.trust_score||0)-(a.trust_score||0))[0];
    const onto=(state.data.ontology||{}).summary||{};
    const execBtn=latest&&latest.task_id?`<div class="tag-row"><button class="btn subtle" data-action="nav-exec" data-id="${esc(latest.task_id)}">Open latest execution</button></div>`:'';
    const M={
      orchestrator:['Orchestrator','Receives your request, coordinates the specialist agents and combines their results into the final answer.',latest?`<p class="small-note">Latest: ${esc(String(latest.task||'').slice(0,140))} — ${esc(latest.status||'')}</p>${execBtn}`:'<p class="small-note">No executions recorded yet.</p>'],
      planner:['Planner','Breaks the request into sub-goals with capabilities, slots and dependencies — visible as the execution DAG.',execBtn||'<p class="small-note">Sub-goals appear inside execution details after a task runs.</p>'],
      mapper:['Mapper','Maps each sub-goal to a governed capability in the ontology.',`<p class="small-note">${onto.capabilities??'—'} mapped capabilities across ${onto.concepts??'—'} concepts (version ${esc(onto.version||'—')}).</p><div class="tag-row"><button class="btn subtle" data-page="ontology">Open ontology</button></div>`],
      broker:['Broker','Selects and ranks provider tools by trust score, evidence and health.',topTrust?`<p class="small-note">Highest trust now: <b>${esc(topTrust.tool_name||topTrust.provider_id)}</b> (${Number(topTrust.trust_score||0).toFixed(2)}).</p><div class="tag-row"><button class="btn subtle" data-page="trust">Trust centre</button></div>`:'<p class="small-note">No trust evidence yet.</p>'],
      auditor:['Auditor','Verifies provider claims before execution and gates ontology promotion after SHACL validation.',`<p class="small-note">${(onto.violations||[]).length} SHACL violation(s) in the current ontology version.</p>`],
      provider:['Provider / Gateway workers','External workers and provider tools perform the actual execution. Live job events stream into the activity feed.',gwOn.length?gwOn.map(a=>`<div class="setting-row"><span><b>${esc(a.name||a.agent_id)}</b><small>${esc((a.capabilities||[]).join(', '))}</small></span><span class="status">online</span></div>`).join(''):'<p class="small-note">No gateway workers connected right now. Start one with the worker SDK demo to see live jobs.</p>']
    }[role]||['Agent',''];
    showDetail(M[0],`<p>${M[1]}</p>${M[2]||''}`);
  }
  function wfDag(w,instById){
    const nodes0=((w.graph||{}).nodes)||[];
    const nodes=nodes0.map(n=>({id:n.id,title:(instById[n.installation_id]||{}).name||n.installation_id||n.id,sub:n.require_approval?'approval gate':'step',status:'',meta:[['Step',n.id],['Installation',n.installation_id],['Agent',(instById[n.installation_id]||{}).name||'—'],['Depends on',(n.depends_on||[]).join(', ')||'—'],['Require approval',n.require_approval?'yes':'no'],['Retries',n.retries??0]]}));
    const edges=[];nodes0.forEach(n=>(n.depends_on||[]).forEach(d=>edges.push([d,n.id])));
    return dagGraph('wf-def',nodes,edges);
  }
  function ontoStepper(){
    const props=state.data.proposals||[];
    const stages=[['Generated','nvidia_generated'],['Normalized','ab_normalized'],['Validated','validated_unreviewed'],['Audited','auditor_verified'],['Approved','human_approved']];
    const counts={};props.forEach(p=>{const s=p.state||p.status||'unknown';counts[s]=(counts[s]||0)+1});
    const versions=state.data.ontologyVersion||{count:0};
    const chips=stages.map(([label,key])=>`<span class="step-chip"><b>${esc(label)}</b> · ${counts[key]||0}</span>`).join('<span class="step-arrow">→</span>');
    return `<div class="stepper mb16">${chips}<span class="step-arrow">→</span><span class="step-chip"><b>Promoted</b> · ${versions.count||0} version(s)</span><span class="step-chip">Proposals · ${props.length}</span></div>`;
  }
  function ontoMount(){
    const host=document.getElementById('onto-inspector');if(!host)return;
    const name=state.ontoFocus;const all=arr(state.data.ontology);
    if(!name){host.innerHTML='<p class="small-note">Click a concept node or index row to focus its neighborhood and inspect relationships.</p>';return}
    const c=all.find(x=>x.concept===name);if(!c){host.innerHTML='<p class="small-note">Concept not found.</p>';return}
    const kids=all.filter(x=>(x.parents||[]).includes(name));
    const navBtn=n=>`<button class="btn subtle" data-action="onto-focus" data-name="${esc(n)}">${esc(n)}</button>`;
    host.innerHTML=`<div class="panel"><div class="panel-head"><h3>${esc(c.concept)}</h3><span class="pill">${esc((c.parents||[]).join(', ')||'root concept')}</span></div><div class="panel-body"><p>${esc(c.description||'')}</p><label class="small-note">Parents</label><div class="tag-row">${(c.parents||[]).map(navBtn).join('')||'<span class="small-note">none</span>'}</div><label class="small-note">Children (${kids.length})</label><div class="tag-row">${kids.slice(0,14).map(x=>navBtn(x.concept)).join('')||'<span class="small-note">none</span>'}</div><label class="small-note">Fields</label><div class="tag-row">${(c.fields||[]).map(f=>`<span class="tag">${esc(f)}</span>`).join('')||'<span class="small-note">none declared</span>'}</div><div class="tag-row"><button class="btn subtle" data-action="onto-impact" data-name="${esc(c.concept)}">Impact analysis</button></div><div id="onto-impact-result"></div></div></div>`;
  }
  function evaluations(){
    const reports=state.data.evaluations||[];
    if(!reports.length)return `${heading('Evaluations','Benchmark suites that measure chain success, recovery and substitution behaviour.',btn('Refresh','refresh-all',false))}<div class="panel empty"><b>No evaluation reports</b>Reports appear here after a suite runs on the backend.</div>`;
    const sel=reports.find(r=>r.name===state.evalSel)||reports[0];
    const s=sel.summary||{};const m=s.metrics||{};
    const pct=v=>v!=null?Math.round(Number(v)*100)+'%':'—';
    const rows=(s.rows||[]).map(r=>`<tr><td>${esc(r.configuration||'')}</td><td>${esc(r.tasks??'—')}</td><td>${pct(r.success_rate)}</td><td>${r.recovered_from_failure?'yes':'no'}</td><td>${r.substitution_used?'yes':'no'}</td><td>${r.avg_latency_ms!=null?Math.round(r.avg_latency_ms)+' ms':'—'}</td></tr>`).join('');
    return `${heading('Evaluations','Benchmark suites that measure chain success, recovery and substitution behaviour.',btn('Refresh','refresh-all',false))}<div class="tag-row mb16">${reports.map(r=>`<button class="btn subtle ${sel.name===r.name?'primary':''}" data-action="eval-select" data-name="${esc(r.name)}">${esc(r.name)}</button>`).join('')}</div><div class="grid three mb16">${metric('Chain success rate',pct(m.chain_success_rate),'selected chain tasks','✓')}${metric('Recovery rate',pct(m.recovery_rate),'from injected failures','◎')}${metric('Substitution rate',pct(m.substitution_rate),'tool substitutions','⇄')}</div><div class="panel"><div class="panel-head"><h3>${esc(sel.name)} report</h3><span class="pill">${esc(s.mode||'')} · ${esc((s.generated_at||'').slice(0,16).replace('T',' '))}</span></div><div class="panel-body"><div class="kv-grid"><span><label>Suite</label><b>${esc(s.suite||sel.name)}</b></span><span><label>Configurations</label><b>${esc(s.configurations??'—')}</b></span><span><label>Average latency</label><b>${m.avg_latency_ms!=null?Math.round(m.avg_latency_ms)+' ms':'—'}</b></span><span><label>Failure task</label><b>${esc(String(s.failure_task||'').slice(0,80))}</b></span></div>${rows?`<div class="table-wrap"><table class="table"><thead><tr><th>Configuration</th><th>Tasks</th><th>Success</th><th>Recovered</th><th>Substitution</th><th>Latency</th></tr></thead><tbody>${rows}</tbody></table></div>`:'<p class="small-note">No per-configuration rows in this report.</p>'}</div></div>`}
  function audit(){
    const list=state.data.auditEntries||[];
    const q=(state.auditQuery||'').toLowerCase();
    const shown=q?list.filter(e=>JSON.stringify(e).toLowerCase().includes(q)):list;
    return `${heading('Audit log','Every recorded platform action in this workspace, newest first.',btn('Refresh','refresh-all',false))}<div class="toolbar"><label class="searchbox">⌕ <input id="audit-filter" placeholder="Filter by action or detail" value="${esc(state.auditQuery||'')}"></label><span class="pill">${shown.length} of ${list.length} entries</span></div><div class="panel"><div class="panel-body">${shown.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Action</th><th>Detail</th><th>Recorded</th></tr></thead><tbody>${shown.slice(0,100).map(e=>`<tr><td><span class="pill">${esc(e.action||'')}</span></td><td>${esc(String(e.detail||'').slice(0,120))}</td><td>${esc((e.created_at||'').slice(0,16).replace('T',' '))}</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty"><b>No audit entries match</b>Actions you take will be recorded here.</div>'}</div></div>`}
  function monitoring(){
    const mo=state.data.monitoring||{};
    const trust=(mo.trust||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
    const alerts=mo.drift_alerts||[];
    const breakers=mo.breakers||[];
    const trustRows=trust.slice(0,12).map(t=>`<tr><td>${esc(t.provider_id||'')}</td><td>${t.score!=null?Number(t.score).toFixed(2):'—'}</td><td>${esc(t.calls??'—')}</td><td>${esc(t.schema_pass??'—')}</td><td>${esc(t.probes??'—')}</td><td>${t.demoted?'<span class="status fail">demoted</span>':'<span class="status">tracked</span>'}</td></tr>`).join('');
    const alertRows=alerts.length?alerts.map(a=>`<div class="setting-row"><span><b>${esc(a.tool_id||a.alert_id||'alert')}</b><small>${esc((a.reasons||[]).join('; '))}</small></span><span class="status ${a.severity==='high'?'fail':a.severity==='medium'?'warn':''}">${esc(a.severity||'')}</span></div>`).join(''):'<p class="small-note">No drift alerts recorded. Drift is detected by comparing live provider behaviour against verified claims.</p>';
    const breakerRows=Array.isArray(breakers)&&breakers.length?breakers.map(b=>`<div class="setting-row"><span><b>${esc(b.tool_id||b.provider_id||b.name||'breaker')}</b><small>${esc(b.state||b.status||'')}</small></span></div>`).join(''):'<p class="small-note">No circuit breakers reported by the backend.</p>';
    const aud=mo.auditor||{};
    return `${heading('Monitoring','Live trust scores, drift alerts and circuit-breaker state reported by the platform.',btn('Refresh','refresh-all',false))}${metricsPanel()}<div class="grid two"><div class="panel"><div class="panel-head"><h3>Provider trust scores</h3><span class="pill">${esc(mo.mode||'')}</span></div><div class="panel-body">${trust.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Provider</th><th>Score</th><th>Calls</th><th>Schema pass</th><th>Probes</th><th>Status</th></tr></thead><tbody>${trustRows}</tbody></table></div>`:'<p class="small-note">No trust observations yet.</p>'}</div></div><div><section class="panel"><div class="panel-head"><h3>Drift alerts</h3></div><div class="panel-body">${alertRows}</div></section><section class="panel"><div class="panel-head"><h3>Circuit breakers</h3></div><div class="panel-body">${breakerRows}</div></section><section class="panel"><div class="panel-head"><h3>Auditor</h3></div><div class="panel-body"><p class="small-note">${esc(JSON.stringify(aud).slice(0,400)||'No auditor summary reported.')}</p></div></section></div></div>`}
  function registries(){
    const a2a=state.data.a2aAgents||[];
    const ext=state.data.externalAgents||[];
    const sources=state.data.discSources||[];
    const extRows=ext.length?ext.map(a=>{const card=a.card||{};const ep=a.endpoint_url||a.endpoint||'';return `<div class="setting-row"><span><b>${esc(card.name||a.name||ep)}</b><small>${esc(ep)}${card.description?(' · '+esc(String(card.description).slice(0,90))):''}</small></span><span class="tag-row">${ep?`<button class="btn subtle" data-action="ext-delete" data-id="${esc(ep)}">Remove</button>`:''}</span></div>`}).join(''):'<p class="small-note">No external agents registered in this workspace. Register one below — the endpoint is probed and its Agent Card verified before anything is stored.</p>';
    return `${heading('External registries','Built-in A2A role agents, registered external agents and discovery sources.',btn('Refresh','refresh-all',false))}<div class="panel mb16"><div class="panel-head"><h3>Register external agent</h3></div><div class="panel-body"><form id="registry-form" class="toolbar match-form"><input name="endpoint" required placeholder="https://agent.example.com/.well-known/agent-card.json" class="cap-field"><button class="btn primary" type="submit">Verify & register</button></form><p class="small-note">Only the endpoint is submitted — identity and skills are read from the agent's published Agent Card. Unsafe or unverifiable endpoints are refused.</p></div></div><div class="grid two"><div class="panel"><div class="panel-head"><h3>Built-in A2A agents</h3></div><div class="panel-body">${a2a.length?a2a.map(a=>`<div class="setting-row"><span><b>${esc(a.name||'')}</b><small>${esc(a.description||'')}</small></span><span class="tag-row"><span class="pill">${esc(a.capability||'')}</span><span class="status">${a.health&&a.health.health_score!=null?Math.round(a.health.health_score)+'%':'—'}</span></span></div>`).join(''):'<p class="small-note">No built-in agents reported.</p>'}</div></div><div><section class="panel"><div class="panel-head"><h3>Registered external agents</h3></div><div class="panel-body">${extRows}</div></section><section class="panel"><div class="panel-head"><h3>Discovery sources</h3></div><div class="panel-body">${sources.length?sources.map(s2=>`<div class="setting-row"><span><b>${esc(s2.name||s2.type||'')}</b><small>${esc(s2.description||'')}</small></span><span class="pill">${esc(s2.type||'')}</span></div>`).join(''):'<p class="small-note">No discovery sources reported.</p>'}</div></section></div></div>`}
  function schedules(){
    const list=state.data.schedules||[];
    const rows=list.length?list.map(s2=>`<tr><td title="${esc(s2.task||'')}">${esc(String(s2.task||'').length>80?String(s2.task).slice(0,80)+'…':(s2.task||''))}</td><td><span class="pill">${esc(s2.cadence||'')}</span></td><td>${esc((s2.next_run_at||'').slice(0,16).replace('T',' '))}</td><td>${s2.enabled?'<span class="status">enabled</span>':'<span class="status warn">disabled</span>'}</td><td><button class="btn subtle" data-action="sched-delete" data-id="${esc(s2.schedule_id||'')}">Delete</button></td></tr>`).join(''):'';
    return `${heading('Schedules','Recurring tasks executed by the workspace scheduler.',btn('Run due now','sched-run-due',false))}<div class="panel mb16"><div class="panel-head"><h3>New schedule</h3></div><div class="panel-body"><form id="schedule-form"><div class="field"><label>Task to run on cadence</label><textarea name="task" rows="2" required placeholder="Describe the recurring task…"></textarea></div><div class="field"><label>Cadence</label><select name="cadence"><option value="hourly">Hourly</option><option value="daily" selected>Daily</option><option value="weekly">Weekly</option></select></div><button class="btn primary" type="submit">Create schedule</button></form></div></div><div class="panel"><div class="panel-head"><h3>Scheduled tasks</h3></div><div class="panel-body">${list.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Task</th><th>Cadence</th><th>Next run</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`:'<div class="empty"><b>No schedules yet</b>Create one above to run a task on a cadence.</div>'}</div></div>`}
  function apiKeysPage(){
    const list=state.data.apiKeys||[];
    const provs=[...new Set(arr(state.data.providerList).map(p=>p.provider_id).filter(Boolean))].sort();
    const rows=list.length?list.map(k=>`<tr><td>${esc(k.provider||'')}</td><td>${esc(k.masked||k.preview||k.fingerprint||'saved (hidden)')}</td><td><button class="btn subtle" data-action="delete-key" data-id="${esc(k.provider||'')}">Delete</button></td></tr>`).join(''):'';
    return `${heading('API keys','Credentials your workspace uses to call provider APIs. Stored server-side; values are never shown again.',btn('Refresh','refresh-all',false))}<div class="panel mb16"><div class="panel-head"><h3>Save a key</h3></div><div class="panel-body"><form id="api-key-form" class="toolbar match-form"><label class="field cap-field"><span>Provider</span><select name="provider">${provs.map(p=>`<option>${esc(p)}</option>`).join('')||'<option value="">No providers loaded</option>'}</select></label><input type="password" name="value" required placeholder="Paste API key" autocomplete="off"><button class="btn primary" type="submit">Save key</button></form></div></div><div class="panel"><div class="panel-head"><h3>Saved keys</h3></div><div class="panel-body">${list.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Provider</th><th>Stored value</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`:'<div class="empty"><b>No keys saved</b>Save a provider key above to enable credentialed calls.</div>'}</div></div>`}
  function agentToolsMap(){const m={};arr(state.data.providerList).forEach(p=>{m[p.tool_id]=p});return m}
  function lastAgentRun(a){const runs=arr(state.runs||[]);if(!a.summary)return null;return runs.find(t=>t.task&&String(t.task).startsWith('Agent purpose: '+a.summary))||null}
  function agentLifecycle(a,toolsById){
    if(a.archived_at)return{key:'archived',label:'Archived',reason:'Archived '+String(a.archived_at).slice(0,10)+' — history preserved'};
    const inst=(state.data.installations||[]).find(i=>i.agent_id===a.agent_id);
    const caps=a.capabilities||[];
    const unresolved=caps.filter(c=>!toolsById[c]);
    if(state._executingAgents&&a.name&&state._executingAgents.has(a.name))return{key:'executing',label:'Executing',reason:'Participating in a running workflow'};
    if(!caps.length)return{key:'needs_config',label:'Configuration required',reason:'No tools attached'};
    if(unresolved.length)return{key:'needs_config',label:'Configuration required',reason:unresolved.length+' unresolved tool(s)'};
    const last=lastAgentRun(a);
    if(last&&last.status==='failed')return{key:'failed',label:'Failed recently',reason:'Last execution failed'};
    if(inst&&inst.enabled)return{key:'active',label:'Active',reason:'Installed and enabled'};
    if(inst)return{key:'disabled',label:'Disabled',reason:'Installed but disabled'};
    if(a.version_status==='published')return{key:'ready',label:'Ready',reason:'Published — install to activate'};
    return{key:'draft',label:'Draft',reason:'Not published yet'};
  }
  async function mountMyAgents(){
    if(state._executingAgents&&Date.now()-(state._executingAt||0)<30000)return;
    try{
      const wfs=state.data.workflows||[];const executing=new Set();
      for(const w of wfs){
        const r=await fetch(API+'/api/workflows/'+encodeURIComponent(w.workflow_id)+'/runs',{credentials:'same-origin',headers:{Accept:'application/json'}});
        if(!r.ok)continue;
        const runs=arr(await r.json()).filter(x=>x.status==='running');
        for(const run of runs){
          const dr=await fetch(API+'/api/workflow-runs/'+encodeURIComponent(run.workflow_run_id),{credentials:'same-origin',headers:{Accept:'application/json'}});
          if(!dr.ok)continue;
          const detail=(await dr.json()).run||{};
          ((detail.result||{}).steps||[]).forEach(s=>{if(s.agent)executing.add(s.agent)});
        }
      }
      state._executingAgents=executing;state._executingAt=Date.now();
    }catch(e){state._executingAgents=new Set();state._executingAt=Date.now()}
    if(state.page==='my-agents')render('my-agents');
  }
  async function loadArchivedAgents(){
    try{const r=await fetch(API+'/api/agents?archived=1',{credentials:'same-origin',headers:{Accept:'application/json'}});const d=r.ok?await r.json():{};state.archivedAgents=arr(d).filter(a=>a.archived_at)}catch(e){state.archivedAgents=[]}
  }
  async function patch(path,body){const r=await fetch(API+path,{method:'PATCH',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify(body)});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error((d.detail&&d.detail.message)||d.detail||('Request failed ('+r.status+')'));return d}
  function wizShowStep(n){
    state.wizStep=n;
    document.querySelectorAll('.wiz-step').forEach(el=>{el.hidden=Number(el.dataset.step)!==n});
    document.querySelectorAll('.wiz-chip').forEach(el=>{el.classList.toggle('active',Number(el.dataset.step)===n)});
    const back=document.querySelector('[data-action="wiz-back"]');if(back)back.hidden=n===1;
    const next=document.querySelector('[data-action="wiz-next"]');if(next)next.hidden=n===4;
    const submit=document.querySelector('#agent-wizard-form button[type="submit"]');if(submit)submit.hidden=n!==4;
    if(n===4){
      const fd=new FormData(document.querySelector('#agent-wizard-form'));
      const caps=[...document.querySelectorAll('.wiz-cap:checked')].map(x=>x.value);
      const known=new Set(arr(state.data.providerList).map(p=>p.tool_id));
      const host=$('#wiz-review');
      if(host)host.innerHTML=`<div class="kv-grid"><span><label>Name</label><b>${esc(fd.get('name')||'—')}</b></span><span><label>Category</label><b>${esc(fd.get('category')||'custom')}</b></span><span><label>Visibility</label><b>${esc(fd.get('visibility')||'private')}</b></span><span><label>Tools selected</label><b>${caps.length} (max 30)</b></span></div><p class="small-note">${esc(fd.get('summary')||'')}</p><p class="small-note">Dependency check: ${caps.length?caps.map(c=>known.has(c)?esc(c)+' ✓':esc(c)+' ✗ unknown').join(' · '):'no tools selected'}</p><p class="small-note">The agent registers as Draft v1. Publish it, then install it in this workspace to execute. Name, purpose and instructions are required by the backend.</p>`;
    }
  }
  function showAgentWizard(){
    state.wizStep=1;
    const tools=arr(state.data.providerList);
    const cats=[...new Set((state.myAgents||[]).map(a=>a.category).filter(Boolean))];
    showDetail('Register agent',`<div class="wiz-steps"><span class="wiz-chip" data-step="1">1 · Identity</span><span class="wiz-chip" data-step="2">2 · Purpose</span><span class="wiz-chip" data-step="3">3 · Tools</span><span class="wiz-chip" data-step="4">4 · Review</span></div><p class="small-note" id="wiz-error"></p><form id="agent-wizard-form">
    <div class="wiz-step" data-step="1"><div class="field"><label>Name</label><input name="name" required placeholder="e.g. Weather Comparison Agent"></div><div class="field"><label>Category</label><input name="category" value="custom" list="wiz-cats"><datalist id="wiz-cats">${cats.map(c=>`<option value="${esc(c)}">`).join('')}</datalist></div><div class="field"><label>Visibility</label><select name="visibility"><option value="private">Private (this workspace)</option><option value="public">Public (marketplace after publish)</option></select></div><div class="field"><label>Purpose (summary)</label><input name="summary" required placeholder="What this agent does"></div></div>
    <div class="wiz-step" data-step="2" hidden><div class="field"><label>Instructions</label><textarea name="instructions" rows="4" required placeholder="How the agent should work (required by the backend)"></textarea></div><p class="small-note">Instructions become the agent's system guidance on every run. Capability changes later create a new draft version.</p></div>
    <div class="wiz-step" data-step="3" hidden><div class="field"><label>Search tools</label><input id="wiz-tool-search" placeholder="Filter by name, provider or capability"></div><div class="cap-list cap-list-lg">${tools.map(p=>`<label class="wiz-tool-row"><input type="checkbox" class="wiz-cap" value="${esc(p.tool_id)}"> <span><b>${esc(p.tool_name||p.tool_id)}</b><small>${esc(p.provider_id)} · ${esc(p.capability||'')} · ${p.health&&p.health.health_score!=null?Math.round(p.health.health_score)+'% health':'—'}</small></span></label>`).join('')||'<p class="small-note">No provider tools loaded.</p>'}</div><p class="small-note">Unknown tool IDs are rejected by the backend. Max 30 capabilities.</p></div>
    <div class="wiz-step" data-step="4" hidden><div id="wiz-review"></div></div>
    <div class="tag-row"><button type="button" class="btn subtle" data-action="wiz-back">Back</button><button type="button" class="btn primary" data-action="wiz-next">Next</button><button class="btn primary" type="submit" hidden>Register agent</button></div></form>`);
    wizShowStep(1);
  }
  state.commData=state.commData||{};
  function commGraphHtml(key,messages){
    const msgs=(messages||[]).map((m,i)=>({...m,_idx:i}));
    const order=[];const seen=new Set();const stats={};
    msgs.forEach(m=>{[m.sender,m.recipient].forEach(n=>{if(n&&!seen.has(n)){seen.add(n);order.push(n);stats[n]={sent:0,recv:0}}})});
    msgs.forEach(m=>{if(stats[m.sender])stats[m.sender].sent++;if(stats[m.recipient])stats[m.recipient].recv++});
    const pairMap={};const pairOrder=[];
    msgs.forEach(m=>{if(!m.sender||!m.recipient||m.sender===m.recipient)return;const k=m.sender+'\u0001'+m.recipient;if(!pairMap[k]){pairMap[k]={from:m.sender,to:m.recipient,count:0,kinds:new Set(),last:m};pairOrder.push(k)}const p=pairMap[k];p.count++;if(m.kind)p.kinds.add(m.kind);p.last=m});
    const adj={};pairOrder.forEach(k=>{const [a,b]=k.split('\u0001');(adj[a]=adj[a]||[]).push(b)});
    const depth={};const visited=new Set();
    function dfs(n,d){if(visited.has(n))return;visited.add(n);depth[n]=d;(adj[n]||[]).forEach(m=>dfs(m,d+1))}
    order.forEach(n=>{if(!visited.has(n))dfs(n,0)});
    const levels={};order.forEach(n=>{(levels[depth[n]]=levels[depth[n]]||[]).push(n)});
    const levelKeys=Object.keys(levels).map(Number);const maxDepth=levelKeys.length?Math.max(...levelKeys):0;
    const maxCount=Math.max(1,...Object.values(levels).map(l=>l.length));
    const W=(maxDepth+1)*190+90;const H=Math.max(250,maxCount*78+70);
    const pos={};
    Object.entries(levels).forEach(([d,arr])=>{const totalH=arr.length*78;const y0=(H-totalH)/2+34;arr.forEach((n,i)=>{pos[n]={x:58+Number(d)*190,y:y0+i*78}})});
    state.commData[key]={messages:msgs,participants:order,stats,pos};
    const edges=pairOrder.map(k=>pairMap[k]).map(p=>{
      const a=pos[p.from],b=pos[p.to];if(!a||!b)return'';
      const x1=a.x+24,y1=a.y,x2=b.x-24,y2=b.y;const mx=(x1+x2)/2;
      const kind=Array.from(p.kinds).slice(-1)[0]||'';
      return `<path class="comm-edge" data-action="comm-edge" data-key="${esc(key)}" data-from="${esc(p.from)}" data-to="${esc(p.to)}" stroke-width="${1+Math.min(3,p.count)}" d="M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2-7} ${y2}"/>`+(kind?`<text class="comm-kind" x="${mx}" y="${(y1+y2)/2-5}" text-anchor="middle">${esc(kind)}</text>`:'');
    }).join('');
    const nodes=order.map(n=>{const p=pos[n];const s=stats[n];const r=17+Math.min(9,(s.sent+s.recv));
      return `<g class="comm-node" data-action="comm-node" data-key="${esc(key)}" data-name="${esc(n)}"><circle cx="${p.x}" cy="${p.y}" r="${r}"/><text x="${p.x}" y="${p.y+r+16}" text-anchor="middle">${esc(String(n).length>16?String(n).slice(0,15)+'…':String(n))}</text><text class="comm-sub" x="${p.x}" y="${p.y+r+30}" text-anchor="middle">↑${s.sent} ↓${s.recv}</text></g>`}).join('');
    if(!order.length)return '<p class="small-note">No communication recorded for this execution.</p>';
    return `<svg class="comm-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Agent communication graph"><defs><marker id="${esc(key)}-comm-arrow" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L7,3 L0,6" fill="none" stroke="#8fa0d8" stroke-width="1.4"/></marker></defs><g class="comm-edges" marker-end="url(#${esc(key)}-comm-arrow)">${edges}</g>${nodes}</svg>`;
  }
  function commPacket(key,from,to){
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const host=document.getElementById(key+'-comm-host');if(!host)return;
    const path=[...host.querySelectorAll('path.comm-edge')].find(p=>p.dataset.from===from&&p.dataset.to===to);
    const svg=host.querySelector('svg');if(!path||!svg)return;
    [from,to].forEach(n=>{const g=[...host.querySelectorAll('.comm-node')].find(x=>x.dataset.name===n);if(g){g.classList.add('comm-flash');setTimeout(()=>g.classList.remove('comm-flash'),950)}});
    let len=0;try{len=path.getTotalLength()}catch(e){return}
    if(!len)return;
    const circle=document.createElementNS('http://www.w3.org/2000/svg','circle');
    circle.setAttribute('r','5');circle.setAttribute('class','comm-packet');svg.appendChild(circle);
    const t0=performance.now();
    function step(now){const t=Math.min(1,(now-t0)/650);const pt=path.getPointAtLength(len*t);circle.setAttribute('cx',pt.x);circle.setAttribute('cy',pt.y);if(t<1)requestAnimationFrame(step);else circle.remove()}
    requestAnimationFrame(step);
  }
  function commInspect(key,title,msgs2){
    const host=document.getElementById(key+'-comm-inspector');if(!host)return;
    host.innerHTML=`<div class="panel"><div class="panel-head"><h3>${esc(title)}</h3><span class="pill">${msgs2.length} message(s)</span></div><div class="panel-body"><div class="activity-list">${msgs2.length?msgs2.map(m=>`<div class="activity clickable-row" data-action="comm-msg" data-key="${esc(key)}" data-idx="${m._idx}"><span class="activity-icon">⇄</span><div><b>${esc(m.sender||'?')} → ${esc(m.recipient||'?')}</b><p>${esc(String(m.content||m.message||m.task||m.body||'').slice(0,160))}</p></div><span class="pill">${esc(m.kind||'')}</span><time>${esc((m.timestamp||'').slice(11,19))}</time></div>`).join(''):'<p class="small-note">No messages.</p>'}</div></div></div>`;
  }
  async function replayComm(key,taskId){
    const msgs=(state.commData[key]||{}).messages||[];
    if(!msgs.length)return;
    const badge=document.querySelector('#'+key+'-mode')||$('#dash-mode');if(badge){badge.textContent='REPLAY';badge.className='live-label mode-replay'}
    const btn=document.querySelector('[data-action="dash-replay"]');if(btn)btn.disabled=true;
    const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
    let prev=msgs[0].timestamp?Date.parse(msgs[0].timestamp):0;
    for(const m of msgs){
      if(key==='collab'?state.collabTaskId!==taskId:state.dashTaskId!==taskId)break;
      const ts=m.timestamp?Date.parse(m.timestamp):0;
      const delta=reduced?0:(isFinite(ts)&&prev?Math.max(170,Math.min(900,(ts-prev)/3)):330);
      prev=ts||prev;
      if(m.sender&&m.recipient&&m.sender!==m.recipient)commPacket(key,m.sender,m.recipient);
      if(delta)await new Promise(r=>setTimeout(r,delta));
    }
    if(badge&&(key==='collab'?state.collabTaskId===taskId:state.dashTaskId===taskId)){const live=key==='collab'?state.collabTaskId===state.dashLiveTaskId:state.dashLiveTaskId===taskId;badge.textContent=live?'● LIVE':'HISTORICAL';badge.className='live-label '+(live?'mode-live':'mode-hist')}
    if(btn)btn.disabled=false;
  }
  function feedAppend(item){
    const feed=$('#live-feed');if(!feed)return;
    const row=document.createElement('div');
    row.className='activity'+(item.taskId?' clickable-row':'');
    row.dataset.source=item.source||'task';row.dataset.agent=item.agent||'';row.dataset.task=item.taskId||'';
    if(item.taskId)row.dataset.action='feed-task';
    row.innerHTML=`<span class="activity-icon">${item.source==='gateway'?'⌘':'⇄'}</span><div><b>${esc(item.title||'event')}</b><p>${esc(item.sub||'')}</p></div><time>${esc(item.time||'')}</time>`;
    feed.prepend(row);
    while(feed.children.length>30&&feed.lastChild)feed.lastChild.remove();
    applyFeedFilters();
  }
  function applyFeedFilters(){
    const src=(($('#feed-source')||{}).value)||'';const ag=((($('#feed-agent')||{}).value)||'').toLowerCase();
    document.querySelectorAll('#live-feed .activity').forEach(el=>{const ok=(!src||el.dataset.source===src)&&(!ag||String(el.dataset.agent||'').toLowerCase().includes(ag));el.style.display=ok?'':'none'});
  }
  function setStreamStatus(on){
    document.querySelectorAll('.stream-dot').forEach(d=>d.classList.toggle('on',on));
    document.querySelectorAll('.stream-status-text').forEach(el=>{el.textContent=on?'connected':'reconnecting…'});
  }
  function startExecStream(){
    if(state._execStreamOn)return;state._execStreamOn=true;
    const handleData=d=>{
      feedAppend({source:'task',title:d.type||d.kind||'event',sub:[d.sender,d.recipient].filter(Boolean).join(' → '),time:String(d.timestamp||'').slice(11,19),taskId:d.task_id||'',agent:d.sender||'',excerpt:d.excerpt||''});
      if(state.dashFollowLive&&d.task_id&&d.type==='task_received'&&state.dashTaskId!==d.task_id){state.dashFollowLive=false;state.dashTaskId=d.task_id;loadDashComm(d.task_id)}
      if(d.task_id&&d.task_id===state.dashTaskId&&d.sender&&d.recipient){
        state.dashLiveTaskId=d.task_id;
        state.dashMessages=state.dashMessages||[];
        state.dashMessages.push({sender:d.sender,recipient:d.recipient,kind:d.kind||d.type,timestamp:d.timestamp,content:d.excerpt||'',task:d.excerpt||''});
        const host=$('#dash-comm-host');
        if(host){host.innerHTML=commGraphHtml('dash',state.dashMessages);commPacket('dash',d.sender,d.recipient)}
        const badge=$('#dash-mode');if(badge){badge.textContent='● LIVE';badge.className='live-label mode-live'}
      }
      if(state.page==='collaboration'&&d.task_id&&d.task_id===state.collabTaskId&&d.sender&&d.recipient){
        state.collabMessages=state.collabMessages||[];
        state.collabMessages.push({sender:d.sender,recipient:d.recipient,kind:d.kind||d.type,timestamp:d.timestamp,content:d.excerpt||'',task:d.excerpt||''});
        const ch=$('#collab-comm-host');if(ch){ch.innerHTML=commGraphHtml('collab',state.collabMessages);commPacket('collab',d.sender,d.recipient)}
        const cb=$('#collab-mode');if(cb){cb.textContent='● LIVE';cb.className='live-label mode-live'}
        renderCollabStream();
      }
      if(d.type==='task_completed'||d.type==='task_failed'){
        if(d.task_id===state.dashTaskId){const b=$('#dash-mode');if(b){b.textContent=d.type==='task_completed'?'● COMPLETED':'HISTORICAL';b.className='live-label '+(d.type==='task_completed'?'mode-live':'mode-hist')}}
        state.dashLiveTaskId=null;
        fetch(API+'/api/tasks/recent?limit=15',{credentials:'same-origin',headers:{Accept:'application/json'}}).then(r=>r.ok?r.json():null).then(j=>{if(j&&j.tasks){state.runs=j.tasks;if(state.page==='dashboard')initDashboard()}}).catch(()=>{});
      }
    };
    // Fetch-stream client: Chrome's EventSource delivered no frames from this
    // endpoint in testing while fetch streaming worked reliably; manual
    // reconnect replays missed events via the hub's Last-Event-ID support.
    (async()=>{
      while(true){
        try{
          const r=await fetch('/api/executions/events?last='+(state._execLastId||0),{credentials:'same-origin',headers:{Accept:'text/event-stream'}});
          if(!r.ok)throw new Error('stream '+r.status);
          setStreamStatus(true);
          const reader=r.body.getReader();const dec=new TextDecoder();let buf='';
          for(;;){
            const{done,value}=await reader.read();if(done)break;
            buf+=dec.decode(value,{stream:true});
            let idx;
            while((idx=buf.indexOf('\n\n'))>=0){
              const block=buf.slice(0,idx);buf=buf.slice(idx+2);
              let id=null,data='';
              block.split('\n').forEach(line=>{if(line.startsWith('id:'))id=Number(line.slice(3).trim());else if(line.startsWith('data:'))data+=line.slice(5).trim()});
              if(id!=null)state._execLastId=id;
              if(data){try{handleData(JSON.parse(data))}catch(e){}}
            }
          }
        }catch(e){setStreamStatus(false)}
        await new Promise(r=>setTimeout(r,2500));
      }
    })();
  }
  function initDashboard(){
    const sel=$('#dash-task-select');if(!sel)return;
    const opts=arr(state.runs||[]);
    sel.innerHTML=opts.map(t=>`<option value="${esc(t.task_id)}">${esc(String(t.task||'').slice(0,44))} · ${esc(t.status||'')}</option>`).join('')||'<option value="">No executions yet</option>';
    const current=state.dashTaskId&&opts.some(t=>t.task_id===state.dashTaskId)?state.dashTaskId:(opts[0]&&opts[0].task_id);
    if(current){sel.value=current;loadDashComm(current)}
  }
  async function loadDashComm(taskId){
    state.dashTaskId=taskId;
    const host=$('#dash-comm-host');if(!host)return;
    host.innerHTML='<p class="small-note">Loading communication…</p>';
    try{
      const r=await fetch(API+'/api/tasks/'+encodeURIComponent(taskId)+'/messages',{credentials:'same-origin',headers:{Accept:'application/json'}});
      const msgs=r.ok?arr(await r.json()):[];
      state.dashMessages=msgs;
      host.innerHTML=commGraphHtml('dash',msgs);
      const badge=$('#dash-mode');if(badge){const live=state.dashLiveTaskId===taskId;badge.textContent=live?'● LIVE':'HISTORICAL';badge.className='live-label '+(live?'mode-live':'mode-hist')}
      const insp=$('#dash-comm-inspector');if(insp)insp.innerHTML='<p class="small-note">Select a node or connection to inspect messages.</p>';
      const open=$('#dash-open-trace');if(open)open.dataset.id=taskId;
    }catch(e){host.innerHTML='<p class="small-note">'+esc(e.message)+'</p>'}
  }
  function ragPage(){
    const cols=state.data.collections||[];
    return `${heading('RAG workspace','Test retrieval over your documents, inspect scored chunks and ontology matches, then generate a grounded answer.',btn('Refresh','refresh-all',false))}<div class="stepper mb16"><span class="step-chip" data-stage="1"><b>1 · Query</b></span><span class="step-arrow">→</span><span class="step-chip" data-stage="2"><b>2 · Retrieval</b></span><span class="step-arrow">→</span><span class="step-chip" data-stage="3"><b>3 · Grounded answer</b></span></div><div class="panel mb16"><div class="panel-body"><form id="rag-form" class="toolbar match-form"><label class="searchbox"><input name="q" required placeholder="Ask over your documents…"></label><label class="select-button"><select name="collection" aria-label="Collection"><option value="">All accessible documents</option>${cols.map(c=>`<option value="${esc(c.collection_id)}">${esc(c.name)}</option>`).join('')}</select></label><label class="select-button"><select name="top_k" aria-label="Results"><option>3</option><option selected>5</option><option>10</option></select></label><button class="btn primary" type="submit">Run retrieval</button></form><p class="small-note" id="rag-meta">Retrieval uses the workspace TF-IDF index over document chunks (see Documents for processing state).</p></div></div><div id="rag-results"><div class="panel empty"><b>No retrieval run yet</b>Ask a question to inspect scored chunks and ontology matches.</div></div><div id="rag-answer"></div>`}
  function ragSetStage(n){document.querySelectorAll('#rag-pipeline .step-chip, .stepper .step-chip[data-stage]').forEach(el=>{el.classList.toggle('active',Number(el.dataset.stage)<=n)})}
  function providerCatalogPage(){
    const all=arr(state.data.providerList);
    const byProv={};all.forEach(p=>{(byProv[p.provider_id]=byProv[p.provider_id]||[]).push(p)});
    const trustById={};arr(state.data.trust).forEach(t=>{trustById[t.provider_id]=t});
    const keysByProv={};(state.data.apiKeys||[]).forEach(k=>{keysByProv[k.provider]=true});
    const q=(state.catQuery||'').toLowerCase();
    let rows=Object.entries(byProv).map(([pid,tools])=>{
      const avg=tools.reduce((s,p)=>s+((p.health&&p.health.health_score)||0),0)/Math.max(1,tools.length);
      return{pid,tools,avg,trust:trustById[pid],modes:[...new Set(tools.map(p=>p.execution||p.mode).filter(Boolean))]};
    }).filter(p=>!q||(p.pid+' '+p.tools.map(t=>t.tool_name+' '+t.tool_id).join(' ')).toLowerCase().includes(q)).sort((a,b)=>b.avg-a.avg);
    return `${heading('Provider catalog','Every registered provider, its tools, health and credential status — managed, not just listed.',btn('Refresh','refresh-all',false))}<div class="toolbar"><label class="searchbox">⌕ <input id="cat-search" placeholder="Search providers or tools" value="${esc(state.catQuery||'')}"></label><span class="pill">${rows.length} provider(s) · ${all.length} tools</span></div><div class="panel"><div class="panel-body">${rows.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Provider</th><th>Tools</th><th>Execution</th><th>Health</th><th>Trust</th><th>Credential</th><th></th></tr></thead><tbody>${rows.map(p=>`<tr><td><b>${esc(p.pid)}</b><br><small>${esc(p.tools.map(t=>t.capability).filter(Boolean).slice(0,3).join(', '))}</small></td><td>${p.tools.length}</td><td>${esc(p.modes.join(' / '))}</td><td><span class="status ${p.avg<50?'warn':''}">${Math.round(p.avg)}%</span></td><td>${p.trust&&p.trust.trust_score!=null?Number(p.trust.trust_score).toFixed(2):'—'}</td><td>${keysByProv[p.pid]?'<span class="status">key saved</span>':'<span class="pill">no key</span>'}</td><td><span class="tag-row"><button class="btn subtle" data-action="nav-provider" data-id="${esc(p.tools[0].tool_id)}">Configure</button><button class="btn subtle" data-action="provider-verify" data-id="${esc(p.tools[0].tool_id)}">Verify</button></span></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty"><b>No providers match</b>Try broadening your search.</div>'}</div></div>`}
  function toolCatalogPage(){
    const all=arr(state.data.providerList);
    const q=(state.toolQuery||'').toLowerCase();const ex=state.toolExec||'';const hf=state.toolHealthF||'';
    let rows=all.filter(p=>{
      if(ex&&String(p.execution||p.mode||'').toLowerCase()!==ex)return false;
      const hs=p.health&&p.health.health_score!=null?p.health.health_score:100;
      if(hf==='healthy'&&hs<80)return false;
      if(hf==='degraded'&&hs>=80)return false;
      if(q&&!(p.tool_name+' '+p.tool_id+' '+p.provider_id+' '+(p.capability||'')).toLowerCase().includes(q))return false;
      return true;
    }).sort((a,b)=>((b.health||{}).health_score||0)-((a.health||{}).health_score||0));
    const perPage=15;const pages=Math.max(1,Math.ceil(rows.length/perPage));
    if(state.toolPage==null)state.toolPage=0;
    if(state.toolPage>=pages)state.toolPage=pages-1;
    if(state.toolPage<0)state.toolPage=0;
    const pageRows=rows.slice(state.toolPage*perPage,(state.toolPage+1)*perPage);
    const pager=pages>1?`<div class="pager"><button class="btn subtle" data-action="tool-prev" ${state.toolPage===0?'disabled':''}>← Prev</button><span class="small-note">Page ${state.toolPage+1} of ${pages} · ${rows.length} tool(s)</span><button class="btn subtle" data-action="tool-next" ${state.toolPage>=pages-1?'disabled':''}>Next →</button></div>`:'';
    return `${heading('Tool catalog','Every executable tool in the registry — inspect, verify and attach tools to your agents.',btn('Refresh','refresh-all',false))}<div class="toolbar"><label class="searchbox">⌕ <input id="tool-search" placeholder="Search tools, providers, capabilities" value="${esc(state.toolQuery||'')}"></label><label class="select-button"><select id="tool-exec-filter" aria-label="Execution mode"><option value="">Any execution</option><option value="live"${ex==='live'?' selected':''}>Live</option><option value="offline"${ex==='offline'?' selected':''}>Offline</option><option value="mock"${ex==='mock'?' selected':''}>Mock</option></select></label><label class="select-button"><select id="tool-health-filter" aria-label="Health"><option value="">Any health</option><option value="healthy"${hf==='healthy'?' selected':''}>Healthy ≥80%</option><option value="degraded"${hf==='degraded'?' selected':''}>Degraded &lt;80%</option></select></label><span class="pill">${rows.length} tool(s)</span></div><div class="panel"><div class="panel-body">${pageRows.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Tool</th><th>Provider</th><th>Capability</th><th>Execution</th><th>Health</th><th></th></tr></thead><tbody>${pageRows.map(p=>`<tr><td><b>${esc(p.tool_name||p.tool_id)}</b><br><small>${esc(p.tool_id)}</small></td><td><button class="btn subtle" data-action="nav-provider" data-id="${esc(p.tool_id)}">${esc(p.provider_id)}</button></td><td>${esc(p.capability||'—')}</td><td>${esc(p.execution||p.mode||'—')}</td><td><span class="status ${p.health&&p.health.health_score!=null&&p.health.health_score<50?'warn':''}">${p.health&&p.health.health_score!=null?Math.round(p.health.health_score)+'%':'—'}</span></td><td><span class="tag-row"><button class="btn subtle" data-action="nav-provider" data-id="${esc(p.tool_id)}">Inspect</button><button class="btn subtle" data-action="provider-verify" data-id="${esc(p.tool_id)}">Verify</button><button class="btn subtle" data-action="tool-attach" data-id="${esc(p.tool_id)}">Attach</button></span></td></tr>`).join('')}</tbody></table></div>${pager}`:'<div class="empty"><b>No tools match</b>Try broadening your filters.</div>'}</div></div>`}
  function collaborationPage(){
    const runs=arr(state.runs||[]);
    const opts=runs.map(t=>`<option value="${esc(t.task_id)}">${esc(String(t.task||'').slice(0,44))} · ${esc(t.status||'')}</option>`).join('');
    return `${heading('Collaboration center','Actual agent-to-agent communication for a selected execution — live while it runs, reconstructed from persisted traces afterwards.',btn('Refresh','refresh-all',false))}<section class="panel mb16"><div class="panel-head"><h3>Communication graph</h3><span id="collab-mode" class="live-label mode-hist">HISTORICAL</span></div><div class="panel-body"><div class="dash-controls"><label class="select-button"><select id="collab-task-select" aria-label="Execution to visualize">${opts||'<option value="">No executions yet</option>'}</select></label><button class="btn subtle" data-action="collab-replay">Replay execution</button><button class="btn subtle" id="collab-open-trace" data-action="nav-exec" data-id="">Open full trace</button></div><div id="collab-comm-host" class="comm-host"><p class="small-note">Loading communication…</p></div><div id="collab-comm-inspector"><p class="small-note">Select a node or connection to inspect messages.</p></div></div></section><section class="panel"><div class="panel-head"><h3>Message stream</h3><label class="searchbox"><input id="collab-msg-filter" placeholder="Filter messages"></label></div><div class="panel-body"><div id="collab-stream"></div></div></section>`}
  function renderCollabStream(){
    const host=$('#collab-stream');if(!host)return;
    const msgs=state.collabMessages||[];
    host.innerHTML=msgs.length?`<div class="activity-list">${msgs.map(m=>`<div class="activity" data-text="${esc((m.sender+' '+m.recipient+' '+m.kind+' '+String(m.content||m.task||'')).toLowerCase())}"><span class="activity-icon">⇄</span><div><b>${esc(m.sender||'?')} → ${esc(m.recipient||'?')}</b><p>${esc(String(m.content||m.message||m.task||m.body||'').slice(0,160))}</p></div><span class="pill">${esc(m.kind||'')}</span><time>${esc((m.timestamp||'').slice(11,19))}</time></div>`).join('')}</div>`:'<p class="small-note">No messages recorded for this execution.</p>';
    applyCollabMsgFilter();
  }
  function applyCollabMsgFilter(){
    const q=((($('#collab-msg-filter')||{}).value)||'').toLowerCase();
    document.querySelectorAll('#collab-stream .activity').forEach(el=>{el.style.display=!q||String(el.dataset.text||'').includes(q)?'':'none'});
  }
  function initCollab(){
    const sel=$('#collab-task-select');if(!sel)return;
    const opts=arr(state.runs||[]);
    sel.innerHTML=opts.map(t=>`<option value="${esc(t.task_id)}">${esc(String(t.task||'').slice(0,44))} · ${esc(t.status||'')}</option>`).join('')||'<option value="">No executions yet</option>';
    const current=state.collabTaskId&&opts.some(t=>t.task_id===state.collabTaskId)?state.collabTaskId:(opts[0]&&opts[0].task_id);
    if(current){sel.value=current;loadCollabComm(current)}
  }
  async function loadCollabComm(taskId){
    state.collabTaskId=taskId;
    const host=$('#collab-comm-host');if(!host)return;
    host.innerHTML='<p class="small-note">Loading communication…</p>';
    try{
      const r=await fetch(API+'/api/tasks/'+encodeURIComponent(taskId)+'/messages',{credentials:'same-origin',headers:{Accept:'application/json'}});
      const msgs=r.ok?arr(await r.json()):[];
      state.collabMessages=msgs;
      host.innerHTML=commGraphHtml('collab',msgs);
      const badge=$('#collab-mode');if(badge){const live=state.dashLiveTaskId===taskId;badge.textContent=live?'● LIVE':'HISTORICAL';badge.className='live-label '+(live?'mode-live':'mode-hist')}
      const insp=$('#collab-comm-inspector');if(insp)insp.innerHTML='<p class="small-note">Select a node or connection to inspect messages.</p>';
      const open=$('#collab-open-trace');if(open)open.dataset.id=taskId;
      renderCollabStream();
    }catch(e){host.innerHTML='<p class="small-note">'+esc(e.message)+'</p>'}
  }
  function metricsPanel(){
    return `<div class="panel mb16"><div class="panel-head"><h3>Request metrics (live)</h3><span class="pill">Prometheus format</span></div><div class="panel-body"><div id="metrics-host"><p class="small-note">Loading request metrics</p></div></div></div>`;
  }
  async function fillMetrics(){
    const host=$('#metrics-host');if(!host)return;
    try{
      const r=await fetch(API+'/api/metrics',{credentials:'same-origin'});
      if(!r.ok)throw new Error('Metrics unavailable ('+r.status+')');
      const text=await r.text();
      const rows=[];
      text.split('\n').forEach(line=>{
        const m=line.match(/^(agent_bazaar_[a-zA-Z0-9_]+)(\{[^}]*\})?\s+([0-9.eE+-]+)$/);
        if(m)rows.push({name:m[1],labels:m[2]||'',value:Number(m[3])});
      });
      const total=(rows.find(x=>x.name==='agent_bazaar_requests_total'&&!x.labels)||{}).value;
      const errors=(rows.find(x=>x.name==='agent_bazaar_request_errors_total'&&!x.labels)||{}).value;
      host.innerHTML=rows.length?`<div class="kv-grid"><span><label>Total requests</label><b>${total??'—'}</b></span><span><label>5xx errors</label><b>${errors??'—'}</b></span></div><div class="table-wrap"><table class="table"><thead><tr><th>Metric</th><th>Labels</th><th>Value</th></tr></thead><tbody>${rows.slice(0,18).map(x=>`<tr><td>${esc(x.name)}</td><td><small>${esc(x.labels||'—')}</small></td><td>${esc(x.value)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="small-note">No metrics reported yet.</p>';
    }catch(e){host.innerHTML='<p class="small-note">'+esc(e.message)+'</p>'}
  }
  async function mountExecutions(){
    if(state._execRowsLoaded)return;state._execRowsLoaded=true;
    try{const r=await fetch(API+'/api/tasks/recent?limit=100',{credentials:'same-origin',headers:{Accept:'application/json'}});if(r.ok){const d=await r.json();state.execRows=d.tasks||[];if(state.page==='executions')render('executions')}}catch(e){}
  }
  function traceBars(t){
    const trace=t.trace||[];if(!trace.length)return '';
    const parse=s=>{const v=Date.parse(s||'');return isFinite(v)?v:0};
    const t0=parse(trace[0].timestamp);const total=Math.max(1,parse(trace[trace.length-1].timestamp)-t0);
    const actors=[...new Set(trace.map(e=>e.actor||'?'))];
    const palette=['#5368ef','#7957ed','#20a77a','#e8a33d','#4ab8dc','#dc6475'];
    const colorFor=a=>palette[Math.max(0,actors.indexOf(a))%palette.length];
    const rowH=20;const H=trace.length*rowH+8;
    const rows=trace.map((e,i)=>{
      const start=parse(e.timestamp);const next=trace[i+1]?parse(trace[i+1].timestamp):start+Math.max(1,total*0.02);
      const x=Math.max(0,(start-t0)/total*100);const w=Math.max(1.2,Math.max(0,(next-start)/total*100));
      return `<g class="trace-row" data-action="trace-event" data-idx="${i}" style="cursor:pointer"><rect x="${x.toFixed(2)}" y="${4+i*rowH}" width="${w.toFixed(2)}" height="11" rx="3" fill="${colorFor(e.actor)}"/><text x="${Math.min(97,x+w+1).toFixed(2)}" y="${15+i*rowH}" font-size="3.2" fill="#17213f">${esc(String(e.actor||'')+' · '+String(e.event_type||''))}</text></g>`;
    }).join('');
    state._traceData=trace;
    return `<svg class="trace-svg" viewBox="0 0 100 ${H}" preserveAspectRatio="none" role="img" aria-label="Execution trace timeline">${rows}</svg><p class="small-note">Bars show time between trace events (sequential runtime). Click an event for its summary and data.</p>`;
  }
  state.studio={nodes:[],seq:0,zoom:1,pendingFrom:null,selected:null};
  function studioEdges(){const out=[];state.studio.nodes.forEach(n=>(n.depends_on||[]).forEach(d=>{const from=state.studio.nodes.find(x=>x.uid===d);if(from)out.push([from,n])}));return out}
  function studioEdgePaths(){
    return studioEdges().map(([a,b])=>{const x1=a.x+190,y1=a.y+34,x2=b.x,y2=b.y+34;const mx=(x1+x2)/2;return `<path d="M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2-8} ${y2}" fill="none" stroke="#8fa0d8" stroke-width="1.8" data-action="studio-edge" data-from="${esc(a.uid)}" data-to="${esc(b.uid)}"/>`}).join('');
  }
  function renderStudioEdges(){const svg=$('#studio-edges');if(svg)svg.innerHTML=studioEdgePaths()}
  function renderStudio(){
    const host=$('#studio-nodes');if(!host)return;
    const instById={};(state.data.installations||[]).forEach(i=>{instById[i.installation_id]=i});
    host.innerHTML=state.studio.nodes.map(n=>{const inst=instById[n.installation_id]||{};return `<div class="studio-node ${state.studio.selected===n.uid?'selected':''}" data-uid="${esc(n.uid)}"><span class="studio-port in" data-action="studio-port-in" data-uid="${esc(n.uid)}"></span><div class="sn-title">${esc(inst.name||n.installation_id||'No installation')}</div><div class="sn-sub">${esc(n.uid)}${n.require_approval?' · approval':''} · retries ${esc(n.retries??0)}</div><span class="studio-port out ${state.studio.pendingFrom===n.uid?'armed':''}" data-action="studio-port-out" data-uid="${esc(n.uid)}"></span></div>`}).join('')||'<p class="small-note studio-empty">Canvas empty — add an agent node to begin.</p>';
    host.querySelectorAll('.studio-node').forEach(el=>{
      const node=state.studio.nodes.find(x=>x.uid===el.dataset.uid);if(!node)return;
      el.style.left=node.x+'px';el.style.top=node.y+'px';
      el.addEventListener('pointerdown',e=>{
        if(e.target.classList&&e.target.classList.contains('studio-port'))return;
        state.studio.selected=node.uid;renderStudio();renderStudioConfig();
        const stage=$('#studio-stage');if(!stage)return;
        const rect=stage.getBoundingClientRect();const scale=state.studio.zoom||1;
        const offX=(e.clientX-rect.left)/scale-node.x,offY=(e.clientY-rect.top)/scale-node.y;
        const move=ev=>{node.x=Math.max(0,(ev.clientX-rect.left)/scale-offX);node.y=Math.max(0,(ev.clientY-rect.top)/scale-offY);el.style.left=node.x+'px';el.style.top=node.y+'px';renderStudioEdges()};
        const up=()=>{document.removeEventListener('pointermove',move);document.removeEventListener('pointerup',up)};
        document.addEventListener('pointermove',move);document.addEventListener('pointerup',up);
      });
    });
    renderStudioEdges();
    const stage=$('#studio-stage');if(stage)stage.style.transform='scale('+(state.studio.zoom||1)+')';
  }
  function renderStudioConfig(){
    const host=$('#studio-config');if(!host)return;
    const node=state.studio.nodes.find(n=>n.uid===state.studio.selected);
    if(!node){host.innerHTML='<p class="small-note">No node selected. Click a node to configure its installation, approval gate and retries.</p>';return}
    host.innerHTML=`<div class="panel"><div class="panel-body"><div class="field"><label>Agent installation</label><select id="studio-node-inst">${(state.data.installations||[]).map(i=>`<option value="${esc(i.installation_id)}"${i.installation_id===node.installation_id?' selected':''}>${esc(i.name||i.installation_id)}</option>`).join('')||'<option value="">No installations — install an agent first</option>'}</select></div><label class="chk-row"><input type="checkbox" id="studio-node-approval" ${node.require_approval?'checked':''}> Require human approval</label><div class="field"><label>Retries</label><input type="number" id="studio-node-retries" min="0" max="5" value="${esc(node.retries??0)}"></div><p class="small-note">Depends on: ${esc((node.depends_on||[]).join(', ')||'none (start)')}. Click an edge on the canvas to remove it.</p><div class="tag-row"><button class="btn subtle" data-action="studio-node-save">Apply</button><button class="btn subtle" data-action="studio-node-delete">Delete node</button></div></div></div>`;
  }
  function studioReachable(fromUid,goalUid){
    const seen=new Set();const stack=[fromUid];
    while(stack.length){const cur=stack.pop();if(cur===goalUid)return true;if(seen.has(cur))continue;seen.add(cur);const n=state.studio.nodes.find(x=>x.uid===cur);if(n)(n.depends_on||[]).forEach(d=>stack.push(d))}
    return false;
  }
  function studioLoad(wf){
    const nodes=((wf.graph||{}).nodes)||[];
    const uidById={};nodes.forEach((n,i)=>{uidById[n.id]='n'+(i+1)});
    state.studio.nodes=nodes.map((n,i)=>({uid:uidById[n.id],installation_id:n.installation_id||'',depends_on:(n.depends_on||[]).map(d=>uidById[d]).filter(Boolean),require_approval:!!n.require_approval,retries:n.retries??0,x:40+i*215,y:40+(i%3)*120}));
    state.studio.seq=nodes.length;state.studio.selected=null;state.studio.pendingFrom=null;
    const nameEl=$('#studio-name');if(nameEl)nameEl.value=wf.name||'';
    renderStudio();renderStudioConfig();
    toast('Loaded into studio — saving creates a new workflow');
  }
  async function studioSave(){
    const nameEl=$('#studio-name');const name=nameEl?nameEl.value.trim():'';
    if(!name){toast('Name the workflow first',true);return}
    if(!state.studio.nodes.length){toast('Add at least one node',true);return}
    if(state.studio.nodes.some(n=>!n.installation_id)){toast('Every node needs an installation',true);return}
    const nodes=state.studio.nodes.map(n=>({id:n.uid,installation_id:n.installation_id,depends_on:n.depends_on||[],retries:Number(n.retries||0),require_approval:!!n.require_approval}));
    try{await post('/api/workflows/graph',{name,graph:{nodes}});toast('Workflow saved');await loadData();render('workflows')}catch(err){toast(err.message,true)}
  }
  const renderers={dashboard,marketplace,'my-agents':myAgents,providers,ontology,executions,trust,analytics,settings,admin,workflows,skills,documents,rag:ragPage,'provider-catalog':providerCatalogPage,'tool-catalog':toolCatalogPage,collaboration:collaborationPage,'workflow-runs':workflowRunsPage,evaluations,audit,monitoring,registries,schedules,'api-keys':apiKeysPage,agentDetail:agentDetailPage,providerDetail:providerDetailPage,executionDetail:executionDetailPage,workflowRunDetail:workflowRunDetailPage};
  async function loadData(){
    const [health,agents,providers,runs,ontology,analytics,trust,myAgents,proposals,gwAgents,ontVersion,installations,wfGraphs,skillsList,skillsInst,documentsList,evals,auditEntries,monitoring,schedulesList,apiKeysList,externalAgents,a2aAgents,gatewayJobs,discSources,collectionsList,metricsData]=await Promise.all([
      getAny(endpoints.health),getAny(endpoints.agents),getAny(endpoints.providers),getAny(endpoints.runs),
      getAny(endpoints.ontology),getAny(endpoints.analytics),getAny(endpoints.trust),getAny(['/api/agents']),getAny(['/api/ontology/proposals']),getAny(['/api/gateway/agents']),getAny(['/api/ontology/version']),getAny(['/api/installations']),getAny(['/api/workflows/graph']),getAny(['/api/skills']),getAny(['/api/skills/installed']),getAny(['/api/documents']),getAny(['/api/evaluations']),getAny(['/api/audit']),getAny(['/api/monitoring']),getAny(['/api/schedules']),getAny(['/api/auth/api-keys']),getAny(['/api/external-agents']),getAny(['/a2a/agents']),getAny(['/api/gateway/jobs']),getAny(['/api/discovery/sources']),getAny(['/api/knowledge-collections']),getAny(['/api/metrics'])
    ]);
    state.apiOnline=!!health;state.agents=arr(agents);state.providers=arr(providers);state.runs=runs;state.myAgents=arr(myAgents);
    state.data={health,ontology,analytics,trust,providerList:providers,proposals:arr(proposals),gatewayAgents:arr(gwAgents),ontologyVersion:ontVersion||{versions:[],count:0},installations:arr(installations),workflows:arr(wfGraphs),skills:arr(skillsList),skillsInstalled:arr(skillsInst),documents:arr(documentsList),evaluations:arr(evals),auditEntries:arr(auditEntries),monitoring:monitoring||{},schedules:arr(schedulesList),apiKeys:arr(apiKeysList),externalAgents:arr(externalAgents),a2aAgents:arr(a2aAgents),gatewayJobs:arr(gatewayJobs),discSources:arr(discSources),collections:arr(collectionsList),metrics:metricsData||{},workflowRuns:state.workflowRuns||[],activity:arr(runs),executionEvents:arr(runs)};
    $('#connection-label').textContent=state.apiOnline?'Backend connected':'Backend unavailable';
    $('.pulse').style.background=state.apiOnline?'#3ac69a':'#f3bd5d';
    $('#api-state').textContent=state.apiOnline?'API: connected':'API: unavailable / configure endpoints';
  }
  const PAGE_PATHS={dashboard:'/dashboard',marketplace:'/agent-marketplace','my-agents':'/my-agents',providers:'/providers',skills:'/skills',documents:'/documents',ontology:'/ontology',executions:'/executions',workflows:'/workflows','workflow-runs':'/workflow-runs',trust:'/trust',evaluations:'/evaluations',monitoring:'/monitoring',analytics:'/analytics',audit:'/audit',registries:'/external-registries',schedules:'/schedules','api-keys':'/api-keys',settings:'/settings',admin:'/admin',rag:'/rag','provider-catalog':'/provider-catalog','tool-catalog':'/tool-catalog',collaboration:'/collaboration'};
  function routeFromPath(path){
    const seg=path.split('/').filter(Boolean);
    const exact={'':'dashboard','dashboard':'dashboard',tasks:'executions',executions:'executions',runs:'executions',marketplace:'marketplace','agent-marketplace':'marketplace',agents:'my-agents','my-agents':'my-agents',providers:'providers',skills:'skills',documents:'documents',ontology:'ontology','knowledge-graph':'ontology','ontology-governance':'ontology',workflows:'workflows','workflow-runs':'workflow-runs',approvals:'workflows',trust:'trust',evaluations:'evaluations',monitoring:'monitoring',monitor:'monitoring',analytics:'analytics',audit:'audit','external-registries':'registries',schedules:'schedules','api-keys':'api-keys',rag:'rag','provider-catalog':'provider-catalog','tool-catalog':'tool-catalog',collaboration:'collaboration',settings:'settings',admin:'admin',library:'dashboard',help:'dashboard',docs:'dashboard'};
    if(seg[0]==='agents'&&seg[1])return{page:'agentDetail',param:decodeURIComponent(seg[1])};
    if(seg[0]==='providers'&&seg[1])return{page:'providerDetail',param:decodeURIComponent(seg[1])};
    if(seg[0]==='executions'&&seg[1])return{page:'executionDetail',param:decodeURIComponent(seg[1])};
    if(seg[0]==='workflow-runs'&&seg[1])return{page:'workflowRunDetail',param:decodeURIComponent(seg[1])};
    return{page:exact[seg[0]||'']||'dashboard',param:null};
  }
  function navigate(page,param){
    let path=PAGE_PATHS[page];
    if(page==='agentDetail')path='/agents/'+encodeURIComponent(param||'');
    else if(page==='providerDetail')path='/providers/'+encodeURIComponent(param||'');
    else if(page==='executionDetail')path='/executions/'+encodeURIComponent(param||'');
    else if(page==='workflowRunDetail')path='/workflow-runs/'+encodeURIComponent(param||'');
    if(path&&location.pathname!==path)history.pushState({page},'',path);
    render(page,param);
  }
  function render(page=state.page,param){state.routeParam=param!==undefined?param:state.routeParam;if(page==='workflows'){const list=(state.data&&state.data.workflows)||[];const sel=state.selectedWorkflow||(list[0]&&list[0].workflow_id);if(sel&&state._wfFor!==sel){state._wfFor=sel;state.selectedWorkflow=sel;loadWfRuns(sel).then(()=>{if(state.page==='workflows')render('workflows')})}}state.page=page;$('#crumb').textContent=routes[page]||'Dashboard';document.querySelectorAll('.nav-item').forEach(n=>n.classList.toggle('active',n.dataset.page===page));$('#page-content').innerHTML=(renderers[page]||dashboard)();if(page==='workflows')refreshStepDeps();mountPage(page);window.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}
  document.addEventListener('click',async e=>{
    const page=e.target.closest('[data-page]');if(page){e.preventDefault();const pn=page.dataset.page;if(PAGE_PATHS[pn])navigate(pn);else render(pn);$('#sidebar').classList.remove('open');return}
    const agBtn=e.target.closest('[data-agent]');if(agBtn){showAgentDetail(agBtn.dataset.agent);return}
    const reg=e.target.closest('#login-register-link');if(reg){e.preventDefault();const f=$('#login-form');if(f){f.dataset.mode='register';f.querySelector('h3').textContent='Create an account';f.querySelector('button[type=submit]').textContent='Create account'}return}
    const actEl=e.target.closest('[data-action]');const act=actEl?.dataset.action;if(!act)return;
    try{
      if(act==='refresh-all'){await loadData();render();toast('Platform data refreshed')}
      else if(act==='refresh-agents'||act==='refresh-providers'||act==='refresh-runs'){await loadData();render();toast('Catalogue refreshed')}
      else if(act==='collab-role'){collabRoleInfo(actEl.dataset.role)}
      else if(act==='dag-node'){const vp=actEl.closest('.dag-viewport');if(vp&&vp._justDragged){delete vp._justDragged}else dagInspect(actEl.dataset.dag,actEl.dataset.node)}
      else if(act==='dag-zoom-in'||act==='dag-zoom-out'){const vp=dagViewport(actEl.dataset.dag);if(vp){const vb=dagVB(vp);const f=act==='dag-zoom-in'?0.78:1.28;const nw=Math.min(6000,Math.max(120,vb[2]*f));const s=nw/vb[2];const nh=vb[3]*s;dagApply(vp,[vb[0]+(vb[2]-nw)/2,vb[1]+(vb[3]-nh)/2,nw,nh])}}
      else if(act==='dag-fit'){const vp=dagViewport(actEl.dataset.dag);const fit=state.dagData[actEl.dataset.dag]&&state.dagData[actEl.dataset.dag].fit;if(vp&&fit){delete vp.dataset.vb;dagApply(vp,[0,0,fit.w,fit.h])}}
      else if(act==='nav-exec'){navigate('executionDetail',actEl.dataset.id)}
      else if(act==='nav-wfrun'){navigate('workflowRunDetail',actEl.dataset.id)}
      else if(act==='nav-agent'){navigate('agentDetail',actEl.dataset.id)}
      else if(act==='nav-provider'){navigate('providerDetail',actEl.dataset.id)}
      else if(act==='inst-toggle'){const dr=await fetch(API+'/api/installations/'+encodeURIComponent(actEl.dataset.id),{method:'PATCH',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify({enabled:actEl.dataset.enabled!=='1'})});if(!dr.ok)throw new Error('Installation could not be updated ('+dr.status+')');toast('Installation updated');await loadData();if(state.page==='agentDetail')fillAgentDetail(state.routeParam);else render(state.page)}
      else if(act==='inst-remove'){if(!confirm('Remove this agent from your workspace? Execution history and audit records are preserved; the agent can be installed again from the marketplace.'))return;const dr=await fetch(API+'/api/installations/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Removal failed ('+dr.status+')');toast('Agent removed from workspace — history preserved');await loadData();render('my-agents')}
      else if(act==='mkt-open-agent'){state.agentTab=actEl.dataset.tab||'overview';navigate('agentDetail',actEl.dataset.id)}
      else if(act==='provider-verify'){const vr=await post('/api/auditor/verify/'+encodeURIComponent(actEl.dataset.id),{});toast('Auditor verification: '+String(vr.verified!=null?vr.verified:(vr.status||vr.result||'completed')))}
      else if(act==='delete-key'){const dr=await fetch(API+'/api/api-keys/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Key could not be deleted ('+dr.status+')');toast('API key deleted');await loadData();if(state.page==='providerDetail')fillProviderDetail(state.routeParam);else render(state.page)}
      else if(act==='provider-prev'){state.providerPage=Math.max(0,(state.providerPage||0)-1);render('providers')}
      else if(act==='provider-next'){state.providerPage=(state.providerPage||0)+1;render('providers')}
      else if(act==='my-filter'){state.myFilter=actEl.dataset.filter;render('my-agents')}
      else if(act==='eval-select'){state.evalSel=actEl.dataset.name;render('evaluations')}
      else if(act==='sched-delete'){const dr=await fetch(API+'/api/schedules/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Schedule could not be deleted ('+dr.status+')');toast('Schedule deleted');await loadData();render('schedules')}
      else if(act==='sched-run-due'){const rr=await post('/api/schedules/run-due',{});toast('Due schedules run: '+(rr.ran??0));await loadData();render(state.page)}
      else if(act==='ext-delete'){const dr=await fetch(API+'/api/external-agents/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('External agent could not be removed ('+dr.status+')');toast('External agent removed');await loadData();render('registries')}
      else if(act==='my-view'){state.myView=actEl.dataset.view;state.myPage=0;render('my-agents')}
      else if(act==='my-prev'){state.myPage=Math.max(0,(state.myPage||0)-1);render('my-agents')}
      else if(act==='my-next'){state.myPage=(state.myPage||0)+1;render('my-agents')}
      else if(act==='my-filter'){state.myFilter=actEl.dataset.filter;render('my-agents')}
      else if(act==='install-agent-direct'){const res=await post('/api/agents/'+encodeURIComponent(actEl.dataset.id)+'/install',{version_id:actEl.dataset.version||''});toast(res.already_installed?'Agent already installed':'Agent installed');await loadData();fillAgentDetail(state.routeParam)}
      else if(act==='agent-tab'){state.agentTab=actEl.dataset.tab;renderAgentTab();document.querySelectorAll('[data-action="agent-tab"]').forEach(b=>b.classList.toggle('primary',b.dataset.tab===state.agentTab))}
      else if(act==='agent-revalidate'){const rr=await fetch(API+'/api/agents/'+encodeURIComponent(state.routeParam)+'/readiness',{credentials:'same-origin',headers:{Accept:'application/json'}});if(rr.ok&&state.agentDetail)state.agentDetail.readiness=await rr.json();toast('Readiness refreshed');renderAgentTab()}
      else if(act==='agent-save-tools'){const caps=[...document.querySelectorAll('.agent-tool-check:checked')].map(x=>x.value);await patch('/api/agents/'+encodeURIComponent(state.routeParam),{capabilities:caps});toast('Tools saved (new draft version created)');await loadData();fillAgentDetail(state.routeParam)}
      else if(act==='agent-save-instconfig'){const docs=[...document.querySelectorAll('.agent-doc-check:checked')].map(x=>x.value);const dr=await fetch(API+'/api/installations/'+encodeURIComponent(actEl.dataset.id),{method:'PATCH',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify({config:{document_ids:docs}})});if(!dr.ok)throw new Error('Configuration could not be saved ('+dr.status+')');toast('Default documents saved');await loadData();fillAgentDetail(state.routeParam)}
      else if(act==='agent-archive-arm'){state.archiveArm=true;renderAgentDetail()}
      else if(act==='agent-archive'){await fetch(API+'/api/agents/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}}).then(r=>{if(!r.ok)throw new Error('Archive failed ('+r.status+')')});toast('Agent archived — history preserved');state.archiveArm=false;await loadData();navigate('my-agents')}
      else if(act==='comm-node'){const d=state.commData[actEl.dataset.key];if(d){const ms=d.messages.filter(m=>m.sender===actEl.dataset.name||m.recipient===actEl.dataset.name);commInspect(actEl.dataset.key,actEl.dataset.name,ms)}}
      else if(act==='comm-edge'){const d=state.commData[actEl.dataset.key];if(d){const ms=d.messages.filter(m=>m.sender===actEl.dataset.from&&m.recipient===actEl.dataset.to);commInspect(actEl.dataset.key,actEl.dataset.from+' → '+actEl.dataset.to,ms)}}
      else if(act==='comm-msg'){const d=state.commData[actEl.dataset.key];const m=d&&d.messages[Number(actEl.dataset.idx)];if(m)showDetail(m.sender+' → '+m.recipient,`<div class="kv-grid"><span><label>Kind</label><b>${esc(m.kind||'—')}</b></span><span><label>Time</label><b>${esc((m.timestamp||'').slice(0,19).replace('T',' '))}</b></span><span><label>Message ID</label><b>${esc(m.message_id||'—')}</b></span><span><label>Task</label><b>${esc(m.task_id||'—')}</b></span></div><p>${esc(String(m.content||m.message||m.task||m.body||'(no body recorded)'))}</p>`)}
      else if(act==='dash-replay'){replayComm('dash',state.dashTaskId)}
      else if(act==='feed-task'){if(actEl.dataset.task){state.dashTaskId=actEl.dataset.task;const s=$('#dash-task-select');if(s)s.value=actEl.dataset.task;loadDashComm(actEl.dataset.task)}}
      else if(act==='doc-chunks'){const r=await fetch(API+'/api/documents/'+encodeURIComponent(actEl.dataset.id)+'/chunks',{credentials:'same-origin',headers:{Accept:'application/json'}});const d=r.ok?await r.json():{};const chs=arr(d);showDetail('Document chunks',chs.length?chs.map(c=>`<div class="setting-row"><span><b>Chunk ${esc(c.chunk_index??'')}</b><small>${esc(String(c.text||'').slice(0,400))}</small></span></div>`).join(''):'<p class="small-note">No chunks returned.</p>')}
      else if(act==='coll-delete'){const dr=await fetch(API+'/api/knowledge-collections/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Collection could not be deleted ('+dr.status+')');toast('Collection deleted');await loadData();render('documents')}
      else if(act==='tool-attach'){const toolId=actEl.dataset.id;showDetail('Attach tool to agent',`<p class="small-note">Tool: <b>${esc(toolId)}</b>. Attaching adds it to the agent's capabilities (new draft version).</p>${(state.myAgents||[]).map(a=>`<div class="setting-row"><span><b>${esc(a.name||a.agent_id)}</b><small>${esc((a.capabilities||[]).join(', '))}</small></span><button class="btn subtle" data-action="tool-attach-agent" data-id="${esc(a.agent_id)}" data-tool="${esc(toolId)}">Attach</button></div>`).join('')||'<p class="small-note">No agents yet.</p>'}`)}
      else if(act==='tool-attach-agent'){const ag=(state.myAgents||[]).find(a=>a.agent_id===actEl.dataset.id);const caps=[...new Set([...((ag&&ag.capabilities)||[]),actEl.dataset.tool])];await patch('/api/agents/'+encodeURIComponent(actEl.dataset.id),{capabilities:caps});toast('Tool attached (new draft version)');document.querySelector('.detail-overlay')?.remove();await loadData();render(state.page)}
      else if(act==='rag-generate'){const q=state.ragQuery||'';const docs=[...new Set((state.ragResults||[]).map(r=>r.document_id))];const host=$('#rag-answer');if(host)host.innerHTML='<p class="small-note">Generating grounded answer…</p>';let run;let viaAgent=false;try{try{const insts=arr(await (await fetch(API+'/api/installations',{credentials:'same-origin'})).json());const agentsNow=arr(await (await fetch(API+'/api/agents',{credentials:'same-origin'})).json());const capsBy={};agentsNow.forEach(a=>{capsBy[a.agent_id]=a.capabilities||[]});const qa=insts.find(i=>i.enabled&&(capsBy[i.agent_id]||[]).includes('document-qa'));if(qa){const rr=await post('/api/installations/'+encodeURIComponent(qa.installation_id)+'/runs',{task:q,document_ids:docs});run=rr.run||{};viaAgent=true;if(run.status!=='completed'){const rr2=await post('/api/installations/'+encodeURIComponent(qa.installation_id)+'/runs',{task:'Answer using the attached documents: '+q,document_ids:docs});if((rr2.run||{}).status==='completed')run=rr2.run}}else{run=await post('/api/tasks',{task:q,document_ids:docs})}}catch(e){run={status:'failed',answer:'',error:e.message}}const ctxDocs=(run.document_context||[]).map(x=>typeof x==='string'?x:(x.document_id||x.name||'')).filter(Boolean);if(host)host.innerHTML=`<section class="panel"><div class="panel-head"><h3>Grounded answer</h3><span class="status ${run.status==='completed'?'':'fail'}">${esc(run.status||'')}</span></div><div class="panel-body"><p>${esc(String(run.answer||run.error||'').slice(0,1200))}</p>${ctxDocs.length?`<p class="small-note">Sources: ${esc(ctxDocs.join(', '))}</p>`:''}${viaAgent?'':'<p class="small-note">No document-QA agent is installed — generation used plain task planning, which may not decompose document questions offline. Create one in My Agents with the document-qa capability.</p>'}<div class="tag-row"><button class="btn subtle" data-action="nav-exec" data-id="${esc(run.task_id||'')}">Open execution trace</button></div></div></section>`;ragSetStage(3)}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>'}}
      else if(act==='collab-replay'){replayComm('collab',state.collabTaskId)}
      else if(act==='tool-prev'){state.toolPage=Math.max(0,(state.toolPage||0)-1);render('tool-catalog')}
      else if(act==='tool-next'){state.toolPage=(state.toolPage||0)+1;render('tool-catalog')}
      else if(act==='studio-add-node'){const uid='n'+(++state.studio.seq);state.studio.nodes.push({uid,installation_id:(state.data.installations||[])[0]?.installation_id||'',depends_on:[],require_approval:false,retries:0,x:40+state.studio.nodes.length*215,y:40+(state.studio.nodes.length%3)*120});state.studio.selected=uid;renderStudio();renderStudioConfig()}
      else if(act==='studio-port-out'){state.studio.pendingFrom=state.studio.pendingFrom===actEl.dataset.uid?null:actEl.dataset.uid;renderStudio()}
      else if(act==='studio-port-in'){const from=state.studio.pendingFrom;const to=actEl.dataset.uid;if(from&&from!==to){const node=state.studio.nodes.find(n=>n.uid===to);if(node&&!(node.depends_on||[]).includes(from)){if(studioReachable(from,to)){toast('That connection would create a cycle',true)}else{node.depends_on=[...(node.depends_on||[]),from];renderStudio();renderStudioConfig()}}}state.studio.pendingFrom=null;renderStudio()}
      else if(act==='studio-edge'){const node=state.studio.nodes.find(n=>n.uid===actEl.dataset.to);if(node){node.depends_on=(node.depends_on||[]).filter(d=>d!==actEl.dataset.from);renderStudio();renderStudioConfig();toast('Connection removed')}}
      else if(act==='studio-node-save'){const node=state.studio.nodes.find(n=>n.uid===state.studio.selected);if(node){const inst=$('#studio-node-inst');if(inst)node.installation_id=inst.value;const ap=$('#studio-node-approval');if(ap)node.require_approval=ap.checked;const rt=$('#studio-node-retries');if(rt)node.retries=Math.max(0,Math.min(5,Number(rt.value||0)));renderStudio();renderStudioConfig();toast('Node updated')}}
      else if(act==='studio-node-delete'){state.studio.nodes=state.studio.nodes.filter(n=>n.uid!==state.studio.selected);state.studio.nodes.forEach(n=>{n.depends_on=(n.depends_on||[]).filter(d=>d!==state.studio.selected)});state.studio.selected=null;renderStudio();renderStudioConfig()}
      else if(act==='studio-save'){await studioSave()}
      else if(act==='studio-clear'){state.studio.nodes=[];state.studio.selected=null;state.studio.pendingFrom=null;renderStudio();renderStudioConfig()}
      else if(act==='studio-zoom-in'){state.studio.zoom=Math.min(1.6,(state.studio.zoom||1)*1.15);renderStudio()}
      else if(act==='studio-zoom-out'){state.studio.zoom=Math.max(0.5,(state.studio.zoom||1)/1.15);renderStudio()}
      else if(act==='studio-load'){const wf=(state.data.workflows||[]).find(w=>w.workflow_id===actEl.dataset.id);if(wf)studioLoad(wf);document.querySelector('.studio-canvas')?.scrollIntoView({behavior:'smooth',block:'center'})}
      else if(act==='trace-event'){const e=(state._traceData||[])[Number(actEl.dataset.idx)];if(e)showDetail(e.event_type||'trace event',`<div class="kv-grid"><span><label>Actor</label><b>${esc(e.actor||'—')}</b></span><span><label>Time</label><b>${esc((e.timestamp||'').slice(0,19).replace('T',' '))}</b></span><span><label>Sequence</label><b>${esc(e.seq??'—')}</b></span></div><p>${esc(e.summary||'')}</p><p class="small-note">${esc(JSON.stringify(e.data||{}).slice(0,600))}</p>`)}
      else if(act==='onto-impact'){const host=$('#onto-impact-result');if(host)host.innerHTML='<p class="small-note">Analyzing impact…</p>';try{const r=await fetch(API+'/api/ontology/impact?subject='+encodeURIComponent(actEl.dataset.name),{credentials:'same-origin',headers:{Accept:'application/json'}});const d=r.ok?await r.json():{};const im=d.impact||{};if(host)host.innerHTML=`<div class="panel"><div class="panel-body"><p class="small-note">Severity <b>${esc(im.severity||'—')}</b> · ${(im.affected_tools||[]).length} tool(s), ${(im.affected_mappings||[]).length} mapping(s), ${(im.affected_capabilities||[]).length} capabilit(ies) affected.</p>${(im.notes||[]).map(n=>`<p class="small-note">${esc(n)}</p>`).join('')}</div></div>`}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>'}}
      else if(act==='agent-restore'){await post('/api/agents/'+encodeURIComponent(actEl.dataset.id)+'/restore',{});toast('Agent restored');await loadData();await loadArchivedAgents();render('my-agents')}
      else if(act==='wiz-next'){const n=state.wizStep||1;const err=$('#wiz-error');let msg='';if(n===1){const f=document.querySelector('#agent-wizard-form');if(!f.name.value.trim()||!f.summary.value.trim())msg='Name and purpose are required.'}if(n===2){const f=document.querySelector('#agent-wizard-form');if(!f.instructions.value.trim())msg='Instructions are required.'}if(err)err.textContent=msg;if(!msg)wizShowStep(Math.min(4,n+1))}
      else if(act==='wiz-back'){wizShowStep(Math.max(1,(state.wizStep||1)-1))}
      else if(act==='open-create-agent'){showAgentWizard()}
      else if(act==='install-skill'){await post('/api/skills/'+encodeURIComponent(actEl.dataset.id)+'/install',{});toast('Skill installed');await loadData();render(state.page)}
      else if(act==='delete-document'){const dr=await fetch(API+'/api/documents/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Document could not be deleted ('+dr.status+')');toast('Document deleted');await loadData();render('documents')}
      else if(act==='wf-validate'){const vr=await post('/api/workflows/'+encodeURIComponent(actEl.dataset.id)+'/validate',{});toast(vr.valid?'Workflow is valid':'Workflow issues: '+((vr.errors||[]).join('; ')||'invalid'),!vr.valid)}
      else if(act==='wf-select'){state.selectedWorkflow=actEl.dataset.id;state._wfFor=null;await loadWfRuns(actEl.dataset.id);state._wfFor=actEl.dataset.id;render('workflows')}
      else if(act==='wf-run-open'){showWfRunForm(actEl.dataset.id,actEl.dataset.name||'')}
      else if(act==='wf-detail'){navigate('workflowRunDetail',actEl.dataset.id)}
      else if(act==='wf-run-refresh'){state.page==='workflowRunDetail'?fillWorkflowRunDetail(state.routeParam):showWfRunDetail(actEl.dataset.id)}
      else if(act==='wf-approve'){await post('/api/workflow-runs/'+encodeURIComponent(actEl.dataset.id)+'/approve',{});toast('Step approved — run resumed');document.querySelector('.detail-overlay')?.remove();await loadWfRuns(state.selectedWorkflow);if(state.page==='workflowRunDetail')fillWorkflowRunDetail(state.routeParam);else render('workflows')}
      else if(act==='wf-reject'){await post('/api/workflow-runs/'+encodeURIComponent(actEl.dataset.id)+'/reject',{});toast('Run rejected');document.querySelector('.detail-overlay')?.remove();await loadWfRuns(state.selectedWorkflow);if(state.page==='workflowRunDetail')fillWorkflowRunDetail(state.routeParam);else render('workflows')}
      else if(act==='wf-pause'){await post('/api/workflow-runs/'+encodeURIComponent(actEl.dataset.id)+'/pause',{});toast('Pause requested');state.page==='workflowRunDetail'?fillWorkflowRunDetail(state.routeParam):showWfRunDetail(actEl.dataset.id)}
      else if(act==='wf-resume'){await post('/api/workflow-runs/'+encodeURIComponent(actEl.dataset.id)+'/resume',{});toast('Run resumed');state.page==='workflowRunDetail'?fillWorkflowRunDetail(state.routeParam):showWfRunDetail(actEl.dataset.id)}
      else if(act==='wf-delete'){const dr=await fetch(API+'/api/workflows/'+encodeURIComponent(actEl.dataset.id),{method:'DELETE',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()}});if(!dr.ok)throw new Error('Workflow could not be deleted ('+dr.status+')');toast('Workflow deleted');state.selectedWorkflow=null;state._wfFor=null;await loadData();render('workflows')}
      else if(act==='wf-add-step'){const host=$('#wf-steps');if(host){host.insertAdjacentHTML('beforeend',stepRow());refreshStepDeps()}}
      else if(act==='wf-remove-step'){const row=actEl.closest('.step-row');if(row)row.remove();refreshStepDeps()}
      else if(act==='mkt-install'){await mktInstall(actEl.dataset.id)}
      else if(act==='mkt-install-confirm'){await mktInstallConfirm(actEl.dataset.id,actEl.dataset.version)}
      else if(act==='mkt-install-cancel'){const h=$('#mkt-install-host');if(h)h.innerHTML=''}
      else if(act==='mkt-compare-toggle'){mktToggleCompare(actEl.dataset.id,actEl)}
      else if(act==='mkt-compare-open'){await mktOpenCompare()}
      else if(act==='mkt-compare-clear'){mktState().compare=[];render('marketplace')}
      else if(act==='mkt-cat'){const m=mktState();m.category=actEl.dataset.cat||'';m.page=1;render('marketplace')}
      else if(act==='mkt-view'){mktState().view=actEl.dataset.view;render('marketplace')}
      else if(act==='mkt-clear'){const m=mktState();Object.assign(m,{q:'',category:'',capability:'',provider:'',page:1});render('marketplace')}
      else if(act==='mkt-page-prev'){const m=mktState();m.page=Math.max(1,m.page-1);await mktFetch(false)}
      else if(act==='mkt-page-next'){const m=mktState();m.page+=1;await mktFetch(false)}
      else if(act==='mkt-retry'){await mktFetch(true)}
      else if(act==='install-agent'){await mktInstall(actEl.dataset.id)}
      else if(act==='publish-agent'){await post('/api/agents/'+encodeURIComponent(actEl.dataset.id)+'/publish',{});toast('Agent published');await loadData();render(state.page)}
      else if(act==='provider-detail'){showProviderDetail(actEl.dataset.id)}
      else if(act==='provider-tab'){state.providerFilter=actEl.dataset.filter;state.providerPage=0;render('providers')}
      else if(act==='run-detail'){showRunDetail(actEl.dataset.id)}
      else if(act==='onto-detail'){showConceptDetail(actEl.dataset.name)}
      else if(act==='onto-focus'){state.ontoFocus=actEl.dataset.name;render('ontology')}
      else if(act==='onto-act'){await post('/api/ontology/proposals/'+encodeURIComponent(actEl.dataset.id)+'/'+actEl.dataset.op,{});toast('Proposal '+actEl.dataset.op+' submitted');await loadData();render('ontology')}
      else if(act==='sign-out'){await post('/api/auth/logout',{});state.me=null;renderLogin();toast('Signed out')}
      else if(act==='save-api'){window.AGENTBAZAAR_API_BASE=$('#api-base').value.trim();toast('Connection setting applied. Reload to initialize API requests.')}
      else if(act==='save-settings'){const payload={};document.querySelectorAll('[data-setting]').forEach(el=>{payload[el.dataset.setting]=el.classList.contains('on')});const th=$('#setting-theme');if(th)payload.theme=th.value;const r=await fetch(API+'/api/auth/settings',{method:'PUT',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify(payload)});if(!r.ok)throw new Error('Settings could not be saved ('+r.status+')');state.me.settings=(await r.json()).settings;toast('Settings saved')}
      else if(act==='ontology-generate'){const result=await post('/api/ontology/generate',{});const errs=result.errors||[];const sub=(result.submitted||[]).length;toast(errs.length?('Generation reported '+errs.length+' error(s)'):('Proposals submitted: '+sub),errs.length>0);await loadData();render('ontology')}
      else if(act==='trust-probe'){await loadData();render('trust');toast('Trust evidence refreshed from provider health')}
    }catch(err){toast(err.message,true)}
  });
  document.addEventListener('submit',async e=>{
    if(e.target.id==='registry-form'){e.preventDefault();const fd=new FormData(e.target);try{const res=await post('/api/external-agents',{endpoint:fd.get('endpoint')});toast('External agent registered: '+((res.agent&&res.agent.name)||fd.get('endpoint')));await loadData();render('registries')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='schedule-form'){e.preventDefault();const fd=new FormData(e.target);try{await post('/api/schedules',{task:fd.get('task'),cadence:fd.get('cadence')});toast('Schedule created');await loadData();render('schedules')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='api-key-form'){e.preventDefault();const fd=new FormData(e.target);try{await post('/api/auth/api-keys',{provider:fd.get('provider'),value:fd.get('value')});toast('API key saved');await loadData();render('api-keys')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='agent-config-form'){e.preventDefault();const fd=new FormData(e.target);try{await patch('/api/agents/'+encodeURIComponent(state.routeParam),{name:fd.get('name'),summary:fd.get('summary'),category:fd.get('category'),visibility:fd.get('visibility'),instructions:fd.get('instructions')});toast('Agent definition saved');await loadData();fillAgentDetail(state.routeParam)}catch(err){toast(err.message,true)}return}
    if(e.target.id==='agent-test-form'){e.preventDefault();const fd=new FormData(e.target);const host=$('#agent-test-result');if(host)host.innerHTML='<p class="small-note">Running test execution…</p>';try{const res=await post('/api/installations/'+encodeURIComponent(fd.get('inst'))+'/runs',{task:fd.get('task')});const run=res.run||{};const passed=run.status==='completed';state.agentTestResult={classification:passed?'Passed':'Failed',status:run.status||'',text:[run.answer,run.error].filter(Boolean).join(' ').slice(0,400),taskId:run.task_id||''};const rr=await fetch(API+'/api/agents/'+encodeURIComponent(state.routeParam)+'/runs?limit=50',{credentials:'same-origin',headers:{Accept:'application/json'}});if(rr.ok&&state.agentDetail)state.agentDetail.runs=(await rr.json()).runs||[];toast('Test execution: '+(run.status||'done'),!passed);renderAgentTab()}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>';toast(err.message,true)}return}
    if(e.target.id==='rag-form'){e.preventDefault();const fd=new FormData(e.target);const q=String(fd.get('q')||'').trim();const topK=fd.get('top_k')||'5';const collId=fd.get('collection')||'';state.ragQuery=q;ragSetStage(1);const host=$('#rag-results');if(host)host.innerHTML='<div class="panel empty"><b>Retrieving…</b>Searching the document index.</div>';const t0=performance.now();try{const r=await fetch(API+'/api/documents/search?q='+encodeURIComponent(q)+'&top_k='+encodeURIComponent(topK),{credentials:'same-origin',headers:{Accept:'application/json'}});const d=r.ok?await r.json():{};let results=arr(d);if(collId){const col=(state.data.collections||[]).find(c=>c.collection_id===collId);const keep=new Set(col?col.document_ids||[]:[]);results=results.filter(x=>keep.has(x.document_id))}state.ragResults=results;const ms=Math.round(performance.now()-t0);ragSetStage(2);const maxScore=Math.max(0.0001,...results.map(x=>Number(x.score||0)));const concepts=arr(state.data.ontology).filter(c=>{const n=String(c.concept||'').toLowerCase();const toks=q.toLowerCase().split(/[^a-z0-9]+/).filter(t=>t.length>2);return toks.some(t=>t===n||n.includes(t))}).slice(0,8);const meta=$('#rag-meta');if(meta)meta.textContent=`Retrieval in ${ms} ms · ${results.length} chunk(s) returned${collId?' (filtered to selected collection)':''} · top score ${results.length?Number(results[0].score||0).toFixed(3):'—'}`;if(host)host.innerHTML=`<div class="panel"><div class="panel-head"><h3>Retrieved chunks</h3><span class="pill">${results.length} result(s)</span></div><div class="panel-body">${results.length?results.map(x=>`<div class="bar-row"><span title="${esc(x.name||x.document_id||'')}">${esc(x.name||x.document_id||'')} #${esc(x.chunk_index??'')}</span><svg class="bar-svg" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="2" width="100" height="6" rx="3" class="bar-track"/><rect x="0" y="2" width="${Math.round((Number(x.score||0)/maxScore)*100)}" height="6" rx="3" class="bar-fill"/></svg><b>${esc(Number(x.score||0).toFixed(3))}</b></div><p class="small-note">${esc(String(x.snippet||x.text||'').slice(0,240))}</p>`).join(''):'<p class="small-note">No chunks matched this query in the accessible index.</p>'}<h3>Ontology matches</h3><div class="tag-row">${concepts.length?concepts.map(c=>`<span class="tag">${esc(c.concept)}</span>`).join(''):'<span class="small-note">No concept names matched the query terms.</span>'}</div>${results.length?'<div class="tag-row"><button class="btn primary" data-action="rag-generate">Generate grounded answer</button></div>':''}</div></div>`}catch(err){if(host)host.innerHTML='<div class="panel empty"><b>Retrieval failed</b><p>'+esc(err.message)+'</p></div>'}return}
    if(e.target.id==='collection-form'){e.preventDefault();const fd=new FormData(e.target);const docs=[...e.target.querySelectorAll('.coll-doc-check:checked')].map(x=>x.value);try{await post('/api/knowledge-collections',{name:fd.get('name'),description:fd.get('description')||'',document_ids:docs});toast('Collection created');await loadData();render('documents')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='provider-key-form'){e.preventDefault();const fd=new FormData(e.target);try{await post('/api/auth/api-keys',{provider:fd.get('provider'),value:fd.get('value')});toast('API key saved for '+fd.get('provider'));await loadData();fillProviderDetail(state.routeParam)}catch(err){toast(err.message,true)}return}
    if(e.target.id==='agent-wizard-form'){e.preventDefault();const fd=new FormData(e.target);const caps=[...e.target.querySelectorAll('.wiz-cap:checked')].map(x=>x.value);try{const res=await post('/api/agents',{name:fd.get('name'),category:fd.get('category')||'custom',summary:fd.get('summary'),instructions:fd.get('instructions'),visibility:fd.get('visibility')||'private',capabilities:caps});document.querySelector('.detail-overlay')?.remove();toast('Agent registered as draft');await loadData();navigate('agentDetail',res.agent.agent_id)}catch(err){const we=$('#wiz-error');if(we)we.textContent=err.message;else toast(err.message,true)}return}
    if(e.target.id==='create-agent-form'){e.preventDefault();const fd=new FormData(e.target);const caps=[...e.target.querySelectorAll('.cap-check:checked')].map(x=>x.value);try{await post('/api/agents',{name:fd.get('name'),category:fd.get('category')||'custom',summary:fd.get('summary'),instructions:fd.get('instructions')||'',visibility:fd.get('visibility')||'private',capabilities:caps});document.querySelector('.detail-overlay')?.remove();toast('Agent registered');await loadData();render('my-agents')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='agent-run-form'){e.preventDefault();const fd=new FormData(e.target);const host=$('#agent-run-result');if(host)host.innerHTML='<p class="small-note">Running agent…</p>';try{const res=await post('/api/installations/'+encodeURIComponent(fd.get('inst'))+'/runs',{task:fd.get('task')});const run=res.run||{};if(host)host.innerHTML=`<div class="setting-row"><span><b>${esc(run.status||'done')}</b><small>${esc(String(run.answer||'').slice(0,500))}</small></span></div>`;toast('Agent run finished: '+(run.status||''))}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>';toast(err.message,true)}return}
    if(e.target.id==='wf-builder-form'){e.preventDefault();const fd=new FormData(e.target);const rows=[...document.querySelectorAll('#wf-steps .step-row')];const nodes=rows.map((row,i)=>{const inst=row.querySelector('.wf-inst').value;const dep=row.querySelector('.wf-dep').value;return{id:'step'+(i+1),installation_id:inst,depends_on:dep===''?[]:['step'+(Number(dep)+1)],retries:0,require_approval:row.querySelector('.wf-approval').checked}});try{await post('/api/workflows/graph',{name:fd.get('name')||'Untitled workflow',graph:{nodes}});toast('Workflow saved');await loadData();render('workflows')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='wf-run-form'){e.preventDefault();const fd=new FormData(e.target);try{await post('/api/workflows/'+encodeURIComponent(fd.get('wid'))+'/runs/durable',{input:fd.get('input')});document.querySelector('.detail-overlay')?.remove();toast('Durable run started');state.selectedWorkflow=fd.get('wid');state._wfFor=null;await loadWfRuns(fd.get('wid'));state._wfFor=fd.get('wid');render('workflows')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='document-upload-form'){e.preventDefault();const fd=new FormData(e.target);try{const r=await fetch(API+'/api/documents',{method:'POST',credentials:'same-origin',headers:{'X-CSRF-Token':csrf()},body:fd});if(!r.ok){const d=await r.json().catch(()=>({}));throw new Error((d.detail&&d.detail.message)||d.detail||('Upload failed ('+r.status+')'))}toast('Document uploaded');await loadData();render('documents')}catch(err){toast(err.message,true)}return}
    if(e.target.id==='login-form'){e.preventDefault();const em=$('#login-email').value.trim();const pw=$('#login-password').value;const mode=e.target.dataset.mode||'login';try{await post(mode==='register'?'/api/auth/register':'/api/auth/login',{email:em,password:pw});await boot()}catch(err){const le=$('#login-error');if(le)le.textContent=err.message}return}
    if(e.target.id==='mkt-discover-form'){e.preventDefault();const host=$('#mkt-discover-results');const q=($('#mkt-discover-q')||{}).value?.trim()||'';const m=mktState();m.discoverQuery=q;if(host)host.innerHTML='<p class="small-note">Discovering agents for your task…</p>';try{const d=await post('/api/marketplace/discover',{q,limit:10});m.discover=d;if(host)host.innerHTML=mktDiscoverHTML(d)}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>'}return}
    if(e.target.id==='provider-match-form'){e.preventDefault();const host=$('#provider-match-results');const params=new URLSearchParams();const q=($('#provider-match-q')||{}).value?.trim();const cap=($('#provider-match-capability')||{}).value?.trim();if(cap)params.set('capability',cap);if(q)params.set('q',q);if(host)host.innerHTML='<p class="small-note">Matching providers…</p>';try{const r=await fetch(API+'/api/marketplace/match?'+params.toString(),{credentials:'same-origin',headers:{Accept:'application/json'}});const d=await r.json();const m=d.matches||[];if(host)host.innerHTML=m.length?`<div class="table-wrap"><table class="table"><thead><tr><th>Provider</th><th>Trust</th><th>Score</th><th>Why</th><th>Evidence</th></tr></thead><tbody>${m.map(x=>`<tr><td><b>${esc(x.provider)}</b><br><small>${esc(x.capability||'')}</small></td><td>${esc(x.trust??'—')}</td><td>${esc(x.score??'—')}</td><td>${esc((x.reasons||[]).join('; '))}</td><td>${esc((x.evidence||[]).slice(0,2).join('; '))}</td></tr>`).join('')}</tbody></table></div>`:'<p class="small-note">No providers matched. Try a broader capability or query.</p>'}catch(err){if(host)host.innerHTML='<p class="small-note">'+esc(err.message)+'</p>'}return}
    if(e.target.id==='task-form'){e.preventDefault();state.dashFollowLive=true;const task=new FormData(e.target).get('task');try{const result=await post('/api/tasks',{input:task,task});toast('Task submitted: '+(result.status||''));await loadData();if(state.page==='dashboard')initDashboard();else render('executions')}catch(err){toast(`Task could not be submitted: ${err.message}`,true)}}
  });
  document.addEventListener('change',async e=>{const id=e.target.id;if(id==='exec-status-filter'){state.execStatus=e.target.value;render('executions')}else if(id==='collab-task-select'){loadCollabComm(e.target.value)}else if(id==='tool-exec-filter'){state.toolExec=e.target.value;state.toolPage=0;render('tool-catalog')}else if(id==='tool-health-filter'){state.toolHealthF=e.target.value;state.toolPage=0;render('tool-catalog')}else if(id==='dash-task-select'){loadDashComm(e.target.value)}else if(id==='feed-source'){applyFeedFilters()}else if(id==='my-status-filter'){state.myStatus=e.target.value;state.myPage=0;if(id==='my-status-filter'&&e.target.value==='archived')await loadArchivedAgents();render('my-agents')}else if(id==='my-category-filter'){state.myCategory=e.target.value;state.myPage=0;render('my-agents')}else if(id==='my-sort'){state.mySort=e.target.value;state.myPage=0;render('my-agents')}});
  document.addEventListener('input',e=>{
    if(e.target.id==='mkt-q'){const m=mktState();clearTimeout(m._t);m._t=setTimeout(()=>{m.q=e.target.value.trim();m.page=1;mktFetch(false)},300)}
    if(e.target.id==='agent-filter'||e.target.id==='agent-category'||e.target.id==='agent-cap-filter'){const q=(($('#agent-filter')||{}).value||'').toLowerCase();const c=($('#agent-category')||{}).value||'';const capq=(($('#agent-cap-filter')||{}).value||'').toLowerCase();const host=$('#agent-results');if(host)host.innerHTML=agentCards(state.agents.filter(a=>(!c||a.category===c)&&(!capq||(a.capabilities||[]).join(' ').toLowerCase().includes(capq))&&JSON.stringify(a).toLowerCase().includes(q)),'install')}
    if(e.target.id==='provider-filter'){state.providerQuery=e.target.value;state.providerPage=0;render('providers');const el=$('#provider-filter');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='provider-health-filter'){state.providerHealth=e.target.value;state.providerPage=0;render('providers')}
    if(e.target.id==='wiz-tool-search'){const q=e.target.value.toLowerCase();document.querySelectorAll('.wiz-tool-row').forEach(r=>{r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'})}
    if(e.target.id==='agent-tool-search'){state.agentToolQuery=e.target.value;renderAgentTab();const el=$('#agent-tool-search');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='feed-agent'){applyFeedFilters()}
    if(e.target.id==='exec-search'){state.execQuery=e.target.value;render('executions');const el=$('#exec-search');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='cat-search'){state.catQuery=e.target.value;render('provider-catalog');const el=$('#cat-search');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='tool-search'){state.toolQuery=e.target.value;state.toolPage=0;render('tool-catalog');const el=$('#tool-search');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='collab-msg-filter'){applyCollabMsgFilter()}
    if(e.target.id==='my-search'){state.myQuery=e.target.value;state.myPage=0;render('my-agents');const el=$('#my-search');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='my-cap-filter'){state.myCapQuery=e.target.value;state.myPage=0;render('my-agents');const el=$('#my-cap-filter');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='audit-filter'){state.auditQuery=e.target.value;render('audit');const el=$('#audit-filter');if(el){el.focus();try{el.setSelectionRange(el.value.length,el.value.length)}catch(err){}}}
    if(e.target.id==='onto-filter'){const q=e.target.value.toLowerCase();const list=arr(state.data.ontology).filter(c=>JSON.stringify(c).toLowerCase().includes(q));const el=$('#onto-list');if(el)el.innerHTML=conceptRows(list.slice(0,40))}
  });
  document.addEventListener('change',e=>{if(!e.target.id||!e.target.id.startsWith('mkt-'))return;const m=mktState();if(e.target.id==='mkt-category')m.category=e.target.value;else if(e.target.id==='mkt-capability')m.capability=e.target.value;else if(e.target.id==='mkt-provider')m.provider=e.target.value;else if(e.target.id==='mkt-sort')m.sort=e.target.value;else return;m.page=1;mktFetch(false)});
  document.addEventListener('click',e=>{if(e.target.matches('[data-toggle],[data-setting]'))e.target.classList.toggle('on');if(e.target.id==='mobile-menu')$('#sidebar').classList.toggle('open')});
  $('#global-search').addEventListener('keydown',e=>{if(e.key==='Enter'){render('marketplace');const f=$('#mkt-q')||$('#agent-filter');if(f){f.value=e.target.value;f.dispatchEvent(new Event('input'))}}});
  function renderLogin(){
    document.body.classList.add('auth-locked');
    $('#page-content').innerHTML=`<div class="login-wrap"><form class="panel login-panel" id="login-form"><div class="panel-head"><h3>Sign in to AgentBazaar</h3></div><div class="panel-body"><div class="field"><label>Email</label><input id="login-email" type="email" required autocomplete="username" placeholder="you@example.com"></div><div class="field"><label>Password</label><input id="login-password" type="password" required autocomplete="current-password"></div><button class="btn primary btn-block" type="submit">Sign in</button><p class="small-note" id="login-error"></p><p class="small-note">New here? <a href="#" id="login-register-link">Create an account</a></p></div></form></div>`;
  }
  function startLive(){
    try{const es=new EventSource('/api/gateway/events');es.onmessage=ev=>{try{const d=JSON.parse(ev.data);const feed=document.querySelector('#live-feed');if(feed){const div=document.createElement('div');div.className='activity';feedAppend({source:'gateway',title:d.type||d.event||'Gateway event',sub:d.agent_id||d.agent||d.message||'',time:'',taskId:'',agent:d.agent_id||d.agent||''});const tile=document.querySelector('[data-role="provider"]');if(tile){tile.classList.add('tile-flash');setTimeout(()=>tile.classList.remove('tile-flash'),900)}}}catch(e){}};es.onerror=()=>{es.close()}}catch(e){}
  }
  async function boot(){
    try{const r=await fetch('/api/auth/me',{credentials:'same-origin',headers:{Accept:'application/json'}});const me=await r.json();if(me&&me.authenticated&&me.user&&me.user.email){state.me=me;document.body.classList.remove('auth-locked');const av=$('#profile-avatar');if(av)av.textContent=(me.user.display_name||me.user.email||'U').trim().charAt(0).toUpperCase();const nm=$('#profile-name');if(nm)nm.textContent=me.user.display_name||me.user.email;const sub=$('#profile-sub');if(sub)sub.textContent=me.workspace?.name||'Workspace';await loadData();const r0=routeFromPath(location.pathname);render(r0.page,r0.param);startLive();startExecStream();return}}catch(e){}
    renderLogin();
  }
  window.addEventListener('popstate',()=>{const r=routeFromPath(location.pathname);render(r.page,r.param)});
  boot();
})();