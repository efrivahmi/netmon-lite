// Halaman "Hayo, cari apa?" (situs diblokir): foto tim IT di kartu 3D yang menoleh mengikuti kursor/jari,
// dikelilingi perisai jaringan yang memantulkan paket merah (permintaan ke situs terlarang).
// three.js r160 disimpan lokal (CSP hanya mengizinkan skrip dari server ini). Tanpa WebGL: foto biasa tetap tampil.
import * as THREE from '/__nm/three.module.min.js';

const canvas = document.getElementById('hayo3d');
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const small = Math.min(innerWidth, innerHeight) < 600;

let renderer;
try {
  renderer = new THREE.WebGLRenderer({canvas, antialias: !small, alpha: true, powerPreference: 'low-power'});
} catch (e) { renderer = null; }

// ---------- kartu keterangan: miring 3D mengikuti kursor + angka percobaan menghitung naik ----------
(() => {
  const box = document.querySelector('.box'); if (!box) return;
  if (!reduce && matchMedia('(hover: hover) and (pointer: fine)').matches) {
    box.addEventListener('pointermove', e => { const r = box.getBoundingClientRect();
      box.style.setProperty('--ry', ((e.clientX - r.left) / r.width - 0.5) * 12 + 'deg');
      box.style.setProperty('--rx', -((e.clientY - r.top) / r.height - 0.5) * 10 + 'deg'); });
    box.addEventListener('pointerleave', () => { box.style.setProperty('--rx', '0deg'); box.style.setProperty('--ry', '0deg'); });
  }
  const b = box.querySelector('.count b'); const n = b ? parseInt(b.textContent, 10) : 0;
  if (b && n > 0 && !reduce) { b.textContent = '0'; const t0 = performance.now() + 1500;
    const step = now => { const f = Math.min(1, Math.max(0, (now - t0) / 900)); b.textContent = Math.round(n * (1 - Math.pow(1 - f, 3)));
      if (f < 1) requestAnimationFrame(step); }; requestAnimationFrame(step); }
})();

if (renderer) start();

