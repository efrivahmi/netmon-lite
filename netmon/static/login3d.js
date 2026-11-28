// Latar halaman login: diorama jaringan kampus 3D — perangkat jaringan sungguhan yang saling tersambung node ke node:
// Internet -> ONT (2 ISP) -> router -> core switch -> server / switch distribusi -> access point, PC, printer, CCTV -> HP & laptop (Wi-Fi).
// Paket data berjalan dari satu perangkat ke perangkat berikutnya. three.js r160 disimpan lokal karena CSP hanya mengizinkan skrip sendiri.
import * as THREE from './three.module.min.js';

// nama ISP dari [branding] netmon.conf (GET /api/brand); bila gagal pakai nama umum
const BR = await fetch('/api/brand').then(r => r.json()).catch(() => ({isps: []}));
const ISP1 = (BR.isps[0] || {}).label || 'ISP 1', ISP2 = (BR.isps[1] || {}).label || 'ISP 2';

const canvas = document.getElementById('net3d');
const loginEl = document.getElementById('login');
const reduce = matchMedia('(prefers-reduced-motion: reduce)');

let renderer, scene, camera, net, hemi, sun, grid, cloud, running = false, raf = 0, t0 = performance.now(), last = 0;
const mouse = {x: 0, y: 0, tx: 0, ty: 0};
const M = {};            // material bersama (warnanya mengikuti tema)
const labels = [];       // sprite nama perangkat
let paths = [], pkts = [], pktGeo, pktPos, pktCol, pktColors = [];
// Tur alur data: satu paket utama berjalan Internet -> ONT -> Router -> Core switch -> Switch -> Access Point -> HP,
// kamera mengikutinya dan tiap perangkat dijelaskan; selesai -> tampilan ringkas semua jaringan 10 detik -> ulang.
const STOPS = [
  ['inet', 'Internet', 'Data dari server di internet (YouTube, Google, Zoom) dikirim lewat jaringan ISP.'],
  ['ont1', 'ONT ' + ISP1, 'Sinyal cahaya dari kabel serat optik diubah menjadi kabel LAN (' + ISP2 + ' di ONT sebelahnya).'],
  ['rt', 'Router MikroTik', 'Memilih jalur ISP, memeriksa firewall & blokir situs, mengatur antrean dan login HotSpot.'],
  ['core', 'Core switch', 'Memisahkan lalu lintas per VLAN: kantor, HotSpot, dan server.'],
  ['s2', 'Switch lantai', 'Meneruskan data ke ruangan atau lantai tujuan.'],
  ['ap2', 'Access Point', 'Memancarkan data lewat Wi-Fi ke perangkat di sekitarnya.'],
  ['ap2c0', 'HP pengguna', 'Data sampai: video, chat, atau halaman web tampil di layar pengguna.'],
];
const DWELL = 1.7, SPEED = 4.2, OVERVIEW = 10;
const flowEl = document.getElementById('flow');
let tour = null, tourPath = null, tourStopL = [], nodesRef = null, hero, heroGlow, trailGeo, trailPos, trailCol, trail = [];
const OV = {pos: new THREE.Vector3(), look: new THREE.Vector3(0, 0, -1.6)}, camLook = new THREE.Vector3(0, 0, -1.6), tmpV = new THREE.Vector3();

let seed = 20261126;
const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
const css = (n, f) => { const v = getComputedStyle(document.documentElement).getPropertyValue(n).trim(); try { return new THREE.Color(v || f); } catch (_) { return new THREE.Color(f); } };
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; };
const V = (x, y, z) => new THREE.Vector3(x, y, z);

// ---------- bahan ----------
function materials() {
  M.body = new THREE.MeshStandardMaterial({roughness: 0.55, metalness: 0.15});
  M.white = new THREE.MeshStandardMaterial({roughness: 0.4, metalness: 0.05});
  M.dark = new THREE.MeshStandardMaterial({roughness: 0.7, metalness: 0.2});
  M.router = new THREE.MeshStandardMaterial({roughness: 0.45, metalness: 0.2});
  M.screen = new THREE.MeshBasicMaterial();
  M.port = new THREE.MeshBasicMaterial();
  M.ledG = new THREE.MeshBasicMaterial({transparent: true});
  M.ledO = new THREE.MeshBasicMaterial({transparent: true});
  M.edge = new THREE.LineBasicMaterial({transparent: true});
  M.cable = new THREE.LineBasicMaterial({transparent: true, depthWrite: false});
  M.uplink = new THREE.LineBasicMaterial({transparent: true, depthWrite: false});
  M.wifi = new THREE.LineDashedMaterial({transparent: true, depthWrite: false, dashSize: 0.22, gapSize: 0.18});
  M.cloud = new THREE.MeshBasicMaterial({wireframe: true, transparent: true});
  M.ring = new THREE.MeshBasicMaterial({transparent: true, side: THREE.DoubleSide, depthWrite: false});
}

