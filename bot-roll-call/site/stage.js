// The 3D line-up: hovering bots in a dark studio, lit by softboxes, over a polished floor.
import * as THREE from "./vendor/three.module.min.js";
import { RoundedBoxGeometry } from "./vendor/RoundedBoxGeometry.js";
import { Reflector } from "./vendor/Reflector.js";

const EMBER = new THREE.Color("#ff5a1a"), WARM = new THREE.Color("#fff1dc"), OFF = new THREE.Color("#0b0b0c");
const GAP = 1.75, RISE = 3.15;
const ease = (from, to, rate, dt) => from + (to - from) * (1 - Math.exp(-rate * dt));

// A studio made of light panels, baked once into the reflections on the shells.
function studio(renderer) {
  const s = new THREE.Scene();
  const panel = (w, h, x, y, z, power) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(power, power * .95, power * .88), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m);
  };
  panel(9, 1.2, 0, 8, 2, 9); panel(1, 9, -9, 2, 1, 6); panel(1, 9, 9, 2, 1, 6); panel(12, .5, 0, 3, -9, 5);
  const pm = new THREE.PMREMGenerator(renderer), tex = pm.fromScene(s, .03).texture;
  pm.dispose();
  return tex;
}

function parts() {
  const v = (x, y) => new THREE.Vector2(x, y);
  const body = new THREE.LatheGeometry(new THREE.SplineCurve([v(.001, -.62), v(.13, -.58), v(.27, -.36), v(.39, -.02), v(.42, .2), v(.33, .4), v(.14, .47), v(.001, .47)]).getPoints(40), 48);
  return {
    body, head: new RoundedBoxGeometry(.92, .68, .7, 8, .27), visor: new RoundedBoxGeometry(.74, .42, .2, 8, .1),
    eye: new THREE.CapsuleGeometry(.05, .07, 6, 16), arm: new THREE.CapsuleGeometry(.075, .34, 8, 20),
    ear: new THREE.CylinderGeometry(.13, .13, .07, 32), ring: new THREE.TorusGeometry(.2, .018, 12, 48),
    shell: new THREE.MeshPhysicalMaterial({ color: "#e9e3d9", roughness: .32, clearcoat: 1, clearcoatRoughness: .08 }),
    dark: new THREE.MeshPhysicalMaterial({ color: "#08080a", roughness: .12, clearcoat: 1, clearcoatRoughness: .03 }),
  };
}

function makeBot(P) {
  const root = new THREE.Group(), lean = new THREE.Group(), head = new THREE.Group();
  const lamp = new THREE.MeshBasicMaterial({ color: OFF.clone(), toneMapped: false });
  const add = (to, geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); to.add(m); return m; };
  add(lean, P.body, P.shell);
  add(lean, P.ring, lamp, 0, -.5, 0).rotation.x = Math.PI / 2;
  const arms = [-1, 1].map(side => {
    const a = new THREE.Group(); a.position.set(side * .47, .22, 0); add(a, P.arm, P.shell, 0, -.24, 0); a.rotation.z = side * .14; lean.add(a); return a;
  });
  add(head, P.head, P.shell);
  add(head, P.visor, P.dark, 0, -.01, .28);
  for (const side of [-1, 1]) add(head, P.ear, P.dark, side * .47, 0, 0).rotation.z = Math.PI / 2;
  const eyes = [-1, 1].map(side => add(head, P.eye, lamp, side * .16, 0, .39));
  head.position.y = .86; lean.add(head); root.add(lean);
  return { root, lean, head, arms, eyes, lamp, glow: OFF.clone(), state: "sleep", hop: 0, open: 0, droop: 1, raise: 0, look: new THREE.Vector2(), blink: 2 + Math.random() * 4 };
}