function start() {
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, small ? 1.5 : 2));
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x070b16, 0.045);
  const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 100);
  camera.position.set(0, 0, 10);

  const world = new THREE.Group(); scene.add(world);   // seluruh rangkaian (diposisikan sesuai tata letak layar)
  const card = new THREE.Group(); world.add(card);      // kartu foto (menoleh)
  const W = 4.8, H = 2.7;

  // --- kartu foto: sudut membulat + vinyet lewat shader, sisi belakang gelap untuk kesan tebal ---
  const photoMat = new THREE.ShaderMaterial({
    transparent: true,
    uniforms: {map: {value: null}, ratio: {value: W / H}, glow: {value: 0}},
    vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
    fragmentShader: `uniform sampler2D map; uniform float ratio; uniform float glow; varying vec2 vUv;
      float box(vec2 p, vec2 b, float r){ vec2 q = abs(p) - b + r; return length(max(q,0.0)) + min(max(q.x,q.y),0.0) - r; }
      void main(){
        vec2 p = (vUv - 0.5) * vec2(ratio, 1.0);
        float d = box(p, vec2(ratio * 0.5, 0.5), 0.06);
        float a = 1.0 - smoothstep(-0.004, 0.004, d);
        vec3 c = texture2D(map, vUv).rgb;
        float vig = smoothstep(0.95, 0.25, length(p / vec2(ratio, 1.0) * 1.25));
        c *= mix(0.72, 1.0, vig);
        float rim = smoothstep(-0.03, 0.0, d) * a;              // garis tepi bercahaya
        c = mix(c, vec3(1.0, 0.35, 0.25), rim * (0.55 + 0.45 * glow));
        gl_FragColor = vec4(c, a);
        #include <colorspace_fragment>
      }`,
  });
  const photo = new THREE.Mesh(new THREE.PlaneGeometry(W, H), photoMat); photo.position.z = 0.06; card.add(photo);
  const back = new THREE.Mesh(new THREE.BoxGeometry(W * 0.985, H * 0.975, 0.1),
    new THREE.MeshBasicMaterial({color: 0x111a2e})); card.add(back);

  // cahaya merah di belakang kartu (berdenyut)
  const glowTex = (() => { const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
    const r = g.createRadialGradient(64, 64, 4, 64, 64, 64); r.addColorStop(0, 'rgba(255,90,60,1)'); r.addColorStop(0.45, 'rgba(255,60,40,.35)'); r.addColorStop(1, 'rgba(255,40,40,0)');
    g.fillStyle = r; g.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(c); })();
  const halo = new THREE.Mesh(new THREE.PlaneGeometry(W * 1.9, H * 2.1),
    new THREE.MeshBasicMaterial({map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.55}));
  halo.position.z = -0.4; card.add(halo);

  // --- perisai: cincin heksagon + cincin tipis, berputar pelan di sekitar kartu ---
  const R = 3.55;
  const hex = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(
    Array.from({length: 6}, (_, i) => new THREE.Vector3(Math.cos(i / 6 * Math.PI * 2) * R, Math.sin(i / 6 * Math.PI * 2) * R, 0))),
    new THREE.LineBasicMaterial({color: 0xff5a3c, transparent: true, opacity: 0.55}));
  const ring = new THREE.Mesh(new THREE.TorusGeometry(R * 0.93, 0.012, 6, 160),
    new THREE.MeshBasicMaterial({color: 0x5b8cff, transparent: true, opacity: 0.45}));
  const ring2 = new THREE.Mesh(new THREE.TorusGeometry(R * 1.08, 0.008, 6, 160),
    new THREE.MeshBasicMaterial({color: 0xff5a3c, transparent: true, opacity: 0.25}));
  ring2.rotation.x = 1.1;
  const shield = new THREE.Group(); shield.add(hex, ring, ring2); shield.position.z = -0.2; world.add(shield);

  // --- debu jaringan di latar ---
  const N = small ? 260 : 600, dust = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) { const r = 6 + Math.random() * 14, a = Math.random() * Math.PI * 2, b = Math.acos(2 * Math.random() - 1);
    dust.set([r * Math.sin(b) * Math.cos(a), r * Math.sin(b) * Math.sin(a) * 0.6, -Math.abs(r * Math.cos(b)) - 2], i * 3); }
  const dustGeo = new THREE.BufferGeometry(); dustGeo.setAttribute('position', new THREE.BufferAttribute(dust, 3));
  const dots = new THREE.Points(dustGeo, new THREE.PointsMaterial({color: 0x7ea2ff, size: 0.05, transparent: true, opacity: 0.7, depthWrite: false}));
  scene.add(dots);

  // --- paket merah: meluncur ke perisai, memantul saat menabrak (= diblokir) ---
  const P = small ? 14 : 26, pkt = [], pPos = new Float32Array(P * 3), pCol = new Float32Array(P * 3);
  const pGeo = new THREE.BufferGeometry();
  pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3)); pGeo.setAttribute('color', new THREE.BufferAttribute(pCol, 3));
  const sprite = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
    const r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, '#fff'); r.addColorStop(0.3, 'rgba(255,255,255,.8)'); r.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = r; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
  const pts = new THREE.Points(pGeo, new THREE.PointsMaterial({size: 0.32, map: sprite, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending}));
  world.add(pts);

  // --- emoji tertawa 3D (dibuat dari bentuk, bukan gambar): mengorbit foto, lewat depan & belakang kartu ---
  scene.add(new THREE.HemisphereLight(0xfff4d6, 0x2a1a40, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(3, 4, 6); scene.add(sun);
  const M = {
    skin: new THREE.MeshStandardMaterial({color: 0xffc83d, roughness: 0.42, metalness: 0.05, emissive: 0x4a2a00, emissiveIntensity: 0.25}),
    dark: new THREE.MeshStandardMaterial({color: 0x4a2408, roughness: 0.6}),
    mouth: new THREE.MeshStandardMaterial({color: 0x5c1a12, roughness: 0.7, side: THREE.DoubleSide}),
    tongue: new THREE.MeshStandardMaterial({color: 0xff6b7d, roughness: 0.5, side: THREE.DoubleSide}),
    teeth: new THREE.MeshStandardMaterial({color: 0xffffff, roughness: 0.3, side: THREE.DoubleSide}),
    tear: new THREE.MeshStandardMaterial({color: 0x5ec8ff, roughness: 0.1, metalness: 0.1, emissive: 0x0b4a7a, emissiveIntensity: 0.5}),
    blush: new THREE.MeshBasicMaterial({color: 0xff7a7a, transparent: true, opacity: 0.35, depthWrite: false}),
  };
  const G = {
    head: new THREE.SphereGeometry(0.5, small ? 24 : 36, small ? 18 : 28),
    eye: new THREE.TorusGeometry(0.1, 0.028, 8, 20, Math.PI),            // mata menyipit "^ ^"
    mouth: (() => { const sh = new THREE.Shape(); sh.moveTo(-0.26, 0); sh.lineTo(0.26, 0); sh.absarc(0, 0, 0.26, 0, -Math.PI, true); return new THREE.ShapeGeometry(sh, 24); })(),
    tongue: (() => { const sh = new THREE.Shape(); sh.absellipse(0, -0.17, 0.14, 0.08, 0, Math.PI * 2); return new THREE.ShapeGeometry(sh, 20); })(),
    teeth: new THREE.PlaneGeometry(0.44, 0.06),
    tear: new THREE.SphereGeometry(0.07, 14, 10),
    blush: new THREE.CircleGeometry(0.08, 18),
  };
  const onSphere = (x, y) => { const z = Math.sqrt(Math.max(0, 0.25 - x * x - y * y)); return new THREE.Vector3(x, y, z); };
  function laughFace(tears) {
    const g = new THREE.Group(), face = new THREE.Group();
    g.add(new THREE.Mesh(G.head, M.skin)); g.add(face);
    for (const sx of [-1, 1]) {
      const e = new THREE.Mesh(G.eye, M.dark); e.position.copy(onSphere(0.17 * sx, 0.13)); e.position.z += 0.005;
      e.rotation.set(-0.25, 0.32 * sx, 0); face.add(e);
      const bl = new THREE.Mesh(G.blush, M.blush); bl.position.copy(onSphere(0.3 * sx, -0.04)); bl.lookAt(bl.position.clone().multiplyScalar(2)); face.add(bl);
      if (tears) { const t = new THREE.Mesh(G.tear, M.tear); t.scale.set(0.8, 1.25, 0.8); t.position.copy(onSphere(0.3 * sx, 0.06)); t.position.z += 0.03;
        t.userData.sx = sx; face.add(t); g.userData.tears = (g.userData.tears || []).concat(t); }
    }
    const mouth = new THREE.Group(); mouth.position.copy(onSphere(0, -0.08)); mouth.position.z += 0.012; mouth.rotation.x = -0.18;
    mouth.add(new THREE.Mesh(G.mouth, M.mouth));
    const tg = new THREE.Mesh(G.tongue, M.tongue); tg.position.z = 0.004; mouth.add(tg);
    const th = new THREE.Mesh(G.teeth, M.teeth); th.position.set(0, -0.035, 0.006); mouth.add(th);
    face.add(mouth); g.userData.mouth = mouth;
    return g;
  }
  const NE = small ? 4 : 7, emo = [];
  for (let i = 0; i < NE; i++) {
    const e = laughFace(i % 3 !== 1); e.scale.setScalar(0.42 + (i % 3) * 0.1);
    e.userData.ph = i / NE * Math.PI * 2; e.userData.sp = 0.32 + (i % 2) * 0.1; e.userData.roll = i % 4 === 2;  // sebagian "berguling" 🤣
    world.add(e); emo.push(e);
  }

  const spawn = (k, far = true) => { const a = Math.random() * Math.PI * 2, r = far ? 9 + Math.random() * 6 : R;
    pkt[k] = {a, r, v: -(1.6 + Math.random() * 1.8), hit: 0, z: (Math.random() - 0.5) * 1.5}; };
  for (let k = 0; k < P; k++) { spawn(k); pkt[k].r = R + 1 + Math.random() * 12; }
  const flashes = [];  // kilatan di titik tabrakan
  const flashMat = new THREE.MeshBasicMaterial({color: 0xff6a4a, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending});
  for (let i = 0; i < 6; i++) { const m = new THREE.Mesh(new THREE.RingGeometry(0.1, 0.13, 32), flashMat.clone()); m.visible = false; world.add(m); flashes.push({m, t: 1}); }
  let fi = 0;
  let shieldHit = 0;

  // --- tata letak: desktop = foto kiri, teks kanan; HP = foto atas, teks bawah ---
  let wideLayout = true;
  function layout() {
    const w = innerWidth, h = innerHeight; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    const vh = 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.position.z, vw = vh * camera.aspect;
    const wide = w / h > 1.05 && w > 760; wideLayout = wide;
    let cx, cy, maxW, maxH;
    if (wide) { cx = (0.31 - 0.5) * vw; cy = 0; maxW = vw * 0.5; maxH = vh * 0.78; }
    else { const top = (document.querySelector('.hero')?.offsetHeight || h * 0.45) / h; cx = 0; cy = (0.5 - top / 2) * vh; maxW = vw * 0.92; maxH = vh * top * 0.92; }
    const s = Math.min(maxW / (W * 1.08), maxH / (H * 1.35), wide ? maxH / (R * 2.1) : 99);  // HP: foto sebesar mungkin, perisai boleh terpotong
    world.position.set(cx, cy, 0); world.scale.setScalar(s);
  }
  addEventListener('resize', layout); layout();

  // --- interaksi: kartu menoleh ke kursor / jari ---
  const look = {x: 0, y: 0, tx: 0, ty: 0};
  const aim = (x, y) => { look.tx = (x / innerWidth - 0.5) * 2; look.ty = (y / innerHeight - 0.5) * 2; };
  addEventListener('pointermove', e => aim(e.clientX, e.clientY), {passive: true});
  addEventListener('touchmove', e => { const t = e.touches[0]; if (t) aim(t.clientX, t.clientY); }, {passive: true});
  addEventListener('pointerleave', () => { look.tx = look.ty = 0; });
  if (reduce) addEventListener('pointermove', () => requestAnimationFrame(frame), {passive: true});  // tanpa animasi: gambar ulang hanya saat digerakkan

  let running = true, t0 = performance.now(), last = t0;
  document.addEventListener('visibilitychange', () => { running = !document.hidden; if (running) { last = performance.now(); requestAnimationFrame(frame); } });

  function frame(now) {
    if (!running) return;
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const t = (now - t0) / 1000;
    const intro = Math.min(1, t / 1.3), ease = 1 - Math.pow(1 - intro, 3);
    look.x += (look.tx - look.x) * 0.06; look.y += (look.ty - look.y) * 0.06;
    const idle = reduce ? 0 : 1;
    card.rotation.y = (1 - ease) * 1.4 + look.x * 0.38 + Math.sin(t * 0.6) * 0.06 * idle;
    card.rotation.x = look.y * 0.22 + Math.cos(t * 0.5) * 0.04 * idle;
    card.position.y = Math.sin(t * 0.9) * 0.08 * idle;
    card.scale.setScalar(0.75 + 0.25 * ease);
    const pulse = 0.5 + 0.5 * Math.sin(t * 2.2);
    halo.material.opacity = (0.35 + 0.25 * pulse + shieldHit * 0.4) * ease;
    photoMat.uniforms.glow.value = Math.min(1, pulse * 0.6 + shieldHit);
    shield.rotation.z += dt * 0.12 * idle; ring2.rotation.z -= dt * 0.25 * idle;
    hex.material.opacity = 0.4 + shieldHit * 0.6; shieldHit = Math.max(0, shieldHit - dt * 2.5);
    dots.rotation.y += dt * 0.015 * idle; dots.rotation.x = look.y * 0.05;
    camera.position.x = look.x * 0.35; camera.position.y = -look.y * 0.2; camera.lookAt(world.position.x * 0.15, world.position.y * 0.15, 0);

    for (let k = 0; k < P; k++) {
      const q = pkt[k]; q.r += q.v * dt * idle;
      if (q.v < 0 && q.r <= R) {             // menabrak perisai -> ditolak, memantul keluar
        q.r = R; q.v = 2.6 + Math.random(); q.hit = 1; shieldHit = Math.min(1, shieldHit + 0.35);
        const f = flashes[fi++ % flashes.length]; f.t = 0; f.m.visible = true;
        f.m.position.set(Math.cos(q.a) * R, Math.sin(q.a) * R, q.z * 0.2);
      }
      if (q.v > 0 && q.r > 15) spawn(k);
      q.hit = Math.max(0, q.hit - dt * 1.2);
      pPos.set([Math.cos(q.a) * q.r, Math.sin(q.a) * q.r, q.z * Math.min(1, (q.r - R) / 4)], k * 3);
      const fade = Math.min(1, (16 - q.r) / 4);   // muncul perlahan dari kejauhan
      pCol.set([1 * fade, (0.25 + 0.6 * q.hit) * fade, (0.18 + 0.5 * q.hit) * fade], k * 3);
    }
    pGeo.attributes.position.needsUpdate = true; pGeo.attributes.color.needsUpdate = true;
    for (const f of flashes) { if (f.t >= 1) { f.m.visible = false; continue; }
      f.t = Math.min(1, f.t + dt * 1.8); f.m.scale.setScalar(1 + f.t * 2.4); f.m.material.opacity = (1 - f.t) * 0.8; }

    for (const e of emo) {
      const u = e.userData, a = u.ph + t * u.sp * idle;
      const rx = W * 0.5 + (wideLayout ? 0.9 : 0.3), ry = H * 0.5 + (wideLayout ? 0.75 : 0.55);                    // orbit elips di sekeliling foto
      e.position.set(Math.cos(a) * rx, Math.sin(a) * ry * 0.95 + Math.sin(t * 1.7 + u.ph) * 0.12 * idle, Math.sin(a + 1.2) * 1.1);
      e.lookAt(camera.position);                                                // selalu menghadap pengunjung
      const ha = Math.sin(t * 11 + u.ph * 3) * idle;                     // terbahak: kepala goyang & memantul
      e.rotateZ(u.roll ? t * 2.2 * idle + 0.4 : ha * 0.18); e.rotateX(-0.15 + Math.abs(ha) * 0.22);
      const k = (0.42 + (emo.indexOf(e) % 3) * 0.1) * (0.75 + 0.25 * ease);
      e.scale.set(k * (1 + ha * 0.04), k * (1 - ha * 0.05), k);
      u.mouth.scale.set(1, 0.85 + Math.abs(ha) * 0.35, 1);
      if (u.tears) for (const tr of u.tears) { const f = (t * 0.9 + u.ph + (tr.userData.sx > 0 ? 0.5 : 0)) % 1;
        tr.position.y = 0.06 - f * 0.32; tr.position.x = 0.3 * tr.userData.sx + f * 0.06 * tr.userData.sx; tr.scale.setScalar(1 - f * 0.6); tr.scale.y *= 1.4; }
    }
    renderer.render(scene, camera);
    if (!reduce || intro < 1) requestAnimationFrame(frame);
  }

  new THREE.TextureLoader().load('/__nm/hayo.jpg', tex => {
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
    photoMat.uniforms.map.value = tex;
    document.documentElement.classList.add('webgl');   // foto biasa disembunyikan, versi 3D tampil
    requestAnimationFrame(frame);
  }, undefined, () => {   // tanpa static/hayo.jpg: kartu bergambar emoji (dibuat di kanvas)
    const c = document.createElement('canvas'); c.width = 1024; c.height = 576; const g = c.getContext('2d');
    const gr = g.createLinearGradient(0, 0, 1024, 576); gr.addColorStop(0, '#1b2440'); gr.addColorStop(1, '#3a1730'); g.fillStyle = gr; g.fillRect(0, 0, 1024, 576);
    g.font = '260px system-ui, "Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('🙈', 512, 250);
    g.font = '700 64px system-ui, sans-serif'; g.fillStyle = '#ffb4a2'; g.fillText('Hayo!', 512, 470);
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; photoMat.uniforms.map.value = tex;
    document.documentElement.classList.add('webgl'); requestAnimationFrame(frame);
  });
}