const box = (w, h, d, mat, x = 0, y = 0, z = 0, edges = true) => {
  const g = new THREE.BoxGeometry(w, h, d), m = new THREE.Mesh(g, mat); m.position.set(x, y, z);
  if (edges) m.add(new THREE.LineSegments(new THREE.EdgesGeometry(g), M.edge));
  return m;
};
const cyl = (rt, rb, h, mat, seg = 20) => new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), mat);
const led = (x, y, z, mat = M.ledG, r = 0.035) => { const m = new THREE.Mesh(new THREE.SphereGeometry(r, 8, 6), mat); m.position.set(x, y, z); return m; };

// ---------- model perangkat (alas di y=0) ----------
const DEV = {
  router() {
    const g = new THREE.Group();
    g.add(box(1.7, 0.36, 1.0, M.router, 0, 0.18, 0));
    for (let i = 0; i < 6; i++) g.add(led(-0.6 + i * 0.16, 0.24, 0.51, i % 3 ? M.ledG : M.ledO));
    for (const x of [-0.65, 0, 0.65]) { const a = cyl(0.03, 0.04, 0.9, M.dark, 8); a.position.set(x, 0.8, -0.42); a.rotation.z = x * 0.25; g.add(a); }
    return g;
  },
  ont() {
    const g = new THREE.Group(); g.add(box(0.8, 0.2, 0.55, M.white, 0, 0.1, 0));
    g.add(led(-0.2, 0.14, 0.28), led(0, 0.14, 0.28), led(0.2, 0.14, 0.28, M.ledO));
    const a = cyl(0.025, 0.03, 0.5, M.dark, 8); a.position.set(0.3, 0.45, -0.2); g.add(a); return g;
  },
  sw(w = 2.0) {
    const g = new THREE.Group(); g.add(box(w, 0.24, 0.8, M.body, 0, 0.12, 0));
    const n = Math.round(w / 0.16);
    for (let i = 0; i < n; i++) {
      const x = -w / 2 + 0.16 + i * ((w - 0.32) / (n - 1));
      g.add(box(0.1, 0.07, 0.02, M.port, x, 0.13, 0.41, false));
      if (i % 2 === 0) g.add(led(x, 0.2, 0.41, i % 4 ? M.ledG : M.ledO, 0.022));
    }
    return g;
  },
  server() {
    const g = new THREE.Group(); g.add(box(1.0, 2.1, 0.95, M.dark, 0, 1.05, 0));
    for (let i = 0; i < 5; i++) { g.add(box(0.86, 0.26, 0.02, M.body, 0, 0.3 + i * 0.38, 0.48, false)); g.add(led(0.32, 0.3 + i * 0.38, 0.5, i === 2 ? M.ledO : M.ledG, 0.03)); }
    return g;
  },
  ap() {
    const g = new THREE.Group(); const pole = cyl(0.04, 0.04, 1.4, M.dark, 8); pole.position.y = 0.7; g.add(pole);
    const d = cyl(0.46, 0.5, 0.12, M.white, 28); d.position.y = 1.46; g.add(d);
    g.add(led(0, 1.53, 0, M.ledG, 0.06));
    for (const r of [0.75, 1.05]) {  // gelombang Wi-Fi
      const ring = new THREE.Mesh(new THREE.RingGeometry(r, r + 0.035, 40, 1, Math.PI * 0.15, Math.PI * 0.7), M.ring);
      ring.position.set(0, 1.56, 0); ring.rotation.x = -Math.PI / 2; g.add(ring);
    }
    return g;
  },
  pc() {
    const g = new THREE.Group(); g.add(box(0.95, 0.62, 0.05, M.dark, 0, 0.62, 0)); g.add(box(0.85, 0.52, 0.01, M.screen, 0, 0.62, 0.03, false));
    g.add(box(0.08, 0.3, 0.08, M.dark, 0, 0.16, -0.02, false)); g.add(box(0.4, 0.03, 0.28, M.dark, 0, 0.015, 0, false));
    g.add(box(0.35, 0.75, 0.7, M.body, 0.8, 0.375, -0.05)); return g;
  },
  laptop() {
    const g = new THREE.Group(); g.add(box(0.7, 0.04, 0.48, M.body, 0, 0.02, 0));
    const s = new THREE.Group(); s.add(box(0.7, 0.46, 0.03, M.body, 0, 0.23, 0)); s.add(box(0.62, 0.38, 0.01, M.screen, 0, 0.23, 0.02, false));
    s.position.set(0, 0.04, -0.24); s.rotation.x = -0.28; g.add(s); return g;
  },
  phone() {
    const g = new THREE.Group(); const p = new THREE.Group();
    p.add(box(0.24, 0.46, 0.035, M.dark, 0, 0.23, 0)); p.add(box(0.2, 0.38, 0.01, M.screen, 0, 0.24, 0.02, false));
    p.rotation.x = -0.35; g.add(p); return g;
  },
  cctv() {
    const g = new THREE.Group(); const pole = cyl(0.035, 0.035, 1.1, M.dark, 8); pole.position.y = 0.55; g.add(pole);
    const b = cyl(0.13, 0.13, 0.55, M.white, 16); b.rotation.x = Math.PI / 2 - 0.35; b.position.set(0, 1.12, 0.18); g.add(b);
    g.add(led(0, 1.04, 0.45, M.ledO, 0.04)); return g;
  },
  printer() {
    const g = new THREE.Group(); g.add(box(0.85, 0.38, 0.62, M.white, 0, 0.19, 0)); g.add(box(0.6, 0.02, 0.35, M.white, 0, 0.42, -0.1, false));
    g.add(box(0.5, 0.03, 0.03, M.dark, 0, 0.28, 0.32, false)); g.add(led(0.3, 0.33, 0.32)); return g;
  },
  internet() {
    const g = new THREE.Group(); cloud = new THREE.Mesh(new THREE.IcosahedronGeometry(1.05, 1), M.cloud); cloud.position.y = 1.1; g.add(cloud); return g;
  },
};
const HEIGHT = {router: 0.36, ont: 0.2, sw: 0.24, server: 2.1, ap: 1.5, pc: 0.75, laptop: 0.3, phone: 0.45, cctv: 1.2, printer: 0.42, internet: 2.15};

