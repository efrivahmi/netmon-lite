'use strict';
const $ = (s, e = document) => e.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmtB = b => { b = +b || 0; const u = ['B','KB','MB','GB','TB']; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return (i ? b.toFixed(1) : b) + ' ' + u[i]; };
const fmtT = t => t ? new Date(t * 1000).toLocaleString('id-ID', {dateStyle:'short', timeStyle:'short'}) : '-';
const toLocalInput = t => { const d = new Date(t * 1000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const fromInput = v => Math.floor(new Date(v).getTime() / 1000);
const COLORS = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)'];

// Penanda memuat global: garis tipis di atas layar selama ada permintaan ke server (muncul bila >250 ms, agar tidak berkedip).
let inflight = 0, busyT = 0;
document.body.insertAdjacentHTML('afterbegin', '<div id="topbar" class="topbar" aria-hidden="true"></div>');
function track(p) {
  if (++inflight === 1) busyT = setTimeout(() => document.body.classList.add('busy'), 250);
  return p.finally(() => { if (--inflight === 0) { clearTimeout(busyT); document.body.classList.remove('busy'); } });
}
const api = (path, opt) => track(apiRaw(path, opt)), post = (path, body) => track(postRaw(path, body));

async function apiRaw(path, opt) {
  const r = await fetch(path, Object.assign({credentials: 'same-origin'}, opt));
  if (r.status === 401) { showLogin(); throw new Error('login'); }
  const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j;
}

async function postRaw(path, body) {
  const r = await fetch(path, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-NetMon': '1'}, body: JSON.stringify(body || {})});
  if (r.status === 401) { showLogin(); throw new Error('login'); }
  const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j;
}
const flash = (el, msg, bad) => { el.innerHTML = `<p class="${bad ? 'err' : 'ok'}">${esc(msg)}</p>`; };
const bars = (arr, unit = '') => { const m = Math.max(1, ...arr); return `<div class="bars">${arr.map((v, h) => `<span title="${h}:00 ${v}${unit}"><i style="height:${Math.round(v / m * 100)}%"></i><em>${h % 3 ? '' : h}</em></span>`).join('')}</div>`; };
const personLabel = p => p && p.startsWith('mac:') ? 'perangkat ' + p.slice(4) : (p && p.startsWith('ip:') ? 'IP ' + p.slice(3) : p);
const appTable = list => list && list.length ? `<table><tr><th>Aplikasi</th><th>Kategori</th><th class="n">Waktu aktif</th><th class="n">Data</th><th>Jam pemakaian</th></tr>${list.map(a => `<tr><td><b>${esc(a.app)}</b></td><td><span class="tag">${esc(a.category)}</span></td><td class="n">${a.minutes >= 60 ? Math.floor(a.minutes / 60) + ' jam ' + (a.minutes % 60) + ' mnt' : a.minutes + ' mnt'}</td><td class="n">${fmtB(a.bytes)}</td><td>${bars(a.by_hour, ' mnt')}</td></tr>`).join('')}</table>` : '<p class="muted">Belum ada aplikasi yang dikenali pada rentang ini.</p>';

const ICONS = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  live: '<path d="M22 12h-4l-3 8L9 4l-3 8H2"/>',
  cari: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>',
  aplikasi: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18h2"/>',
  pelanggaran: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  hilang: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>',
  sanksi: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 8v4M12 16h.01"/>',
  pengecualian: '<circle cx="9" cy="7" r="4"/><path d="M2.5 21v-1.5A4.5 4.5 0 0 1 7 15h4a4.5 4.5 0 0 1 4.5 4.5V21"/><path d="m16 11 2 2 4-4"/>',
  vpn: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  pengaturan: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1.5 14h5M9.5 8h5M17.5 16h5"/>',
  konfigurasi: '<rect x="2.5" y="4" width="19" height="7" rx="2"/><rect x="2.5" y="13" width="19" height="7" rx="2"/><path d="M6.5 7.5h.01M6.5 16.5h.01"/>',
  status: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  audit: '<path d="M14 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8z"/><path d="M14 2.5V8h5.5M8.5 13h7M8.5 17h4.5"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  users: '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 0 1 12 0v1M16 3.2a4 4 0 0 1 0 7.6M22 21v-1a6 6 0 0 0-4-5.6"/>',
  traffic: '<path d="M7 3v18m0 0-4-4m4 4 4-4M17 21V3m0 0-4 4m4-4 4 4"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  down: '<path d="M12 4v14m0 0-5-5m5 5 5-5M5 21h14"/>', up: '<path d="M12 20V6m0 0-5 5m5-5 5 5M5 3h14"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>', moon: '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  logout: '<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l5-5-5-5M15 12H3"/>',
};
const ic = n => ICONS[n] ? `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>` : '';
const NAV = [
  ['Pantau', [['dashboard', 'Dashboard', 'Ringkasan jaringan kampus'], ['live', 'Live', 'Diperbarui otomatis tiap 10 detik'], ['aplikasi', 'Aplikasi', 'Aplikasi yang dipakai di jaringan kampus']]],
  ['Investigasi', [['cari', 'Cari / Lacak', 'Telusuri nama, NIM, IP, MAC, atau nama HP'], ['pelanggaran', 'Pelanggaran', 'Percobaan situs terlarang dan VPN'], ['hilang', 'Perangkat Hilang', 'Pantau perangkat yang dilaporkan hilang']]],
  ['Kebijakan', [['sanksi', 'Aturan Sanksi', 'Atur tingkat dan jenis sanksi'], ['pengecualian', 'Pengecualian', 'Profil, akun, atau perangkat yang tidak dikenai sanksi'], ['vpn', 'Izin VPN', 'VPN dilarang kecuali yang diberi izin']]],
  ['Sistem', [['pengaturan', 'Pengaturan', 'Telegram dan penghubung router'], ['konfigurasi', 'Konfigurasi', 'Snapshot konfigurasi router (hanya baca)'], ['status', 'Status', 'Kesehatan NetMon'], ['audit', 'Audit', 'Jejak akses admin dan akses remote']]],
];
const EXTRA_TITLES = {aktivitas: ['Aktivitas', 'Detail aktivitas pengguna / IP'], laporan: ['Laporan', 'Laporan per mahasiswa / perangkat']};
const LOADING = '<p class="loading">Memuat…</p>';

// nama tampilan dari [branding] di netmon.conf (GET /api/brand)
let BRAND = {site: 'NetMon', org: '', team: 'Tim IT', isps: [], hotspot_key: ''};
const ispName = n => (BRAND.isps.find(x => x.key === 'if_' + n) || {}).label || n.replace(/_/g, ' ');
fetch('/api/brand').then(r => r.json()).then(b => { BRAND = b;
  document.querySelectorAll('.b-site').forEach(e => { e.textContent = b.site; }); document.querySelectorAll('.b-org').forEach(e => { e.textContent = b.org; });
  if (!location.hash || $('#login:not(.hidden)')) document.title = b.site + ' · ' + b.org; }).catch(() => {});
const kpi = (label, value, {sub = '', icon = '', tone = 'acc', spark = null, cls = ''} = {}) =>
  `<div class="kpi" style="--tone:var(--${tone})"><div class="kpi-h"><span class="kpi-ic">${ic(icon)}</span>${esc(label)}</div><b class="${cls}">${value}</b>${sub ? `<span class="muted">${sub}</span>` : ''}${spark && spark.length > 1 ? sparkline(spark, tone) : ''}</div>`;

function sparkline(pts, tone = 'acc') {
  const xs = pts.map(p => p[0]), ys = pts.map(p => +p[1] || 0);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y1 = Math.max(1, ...ys) * 1.1;
  const X = t => (t - x0) / Math.max(1, x1 - x0) * 100, Y = v => 30 - v / y1 * 28;
  const d = pts.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(2) + ',' + Y(+p[1] || 0).toFixed(2)).join('');
  return `<svg class="spark" viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true"><path d="${d}L100,32L0,32Z" fill="var(--${tone})" opacity=".12"/><path d="${d}" fill="none" stroke="var(--${tone})" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}

// Grafik garis: SVG untuk garis (diskalakan), label & tooltip HTML agar teks tetap tajam di semua lebar.
const CHARTS = {}; let chartSeq = 0;
const fmtV = (v, unit) => (Math.abs(v) >= 100 ? Math.round(v).toLocaleString('id-ID') : (+v).toLocaleString('id-ID', {maximumFractionDigits: 1})) + (unit || '');
function chart(series, {unit = '', area = true} = {}) {
  series = series.filter(s => s.pts && s.pts.length);
  const all = series.flatMap(s => s.pts); if (!all.length) return '<p class="empty">Belum ada data pada rentang ini.</p>';
  const x0 = Math.min(...all.map(p => p[0])), x1 = Math.max(x0 + 1, ...all.map(p => p[0]));
  const ymax = niceMax(Math.max(1, ...all.map(p => +p[1] || 0)));
  const X = t => (t - x0) / (x1 - x0) * 1000, Y = v => 100 - v / ymax * 100;
  const id = 'c' + (++chartSeq); CHARTS[id] = {series, x0, x1, ymax, unit};
  if (chartSeq > 60) delete CHARTS['c' + (chartSeq - 60)];
  let grid = '', labels = '';
  for (let i = 0; i <= 4; i++) { const f = i / 4, y = 100 - f * 100;
    grid += `<line class="gl${i ? '' : ' base'}" x1="0" x2="1000" y1="${y}" y2="${y}"/>`;
    labels += `<span class="yl" style="top:calc(8px + (100% - 30px) * ${1 - f})">${fmtV(ymax * f, unit)}</span>`; }
  const span = x1 - x0, multiDay = span > 36 * 3600;
  for (let i = 0; i <= 5; i++) { const f = i / 5, t = x0 + span * f, d = new Date(t * 1000);
    const txt = multiDay ? d.toLocaleDateString('id-ID', {day: 'numeric', month: 'short'}) + ' ' + d.toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'}) : d.toLocaleTimeString('id-ID', {hour: '2-digit', minute: '2-digit'});
    labels += `<span class="xl" style="left:calc(46px + (100% - 52px) * ${f});${i === 0 ? 'transform:none' : i === 5 ? 'transform:translateX(-100%)' : ''}">${txt}</span>`; }
  const paths = series.map((s, i) => { const col = COLORS[i % COLORS.length];
    const d = s.pts.map((p, j) => (j ? 'L' : 'M') + X(p[0]).toFixed(1) + ',' + Y(+p[1] || 0).toFixed(2)).join('');
    const a = area && series.length <= 2 ? `<path class="ar" d="${d}L${X(s.pts[s.pts.length - 1][0]).toFixed(1)},100L${X(s.pts[0][0]).toFixed(1)},100Z" fill="${col}"/>` : '';
    return a + `<path class="ln" d="${d}" stroke="${col}"/>`; }).join('');
  const dots = series.map((s, i) => `<i class="dot" style="background:${COLORS[i % COLORS.length]}"></i>`).join('');
  const leg = series.length > 1 ? `<div class="legend">${series.map((s, i) => `<span><i style="background:${COLORS[i % COLORS.length]}"></i>${esc(s.name)}</span>`).join('')}</div>` : '';
  return `<div class="chart" data-chart="${id}" role="img" aria-label="${esc(series.map(s => s.name).join(', '))}"><svg viewBox="0 0 1000 100" preserveAspectRatio="none">${grid}${paths}</svg>${labels}<div class="xh"></div>${dots}<div class="tip"></div></div>${leg}`;
}
function niceMax(v) { const e = Math.pow(10, Math.floor(Math.log10(v))), m = v / e; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * e; }
function nearest(pts, t) { let lo = 0, hi = pts.length - 1; while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (pts[mid][0] < t) lo = mid; else hi = mid; } return Math.abs(pts[lo][0] - t) <= Math.abs(pts[hi][0] - t) ? pts[lo] : pts[hi]; }
document.addEventListener('mousemove', e => {
  const el = e.target.closest && e.target.closest('.chart');
  document.querySelectorAll('.chart.hover').forEach(c => { if (c !== el) { c.classList.remove('hover'); c.querySelectorAll('.xh,.dot,.tip').forEach(x => x.style.display = 'none'); } });
  if (!el || !CHARTS[el.dataset.chart]) return;
  const c = CHARTS[el.dataset.chart], r = el.getBoundingClientRect(), L = 46, W = r.width - 52, H = r.height - 30;
  const f = Math.min(1, Math.max(0, (e.clientX - r.left - L) / W)), t = c.x0 + f * (c.x1 - c.x0);
  const hits = c.series.map(s => nearest(s.pts, t)); const tx = hits[0][0];
  const px = L + (tx - c.x0) / (c.x1 - c.x0) * W;
  el.classList.add('hover');
  const xh = el.querySelector('.xh'); xh.style.display = 'block'; xh.style.left = px + 'px';
  el.querySelectorAll('.dot').forEach((d, i) => { d.style.display = 'block'; d.style.left = L + (hits[i][0] - c.x0) / (c.x1 - c.x0) * W + 'px'; d.style.top = 8 + (1 - (+hits[i][1] || 0) / c.ymax) * H + 'px'; });
  const tip = el.querySelector('.tip'); const d = new Date(tx * 1000);
  tip.innerHTML = `<b>${d.toLocaleString('id-ID', {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})}</b>` +
    c.series.map((s, i) => `<div><i style="background:${COLORS[i % COLORS.length]}"></i>${esc(s.name)}<span>${fmtV(+hits[i][1] || 0, c.unit)}</span></div>`).join('');
  tip.style.display = 'block'; const tw = tip.offsetWidth;
  tip.style.left = (px + 14 + tw > r.width ? px - 14 - tw : px + 14) + 'px';
});

function rangeControls(id, hours) {
  const now = Math.floor(Date.now() / 1000);
  return `<label>Dari<input type="datetime-local" id="${id}from" value="${toLocalInput(now - hours * 3600)}"></label>
          <label>Sampai<input type="datetime-local" id="${id}to" value="${toLocalInput(now)}"></label>`;
}
const rangeQ = id => `from=${fromInput($('#' + id + 'from').value)}&to=${fromInput($('#' + id + 'to').value)}`;
const who = w => !w ? '<span class="muted">tidak diketahui</span>' : esc(w.name || w.user || w.host || '') + (w.user ? ` <span class="muted">(${esc(w.user)})</span>` : '') + (w.mac ? ` <span class="muted">${esc(w.mac)}</span>` : '');


const clock = () => new Date().toLocaleTimeString('id-ID');
// Tombol yang sedang bekerja: nonaktif + putaran kecil, agar terlihat sedang memuat.
async function withBusy(btn, fn) {
  if (btn) { btn.disabled = true; btn.classList.add('is-busy'); }
  try { return await fn(); } finally { if (btn) { btn.disabled = false; btn.classList.remove('is-busy'); } }
}

// Halaman berentang waktu (Dashboard, Aplikasi, Pelanggaran): tombol Tampilkan + pembaruan otomatis selama "Sampai" = sekarang.
// Satu permintaan pada satu waktu; klik Tampilkan saat pembaruan otomatis masih berjalan diantrikan, tidak bertumpuk.
async function rangePage(v, id, load, outSel, ms = 60000) {
  const go = $('#' + id + 'go'), out = $(outSel), menit = ms / 60000;
  go.insertAdjacentHTML('afterend', `<span class="autostat muted" aria-live="polite"><span class="live-dot"></span><span></span></span>`);
  const st = v.querySelector('.autostat'), stamp = (txt, cls = '') => { st.className = 'autostat muted ' + cls; st.lastElementChild.textContent = txt; };
  const isNow = () => Math.floor(Date.now() / 1000) - fromInput($('#' + id + 'to').value) <= 6 * 60;
  const done = () => stamp(isNow() ? `Diperbarui ${clock()} · otomatis tiap ${menit} menit` : `Ditampilkan ${clock()} · rentang lampau, tidak diperbarui otomatis`, isNow() ? '' : 'paused');
  let busy = false, queued = false;
  const run = async (manual) => {
    if (busy) { if (manual) queued = true; return; }
    busy = true;
    stamp(manual ? 'Memuat data…' : 'Memperbarui…', 'working');
    if (manual) out.classList.add('stale');
    try { await withBusy(manual ? go : null, load); done(); }
    catch (e) { if (e.message !== 'login') stamp('Gagal memuat (' + e.message + ')' + (manual ? '' : ', dicoba lagi'), 'failed'); }
    finally { busy = false; out.classList.remove('stale'); if (queued) { queued = false; run(true); } }
  };
  go.onclick = () => run(true);
  stamp('Memuat data…', 'working'); if (!out.innerHTML.trim()) out.innerHTML = LOADING;
  await load(); done();   // muatan pertama: galat diteruskan ke route() yang menampilkan "Gagal memuat"
  const t = setInterval(() => {
    if (!document.body.contains(v)) return clearInterval(t);
    if (document.hidden || busy) return;
    if (!isNow()) return done();
    const to = $('#' + id + 'to'), fr = $('#' + id + 'from'), now = Math.floor(Date.now() / 1000);
    const span = fromInput(to.value) - fromInput(fr.value); to.value = toLocalInput(now); fr.value = toLocalInput(now - span);
    run(false);
  }, ms);
  return () => run(true);
}

// Halaman tanpa rentang waktu: muat ulang otomatis di latar. Dilewati bila admin sedang mengetik di formulir halaman itu.
const AUTO_PAGES = {status: 30000, audit: 60000, hilang: 60000, vpn: 60000, konfigurasi: 300000};
function autoPage(v, key, params, sub) {
  const ms = AUTO_PAGES[key]; if (!ms) return;
  const ps = $('#psub'), stamp = txt => { if (document.body.contains(v)) ps.textContent = sub + ' · ' + txt; };
  stamp(`diperbarui ${clock()}, otomatis tiap ${ms >= 60000 ? ms / 60000 + ' menit' : ms / 1000 + ' detik'}`);
  let busy = false;
  const typing = () => { const a = document.activeElement;
    return (a && v.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName)) ||
      [...v.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=hidden]),textarea')].some(i => i.value !== i.defaultValue); };
  const t = setInterval(async () => {
    if (!document.body.contains(v)) return clearInterval(t);
    if (document.hidden || busy) return;
    if (typing()) return stamp('pembaruan otomatis dijeda selama formulir diisi');
    busy = true; stamp('memperbarui…');
    try { await pages[key](v, params); stamp(`diperbarui ${clock()}, otomatis tiap ${ms >= 60000 ? ms / 60000 + ' menit' : ms / 1000 + ' detik'}`); }
    catch (e) { if (e.message !== 'login') stamp('gagal memperbarui (' + e.message + '), dicoba lagi'); }
    finally { busy = false; }
  }, ms);
}

// ---------------- tabel: label untuk tampilan HP + halaman (pagination) ----------------
const PER_PAGE = 25;
function enhanceTables(root) {
  root.querySelectorAll('table:not(.enh)').forEach(t => {
    t.classList.add('enh');
    const rows = [...t.rows]; if (!rows.length) return;
    const head = rows[0].querySelector('th') ? rows[0] : null, body = head ? rows.slice(1) : rows;
    if (head) {
      head.classList.add('thead');
      const labels = []; [...head.cells].forEach(c => { for (let k = 0; k < (c.colSpan || 1); k++) labels.push(c.textContent.trim()); });
      body.forEach(r => { let i = 0; [...r.cells].forEach(td => { const l = (td.colSpan || 1) > 1 ? '' : labels[i] || ''; if (l) td.dataset.label = l; else td.classList.add('nolabel'); i += td.colSpan || 1; }); });
    } else body.forEach(r => [...r.cells].forEach(td => td.classList.add('nolabel')));
    if (body.length > PER_PAGE) paginate(t, body);
  });
}
// Halaman tabel yang sedang dibuka diingat per tabel, agar pembaruan otomatis tidak melempar kembali ke halaman 1.
const PAGER = new Map();
function paginate(t, body) {
  const pk = [...$('#view').querySelectorAll('table')].indexOf(t), saved = PAGER.get(pk) || {};
  let page = saved.page || 0, per = saved.per || PER_PAGE;
  const nav = document.createElement('div'); nav.className = 'pager noprint'; t.after(nav);
  const show = () => {
    const n = Math.ceil(body.length / per); page = Math.min(page, n - 1); PAGER.set(pk, {page, per});
    body.forEach((r, i) => { r.hidden = Math.floor(i / per) !== page; });
    nav.innerHTML = `<button class="ghost" data-p="-1" ${page ? '' : 'disabled'}>‹ Sebelumnya</button>
      <span>${(page * per + 1).toLocaleString('id-ID')}–${Math.min(body.length, (page + 1) * per).toLocaleString('id-ID')} dari ${body.length.toLocaleString('id-ID')} baris · halaman ${page + 1}/${n}</span>
      <select aria-label="Baris per halaman">${[25, 50, 100].map(x => `<option ${x === per ? 'selected' : ''}>${x}</option>`).join('')}</select>
      <button class="ghost" data-p="1" ${page < n - 1 ? '' : 'disabled'}>Berikutnya ›</button>`;
  };
  nav.onclick = e => { const b = e.target.closest('button[data-p]'); if (!b || b.disabled) return; page += +b.dataset.p; show(); t.scrollIntoView({block: 'start', behavior: 'smooth'}); };
  nav.onchange = e => { per = +e.target.value; page = 0; show(); };
  show();
}
// cetak/PDF: tampilkan semua baris
addEventListener('beforeprint', () => document.querySelectorAll('table.enh tr[hidden]').forEach(r => { r.dataset.wasHidden = '1'; r.hidden = false; }));
addEventListener('afterprint', () => document.querySelectorAll('tr[data-was-hidden]').forEach(r => { r.hidden = true; delete r.dataset.wasHidden; }));

// ---------------- halaman ----------------
const pages = {
  async dashboard(v) {
    v.innerHTML = `<div class="row">${rangeControls('d', 24)}<button id="dgo">Tampilkan</button></div><div id="dout"><p class="loading">Memuat…</p></div>`;
    const load = async () => {
      const d = await api('/api/overview?' + rangeQ('d')); const s = d.series || {};
      const pick = (k, name) => s[k] ? [{name, pts: s[k]}] : [];
      const isp = Object.keys(s).filter(k => k.startsWith('if_') && k.endsWith('_rx_mbps') && k !== BRAND.hotspot_key + '_rx_mbps').reduce((acc, k) => { const name = ispName(k.slice(3, -8)) + ' unduh', ex = acc.find(x => x.name === name);  // dua interface berlabel sama (mis. ganti port) = satu garis
        if (ex) ex.pts = [...ex.pts, ...s[k]].sort((a, b) => a[0] - b[0]); else acc.push({name, pts: s[k]}); return acc; }, []);
      const last = k => s[k] && s[k].length ? s[k][s[k].length - 1][1] : null;
      const tot = d.timeline.reduce((a, r) => a + r[1] + r[2], 0);
      $('#dout').innerHTML = `
      <div class="kpis">${kpi('CPU router', (last('cpu') ?? '-') + '%', {sub: 'cpu0 ' + (last('cpu0_load') ?? '-') + '%', icon: 'cpu', tone: 'c1', spark: s.cpu})}
        ${kpi('Sesi HotSpot aktif', last('hotspot_active') ?? '-', {sub: 'pengguna terhubung', icon: 'users', tone: 'c3', spark: s.hotspot_active})}
        ${kpi('Trafik tercatat', fmtB(tot), {sub: 'subnet klien', icon: 'traffic', tone: 'c2', spark: d.timeline.map(r => [r[0], r[1] + r[2]])})}
        ${kpi('Pelanggaran', d.violations, {sub: d.violators + ' IP berbeda', icon: 'pelanggaran', tone: 'bad', cls: d.violations ? 'err' : ''})}</div>
      <div class="grid"><div class="card"><h2>CPU router (%)</h2>${chart([...pick('cpu', 'total'), ...pick('cpu0_load', 'cpu0'), ...pick('cpu1_load', 'cpu1')], {unit: ''})}</div>
        <div class="card"><h2>Trafik ISP (Mbps)</h2>${chart(isp)}</div>
        <div class="card"><h2>Sesi HotSpot aktif</h2>${chart(pick('hotspot_active', 'sesi'))}</div>
        <div class="card"><h2>Trafik pengguna tercatat (MB per interval)</h2>${chart([{name: 'unduh', pts: d.timeline.map(r => [r[0], r[2] / 1048576])}, {name: 'unggah', pts: d.timeline.map(r => [r[0], r[1] / 1048576])}], {unit: 'M'})}</div></div>
      <div class="grid"><div class="card"><h2>Pengguna terbesar</h2><table><tr><th>IP</th><th>Siapa</th><th class="n">Unduh</th><th class="n">Unggah</th></tr>
        ${d.top_clients.map(r => `<tr class="click" data-ip="${esc(r.client_ip)}"><td>${esc(r.client_ip)}</td><td>${r.who.map(who).join('<br>') || '<span class="muted">-</span>'}</td><td class="n">${fmtB(r.down)}</td><td class="n">${fmtB(r.up)}</td></tr>`).join('')}</table></div>
        <div class="card"><h2>Tujuan terbanyak <span class="tag">kemungkinan domain</span></h2><table><tr><th>Domain/IP</th><th class="n">Data</th><th class="n">Pengguna</th></tr>
        ${d.top_domains.map(r => `<tr><td>${esc(r.name)}</td><td class="n">${fmtB(r.bytes)}</td><td class="n">${r.users}</td></tr>`).join('')}</table></div></div>`;
      v.querySelectorAll('tr[data-ip]').forEach(tr => tr.onclick = () => { location.hash = `#aktivitas?ip=${tr.dataset.ip}&${rangeQ('d')}`; });
    };
    await rangePage(v, 'd', load, '#dout');
  },

  async cari(v) {
    v.innerHTML = `<div class="card"><h2>Cari / lacak pengguna</h2><div class="row"><label>Nama, akun HotSpot, IP, MAC, atau nama HP<input id="q" size="34" placeholder="mis. nama, NIM, 10.10.40.10, AA:BB:CC:DD:EE:FF"></label>
      ${rangeControls('s', 24 * 7)}<button id="sgo">Cari</button></div><p class="note">Data disimpan 7 hari. Setiap pencarian tercatat di Audit.</p></div><div id="sout"></div>`;
    const go = async () => {
      const d = await api(`/api/search?q=${encodeURIComponent($('#q').value)}&${rangeQ('s')}`);
      $('#sout').innerHTML = `<div class="card"><h2>${d.results.length} sesi ditemukan</h2><table><tr><th>Sumber</th><th>Nama / akun</th><th>IP</th><th>MAC / HP</th><th>Mulai</th><th>Selesai</th><th></th></tr>
        ${d.results.map(r => `<tr><td><span class="tag">${esc(r.source)}</span></td><td>${esc(r.name || r.user_comment || '')}<br><span class="muted">${esc(r.user || '')} ${esc(r.profile || '')}</span></td>
        <td>${esc(r.ip)}</td><td>${esc(r.mac || '')}<br><span class="muted">${esc(r.host || '')}${r.device ? ' · ' + esc(r.device) : ''}</span></td><td>${fmtT(r.start)}</td><td>${r.end ? fmtT(r.end) : 'aktif (' + fmtT(r.last_seen) + ')'}</td>
        <td><button class="ghost" data-s="${r.id}">Aktivitas</button> ${r.user || r.mac ? `<button class="ghost" data-r="${esc(r.user || r.mac)}">Laporan</button>` : ''}</td></tr>`).join('')}</table></div>`;
      $('#sout').querySelectorAll('button[data-s]').forEach(b => b.onclick = () => { location.hash = `#aktivitas?session=${b.dataset.s}&${rangeQ('s')}`; });
      $('#sout').querySelectorAll('button[data-r]').forEach(b => b.onclick = () => { location.hash = `#laporan?user=${encodeURIComponent(b.dataset.r)}&${rangeQ('s')}`; });
    };
    const search = () => withBusy($('#sgo'), async () => { $('#sout').innerHTML = LOADING; try { await go(); } catch (e) { if (e.message !== 'login') $('#sout').innerHTML = `<div class="card err">Gagal mencari: ${esc(e.message)}</div>`; } });
    $('#sgo').onclick = search; $('#q').onkeydown = e => { if (e.key === 'Enter' && !$('#sgo').disabled) search(); };
  },

  async aktivitas(v, params) {
    v.innerHTML = LOADING;
    const d = await api('/api/activity?' + params);
    v.innerHTML = `<div class="card"><h2>Aktivitas ${esc(d.label)}</h2>
      <p class="muted">Rentang: ${d.windows.map(w => `${esc(w[0])} ${fmtT(w[1])} – ${fmtT(w[2])}`).join('; ') || '-'}</p>
      <div class="kpis"><div class="kpi">Unduh<b>${fmtB(d.total_down)}</b></div><div class="kpi">Unggah<b>${fmtB(d.total_up)}</b></div>
      <div class="kpi">Tujuan<b>${d.destinations.length}</b></div><div class="kpi">Pelanggaran<b class="${d.violations.length ? 'err' : ''}">${d.violations.length}</b></div></div>
      ${d.ambiguous && d.ambiguous.length ? `<p class="err">Perhatian: IP ${d.ambiguous.map(a => esc(a.ip)).join(', ')} dipakai lebih dari satu orang di sekitar rentang ini. Trafik pada interval pergantian bisa tercampur; cek jam login/logout di bawah.</p>` : ''}
      ${d.who ? `<h3>Pemakai IP ini pada rentang tersebut</h3><table><tr><th>Siapa</th><th>Mulai</th><th>Selesai</th></tr>${d.who.map(w => `<tr><td>${who(w)}</td><td>${fmtT(w.start)}</td><td>${fmtT(w.end)}</td></tr>`).join('')}</table>` : ''}
      ${chart([{name: 'unduh MB', pts: d.timeline.map(r => [r[0], r[2] / 1048576])}, {name: 'unggah MB', pts: d.timeline.map(r => [r[0], r[1] / 1048576])}], {unit: 'M'})}</div>
      <div class="card"><h2>Aplikasi yang dipakai <span class="tag">dari nama domain</span></h2><p class="note">Waktu aktif = jumlah interval 5 menit yang ada trafik/permintaan DNS ke aplikasi tsb. Aplikasi yang memakai IP langsung bisa tidak terdeteksi.</p>${appTable(d.apps)}</div>
      ${d.violations.length ? `<div class="card"><h2 class="err">Percobaan situs terlarang / VPN</h2><table><tr><th>Waktu</th><th>Kategori</th><th>Domain / aplikasi</th><th>Dihitung</th><th>Tujuan</th></tr>${d.violations.map(r => `<tr><td>${fmtT(r.ts)}</td><td><span class="tag ${r.intent === 'aksi' ? 'bad' : ''}">${esc(r.category || r.kind)}</span></td><td>${esc(r.app || r.name || '-')}</td><td>${r.intent === 'aksi' ? 'ya' : '<span class="muted">tidak</span>'}</td><td class="muted">${esc(r.dst)}:${esc(r.dport ?? '')}</td></tr>`).join('')}</table></div>` : ''}
      <div class="grid"><div class="card"><h2>Per domain <span class="tag">kemungkinan</span></h2><p class="note">Nama diambil dari cache DNS router untuk IP tujuan. Satu IP CDN bisa melayani banyak situs, jadi ini petunjuk, bukan bukti.</p>
        <table><tr><th>Domain</th><th class="n">Data</th><th class="n">Koneksi</th><th>Pertama</th><th>Terakhir</th></tr>${d.domains.map(r => `<tr><td>${esc(r.name)}${r.guess ? '' : ' <span class="muted">(tanpa nama)</span>'}</td><td class="n">${fmtB(r.bytes)}</td><td class="n">${r.conns}</td><td>${fmtT(r.first)}</td><td>${fmtT(r.last)}</td></tr>`).join('')}</table></div>
      <div class="card"><h2>Domain yang diminta (DNS) <span class="tag">pasti</span></h2><p class="note">Dari catatan DNS router per perangkat. Merah = dijawab halaman blokir.</p>
        <table><tr><th>Domain</th><th class="n">Permintaan</th><th>Pertama</th><th>Terakhir</th></tr>${(d.dns || []).map(r => `<tr><td class="${r.blocked ? 'err' : ''}">${esc(r.name)}</td><td class="n">${r.count}</td><td>${fmtT(r.first)}</td><td>${fmtT(r.last)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Belum ada data DNS (pencatatan DNS belum aktif pada rentang ini).</td></tr>'}</table></div>
      <div class="card"><h2>Login / DHCP</h2><table><tr><th>Waktu</th><th>Peristiwa</th><th>Akun</th><th>MAC</th></tr>${d.events.map(r => `<tr><td>${fmtT(r.ts)}</td><td>${esc(r.kind)} ${esc(r.detail || '')}</td><td>${esc(r.user || '')}</td><td>${esc(r.mac || '')}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">-</td></tr>'}</table></div></div>
      <div class="card"><h2>Detail tujuan (IP)</h2><table><tr><th>IP tujuan</th><th>Layanan</th><th>Kemungkinan nama</th><th class="n">Unduh</th><th class="n">Unggah</th><th class="n">Koneksi</th><th>Terakhir</th></tr>
      ${d.destinations.map(r => `<tr><td>${esc(r.remote_ip)}</td><td>${esc(r.proto)} ${esc(r.port || '')} ${esc(r.service)}</td><td>${r.names.map(esc).join('<br>')}${r.names_more ? `<br><span class="muted">+${r.names_more} nama lain</span>` : ''}</td>
      <td class="n">${fmtB(r.down)}</td><td class="n">${fmtB(r.up)}</td><td class="n">${r.conns}</td><td>${fmtT(r.last)}</td></tr>`).join('')}</table></div>`;
  },

  async pelanggaran(v) {
    v.innerHTML = `<div class="row">${rangeControls('p', 24 * 7)}<label>Tampilkan<select id="pflt"><option value="aksi">Tindakan pengguna (dihitung)</option><option value="latar">Otomatis / latar belakang</option><option value="semua">Semua</option></select></label><button id="pgo">Tampilkan</button><button class="ghost" id="pxl" title="Semua sesi, semua pelanggaran (dengan siapa), sanksi dan ringkasan per orang pada rentang ini">Unduh Excel seluruh jaringan</button></div><div id="pout"></div>`;
    $('#pxl').onclick = () => { location.href = '/api/export.xlsx?' + rangeQ('p'); };
    const go = async () => {
      const d = await api('/api/violations?' + rangeQ('p') + '&tampil=' + $('#pflt').value);
      const tot = d.totals || {};
      const tag = r => r.counted ? `<span class="tag bad">dihitung</span>` : (r.intent === 'aksi' ? `<span class="tag warn" title="kategori ini tidak dipakai Aturan Sanksi">dicatat saja</span>` : `<span class="tag">otomatis</span>`);
      $('#pout').innerHTML = `<div class="kpis">${kpi('Tindakan pengguna', (tot.aksi || 0).toLocaleString('id-ID'), {sub: 'membuka situs porno/judi, membuka/menyalakan VPN', icon: 'pelanggaran', tone: 'bad'})}
          ${kpi('Otomatis (tidak dihitung)', (tot.latar || 0).toLocaleString('id-ID'), {sub: 'iklan, pelacak, aplikasi VPN yang hanya terpasang', icon: 'shield', tone: 'c4'})}</div>
        <div class="card"><h2>Ringkasan per orang/perangkat</h2>
        <p class="note">Yang dihitung Aturan Sanksi hanya <b>tindakan pengguna</b> pada kategori yang dipakai aturan (${(d.rule_categories || []).map(esc).join(', ') || '-'}): membuka situs porno/judi, membuka aplikasi VPN atau menyalakan VPN (sambungan terowongan ditolak router). Percobaan berulang dalam 10 menit = 1 kejadian. Iklan/pelacak dan aplikasi VPN yang hanya terpasang tercatat sebagai <b>otomatis</b> dan tidak dihitung. Label <b>dibuka di browser</b> = bukti kuat pengguna sendiri yang membuka.</p>
        <table><tr><th>Siapa</th><th class="n">Kejadian</th><th>Yang dilakukan</th><th>Pertama</th><th>Terakhir</th><th>IP</th></tr>
        ${d.people.map(p => `<tr class="click" data-rep="${esc(p.key)}"><td>${esc(p.name || '')} <span class="muted">${esc(p.key)}</span></td><td class="n ${p.events ? 'err' : ''}"><b>${p.events}</b></td>
        <td>${p.acts.map(x => `${x.counted ? '' : '<span class="muted">'}${esc(x.label)} <span class="muted">×${x.n}</span>${x.evidence ? ' <span class="tag warn">dibuka di browser</span>' : ''}${x.counted ? '' : '</span>'}`).join('<br>')}</td>
        <td>${fmtT(p.first)}</td><td>${fmtT(p.last)}</td><td>${p.ips.map(esc).join(', ')}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">Tidak ada catatan pada rentang ini.</td></tr>'}</table></div>
        <div class="card"><h2>Catatan terbaru</h2><table><tr><th>Waktu</th><th>Siapa</th><th>Yang dilakukan</th><th>Status</th><th>IP</th></tr>
        ${d.rows.map(r => `<tr><td>${fmtT(r.ts)}</td><td>${who(r.who)}</td><td>${esc(r.what)}</td><td>${tag(r)}</td><td class="muted">${esc(r.ip)}</td></tr>`).join('') || '<tr><td colspan="5" class="empty">-</td></tr>'}</table></div>`;
      $('#pout').querySelectorAll('tr[data-rep]').forEach(tr => tr.onclick = () => { location.hash = `#laporan?user=${encodeURIComponent(tr.dataset.rep)}&${rangeQ('p')}`; });
    };
    const show = await rangePage(v, 'p', go, '#pout'); $('#pflt').onchange = show;
  },


  async live(v) {
    v.innerHTML = `<div class="row"><span class="muted"><span class="live-dot"></span><span id="lstat">Memperbarui tiap 10 detik…</span></span></div><div id="lout"></div>`;
    const load = async () => {
      if (!document.body.contains(v) || !location.hash.startsWith('#live')) return clearTimeout(window._liveT);
      const d = await api('/api/live'); const m = d.metrics || {};
      const i1 = BRAND.isps[0] || {key: '', label: 'ISP 1'}, isp1 = m[i1.key + '_rx_mbps'];  // ISP pertama di router.isp_interfaces
      $('#lout').innerHTML = `<div class="kpis">${kpi('CPU router', (m.cpu ?? '-') + '%', {sub: 'cpu0 ' + (m.cpu0_load ?? '-') + '%', icon: 'cpu', tone: 'c1', spark: d.cpu})}
        ${kpi('Sesi aktif', d.active, {sub: 'HotSpot + jaringan tanpa login', icon: 'users', tone: 'c3'})}
        ${kpi('Unduh ' + esc(i1.label), isp1 != null ? (+isp1).toFixed(0) + ' <small>Mbps</small>' : '-', {sub: 'saat ini', icon: 'down', tone: 'c2'})}
        ${kpi('Mode sanksi', d.mode === 'aktif' ? 'AKTIF' : 'UJI', {sub: d.mode === 'aktif' ? 'diterapkan ke router' : 'hanya dicatat', icon: 'shield', tone: d.mode === 'aktif' ? 'bad' : 'warn', cls: d.mode === 'aktif' ? 'err' : ''})}</div>
        <div class="grid"><div class="card"><h2>CPU router 1 jam terakhir</h2>${chart([{name: 'cpu total', pts: d.cpu}])}</div>
        <div class="card"><h2>Pemakai terbesar (interval terakhir)</h2><p class="note">Flow ${fmtT(d.last_flow)}</p><table><tr><th>IP</th><th>Siapa</th><th class="n">Unduh</th><th class="n">Unggah</th></tr>
          ${d.top.map(r => `<tr class="click" data-ip="${esc(r.client_ip)}"><td>${esc(r.client_ip)}</td><td>${r.who.map(who).join('') || '-'}</td><td class="n">${fmtB(r.down)}</td><td class="n">${fmtB(r.up)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Traffic Flow belum aktif.</td></tr>'}</table></div></div>
        <div class="grid"><div class="card"><h2>Domain/aplikasi 10 menit terakhir</h2><table><tr><th>Domain</th><th>Aplikasi</th><th class="n">Permintaan</th><th class="n">Perangkat</th></tr>
          ${d.dns.map(r => `<tr><td class="${r.bl ? 'err' : ''}">${esc(r.name)}</td><td>${esc(r.app || '')}</td><td class="n">${r.n}</td><td class="n">${r.u}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Pencatatan DNS belum aktif.</td></tr>'}</table></div>
        <div class="card"><h2>Pelanggaran 1 jam terakhir</h2><table><tr><th>Waktu</th><th>Siapa</th><th>Kategori</th><th>Domain</th></tr>
          ${d.violations.map(r => `<tr><td>${fmtT(r.ts)}</td><td>${esc(personLabel(r.person) || r.ip)}</td><td colspan="2">${esc(r.what)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Tidak ada.</td></tr>'}</table>
          <h3>Notifikasi terbaru</h3>${d.alerts.map(a => `<p class="note">${fmtT(a.ts)} <span class="tag">${esc(a.kind)}</span> ${esc(a.text)}</p>`).join('') || '<p class="muted">-</p>'}</div></div>`;
      v.querySelectorAll('tr[data-ip]').forEach(tr => tr.onclick = () => { location.hash = `#aktivitas?ip=${tr.dataset.ip}`; });
      $('#lstat').textContent = 'Diperbarui ' + new Date().toLocaleTimeString('id-ID') + ' (otomatis tiap 10 detik)';
    };
    // 10 detik SETELAH jawaban sebelumnya selesai (bukan setInterval): permintaan tidak pernah bertumpuk
    clearTimeout(window._liveT);
    const tick = async () => {
      if (!document.body.contains(v) || !location.hash.startsWith('#live')) return;
      if (!document.hidden) { try { await load(); } catch (_) {} }
      window._liveT = setTimeout(tick, 10000);
    };
    await load(); window._liveT = setTimeout(tick, 10000);
  },

  async aplikasi(v) {
    v.innerHTML = `<div class="row">${rangeControls('a', 24)}<button id="ago">Tampilkan</button></div><div id="aout"></div>`;
    const go = async () => {
      const d = await api('/api/apps?' + rangeQ('a'));
      $('#aout').innerHTML = `<div class="card"><h2>Aplikasi di jaringan kampus</h2><p class="note">Dari permintaan DNS per perangkat (pasti). "Menit-perangkat" = jumlah perangkat × waktu aktif. Klik Cari/Lacak untuk melihat per mahasiswa.</p>
        <table><tr><th>Aplikasi</th><th>Kategori</th><th class="n">Perangkat</th><th class="n">Menit-perangkat</th><th class="n">Permintaan</th><th>Jam ramai</th></tr>
        ${d.apps.map(a => `<tr><td><b>${esc(a.app)}</b></td><td><span class="tag">${esc(a.category)}</span></td><td class="n">${a.devices}</td><td class="n">${a.device_minutes.toLocaleString('id-ID')}</td><td class="n">${a.queries.toLocaleString('id-ID')}</td><td>${bars(a.by_hour)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">Belum ada data DNS pada rentang ini.</td></tr>'}</table></div>`;
    };
    await rangePage(v, 'a', go, '#aout');
  },

  async sanksi(v) {
    const [r, s] = await Promise.all([api('/api/rules'), api('/api/sanctions')]);
    const catBox = (rule, i) => Object.entries(r.categories).map(([k, n]) => `<label class="chk"><input type="checkbox" data-i="${i}" data-cat="${k}" ${rule.categories.split(',').includes(k) ? 'checked' : ''}> ${esc(n)}</label>`).join('');
    const row = (x, i) => `<div class="card rule" data-i="${i}" data-id="${x.id || ''}">
      <div class="row"><label>Aktif<select data-f="enabled"><option value="1" ${x.enabled ? 'selected' : ''}>ya</option><option value="0" ${x.enabled ? '' : 'selected'}>tidak</option></select></label>
      <label>Nama tingkat<input data-f="name" value="${esc(x.name)}" size="28"></label>
      <label>Jika kejadian ≥<input data-f="threshold" type="number" min="1" value="${x.threshold}" style="width:80px"></label>
      <label>dalam (jam)<input data-f="window_h" type="number" min="1" max="240" value="${x.window_h}" style="width:80px"></label>
      <label>dan berulang di ≥ hari<input data-f="days" type="number" min="0" max="10" value="${x.days || 0}" style="width:80px"></label></div>
      <div class="row">${catBox(x, i)}</div>
      <div class="row"><label>Sanksi<select data-f="action">${Object.entries(r.actions).map(([k, n]) => `<option value="${k}" ${x.action === k ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
      <label>Kecepatan (Mbps)<select data-f="rate_mbps">${r.rates.map(n => `<option ${x.rate_mbps == n ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
      <label>Durasi (menit)<input data-f="duration_min" type="number" min="5" value="${x.duration_min || 60}" style="width:90px"></label>
      <button class="ghost" data-del="${i}">Hapus tingkat</button></div>
      <label class="full">Pesan di HP pelanggar<textarea data-f="message" rows="2">${esc(x.message || '')}</textarea></label></div>`;
    let rules = r.rules.map(x => ({...x}));
    const render = () => {
      v.innerHTML = `<div class="card"><h2>Mode sanksi: <span class="${r.mode === 'aktif' ? 'err' : 'ok'}">${r.mode === 'aktif' ? 'AKTIF — diterapkan ke router' : 'UJI — hanya dicatat, tidak ada yang diblokir'}</span></h2>
        <p class="note">Mode UJI: NetMon menghitung dan mencatat sanksi (dan mengirim Telegram bertanda [MODE UJI]) tetapi router tidak menerima apa pun. Ubah ke AKTIF hanya setelah hasil uji sesuai.</p>
        <button id="mode">${r.mode === 'aktif' ? 'Kembalikan ke mode UJI' : 'Aktifkan sanksi (mode AKTIF)'}</button> <span id="mmsg"></span></div>
        <div class="card"><h2>Aturan sanksi bertingkat</h2><p class="note">Diperiksa tiap menit. Bila beberapa tingkat terpenuhi, yang dijatuhkan hanya tingkat dengan ambang tertinggi. Setiap tingkat dijatuhkan sekali per jendela waktunya. Satu "kejadian" = percobaan dalam 10 menit yang sama (aplikasi yang mencoba ulang terus dihitung sekali). Orang yang tidak bisa dipastikan (IP tanpa login/sesi) tidak pernah dikenai sanksi. IP di general.exempt_ips, jaringan di luar client_networks, dan daftar Pengecualian tidak pernah dikenai sanksi. Kategori "iklan/aplikasi" sebaiknya tidak dicentang (sering tidak disengaja).</p></div>
        ${rules.map(row).join('')}<div class="row"><button class="ghost" id="add">+ Tambah tingkat</button><button id="save">Simpan aturan</button><span id="smsg"></span></div>
        <div class="card"><h2>Sanksi 7 hari terakhir</h2><table><tr><th>Mulai</th><th>Siapa</th><th>Tingkat</th><th>Sanksi</th><th>Sampai</th><th>Status</th><th></th></tr>
        ${s.rows.map(x => `<tr><td>${fmtT(x.start)}</td><td>${esc(x.name || '')}<br><span class="muted">${esc(personLabel(x.person))} ${x.ips.join(', ')}</span></td><td>${esc(x.rule_name)} <span class="muted">(${x.count}x)</span></td>
          <td>${esc(r.actions[x.action] || x.action)}${x.action === 'lambat' ? ' ' + x.rate_mbps + ' Mbps' : ''}</td><td>${x.end ? fmtT(x.end) : (x.action === 'telegram' ? '-' : 'sampai dibuka admin')}</td>
          <td>${x.test ? '<span class="tag warn">uji</span> ' : ''}${x.revoked_ts ? 'dicabut ' + esc(x.revoked_by || '') : (x.active ? '<span class="tag bad">berlaku</span>' : 'selesai')}${x.ack_ts && !x.revoked_ts ? ' <span class="muted">dibaca</span>' : ''}</td>
          <td>${x.active ? `<button class="ghost" data-rev="${x.id}">Cabut</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">Belum ada.</td></tr>'}</table></div>`;
      const collect = () => { v.querySelectorAll('.rule').forEach(el => { const i = +el.dataset.i, x = rules[i];
        el.querySelectorAll('[data-f]').forEach(f => { x[f.dataset.f] = f.value; }); x.enabled = x.enabled === '1' || x.enabled === 1;
        x.categories = [...el.querySelectorAll('[data-cat]')].filter(c => c.checked).map(c => c.dataset.cat).join(','); }); };
      $('#add').onclick = () => { collect(); rules.push({name: `Tingkat ${rules.length + 1}`, threshold: 1, window_h: 24, days: 0, categories: 'situs,vpn', action: 'peringatan', duration_min: 60, enabled: 1, message: ''}); render(); };
      v.querySelectorAll('[data-del]').forEach(b => b.onclick = () => { collect(); rules.splice(+b.dataset.del, 1); render(); });
      $('#save').onclick = async () => { collect(); try { await post('/api/rules_save', {rules: rules.map(x => ({...x, categories: x.categories.split(',').filter(Boolean)}))}); flash($('#smsg'), 'Tersimpan.'); setTimeout(() => pages.sanksi(v), 600); } catch (e) { flash($('#smsg'), e.message, 1); } };
      $('#mode').onclick = async () => { const to = r.mode === 'aktif' ? 'uji' : 'aktif';
        if (to === 'aktif' && !confirm('Aktifkan sanksi? Router akan mulai menerapkan peringatan/penurunan kecepatan/pemutusan sesuai aturan.')) return;
        try { await post('/api/mode_set', {mode: to}); pages.sanksi(v); } catch (e) { flash($('#mmsg'), e.message, 1); } };
      v.querySelectorAll('[data-rev]').forEach(b => b.onclick = async () => { try { await post('/api/sanction_revoke', {id: +b.dataset.rev}); pages.sanksi(v); } catch (e) { alert(e.message); } });
    };
    render();
  },

  async pengecualian(v) {
    const d = await api('/api/exemptions');
    v.innerHTML = `<div class="card"><h2>Selalu dikecualikan (tetap)</h2><ul>${d.fixed.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>
      <div class="card"><h2>Tambah pengecualian</h2><p class="note">Data profil & akun diambil otomatis dari MikroTik (diperbarui tiap 6 jam). Yang dikecualikan tetap tercatat pelanggarannya, tetapi tidak dikenai sanksi.</p>
      <div class="row"><label>Jenis<select id="ek"><option value="profile">Profil HotSpot (semua akunnya)</option><option value="user">Akun HotSpot / NIM</option><option value="mac">Perangkat (MAC)</option></select></label>
      <label>Nilai<input id="ev" list="evl" size="26" placeholder="ketik untuk mencari"></label><datalist id="evl"></datalist>
      <label>Alasan<input id="er" size="30"></label><button id="eadd">Tambah</button><span id="emsg"></span></div></div>
      <div class="card"><h2>Daftar pengecualian</h2><table><tr><th>Jenis</th><th>Nilai</th><th>Alasan</th><th>Oleh</th><th>Sejak</th><th></th></tr>
      ${d.rows.map(r => `<tr><td>${esc({profile: 'profil', user: 'akun', mac: 'MAC'}[r.kind])}</td><td>${esc(r.value)}</td><td>${esc(r.reason)}</td><td>${esc(r.admin)}</td><td>${fmtT(r.created)}</td><td><button class="ghost" data-del="${r.id}">Hapus</button></td></tr>`).join('') || '<tr><td colspan="6" class="muted">Belum ada.</td></tr>'}</table></div>
      <div class="card"><h2>Profil HotSpot di MikroTik</h2><table><tr><th>Profil</th><th class="n">Jumlah akun</th></tr>${d.profiles.map(p => `<tr><td>${esc(p.profile)}</td><td class="n">${p.n}</td></tr>`).join('')}</table></div>`;
    const fill = async () => { const k = $('#ek').value, q = $('#ev').value;
      if (k === 'profile') $('#evl').innerHTML = d.profiles.map(p => `<option value="${esc(p.profile)}">${p.n} akun</option>`).join('');
      else if (k === 'user' && q.length >= 2) { const u = await api('/api/users?q=' + encodeURIComponent(q)); $('#evl').innerHTML = u.rows.map(x => `<option value="${esc(x.user)}">${esc(x.comment || '')} · ${esc(x.profile || '')}</option>`).join(''); }
      else $('#evl').innerHTML = ''; };
    $('#ek').onchange = fill; $('#ev').oninput = fill; fill();
    $('#eadd').onclick = async () => { try { await post('/api/exempt_add', {kind: $('#ek').value, value: $('#ev').value, reason: $('#er').value}); pages.pengecualian(v); } catch (e) { flash($('#emsg'), e.message, 1); } };
    v.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { await post('/api/exempt_del', {id: +b.dataset.del}); pages.pengecualian(v); });
  },

  async vpn(v) {
    const d = await api('/api/vpn');
    v.innerHTML = `<div class="card"><h2>VPN dilarang untuk semua — kecuali yang diberi izin</h2><p class="note">Yang diblokir saat ini:</p><ul>${d.blocked_builtin.map(x => `<li>${esc(x)}</li>`).join('')}${d.blocked_extra.map(x => `<li>${esc(x.domain)} <span class="muted">(ditambahkan ${esc(x.admin)} ${fmtT(x.created)})</span> <button class="ghost" data-ub="${x.id}">Batalkan</button></li>`).join('')}</ul></div>
      <div class="card"><h2>Beri izin VPN</h2><p class="note">Router membuka blokir VPN/DNS terenkripsi hanya untuk IP orang ini selama izin berlaku (diperbarui tiap menit, habis otomatis). Pemakaian VPN-nya tetap tercatat tetapi tidak dihitung pelanggaran. Pemegang izin perlu memakai DNS lain (mis. DNS Telkom) karena blokir domain VPN di DNS router berlaku untuk semua.</p>
      <div class="row"><label>Jenis<select id="vk"><option value="user">Akun HotSpot / NIM</option><option value="mac">Perangkat (MAC, tanpa login)</option></select></label>
      <label>Akun / MAC<input id="vv" list="vvl" size="22"></label><datalist id="vvl"></datalist>
      <label>Alasan (wajib)<input id="vr" size="30"></label><label>Masa berlaku (hari)<input id="vd" type="number" min="1" max="365" value="3" style="width:80px"></label><button id="vadd">Beri izin</button><span id="vmsg"></span></div></div>
      <div class="card"><h2>Daftar izin VPN</h2><table><tr><th>Siapa</th><th>Alasan</th><th>Berlaku sampai</th><th>Oleh</th><th></th></tr>
      ${d.allow.map(r => `<tr><td>${esc(r.value)} <span class="muted">${esc(r.kind)}</span></td><td>${esc(r.reason)}</td><td>${fmtT(r.expires)} ${r.active ? '<span class="tag ok">berlaku</span>' : '<span class="muted">habis</span>'}</td><td>${esc(r.admin)}</td><td>${r.active ? `<button class="ghost" data-del="${r.id}">Cabut</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">Kosong — VPN dilarang untuk semua.</td></tr>'}</table></div>
      <div class="card"><h2>Domain mirip VPN yang terdeteksi (belum diblokir)</h2><p class="note">Dari catatan DNS 3 hari. "Blokir" mengirim IP domain itu ke daftar AGENT-BLOK-VPN router (berlaku untuk subnet klien, tidak untuk perangkat yang dikecualikan).</p>
      <table><tr><th>Domain</th><th>Contoh nama</th><th class="n">Permintaan</th><th class="n">Perangkat</th><th>Terakhir</th><th></th></tr>
      ${d.new_domains.map(r => `<tr><td><b>${esc(r.domain)}</b></td><td class="muted">${r.names.slice(0, 3).map(esc).join('<br>')}</td><td class="n">${r.count}</td><td class="n">${r.devices}</td><td>${fmtT(r.last)}</td><td><button data-blk="${esc(r.domain)}">Blokir</button></td></tr>`).join('') || '<tr><td colspan="6" class="muted">Tidak ada (atau pencatatan DNS belum aktif).</td></tr>'}</table></div>
      <div class="card"><h2>Percobaan VPN 7 hari</h2><table><tr><th>Siapa</th><th class="n">Percobaan</th><th>Terakhir</th></tr>${d.attempts.map(r => `<tr><td>${esc(personLabel(r.person))}</td><td class="n">${r.n}</td><td>${fmtT(r.last)}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">-</td></tr>'}</table></div>`;
    $('#vv').oninput = async () => { if ($('#vk').value !== 'user' || $('#vv').value.length < 2) return; const u = await api('/api/users?q=' + encodeURIComponent($('#vv').value)); $('#vvl').innerHTML = u.rows.map(x => `<option value="${esc(x.user)}">${esc(x.comment || '')}</option>`).join(''); };
    $('#vadd').onclick = async () => { try { await post('/api/vpn_allow_add', {kind: $('#vk').value, value: $('#vv').value, reason: $('#vr').value, days: +$('#vd').value}); pages.vpn(v); } catch (e) { flash($('#vmsg'), e.message, 1); } };
    v.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { await post('/api/vpn_allow_del', {id: +b.dataset.del}); pages.vpn(v); });
    v.querySelectorAll('[data-ub]').forEach(b => b.onclick = async () => { await post('/api/vpn_block_del', {id: +b.dataset.ub}); pages.vpn(v); });
    v.querySelectorAll('[data-blk]').forEach(b => b.onclick = async () => { if (!confirm('Blokir ' + b.dataset.blk + ' untuk semua subnet klien?')) return; const r = await post('/api/vpn_block_add', {domain: b.dataset.blk}); alert(r.note); pages.vpn(v); });
  },

  async hilang(v) {
    const d = await api('/api/watch');
    v.innerHTML = `<div class="card"><h2>Lacak perangkat hilang</h2><p class="note">Masukkan akun (NIM), MAC, atau nama HP. NetMon memeriksa tiap menit; bila perangkat muncul lagi di jaringan kampus, muncul notifikasi (dan Telegram bila diatur) berisi IP, jaringan, waktu. Lokasi GPS tidak bisa didapat dari jaringan; yang ada: jaringan/VLAN dan waktu terlihat.</p>
      <div class="row"><label>Jenis<select id="wk"><option value="user">Akun HotSpot / NIM</option><option value="mac">MAC</option><option value="host">Nama HP (DHCP)</option></select></label>
      <label>Nilai<input id="wv" size="24"></label><label>Catatan<input id="wn" size="30" placeholder="mis. dilaporkan hilang 25/11"></label><button id="wadd">Pantau</button><span id="wmsg"></span></div></div>
      ${d.rows.map(r => `<div class="card"><h2>${esc(r.value)} <span class="tag">${esc(r.kind)}</span> ${r.active ? '<span class="tag bad">dipantau</span>' : '<span class="muted">selesai</span>'}</h2>
        <p class="muted">${esc(r.note)} · sejak ${fmtT(r.created)} oleh ${esc(r.admin)} · terakhir terlihat: ${r.last_seen_ts ? fmtT(r.last_seen_ts) + ' IP ' + esc(r.last_ip) : 'belum terlihat sejak dipantau'} ${r.active ? `<button class="ghost" data-del="${r.id}">Selesai</button>` : ''}</p>
        <table><tr><th>Sumber</th><th>Akun</th><th>IP</th><th>MAC / HP</th><th>Mulai</th><th>Terakhir</th><th></th></tr>${r.history.map(s => `<tr><td>${esc(s.source)}</td><td>${esc(s.user || '')}</td><td>${esc(s.ip)}</td><td>${esc(s.mac || '')}<br><span class="muted">${esc(s.host || '')}</span></td><td>${fmtT(s.start)}</td><td>${s.end ? fmtT(s.end) : 'aktif'}</td><td><button class="ghost" data-s="${s.id}">Aktivitas</button></td></tr>`).join('') || '<tr><td colspan="7" class="muted">Tidak ada riwayat 7 hari.</td></tr>'}</table></div>`).join('')}`;
    $('#wadd').onclick = async () => { try { await post('/api/watch_add', {kind: $('#wk').value, value: $('#wv').value, note: $('#wn').value}); pages.hilang(v); } catch (e) { flash($('#wmsg'), e.message, 1); } };
    v.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { await post('/api/watch_del', {id: +b.dataset.del}); pages.hilang(v); });
    v.querySelectorAll('button[data-s]').forEach(b => b.onclick = () => { location.hash = `#aktivitas?session=${b.dataset.s}&from=${Math.floor(Date.now() / 1000) - 604800}&to=${Math.floor(Date.now() / 1000)}`; });
  },

  async laporan(v, params) {
    const d = await api('/api/report?' + params);
    const i = d.info || {};
    v.innerHTML = `<div class="row noprint"><a class="btn primary" href="/api/report.xlsx?${esc(params)}" title="Ringkasan, sesi, pelanggaran, sanksi, aplikasi, semua domain, setiap koneksi dan setiap permintaan DNS — satu lembar per bagian">Unduh Excel lengkap</a><a class="btn ghost" href="/api/report.csv?${esc(params)}">Unduh CSV ringkas</a><button class="ghost" id="pr">Cetak / simpan PDF</button></div>
      <p class="note noprint">Excel lengkap berisi lembar: Ringkasan · Sesi · Pelanggaran · Sanksi · Aplikasi · Domain · Koneksi detail · DNS detail. Judul kolom tebal, baris judul tetap terlihat saat digulir, filter aktif, tanggal dan angka bisa langsung diurutkan/dijumlah.</p>
      <div class="card"><h2>Laporan NetMon — ${esc(i.comment || '')} ${esc(d.term)}</h2><p class="muted">Profil ${esc(i.profile || '-')} · rentang ${fmtT(d.from)} – ${fmtT(d.to)} · dibuat ${fmtT(d.generated)} oleh ${esc(d.by)}</p>
      <div class="kpis"><div class="kpi">Sesi<b>${d.sessions.length}</b></div><div class="kpi">Unduh<b>${fmtB(d.total_down)}</b></div><div class="kpi">Unggah<b>${fmtB(d.total_up)}</b></div><div class="kpi">Pelanggaran (dihitung)<b class="${d.violations.some(x => x.counted) ? 'err' : ''}">${d.violations.filter(x => x.counted).length}</b></div></div>
      <h3>Perangkat</h3><table><tr><th>MAC</th><th>Nama HP</th><th>Jenis</th></tr>${d.devices.map(x => `<tr><td>${esc(x.mac)}</td><td>${esc(x.host || '')}</td><td>${esc(x.type || '')}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">-</td></tr>'}</table>
      <h3>Aplikasi</h3>${appTable(d.apps)}
      <h3>Pelanggaran</h3><table><tr><th>Waktu</th><th>Yang dilakukan</th><th>Dihitung</th><th>IP</th></tr>${d.violations.map(x => `<tr><td>${fmtT(x.ts)}</td><td>${esc(x.what)}</td><td>${x.counted ? '<span class="tag bad">ya</span>' : `<span class="muted">${x.intent === 'aksi' ? 'tidak (kategori tidak masuk aturan)' : 'tidak (otomatis)'}</span>`}</td><td>${esc(x.ip)}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Tidak ada.</td></tr>'}</table>
      <h3>Sanksi</h3><table><tr><th>Waktu</th><th>Tingkat</th><th>Sanksi</th><th>Status</th></tr>${d.sanctions.map(x => `<tr><td>${fmtT(x.start)}</td><td>${esc(x.rule_name)}</td><td>${esc(x.action)}</td><td>${x.test ? 'uji' : ''} ${x.revoked_ts ? 'dicabut' : ''}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">Tidak ada.</td></tr>'}</table>
      <h3>Sesi (login, IP, perangkat)</h3><table><tr><th>Sumber</th><th>IP</th><th>MAC / HP</th><th>Mulai</th><th>Selesai</th></tr>${d.sessions.map(s => `<tr><td>${esc(s.source)}</td><td>${esc(s.ip)}</td><td>${esc(s.mac || '')} <span class="muted">${esc(s.host || '')}</span></td><td>${fmtT(s.start)}</td><td>${s.end ? fmtT(s.end) : fmtT(s.last_seen)}</td></tr>`).join('')}</table>
      <h3>Domain terbanyak <span class="tag">kemungkinan</span></h3><table><tr><th>Domain</th><th class="n">Data</th><th>Pertama</th><th>Terakhir</th></tr>${d.domains.map(x => `<tr><td>${esc(x.name)}</td><td class="n">${fmtB(x.bytes)}</td><td>${fmtT(x.first)}</td><td>${fmtT(x.last)}</td></tr>`).join('')}</table>
      <p class="note">Catatan: isi pesan/chat dan isi halaman HTTPS tidak direkam (terenkripsi). Nama domain dari DNS adalah petunjuk kuat, nama dari cache DNS untuk IP CDN adalah kemungkinan.</p></div>`;
    $('#pr').onclick = () => window.print();
  },

  async pengaturan(v) {
    const d = await api('/api/settings');
    const kinds = d.tg_kinds.split(',');
    const K = {sanksi: 'Sanksi dijatuhkan', pelanggaran: 'Pelanggaran yang dikecualikan', perangkat_hilang: 'Perangkat hilang terlihat', sistem: 'Sistem (router API, CPU, mode)', akses_remote: 'Akses remote (SSH VM, login router)'};
    v.innerHTML = `<div class="card"><h2>Notifikasi Telegram</h2>
      <ol class="note"><li>Di Telegram buka <b>@BotFather</b>, kirim <code>/newbot</code>, beri nama (mis. NetMon Kampus) → salin token.</li><li>Buka bot baru itu, kirim <code>/start</code> (atau tambahkan bot ke grup tim IT lalu kirim pesan di grup).</li><li>Tempel token di bawah → Simpan → Cari chat → pilih → Uji.</li></ol>
      <p>Status: ${d.tg_set ? `<span class="ok">token tersimpan (${esc(d.tg_token_hint)})</span>` : '<span class="err">belum diatur</span>'} · chat: ${esc(d.tg_chat_name || d.tg_chat || '-')}</p>
      <div class="row"><label>Token bot (tidak ditampilkan lagi setelah disimpan)<input id="tt" type="password" size="50" autocomplete="off"></label><button id="tsave">Simpan token</button></div>
      <div class="row"><button class="ghost" id="tdet">Cari chat</button><select id="tchat"></select><button class="ghost" id="tsetc">Pakai chat ini</button><button id="ttest">Kirim uji</button>${d.tg_set ? '<button class="ghost" id="tclr">Hapus token</button>' : ''}</div>
      <div class="row">${Object.entries(K).map(([k, n]) => `<label class="chk"><input type="checkbox" data-k="${k}" ${kinds.includes(k) ? 'checked' : ''}> ${n}</label>`).join('')}<button class="ghost" id="tkinds">Simpan pilihan</button></div><p id="tmsg"></p></div>
      <div class="card"><h2>Penghubung router</h2><p class="note">Router mengambil daftar peringatan/sanksi/izin VPN dari NetMon tiap menit (script AGENT-NETMON-FEED). Mode sanksi: <b>${d.mode.toUpperCase()}</b>.</p>
      <p>Feed terakhir diambil router: ${d.feed_status ? esc(d.feed_status.value) + ' · ' + fmtT(d.feed_status.ts) : '<span class="err">belum pernah</span>'}</p>
      <p class="note">Token feed (dipakai di script router, jangan dibagikan): <code>${esc(d.feed_token)}</code></p></div>`;
    const m = $('#tmsg'), run = async (fn) => { try { await fn(); } catch (e) { flash(m, e.message, 1); } };
    $('#tsave').onclick = () => run(async () => { await post('/api/tg_save', {token: $('#tt').value}); $('#tt').value = ''; flash(m, 'Token diterima Telegram dan disimpan.'); setTimeout(() => pages.pengaturan(v), 800); });
    $('#tdet').onclick = () => run(async () => { const r = await post('/api/tg_detect'); $('#tchat').innerHTML = r.chats.map(c => `<option value="${c.id}">${esc(c.name)} (${esc(c.type)})</option>`).join('') || '<option value="">tidak ada - kirim /start ke bot dulu</option>'; });
    $('#tsetc').onclick = () => run(async () => { const s = $('#tchat'); await post('/api/tg_save', {chat: s.value, chat_name: s.options[s.selectedIndex]?.text || ''}); flash(m, 'Chat disimpan.'); setTimeout(() => pages.pengaturan(v), 600); });
    $('#ttest').onclick = () => run(async () => { await post('/api/tg_test'); flash(m, 'Pesan uji terkirim. Cek Telegram.'); });
    $('#tkinds').onclick = () => run(async () => { await post('/api/tg_save', {kinds: [...v.querySelectorAll('[data-k]')].filter(c => c.checked).map(c => c.dataset.k)}); flash(m, 'Tersimpan.'); });
    if ($('#tclr')) $('#tclr').onclick = () => run(async () => { await post('/api/tg_clear'); pages.pengaturan(v); });
  },

  async konfigurasi(v) {
    const d = await api('/api/config'); if (!d.data) { v.innerHTML = '<div class="card">Belum ada snapshot konfigurasi (polling API belum berjalan).</div>'; return; }
    const c = d.data, tbl = (rows, cols) => `<table><tr>${cols.map(k => `<th>${esc(k)}</th>`).join('')}</tr>${rows.map(r => `<tr>${cols.map(k => `<td>${esc(r[k] ?? '')}</td>`).join('')}</tr>`).join('')}</table>`;
    v.innerHTML = `<p class="muted">Snapshot ${fmtT(d.ts)} — hanya baca. Perubahan dilakukan lewat alur aman (backup → uji CHR → terapkan → rollback).</p>
      <div class="card"><h2>Profil HotSpot</h2>${tbl(c.profiles, ['name', 'rate-limit', 'shared-users', 'keepalive-timeout', 'address-list'])}</div>
      <div class="card"><h2>Antrean (queue tree)</h2>${tbl(c.queue_tree, ['name', 'parent', 'packet-mark', 'limit-at', 'max-limit', 'priority', 'queue', 'disabled'])}</div>
      <div class="grid"><div class="card"><h2>Rute default</h2>${tbl(c.routes, ['comment', 'gateway', 'distance', 'routing-mark', 'active', 'disabled'])}</div>
      <div class="card"><h2>Address list</h2>${tbl(Object.entries(c.address_lists).map(([k, n]) => ({list: k, entri: n})), ['list', 'entri'])}</div></div>
      <div class="card"><h2>Aturan firewall AGENT</h2>${tbl(c.filter_agent, ['comment', 'chain', 'action', 'packets', 'disabled'])}</div>
      <div class="card"><h2>Blokir DNS AGENT</h2>${tbl(c.dns_static_agent, ['comment', 'regexp', 'name', 'address', 'disabled'])}</div>
      <div class="card"><h2>Interface</h2>${tbl(c.interfaces, ['name', 'type', 'running', 'disabled', 'comment'])}</div>`;
  },

  async status(v) {
    const d = await api('/api/status');
    v.innerHTML = `<div class="card"><h2>Status sistem</h2><table>${Object.entries(d.status).map(([k, x]) => `<tr><td>${esc(k)}</td><td>${esc(x.value)}</td><td class="muted">${fmtT(x.ts)}</td></tr>`).join('')}
      <tr><td>Ukuran database</td><td>${d.db_mb} MB</td><td></td></tr><tr><td>Masa simpan</td><td>${d.retention_days} hari</td><td></td></tr>
      <tr><td>Flow terakhir</td><td>${fmtT(d.last_flow_bucket)}</td><td></td></tr></table>
      <h3>Jumlah baris</h3><table>${Object.entries(d.counts || {}).map(([k, n]) => `<tr><td>${esc(k)}</td><td class="n">${n.toLocaleString('id-ID')}</td></tr>`).join('') || '<tr><td class="muted">Sedang dihitung di latar, buka lagi sebentar lagi.</td></tr>'}</table></div>`;
  },

  async audit(v) {
    const d = await api('/api/audit');
    v.innerHTML = `<div class="card"><h2>Akses remote (Tailscale, SSH, login router)</h2><p class="note">Dari VM netmon dan log router. IP 100.x = perangkat Tailscale. Disimpan 90 hari.</p><table><tr><th>Waktu</th><th>Jenis</th><th>Dari</th><th>Ke</th><th>Port</th><th>Detail</th></tr>
      ${d.remote.map(r => `<tr><td>${fmtT(r.ts)}</td><td><span class="tag">${esc(r.kind)}</span></td><td>${esc(r.src)}</td><td>${esc(r.dst)}</td><td>${esc(r.dport ?? '')}</td><td>${esc(r.detail)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">Belum ada.</td></tr>'}</table></div>
      <div class="card"><h2>Jejak akses admin dashboard</h2><p class="note">Siapa login (perangkat, browser, akun Tailscale), melihat, mencari, mengubah apa. Disimpan 90 hari.</p><table><tr><th>Waktu</th><th>Admin</th><th>Dari IP</th><th>Aksi</th><th>Detail</th></tr>
      ${d.rows.map(r => `<tr><td>${fmtT(r.ts)}</td><td>${esc(r.admin)}</td><td>${esc(r.ip)}</td><td>${esc(r.action)}</td><td class="muted">${esc(r.detail)}</td></tr>`).join('')}</table></div>`;
  },
};

function buildNav() {
  $('#nav').innerHTML = NAV.map(([g, items]) => `<div class="grp">${esc(g)}</div>` + items.map(([k, n]) => `<a href="#${k}">${ic(k)}<span>${esc(n)}</span></a>`).join('')).join('');
  document.querySelectorAll('[data-ic]').forEach(el => { el.innerHTML = ic(el.dataset.ic); });
}
async function refreshMode() {
  try { const r = await api('/api/rules'); const b = $('#modeBadge'); b.classList.remove('hidden', 'uji', 'aktif'); b.classList.add(r.mode === 'aktif' ? 'aktif' : 'uji');
    b.innerHTML = r.mode === 'aktif' ? '<span class="wide-only">Sanksi </span>AKTIF' : '<span class="wide-only">Sanksi mode </span>UJI'; b.title = r.mode === 'aktif' ? 'Router menerapkan sanksi' : 'Sanksi hanya dicatat, belum diterapkan'; } catch (e) {}
}
let routeSeq = 0;
async function route() {
  const seq = ++routeSeq;
  const [name, params = ''] = (location.hash.slice(1) || 'dashboard').split('?');
  const key = pages[name] ? name : 'dashboard';
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.getAttribute('href') === '#' + key));
  const item = NAV.flatMap(g => g[1]).find(x => x[0] === key), t = item ? [item[1], item[2]] : (EXTRA_TITLES[key] || ['NetMon', '']);
  $('#ptitle').textContent = t[0]; $('#psub').textContent = t[1]; document.title = t[0] + ' · ' + BRAND.site;
  $('#app').classList.remove('nav-open'); profOpen(false);
  const v = document.createElement('div'); v.className = 'enter'; setTimeout(() => v.classList.remove('enter'), 2500); v.innerHTML = LOADING; $('#view').replaceChildren(v); window.scrollTo(0, 0);  // wadah baru per halaman: hasil halaman lama tidak bisa menimpa
  refreshMode();
  PAGER.clear();
  try { await pages[key](v, params); if (seq === routeSeq) autoPage(v, key, params, t[1]); } catch (e) {
    // halaman lama yang masih memuat saat admin pindah menu: abaikan, jangan menimpa halaman baru
    if (seq !== routeSeq || e.message === 'login') return;
    v.innerHTML = `<div class="card err">Gagal memuat: ${esc(e.message)}</div>`;
  }
}
function showLogin() {
  $('#app').classList.add('hidden'); $('#login').classList.remove('hidden');
  window.dispatchEvent(new Event('netmon:login-show'));
}
function hideLogin() { $('#login').classList.add('hidden'); window.dispatchEvent(new Event('netmon:login-hide')); }
function applyTheme(t) {
  if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
  const dark = t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  for (const b of [$('#theme'), $('#themeLogin')]) { b.innerHTML = ic(dark ? 'sun' : 'moon'); b.title = dark ? 'Ganti ke mode terang' : 'Ganti ke mode gelap'; }
  window.dispatchEvent(new Event('netmon:theme'));
}
// logo kampus opsional: taruh file static/logo.png di server; kalau tidak ada, tetap monogram "NM"
(() => { const im = new Image(); im.onload = () => document.querySelectorAll('.logo').forEach(el => { el.classList.add('img'); el.replaceChildren(im.cloneNode()); }); im.alt = ''; im.src = '/static/logo.png'; })();
async function boot() {
  const me = await (await fetch('/api/me')).json();
  if (!me.user) return showLogin();
  $('#me').textContent = $('#me2').textContent = me.user; $('#avatar').textContent = $('#avatar2').textContent = (me.user || '?').slice(0, 1);
  hideLogin(); $('#app').classList.remove('hidden'); route();
}
buildNav(); applyTheme(localStorage.getItem('netmon-theme'));
$('#theme').onclick = $('#themeLogin').onclick = () => { const cur = document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const nx = cur === 'dark' ? 'light' : 'dark'; localStorage.setItem('netmon-theme', nx); applyTheme(nx); };
$('#pwToggle').onclick = () => { const i = $('#pwIn'), show = i.type === 'password'; i.type = show ? 'text' : 'password'; $('#pwToggle').textContent = show ? 'Sembunyikan' : 'Tampilkan'; i.focus(); };
$('#menu').onclick = () => $('#app').classList.toggle('nav-open');
$('#scrim').onclick = () => $('#app').classList.remove('nav-open');
$('#loginForm').onsubmit = async e => {
  e.preventDefault(); const f = new FormData(e.target), btn = $('#loginBtn'), err = $('#loginErr');
  btn.disabled = true; btn.textContent = 'Memeriksa…'; err.textContent = '';
  try {
    const r = await fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.fromEntries(f))});
    if (r.ok) { e.target.reset(); await boot(); }
    else { err.textContent = (await r.json().catch(() => ({}))).error || 'Login gagal.'; $('#pwIn').select();
      const card = $('#loginForm'); card.classList.remove('shake'); void card.offsetWidth; card.classList.add('shake'); }
  } catch (_) { err.textContent = 'Tidak bisa menghubungi server NetMon.'; }
  finally { btn.disabled = false; btn.textContent = 'Masuk'; }
};
// menu akun di navbar
const profOpen = on => { $('#profMenu').classList.toggle('hidden', !on); $('#profBtn').setAttribute('aria-expanded', on); };
$('#profBtn').onclick = e => { e.stopPropagation(); profOpen($('#profMenu').classList.contains('hidden')); };
document.addEventListener('click', e => { if (!e.target.closest('#prof')) profOpen(false); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') profOpen(false); });
// kartu login miring 3D mengikuti kursor (laptop), selesai bergetar -> kembali normal
(() => { const card = $('#loginForm'); if (!card) return;
  card.addEventListener('animationend', e => { if (e.animationName === 'shake') card.classList.remove('shake'); });
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || !matchMedia('(hover: hover) and (pointer: fine)').matches) return;
  card.addEventListener('pointermove', e => { const r = card.getBoundingClientRect();
    card.style.setProperty('--ry', ((e.clientX - r.left) / r.width - 0.5) * 10 + 'deg'); card.style.setProperty('--rx', -((e.clientY - r.top) / r.height - 0.5) * 8 + 'deg'); });
  card.addEventListener('pointerleave', () => { card.style.setProperty('--rx', '0deg'); card.style.setProperty('--ry', '0deg'); });
})();
$('#logout').onclick = async () => { profOpen(false); await fetch('/api/logout', {method: 'POST'}); showLogin(); };
let enhT = 0;
new MutationObserver(() => { cancelAnimationFrame(enhT); enhT = requestAnimationFrame(() => enhanceTables($('#view'))); }).observe($('#view'), {childList: true, subtree: true});
window.addEventListener('hashchange', route);
boot();
