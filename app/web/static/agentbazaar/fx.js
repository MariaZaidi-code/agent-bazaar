/* AgentBazaar visual FX runtime: ambient particle canvas, data-driven 3D agent
   map, page transitions, flow dots on graphs, shimmer loading, animated empty
   states, confetti on completed runs, command palette, guided tour, status
   pulses and micro feedback. Presentation only — no data or backend logic
   runs here. Every motion turns off under prefers-reduced-motion. */
(function () {
  "use strict";
  var reduced = false;
  try { reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) {}
  var THREE_URL = "/static/agentbazaar/vendor/three.min.js";
  var threePromise = null;

  function loadThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (!threePromise) {
      threePromise = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = THREE_URL;
        s.onload = function () { window.THREE ? resolve(window.THREE) : reject(new Error("no THREE")); };
        s.onerror = function () { reject(new Error("three failed")); };
        document.head.appendChild(s);
      });
    }
    return threePromise;
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function getJSON(url) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("bad " + r.status); return r.json(); })
      .catch(function () { return null; });
  }

  /* ---------- 1. Ambient background: drifting blobs + particle web ---------- */
  function initBackground() {
    if (document.getElementById("ab-fx-bg")) return;
    var wrap = document.createElement("div");
    wrap.id = "ab-fx-bg";
    wrap.setAttribute("aria-hidden", "true");
    wrap.innerHTML = '<i class="ab-fx-blob b1"></i><i class="ab-fx-blob b2"></i><i class="ab-fx-blob b3"></i><canvas id="ab-fx-canvas"></canvas>';
    document.body.insertBefore(wrap, document.body.firstChild);

    var canvas = wrap.querySelector("canvas");
    var ctx = canvas.getContext("2d");
    if (!ctx) return;
    var dpr = 1, W = 0, H = 0, pts = [], raf = 0, last = 0, visible = true;
    var palette = ["67,139,114", "40,125,134", "82,125,155", "214,163,77"];
    var mouse = { x: -9999, y: -9999 };

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = window.innerWidth; H = window.innerHeight;
      canvas.width = Math.floor(W * dpr); canvas.height = Math.floor(H * dpr);
      canvas.style.width = W + "px"; canvas.style.height = H + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var target = Math.max(26, Math.min(64, Math.round(W * H / 26000)));
      pts = [];
      for (var i = 0; i < target; i++) {
        pts.push({
          x: Math.random() * W, y: Math.random() * H,
          vx: (Math.random() - 0.5) * 0.22, vy: (Math.random() - 0.5) * 0.22,
          r: 1 + Math.random() * 1.8, c: palette[i % palette.length],
          ph: Math.random() * 6.28
        });
      }
    }

    function draw(t, dt) {
      ctx.clearRect(0, 0, W, H);
      var link = 128;
      for (var i = 0; i < pts.length; i++) {
        var p = pts[i];
        if (!reduced && dt) {
          p.x += p.vx * dt * 0.06; p.y += p.vy * dt * 0.06;
          if (p.x < -20) p.x = W + 20; if (p.x > W + 20) p.x = -20;
          if (p.y < -20) p.y = H + 20; if (p.y > H + 20) p.y = -20;
          var dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
          if (d2 > 0.1 && d2 < 16000) { var f = (16000 - d2) / 16000 * 0.018 * dt; p.x += dx * f; p.y += dy * f; }
        }
      }
      ctx.lineWidth = 1;
      for (var a = 0; a < pts.length; a++) {
        var pa = pts[a];
        for (var b = a + 1; b < pts.length; b++) {
          var pb = pts[b], ddx = pa.x - pb.x, ddy = pa.y - pb.y, dd = ddx * ddx + ddy * ddy;
          if (dd < link * link) {
            var al = (1 - Math.sqrt(dd) / link) * 0.16;
            ctx.strokeStyle = "rgba(" + pa.c + "," + al.toFixed(3) + ")";
            ctx.beginPath(); ctx.moveTo(pa.x, pa.y); ctx.lineTo(pb.x, pb.y); ctx.stroke();
          }
        }
      }
      for (var k = 0; k < pts.length; k++) {
        var q = pts[k];
        var pulse = reduced ? 1 : 0.72 + 0.28 * Math.sin((t || 0) * 0.0016 + q.ph);
        ctx.fillStyle = "rgba(" + q.c + "," + (0.34 * pulse).toFixed(3) + ")";
        ctx.beginPath(); ctx.arc(q.x, q.y, q.r * pulse, 0, 6.2832); ctx.fill();
      }
    }

    function tick(t) {
      raf = 0;
      if (!visible) return;
      var dt = last ? Math.min(48, t - last) : 16; last = t;
      draw(t, dt);
      if (!reduced) raf = requestAnimationFrame(tick);
    }
    function start() { if (!raf && visible && !reduced) raf = requestAnimationFrame(tick); }

    resize();
    window.addEventListener("resize", function () { resize(); draw(performance.now(), 0); if (!reduced) start(); });
    window.addEventListener("pointermove", function (e) { mouse.x = e.clientX; mouse.y = e.clientY; }, { passive: true });
    document.addEventListener("visibilitychange", function () {
      visible = !document.hidden;
      if (visible) { last = 0; draw(performance.now(), 0); start(); }
      else if (raf) { cancelAnimationFrame(raf); raf = 0; }
    });
    draw(performance.now(), 0);
    if (!reduced) start();
  }

  /* ---------- 2. Dashboard 3D agent map (real workspace data) ---------- */
  var orbState = null;
  var orbDataPromise = null;

  function loadOrbData() {
    if (orbDataPromise) return orbDataPromise;
    orbDataPromise = Promise.all([
      getJSON("/api/installations"),
      getJSON("/api/workflows/graph")
    ]).then(function (res) {
      var instRaw = res[0] && (res[0].installations || res[0].items || (Array.isArray(res[0]) ? res[0] : []));
      var wfRaw = res[1] && (res[1].workflows || res[1].graphs || res[1].items || (Array.isArray(res[1]) ? res[1] : []));
      var agents = (Array.isArray(instRaw) ? instRaw : []).slice(0, 8).map(function (x, i) {
        return {
          id: x.installation_id || x.agent_id || ("a" + i),
          agentId: x.agent_id || "",
          name: x.name || x.agent_id || "Agent",
          kind: "agent"
        };
      });
      var workflows = (Array.isArray(wfRaw) ? wfRaw : []).slice(0, 6).map(function (w, i) {
        return {
          id: w.workflow_id || ("w" + i),
          name: w.name || w.workflow_id || "Workflow",
          nodes: (w.graph && w.graph.nodes) || w.nodes || [],
          kind: "workflow"
        };
      });
      var links = [];
      var seen = {};
      workflows.forEach(function (w, wi) {
        w.nodes.forEach(function (n) {
          agents.forEach(function (a, ai) {
            if (n && (n.installation_id === a.id || (a.agentId && (n.agent_id === a.agentId || n.installation_id === a.agentId)))) {
              var key = ai + "-" + wi;
              if (!seen[key]) { seen[key] = 1; links.push([ai, wi]); }
            }
          });
        });
      });
      if (!links.length && agents.length && workflows.length) {
        agents.forEach(function (a, ai) { links.push([ai, 0]); });
      }
      return { agents: agents, workflows: workflows, links: links };
    });
    return orbDataPromise;
  }

  function initOrb() {
    var mount = document.getElementById("dash-orb");
    if (!mount || (orbState && orbState.mount === mount)) return;
    if (orbState && orbState.dispose) { try { orbState.dispose(); } catch (e) {} orbState = null; }
    if (!mount.clientWidth || !mount.clientHeight) return;
    mount.innerHTML = "";
    var gen = mount.__fxGen = (mount.__fxGen || 0) + 1;
    loadThree().then(function (THREE) {
      if (!mount.isConnected || mount.__fxGen !== gen) return;
      loadOrbData().then(function (data) {
        if (!mount.isConnected || mount.__fxGen !== gen) return;
        buildOrb(THREE, mount, data || { agents: [], workflows: [], links: [] });
      });
    }).catch(function () { /* 3D unavailable: keep the plain page */ });
  }

  function buildOrb(THREE, mount, data) {
    var W = mount.clientWidth || 300, H = mount.clientHeight || 300;
    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch (e) { mount.innerHTML = '<div class="dash2-orb-ring"></div>'; return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(W, H);
    mount.appendChild(renderer.domElement);

    var wrap = mount.parentNode;
    var tip = null;
    if (wrap && wrap.querySelector) {
      tip = wrap.querySelector(".fx-orb-tip");
      if (!tip) {
        tip = document.createElement("div");
        tip.className = "fx-orb-tip";
        wrap.appendChild(tip);
      }
    }

    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(38, W / H, 0.1, 100);
    camera.position.set(0, 0, 8.4);
    scene.add(new THREE.AmbientLight(0xffffff, 0.85));
    var key = new THREE.DirectionalLight(0xfff6e6, 1.15); key.position.set(4, 5, 6); scene.add(key);
    var rim = new THREE.PointLight(0x287d86, 1.4, 18); rim.position.set(-4, -2, 4); scene.add(rim);

    var root = new THREE.Group(); scene.add(root);

    var core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(1.05, 1),
      new THREE.MeshBasicMaterial({ color: 0x438b72, wireframe: true, transparent: true, opacity: 0.5 })
    );
    root.add(core);
    var coreInner = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.7, 0),
      new THREE.MeshStandardMaterial({ color: 0x2f6f58, emissive: 0x287d86, emissiveIntensity: 0.55, roughness: 0.35, metalness: 0.15, flatShading: true })
    );
    root.add(coreInner);

    // glow sprite for the core
    var glowCanvas = document.createElement("canvas"); glowCanvas.width = 128; glowCanvas.height = 128;
    var gcx = glowCanvas.getContext("2d");
    if (gcx) {
      var grd = gcx.createRadialGradient(64, 64, 0, 64, 64, 64);
      grd.addColorStop(0, "rgba(120,210,180,.85)"); grd.addColorStop(0.4, "rgba(67,139,114,.35)"); grd.addColorStop(1, "rgba(67,139,114,0)");
      gcx.fillStyle = grd; gcx.fillRect(0, 0, 128, 128);
      var gtex = new THREE.CanvasTexture(glowCanvas);
      var halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: gtex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
      halo.scale.set(4.2, 4.2, 1); root.add(halo);
    }

    var nodeColors = [0x438b72, 0x287d86, 0x527d9b, 0xd6a34d, 0xd78b55];
    var agents = data.agents || [];
    var workflows = data.workflows || [];
    var links = data.links || [];

    // workflow hubs: amber octahedra on an inner ring
    var hubs = [];
    workflows.forEach(function (w, i) {
      var ang = (i / Math.max(1, workflows.length)) * Math.PI * 2 - Math.PI / 2;
      var r = workflows.length > 3 ? 1.9 : 1.55;
      var col = 0xd6a34d;
      var mesh = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.2, 0),
        new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.5, roughness: 0.35, metalness: 0.2, flatShading: true })
      );
      mesh.position.set(Math.cos(ang) * r, Math.sin(ang * 2) * 0.45, Math.sin(ang) * r * 0.75);
      mesh.scale.setScalar(1.5);
      root.add(mesh);
      mesh.userData = { name: w.name, kind: "Workflow", hoverScale: 1 };
      hubs.push({ mesh: mesh, data: w, base: mesh.position.clone(), phase: i * 1.3 });
    });

    // agent nodes orbiting the core, connected to their workflow hubs
    var nodes = [];
    if (!agents.length) {
      // No workspace agents yet: show an idle constellation of the hub.
      for (var d = 0; d < 5; d++) {
        nodes.push({ mesh: null, data: { name: "Agent slot", kind: "No agent data" }, radius: 2.05 + (d % 3) * 0.28, tilt: (d * 0.72) % 1.35 - 0.5, speed: 0.24 + (d % 5) * 0.055, phase: (d / 5) * 6.2832, yBob: 0.35 + (d % 3) * 0.22, orbitOnly: true, color: nodeColors[d % nodeColors.length] });
      }
    }
    agents.forEach(function (a, i) {
      var col = nodeColors[i % nodeColors.length];
      var mesh = new THREE.Mesh(
        new THREE.SphereGeometry(0.15 + (i % 3) * 0.03, 18, 18),
        new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.45, roughness: 0.4 })
      );
      root.add(mesh);
      var hoverScale = 1;
      mesh.userData = { name: a.name, kind: "Agent", hoverScale: 1 };
      nodes.push({
        mesh: mesh, data: a, idx: i, color: col,
        radius: 2.15 + (i % 3) * 0.24,
        tilt: (i * 0.72) % 1.1 - 0.45,
        speed: 0.22 + (i % 5) * 0.05,
        phase: (i / Math.max(1, agents.length)) * 6.2832,
        yBob: 0.3 + (i % 3) * 0.2,
        hover: 0
      });
    });

    // links: agent -> workflow hub (or core when there is no workflow yet)
    var linkLines = [];
    function addLink(fromVec, toVec, color, width) {
      var geo = new THREE.BufferGeometry();
      var arr = new Float32Array(6);
      geo.setAttribute("position", new THREE.BufferAttribute(arr, 3));
      var mat = new THREE.LineBasicMaterial({ color: color, transparent: true, opacity: 0.24 });
      var line = new THREE.Line(geo, mat);
      root.add(line);
      return { line: line, geo: geo, from: fromVec, to: toVec, mat: mat };
    }
    links.forEach(function (pair) {
      var n = nodes[pair[0]], h = hubs[pair[1]];
      if (!n || !n.mesh || !h) return;
      var l = addLink(n.mesh.position, h.mesh.position, n.color, 1);
      l.agentIdx = nodes.indexOf(n);
      linkLines.push(l);
    });
    // faint core tether for every agent
    nodes.forEach(function (n) {
      if (!n.mesh) return;
      var l = addLink(n.mesh.position, new THREE.Vector3(0, 0, 0), 0x6fb39a, 1);
      l.core = true;
      l.agentIdx = nodes.indexOf(n);
      linkLines.push(l);
    });

    // two elliptical orbit rings
    var rings = [];
    [[2.55, 0.012, 0.55], [3.0, 0.008, -0.4]].forEach(function (cfg) {
      var ring = new THREE.Mesh(
        new THREE.TorusGeometry(cfg[0], cfg[1], 8, 128),
        new THREE.MeshBasicMaterial({ color: 0x7db8a2, transparent: true, opacity: 0.36 })
      );
      ring.rotation.x = Math.PI / 2 + cfg[2]; ring.rotation.y = cfg[2];
      root.add(ring); rings.push(ring);
    });

    // starfield
    var starGeo = new THREE.BufferGeometry();
    var starPos = new Float32Array(170 * 3);
    for (var s = 0; s < 170; s++) {
      var r2 = 4.2 + Math.random() * 3.4, th = Math.random() * 6.2832, ph2 = Math.acos(2 * Math.random() - 1);
      starPos[s * 3] = r2 * Math.sin(ph2) * Math.cos(th);
      starPos[s * 3 + 1] = r2 * Math.sin(ph2) * Math.sin(th) * 0.72;
      starPos[s * 3 + 2] = r2 * Math.cos(ph2);
    }
    starGeo.setAttribute("position", new THREE.BufferAttribute(starPos, 3));
    var stars = new THREE.Points(starGeo, new THREE.PointsMaterial({ color: 0x8fc4ae, size: 0.045, transparent: true, opacity: 0.65 }));
    root.add(stars);

    // hover tooltip + pick
    var raycaster = new THREE.Raycaster();
    var pointer = new THREE.Vector2(-9, -9);
    var inOrb = false;
    var hovered = null;

    function clearHover() {
      if (hovered) { hovered.userData.hoverScale = 1; hovered = null; }
      if (tip) tip.classList.remove("show");
      mount.style.cursor = "";
    }

    function onMove(e) {
      var r = mount.getBoundingClientRect();
      inOrb = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      if (inOrb) {
        pointer.x = ((e.clientX - r.left) / r.width) * 2 - 1;
        pointer.y = -((e.clientY - r.top) / r.height) * 2 + 1;
      } else {
        pointer.set(-9, -9);
        clearHover();
      }
      // gentle parallax from pointer position on the whole window
      var px = (e.clientX - (r.left + r.width / 2)) / Math.max(1, window.innerWidth / 2);
      var py = (e.clientY - (r.top + r.height / 2)) / Math.max(1, window.innerHeight / 2);
      target.y = Math.max(-0.6, Math.min(0.6, px * 0.45));
      target.x = Math.max(-0.4, Math.min(0.4, py * 0.35));
      // tooltip follows the pointer while an object is hovered
      if (tip && tip.classList.contains("show") && wrap) {
        var wr = wrap.getBoundingClientRect();
        tip.style.setProperty("--tx", Math.max(0, Math.min(wr.width - 120, e.clientX - wr.left + 10)) + "px");
        tip.style.setProperty("--ty", Math.max(0, Math.min(wr.height - 30, e.clientY - wr.top + 12)) + "px");
      }
    }

    var raf = 0, disposed = false, last = 0, t0 = performance.now();
    var target = { x: 0, y: 0 }, cur = { x: 0, y: 0 };
    var visible = true, orbPaused = false;

    function pick() {
      if (!inOrb || reduced) return;
      raycaster.setFromCamera(pointer, camera);
      var meshes = [];
      nodes.forEach(function (n) { if (n.mesh) meshes.push(n.mesh); });
      hubs.forEach(function (h) { meshes.push(h.mesh); });
      var hits = raycaster.intersectObjects(meshes, false);
      var obj = hits.length ? hits[0].object : null;
      if (obj !== hovered) {
        if (hovered) hovered.userData.hoverScale = 1;
        hovered = obj;
        if (obj) {
          obj.userData.hoverScale = 1;
          if (tip) {
            tip.textContent = obj.userData.name + " · " + obj.userData.kind;
            tip.classList.add("show");
          }
          mount.style.cursor = "pointer";
        } else if (tip) tip.classList.remove("show");
      }
      if (hovered) hovered.userData.hoverScale = Math.min(2, (hovered.userData.hoverScale || 1) + 0.12);
    }

    function onDown(e) {
      if (!hovered) return;
      var kind = hovered.userData.kind;
      var sel = kind === "Workflow" ? '.nav-item[data-page="workflows"]' : '.nav-item[data-page="my-agents"]';
      var b = document.querySelector(sel);
      if (b) b.click();
    }

    function update(t) {
      if (disposed) return;
      if (!mount.isConnected) { dispose(); return; }
      if (!visible) { raf = 0; return; }
      // The orb is hidden on small screens: stop drawing until it is visible again.
      if (!mount.clientWidth) { raf = 0; orbPaused = true; return; }
      var dt = Math.min(0.05, last ? (t - last) / 1000 : 0.016); last = t;
      var time = (t - t0) / 1000;
      cur.x += (target.x - cur.x) * 0.06; cur.y += (target.y - cur.y) * 0.06;
      root.rotation.x = cur.x; root.rotation.y = cur.y + time * 0.16;
      core.rotation.y += dt * 0.35; core.rotation.x += dt * 0.12;
      coreInner.rotation.y -= dt * 0.28; coreInner.scale.setScalar(1 + Math.sin(time * 1.8) * 0.045);
      rings[0].rotation.z += dt * 0.22; rings[1].rotation.z -= dt * 0.16;
      stars.rotation.y += dt * 0.03;

      hubs.forEach(function (h) {
        h.mesh.rotation.y += dt * 0.5;
        h.mesh.position.y = h.base.y + Math.sin(time * 0.9 + h.phase) * 0.08;
        var want = h.mesh === hovered ? 2.6 : 1.5 + Math.sin(time * 1.7 + h.phase) * 0.12;
        var curS = h.mesh.scale.x;
        h.mesh.scale.setScalar(curS + (want - curS) * 0.15);
      });

      nodes.forEach(function (o) {
        if (o.orbitOnly) return;
        var ang = o.phase + time * o.speed;
        var x = Math.cos(ang) * o.radius, z = Math.sin(ang) * o.radius;
        var y = Math.sin(ang * 2 + o.phase) * o.yBob + o.tilt * 1.15;
        // pull the hovered agent slightly toward the camera
        if (o.mesh === hovered) z += 0.35;
        o.mesh.position.set(x, y, z);
        var pulse = 1 + Math.sin(time * 2.6 + o.phase) * 0.2;
        var wantS = o.mesh === hovered ? 1.9 : pulse;
        var cs = o.mesh.scale.x;
        o.mesh.scale.setScalar(cs + (wantS - cs) * 0.18);
      });

      linkLines.forEach(function (l) {
        var a = l.from;
        var pos = l.geo.attributes.position;
        var toX = l.core ? 0 : l.to.x, toY = l.core ? 0 : l.to.y, toZ = l.core ? 0 : l.to.z;
        pos.setXYZ(0, a.x, a.y, a.z);
        pos.setXYZ(1, toX, toY, toZ);
        pos.needsUpdate = true;
        var hov = hovered && !l.core && nodes[l.agentIdx] && nodes[l.agentIdx].mesh === hovered;
        var baseOp = l.core ? 0.12 : 0.28;
        l.mat.opacity += ((hov ? 0.85 : baseOp) - l.mat.opacity) * 0.15;
        if (hov) l.mat.opacity = Math.max(l.mat.opacity, 0.4 + Math.sin(time * 5) * 0.25);
      });

      if (!reduced) pick();
      renderer.render(scene, camera);
      if (!reduced) raf = requestAnimationFrame(update);
    }

    function dispose() {
      if (disposed) return; disposed = true;
      if (raf) cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onDown);
      document.removeEventListener("visibilitychange", onVis);
      if (window.ResizeObserver) { try { ro.disconnect(); } catch (e) {} }
      try { renderer.dispose(); } catch (e) {}
      if (renderer.domElement && renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
      if (orbState && orbState.mount === mount) orbState = null;
    }

    function onVis() {
      visible = !document.hidden;
      if (visible && !reduced && !disposed && mount.clientWidth) { orbPaused = false; last = 0; if (!raf) raf = requestAnimationFrame(update); }
    }

    var ro = null;
    if (window.ResizeObserver) {
      ro = new ResizeObserver(function () {
        var w = mount.clientWidth, h = mount.clientHeight;
        if (!w || !h) { if (raf) { cancelAnimationFrame(raf); raf = 0; } orbPaused = true; return; }
        renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
        if (orbPaused && visible && !reduced && !disposed && !raf) { orbPaused = false; last = 0; raf = requestAnimationFrame(update); }
      });
      ro.observe(mount);
    }
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerdown", onDown, { passive: true });
    document.addEventListener("visibilitychange", onVis);
    orbState = { mount: mount, dispose: dispose };

    if (reduced) { renderer.render(scene, camera); }
    else raf = requestAnimationFrame(update);
  }

  /* ---------- 3. Page reveal, progress bar, count-up ---------- */
  var progressEl = null;
  function bar() {
    if (reduced) return;
    if (!progressEl) {
      progressEl = document.createElement("div");
      progressEl.id = "fx-progress";
      document.body.appendChild(progressEl);
    }
    progressEl.classList.remove("run");
    void progressEl.offsetWidth;
    progressEl.classList.add("run");
  }

  function countUp(el) {
    if (reduced || el.dataset.fxCounted) return;
    var raw = (el.textContent || "").trim();
    var m = raw.match(/^(\d{1,3}(?:,\d{3})*|\d+)(\.\d+)?(%?)$/);
    if (!m) return;
    el.dataset.fxCounted = "1";
    var decimals = (m[2] || "").length - (m[2] ? 1 : 0);
    var end = parseFloat(raw.replace(/[,%]/g, ""));
    if (!isFinite(end) || end <= 0) return;
    var suffix = m[3] || "";
    var dur = 750, start = performance.now();
    function step(now) {
      var p = Math.min(1, (now - start) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      var val = end * eased;
      var text = decimals ? val.toFixed(decimals) : String(Math.round(val));
      if (raw.indexOf(",") >= 0) { try { text = Number(text).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }); } catch (e) {} }
      el.textContent = text + suffix;
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = raw;
    }
    el.textContent = "0" + suffix;
    requestAnimationFrame(step);
  }
  function countNumbers(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll(".stat-cell strong,.panel.metric strong,.ma-stat b,.onto-quality strong").forEach(countUp);
  }

  var seen = new WeakSet();
  function revealChildren() {
    var pc = document.getElementById("page-content");
    if (!pc) return;
    var i = 0;
    Array.prototype.forEach.call(pc.children, function (el) {
      if (seen.has(el)) return;
      seen.add(el);
      el.classList.add("fx-enter");
      el.style.setProperty("--fx-i", String(Math.min(i++, 9)));
      countNumbers(el);
    });
    initOrb();
  }

  /* ---------- 4. Card tilt (pointer devices) ---------- */
  function initTilt() {
    if (reduced) return;
    var TILT = ".agent-card,.mkt-card,.mp2-card,.dash2-panel:not(.dash-live-panel),.panel.metric,.onto-quality,.dash-scen-card";
    function cardFor(t) { return t && t.closest ? t.closest(TILT) : null; }
    document.addEventListener("pointermove", function (e) {
      if (e.pointerType === "touch") return;
      var el = cardFor(e.target);
      if (!el || el.querySelector("canvas")) return;
      var r = el.getBoundingClientRect();
      if (!r.width || !r.height) return;
      var px = (e.clientX - r.left) / r.width - 0.5, py = (e.clientY - r.top) / r.height - 0.5;
      el.style.setProperty("--fx-ry", (px * 5.5).toFixed(2) + "deg");
      el.style.setProperty("--fx-rx", (-py * 5.5).toFixed(2) + "deg");
      el.classList.add("fx-tilt-on");
    }, { passive: true });
    document.addEventListener("pointerout", function (e) {
      var el = cardFor(e.target);
      if (el && !el.contains(e.relatedTarget)) {
        el.classList.remove("fx-tilt-on");
        el.style.removeProperty("--fx-rx");
        el.style.removeProperty("--fx-ry");
      }
    }, { passive: true });
  }

  /* ---------- 5. Button ripple ---------- */
  function initRipple() {
    if (reduced) return;
    var SEL = ".btn,.dash2-send,.dash2-quick-btn,.dash2-example,.icon-button,.tab,.dash-scen-card";
    document.addEventListener("pointerdown", function (e) {
      var el = e.target && e.target.closest ? e.target.closest(SEL) : null;
      if (!el || el.disabled) return;
      var r = el.getBoundingClientRect();
      var size = Math.max(r.width, r.height) * 1.1;
      var s = document.createElement("span");
      s.className = "fx-ripple";
      s.style.width = s.style.height = size + "px";
      s.style.left = (e.clientX - r.left - size / 2) + "px";
      s.style.top = (e.clientY - r.top - size / 2) + "px";
      el.appendChild(s);
      setTimeout(function () { if (s.parentNode) s.parentNode.removeChild(s); }, 650);
    }, { passive: true });
  }

  /* ---------- 6. Status pulses ---------- */
  function classifyStatus(el) {
    if (!el || el.nodeType !== 1) return;
    var t = (el.textContent || "").trim().toLowerCase();
    if (!t || t.length > 28) return;
    if (el.classList.contains("status")) {
      if (/completed|complete|success|active|online|published|connected|ok\b|done\b/.test(t) && !/not |incomplete/.test(t)) {
        el.classList.add("fx-done");
      } else if (/running|pending|queued|connecting|in_progress|in progress|starting/.test(t)) {
        el.classList.add("fx-run");
      } else if (/awaiting|approval|paused|partial/.test(t)) {
        el.classList.add("fx-wait");
      }
    }
  }
  function enhanceStatuses(root) {
    if (root.querySelectorAll) root.querySelectorAll(".status").forEach(classifyStatus);
  }

  /* ---------- 7. Agent cards: accent + animated live preview ---------- */
  function accentFor(text) {
    var k = String(text || "").toLowerCase();
    if (/research|knowledge|rag|search/.test(k)) return "#287d86";
    if (/data|sales|analytics|sql|csv|finance/.test(k)) return "#527d9b";
    if (/risk|margin|compliance|supply|audit/.test(k)) return "#d6a34d";
    if (/doc|summar|report|writer|content/.test(k)) return "#438b72";
    if (/code|dev|api|automation|support/.test(k)) return "#d78b55";
    return "#438b72";
  }
  function enhanceCards(root) {
    if (!root.querySelectorAll) return;
    root.querySelectorAll(".agent-card,.mkt-card,.mp2-card").forEach(function (card) {
      if (card.dataset.fxCard) return;
      card.dataset.fxCard = "1";
      card.style.setProperty("--fx-accent", accentFor(card.textContent));
      var prev = document.createElement("div");
      prev.className = "fx-card-preview";
      prev.setAttribute("aria-hidden", "true");
      prev.innerHTML = '<span class="fx-scan"></span><i></i><i></i><i></i><i></i><i></i>';
      var anchor = card.querySelector(".agent-foot,.mp2-actions,.mp2-deps");
      if (anchor && anchor.parentNode === card) card.insertBefore(prev, anchor);
      else card.appendChild(prev);
    });
  }

  /* ---------- 8. Animated empty states ---------- */
  function enhanceEmpty(root) {
    if (!root.querySelectorAll) return;
    root.querySelectorAll(".empty,.dash2-empty,.state").forEach(function (el) {
      if (el.dataset.fxEmpty || el.closest(".fx-tour")) return;
      if (el.querySelector(".fx-empty-art")) return;
      el.dataset.fxEmpty = "1";
      var art = document.createElement("span");
      art.className = "fx-empty-art";
      art.setAttribute("aria-hidden", "true");
      art.innerHTML = "<i></i><i></i><i></i>";
      el.insertBefore(art, el.firstChild);
    });
  }

  /* ---------- 9. Shimmer skeletons for real loading messages ---------- */
  var LOADING_RE = /^(Loading|Preparing|Checking|Fetching|Connecting|Inspecting)\b[^]{0,110}?(…|\.\.\.)$/;
  function enhanceLoading(root) {
    if (!root.querySelectorAll) return;
    // Clean up skeletons whose host now holds real content again.
    root.querySelectorAll(".fx-loading").forEach(function (el) {
      var kids = el.children;
      var onlySkel = kids.length > 0;
      for (var i = 0; i < kids.length; i++) if (!kids[i].classList.contains("fx-skel")) { onlySkel = false; break; }
      if (!onlySkel || !kids.length) {
        el.classList.remove("fx-loading");
        el.removeAttribute("aria-busy");
      }
    });
    root.querySelectorAll("p,div,span,strong").forEach(function (el) {
      if (el.dataset.fxSkel || el.closest(".btn,button,.toast,.fx-tour,.fx-pal-panel,#fx-palette")) return;
      if (el.children.length) return;
      var text = (el.textContent || "").trim();
      if (!text || text.length > 120 || !LOADING_RE.test(text)) return;
      el.dataset.fxSkel = "1";
      el.classList.add("fx-loading", "small-note");
      el.setAttribute("aria-busy", "true");
      el.setAttribute("aria-label", text);
      el.innerHTML = '<span class="fx-skel w1"></span><span class="fx-skel w2"></span><span class="fx-skel w3"></span>';
    });
  }

  /* ---------- 10. Moving flow dots on workflow and communication graphs ---------- */
  var SVG_NS = "http://www.w3.org/2000/svg";
  function enhanceGraphs(root) {
    if (reduced || !root.querySelectorAll) return;
    var paths = root.querySelectorAll("path.dag-edge, path.comm-edge, #studio-edges path, svg.wf-svg path");
    if (!paths.length) return;
    var added = 0;
    paths.forEach(function (p) {
      if (p.dataset.fxFlow) return;
      p.dataset.fxFlow = "1";
      var d = p.getAttribute("d") || "";
      if (!d || d.length > 8000 || added > 60) return;
      var parent = p.parentNode;
      if (!parent) return;
      var active = p.classList.contains("dag-edge--active") || p.classList.contains("comm-edge") || p.classList.contains("dag-edge--completed");
      p.classList.add("fx-edge-flow");
      if (p.classList.contains("dag-edge--active")) p.classList.add("fx-edge-fast");
      if (!active) return;
      var dot = document.createElementNS(SVG_NS, "circle");
      dot.setAttribute("r", p.classList.contains("comm-edge") ? "2.8" : "3");
      dot.setAttribute("class", "fx-edge-dot");
      var am = document.createElementNS(SVG_NS, "animateMotion");
      am.setAttribute("dur", (p.classList.contains("dag-edge--active") ? 1.5 : 2.6 + Math.random() * 1.2).toFixed(2) + "s");
      am.setAttribute("repeatCount", "indefinite");
      am.setAttribute("path", d);
      am.setAttribute("rotate", "auto");
      dot.appendChild(am);
      parent.appendChild(dot);
      added++;
    });
  }

  /* ---------- 11. Completion burst (confetti) ---------- */
  var celebrated = {};
  function celebrate() {
    if (reduced) return;
    var host = document.getElementById("fx-confetti");
    if (host) host.remove();
    host = document.createElement("div");
    host.id = "fx-confetti";
    host.setAttribute("aria-hidden", "true");
    var colors = ["#438b72", "#287d86", "#d6a34d", "#d78b55", "#527d9b", "#9db8a4"];
    for (var i = 0; i < 64; i++) {
      var s = document.createElement("i");
      s.className = "fx-conf";
      var ang = Math.random() * Math.PI * 2;
      var dist = 80 + Math.random() * 280;
      s.style.setProperty("--dx", (Math.cos(ang) * dist).toFixed(1) + "px");
      s.style.setProperty("--dy", (Math.sin(ang) * dist - 70).toFixed(1) + "px");
      s.style.setProperty("--rot", (Math.random() * 720 - 360).toFixed(0) + "deg");
      s.style.background = colors[i % colors.length];
      s.style.animationDelay = (Math.random() * 140).toFixed(0) + "ms";
      s.style.left = "50%";
      s.style.top = "34%";
      s.style.width = (5 + Math.random() * 5).toFixed(0) + "px";
      s.style.height = (8 + Math.random() * 7).toFixed(0) + "px";
      host.appendChild(s);
    }
    var badge = document.createElement("div");
    badge.className = "fx-check-burst";
    badge.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 12.5l5 5 10-11" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    host.appendChild(badge);
    document.body.appendChild(host);
    setTimeout(function () { if (host && host.parentNode) host.parentNode.removeChild(host); }, 2400);
  }
  function enhanceRun(root) {
    if (!root.querySelector) return;
    var host = root.querySelector("#wfrun-detail-host");
    if (host) {
      var status = host.querySelector(".panel-head .status");
      var idEl = host.querySelector(".kv-grid b");
      var id = idEl ? (idEl.textContent || "").trim() : "";
      if (!id) { var m = (host.textContent || "").match(/wrun_[a-z0-9]+/i); id = m ? m[0] : ""; }
      if (status && /completed/i.test(status.textContent || "") && id && !celebrated[id]) {
        celebrated[id] = 1;
        setTimeout(celebrate, 260);
      }
    }
    var ans = root.querySelector(".dash-answer");
    if (ans) {
      var st = ans.querySelector(".panel-head .status");
      var form = ans.querySelector("#dash-followup-form");
      var key = "task:" + ((form && form.dataset.prev) || (ans.querySelector(".small-note") || {}).textContent || "");
      if (st && /completed/i.test(st.textContent || "") && key !== "task:" && !celebrated[key]) {
        celebrated[key] = 1;
        setTimeout(celebrate, 260);
      }
    }
  }

  /* ---------- 12. Toasts: slide in, shrink progress, slide out ---------- */
  function initToasts() {
    var region = document.getElementById("toast-region");
    if (!region) return;
    function decorate(node) {
      if (!node || node.nodeType !== 1 || node.dataset.fxToast) return;
      node.dataset.fxToast = "1";
      if (!reduced) {
        node.classList.add("fx-toast");
        setTimeout(function () { node.classList.add("fx-leaving"); }, 2850);
      }
    }
    new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        Array.prototype.forEach.call(m.addedNodes, decorate);
      });
    }).observe(region, { childList: true });
  }

  /* ---------- 13. Page transition + orchestration ---------- */
  function enhanceAll(root) {
    if (!root) return;
    enhanceStatuses(root);
    enhanceCards(root);
    enhanceEmpty(root);
    enhanceLoading(root);
    enhanceGraphs(root);
    enhanceRun(root);
  }

  function afterPage(page) {
    var pc = document.getElementById("page-content");
    if (pc && !reduced) {
      try {
        pc.animate(
          [{ opacity: 0.35, transform: "translateY(10px) scale(.994)" }, { opacity: 1, transform: "none" }],
          { duration: 340, easing: "cubic-bezier(.2,.75,.3,1)" }
        );
      } catch (e) {}
    }
    revealChildren();
    if (pc) enhanceAll(pc);
    if (page !== "dashboard" && tourActive) closeTour(true);
    if (page === "dashboard") maybeTour();
    initOrb();
  }

  /* ---------- 14. Command palette ---------- */
  var palEl = null, palInput = null, palList = null, palItems = [], palIdx = 0, palLastFocus = null, palOpen = false;

  function paletteSources() {
    var pages = [];
    document.querySelectorAll(".nav-item[data-page]").forEach(function (b) {
      var label = (b.textContent || "").replace(/^[^\p{L}\p{N}]+/u, "").trim();
      if (!label) return;
      pages.push({ kind: "page", label: label, page: b.dataset.page, glyph: "→" });
    });
    pages.push({ kind: "action", label: "Replay the guided tour", act: "tour", glyph: "✦" });
    return pages;
  }

  function paletteRender(q) {
    var src = paletteSources();
    var query = String(q || "").trim();
    var low = query.toLowerCase();
    var items = [];
    if (query) {
      items.push({ kind: "search", label: 'Search the marketplace for "' + query + '"', glyph: "⌕" });
    }
    src.forEach(function (it) {
      if (!low || it.label.toLowerCase().indexOf(low) >= 0 || (it.page && it.page.indexOf(low) >= 0)) items.push(it);
    });
    items = items.slice(0, 14);
    palItems = items;
    palIdx = 0;
    palList.innerHTML = items.length ? items.map(function (it, i) {
      return '<button type="button" class="fx-pal-item' + (i === 0 ? " active" : "") + '" role="option" data-i="' + i + '"><span class="fx-pal-glyph">' + esc(it.glyph) + '</span><span>' + esc(it.label) + '</span></button>';
    }).join("") : '<p class="fx-pal-none">No match. Try "workflow", "market" or "audit".</p>';
  }

  function paletteMove(delta) {
    if (!palItems.length) return;
    palIdx = (palIdx + delta + palItems.length) % palItems.length;
    Array.prototype.forEach.call(palList.children, function (c, i) {
      if (c.classList) c.classList.toggle("active", i === palIdx);
    });
    var act = palList.children[palIdx];
    if (act && act.scrollIntoView) act.scrollIntoView({ block: "nearest" });
  }

  function paletteActivate(i) {
    var it = palItems[i];
    if (!it) return;
    var q = palInput ? palInput.value.trim() : "";
    closePalette();
    if (it.kind === "page") {
      var b = document.querySelector('.nav-item[data-page="' + (window.CSS && CSS.escape ? CSS.escape(it.page) : it.page) + '"]');
      if (b) b.click();
    } else if (it.kind === "action" && it.act === "tour") {
      setTimeout(function () { startTour(true); }, 250);
    } else if (it.kind === "search") {
      var m = document.querySelector('.nav-item[data-page="marketplace"]');
      if (m) m.click();
      setTimeout(function () {
        var f = document.getElementById("mkt-q");
        if (f) { f.value = q; f.dispatchEvent(new Event("input", { bubbles: true })); }
      }, 500);
    }
  }

  function openPalette() {
    if (!palEl) return;
    palLastFocus = document.activeElement;
    palEl.classList.add("open");
    palEl.removeAttribute("aria-hidden");
    palOpen = true;
    if (palInput) { palInput.value = ""; paletteRender(""); }
    setTimeout(function () { if (palInput) palInput.focus(); }, 30);
  }
  function closePalette() {
    if (!palEl || !palOpen) return;
    palEl.classList.remove("open");
    palEl.setAttribute("aria-hidden", "true");
    palOpen = false;
    if (palLastFocus && palLastFocus.blur && palLastFocus !== document.body) { try { palLastFocus.blur(); } catch (e) {} }
  }

  function initPalette() {
    if (palEl || document.getElementById("fx-palette")) return;
    palEl = document.createElement("div");
    palEl.id = "fx-palette";
    palEl.setAttribute("role", "dialog");
    palEl.setAttribute("aria-modal", "true");
    palEl.setAttribute("aria-label", "Command palette");
    palEl.setAttribute("aria-hidden", "true");
    palEl.innerHTML = '<div class="fx-pal-backdrop" data-fx-pal-close></div>' +
      '<div class="fx-pal-panel">' +
      '<div class="fx-pal-search"><svg class="ic" aria-hidden="true"><use href="#i-search"></use></svg>' +
      '<input id="fx-pal-input" type="search" autocomplete="off" placeholder="Jump to a page or search the marketplace…" aria-label="Command palette search">' +
      '<kbd>Esc</kbd></div>' +
      '<div class="fx-pal-list" id="fx-pal-list" role="listbox"></div>' +
      '<div class="fx-pal-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span><kbd>Esc</kbd> close</span></div>' +
      "</div>";
    document.body.appendChild(palEl);
    palInput = palEl.querySelector("#fx-pal-input");
    palList = palEl.querySelector("#fx-pal-list");

    palEl.addEventListener("click", function (e) {
      if (e.target.closest("[data-fx-pal-close]")) { closePalette(); return; }
      var item = e.target.closest(".fx-pal-item");
      if (item) paletteActivate(Number(item.dataset.i));
    });
    palEl.addEventListener("pointermove", function (e) {
      var item = e.target.closest(".fx-pal-item");
      if (!item) return;
      var i = Number(item.dataset.i);
      if (i !== palIdx) paletteMove(i - palIdx);
    }, { passive: true });
    palInput.addEventListener("input", function () { paletteRender(palInput.value); });
    palInput.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); paletteMove(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); paletteMove(-1); }
      else if (e.key === "Enter") { e.preventDefault(); paletteActivate(palIdx); }
      else if (e.key === "Escape") { e.preventDefault(); closePalette(); }
    });

    document.addEventListener("keydown", function (e) {
      if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        if (palOpen) closePalette(); else openPalette();
      } else if (e.key === "Escape" && palOpen) {
        closePalette();
      }
    }, true);

    // The existing top-bar search box opens the animated palette.
    document.addEventListener("click", function (e) {
      var box = e.target.closest && e.target.closest(".global-search");
      if (!box) return;
      e.preventDefault();
      var gi = box.querySelector("input");
      if (gi) gi.blur();
      openPalette();
    }, true);
    document.addEventListener("focusin", function (e) {
      if (e.target && e.target.id === "global-search") {
        e.target.blur();
        openPalette();
      }
    });
  }

  /* ---------- 15. Guided first-run tour ---------- */
  var tourEl = null, tourRing = null, tourCard = null, tourStep = 0, tourActive = false, tourSteps = [], tourTarget = null;
  var TOUR_KEY = "ab_fx_tour_v1";
  var TOUR_DATA = [
    { sel: "#task-form", title: "Describe an outcome", text: "Type a task here, for example “Research a technical topic”. AgentBazaar plans it, runs real agents and shows the answer." },
    { sel: ".dash2-quick", title: "Quick actions", text: "Create an agent, explore the marketplace, connect an API or build a workflow from here." },
    { sel: '.nav-item[data-page="marketplace"]', title: "Agent Marketplace", text: "Discover specialist agents, compare their trust evidence and install them in one click." },
    { sel: '.nav-item[data-page="workflows"]', title: "Workflow Studio", text: "Connect agents and tools into a graph, save it and watch each run replay in 3D." }
  ];

  function tourVisible(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < window.innerHeight;
  }

  function positionTour() {
    if (!tourActive || !tourTarget || !tourRing || !tourCard) return;
    var r = tourTarget.getBoundingClientRect();
    var pad = 7;
    tourRing.style.setProperty("--tx", (r.left - pad) + "px");
    tourRing.style.setProperty("--ty", (r.top - pad) + "px");
    tourRing.style.setProperty("--tw", (r.width + pad * 2) + "px");
    tourRing.style.setProperty("--th", (r.height + pad * 2) + "px");
    var cw = Math.min(340, window.innerWidth - 24);
    var ch = tourCard.offsetHeight || 150;
    var left = Math.min(window.innerWidth - cw - 12, Math.max(12, r.left + r.width / 2 - cw / 2));
    var top = r.bottom + 14;
    if (top + ch > window.innerHeight - 12) top = Math.max(12, r.top - ch - 14);
    tourCard.style.setProperty("--tx", left + "px");
    tourCard.style.setProperty("--ty", top + "px");
    tourCard.style.setProperty("--cw", cw + "px");
  }

  function showTourStep(i) {
    tourSteps = TOUR_DATA.filter(function (st) { return tourVisible(document.querySelector(st.sel)); });
    if (!tourSteps.length) { closeTour(true); return; }
    tourStep = Math.max(0, Math.min(tourSteps.length - 1, i));
    var st = tourSteps[tourStep];
    tourTarget = document.querySelector(st.sel);
    if (!tourTarget) { closeTour(true); return; }
    tourCard.querySelector(".fx-tour-count").textContent = "Step " + (tourStep + 1) + " of " + tourSteps.length;
    tourCard.querySelector("h4").textContent = st.title;
    tourCard.querySelector("p").textContent = st.text;
    tourCard.querySelector("[data-tour-next]").textContent = tourStep === tourSteps.length - 1 ? "Start exploring" : "Next";
    tourCard.classList.remove("fx-tour-pop");
    void tourCard.offsetWidth;
    tourCard.classList.add("fx-tour-pop");
    tourRing.classList.remove("fx-tour-pulse");
    void tourRing.offsetWidth;
    tourRing.classList.add("fx-tour-pulse");
    positionTour();
    var rr = tourTarget.getBoundingClientRect();
    if (rr.top < 0 || rr.bottom > window.innerHeight) tourTarget.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
  }

  function startTour(force) {
    if (reduced && !force) return;
    if (document.body.classList.contains("auth-locked")) return;
    if (tourActive) return;
    tourSteps = TOUR_DATA.filter(function (st) { return tourVisible(document.querySelector(st.sel)); });
    if (!tourSteps.length) return;
    tourActive = true;
    tourEl = document.createElement("div");
    tourEl.id = "fx-tour";
    tourEl.innerHTML = '<div class="fx-tour-ring"></div><div class="fx-tour-card" role="dialog" aria-label="Guided tour"><span class="fx-tour-count"></span><h4></h4><p></p><div class="fx-tour-btns"><button type="button" class="btn subtle" data-tour-skip>Skip</button><button type="button" class="btn primary" data-tour-next>Next</button></div></div>';
    document.body.appendChild(tourEl);
    tourRing = tourEl.querySelector(".fx-tour-ring");
    tourCard = tourEl.querySelector(".fx-tour-card");
    tourCard.addEventListener("click", function (e) {
      if (e.target.closest("[data-tour-skip]")) { closeTour(true); return; }
      if (e.target.closest("[data-tour-next]")) {
        if (tourStep >= tourSteps.length - 1) closeTour(true);
        else showTourStep(tourStep + 1);
      }
    });
    window.addEventListener("resize", positionTour);
    window.addEventListener("scroll", positionTour, true);
    showTourStep(0);
  }
  function closeTour(markDone) {
    if (!tourActive) return;
    tourActive = false;
    window.removeEventListener("resize", positionTour);
    window.removeEventListener("scroll", positionTour, true);
    if (tourEl && tourEl.parentNode) tourEl.parentNode.removeChild(tourEl);
    tourEl = tourRing = tourCard = tourTarget = null;
    if (markDone) { try { localStorage.setItem(TOUR_KEY, "1"); } catch (e) {} }
  }
  function maybeTour() {
    try { if (localStorage.getItem(TOUR_KEY) === "1") return; } catch (e) {}
    if (window.innerWidth < 900 || palOpen) return;
    setTimeout(function () {
      if (tourActive || palOpen || document.body.classList.contains("auth-locked")) return;
      var page = document.getElementById("page-content");
      if (!page || !document.querySelector("#task-form")) return;
      startTour(false);
    }, 900);
  }

  /* ---------- 16. Boot + observe page renders ---------- */
  var orbResizeTimer = 0;
  function onOrbResize() {
    clearTimeout(orbResizeTimer);
    orbResizeTimer = setTimeout(function () {
      var mount = document.getElementById("dash-orb");
      if (!mount || (orbState && orbState.mount === mount)) return;
      mount.innerHTML = "";
      initOrb();
    }, 180);
  }

  var enhanceTimer = 0;
  function scheduleEnhance() {
    clearTimeout(enhanceTimer);
    enhanceTimer = setTimeout(function () {
      var pc = document.getElementById("page-content");
      if (pc) enhanceAll(pc);
    }, 70);
  }

  function boot() {
    initBackground();
    window.addEventListener("resize", onOrbResize);
    initTilt();
    initRipple();
    initPalette();
    initToasts();
    var pc = document.getElementById("page-content");
    if (pc) {
      revealChildren();
      var pending = false;
      new MutationObserver(function (muts) {
        var topAdded = muts.some(function (m) { return m.target === pc && m.addedNodes.length; });
        if (topAdded && !pending) {
          pending = true;
          requestAnimationFrame(function () { pending = false; bar(); revealChildren(); });
        }
        scheduleEnhance();
      }).observe(pc, { childList: true, subtree: true });
    }
    bar();
  }

  // Public hooks used by app.js for page changes.
  window.ABFX = {
    afterPage: afterPage,
    celebrate: celebrate,
    openPalette: openPalette,
    startTour: startTour
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
