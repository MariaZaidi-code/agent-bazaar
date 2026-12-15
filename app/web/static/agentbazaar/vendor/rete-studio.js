/* AgentBazaar Workflow Studio — Rete.js integration adapter.
 *
 * Vendored libraries (same-origin UMD builds, MIT — see rete-LICENSE.txt and
 * each file's banner; loaded by index.html before app.js):
 *   rete.min.js                    rete@2.0.6            (window.Rete)
 *   rete-area-plugin.min.js        rete-area-plugin@2.3.2 (window.ReteAreaPlugin)
 *   rete-connection-plugin.min.js  rete-connection-plugin@2.0.5 (window.ReteConnectionPlugin)
 *   rete-render-utils.min.js       rete-render-utils@2.0.3 (window.ReteRenderUtils)
 *
 * Rete v2 is renderer-agnostic: the official renderers are framework-bound
 * (rete-react-plugin etc.), so this adapter is the vanilla renderer. It
 * implements the contract the plugins expect:
 *   - 'render' type 'node'       -> build the node card; emit one 'render'
 *     per socket ({element,type:'socket',nodeId,key,side}) so the connection
 *     plugin can cache sockets and attach pointer handling, then 'rendered'.
 *   - 'render' type 'connection' -> draw an SVG path via
 *     ReteRenderUtils.classicConnectionPath between socket centers computed
 *     from the DOM (same algorithm as DOMSocketPosition: center in node +
 *     node position + 12px side offset); pseudo-connections during drag use
 *     the plugin-provided pointer point.
 *   - 'unmount' -> forward per-socket unmounts so the connection plugin can
 *     drop its socket cache entries.
 *
 * The editor model IS the workflow graph: Rete node ids are the studio uids
 * ('n1', ...), the single 'out'/'in' sockets map to depends_on edges, and
 * node positions round-trip into the serialized graph as `position`.
 * Cycle prevention lives in the ClassicFlow canMakeConnection guard.
 * State stays authoritative in app.js (state.studio.nodes); this module only
 * mirrors it into Rete and reports interactions back through hooks.
 */