// ---------- label nama perangkat ----------
function label(text) {
  const c = document.createElement('canvas'), fs = 44, x = c.getContext('2d');
  x.font = `600 ${fs}px Inter, "Segoe UI", system-ui, sans-serif`;
  c.width = Math.ceil(x.measureText(text).width) + 40; c.height = fs + 28;
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({map: tex, transparent: true, depthWrite: false, depthTest: false}));
  sp.scale.set(c.width / c.height * 0.44, 0.44, 1); sp.renderOrder = 10; sp.userData = {c, text, fs, tex, base: sp.scale.clone()}; labels.push(sp); return sp;
}
function drawLabels() {
  const dark = isDark(), fg = dark ? '#e8ecf3' : '#1b2330', bg = dark ? 'rgba(15,21,32,.80)' : 'rgba(255,255,255,.90)', br = dark ? 'rgba(91,143,249,.5)' : 'rgba(47,111,237,.35)';
  for (const sp of labels) {
    const {c, text, fs, tex} = sp.userData, x = c.getContext('2d'), r = c.height / 2 - 3;
    x.clearRect(0, 0, c.width, c.height);
    x.beginPath(); x.moveTo(3 + r, 3); x.arcTo(c.width - 3, 3, c.width - 3, c.height - 3, r); x.arcTo(c.width - 3, c.height - 3, 3, c.height - 3, r);
    x.arcTo(3, c.height - 3, 3, 3, r); x.arcTo(3, 3, c.width - 3, 3, r); x.closePath();
    x.fillStyle = bg; x.fill(); x.lineWidth = 3; x.strokeStyle = br; x.stroke();
    x.font = `600 ${fs}px Inter, "Segoe UI", system-ui, sans-serif`; x.fillStyle = fg; x.textBaseline = 'middle'; x.textAlign = 'center';
    x.fillText(text, c.width / 2, c.height / 2 + 2); tex.needsUpdate = true;
  }
}

