/* AgentBazaar immersive 3D collaboration + DAG execution scenes.
 *
 * Driven ONLY by real persisted A2A messages / workflow step records:
 * characters speak, listen, work and react when the underlying event is
 * in the data. Nothing here fabricates agents, messages or activity.
 * Characters are original procedural articulated models (head, eyes with
 * blinking, brows, mouth, torso, jointed arms, legs) built with Three.js.
 */
(function () {
  "use strict";
  var threePromise = null;
  var cssLoaded = false;
  var reducedGlobal = null;

  function prefersReduced() {
    if (reducedGlobal !== null) return reducedGlobal;
    try { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }
    catch (e) { return false; }
  }
  function ensureThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (!threePromise) {
      threePromise = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = "/static/agentbazaar/vendor/three.min.js";
        s.onload = function () { resolve(window.THREE); };
        s.onerror = function () { reject(new Error("3D library failed to load")); };
        document.head.appendChild(s);
      });
    }
    return threePromise;
  }
  function ensureCss() {
    if (cssLoaded) return;
    cssLoaded = true;
    var l = document.createElement("link");
    l.rel = "stylesheet";
    l.href = "/static/agentbazaar/immersive3d.css";
    document.head.appendChild(l);
  }

  var SYSTEM_NAMES = { broker: 1, client: 1, interface: 1, system: 1, planner: 0 };
  var ROLE_HINTS = [
    [/research|arxiv|paper|scholar/i, "Research", 0x7fa68c, "cap"],
    [/data|analyst|sql|query/i, "Data", 0xb07d4f, "glasses"],
    [/document|doc|knowledge|rag/i, "Documents", 0x5b6b73, "bun"],
    [/api|github|integration|code|developer/i, "APIs & Code", 0x3e6b6b, "antenna"],
    [/coordinator|orchestrat|planner/i, "Coordinator", 0x2f5d46, "crown"],
    [/test|qa|verif|audit/i, "Quality", 0x8a7f5c, "headphones"],
    [/market|finance|price/i, "Markets", 0x6b7f59, "cap"],
    [/weather/i, "Weather", 0x7490a8, "bun"]
  ];
  // Named demonstration personas (dashboard demo scenario). Exact first-token
  // match wins over the keyword hints so each persona keeps a stable identity.
  var DEMO_PERSONAS = {
    Atlas: { label: "Coordinator", color: 0xc9a24b, accessory: "crown" },
    Nova: { label: "Research", color: 0x4fae9b, accessory: "antenna" },
    Orion: { label: "Data", color: 0xb07d4f, accessory: "glasses" },
    Sage: { label: "Documents", color: 0x6b7f8c, accessory: "bun" },
    Echo: { label: "APIs & Code", color: 0x3e6b6b, accessory: "headphones" },
    Vera: { label: "Quality", color: 0x8a7f5c, accessory: "cap" },
    Pixel: { label: "APIs & Code", color: 0xb0614f, accessory: "antenna" },
    Athena: { label: "Knowledge", color: 0x74906b, accessory: "bun" },
    Nexus: { label: "Coordinator", color: 0x2f5d46, accessory: "headphones" }
  };
  function roleFor(name) {
    var n = String(name || "agent");
    var persona = DEMO_PERSONAS[n.trim().split(/[\s—-]/)[0]];
    if (persona) return persona;
    for (var i = 0; i < ROLE_HINTS.length; i++) {
      if (ROLE_HINTS[i][0].test(n)) return { label: ROLE_HINTS[i][1], color: ROLE_HINTS[i][2], accessory: ROLE_HINTS[i][3] };
    }
    return { label: "Specialist", color: 0x647d68, accessory: "cap" };
  }
  function hash01(s) {
    var h = 2166136261;
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return ((h >>> 0) % 1000) / 1000;
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function angLerp(a, b, t) {
    var d = (b - a) % (Math.PI * 2);
    if (d > Math.PI) d -= Math.PI * 2;
    if (d < -Math.PI) d += Math.PI * 2;
    return a + d * t;
  }
  function mat(color, rough) {
    return new THREE.MeshStandardMaterial({ color: color, roughness: rough == null ? 0.72 : rough, metalness: 0.04 });
  }
  function textSprite(text, sub) {
    var c = document.createElement("canvas"); c.width = 320; c.height = sub ? 96 : 64;
    var g = c.getContext("2d");
    g.fillStyle = "rgba(18,32,24,0.72)";
    var w = c.width, h = c.height, r = 18;
    g.beginPath();
    g.moveTo(6 + r, 6); g.lineTo(w - 6 - r, 6); g.quadraticCurveTo(w - 6, 6, w - 6, 6 + r);
    g.lineTo(w - 6, h - 6 - r); g.quadraticCurveTo(w - 6, h - 6, w - 6 - r, h - 6);
    g.lineTo(6 + r, h - 6); g.quadraticCurveTo(6, h - 6, 6, h - 6 - r);
    g.lineTo(6, 6 + r); g.quadraticCurveTo(6, 6, 6 + r, 6); g.closePath(); g.fill();
    g.textAlign = "center";
    g.fillStyle = "#eef3e8";
    g.font = "600 " + (sub ? 30 : 32) + "px system-ui, sans-serif";
    g.fillText(text, w / 2, sub ? 40 : 44);
    if (sub) { g.fillStyle = "#a9c4ae"; g.font = "500 24px system-ui, sans-serif"; g.fillText(sub, w / 2, 76); }
    var tex = new THREE.CanvasTexture(c);
    var sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
    sp.scale.set(sub ? 1.55 : 1.3, sub ? 0.47 : 0.26, 1);
    sp.position.y = 2.62;
    return sp;
  }

  /* ---------------- shared textures / easing ---------------- */
  var _softCircle = null;
  function softCircle(THREE) {
    if (_softCircle) return _softCircle;
    var c = document.createElement("canvas"); c.width = c.height = 64;
    var g = c.getContext("2d");
    var grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    grd.addColorStop(0, "rgba(255,255,255,1)");
    grd.addColorStop(0.32, "rgba(255,255,255,0.72)");
    grd.addColorStop(0.68, "rgba(255,255,255,0.22)");
    grd.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
    _softCircle = new THREE.CanvasTexture(c);
    return _softCircle;
  }
  function skyTexture(THREE, variant) {
    var c = document.createElement("canvas"); c.width = 8; c.height = 256;
    var g = c.getContext("2d");
    var grd = g.createLinearGradient(0, 0, 0, 256);
    if (variant === "dash") {
      // Dashboard deck: cool indigo night gradient, deliberately different
      // from the collaboration page's forest clearing sky.
      grd.addColorStop(0.0, "#0d1220");
      grd.addColorStop(0.34, "#141d33");
      grd.addColorStop(0.62, "#1b2a44");
      grd.addColorStop(0.85, "#233a55");
      grd.addColorStop(1.0, "#2c4a63");
    } else {
      grd.addColorStop(0.0, "#14231d");
      grd.addColorStop(0.34, "#1e3329");
      grd.addColorStop(0.62, "#2b4739");
      grd.addColorStop(0.85, "#3a5d49");
      grd.addColorStop(1.0, "#4b7059");
    }
    g.fillStyle = grd; g.fillRect(0, 0, 8, 256);
    var t = new THREE.CanvasTexture(c);
    try { t.encoding = THREE.sRGBEncoding; } catch (e) {}
    return t;
  }
  function groundTexture(THREE) {
    var c = document.createElement("canvas"); c.width = c.height = 512;
    var g = c.getContext("2d");
    g.fillStyle = "#2e4a3a"; g.fillRect(0, 0, 512, 512);
    var grd = g.createRadialGradient(256, 256, 30, 256, 256, 256);
    grd.addColorStop(0, "rgba(128,176,146,0.38)");
    grd.addColorStop(0.5, "rgba(74,116,92,0.14)");
    grd.addColorStop(1, "rgba(12,26,18,0.6)");
    g.fillStyle = grd; g.fillRect(0, 0, 512, 512);
    g.strokeStyle = "rgba(168,206,176,0.09)"; g.lineWidth = 1;
    for (var r = 36; r <= 250; r += 38) { g.beginPath(); g.arc(256, 256, r, 0, Math.PI * 2); g.stroke(); }
    var t = new THREE.CanvasTexture(c);
    try { t.encoding = THREE.sRGBEncoding; } catch (e) {}
    return t;
  }
  function easeOutCubic(x) { return 1 - Math.pow(1 - x, 3); }
  function easeOutBack(x) {
    var c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  }
  function easeInOutSine(x) { return -(Math.cos(Math.PI * x) - 1) / 2; }

  /* ---------------- packet + burst helpers ---------------- */
  var _packetGeo = null;
  function packetGeo(THREE) {
    if (!_packetGeo) _packetGeo = new THREE.SphereGeometry(0.095, 14, 12);
    return _packetGeo;
  }
  // A travelling message packet: bright core, additive halo, soft trail.
  // The trail is fed by real path positions, so it never implies motion
  // that did not happen.
  function makePacket(THREE, stage, colorHex, reduced) {
    var color = colorHex == null ? 0xd9e6c3 : colorHex;
    var g = new THREE.Group();
    var core = new THREE.Mesh(packetGeo(THREE), new THREE.MeshStandardMaterial({
      color: 0xf4f9ef, emissive: color, emissiveIntensity: 1.7, roughness: 0.25
    }));
    core.castShadow = true;
    g.add(core);
    var halo = new THREE.Sprite(new THREE.SpriteMaterial({
      map: softCircle(THREE), color: color, transparent: true, opacity: 0.8,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    halo.scale.set(0.72, 0.72, 1);
    g.add(halo);
    stage.scene.add(g);

    var trail = [];
    if (!reduced) {
      for (var i = 0; i < 9; i++) {
        var s = new THREE.Sprite(new THREE.SpriteMaterial({
          map: softCircle(THREE), color: color, transparent: true, opacity: 0,
          blending: THREE.AdditiveBlending, depthWrite: false
        }));
        var sc = 0.46 * (1 - i / 9) + 0.1;
        s.scale.set(sc, sc, 1);
        stage.scene.add(s);
        trail.push(s);
      }
    }
    var hist = [];
    return {
      group: g, core: core, halo: halo, trail: trail,
      update: function (pos, t) {
        hist.push(pos.clone());
        if (hist.length > 48) hist.shift();
        g.position.copy(pos);
        var pulse = reduced ? 1 : 1 + Math.sin(t * 13) * 0.17;
        core.scale.setScalar(pulse);
        halo.scale.set(0.7 * pulse, 0.7 * pulse, 1);
        for (var i = 0; i < trail.length; i++) {
          var idx = hist.length - 1 - (i + 1) * 3;
          var s = trail[i];
          if (idx < 0) { s.material.opacity = 0; continue; }
          s.position.copy(hist[idx]);
          s.material.opacity = 0.5 * (1 - i / trail.length);
        }
      },
      dispose: function () {
        stage.scene.remove(g);
        for (var i = 0; i < trail.length; i++) stage.scene.remove(trail[i]);
      }
    };
  }
  // Brief expanding ring + flash where a packet lands (visual only; the
  // underlying arrival is the real event that triggers it).
  function makeBurst(THREE, stage, pos, colorHex) {
    var color = colorHex == null ? 0xd9e6c3 : colorHex;
    var ring = new THREE.Mesh(new THREE.RingGeometry(0.07, 0.11, 30),
      new THREE.MeshBasicMaterial({
        color: color, transparent: true, opacity: 0.9, side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending, depthWrite: false
      }));
    ring.position.copy(pos);
    stage.scene.add(ring);
    var flash = new THREE.Sprite(new THREE.SpriteMaterial({
      map: softCircle(THREE), color: color, transparent: true, opacity: 0.85,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    flash.position.copy(pos);
    flash.scale.set(0.4, 0.4, 1);
    stage.scene.add(flash);
    var age = 0;
    return {
      tick: function (dt, camera) {
        age += dt;
        var k = clamp(age / 0.55, 0, 1);
        var e = easeOutCubic(k);
        ring.scale.setScalar(1 + e * 4.5);
        if (camera) ring.lookAt(camera.position);
        ring.material.opacity = 0.9 * (1 - k);
        flash.scale.setScalar(0.4 + e * 1.0);
        flash.material.opacity = 0.85 * (1 - k) * (1 - k);
        return k < 1;
      },
      dispose: function () { stage.scene.remove(ring); stage.scene.remove(flash); }
    };
  }

  /* ---------------- character factory ---------------- */
  function makeCharacter(THREE, name, roleLabel, colorHex, accessory, seed) {
    var ph = hash01(name) * Math.PI * 2;
    var root = new THREE.Group();
    var body = new THREE.Group(); root.add(body);
    var skin = mat(new THREE.Color(colorHex).lerp(new THREE.Color(0xf2d5b8), 0.55).getHex(), 0.55);
    var cloth = mat(colorHex, 0.8);
    var clothDark = mat(new THREE.Color(colorHex).multiplyScalar(0.62).getHex(), 0.85);
    var dark = mat(0x2b2f2c, 0.6);

    // legs + feet on hip pivots so characters can walk
    var legs = {};
    [-0.11, 0.11].forEach(function (x, i) {
      var hip = new THREE.Group(); hip.position.set(x, 0.54, 0); body.add(hip);
      var leg = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.065, 0.5, 10), clothDark);
      leg.position.y = -0.26; leg.castShadow = true; hip.add(leg);
      var foot = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.05, 0.2), dark);
      foot.position.set(0, -0.525, 0.045); foot.castShadow = true; hip.add(foot);
      legs[i ? "R" : "L"] = hip;
    });
    // torso (tapered) + chest badge
    var torso = new THREE.Mesh(new THREE.CylinderGeometry(0.21, 0.27, 0.62, 14), cloth);
    torso.position.y = 0.83; torso.castShadow = true; body.add(torso);
    var badge = new THREE.Mesh(new THREE.SphereGeometry(0.045, 10, 10), mat(0xe8d9ae, 0.4));
    badge.position.set(0.1, 1.02, 0.21); body.add(badge);

    // arms: shoulder pivot -> upper arm -> elbow pivot -> forearm + hand
    function makeArm(side) {
      var shoulder = new THREE.Group();
      shoulder.position.set(0.27 * side, 1.08, 0);
      var upperGeo = new THREE.CylinderGeometry(0.05, 0.045, 0.34, 10);
      upperGeo.translate(0, -0.17, 0);
      var upper = new THREE.Mesh(upperGeo, cloth); upper.castShadow = true; shoulder.add(upper);
      var elbow = new THREE.Group(); elbow.position.y = -0.34; shoulder.add(elbow);
      var foreGeo = new THREE.CylinderGeometry(0.042, 0.038, 0.3, 10);
      foreGeo.translate(0, -0.15, 0);
      var fore = new THREE.Mesh(foreGeo, skin); fore.castShadow = true; elbow.add(fore);
      var hand = new THREE.Mesh(new THREE.SphereGeometry(0.055, 10, 10), skin);
      hand.position.y = -0.32; hand.castShadow = true; elbow.add(hand);
      shoulder.rotation.z = side * 0.12;
      body.add(shoulder);
      return { shoulder: shoulder, elbow: elbow, side: side };
    }
    var armL = makeArm(-1), armR = makeArm(1);

    // head group
    var headG = new THREE.Group(); headG.position.y = 1.32; body.add(headG);
    var neck = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.12, 10), skin);
    neck.position.y = -0.14; headG.add(neck);
    var head = new THREE.Mesh(new THREE.SphereGeometry(0.24, 24, 18), skin);
    head.scale.set(1, 1.06, 0.94); head.castShadow = true; headG.add(head);
    // ears
    [-0.235, 0.235].forEach(function (x) {
      var ear = new THREE.Mesh(new THREE.SphereGeometry(0.05, 8, 8), skin);
      ear.position.set(x, 0, 0); headG.add(ear);
    });
    // eyes (white + pupil) in pivot groups for blink scaling
    function makeEye(x) {
      var g = new THREE.Group(); g.position.set(x, 0.03, 0.2);
      var white = new THREE.Mesh(new THREE.SphereGeometry(0.052, 12, 10), mat(0xffffff, 0.25));
      white.scale.set(1, 1.15, 0.55); g.add(white);
      var pupil = new THREE.Mesh(new THREE.SphereGeometry(0.026, 10, 10), mat(0x22261f, 0.3));
      pupil.position.set(0, 0, 0.032); g.add(pupil);
      headG.add(g);
      return { g: g, pupil: pupil };
    }
    var eyeL = makeEye(-0.09), eyeR = makeEye(0.09);
    // brows
    function makeBrow(x) {
      var b = new THREE.Mesh(new THREE.BoxGeometry(0.09, 0.018, 0.02), dark);
      b.position.set(x, 0.115, 0.215); headG.add(b); return b;
    }
    var browL = makeBrow(-0.09), browR = makeBrow(0.09);
    // nose hint
    var nose = new THREE.Mesh(new THREE.SphereGeometry(0.028, 8, 8), skin);
    nose.position.set(0, -0.02, 0.235); headG.add(nose);
    // mouth: smile torus arc + open ellipse
    var mouth = new THREE.Mesh(new THREE.TorusGeometry(0.055, 0.014, 8, 20, Math.PI), mat(0x6b4a3a, 0.5));
    mouth.position.set(0, -0.085, 0.205); mouth.rotation.z = Math.PI; headG.add(mouth);
    var mouthOpen = new THREE.Mesh(new THREE.SphereGeometry(0.045, 12, 10), mat(0x5d3a30, 0.5));
    mouthOpen.position.set(0, -0.11, 0.2); mouthOpen.scale.set(1.1, 0.4, 0.4); mouthOpen.visible = false; headG.add(mouthOpen);
    // cheek blush
    [-0.14, 0.14].forEach(function (x) {
      var ch = new THREE.Mesh(new THREE.SphereGeometry(0.035, 8, 8), mat(0xe8a58c, 0.7));
      ch.scale.set(1, 0.7, 0.4); ch.position.set(x, -0.055, 0.17); headG.add(ch);
    });
    // accessories
    var hairMat = mat(0x4a3b2c, 0.85);
    if (accessory === "cap") {
      var cap = new THREE.Mesh(new THREE.SphereGeometry(0.25, 18, 10, 0, Math.PI * 2, 0, Math.PI * 0.45), clothDark);
      cap.position.y = 0.045; cap.castShadow = true; headG.add(cap);
      var brim = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.19, 0.025, 16, 1, false, -0.6, 1.2), clothDark);
      brim.position.set(0, 0.09, 0.14); brim.rotation.x = 0.12; headG.add(brim);
    } else if (accessory === "bun") {
      var top = new THREE.Mesh(new THREE.SphereGeometry(0.245, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.5), hairMat);
      top.position.y = 0.03; headG.add(top);
      var bun = new THREE.Mesh(new THREE.SphereGeometry(0.09, 10, 10), hairMat);
      bun.position.set(0, 0.24, -0.05); headG.add(bun);
    } else if (accessory === "glasses") {
      var top2 = new THREE.Mesh(new THREE.SphereGeometry(0.245, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.42), hairMat);
      top2.position.y = 0.05; headG.add(top2);
      [-0.09, 0.09].forEach(function (x) {
        var ring = new THREE.Mesh(new THREE.TorusGeometry(0.062, 0.008, 8, 20), dark);
        ring.position.set(x, 0.03, 0.225); headG.add(ring);
      });
      var bridge = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.012, 0.012), dark);
      bridge.position.set(0, 0.045, 0.225); headG.add(bridge);
    } else if (accessory === "antenna") {
      var stem = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.16, 8), dark);
      stem.position.set(0.08, 0.3, 0); stem.rotation.z = -0.25; headG.add(stem);
      var tip = new THREE.Mesh(new THREE.SphereGeometry(0.035, 10, 10), mat(0xd9e6c3, 0.35));
      tip.position.set(0.12, 0.39, 0); headG.add(tip);
    } else if (accessory === "headphones") {
      var band = new THREE.Mesh(new THREE.TorusGeometry(0.26, 0.028, 8, 24, Math.PI), clothDark);
      band.position.y = 0.02; headG.add(band);
      [-0.26, 0.26].forEach(function (x) {
        var cup = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.05, 12), clothDark);
        cup.rotation.z = Math.PI / 2; cup.position.set(x, 0, 0); headG.add(cup);
      });
    } else if (accessory === "crown") {
      var halo = new THREE.Mesh(new THREE.TorusGeometry(0.27, 0.02, 8, 28), mat(0xd9c98a, 0.35));
      halo.rotation.x = Math.PI / 2 - 0.18; halo.position.y = 0.2; headG.add(halo);
    }

    // status ring on the floor
    var ringMesh = new THREE.Mesh(
      new THREE.RingGeometry(0.42, 0.5, 40),
      new THREE.MeshBasicMaterial({ color: 0x8fae97, transparent: true, opacity: 0.55, side: THREE.DoubleSide })
    );
    ringMesh.rotation.x = -Math.PI / 2; ringMesh.position.y = 0.012;
    root.add(ringMesh);

    // workstation desk to the side
    var desk = new THREE.Group();
    var topDesk = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.05, 0.34), mat(0x6d5843, 0.8));
    topDesk.position.y = 0.52; topDesk.castShadow = true; desk.add(topDesk);
    [[-0.27, -0.13], [0.27, -0.13], [-0.27, 0.13], [0.27, 0.13]].forEach(function (p) {
      var leg = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.52, 0.045), mat(0x54432f, 0.85));
      leg.position.set(p[0], 0.26, p[1]); desk.add(leg);
    });
    var screen = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.26, 0.03),
      new THREE.MeshStandardMaterial({ color: 0x39503f, emissive: 0x51765c, emissiveIntensity: 0.55, roughness: 0.4 }));
    screen.position.set(0, 0.78, -0.1); screen.rotation.x = -0.12; desk.add(screen);
    desk.position.set(0.62, 0, 0.28); desk.rotation.y = -0.5;
    root.add(desk);

    root.add(textSprite(name, roleLabel));
    root.traverse(function (o) { if (o.isMesh) o.castShadow = o.castShadow || false; });

    return {
      name: name, role: roleLabel, root: root, body: body, headG: headG,
      eyeL: eyeL, eyeR: eyeR, browL: browL, browR: browR, mouth: mouth, mouthOpen: mouthOpen,
      armL: armL, armR: armR, legL: legs.L, legR: legs.R, ring: ringMesh, desk: desk,
      state: "idle", prevState: "", targetYaw: 0, yaw: 0, focusPos: null,
      walkTarget: null, walking: false, walkSpeed: 1.9, _returnHome: false,
      phase: ph, nextBlink: 1 + hash01(name + "b") * 3, blinkT: 0,
      stateT: 0, celebrateT: 0, bubbleEl: null, basePos: new THREE.Vector3(), stepT: 0,
      energy: 0.82 + hash01(name + "energy") * 0.45, sacT: 0, sacYaw: 0, sacPitch: 0
    };
  }

  function setCharacterState(c, next, transitions, reduced) {
    if (c.state === next) return;
    var prev = c.state;
    c.state = next; c.stateT = 0;
    if (next === "completed") c.celebrateT = 1;
    transitions.push({ agent: c.name, from: prev, to: next });
    if (transitions.length > 400) transitions.shift();
    var ringCol = { idle: 0x8fae97, listening: 0xa9c4ae, speaking: 0xd9c98a, working: 0x9db8a4, thinking: 0xb7c9bb, completed: 0x7fae7a, failed: 0xc07a6a }[next] || 0x8fae97;
    c.ring.material.color.setHex(ringCol);
    c.ring.material.opacity = next === "working" || next === "speaking" ? 0.95 : 0.55;
    if (next === "failed") { c.mouth.rotation.z = 0; }
    else { c.mouth.rotation.z = Math.PI; }
  }

  function poseCharacter(c, t, reduced, dt) {
    c.stateT += dt;
    var ph = c.phase;
    // walking: move toward walkTarget, swing legs and arms in step
    var walking = false;
    if (c.walkTarget) {
      var wdx = c.walkTarget.x - c.root.position.x, wdz = c.walkTarget.z - c.root.position.z;
      var wdist = Math.sqrt(wdx * wdx + wdz * wdz);
      if (reduced) { c.root.position.x = c.walkTarget.x; c.root.position.z = c.walkTarget.z; c.walkTarget = null; }
      else if (wdist > 0.06) {
        walking = true;
        var wstep = Math.min(wdist, (c.walkSpeed || 1.9) * dt);
        c.root.position.x += wdx / wdist * wstep;
        c.root.position.z += wdz / wdist * wstep;
        c.targetYaw = Math.atan2(wdx, wdz);
      } else { c.root.position.x = c.walkTarget.x; c.root.position.z = c.walkTarget.z; c.walkTarget = null; }
    }
    c.walking = walking;
    var st = c.state;
    var energy = c.energy || 1;
    var stE = reduced ? 0 : 1;   // state-motion scale
    var ambE = reduced ? 0 : 1;  // ambient-motion scale

    /* --- breathing + idle weight shift (never fully still) --- */
    var breath = Math.sin(t * 1.35 + ph) * 0.5 + Math.sin(t * 0.63 + ph * 1.7) * 0.5;
    var br = ambE * breath * 0.02 * energy;
    c.body.scale.set(1 + ambE * breath * 0.006, 1 + br, 1);
    var bobY = ambE * breath * 0.014 * energy;
    var swayX = ambE * (Math.sin(t * 0.47 + ph) * 0.016 + Math.sin(t * 0.31 + ph * 2.1) * 0.01) * energy;
    var hipRoll = ambE * Math.sin(t * 0.47 + ph) * 0.026 * energy;

    // celebrate bounce decays
    var cel = 0;
    if (c.celebrateT > 0) {
      c.celebrateT = Math.max(0, c.celebrateT - dt * 0.55);
      var celK = 1 - c.celebrateT;
      cel = (Math.abs(Math.sin(celK * 11)) * 0.1 + Math.sin(celK * Math.PI) * 0.16) * c.celebrateT;
      if (!reduced) bobY += cel;
    }
    if (walking && !reduced) bobY += Math.abs(Math.sin(t * 9.5 + ph)) * 0.03;
    c.body.position.y = bobY;
    c.body.position.x = swayX;
    c.body.rotation.z = hipRoll;
    // leg stride
    var stride = walking && !reduced ? Math.sin(t * 9.5 + ph) * 0.62 : 0;
    c.legL.rotation.x = lerp(c.legL.rotation.x, stride, clamp(dt * 12, 0, 1));
    c.legR.rotation.x = lerp(c.legR.rotation.x, -stride, clamp(dt * 12, 0, 1));

    /* --- blink + occasional double blink (desynced per character) --- */
    c.nextBlink -= dt;
    var eyeScale = 1;
    if (!reduced) {
      if (c.nextBlink <= 0) {
        c.blinkT = 0.15;
        // ~28% of blinks come in pairs — reads far more alive than a metronome
        c.nextBlink = 1.5 + hash01(c.name + Math.floor(t)) * 3.6;
        if (hash01(c.name + "d" + Math.floor(t)) < 0.28) c.blinkT = 0.3;
      }
      if (c.blinkT > 0) { c.blinkT -= dt; eyeScale = c.blinkT < 0.075 ? 0.35 : 0.1; }
    }
    c.eyeL.g.scale.y = eyeScale; c.eyeR.g.scale.y = eyeScale;

    /* --- eye saccades: pupils jump between fixations, not smooth drift --- */
    if (!reduced) {
      if (t > (c.sacT || 0)) {
        c.sacT = t + 0.7 + hash01(c.name + "s" + Math.floor(t * 2)) * 2.1;
        c.sacYaw = (hash01(c.name + "sy" + Math.floor(t * 2)) - 0.5) * 0.028;
        c.sacPitch = (hash01(c.name + "sp" + Math.floor(t * 2)) - 0.5) * 0.016;
      }
    } else { c.sacYaw = 0; c.sacPitch = 0; }

    var targetYaw = c.targetYaw;
    var headPitch = 0, headRoll = 0, lookYaw = 0, lookPitch = 0;
    var shLx = 0, shLz = -0.12, elLx = -0.15, shRx = 0, shRz = 0.12, elRx = -0.15;
    var torsoPitch = 0, torsoTwist = 0;

    if (st === "idle") {
      if (!reduced) {
        // slow scanning gaze + periodic "notices something" look-up
        lookYaw = Math.sin(t * 0.24 + ph * 2) * 0.42 + Math.sin(t * 0.11 + ph) * 0.16;
        lookPitch = Math.sin(t * 0.31 + ph) * 0.08;
        var perk = Math.max(0, Math.sin(t * 0.21 + ph * 3) - 0.86) * 6; // brief alertness
        lookPitch += perk * 0.12; lookYaw += perk * 0.2 * (ph > Math.PI ? 1 : -1);
        // arms swing gently, weight shifts side to side
        shLx = Math.sin(t * 0.9 + ph) * 0.09; shRx = Math.sin(t * 0.9 + ph + 1.3) * 0.09;
        shLz = -0.12 + Math.sin(t * 0.6 + ph) * 0.05;
        shRz = 0.12 + Math.sin(t * 0.6 + ph + 2.2) * 0.05;
        elLx = -0.2 + Math.sin(t * 0.7 + ph) * 0.07;
        elRx = -0.2 + Math.sin(t * 0.7 + ph + 1) * 0.07;
        headRoll = Math.sin(t * 0.33 + ph) * 0.05;
        torsoTwist = Math.sin(t * 0.47 + ph) * 0.04;
      }
      c.browL.position.y = 0.115; c.browR.position.y = 0.115;
      c.browL.rotation.z = 0; c.browR.rotation.z = 0;
      c.mouthOpen.visible = false; c.mouth.visible = true;
    } else if (st === "listening") {
      lookYaw = 0;
      // head tilt toward the speaker + occasional agreeing nod
      headPitch = -0.06 + stE * Math.sin(t * 1.8 + ph) * 0.05;
      headRoll = -0.07 + stE * Math.sin(t * 0.9 + ph) * 0.03;
      var nod = stE * Math.max(0, Math.sin(t * 0.75 + ph * 1.4) - 0.72) * 1.6;
      headPitch += nod * 0.1;
      shLx = 0.06; shRx = 0.06; elLx = -0.32; elRx = -0.32;
      shLz = -0.16; shRz = 0.16;
      torsoPitch = -0.03 - nod * 0.02; // leans in slightly
      c.browL.position.y = 0.126; c.browR.position.y = 0.126;
      c.browL.rotation.z = 0.05; c.browR.rotation.z = -0.05;
      c.mouthOpen.visible = false; c.mouth.visible = true;
      c.eyeL.pupil.position.y = 0.004; c.eyeR.pupil.position.y = 0.004;
    } else if (st === "speaking") {
      // emphatic head motion on a speech rhythm, plus deliberate gestures
      var beat = stE * Math.sin(t * 3.1 + ph);
      headPitch = beat * 0.075;
      headRoll = stE * Math.sin(t * 1.5 + ph) * 0.05;
      var talk = reduced ? 0.5 : Math.abs(Math.sin(t * 11 + ph));
      var emph = stE * Math.max(0, Math.sin(t * 2.1 + ph * 0.7)); // gesture emphasis envelope
      c.mouthOpen.visible = true; c.mouth.visible = false;
      c.mouthOpen.scale.set(1.1, 0.25 + talk * 0.78, 0.4);
      shRx = -0.5 - emph * 0.55 + stE * Math.sin(t * 2.3 + ph) * 0.3;
      elRx = -0.75 - emph * 0.4 + stE * Math.sin(t * 2.9 + ph) * 0.3;
      shLx = -0.25 + stE * Math.sin(t * 1.9 + ph + 2) * 0.2;
      elLx = -0.5 - emph * 0.25;
      shLz = -0.14 - emph * 0.14;
      shRz = 0.14 + emph * 0.2;
      torsoTwist = emph * 0.08;
      // lean slightly toward the listener while the message is delivered
      torsoPitch = 0.05;
      c.browL.position.y = 0.12 + emph * 0.018;
      c.browR.position.y = 0.12 + emph * 0.018;
      c.browL.rotation.z = emph * 0.06; c.browR.rotation.z = -emph * 0.06;
      c.eyeL.pupil.position.y = 0.008; c.eyeR.pupil.position.y = 0.008;
    } else if (st === "working") {
      // rapid typing with rhythm changes + periodic reach to the screen
      torsoPitch = 0.16;
      var typeRate = 9 + Math.sin(t * 0.5 + ph) * 3.5;
      headPitch = 0.3 + stE * Math.sin(t * 0.8 + ph) * 0.09;
      var reach = stE * Math.max(0, Math.sin(t * 0.42 + ph * 2) - 0.9) * 5; // occasional reach
      shLx = -0.85 + stE * Math.sin(t * typeRate + ph) * 0.15;
      shRx = -0.85 + stE * Math.sin(t * typeRate + ph + 1.9) * 0.15 - reach * 0.5;
      elLx = -0.55 - reach * 0.3; elRx = -0.55 - reach * 0.2;
      shLz = -0.12; shRz = 0.12 + reach * 0.25;
      headRoll = stE * Math.sin(t * 0.6 + ph) * 0.04;
      torsoTwist = reach * 0.1;
      c.mouthOpen.visible = false; c.mouth.visible = true;
      c.eyeL.pupil.position.y = -0.012; c.eyeR.pupil.position.y = -0.012;
      c.browL.position.y = 0.118; c.browR.position.y = 0.118;
      c.browL.rotation.z = 0; c.browR.rotation.z = 0;
    } else if (st === "thinking") {
      // hand to chin, gaze drifting up/side while reasoning
      headPitch = -0.14 + stE * Math.sin(t * 0.9 + ph) * 0.06;
      lookYaw = stE * (Math.sin(t * 0.4 + ph) * 0.26 + Math.sin(t * 0.17 + ph) * 0.12);
      lookPitch = -0.05 + stE * Math.sin(t * 0.3 + ph) * 0.05;
      shRx = -0.45; elRx = -2.05;
      shLx = 0.1; elLx = -0.25;
      shLz = -0.1; shRz = 0.2;
      headRoll = stE * Math.sin(t * 0.5 + ph) * 0.06;
      torsoTwist = -0.05;
      c.browL.position.y = 0.126; c.browR.position.y = 0.126;
      c.browL.rotation.z = 0.04; c.browR.rotation.z = -0.04;
      c.eyeL.pupil.position.y = 0.016; c.eyeR.pupil.position.y = 0.016;
      c.mouthOpen.visible = false; c.mouth.visible = true;
    } else if (st === "completed") {
      c.mouthOpen.visible = false; c.mouth.visible = true;
      c.browL.position.y = 0.138; c.browR.position.y = 0.138;
      c.browL.rotation.z = 0; c.browR.rotation.z = 0;
      var celA = 0.55 + c.celebrateT * 0.65;
      shLz = -celA; shRz = celA;
      shLx = -0.2 - c.celebrateT * 0.3; shRx = -0.2 - c.celebrateT * 0.3;
      elLx = -0.35; elRx = -0.35;
      headPitch = -0.08 - c.celebrateT * 0.14;
      headRoll = stE * Math.sin(t * 1.6 + ph) * 0.05;
      torsoPitch = -0.04;
      c.eyeL.pupil.position.y = 0.004; c.eyeR.pupil.position.y = 0.004;
    } else if (st === "failed") {
      // slump + a small disappointed head shake
      headPitch = 0.28;
      headRoll = stE * Math.sin(t * 2.2 + ph) * 0.05;
      torsoPitch = 0.08;
      shLx = 0.18; shRx = 0.18; elLx = -0.08; elRx = -0.08;
      shLz = -0.04; shRz = 0.04;
      c.browL.position.y = 0.1; c.browR.position.y = 0.1;
      c.browL.rotation.z = -0.45; c.browR.rotation.z = 0.45;
      c.mouthOpen.visible = false; c.mouth.visible = true;
      c.eyeL.pupil.position.y = -0.014; c.eyeR.pupil.position.y = -0.014;
    }
    if (walking && st !== "speaking") {
      // arm swing while walking (speakers keep their talking gesture)
      var swing = reduced ? 0 : Math.sin(t * 9.5 + ph) * 0.42;
      shLx = -swing; shRx = swing; elLx = -0.28; elRx = -0.28; shLz = -0.1; shRz = 0.1;
    }
    if (st === "idle") { c.eyeL.pupil.position.y = lookPitch * 0.05; c.eyeR.pupil.position.y = lookPitch * 0.05; }

    /* --- apply with saccades layered on the gaze --- */
    var sy = c.sacYaw || 0, sp2 = c.sacPitch || 0;
    var headYawTarget = lookYaw + (st === "idle" || st === "thinking" ? sy * 3.2 : 0);
    c.yaw = angLerp(c.yaw, targetYaw, clamp(dt * 3.2, 0, 1));
    c.root.rotation.y = c.yaw;
    c.headG.rotation.y = lerp(c.headG.rotation.y, headYawTarget, clamp(dt * (reduced ? 5 : 7), 0, 1));
    c.headG.rotation.x = lerp(c.headG.rotation.x, headPitch, clamp(dt * (reduced ? 5 : 7), 0, 1));
    c.headG.rotation.z = lerp(c.headG.rotation.z, headRoll, clamp(dt * 6, 0, 1));
    c.body.rotation.x = lerp(c.body.rotation.x, torsoPitch, clamp(dt * 4, 0, 1));
    c.body.rotation.y = lerp(c.body.rotation.y, torsoTwist, clamp(dt * 4.5, 0, 1));
    c.armL.shoulder.rotation.x = lerp(c.armL.shoulder.rotation.x, shLx, clamp(dt * 7, 0, 1));
    c.armL.shoulder.rotation.z = lerp(c.armL.shoulder.rotation.z, shLz, clamp(dt * 7, 0, 1));
    c.armL.elbow.rotation.x = lerp(c.armL.elbow.rotation.x, elLx, clamp(dt * 7, 0, 1));
    c.armR.shoulder.rotation.x = lerp(c.armR.shoulder.rotation.x, shRx, clamp(dt * 7, 0, 1));
    c.armR.shoulder.rotation.z = lerp(c.armR.shoulder.rotation.z, shRz, clamp(dt * 7, 0, 1));
    c.armR.elbow.rotation.x = lerp(c.armR.elbow.rotation.x, elRx, clamp(dt * 7, 0, 1));
    if (st !== "speaking") {
      var px = clamp((lookYaw + sy) * 0.02, -0.016, 0.016);
      c.eyeL.pupil.position.x = px; c.eyeR.pupil.position.x = px;
    }
    // status ring pulses with state energy so the stage never looks frozen
    if (c.ring) {
      var pulse = 0;
      if (!reduced) {
        if (st === "speaking" || st === "working") pulse = (Math.sin(t * 4.5 + ph) * 0.5 + 0.5) * 0.45;
        else if (st === "thinking") pulse = (Math.sin(t * 2.2 + ph) * 0.5 + 0.5) * 0.25;
        else if (st === "completed") pulse = (Math.sin(t * 3 + ph) * 0.5 + 0.5) * 0.3;
      }
      var baseOp = (st === "working" || st === "speaking") ? 0.9 : 0.55;
      c.ring.material.opacity = clamp(baseOp + pulse, 0, 1);
      var rs = 1 + (reduced ? 0 : pulse * 0.07);
      c.ring.scale.set(rs, rs, 1);
    }
  }

  function yawToward(fromPos, toPos) {
    return Math.atan2(toPos.x - fromPos.x, toPos.z - fromPos.z);
  }

  /* ---------------- generic stage ---------------- */
  function createStage(host, THREE, variant) {
    var isDash = variant === "dash";
    host.innerHTML = "";
    host.classList.add("sim3d-stage");
    var mount = document.createElement("div"); mount.className = "sim3d-mount"; host.appendChild(mount);
    var bubbles = document.createElement("div"); bubbles.className = "sim3d-bubbles"; host.appendChild(bubbles);
    var overlay = document.createElement("div"); overlay.className = "sim3d-empty"; overlay.textContent = "No execution events yet — characters appear when a real task runs."; host.appendChild(overlay);

    var renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;
    mount.appendChild(renderer.domElement);

    var scene = new THREE.Scene();
    scene.background = skyTexture(THREE, variant);
    scene.fog = isDash ? new THREE.Fog(0x1d3340, 14, 40) : new THREE.Fog(0x2b4739, 16, 42);
    var camera = new THREE.PerspectiveCamera(40, 1.6, 0.1, 140);

    // lighting: warm key + cool sky fill + soft bounce + rim for silhouette
    // (the dashboard deck swaps the forest palette for cooler indigo tones)
    var hemi = new THREE.HemisphereLight(isDash ? 0xcfdaf7 : 0xe9f2e4, isDash ? 0x16241f : 0x2b4739, 0.78); scene.add(hemi);
    var key = new THREE.DirectionalLight(isDash ? 0xeef2ff : 0xfff2d9, 1.35);
    key.position.set(5.5, 9, 4.5); key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.camera.left = -9; key.shadow.camera.right = 9; key.shadow.camera.top = 9; key.shadow.camera.bottom = -9;
    key.shadow.bias = -0.0006;
    scene.add(key);
    var fill = new THREE.PointLight(isDash ? 0x8fa8e8 : 0xbcd4be, 0.4, 34); fill.position.set(-6, 4.5, -3.5); scene.add(fill);
    var rimL = new THREE.DirectionalLight(isDash ? 0x5f73c9 : 0x9fd4b4, 0.55); rimL.position.set(-4, 3.5, -7); scene.add(rimL);
    var bounce = new THREE.PointLight(isDash ? 0x46598f : 0xd9c98a, 0.3, 16); bounce.position.set(0, 1.1, 4); scene.add(bounce);

    var floor, rim;
    if (isDash) {
      // dark deck floor with emissive indigo guide rings — no grass texture
      floor = new THREE.Mesh(new THREE.CircleGeometry(7.4, 64),
        new THREE.MeshStandardMaterial({ color: 0x16241f, roughness: 0.86, metalness: 0.14 }));
      floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
      rim = new THREE.Mesh(new THREE.TorusGeometry(7.4, 0.05, 10, 110),
        new THREE.MeshStandardMaterial({ color: 0x5f73c9, emissive: 0x5f73c9, emissiveIntensity: 0.5, roughness: 0.6 }));
      rim.rotation.x = Math.PI / 2; rim.position.y = 0.02; scene.add(rim);
      // concentric emissive rings — the shared-workspace boundary reads as light
      [2.4, 4.6].forEach(function (rr, i) {
        var ring = new THREE.Mesh(new THREE.TorusGeometry(rr, 0.016, 8, 96),
          new THREE.MeshBasicMaterial({ color: 0x5f73c9, transparent: true, opacity: i ? 0.3 : 0.42 }));
        ring.rotation.x = Math.PI / 2; ring.position.y = 0.014; scene.add(ring);
      });
    } else {
      floor = new THREE.Mesh(new THREE.CircleGeometry(7.4, 64),
        new THREE.MeshStandardMaterial({ map: groundTexture(THREE), color: 0xffffff, roughness: 0.96, metalness: 0.02 }));
      floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
      rim = new THREE.Mesh(new THREE.TorusGeometry(7.4, 0.05, 10, 110),
        new THREE.MeshStandardMaterial({ color: 0x8fb69b, emissive: 0x557d64, emissiveIntensity: 0.5, roughness: 0.6 }));
      rim.rotation.x = Math.PI / 2; rim.position.y = 0.02; scene.add(rim);
      // faint inner guide ring — reads as a shared workspace boundary
      var innerRing = new THREE.Mesh(new THREE.TorusGeometry(4.6, 0.016, 8, 96),
        new THREE.MeshBasicMaterial({ color: 0x7fa68c, transparent: true, opacity: 0.3 }));
      innerRing.rotation.x = Math.PI / 2; innerRing.position.y = 0.014; scene.add(innerRing);
    }

    // distant treeline mounds for parallax depth (collab clearing only —
    // the dashboard deck stays an open platform with a flat horizon)
    if (!isDash) {
      [[-13, -15], [2, -17], [14, -12], [17, 5], [9, 16], [-9, 17], [-17, 6], [-18, -7]].forEach(function (p, i) {
        var hill = new THREE.Mesh(new THREE.SphereGeometry(4.2 + (i % 3) * 1.3, 16, 10),
          mat(i % 2 ? 0x274034 : 0x2c4a3a, 1));
        hill.scale.set(1, 0.34 + (i % 2) * 0.1, 1);
        hill.position.set(p[0], -0.5, p[1]);
        scene.add(hill);
      });
    }

    // props around the workspace edge: swaying trees (collab) or fixed
    // light pylons (dashboard deck, no sway so swayers stays empty)
    var swayers = [];
    if (isDash) {
      for (var pyl = 0; pyl < 5; pyl++) {
        var pa = (pyl / 5) * Math.PI * 2 + 0.35;
        var pg = new THREE.Group();
        var pole = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.08, 2.2, 8), mat(0x2a3a4d, 0.8));
        pole.position.y = 1.1; pole.castShadow = true; pg.add(pole);
        var lamp = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 10),
          new THREE.MeshStandardMaterial({ color: 0xc7d4ff, emissive: 0x7d90e0, emissiveIntensity: 1.5, roughness: 0.3 }));
        lamp.position.y = 2.25; pg.add(lamp);
        var lampHalo = new THREE.Sprite(new THREE.SpriteMaterial({
          map: softCircle(THREE), color: 0x7d90e0, transparent: true, opacity: 0.5,
          blending: THREE.AdditiveBlending, depthWrite: false
        }));
        lampHalo.position.y = 2.25; lampHalo.scale.set(1.0, 1.0, 1); pg.add(lampHalo);
        pg.position.set(Math.cos(pa) * 6.6, 0, Math.sin(pa) * 6.6);
        scene.add(pg);
      }
    } else {
      [[-4.6, -2.9], [4.7, -2.5], [-3.9, 3.4], [4.2, 3.3], [-5.4, 0.6], [5.4, 0.9]].forEach(function (p, idx) {
        var g = new THREE.Group();
        var trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.09, 0.5, 8), mat(0x6d5843, 0.9));
        trunk.position.y = 0.25; trunk.castShadow = true; g.add(trunk);
        var top = new THREE.Mesh(new THREE.SphereGeometry(0.42 + (idx % 2) * 0.1, 14, 12), mat(idx % 2 ? 0x4a7257 : 0x5d8463, 0.9));
        top.position.y = 0.85; top.castShadow = true; g.add(top);
        var top2 = new THREE.Mesh(new THREE.SphereGeometry(0.26, 12, 10), mat(idx % 2 ? 0x5d8463 : 0x4a7257, 0.9));
        top2.position.set(0.2, 1.12, 0.06); top2.castShadow = true; g.add(top2);
        g.position.set(p[0], 0, p[1]);
        g.rotation.y = hash01("tree" + idx) * Math.PI;
        scene.add(g);
        swayers.push({ g: g, ph: hash01("sw" + idx) * Math.PI * 2, amp: 0.014 + hash01("sa" + idx) * 0.012 });
      });
    }

    // central shared "core": hex pedestal + wireframe cage (dashboard) or the
    // classic wooden table — both carry the living orb so ambience() is shared
    var table = new THREE.Group();
    if (isDash) {
      var pedestal = new THREE.Mesh(new THREE.CylinderGeometry(0.92, 1.08, 0.6, 6), mat(0x22344a, 0.7));
      pedestal.position.y = 0.3; pedestal.castShadow = true; pedestal.receiveShadow = true; table.add(pedestal);
      var cage = new THREE.Mesh(new THREE.IcosahedronGeometry(0.34, 0),
        new THREE.MeshStandardMaterial({ color: 0x5f73c9, emissive: 0x5f73c9, emissiveIntensity: 0.9, wireframe: true, roughness: 0.4 }));
      cage.position.y = 0.87; table.add(cage);
    } else {
      var ttop = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 0.09, 28), mat(0x8a6f4d, 0.75));
      ttop.position.y = 0.62; ttop.castShadow = true; ttop.receiveShadow = true; table.add(ttop);
      var tleg = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.2, 0.6, 12), mat(0x54432f, 0.85));
      tleg.position.y = 0.3; table.add(tleg);
    }
    var orb = new THREE.Mesh(new THREE.SphereGeometry(0.15, 20, 14),
      new THREE.MeshStandardMaterial({
        color: isDash ? 0xc7d4ff : 0xbcd9c2, emissive: isDash ? 0x7d90e0 : 0x7fae8a,
        emissiveIntensity: 1.05, roughness: 0.22, metalness: 0.1
      }));
    orb.position.y = 0.87; table.add(orb);
    var orbHalo = new THREE.Mesh(new THREE.SphereGeometry(isDash ? 0.52 : 0.26, 18, 12),
      new THREE.MeshBasicMaterial({
        color: isDash ? 0x7d90e0 : 0x9fd4b4, transparent: true,
        opacity: isDash ? 0.1 : 0.14, blending: THREE.AdditiveBlending, depthWrite: false
      }));
    orbHalo.position.y = 0.87; table.add(orbHalo);
    var coreLight = new THREE.PointLight(isDash ? 0x6f83d6 : 0x9fd4b4, 0.65, 7);
    coreLight.position.set(0, 1.0, 0); table.add(coreLight);
    var orbRings = [];
    [isDash ? 0.46 : 0.3, isDash ? 0.56 : 0.38].forEach(function (rr, i) {
      var rg = new THREE.Mesh(new THREE.TorusGeometry(rr, 0.012, 8, 48),
        new THREE.MeshBasicMaterial({
          color: i ? (isDash ? 0x8fa8e8 : 0xd9c98a) : (isDash ? 0x5f73c9 : 0x9fd4b4),
          transparent: true, opacity: 0.55
        }));
      rg.position.y = 0.87; rg.rotation.x = Math.PI / 2 + (i ? 0.5 : -0.35);
      table.add(rg); orbRings.push(rg);
    });
    table.position.set(0, 0, 0); scene.add(table);

    // ambient dust motes — pure atmosphere, no fabricated agent activity
    var moteCount = 130;
    var moteGeo = new THREE.BufferGeometry();
    var motePos = new Float32Array(moteCount * 3);
    var moteSeed = [];
    for (var mi = 0; mi < moteCount; mi++) {
      var mr = 1.5 + hash01("mr" + mi) * 6.4;
      var ma = hash01("ma" + mi) * Math.PI * 2;
      motePos[mi * 3] = Math.cos(ma) * mr;
      motePos[mi * 3 + 1] = 0.3 + hash01("my" + mi) * 4.4;
      motePos[mi * 3 + 2] = Math.sin(ma) * mr;
      moteSeed.push({ ph: hash01("mp" + mi) * Math.PI * 2, sp: 0.25 + hash01("ms" + mi) * 0.5, amp: 0.12 + hash01("ma2" + mi) * 0.3 });
    }
    moteGeo.setAttribute("position", new THREE.BufferAttribute(motePos, 3));
    var motes = new THREE.Points(moteGeo, new THREE.PointsMaterial({
      size: 0.06, map: softCircle(THREE), transparent: true, opacity: 0.55,
      depthWrite: false, blending: THREE.AdditiveBlending,
      color: isDash ? 0xc7d4ff : 0xd6ecd8, sizeAttenuation: true
    }));
    motes.frustumCulled = false;
    scene.add(motes);

    // camera: starts pulled back + slightly high, eases into the workspace
    var cam = { az: -0.55, pol: 0.95, radius: 13.5, target: new THREE.Vector3(0, isDash ? 1.05 : 0.95, 0), idleT: 0, intro: 0 };
    var camHome = isDash ? { az: -0.38, pol: 1.0, radius: 7.2 } : { az: 0.0, pol: 1.1, radius: 8.8 };
    var userTouched = false;
    function applyCam() {
      var sp = Math.sin(cam.pol), x = cam.radius * sp * Math.sin(cam.az), y = cam.radius * Math.cos(cam.pol), z = cam.radius * sp * Math.cos(cam.az);
      camera.position.set(cam.target.x + x, cam.target.y + y, cam.target.z + z);
      camera.lookAt(cam.target);
    }
    // drag orbit + wheel zoom (inertia after release)
    var dragging = false, lastX = 0, lastY = 0, velAz = 0, velPol = 0;
    renderer.domElement.addEventListener("pointerdown", function (e) {
      dragging = true; userTouched = true; cam.idleT = 0;
      lastX = e.clientX; lastY = e.clientY; velAz = 0; velPol = 0;
      renderer.domElement.setPointerCapture(e.pointerId);
    });
    renderer.domElement.addEventListener("pointermove", function (e) {
      if (!dragging) return;
      var dx = e.clientX - lastX, dy = e.clientY - lastY;
      cam.az -= dx * 0.006;
      cam.pol = clamp(cam.pol - dy * 0.005, 0.5, 1.45);
      velAz = -dx * 0.006; velPol = -dy * 0.005;
      lastX = e.clientX; lastY = e.clientY; cam.idleT = 0;
    });
    renderer.domElement.addEventListener("pointerup", function () { dragging = false; });
    renderer.domElement.addEventListener("pointercancel", function () { dragging = false; });
    renderer.domElement.addEventListener("wheel", function (e) {
      e.preventDefault();
      userTouched = true; cam.idleT = 0;
      cam.radius = clamp(cam.radius + (e.deltaY > 0 ? 0.7 : -0.7), 5.4, 15);
    }, { passive: false });

    function resize() {
      var w = mount.clientWidth || 640, h = mount.clientHeight || 420;
      renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
    }
    resize();
    applyCam();

    // per-frame ambience: intro sweep, idle drift, motes, swaying props
    function ambience(t, dt, reduced) {
      if (cam.intro < 1) {
        cam.intro = Math.min(1, cam.intro + dt / (reduced ? 0.001 : 1.7));
        var e = easeOutCubic(cam.intro);
        if (!userTouched) {
          cam.az = lerp(-0.55, camHome.az, e);
          cam.pol = lerp(0.95, camHome.pol, e);
          cam.radius = lerp(13.5, camHome.radius, e);
        }
      } else if (!dragging && !reduced) {
        // inertia, then a very slow breathing drift while the user is idle
        if (Math.abs(velAz) > 0.00002 || Math.abs(velPol) > 0.00002) {
          cam.az += velAz; cam.pol = clamp(cam.pol + velPol, 0.5, 1.45);
          velAz *= 0.94; velPol *= 0.94;
        } else {
          velAz = 0; velPol = 0;
          cam.idleT += dt;
          if (!userTouched || cam.idleT > 6) {
            cam.az += dt * 0.045;
            cam.pol = clamp(cam.pol + Math.sin(t * 0.19) * dt * 0.03, 0.5, 1.45);
            cam.radius = clamp(cam.radius + Math.sin(t * 0.13) * dt * 0.16, 6.6, 13);
          }
        }
      }
      if (!reduced) {
        var mp = motes.geometry.attributes.position;
        for (var i = 0; i < moteCount; i++) {
          var s = moteSeed[i];
          mp.array[i * 3 + 1] += dt * 0.16 * s.sp;
          if (mp.array[i * 3 + 1] > 5.0) mp.array[i * 3 + 1] = 0.25;
          mp.array[i * 3] += Math.sin(t * 0.4 + s.ph) * dt * s.amp;
          mp.array[i * 3 + 2] += Math.cos(t * 0.35 + s.ph) * dt * s.amp;
        }
        mp.needsUpdate = true;
        motes.material.opacity = 0.4 + Math.sin(t * 0.6) * 0.14;
        for (var k = 0; k < swayers.length; k++) {
          var sw = swayers[k];
          sw.g.rotation.z = Math.sin(t * 0.7 + sw.ph) * sw.amp;
          sw.g.rotation.x = Math.cos(t * 0.55 + sw.ph) * sw.amp * 0.7;
        }
      } else {
        motes.material.opacity = 0.28;
      }
      orb.position.y = 0.87 + (reduced ? 0 : Math.sin(t * 1.5) * 0.035);
      orbHalo.position.y = orb.position.y;
      orbHalo.scale.setScalar(1 + (reduced ? 0 : Math.sin(t * 1.5) * 0.12));
      orb.material.emissiveIntensity = reduced ? 0.9 : 0.95 + Math.sin(t * 1.7) * 0.3;
      for (var r = 0; r < orbRings.length; r++) {
        orbRings[r].rotation.z += dt * (r ? -0.5 : 0.36);
        orbRings[r].position.y = orb.position.y;
      }
      coreLight.intensity = reduced ? 0.55 : 0.6 + Math.sin(t * 1.7) * 0.18;
      if (reduced) { cam.az = cam.az; }
    }

    return {
      host: host, mount: mount, bubbles: bubbles, overlay: overlay, renderer: renderer,
      scene: scene, camera: camera, cam: cam, applyCam: applyCam, resize: resize,
      ambience: ambience, orb: orb, floor: floor, renderer_: renderer
    };
  }

  function makeBubble(stage, c) {
    var el = document.createElement("div");
    el.className = "sim3d-bubble";
    el.style.display = "none";
    stage.bubbles.appendChild(el);
    c.bubbleEl = el;
    return el;
  }
  function positionBubbles(stage, chars) {
    var w = stage.mount.clientWidth || 640, h = stage.mount.clientHeight || 420;
    var v = new THREE.Vector3();
    chars.forEach(function (c) {
      if (!c.bubbleEl || c.bubbleEl.style.display === "none") return;
      v.setFromMatrixPosition(c.headG.matrixWorld);
      v.y += 0.55;
      v.project(stage.camera);
      var x = (v.x * 0.5 + 0.5) * w, y = (-v.y * 0.5 + 0.5) * h;
      c.bubbleEl.style.left = x + "px";
      c.bubbleEl.style.top = y + "px";
      c.bubbleEl.style.opacity = v.z < 1 ? "1" : "0";
    });
  }
  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function showBubble(c, text, kind) {
    if (!c.bubbleEl) return;
    // The speaker's name stays visible above the message so a screenshot shows
    // which agent said what, straight from the persisted A2A message.
    c.bubbleEl.innerHTML = '<b class="sim3d-bubble-name">' + escapeHtml(c.name) + "</b>" +
      '<span class="sim3d-bubble-text">' + escapeHtml(text) + "</span>";
    c.bubbleEl.className = "sim3d-bubble" + (kind === "error" ? " sim3d-bubble-error" : "");
    c.bubbleEl.style.display = "block";
  }
  function hideBubble(c) { if (c.bubbleEl) c.bubbleEl.style.display = "none"; }

  /* ---------------- collaboration scene ---------------- */
  function msgText(m) {
    if (!m) return "";
    var p = m.payload && typeof m.payload === "object" ? m.payload : {};
    var inner = p.result && typeof p.result === "object" ? p.result : {};
    return String(m.content || m.message || m.task || m.body || inner.answer || p.task || p.content || m.excerpt || "");
  }
  function msgId(m, i) { return String(m.id || m.message_id || (m.timestamp || "") + ":" + i + ":" + (m.sender || "") + "->" + (m.recipient || "")); }

  // Labelled demonstration scenario for the dashboard stage. These messages
  // are illustrative simulation only (demo: 1); they are never mixed into
  // recorded A2A history or live execution metrics.
  var DEMO_TITLE = "Demonstration: Prepare a technology market research report";
  var DEMO_MESSAGES = [
    ["Atlas", "Nova", "Research recent developments in autonomous AI agents."],
    ["Nova", "Atlas", "I have gathered the configured demonstration sources and identified three major development areas."],
    ["Atlas", "Orion", "Quantify the sample sales trend behind the market claims."],
    ["Orion", "Atlas", "In the sample dataset, Q2 2026 revenue was 71,370.00 versus 48,055.00 in Q1 2026, growth of 23,315.00."],
    ["Atlas", "Sage", "Compare these findings against the uploaded reference material."],
    ["Sage", "Atlas", "The reference documents support two of the findings. One claim needs further verification."],
    ["Atlas", "Echo", "Check the integration points in the example API responses."],
    ["Echo", "Atlas", "The example endpoints respond as documented; one returns a partial payload that Vera should flag."],
    ["Atlas", "Pixel", "Review the example troubleshooting notes for the failed job."],
    ["Pixel", "Atlas", "The likely cause is a timeout in the example log; a retry with back-off is the suggested resolution."],
    ["Atlas", "Vera", "Validate the evidence and flag unsupported conclusions."],
    ["Vera", "Atlas", "Two findings are supported by the available evidence. One remains unverified."],
    ["Atlas", "Nexus", "Package this into a repeatable workflow."],
    ["Nexus", "Atlas", "Workflow drafted: research, data, documents, verification, then synthesis, with an approval gate before publishing."],
    ["Atlas", "Athena", "Synthesize the findings into the final report."],
    ["Athena", "Atlas", "The demonstration report is ready with findings, source references and limitations."]
  ].map(function (r, i) {
    return {
      sender: r[0], recipient: r[1], content: r[2], kind: "message", demo: 1,
      message_id: "demo-" + (i + 1),
      timestamp: "2026-01-01T09:00:" + ("0" + (i * 3)).slice(-2)
    };
  });

  function buildCollab(THREE, stage, messages, variant) {
    var participants = [];
    var seen = {};
    messages.forEach(function (m) {
      [m.sender, m.recipient].forEach(function (n) {
        n = String(n || "").trim();
        if (!n || SYSTEM_NAMES[n] || seen[n]) return;
        seen[n] = 1; participants.push(n);
      });
    });
    var chars = {};
    var list = [];
    var total = Math.max(participants.length, 1);
    participants.forEach(function (name, i) {
      var role = roleFor(name);
      var c = makeCharacter(THREE, name, role.label, role.color, role.accessory, i);
      var ang, radius;
      if (variant === "dash") {
        // Briefing arc on the far side of the deck, facing the core: the
        // camera home azimuth is -0.38, so in (cos, sin) space the arc
        // centre sits at pi/2 - az + pi (directly opposite the camera).
        var phi = Math.PI / 2 - (-0.38) + Math.PI;
        var spread = Math.min(Math.PI * 0.9, 0.62 * total + 0.5);
        var frac = total === 1 ? 0.5 : i / (total - 1);
        ang = phi - spread / 2 + frac * spread;
        radius = 2.9 + (i % 3) * 0.5;
      } else {
        ang = (i / total) * Math.PI * 2 - Math.PI / 2;
        radius = total === 1 ? 0 : 3.1;
      }
      c.basePos.set(Math.cos(ang) * radius, 0, Math.sin(ang) * radius);
      c.root.position.copy(c.basePos);
      c.targetYaw = yawToward(c.basePos, new THREE.Vector3(0, 0, 0));
      c.yaw = c.targetYaw;
      stage.scene.add(c.root);
      makeBubble(stage, c);
      chars[name] = c; list.push(c);
    });
    stage.overlay.style.display = participants.length ? "none" : "flex";
    return { chars: chars, list: list, participants: participants };
  }

  function CollabController(THREE, stage, built, opts) {
    var self = {
      mode: "collab", stage: stage, chars: built.chars, list: built.list,
      packets: [], bursts: [], transitions: [], playing: false, index: -1, phase: "idle",
      phaseT: 0, current: null, reduced: opts.reduced != null ? opts.reduced : prefersReduced(),
      seenLive: {}, disposed: false, live: !!opts.live, demo: !!opts.demo, onState: opts.onState || null,
      lastDebug: null
    };

    function speakDuration(text) {
      var words = String(text || "").split(/\s+/).filter(Boolean).length;
      return clamp(words / 3.2, 1.1, 4.2);
    }
    function setPlaying(v) { self.playing = v; if (self.onState) self.onState(self); }
    function fireEvent(i) {
      var m = self.messages[i];
      if (!m) { finishAll(); return; }
      self.index = i; self.current = m; self.phase = "speaking"; self.phaseT = 0;
      var sender = self.chars[String(m.sender || "")];
      var receiver = self.chars[String(m.recipient || "")];
      var text = msgText(m);
      var isError = m.kind === "error" || (m.payload && m.payload.error);
      self.speakText = text; self.speakDur = speakDuration(text);
      if (sender) {
        if (receiver && sender !== receiver) {
          // walk to a talking spot near the receiver, then return after speaking
          var toward = new THREE.Vector3().subVectors(sender.basePos, receiver.basePos);
          var tlen = toward.length() || 1;
          toward.multiplyScalar(1 / tlen);
          var spot = new THREE.Vector3().copy(receiver.basePos).addScaledVector(toward, 1.3);
          spot.x += -toward.z * 0.35; spot.z += toward.x * 0.35;
          sender.walkTarget = spot;
          sender._returnHome = true;
          sender.targetYaw = yawToward(sender.root.position, spot);
        } else {
          // No individual receiver character (for example a system or group
          // recipient): the speaker steps toward the shared table to talk.
          var centre = new THREE.Vector3(0, 0, 0);
          var cdir = new THREE.Vector3().subVectors(sender.basePos, centre);
          if (cdir.length() < 0.1) cdir.set(1, 0, 0);
          cdir.normalize();
          var cspot = centre.clone().addScaledVector(cdir, 1.9);
          sender.walkTarget = cspot;
          sender._returnHome = true;
          sender.targetYaw = yawToward(sender.root.position, cspot);
        }
        setCharacterState(sender, "speaking", self.transitions, self.reduced);
        var excerpt = text.length > 170 ? text.slice(0, 170) + "…" : text;
        showBubble(sender, excerpt || (m.kind ? "[" + m.kind + "] message" : "Message"), isError ? "error" : "");
      }
      if (receiver) {
        if (sender) receiver.targetYaw = yawToward(receiver.basePos, sender.basePos);
        setCharacterState(receiver, "listening", self.transitions, self.reduced);
      }
      // packet along the real sender->receiver edge
      if (sender && receiver && sender !== receiver) {
        var pk = makePacket(THREE, stage, isError ? 0xd98a72 : 0xd9e6c3, self.reduced);
        self.packets.push({
          packet: pk, from: sender, to: receiver, t: 0,
          dur: self.reduced ? 0.05 : clamp(self.speakDur * 0.7, 0.45, 2.4), done: false
        });
      } else if (receiver) {
        setCharacterState(receiver, "working", self.transitions, self.reduced);
        self.phase = "working"; self.phaseT = 0; self.workDur = 0.9;
      }
      self.currentError = !!isError;
      if (self.onState) self.onState(self);
    }
    function finishAll() {
      self.phase = "done"; self.playing = false;
      // End state comes from the recorded messages themselves: an agent whose
      // last message failed slumps, agents that took part finish with a wave,
      // and agents that never took part stay idle. No invented outcomes.
      var participated = {}, outcome = {};
      (self.messages || []).forEach(function (m) {
        participated[m.sender] = 1; participated[m.recipient] = 1;
        var bad = m.kind === "error" || (m.payload && m.payload.error);
        if (m.sender) outcome[m.sender] = bad ? "failed" : "completed";
        if (m.recipient && !(m.recipient in outcome)) outcome[m.recipient] = "completed";
      });
      self.list.forEach(function (c) {
        hideBubble(c);
        c._returnHome = false;
        c.walkTarget = c.basePos.clone();
        if (participated[c.name]) {
          setCharacterState(c, outcome[c.name] === "failed" ? "failed" : "completed", self.transitions, self.reduced);
        } else {
          setCharacterState(c, "idle", self.transitions, self.reduced);
        }
      });
      if (self.demo && !self.reduced && !self.disposed) {
        // The labelled demonstration scenario loops so the stage keeps
        // feeling alive; switching to a recorded execution disposes this
        // controller and stops the loop.
        if (self._demoTimer) clearTimeout(self._demoTimer);
        self._demoTimer = setTimeout(function () { if (!self.disposed) self.replay(); }, 3500);
      }
      if (self.onState) self.onState(self);
    }
    function advance() {
      var next = self.index + 1;
      if (next >= self.messages.length) { finishAll(); return; }
      fireEvent(next);
    }
    self.play = function () { if (self.phase === "done") { self.replay(); return; } setPlaying(true); };
    self.pause = function () { setPlaying(false); };
    self.step = function () { setPlaying(false); advance(); };
    self.replay = function () {
      self.list.forEach(function (c) { hideBubble(c); c._participated = false; c._returnHome = false; c.walkTarget = null; c.walking = false; c.root.position.copy(c.basePos); c.yaw = yawToward(c.basePos, new THREE.Vector3(0, 0, 0)); c.targetYaw = c.yaw; setCharacterState(c, "idle", self.transitions, self.reduced); });
      self.packets.forEach(function (p) { try { if (p.packet) p.packet.dispose(); } catch (e) {} }); self.packets = [];
      self.bursts.forEach(function (b) { try { b.dispose(); } catch (e) {} }); self.bursts = [];
      self.index = -1; self.phase = "idle"; self.phaseT = 0;
      if (self.messages.length) { setPlaying(true); advance(); }
    };
    self.syncMessages = function (messages) {
      var fresh = messages || [];
      var isNewStage = self.messages == null;
      self.messages = fresh;
      // mark participation for final states
      fresh.forEach(function (m) {
        [m.sender, m.recipient].forEach(function (n) { if (self.chars[String(n || "")]) self.chars[String(n || "")]._participated = true; });
      });
      if (isNewStage) {
        // First load: live executions and normal-motion users replay the
        // recorded messages in order; reduced-motion users get the settled
        // end state immediately.
        if (self.live || self.playing || !self.reduced) { self.replay(); }
        else {
          self.index = fresh.length - 1; self.phase = "done";
          fresh.forEach(function (m) {
            var r = self.chars[String(m.recipient || "")], s = self.chars[String(m.sender || "")];
            if (r) setCharacterState(r, m.kind === "error" ? "failed" : "completed", self.transitions, self.reduced);
            if (s) setCharacterState(s, m.kind === "error" ? "failed" : "completed", self.transitions, self.reduced);
          });
        }
        return;
      }
      // subsequent loads: animate only genuinely new messages
      if (self.phase === "done" && fresh.length && self._playedCount !== fresh.length) {
        self._playedCount = fresh.length;
        self.index = fresh.length - 2;
        setPlaying(true); advance();
      }
    };
    self._playedCount = 0;
    self.messages = null;
    self.syncMessages(opts.messages || []);

    self.debug = function () {
      var states = {};
      self.list.forEach(function (c) { states[c.name] = c.state; });
      var animation = {};
      self.list.forEach(function (c) {
        animation[c.name] = {
          state: c.state,
          blinking: c.blinkT > 0,
          eyeY: Math.round((c.eyeL.pupil.position.y || 0) * 1000) / 1000,
          headYaw: Math.round((c.headG.rotation.y || 0) * 1000) / 1000,
          headPitch: Math.round((c.headG.rotation.x || 0) * 1000) / 1000,
          mouthOpen: !!c.mouthOpen.visible,
          armR: Math.round((c.armR.shoulder.rotation.x || 0) * 1000) / 1000,
          armL: Math.round((c.armL.shoulder.rotation.x || 0) * 1000) / 1000,
          bodyLean: Math.round((c.body.rotation.x || 0) * 1000) / 1000,
          walking: !!c.walking,
          legL: Math.round((c.legL.rotation.x || 0) * 1000) / 1000,
          x: Math.round((c.root.position.x || 0) * 100) / 100,
          z: Math.round((c.root.position.z || 0) * 100) / 100
        };
      });
      return {
        mode: "collab", variant: self.variant || "collab", host: stage.host, demo: !!self.demo,
        playing: self.playing, phase: self.phase, index: self.index,
        messageCount: (self.messages || []).length, states: states,
        messages: (self.messages || []).slice(0, 40).map(function (m) { return { sender: m.sender, recipient: m.recipient, kind: m.kind || "" }; }),
        packets: self.packets.filter(function (p) { return !p.done; }).map(function (p) { return { from: p.from.name, to: p.to.name }; }),
        bubbles: self.list.filter(function (c) { return c.bubbleEl && c.bubbleEl.style.display !== "none"; }).map(function (c) { return { agent: c.name, text: c.bubbleEl.textContent }; }),
        animation: animation,
        transitions: self.transitions.slice(-30)
      };
    };
    self.tick = function (t, dt) {
      // packets
      for (var i = self.packets.length - 1; i >= 0; i--) {
        var p = self.packets[i];
        p.t += dt;
        var k = clamp(p.t / p.dur, 0, 1);
        var a = p.from.root.position.clone(); a.y = 1.55;
        var b = p.to.root.position.clone(); b.y = 1.55;
        var mid = a.clone().add(b).multiplyScalar(0.5); mid.y = 2.3;
        var p1 = a.clone().lerp(mid, k), p2 = mid.clone().lerp(b, k);
        var at = p1.lerp(p2, k);
        p.packet.update(at, t);
        if (k >= 1 && !p.done) {
          p.done = true;
          if (!self.reduced) self.bursts.push(makeBurst(THREE, stage, at.clone(), self.currentError ? 0xd98a72 : 0xd9e6c3));
          p.packet.dispose();
          self.packets.splice(i, 1);
          if (p.to.state === "listening") {
            setCharacterState(p.to, self.currentError ? "failed" : "working", self.transitions, self.reduced);
            if (!self.currentError) { self.phase = "working"; self.phaseT = 0; self.workDur = 1.1; }
          }
        }
      }
      if (self.playing) {
        self.phaseT += dt;
        if (self.phase === "speaking" && self.phaseT >= self.speakDur) {
          var sender = self.chars[String((self.current || {}).sender || "")];
          var receiver = self.chars[String((self.current || {}).recipient || "")];
          if (sender && sender.state === "speaking") {
            setCharacterState(sender, self.currentError ? "failed" : "completed", self.transitions, self.reduced);
            hideBubble(sender);
            if (sender._returnHome) { sender.walkTarget = sender.basePos.clone(); sender._returnHome = false; }
          }
          self.phase = "working"; self.phaseT = 0; self.workDur = 0.8;
          if (receiver && receiver.state === "listening") setCharacterState(receiver, "working", self.transitions, self.reduced);
        } else if (self.phase === "working" && self.phaseT >= (self.workDur || 0.8)) {
          advance();
        }
      }
      for (var bi = self.bursts.length - 1; bi >= 0; bi--) {
        if (!self.bursts[bi].tick(dt, stage.camera)) { self.bursts[bi].dispose(); self.bursts.splice(bi, 1); }
      }
      self.list.forEach(function (c) { poseCharacter(c, t, self.reduced, dt); });
    };
    self.dispose = function () {
      self.disposed = true;
      self.packets.forEach(function (p) { try { p.packet.dispose(); } catch (e) {} });
      self.bursts.forEach(function (b) { try { b.dispose(); } catch (e) {} });
    };
    return self;
  }

  /* ---------------- workflow scene ---------------- */
  function nodeDepth(nodes) {
    var byId = {}; nodes.forEach(function (n) { byId[n.id] = n; });
    var depth = {};
    function dep(id, seen) {
      if (depth[id] != null) return depth[id];
      if (seen[id]) return 0;
      seen[id] = 1;
      var n = byId[id]; if (!n) return 0;
      var mx = -1;
      (n.depends_on || []).forEach(function (d) { mx = Math.max(mx, dep(d, seen)); });
      depth[id] = mx + 1; return depth[id];
    }
    nodes.forEach(function (n) { dep(n.id, {}); });
    return depth;
  }
  function makeProp(THREE, node, step) {
    var g = new THREE.Group();
    var kind = node.type || "agent";
    var glowParts = [];
    if (kind === "tool" || kind === "api") {
      var desk = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.5, 0.5), mat(0x6d5843, 0.8));
      desk.position.y = 0.45; desk.castShadow = true; g.add(desk);
      var scrMat = new THREE.MeshStandardMaterial({ color: 0x39503f, emissive: 0x6d9a7c, emissiveIntensity: 0.7, roughness: 0.4 });
      var scr = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.38, 0.04), scrMat);
      scr.position.set(0, 0.85, -0.1); scr.rotation.x = -0.15; g.add(scr);
      glowParts.push(scrMat);
      // keyboard hint
      var kb = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.02, 0.14), mat(0x3f4f44, 0.7));
      kb.position.set(0, 0.54, 0.12); g.add(kb);
    } else if (kind === "input") {
      var ped = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.42, 0.7, 14), mat(0x8a6f4d, 0.8));
      ped.position.y = 0.35; ped.castShadow = true; g.add(ped);
      var orbMat = new THREE.MeshStandardMaterial({ color: 0xd9e6c3, emissive: 0x8fae97, emissiveIntensity: 0.8, roughness: 0.3 });
      var orb2 = new THREE.Mesh(new THREE.SphereGeometry(0.17, 14, 12), orbMat);
      orb2.position.y = 0.9; g.add(orb2);
      glowParts.push(orbMat);
    } else if (kind === "output") {
      var pod = new THREE.Mesh(new THREE.CylinderGeometry(0.4, 0.5, 0.55, 16), mat(0x2f5d46, 0.7));
      pod.position.y = 0.28; pod.castShadow = true; g.add(pod);
      var topMat = new THREE.MeshStandardMaterial({ color: 0xe8d9ae, emissive: 0xd9c98a, emissiveIntensity: 0.55, roughness: 0.35 });
      var top2 = new THREE.Mesh(new THREE.SphereGeometry(0.2, 14, 12), topMat);
      top2.position.y = 0.72; g.add(top2);
      glowParts.push(topMat);
    } else if (kind === "knowledge") {
      [0, 1, 2].forEach(function (i) {
        var book = new THREE.Mesh(new THREE.BoxGeometry(0.55 - i * 0.06, 0.11, 0.4), mat([0x8a6f4d, 0x5b6b73, 0x7fa68c][i], 0.85));
        book.position.y = 0.12 + i * 0.12; book.rotation.y = i * 0.3; book.castShadow = true; g.add(book);
      });
      var holoMat = new THREE.MeshBasicMaterial({ color: 0x9fd4b4, transparent: true, opacity: 0.5 });
      var holo = new THREE.Mesh(new THREE.RingGeometry(0.16, 0.2, 24), holoMat);
      holo.position.y = 0.72; holo.rotation.x = -Math.PI / 2 + 0.3; g.add(holo);
      glowParts.push(holoMat);
    } else if (kind === "condition" || kind === "merge") {
      [-0.4, 0.4].forEach(function (x) {
        var post = new THREE.Mesh(new THREE.BoxGeometry(0.1, 1.05, 0.1), mat(0x6d5843, 0.85));
        post.position.set(x, 0.52, 0); post.castShadow = true; g.add(post);
      });
      var beam = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.1, 0.12), mat(0x8a6f4d, 0.8));
      beam.position.y = 1.05; g.add(beam);
      var lampMat = new THREE.MeshStandardMaterial({ color: 0xd9c98a, emissive: 0xd9c98a, emissiveIntensity: 0.7 });
      var lamp = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 10), lampMat);
      lamp.position.y = 1.16; g.add(lamp);
      glowParts.push(lampMat);
    } else {
      var base = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.4, 0.6), mat(0x647d68, 0.85));
      base.position.y = 0.2; base.castShadow = true; g.add(base);
    }
    var ring = new THREE.Mesh(new THREE.RingGeometry(0.4, 0.48, 36),
      new THREE.MeshBasicMaterial({ color: 0x8fae97, transparent: true, opacity: 0.55, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.012; g.add(ring);
    return { group: g, ring: ring, glow: glowParts };
  }

  // Glowing tube along a dependency — reads as a real data conduit rather
  // than a hairline. Opacity is still driven by execution state.
  function makeEdge(THREE, curve) {
    var geo = new THREE.TubeGeometry(curve, 26, 0.035, 7, false);
    var mtl = new THREE.MeshStandardMaterial({
      color: 0x5f8570, emissive: 0x4f7a62, emissiveIntensity: 0.6,
      transparent: true, opacity: 0.3, roughness: 0.5, metalness: 0.1
    });
    return new THREE.Mesh(geo, mtl);
  }

  function WorkflowController(THREE, stage, data, opts) {
    var nodes = data.nodes || [];
    var steps = data.steps || [];
    var stepById = {}; steps.forEach(function (s) { stepById[s.step_id] = s; });
    var depth = nodeDepth(nodes);
    var byDepth = {};
    nodes.forEach(function (n) { var d = depth[n.id] || 0; (byDepth[d] = byDepth[d] || []).push(n); });
    var maxDepth = Math.max(0, Object.keys(byDepth).length - 1);
    var chars = {}, props = {}, entities = [];
    nodes.forEach(function (n) {
      var d = depth[n.id] || 0;
      var row = byDepth[d];
      var idx = row.indexOf(n);
      var x = (d - maxDepth / 2) * 2.6;
      var z = (idx - (row.length - 1) / 2) * 2.1;
      var step = stepById[n.id];
      var label = (step && step.agent) || n.type || "step";
      if ((n.type || "agent") === "agent") {
        var role = roleFor(label + " " + (n.id || ""));
        var c = makeCharacter(THREE, String(label), role.label, role.color, role.accessory, idx);
        c.basePos.set(x, 0, z); c.root.position.copy(c.basePos);
        c.targetYaw = Math.PI / 2; c.yaw = Math.PI / 2; // face +x (downstream)
        stage.scene.add(c.root);
        makeBubble(stage, c);
        chars[n.id] = c; entities.push(c);
      } else {
        var p = makeProp(THREE, n, step);
        p.group.position.set(x, 0, z);
        stage.scene.add(p.group);
        var labelSprite = textSprite(String(label), n.type || "");
        labelSprite.position.y = 1.7;
        p.group.add(labelSprite);
        props[n.id] = p;
      }
    });
    stage.overlay.style.display = nodes.length ? "none" : "flex";
    // recorded timeline: map started_at..finished_at onto a replay clock
    var times = [];
    steps.forEach(function (s) {
      var st = Date.parse(s.started_at || ""), ft = Date.parse(s.finished_at || "");
      if (!isNaN(st)) times.push(st);
      if (!isNaN(ft)) times.push(ft);
    });
    var t0 = times.length ? Math.min.apply(null, times) : 0;
    var t1 = times.length ? Math.max.apply(null, times) : 0;
    var span = Math.max(t1 - t0, 1000);
    function win(s) {
      var st = Date.parse(s.started_at || ""), ft = Date.parse(s.finished_at || "");
      if (isNaN(st)) return null;
      if (isNaN(ft) || ft <= st) ft = st + 800;
      return { a: (st - t0) / span, b: (ft - t0) / span };
    }
    var wins = {};
    steps.forEach(function (s) { wins[s.step_id] = win(s); });
    var boundaries = [0, 1];
    Object.keys(wins).forEach(function (k) { if (wins[k]) { boundaries.push(wins[k].a); boundaries.push(wins[k].b); } });
    boundaries = Array.from(new Set(boundaries)).sort(function (a, b) { return a - b; });

    var self = {
      mode: "workflow", stage: stage, playing: false, clock: 0, duration: 40,
      reduced: opts.reduced != null ? opts.reduced : prefersReduced(),
      transitions: [], packets: [], bursts: [], firedStarts: {}, disposed: false,
      onState: opts.onState || null, finalStatus: data.status || ""
    };
    // edge lines along actual dependencies (faint until traversed)
    var edgeLines = [];
    nodes.forEach(function (n) {
      (n.depends_on || []).forEach(function (dep) {
        var a = entityPos(dep), b = entityPos(n.id);
        if (!a || !b) return;
        var mid = a.clone().add(b).multiplyScalar(0.5); mid.y = 1.5;
        var curve = new THREE.QuadraticBezierCurve3(
          new THREE.Vector3(a.x, 1.3, a.z), mid, new THREE.Vector3(b.x, 1.3, b.z));
        var tube = makeEdge(THREE, curve);
        stage.scene.add(tube);
        edgeLines.push({ from: dep, to: n.id, line: tube, curve: curve, active: false });
      });
    });
    function entityPos(id) {
      if (chars[id]) return chars[id].basePos;
      if (props[id]) return props[id].group.position;
      return null;
    }
    function setPlaying(v) { self.playing = v; if (self.onState) self.onState(self); }
    self.play = function () { setPlaying(true); };
    self.pause = function () { setPlaying(false); };
    self.replay = function () { self.clock = 0; self.firedStarts = {}; setPlaying(true); };
    self.step = function () {
      setPlaying(false);
      var next = boundaries.find(function (b) { return b > self.clock + 0.0001; });
      self.clock = next == null ? 1 : next;
      applyClock(true);
    };
    self.seekEnd = function () { self.clock = 1; applyClock(true); };
    function ringFor(id) {
      if (chars[id]) return chars[id].ring;
      if (props[id]) return props[id].ring;
      return null;
    }
    function applyClock(snap) {
      nodes.forEach(function (n) {
        var s = stepById[n.id];
        var c = chars[n.id];
        var ring = ringFor(n.id);
        if (!s) {
          if (ring) { ring.material.color.setHex(0x8fae97); ring.material.opacity = 0.35; }
          if (c) setCharacterState(c, "idle", self.transitions, self.reduced);
          return;
        }
        var w = wins[n.id];
        var status = String(s.status || "");
        var active = w && self.clock >= w.a && self.clock < Math.max(w.b, w.a + 0.001);
        var doneAt = w && self.clock >= w.b;
        if (active) {
          if (ring) { ring.material.color.setHex(0xd9c98a); ring.material.opacity = 0.95; }
          if (c) {
            setCharacterState(c, "working", self.transitions, self.reduced);
            if (s.error) showBubble(c, String(s.error).slice(0, 170), "error");
          }
          if (!self.firedStarts[n.id]) {
            self.firedStarts[n.id] = 1;
            (n.depends_on || []).forEach(function (dep) {
              var edge = edgeLines.find(function (e) { return e.from === dep && e.to === n.id; });
              if (!edge) return;
              edge.line.material.opacity = 0.95;
              edge.line.material.emissiveIntensity = 1.3;
              edge.active = true;
              sendPacket(edge);
            });
          }
        } else if (doneAt) {
          var failedSt = status === "failed" || status === "blocked";
          edgeLines.forEach(function (e) {
            if (e.to !== n.id) return;
            e.line.material.opacity = failedSt ? 0.55 : 0.85;
            e.line.material.emissive.setHex(failedSt ? 0x8a4a3e : 0x5f9a76);
            e.line.material.emissiveIntensity = failedSt ? 0.7 : 1.0;
          });
          if (ring) { ring.material.color.setHex(failedSt ? 0xc07a6a : status === "skipped" ? 0x8b938c : 0x7fae7a); ring.material.opacity = 0.8; }
          if (c) {
            setCharacterState(c, failedSt ? "failed" : status === "skipped" ? "idle" : "completed", self.transitions, self.reduced);
            if (failedSt && s.error) showBubble(c, String(s.error).slice(0, 170), "error");
            else if (!failedSt) hideBubble(c);
          }
        } else {
          if (ring) { ring.material.color.setHex(0x8fae97); ring.material.opacity = 0.35; }
          if (c && c.state !== "idle") setCharacterState(c, "idle", self.transitions, self.reduced);
        }
      });
    }
    function sendPacket(edge) {
      var pk = makePacket(THREE, stage, 0xd9e6c3, self.reduced);
      self.packets.push({ packet: pk, curve: edge.curve, t: 0, dur: self.reduced ? 0.05 : 0.9, edge: edge, done: false });
    }
    self.debug = function () {
      var states = {};
      Object.keys(chars).forEach(function (id) { states[id] = chars[id].state; });
      Object.keys(props).forEach(function (id) { states[id] = "prop"; });
      return {
        mode: "workflow", playing: self.playing, clock: Math.round(self.clock * 1000) / 1000,
        states: states,
        packets: self.packets.filter(function (p) { return !p.done; }).map(function (p) { return { from: p.edge.from, to: p.edge.to }; }),
        edges: edgeLines.map(function (e) { return { from: e.from, to: e.to, opacity: e.line.material.opacity }; }),
        transitions: self.transitions.slice(-30), finalStatus: self.finalStatus
      };
    };
    self.tick = function (t, dt) {
      if (self.playing) {
        self.clock += dt / self.duration * (self.reduced ? 2.2 : 1);
        if (self.clock >= 1) { self.clock = 1; setPlaying(false); }
      }
      applyClock(false);
      for (var i = self.packets.length - 1; i >= 0; i--) {
        var p = self.packets[i];
        p.t += dt;
        var k = clamp(p.t / p.dur, 0, 1);
        var at = p.curve.getPoint(k);
        p.packet.update(at, t);
        if (k >= 1 && !p.done) {
          p.done = true;
          if (!self.reduced) self.bursts.push(makeBurst(THREE, stage, at.clone(), 0xd9e6c3));
          p.packet.dispose();
          self.packets.splice(i, 1);
        }
      }
      for (var bi = self.bursts.length - 1; bi >= 0; bi--) {
        if (!self.bursts[bi].tick(dt, stage.camera)) { self.bursts[bi].dispose(); self.bursts.splice(bi, 1); }
      }
      // active edges breathe with light while data is flowing through them
      if (!self.reduced) {
        for (var ei = 0; ei < edgeLines.length; ei++) {
          var ed = edgeLines[ei];
          if (!ed.active) continue;
          var s2 = Math.sin(t * 5 + ei) * 0.5 + 0.5;
          ed.line.material.emissiveIntensity = 0.9 + s2 * 0.7;
          ed.line.material.opacity = 0.8 + s2 * 0.18;
        }
      }
      // prop glow subtly pulses so static nodes still feel alive
      if (!self.reduced) {
        Object.keys(props).forEach(function (id, i2) {
          var gl = props[id].glow || [];
          for (var gi = 0; gi < gl.length; gi++) {
            var mm = gl[gi];
            if (mm.emissiveIntensity != null) mm.emissiveIntensity = 0.6 + (Math.sin(t * 1.6 + i2 + gi) * 0.5 + 0.5) * 0.5;
            else if (mm.opacity != null) mm.opacity = 0.35 + (Math.sin(t * 1.6 + i2 + gi) * 0.5 + 0.5) * 0.3;
          }
          var rg = props[id].ring;
          if (rg && rg.material.opacity < 0.6) rg.scale.setScalar(1 + Math.sin(t * 1.4 + i2) * 0.03);
        });
      }
      entities.forEach(function (c) { poseCharacter(c, t, self.reduced, dt); });
    };
    self.dispose = function () {
      self.disposed = true;
      self.packets.forEach(function (p) { try { p.packet.dispose(); } catch (e) {} });
      self.bursts.forEach(function (b) { try { b.dispose(); } catch (e) {} });
    };
    self.entities = entities;
    // initial state: settled end positions when not autoplaying
    if (opts.autoplay) { self.replay(); } else { self.clock = 1; applyClock(true); }
    return self;
  }

  /* ---------------- mounting / lifecycle ---------------- */
  var active = { collab: null, workflow: null };
  function disposeStage(stage) {
    try { if (stage.renderer) { stage.renderer.dispose(); if (stage.renderer.domElement && stage.renderer.domElement.parentNode) stage.renderer.domElement.parentNode.removeChild(stage.renderer.domElement); } } catch (e) {}
  }
  function runLoop(ctrl, stage) {
    var last = performance.now(), raf = 0;
    function frame(now) {
      if (ctrl.disposed || !stage.host.isConnected) { ctrl.dispose(); disposeStage(stage); return; }
      var dt = Math.min((now - last) / 1000, 0.05); last = now;
      var t = now / 1000;
      stage.resize(); stage.applyCam();
      if (stage.ambience) stage.ambience(t, dt, !!ctrl.reduced);
      ctrl.tick(t, dt);
      stage.renderer.render(stage.scene, stage.camera);
      positionBubbles(stage, ctrl.list || (ctrl.mode === "workflow" ? [] : []));
      raf = requestAnimationFrame(frame);
    }
    raf = requestAnimationFrame(frame);
    ctrl._raf = raf;
  }
  function controlsBar(host, ctrl, kindLabel, noteSuffix) {
    var bar = document.createElement("div");
    bar.className = "sim3d-controls";
    var playBtn = document.createElement("button"); playBtn.type = "button"; playBtn.className = "btn subtle sim3d-btn"; playBtn.textContent = "▶ Play";
    var stepBtn = document.createElement("button"); stepBtn.type = "button"; stepBtn.className = "btn subtle sim3d-btn"; stepBtn.textContent = "Step →";
    var replayBtn = document.createElement("button"); replayBtn.type = "button"; replayBtn.className = "btn subtle sim3d-btn"; replayBtn.textContent = "↺ Replay";
    var motionBtn = document.createElement("button"); motionBtn.type = "button"; motionBtn.className = "btn subtle sim3d-btn";
    function sync() {
      playBtn.textContent = ctrl.playing ? "⏸ Pause" : "▶ Play";
      motionBtn.textContent = ctrl.reduced ? "Motion: reduced" : "Motion: full";
    }
    playBtn.addEventListener("click", function () { ctrl.playing ? ctrl.pause() : ctrl.play(); sync(); });
    stepBtn.addEventListener("click", function () { ctrl.step(); sync(); });
    replayBtn.addEventListener("click", function () { ctrl.replay(); sync(); });
    motionBtn.addEventListener("click", function () { ctrl.reduced = !ctrl.reduced; sync(); });
    ctrl.onState = function () { sync(); };
    sync();
    if (ctrl.demo) {
      var chip = document.createElement("span");
      chip.className = "sim3d-demo-chip";
      chip.textContent = "SIMULATED DEMONSTRATION";
      bar.appendChild(chip);
    }
    bar.appendChild(playBtn); bar.appendChild(stepBtn); bar.appendChild(replayBtn); bar.appendChild(motionBtn);
    var note = document.createElement("span"); note.className = "sim3d-note";
    note.textContent = kindLabel + " — drag to orbit, scroll to zoom. " + (noteSuffix || "All motion follows recorded execution events.");
    bar.appendChild(note);
    return bar;
  }

  window.ABScene = {
    renderCollab: function (host, messages, opts) {
      if (!host) return null;
      opts = opts || {};
      var variant = opts.variant === "dash" ? "dash" : "collab";
      var demo = !!opts.demo;
      var effective = demo ? DEMO_MESSAGES : (messages || []);
      return ensureThree().then(function (THREE) {
        ensureCss();
        var existing = active.collab;
        if (existing && !existing.disposed && existing.stage && existing.stage.host === host &&
            existing.variant === variant && !!existing.demo === demo && existing.participantsKey === participantsKey(effective)) {
          existing.syncMessages(effective);
          return existing;
        }
        if (existing) { existing.dispose(); disposeStage(existing.stage); }
        var stage = createStage(host, THREE, variant === "dash" ? "dash" : null);
        var built = buildCollab(THREE, stage, effective, variant);
        var ctrl = CollabController(THREE, stage, built, { messages: effective, live: opts.live, demo: demo, reduced: opts.reduced });
        ctrl.participantsKey = participantsKey(effective);
        ctrl.variant = variant;
        ctrl.demo = demo;
        ctrl.stage = stage;
        var bar = controlsBar(host, ctrl,
          demo ? DEMO_TITLE : (variant === "dash" ? "Dashboard collaboration stage" : "Live A2A replay"),
          demo ? "Labelled simulation — not a live execution. Run any task to switch to recorded events." : undefined);
        host.insertBefore(bar, host.firstChild);
        active.collab = ctrl;
        runLoop(ctrl, stage);
        return ctrl;
      }).catch(function () { return null; });
    },
    syncCollab: function (messages, opts) {
      var ctrl = active.collab;
      if (!ctrl || ctrl.disposed) return null;
      var variant = opts && opts.variant === "dash" ? "dash" : "collab";
      var demo = !!(opts && opts.demo);
      var effective = demo ? DEMO_MESSAGES : (messages || []);
      if (participantsKey(effective) !== ctrl.participantsKey || variant !== (ctrl.variant || "collab") || demo !== !!ctrl.demo) {
        var host = ctrl.stage.host;
        return window.ABScene.renderCollab(host, messages, opts);
      }
      ctrl.live = !!(opts && opts.live) || ctrl.live;
      ctrl.syncMessages(effective);
      return ctrl;
    },
    renderWorkflow: function (host, data, opts) {
      if (!host) return null;
      opts = opts || {};
      return ensureThree().then(function (THREE) {
        ensureCss();
        var existing = active.workflow;
        if (existing) { existing.dispose(); disposeStage(existing.stage); }
        var stage = createStage(host, THREE);
        var ctrl = WorkflowController(THREE, stage, data || {}, { autoplay: opts.autoplay, reduced: opts.reduced });
        ctrl.stage = stage;
        // unified entity list for bubble positioning
        ctrl.list = [];
        stage.scene.traverse(function () {});
        var bar = controlsBar(host, ctrl, "Workflow replay");
        host.insertBefore(bar, host.firstChild);
        active.workflow = ctrl;
        ctrl.list = ctrl.entities || [];
        runLoop(ctrl, stage);
        return ctrl;
      }).catch(function () { return null; });
    },
    debug: function () {
      var c = active.collab && !active.collab.disposed ? active.collab : (active.workflow && !active.workflow.disposed ? active.workflow : null);
      return c ? c.debug() : null;
    },
    debugAll: function () {
      return {
        collab: active.collab && !active.collab.disposed ? active.collab.debug() : null,
        workflow: active.workflow && !active.workflow.disposed ? active.workflow.debug() : null
      };
    },
    demoMessages: function () {
      return DEMO_MESSAGES.map(function (m) { return Object.assign({}, m); });
    },
    demoTitle: DEMO_TITLE,
    disposeAll: function () {
      ["collab", "workflow"].forEach(function (k) {
        var c = active[k];
        if (c) { c.dispose(); disposeStage(c.stage); active[k] = null; }
      });
    }
  };
  function participantsKey(messages) {
    var seen = {}, parts = [];
    (messages || []).forEach(function (m) {
      [m.sender, m.recipient].forEach(function (n) {
        n = String(n || "");
        if (n && !SYSTEM_NAMES[n] && !seen[n]) { seen[n] = 1; parts.push(n); }
      });
    });
    return parts.sort().join("|");
  }
})();