(function () {
  'use strict';
  var SVGNS = 'http://www.w3.org/2000/svg';
  var editor = null, area = null, connPlugin = null, containerEl = null, hooks = null;
  var socketEls = new Map();   /* "nodeId|key" -> socket element */

  /* Socket wiring.
   *
   * The vendored connection plugin binds its socket listener to the raw DOM
   * event and then calls pick(event, 'down'), while its state machine reads
   * `payload.socket` and `payload.event === 'down'`. A raw event carries
   * neither, so the pick was dropped and no connection could ever be made by
   * drag or by click. The socket elements are ours, so this module starts and
   * finishes the pick itself and creates a real editor connection, which then
   * runs through the same onConnect hook as before. */
  var picking = null;
  var labelSigs = new Map();   /* nodeId -> last rendered label signature */
  var disposables = [];
  var rafPending = false;
  var syncPromise = null;   /* last in-flight syncNodes(), awaited by fit() */
  var pendingFit = false;   /* fit once after a fresh attach's first sync */

  function available() {
    return !!(window.Rete && window.ReteAreaPlugin && window.ReteConnectionPlugin && window.ReteRenderUtils);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* Center of `child` relative to `parent` (same walk as rete-render-utils'
   * getElementCenter). */
  function centerIn(child, parent) {
    var x = child.offsetLeft, y = child.offsetTop, el = child.offsetParent, guard = 0;
    while (el && el !== parent && guard++ < 64) {
      x += el.offsetLeft + el.clientLeft;
      y += el.offsetTop + el.clientTop;
      el = el.offsetParent;
    }
    return { x: x + child.offsetWidth / 2, y: y + child.offsetHeight / 2 };
  }

  function socketPoint(nodeId, key, side) {
    if (!area) return null;
    var view = area.nodeViews.get(nodeId);
    var el = socketEls.get(nodeId + '|' + key);
    if (!view || !el) return null;
    var c = centerIn(el, view.element);
    return { x: view.position.x + c.x + (side === 'input' ? -12 : 12), y: view.position.y + c.y };
  }

  function ensurePath(element) {
    var svg = element.querySelector('svg.ab-conn-svg');
    if (!svg) {
      svg = document.createElementNS(SVGNS, 'svg');
      svg.setAttribute('class', 'ab-conn-svg');
      svg.setAttribute('aria-hidden', 'true');
      var p = document.createElementNS(SVGNS, 'path');
      p.setAttribute('class', 'ab-conn-path');
      svg.appendChild(p);
      element.appendChild(svg);
    }
    return svg.querySelector('path');
  }

  function drawConnection(element, payload, extra) {
    var path = ensurePath(element);
    if (!path || !payload) return;
    element._abPayload = payload;
    if (!element.dataset.abDbl) {
      element.dataset.abDbl = '1';
      element.addEventListener('dblclick', function () {
        var p = element._abPayload;
        if (p && p.source && p.target && hooks && hooks.onDisconnect) hooks.onDisconnect(p.source, p.target);
      });
    }
    var start = (extra && extra.start) || (payload.source ? socketPoint(payload.source, payload.sourceOutput, 'output') : null);
    var end = (extra && extra.end) || (payload.target ? socketPoint(payload.target, payload.targetInput, 'input') : null);
    var pseudo = !!(payload.isPseudo || (extra && (extra.start || extra.end)));
    path.setAttribute('class', 'ab-conn-path' + (pseudo ? ' pseudo' : ''));
    if (start && end) {
      path.setAttribute('d', window.ReteRenderUtils.classicConnectionPath([start, end], 0.5));
    }
  }

  function redrawAll() {
    if (!editor || !area) return;
    var list = editor.getConnections();
    for (var i = 0; i < list.length; i++) {
      var view = area.connectionViews.get(list[i].id);
      if (view) drawConnection(view.element, list[i], null);
    }
  }

  function scheduleRedraw() {
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(function () { rafPending = false; redrawAll(); });
  }

  function renderNode(element, node) {
    var rec = null, i, nodes = hooks && hooks.getNodes ? hooks.getNodes() : [];
    for (i = 0; i < nodes.length; i++) { if (nodes[i].uid === node.id) { rec = nodes[i]; break; } }
    /* Flush this node's previous socket elements so the connection plugin
     * drops their cache entries/listeners before the card is rebuilt. */
    ['in', 'out'].forEach(function (key) {
      var prev = socketEls.get(node.id + '|' + key);
      if (prev) {
        socketEls.delete(node.id + '|' + key);
        void area.emit({ type: 'unmount', data: { element: prev } });
      }
    });
    var info = (hooks && hooks.labelFor && rec) ? hooks.labelFor(rec) : { title: node.id, sub: '' };
    element.classList.add('ab-node-wrap');
    element.innerHTML = '';
    var card = document.createElement('div');
    card.setAttribute('class', 'ab-node' + (node.selected ? ' selected' : ''));
    card.innerHTML =
      '<span class="sn-kind">' + esc(rec ? (rec.type || 'agent') : 'node') + '</span>' +
      '<div class="sn-title">' + esc(info.title) + '</div>' +
      '<div class="sn-sub">' + esc(info.sub) + '</div>';
    var inEl = document.createElement('span');
    inEl.setAttribute('class', 'ab-socket ab-socket-in');
    inEl.setAttribute('title', 'Input — drop a connection here');
    var outEl = document.createElement('span');
    outEl.setAttribute('class', 'ab-socket ab-socket-out');
    outEl.setAttribute('title', 'Output — drag to a node input');
    /* Socket pointerdown must not start a node drag; the connection plugin
     * adds its own listener to the same element and still receives the event
     * (same-element listeners are unaffected by stopPropagation). */
    var inData = { element: inEl, type: 'socket', nodeId: node.id, key: 'in', side: 'input' };
    var outData = { element: outEl, type: 'socket', nodeId: node.id, key: 'out', side: 'output' };
    inEl.addEventListener('pointerdown', function (e) { e.stopPropagation(); picking = { data: inData, x: e.clientX, y: e.clientY }; });
    outEl.addEventListener('pointerdown', function (e) { e.stopPropagation(); picking = { data: outData, x: e.clientX, y: e.clientY }; });
    card.appendChild(inEl);
    card.appendChild(outEl);
    element.appendChild(card);
    socketEls.set(node.id + '|in', inEl);
    socketEls.set(node.id + '|out', outEl);
    void area.emit({ type: 'render', data: { element: inEl, type: 'socket', nodeId: node.id, key: 'in', side: 'input' } });
    void area.emit({ type: 'render', data: { element: outEl, type: 'socket', nodeId: node.id, key: 'out', side: 'output' } });
    void area.emit({ type: 'rendered', data: { element: element, type: 'node', payload: node } });
  }

  function rendererPipe(context) {
    if (!context || typeof context !== 'object' || !('type' in context)) return context;
    var d = context.data;
    if (context.type === 'render' && d) {
      if (d.type === 'node') renderNode(d.element, d.payload);
      else if (d.type === 'connection') drawConnection(d.element, d.payload, d);
    } else if (context.type === 'unmount' && d && d.element) {
      var dead = [];
      socketEls.forEach(function (el, key) {
        if (d.element === el || d.element.contains(el)) dead.push([key, el]);
      });
      dead.forEach(function (pair) {
        socketEls.delete(pair[0]);
        void area.emit({ type: 'unmount', data: { element: pair[1] } });
      });
      d.element.innerHTML = '';
    }
    return context;
  }

  /* ClassicFlow stays in its Picked state after a rejected drop (click-click
   * semantics), which would leave the dashed pseudo-connection armed after a
   * drag ends. Rule: a pointerup that merely clicks (no movement) keeps the
   * pick armed for the second click; a pointerup after real movement that
   * created no connection cancels the pick (drop unmounts the pseudo). */
  var gestureDown = null;
  function interactionPipe(context) {
    if (!context || typeof context !== 'object' || !('type' in context)) return context;
    var d = context.data;
    if (context.type === 'pointerup' && d && d.event && gestureDown) {
      var moved = Math.abs(d.event.clientX - gestureDown.x) + Math.abs(d.event.clientY - gestureDown.y);
      var created = editor && editor.getConnections().length !== gestureDown.conns;
      gestureDown = null;
      if (!created && moved > 6 && connPlugin && typeof connPlugin.drop === 'function') {
        /* The plugin's async pick('up') continuation re-mounts the pseudo
         * connection after this pipe returns; cancelling synchronously here
         * would be undone by that mount. Defer one macrotask (microtasks
         * drain first) and only drop if the same flow is still armed. */
        var armedFlow = connPlugin.currentFlow;
        if (armedFlow) {
          setTimeout(function () {
            if (connPlugin && connPlugin.currentFlow === armedFlow) connPlugin.drop();
          }, 0);
        }
      }
    } else if (context.type === 'nodetranslated' && d && d.position) {
      if (hooks && hooks.onMoved) hooks.onMoved(d.id, d.position.x, d.position.y);
      scheduleRedraw();
    } else if (context.type === 'nodepicked' && d) {
      if (hooks && hooks.onSelect) hooks.onSelect(d.id);
    } else if (context.type === 'rendered' || context.type === 'noderesized') {
      scheduleRedraw();
    }
    return context;
  }

  function connectionPipe(context) {
    if (!context || typeof context !== 'object' || !('type' in context)) return context;
    var c = context.data;
    if (context.type === 'connectioncreated' && c && hooks && hooks.onConnect) hooks.onConnect(c.source, c.target);
    else if (context.type === 'connectionremoved' && c && hooks && hooks.onDisconnect) hooks.onDisconnect(c.source, c.target);
    scheduleRedraw();
    return context;
  }

  /* True when `from` can reach `to` through existing editor connections. */
  function reaches(from, to) {
    var seen = new Set([from]), stack = [from];
    var conns = editor ? editor.getConnections() : [];
    while (stack.length) {
      var cur = stack.pop();
      if (cur === to) return true;
      for (var i = 0; i < conns.length; i++) {
        if (conns[i].source === cur && !seen.has(conns[i].target)) {
          seen.add(conns[i].target);
          stack.push(conns[i].target);
        }
      }
    }
    return false;
  }

  /* Socket data for an element in the canvas socket registry. */
  function socketDataAt(el) {
    var found = null;
    socketEls.forEach(function (socketEl, key) {
      if (found || socketEl !== el) return;
      var parts = key.split('|');
      found = {
        element: socketEl, type: 'socket', nodeId: parts[0], key: parts[1],
        side: parts[1] === 'in' ? 'input' : 'output'
      };
    });
    return found;
  }

  /* Finish the socket pick started on pointerdown: create the connection when
   * the pointer is released over a compatible socket of another node. */
  function finishPick(event) {
    if (!picking) return;
    var from = picking.data;
    picking = null;
    var target = document.elementFromPoint(event.clientX, event.clientY);
    var socketEl = target && target.closest ? target.closest('.ab-socket') : null;
    if (!socketEl) return;
    var to = socketDataAt(socketEl);
    if (!to) return;
    var src = from, tgt = to;
    if (src.side === 'input' && tgt.side === 'output') { src = to; tgt = from; }
    if (src.side !== 'output' || tgt.side !== 'input' || src.nodeId === tgt.nodeId) return;
    if (reaches(tgt.nodeId, src.nodeId)) {
      if (hooks && hooks.onCycle) hooks.onCycle();
      return;
    }
    var CP = window.Rete && window.Rete.ClassicPreset;
    var sourceNode = editor && editor.getNode(src.nodeId);
    var targetNode = editor && editor.getNode(tgt.nodeId);
    if (!CP || !sourceNode || !targetNode) return;
    var alreadyLinked = editor.getConnections().some(function (c) {
      return c.source === src.nodeId && c.target === tgt.nodeId;
    });
    if (alreadyLinked) return;
    editor.addConnection(new CP.Connection(sourceNode, 'out', targetNode, 'in')).then(function () {
      if (hooks && hooks.onConnect) hooks.onConnect(src.nodeId, tgt.nodeId);
      scheduleRedraw();
    }).catch(function () { /* duplicate or rejected connection */ });
  }

  function teardown() {
    if (area && typeof area.destroy === 'function') { try { area.destroy(); } catch (e) { /* already gone */ } }
    while (disposables.length) { try { disposables.pop()(); } catch (e) { /* noop */ } }
    if (containerEl) {
      var canvas = containerEl.closest ? containerEl.closest('.studio-canvas') : null;
      if (canvas) canvas.classList.remove('has-rete');
      containerEl.innerHTML = '';
    }
    editor = null; area = null; connPlugin = null; containerEl = null;
    socketEls.clear();
    labelSigs.clear();
  }

  function attach(container, h) {
    if (!available() || !container) return false;
    hooks = h;
    if (editor && containerEl === container) return true;
    teardown();
    try {
      editor = new window.Rete.NodeEditor();
      area = new window.ReteAreaPlugin.AreaPlugin(container);
      editor.use(area);
      connPlugin = new window.ReteConnectionPlugin.ConnectionPlugin();
      /* Presets are factories: findPreset calls preset(socketData) per pick
       * session and expects a fresh flow (or a falsy value to skip). */
      connPlugin.addPreset(function () {
        return new window.ReteConnectionPlugin.ClassicFlow({
          canMakeConnection: function (initial, socket) {
            var CP = window.ReteConnectionPlugin;
            if (!CP.canMakeConnection(initial, socket)) return false;
            var pair = CP.getSourceTarget(initial, socket);
            if (!pair) return false;
            if (pair[0].nodeId === pair[1].nodeId) return false;
            if (reaches(pair[1].nodeId, pair[0].nodeId)) {
              if (hooks && hooks.onCycle) hooks.onCycle();
              return false;
            }
            return true;
          }
        });
      });
      area.use(connPlugin);
      var ext = window.ReteAreaPlugin.AreaExtensions;
      if (ext && ext.selectableNodes && ext.selector) {
        var sel = ext.selectableNodes(area, ext.selector(), { accumulating: ext.accumulateOnCtrl ? ext.accumulateOnCtrl() : undefined });
        if (sel && typeof sel.destroy === 'function') disposables.push(function () { sel.destroy(); });
      }
      if (ext && ext.zIndexNodesOrder) ext.zIndexNodesOrder(area);
      area.addPipe(rendererPipe);
      area.addPipe(interactionPipe);
      editor.addPipe(connectionPipe);
      var onKey = function (e) {
        if (e.key === 'Escape' && connPlugin && typeof connPlugin.drop === 'function') connPlugin.drop();
      };
      document.addEventListener('keydown', onKey);
      disposables.push(function () { document.removeEventListener('keydown', onKey); });
      /* Capture-phase gesture tracking: socket pointerdown handlers (ours and
       * the connection plugin's) stop propagation, so the area never emits
       * 'pointerdown' for socket drags. Capture at the container instead;
       * the matching 'pointerup' still arrives via the area pipe. */
      var onCapDown = function (e) {
        gestureDown = {
          x: e.clientX, y: e.clientY,
          conns: editor ? editor.getConnections().length : 0
        };
      };
      container.addEventListener('pointerdown', onCapDown, true);
      disposables.push(function () { container.removeEventListener('pointerdown', onCapDown, true); });
      /* Capture phase: the area plugin stops pointerup propagation on the
       * canvas, so a bubbling listener on document never runs. */
      var onSocketUp = function (e) { finishPick(e); };
      document.addEventListener('pointerup', onSocketUp, true);
      disposables.push(function () { document.removeEventListener('pointerup', onSocketUp, true); });
      picking = null;
      containerEl = container;
      var canvas = container.closest ? container.closest('.studio-canvas') : null;
      if (canvas) canvas.classList.add('has-rete');
      pendingFit = true;
      return true;
    } catch (e) {
      teardown();
      return false;
    }
  }

  async function syncNodes() {
    if (!editor || !hooks || !hooks.getNodes) return;
    try {
      await syncNodesInner();
      /* A freshly attached canvas has no view transform yet: fit the graph
         once the nodes exist so a re-render never leaves it off-screen. */
      if (pendingFit) { pendingFit = false; fit(); }
    } catch (e) {
      /* Loud, not fatal: the studio state stays authoritative and the next
       * renderStudio() retries the full reconciliation. */
      console.error('ABRete sync failed', e);
    }
  }

  async function syncNodesInner() {
    var records = hooks.getNodes() || [];
    var wanted = new Set(records.map(function (r) { return r.uid; }));
    var CP = window.Rete.ClassicPreset;
    var i, rec, node;
    /* Remove stale edges first (removeNode does not cascade in Rete v2). */
    var conns = editor.getConnections().slice();
    for (i = 0; i < conns.length; i++) {
      if (!wanted.has(conns[i].source) || !wanted.has(conns[i].target)) {
        try { await editor.removeConnection(conns[i].id); } catch (e) { /* already gone */ }
      }
    }
    var existing = editor.getNodes().slice();
    for (i = 0; i < existing.length; i++) {
      if (!wanted.has(existing[i].id)) {
        try { await editor.removeNode(existing[i].id); } catch (e) { /* already gone */ }
      }
    }
    for (i = 0; i < records.length; i++) {
      rec = records[i];
      node = editor.getNode(rec.uid);
      var wantSelectedNow = !!(hooks.getSelected && hooks.getSelected() === rec.uid);
      var infoNow = hooks.labelFor(rec);
      var sigNow = infoNow.title + '|' + infoNow.sub + '|' + (wantSelectedNow ? '1' : '0');
      if (!node) {
        /* ClassicPreset.Node(label) mints its own id via getUID(); the studio
         * uid must BE the Rete id so state and editor share one identity. */
        node = new CP.Node(infoNow.title);
        node.id = rec.uid;
        node.addInput('in', new CP.Input(new CP.Socket('flow'), 'in', true));
        node.addOutput('out', new CP.Output(new CP.Socket('flow'), 'out'));
        await editor.addNode(node);
        await area.translate(rec.uid, { x: rec.x || 0, y: rec.y || 0 });
        node.selected = wantSelectedNow;
        labelSigs.set(rec.uid, sigNow); /* initial render already drawn by addNodeView */
      } else {
        var view = area.nodeViews.get(rec.uid);
        if (view && (Math.abs(view.position.x - (rec.x || 0)) > 0.5 || Math.abs(view.position.y - (rec.y || 0)) > 0.5)) {
          await area.translate(rec.uid, { x: rec.x || 0, y: rec.y || 0 });
        }
        node.selected = wantSelectedNow;
        if (labelSigs.get(rec.uid) !== sigNow) {
          labelSigs.set(rec.uid, sigNow);
          await area.update('node', rec.uid);
        }
      }
    }
    var want = new Set();
    records.forEach(function (r) {
      (r.depends_on || []).forEach(function (d) { want.add(d + '|' + r.uid); });
    });
    var have = new Set(editor.getConnections().map(function (c) { return c.source + '|' + c.target; }));
    for (i = 0; i < records.length; i++) {
      rec = records[i];
      var deps = rec.depends_on || [];
      for (var j = 0; j < deps.length; j++) {
        var key = deps[j] + '|' + rec.uid;
        if (want.has(key) && !have.has(key) && editor.getNode(deps[j]) && editor.getNode(rec.uid)) {
          await editor.addConnection(new CP.Connection(editor.getNode(deps[j]), 'out', editor.getNode(rec.uid), 'in'));
          have.add(key);
        }
      }
    }
    conns = editor.getConnections().slice();
    for (i = 0; i < conns.length; i++) {
      if (!want.has(conns[i].source + '|' + conns[i].target)) {
        try { await editor.removeConnection(conns[i].id); } catch (e) { /* already gone */ }
      }
    }
    scheduleRedraw();
  }

  function zoomBy(factor) {
    if (!area) return false;
    try {
      var t = (area.area && area.area.transform) || area.transform;
      var k = t ? t.k : 1;
      area.zoom(k * factor);
      return true;
    } catch (e) { return false; }
  }

  /* Fit the view to the graph. A fit requested right after sync() must wait
     for the async reconciliation to finish, otherwise zoomAt runs against an
     empty or stale node set and the loaded graph lands off-screen. */
  function fit() {
    if (!editor || !area) return;
    var run = function () {
      requestAnimationFrame(function () {
        try {
          if (!editor || !area) return;
          var nodes = editor.getNodes();
          if (!nodes.length) return;
          var ext = window.ReteAreaPlugin.AreaExtensions;
          if (ext && ext.zoomAt) {
            var p = ext.zoomAt(area, nodes);
            if (p && typeof p.catch === 'function') p.catch(function () {});
          }
        } catch (e) { /* noop */ }
      });
    };
    if (syncPromise && typeof syncPromise.then === 'function') syncPromise.then(run, run);
    else run();
  }

  window.ABRete = {
    available: available,
    attach: attach,
    sync: function () { syncPromise = syncNodes(); return syncPromise; },
    zoomBy: zoomBy,
    fit: fit,
    destroy: teardown,
    /* Diagnostic accessor for support/debugging (read-only handle). */
    internals: function () { return { editor: editor, area: area, conn: connPlugin }; },
    version: 'rete-2.0.6+area-2.3.2+connection-2.0.5+render-utils-2.0.3'
  };
})();