// ---------- topologi kampus ----------
function build() {
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(38, 1, 0.1, 300);
  hemi = new THREE.HemisphereLight(0xffffff, 0x445066, 1.1); scene.add(hemi);
  sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(6, 14, 9); scene.add(sun);
  materials();
  net = new THREE.Group(); scene.add(net);

  const nodes = {};
  const put = (id, kind, x, z, opt = {}) => {
    const g = DEV[kind](opt.w); g.position.set(x, 0, z); if (opt.ry) g.rotation.y = opt.ry; net.add(g);
    if (opt.label) { const l = label(opt.label); l.position.set(x, HEIGHT[kind] + 0.5, z); net.add(l); }
    const py = kind === 'ap' ? 1.4 : kind === 'cctv' ? 1.0 : kind === 'internet' ? 1.1 : Math.min(HEIGHT[kind], 0.3) * 0.6;
    return (nodes[id] = {id, kind, g, port: V(x, py, z), parent: opt.parent || null});
  };
  put('inet', 'internet', 0, -12.2, {label: 'Internet'});
  put('ont1', 'ont', -2.6, -8.8, {label: 'ONT ' + ISP1});
  put('ont2', 'ont', 2.6, -8.8, {label: 'ONT ' + ISP2});
  put('rt', 'router', 0, -5.6, {label: 'Router'});
  put('core', 'sw', 0, -2.0, {w: 2.4, label: 'Core switch', parent: 'rt'});
  put('srv1', 'server', -6.0, -2.8, {label: 'Server', parent: 'core'});
  put('srv2', 'server', -7.4, -2.8, {parent: 'core'});
  put('s1', 'sw', -6.4, 1.8, {label: 'Switch', parent: 'core'});
  put('s2', 'sw', 0, 2.4, {label: 'Switch', parent: 'core'});
  put('s3', 'sw', 6.4, 1.8, {label: 'Switch', parent: 'core'});
  put('ap1', 'ap', -8.6, 5.0, {label: 'Access Point', parent: 's1'});
  put('pc1', 'pc', -5.6, 5.4, {label: 'PC lab', parent: 's1'});
  put('pr1', 'printer', -3.4, 4.2, {label: 'Printer', parent: 's1'});
  put('ap2', 'ap', -1.9, 6.4, {label: 'Access Point', parent: 's2'});
  put('ap3', 'ap', 2.7, 6.6, {parent: 's2'});
  put('cam1', 'cctv', 0.5, 4.4, {label: 'CCTV', parent: 's2'});
  put('ap4', 'ap', 8.4, 5.0, {label: 'Access Point', parent: 's3'});
  put('pc2', 'pc', 5.0, 5.4, {parent: 's3'});
  put('cam2', 'cctv', 9.4, 1.4, {parent: 's3'});
  for (const ap of ['ap1', 'ap2', 'ap3', 'ap4']) {  // HP & laptop yang tersambung Wi-Fi di depan tiap AP
    const c = nodes[ap].g.position, n = 4;
    for (let i = 0; i < n; i++) {
      const a = Math.PI * (0.18 + 0.64 * i / (n - 1)) + (rnd() - 0.5) * 0.2, r = 1.8 + rnd() * 0.7;
      put(`${ap}c${i}`, i % 2 ? 'laptop' : 'phone', c.x + Math.cos(a) * r, c.z + Math.sin(a) * r, {parent: ap, ry: (rnd() - 0.5) * 0.5});
    }
  }

  // ---------- kabel (menyusur lantai) & Wi-Fi (garis putus-putus) ----------
  const FY = 0.035, floor = p => V(p.x, FY, p.z);
  const segs = {cable: [], uplink: [], wifi: []};
  const hop = {};  // jalur kabel/udara dari node ke induknya (untuk paket)
  for (const n of Object.values(nodes)) {
    if (!n.parent) continue;
    const p = nodes[n.parent], a = n.port, b = p.port;
    if (p.kind === 'ap') { segs.wifi.push(a, b); hop[n.id] = [a, b]; continue; }
    const pts = [a, floor(a), floor(b), b];
    const k = n.kind === 'sw' || n.kind === 'server' ? 'uplink' : 'cable';
    segs[k].push(pts[0], pts[1], pts[1], pts[2], pts[2], pts[3]); hop[n.id] = pts;
  }
  const isp = {};
  for (const o of ['ont1', 'ont2']) {
    const a = nodes[o].port, r = nodes.rt.port, pts = [r, floor(r), floor(a), a];
    segs.uplink.push(pts[0], pts[1], pts[1], pts[2], pts[2], pts[3]); segs.wifi.push(a, nodes.inet.port);
    isp[o] = [...pts, nodes.inet.port];
  }
  const mk = (pts, mat) => { const l = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), mat); if (mat === M.wifi) l.computeLineDistances(); net.add(l); };
  mk(segs.cable, M.cable); mk(segs.uplink, M.uplink); mk(segs.wifi, M.wifi);

  // ---------- jalur paket: perangkat -> ... -> router -> ONT -> Internet (dan sebaliknya) ----------
  const leaves = Object.values(nodes).filter(n => ['phone', 'laptop', 'pc', 'printer', 'cctv', 'server'].includes(n.kind));
  for (let i = 0; i < 90; i++) {
    const pts = [];
    for (let x = leaves[Math.floor(rnd() * leaves.length)]; x.parent; x = nodes[x.parent]) pts.push(...(pts.length ? hop[x.id].slice(1) : hop[x.id]));
    pts.push(...isp[rnd() < 0.67 ? 'ont1' : 'ont2'].slice(1));
    if (rnd() < 0.5) pts.reverse();
    const L = [0]; for (let j = 1; j < pts.length; j++) L.push(L[j - 1] + pts[j].distanceTo(pts[j - 1]));
    paths.push({p: pts, L, len: L[L.length - 1]});
  }
  const N = 70;
  pktPos = new Float32Array(N * 3); pktCol = new Float32Array(N * 3);
  pktGeo = new THREE.BufferGeometry();
  pktGeo.setAttribute('position', new THREE.BufferAttribute(pktPos, 3)); pktGeo.setAttribute('color', new THREE.BufferAttribute(pktCol, 3));
  M.pkt = new THREE.PointsMaterial({size: 0.36, map: dot(), transparent: true, depthWrite: false, vertexColors: true, sizeAttenuation: true});
  const pp = new THREE.Points(pktGeo, M.pkt); pp.renderOrder = 5; net.add(pp);
  for (let i = 0; i < N; i++) pkts.push(newPkt(true));

  // jalur tur: HP di bawah AP2 -> ... -> router -> ONT ISP pertama -> Internet, lalu dibalik (arah unduh)
  nodesRef = nodes;
  { const pts = []; for (let x = nodes.ap2c0; x.parent; x = nodes[x.parent]) pts.push(...(pts.length ? hop[x.id].slice(1) : hop[x.id]));
    pts.push(...isp.ont1.slice(1)); pts.reverse();
    const L = [0]; for (let j = 1; j < pts.length; j++) L.push(L[j - 1] + pts[j].distanceTo(pts[j - 1]));
    tourPath = {p: pts, L, len: L[L.length - 1]};
    let j0 = 0; tourStopL = STOPS.map(([id]) => { const port = nodes[id].port; let j = pts.indexOf(port, j0); if (j < 0) j = j0; j0 = j; return L[j]; }); }
  const heroMat = new THREE.SpriteMaterial({map: dot(), transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending});
  hero = new THREE.Sprite(heroMat); hero.scale.setScalar(0.9); hero.renderOrder = 12; hero.visible = false; net.add(hero);
  heroGlow = new THREE.Sprite(new THREE.SpriteMaterial({map: dot(), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0}));
  heroGlow.renderOrder = 11; heroGlow.visible = false; net.add(heroGlow);
  const TN = 26; trailPos = new Float32Array(TN * 3); trailCol = new Float32Array(TN * 3);
  trailGeo = new THREE.BufferGeometry(); trailGeo.setAttribute('position', new THREE.BufferAttribute(trailPos, 3)); trailGeo.setAttribute('color', new THREE.BufferAttribute(trailCol, 3));
  const tp = new THREE.Points(trailGeo, new THREE.PointsMaterial({size: 0.3, map: dot(), transparent: true, depthWrite: false, depthTest: false, vertexColors: true, blending: THREE.AdditiveBlending}));
  tp.renderOrder = 11; net.add(tp); tp.visible = false; trailGeo.userData.obj = tp;
  for (let i = 0; i < TN; i++) trail.push(new THREE.Vector3());

  grid = new THREE.GridHelper(34, 34); grid.material.transparent = true; grid.material.depthWrite = false; grid.position.set(0, 0, -2.6); net.add(grid);
  applyColors();
  for (let i = 0; i < 40; i++) step(1 / 30);
}