export function createStage(canvas, labelBox, still, onPick) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#0a0a0b");
  scene.fog = new THREE.Fog("#0a0a0b", 20, 50);
  scene.environment = studio(renderer);
  scene.environmentIntensity = .22;
  const camera = new THREE.PerspectiveCamera(28, 1, .1, 120);

  const key = new THREE.SpotLight("#fff0dc", 0, 0, .2, .75, 0);
  key.position.set(0, 9, 7);
  const rim = new THREE.DirectionalLight("#ffd9bd", 1.3); rim.position.set(-4, 5, -7);
  scene.add(key, key.target, rim);

  const mirror = new Reflector(new THREE.PlaneGeometry(90, 60), { textureWidth: 1024, textureHeight: 512, color: 0x4a4a4a });
  mirror.rotation.x = -Math.PI / 2;
  // A smoked layer on top of the mirror keeps the reflection dark and lets it fade into the page.
  const smoke = new THREE.Mesh(new THREE.PlaneGeometry(90, 60), new THREE.MeshBasicMaterial({ color: "#0a0a0b", transparent: true, opacity: .8, toneMapped: false, fog: false }));
  smoke.rotation.x = -Math.PI / 2;
  scene.add(mirror, smoke);

  const P = parts(), pointer = new THREE.Vector2(0, 0), hitBox = new THREE.SphereGeometry(.95, 8, 8), unseen = new THREE.MeshBasicMaterial({ visible: false });
  const camAt = new THREE.Vector3(0, 0, 20), camLook = new THREE.Vector3(), wantAt = new THREE.Vector3(), wantLook = new THREE.Vector3(), tmp = new THREE.Vector3();
  let bots = [], labels = [], W = 1, H = 1, focus = -1, close = false, dist = 20, midY = 0, dirty = true, light = 0, showLight = 0;

  function layout() {
    const n = bots.length; if (!n) return;
    const a = W / H, cols = Math.min(n, a > 1.9 ? n : a > 1 ? Math.ceil(n / 2) : Math.min(3, n)), rows = Math.ceil(n / cols);
    bots.forEach((b, i) => {
      const row = Math.floor(i / cols), inRow = Math.min(cols, n - row * cols), x = (i % cols - (inRow - 1) / 2) * GAP;
      b.home = new THREE.Vector3(x, (rows - 1 - row) * RISE, -(Math.abs(x) ** 1.6) * .09);
      b.root.position.copy(b.home); b.root.rotation.y = -x * .045;
    });
    const tall = rows * RISE + .9, wide = cols * GAP + .7, half = Math.tan(camera.fov * Math.PI / 360);
    dist = Math.max(tall / 2 / half, wide / 2 / half / a) + 1.2;
    midY = (rows - 1) * RISE / 2 - (rows === 1 ? .4 : .15);
    mirror.position.y = -1.22; smoke.position.y = -1.215;
    key.angle = .13; dirty = true;
    aim(); camAt.copy(wantAt); camLook.copy(wantLook);
  }

  function aim() {
    wantAt.set(0, midY + dist * .07, dist); wantLook.set(0, midY, 0);
    if (focus < 0 || still.matches) return;
    const b = bots[focus], pull = close ? .5 : .1;
    wantLook.lerp(tmp.copy(b.home).setY(b.home.y + .25), close ? .85 : .16);
    wantAt.lerp(tmp.set(b.home.x, b.home.y + .5, b.home.z), pull);
  }

  function setTeam(names) {
    bots.forEach(b => { scene.remove(b.root); b.lamp.dispose(); });
    bots = names.map((_, i) => { const b = makeBot(P), hit = new THREE.Mesh(hitBox, unseen); hit.position.y = .3; hit.userData.i = i; b.hit = hit; b.root.add(hit); scene.add(b.root); return b; });
    labels = names.map((name, i) => { const el = document.createElement("button"); el.type = "button"; el.textContent = name; el.addEventListener("click", () => onPick(i)); return el; });
    labelBox.replaceChildren(...labels);
    focus = -1; close = false; layout();
  }

  function resize() {
    W = canvas.clientWidth || 1; H = canvas.clientHeight || 1;
    renderer.setPixelRatio(Math.min(devicePixelRatio, W < 700 ? 1.75 : 2));
    renderer.setSize(W, H, false);
    camera.aspect = W / H; camera.updateProjectionMatrix(); layout();
  }

  const ray = new THREE.Raycaster();
  const at = e => { const r = canvas.getBoundingClientRect(); return new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2); };
  const pick = e => { ray.setFromCamera(at(e), camera); const h = ray.intersectObjects(bots.map(b => b.hit))[0]; return h ? h.object.userData.i : -1; };
  addEventListener("pointermove", e => pointer.copy(at(e)), { passive: true });
  canvas.addEventListener("pointermove", e => { canvas.style.cursor = pick(e) < 0 ? "" : "pointer"; });
  canvas.addEventListener("click", e => { const i = pick(e); if (i >= 0) onPick(i); });

  function step(t, dt) {
    const calm = still.matches;
    aim();
    camAt.lerp(wantAt, 1 - Math.exp(-(calm ? 60 : 2.6) * dt)); camLook.lerp(wantLook, 1 - Math.exp(-(calm ? 60 : 3) * dt));
    camera.position.copy(camAt); if (!calm) { camera.position.x += pointer.x * .5; camera.position.y += pointer.y * .2; }
    camera.lookAt(camLook);
    showLight = ease(showLight, light, 2.5, dt); scene.environmentIntensity = .22 + showLight * 1.25;
    const f = bots[focus];
    key.intensity = ease(key.intensity, f ? 5.5 : 0, 5, dt);
    if (f) { key.target.position.lerp(tmp.copy(f.home).setY(f.home.y + .3), 1 - Math.exp(-9 * dt)); key.position.set(key.target.position.x * .8, f.home.y + 9, 7); }

    bots.forEach((b, i) => {
      const awake = b.state === "here" || b.state === "ask", rate = calm ? 80 : 7;
      b.droop = ease(b.droop, awake ? 0 : 1, rate, dt); b.open = ease(b.open, awake ? 1 : b.state === "stuck" ? .12 : .02, calm ? 80 : 11, dt);
      b.raise = ease(b.raise, b.state === "ask" ? 1 : 0, rate, dt); b.hop = Math.max(0, b.hop - dt * 1.7);
      b.glow.lerp(b.state === "here" ? WARM : b.state === "sleep" ? OFF : EMBER, 1 - Math.exp(-rate * dt));
      b.lamp.color.copy(b.glow); if (b.state === "stuck" && !calm) b.lamp.color.multiplyScalar(.45 + .4 * Math.sin(t * 2.4));
      const jump = Math.sin(b.hop * Math.PI) * .34, bob = calm ? 0 : Math.sin(t * 1.3 + i * 1.7) * .035 * (1 - b.droop * .7);
      b.root.position.y = b.home.y + jump + bob - b.droop * .08;
      tmp.copy(b.home).project(camera);
      b.look.x = ease(b.look.x, awake && !calm ? THREE.MathUtils.clamp((pointer.x - tmp.x) * .7, -.6, .6) : 0, 5, dt);
      b.look.y = ease(b.look.y, awake && !calm ? THREE.MathUtils.clamp((tmp.y - pointer.y) * .35, -.28, .28) : 0, 5, dt);
      b.head.rotation.set(b.droop * .42 + b.look.y, b.look.x, b.state === "stuck" ? .13 * b.droop : 0);
      b.lean.rotation.x = b.droop * .07;
      b.arms[0].rotation.z = -.14 - b.hop * .5;
      b.arms[1].rotation.z = .14 + b.hop * .5 + b.raise * (2.55 + (calm ? 0 : Math.sin(t * 5) * .14));
      b.blink -= dt; if (b.blink < -.12) b.blink = 2.5 + Math.random() * 4;
      const lid = b.open * (b.blink < 0 && !calm ? .1 : 1);
      b.eyes.forEach(e => e.scale.set(1, Math.max(.06, lid), .4));
    });
    camera.updateMatrixWorld();
    labels.forEach((el, i) => {
      const b = bots[i]; tmp.set(b.home.x, b.home.y - .82, b.home.z + .3).project(camera);
      el.style.transform = `translate(${((tmp.x + 1) / 2 * W).toFixed(1)}px, ${((1 - tmp.y) / 2 * H).toFixed(1)}px) translateX(-50%)`;
    });
  }

  let last = 0, seen = true, time = 0;
  const watch = new IntersectionObserver(e => { seen = e[e.length - 1].isIntersecting; }); watch.observe(canvas);
  const sizes = new ResizeObserver(resize); sizes.observe(canvas);
  still.addEventListener?.("change", () => { dirty = true; });
  renderer.setAnimationLoop(now => {
    const dt = Math.min(.05, (now - last) / 1000 || .016); last = now;
    if (!seen || document.hidden || (still.matches && !dirty)) return; // no work off screen
    if (still.matches) { for (let k = 0; k < 30; k++) step(0, .05); dirty = false; } else step(time += dt, dt);
    renderer.render(scene, camera);
  });
  resize();

  const set = (i, s) => { bots[i].state = s; labels[i].dataset.s = s; dirty = true; };
  return {
    setTeam,
    sleep() { light = 0; focus = -1; close = false; bots.forEach((_, i) => set(i, "sleep")); },
    focus(i, near = false) { focus = i; close = near; dirty = true; if (i < 0) light = 1; },
    answer(i, s, settled) { if (!settled && s !== "stuck" && !still.matches) bots[i].hop = 1; set(i, s); },
  };
}
