/* AgentBazaar visual FX runtime: ambient particle canvas, 3D dashboard orb,
   staggered reveals, count-up numbers, card tilt, button ripples, route bar.
   Presentation only — no data or backend logic runs here. */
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

  /* ---------- 2. Dashboard 3D orb: rotating agent constellation ---------- */
  var orbState = null;
  function initOrb() {
    var mount = document.getElementById("dash-orb");
    if (!mount || (orbState && orbState.mount === mount)) return;
    if (orbState && orbState.dispose) { try { orbState.dispose(); } catch (e) {} orbState = null; }
    // The orb is hidden on small screens: do not start WebGL until it is visible.
    if (!mount.clientWidth || !mount.clientHeight) return;
    mount.innerHTML = "";
    loadThree().then(function (THREE) {
      if (!mount.isConnected) return;
      var W = mount.clientWidth || 300, H = mount.clientHeight || 300;
      var renderer;
      try {
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      } catch (e) { mount.innerHTML = '<div class="dash2-orb-ring"></div>'; return; }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(W, H);
      mount.appendChild(renderer.domElement);

      var scene = new THREE.Scene();
      var camera = new THREE.PerspectiveCamera(38, W / H, 0.1, 100);
      camera.position.set(0, 0, 8);
      scene.add(new THREE.AmbientLight(0xffffff, 0.85));
      var key = new THREE.DirectionalLight(0xfff6e6, 1.15); key.position.set(4, 5, 6); scene.add(key);
      var rim = new THREE.PointLight(0x287d86, 1.4, 18); rim.position.set(-4, -2, 4); scene.add(rim);

      var root = new THREE.Group(); scene.add(root);

      var core = new THREE.Mesh(
        new THREE.IcosahedronGeometry(1.18, 1),
        new THREE.MeshBasicMaterial({ color: 0x438b72, wireframe: true, transparent: true, opacity: 0.55 })
      );
      root.add(core);
      var coreInner = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.82, 0),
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
        halo.scale.set(4.6, 4.6, 1); root.add(halo);
      }

      var nodeColors = [0x438b72, 0x287d86, 0x527d9b, 0xd6a34d, 0xd78b55];
      var nodes = [];
      var N = 9;
      for (var i = 0; i < N; i++) {
        var col = nodeColors[i % nodeColors.length];
        var mesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.12 + (i % 3) * 0.025, 16, 16),
          new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.45, roughness: 0.4 })
        );
        root.add(mesh);
        var geo = new THREE.BufferGeometry();
        geo.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0, 1, 0, 0], 3));
        var line = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: 0x6fb39a, transparent: true, opacity: 0.26 }));
        root.add(line);
        nodes.push({
          mesh: mesh, line: line,
          radius: 2.05 + (i % 4) * 0.28,
          tilt: (i * 0.72) % 1.35 - 0.5,
          speed: 0.24 + (i % 5) * 0.055,
          phase: (i / N) * 6.2832,
          yBob: 0.35 + (i % 3) * 0.22
        });
      }

      // two elliptical orbit rings
      var rings = [];
      [[2.5, 0.012, 0.55], [2.95, 0.008, -0.4]].forEach(function (cfg) {
        var ring = new THREE.Mesh(
          new THREE.TorusGeometry(cfg[0], cfg[1], 8, 128),
          new THREE.MeshBasicMaterial({ color: 0x7db8a2, transparent: true, opacity: 0.38 })
        );
        ring.rotation.x = Math.PI / 2 + cfg[2]; ring.rotation.y = cfg[2];
        root.add(ring); rings.push(ring);
      });

      // starfield
      var starGeo = new THREE.BufferGeometry();
      var starPos = new Float32Array(180 * 3);
      for (var s = 0; s < 180; s++) {
        var r2 = 4.2 + Math.random() * 3.4, th = Math.random() * 6.2832, ph2 = Math.acos(2 * Math.random() - 1);
        starPos[s * 3] = r2 * Math.sin(ph2) * Math.cos(th);
        starPos[s * 3 + 1] = r2 * Math.sin(ph2) * Math.sin(th) * 0.72;
        starPos[s * 3 + 2] = r2 * Math.cos(ph2);
      }
      starGeo.setAttribute("position", new THREE.BufferAttribute(starPos, 3));
      var stars = new THREE.Points(starGeo, new THREE.PointsMaterial({ color: 0x8fc4ae, size: 0.045, transparent: true, opacity: 0.65 }));
      root.add(stars);

      var raf = 0, disposed = false, last = 0, t0 = performance.now();
      var target = { x: 0, y: 0 }, cur = { x: 0, y: 0 };

      function onMove(e) {
        var r = mount.getBoundingClientRect();
        var px = (e.clientX - (r.left + r.width / 2)) / Math.max(1, window.innerWidth / 2);
        var py = (e.clientY - (r.top + r.height / 2)) / Math.max(1, window.innerHeight / 2);
        target.y = Math.max(-0.6, Math.min(0.6, px * 0.45));
        target.x = Math.max(-0.4, Math.min(0.4, py * 0.35));
      }

      function update(t) {
        if (disposed) return;
        if (!mount.isConnected) { dispose(); return; }
        var dt = Math.min(0.05, last ? (t - last) / 1000 : 0.016); last = t;
        var time = (t - t0) / 1000;
        cur.x += (target.x - cur.x) * 0.06; cur.y += (target.y - cur.y) * 0.06;
        root.rotation.x = cur.x; root.rotation.y = cur.y + time * 0.16;
        core.rotation.y += dt * 0.35; core.rotation.x += dt * 0.12;
        coreInner.rotation.y -= dt * 0.28; coreInner.scale.setScalar(1 + Math.sin(time * 1.8) * 0.045);
        rings[0].rotation.z += dt * 0.22; rings[1].rotation.z -= dt * 0.16;
        stars.rotation.y += dt * 0.03;
        for (var n = 0; n < nodes.length; n++) {
          var o = nodes[n], ang = o.phase + time * o.speed;
          var x = Math.cos(ang) * o.radius, z = Math.sin(ang) * o.radius;
          var y = Math.sin(ang * 2 + o.phase) * o.yBob + o.tilt * 1.15;
          o.mesh.position.set(x, y, z);
          var pulse = 1 + Math.sin(time * 2.6 + o.phase) * 0.24;
          o.mesh.scale.setScalar(pulse);
          var pos = o.line.geometry.attributes.position;
          pos.setXYZ(1, x, y, z); pos.needsUpdate = true;
        }
        renderer.render(scene, camera);
        raf = requestAnimationFrame(update);
      }

      function dispose() {
        if (disposed) return; disposed = true;
        if (raf) cancelAnimationFrame(raf);
        window.removeEventListener("pointermove", onMove);
        if (window.ResizeObserver) { try { ro.disconnect(); } catch (e) {} }
        try { renderer.dispose(); } catch (e) {}
        if (renderer.domElement && renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
        if (orbState && orbState.mount === mount) orbState = null;
      }

      var ro = null;
      if (window.ResizeObserver) {
        ro = new ResizeObserver(function () {
          var w = mount.clientWidth, h = mount.clientHeight;
          if (!w || !h) return;
          renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
        });
        ro.observe(mount);
      }
      window.addEventListener("pointermove", onMove, { passive: true });
      orbState = { mount: mount, dispose: dispose };

      if (reduced) { renderer.render(scene, camera); }
      else raf = requestAnimationFrame(update);
    }).catch(function () { /* 3D unavailable: keep the plain page */ });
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
    var TILT = ".agent-card,.mkt-card,.dash2-panel:not(.dash-live-panel),.panel.metric,.onto-quality";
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
    var SEL = ".btn,.dash2-send,.dash2-quick-btn,.dash2-example,.icon-button,.tab";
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

  /* ---------- 6. Boot + observe page renders ---------- */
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

  function boot() {
    initBackground();
    window.addEventListener("resize", onOrbResize);
    initTilt();
    initRipple();
    var pc = document.getElementById("page-content");
    if (pc) {
      revealChildren();
      var pending = false;
      new MutationObserver(function () {
        if (pending) return;
        pending = true;
        requestAnimationFrame(function () {
          pending = false;
          bar();
          revealChildren();
        });
      }).observe(pc, { childList: true });
    }
    bar();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