function dot() {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.35, 'rgba(255,255,255,.85)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
function newPkt(random) { const path = paths[Math.floor(Math.random() * paths.length)]; return {path, d: random ? Math.random() * path.len : 0, v: 3.2 + Math.random() * 2.2}; }

function applyColors() {
  if (!M.body) return;
  const dark = isDark(), acc = css('--acc', '#2f6fed'), orange = css('--c2', '#f47230'), green = css('--c3', '#00b894');
  M.body.color.set(dark ? '#2b3548' : '#d9e0ec');
  M.white.color.set(dark ? '#c9d2e2' : '#f7f9fc');
  M.dark.color.set(dark ? '#1a2131' : '#3a4558');
  M.router.color.copy(orange).lerp(new THREE.Color(dark ? '#000000' : '#ffffff'), 0.12);
  M.screen.color.copy(acc).lerp(new THREE.Color('#ffffff'), dark ? 0.15 : 0.35);
  M.port.color.set(dark ? '#0b0f17' : '#1d2533');
  M.ledG.color.copy(green); M.ledO.color.copy(orange);
  M.edge.color.set(dark ? '#5b6b8c' : '#8a97ad'); M.edge.opacity = dark ? 0.55 : 0.6;
  M.cable.color.copy(acc); M.cable.opacity = dark ? 0.6 : 0.55;
  M.uplink.color.copy(orange).lerp(acc, 0.35); M.uplink.opacity = dark ? 0.85 : 0.75;
  M.wifi.color.copy(green); M.wifi.opacity = dark ? 0.75 : 0.8;
  M.cloud.color.copy(acc); M.cloud.opacity = dark ? 0.55 : 0.45;
  M.ring.color.copy(green); M.ring.opacity = dark ? 0.5 : 0.55;
  hemi.intensity = dark ? 0.9 : 1.25; hemi.groundColor.set(dark ? '#20283a' : '#9aa6bb'); sun.intensity = dark ? 1.1 : 1.6;
  grid.material.vertexColors = false; grid.material.color = new THREE.Color(dark ? '#33415e' : '#c3ccdb'); grid.material.opacity = dark ? 0.4 : 0.55;
  pktColors = dark ? [new THREE.Color('#ffffff'), green, orange] : [acc, green, orange];
  if (hero) { hero.material.color.copy(dark ? new THREE.Color('#ffffff') : acc); heroGlow.material.color.copy(acc); hero.material.blending = dark ? THREE.AdditiveBlending : THREE.NormalBlending; hero.material.needsUpdate = true; }
  M.pkt.blending = dark ? THREE.AdditiveBlending : THREE.NormalBlending;
  for (const m of Object.values(M)) m.needsUpdate = true;
  grid.material.needsUpdate = true;
  drawLabels();
  if (!running) render();
}

function step(dt) {
  const t = (performance.now() - t0) / 1000;
  for (let i = 0; i < pkts.length; i++) {
    let k = pkts[i]; k.d += dt * k.v;
    if (k.d >= k.path.len) k = pkts[i] = newPkt(false);
    const {p, L} = k.path; let j = 1; while (j < L.length - 1 && L[j] < k.d) j++;
    const f = (k.d - L[j - 1]) / Math.max(1e-6, L[j] - L[j - 1]), a = p[j - 1], b = p[j];
    pktPos[i * 3] = a.x + (b.x - a.x) * f; pktPos[i * 3 + 1] = a.y + (b.y - a.y) * f + 0.06; pktPos[i * 3 + 2] = a.z + (b.z - a.z) * f;
    const col = pktColors[i % 3]; if (col) { pktCol[i * 3] = col.r; pktCol[i * 3 + 1] = col.g; pktCol[i * 3 + 2] = col.b; }
  }
  pktGeo.attributes.position.needsUpdate = true; pktGeo.attributes.color.needsUpdate = true;
  M.ledG.opacity = Math.sin(t * 7) > -0.3 ? 1 : 0.35; M.ledO.opacity = Math.sin(t * 3.1 + 1) > 0 ? 1 : 0.3;
  if (cloud) cloud.rotation.y = t * 0.25;
  stepTour();
}

function posOnPath(path, d, out) {
  const {p, L} = path; let j = 1; while (j < L.length - 1 && L[j] < d) j++;
  const f = Math.min(1, Math.max(0, (d - L[j - 1]) / Math.max(1e-6, L[j] - L[j - 1])));
  return out.copy(p[j - 1]).lerp(p[j], f);
}
function caption(i) {
  if (!flowEl) return;
  const cap = flowEl.querySelector('.flow-cap'), dots = flowEl.querySelectorAll('.flow-steps i');
  dots.forEach((d, k) => { d.classList.toggle('on', i >= 0 && k <= i); d.classList.toggle('now', k === i); });
  const [n, b, sm] = i >= 0 ? [String(i + 1), STOPS[i][1], STOPS[i][2]] : ['✓', 'Seluruh jaringan kampus', 'Ratusan perangkat terhubung lewat jalur yang sama. Alur data diputar lagi sebentar lagi.'];
  cap.classList.remove('swap'); void cap.offsetWidth; cap.classList.add('swap');
  cap.querySelector('.flow-n').textContent = n; cap.querySelector('b').textContent = b; cap.querySelector('small').textContent = sm;
  flowEl.classList.toggle('touring', i >= 0);
}
function stepTour() {
  if (!tourPath) return;
  const nowT = performance.now(), dt = Math.min(0.25, (nowT - (stepTour.last || nowT)) / 1000); stepTour.last = nowT;  // waktu nyata: tetap tepat walau HP lambat
  if (!tour) { tour = {phase: "overview", t: OVERVIEW - 2.6, si: 0, d: 0, dwell: 0}; caption(-1); }
  const T = tour; T.t += dt;
  const show = T.phase === 'tour';
  if (T.phase === 'overview' && T.t >= OVERVIEW) { Object.assign(T, {phase: 'tour', t: 0, si: 0, d: 0, dwell: DWELL}); caption(0); trail.forEach(v => posOnPath(tourPath, 0, v)); }
  else if (T.phase === 'tour') {
    if (T.dwell > 0) { T.dwell -= dt; if (T.dwell <= 0 && T.si >= STOPS.length - 1) { T.phase = 'back'; T.t = 0; } }
    else { T.d = Math.min(tourPath.len, T.d + SPEED * dt);
      if (T.d >= tourStopL[T.si + 1] - 1e-3) { T.si++; T.d = tourStopL[T.si]; T.dwell = DWELL; caption(T.si); bump(T.si); } }
  } else if (T.phase === 'back' && T.t >= 1.6) { T.phase = 'overview'; T.t = 0; caption(-1); }
  // paket utama + jejak
  hero.visible = heroGlow.visible = trailGeo.userData.obj.visible = show;
  if (show) {
    posOnPath(tourPath, T.d, hero.position); hero.position.y += 0.08;
    const pulse = 1 + Math.sin(performance.now() / 120) * 0.12;
    hero.scale.setScalar(0.85 * pulse); heroGlow.position.copy(hero.position);
    heroGlow.scale.setScalar(T.dwell > 0 ? 2.6 + Math.sin(performance.now() / 160) * 0.4 : 1.6); heroGlow.material.opacity = T.dwell > 0 ? 0.75 : 0.4;
    trail.pop(); trail.unshift(hero.position.clone());
    const c = heroGlow.material.color;
    trail.forEach((v, i) => { trailPos.set([v.x, v.y, v.z], i * 3); const f = 1 - i / trail.length; trailCol.set([c.r * f, c.g * f, c.b * f], i * 3); });
    trailGeo.attributes.position.needsUpdate = true; trailGeo.attributes.color.needsUpdate = true;
  }
  // paket lain diredupkan selama tur
  M.pkt.opacity += ((show ? 0.15 : 1) - M.pkt.opacity) * Math.min(1, dt * 3);
  // perangkat yang sedang dijelaskan sedikit membesar
  for (const b of bumps) { b.t += dt; const k = b.t < 0.35 ? b.t / 0.35 : Math.max(0, 1 - (b.t - 0.35) / 1.2); b.g.scale.setScalar(1 + 0.16 * k); }
  while (bumps.length && bumps[0].t > 1.6) { bumps[0].g.scale.setScalar(1); bumps.shift(); }
}
const bumps = [];
function bump(i) { const n = nodesRef[STOPS[i][0]]; if (n) bumps.push({g: n.g, t: 0}); }

// ---------- kamera: diorama selalu utuh. Layar lebar: digeser ke kiri (di belakang judul). HP: memenuhi pita atas. ----------
function resize() {
  if (!renderer) return;
  const w = canvas.clientWidth || innerWidth, h = canvas.clientHeight || innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  const wide = innerWidth > 900, share = wide ? 0.5 : 1;
  const W = 21.5, D = 20;  // lebar diorama & kedalaman yang harus terlihat
  const vf = THREE.MathUtils.degToRad(camera.fov), hf = 2 * Math.atan(Math.tan(vf / 2) * camera.aspect * share);
  const d = Math.max((W / 2) / Math.tan(hf / 2), (D * 0.5) / Math.tan(vf / 2));
  camera.position.set(0, d * 0.64, d * 0.77); OV.pos.copy(camera.position); OV.dist = d;
  if (wide) camera.setViewOffset(w, h, w * 0.205, h * 0.1, w, h); else camera.clearViewOffset();  // ke kiri & ke atas: judul dan formulir tetap bersih
  const ls = wide ? 1.15 : 1.75;  // label lebih besar di HP agar tetap terbaca
  for (const sp of labels) sp.scale.copy(sp.userData.base).multiplyScalar(ls);
  camera.updateProjectionMatrix();
  if (!running) render();
}

function render() {
  if (!renderer) return;
  const t = (performance.now() - t0) / 1000;
  mouse.x += (mouse.tx - mouse.x) * 0.05; mouse.y += (mouse.ty - mouse.y) * 0.05;
  const touring = tour && tour.phase === 'tour';
  const ry = reduce.matches ? 0 : (touring ? 0 : Math.sin(t * 0.12) * 0.16 + mouse.x * 0.12);
  net.rotation.y += (ry - net.rotation.y) * 0.05; net.rotation.x = touring ? 0 : mouse.y * 0.04;
  // kamera: dekat & mengikuti paket utama saat tur, kembali ke tampilan ringkas setelahnya
  const now = performance.now(); const dt = Math.min(0.05, (now - (render.last || now)) / 1000); render.last = now;
  const tgtPos = tmpV, tgtLook = render.look || (render.look = new THREE.Vector3());
  if (touring && hero) {
    net.updateMatrixWorld(); tgtLook.copy(hero.position); net.localToWorld(tgtLook);
    const near = Math.max(6.5, (OV.dist || 30) * 0.32);
    tgtPos.set(tgtLook.x * 0.6, tgtLook.y + near * 0.62, tgtLook.z + near * 0.78);
  } else { tgtPos.copy(OV.pos); tgtLook.copy(OV.look); }
  const k = 1 - Math.exp(-dt * (touring ? 2.2 : 1.6));
  camera.position.lerp(tgtPos, k); camLook.lerp(tgtLook, k);
  camera.lookAt(camLook);
  // label tidak membesar berlebihan saat kamera mendekat
  const r = Math.min(1, camera.position.distanceTo(camLook) / Math.max(1, OV.pos.distanceTo(OV.look))), lsz = (innerWidth > 900 ? 1.15 : 1.75) * Math.pow(Math.max(0.3, r), 0.7);
  for (const sp of labels) sp.scale.copy(sp.userData.base).multiplyScalar(lsz);
  renderer.render(scene, camera);
}
function loop(now) { if (!running) return; const dt = Math.min(0.05, (now - (last || now)) / 1000); last = now; step(dt); render(); raf = requestAnimationFrame(loop); }
function start() {
  if (!renderer || loginEl.classList.contains('hidden')) return;
  resize();
  if (reduce.matches) { step(0); render(); return; }  // tanpa animasi bila pengguna meminta gerak dikurangi
  if (running) return; running = true; last = 0; raf = requestAnimationFrame(loop);
}
function stop() { running = false; cancelAnimationFrame(raf); }

try {
  renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true, powerPreference: 'low-power'});
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  build();
} catch (e) {
  console.warn('login3d', e); renderer = null; canvas.style.display = 'none';  // tanpa WebGL: tetap latar gradien biasa
}

if (renderer) {
  addEventListener('resize', resize);
  addEventListener('pointermove', e => { mouse.tx = e.clientX / innerWidth * 2 - 1; mouse.ty = e.clientY / innerHeight * 2 - 1; }, {passive: true});
  addEventListener('netmon:login-show', start);
  addEventListener('netmon:login-hide', stop);
  addEventListener('netmon:theme', applyColors);
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyColors);
  reduce.addEventListener('change', () => { stop(); start(); });
  document.addEventListener('visibilitychange', () => (document.hidden ? stop() : start()));
  start();
}
