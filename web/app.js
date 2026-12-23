"use strict";

/* =====================================================================
   BMT317 - Dashboard istemcisi (bağımlılık: yalnızca yerel Chart.js)
   Tüm sayılar sunucudan /results/experiments.json'dan gelir.
   ===================================================================== */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const METHOD_ORDER = ["uniform", "greedy", "lagrangian", "dp"];
const METHOD_COLORS = { uniform: "#b45309", greedy: "#0369a1", lagrangian: "#6d28d9", dp: "#047857" };
const METHOD_SHORT = { uniform: "Uniform+BS", greedy: "Greedy", lagrangian: "Modern (RDO)", dp: "DP Referans" };
const RES_COLORS = { 1: "#047857", 2: "#0369a1", 4: "#b45309", 8: "#b91c1c" };

const state = {
  meta: null,
  sampleId: "gece_sokak",
  budgetKb: 47,
  result: null,
  origImg: null,
  methodImgs: {},
  viewMode: "coded",
  selection: null,
  loading: false,
  charts: {},
  rdTile: 0,
  rdChart: null,
  anim: null,
  video: {
    loaded: {}, data: null, budgetKb: null, frameIdx: 0, playing: false,
    raf: null, charts: {}, buttonsBuilt: false, srcKey: null,
  },
  experiments: null, expLoaded: false, expLoading: false, expCharts: {},
};

/* ------------------------- Yardımcılar ------------------------- */
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const fmtInt = n => Math.round(Number(n)).toLocaleString("tr-TR");
const fmtBytes = b => {
  if (b == null) return "-";
  if (b >= 1024 * 1024) return (b / 1024 / 1024).toLocaleString("tr-TR", { maximumFractionDigits: 2 }) + " MB";
  if (b >= 1024) return (b / 1024).toLocaleString("tr-TR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " KB";
  return fmtInt(b) + " B";
};
const fmtKb = (b, d = 1) => (b / 1024).toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d }) + " KB";
const fmtMs = ms => {
  if (ms == null) return "-";
  if (ms >= 100) return fmtInt(ms) + " ms";
  if (ms >= 1) return Number(ms).toLocaleString("tr-TR", { maximumFractionDigits: 1 }) + " ms";
  return Number(ms).toLocaleString("tr-TR", { maximumFractionDigits: 3 }) + " ms";
};
const fmtNum = (x, d = 2) => Number(x).toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtSci = x => {
  if (x == null) return "-";
  const ax = Math.abs(x);
  if (ax >= 0.001 && ax < 1000) return x.toPrecision(4);
  return x.toExponential(2);
};
async function fetchJSON(url) {
  const r = await fetch(url);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) throw new Error((data && data.error) || ("HTTP " + r.status));
  return data;
}
function loadImage(src) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.onload = () => resolve(im);
    im.onerror = () => reject(new Error("Görsel yüklenemedi: " + src));
    im.src = src;
  });
}
const fmtTickBytes = v => {
  if (v >= 1048576) return (v / 1048576).toLocaleString("tr-TR", { maximumFractionDigits: 1 }) + "M";
  if (v >= 1024) return Math.round(v / 1024).toLocaleString("tr-TR") + "K";
  return String(Math.round(v));
};
function niceLogTicks(minV, maxV, maxCount = 7) {
  const ticks = [];
  const e0 = Math.floor(Math.log10(Math.max(1e-9, minV)));
  const e1 = Math.ceil(Math.log10(Math.max(1e-9, maxV)));
  for (let e = e0; e <= e1; e++) {
    [1, 2, 5].forEach(m => {
      const v = m * Math.pow(10, e);
      if (v >= minV * 0.95 && v <= maxV * 1.05) ticks.push(v);
    });
  }
  if (ticks.length > maxCount) {
    const step = Math.ceil(ticks.length / maxCount);
    const out = ticks.filter((_, i) => i % step === 0);
    if (out[out.length - 1] !== ticks[ticks.length - 1]) out.push(ticks[ticks.length - 1]);
    return out;
  }
  return ticks.length ? ticks : [minV, maxV];
}
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

/* Renkler */
function modeColor(i, n) {
  const t = n <= 1 ? 1 : i / (n - 1);
  const h = 212 - 198 * t;         // lacivert -> kiremit/kırmızı
  const l = 42 + 4 * t;
  return `hsl(${h.toFixed(0)}, 56%, ${l.toFixed(0)}%)`;
}
function lerpColor(stops, t) {
  t = clamp(t, 0, 1);
  const x = t * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  const f = x - i;
  const a = stops[i], b = stops[i + 1];
  const r = Math.round(a[0] + (b[0] - a[0]) * f);
  const g = Math.round(a[1] + (b[1] - a[1]) * f);
  const bl = Math.round(a[2] + (b[2] - a[2]) * f);
  return `rgb(${r},${g},${bl})`;
}
const IMPORTANCE_STOPS = [[23, 37, 84], [37, 99, 235], [6, 182, 212], [250, 204, 21], [249, 115, 22], [220, 38, 38]];
const QUALITY_STOPS = [[52, 211, 153], [163, 230, 53], [250, 204, 21], [249, 115, 22], [248, 113, 113]];
const importanceColor = t => lerpColor(IMPORTANCE_STOPS, clamp((t - 0.25) / 0.75, 0, 1));
const qualityColor = t => lerpColor(QUALITY_STOPS, clamp(t, 0, 1));

/* Chart.js varsayılanları + eklentiler */
if (window.Chart) {
  Chart.defaults.color = "#475569";
  Chart.defaults.borderColor = "rgba(148,163,184,.30)";
  Chart.defaults.font.family = '"IBM Plex Sans", "Segoe UI", system-ui, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.responsive = true;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.tooltip.backgroundColor = "#1e293b";
  Chart.defaults.plugins.tooltip.borderColor = "#64748b";
  Chart.defaults.plugins.tooltip.borderWidth = 1;
  Chart.defaults.plugins.tooltip.titleColor = "#f8fafc";
  Chart.defaults.plugins.tooltip.bodyColor = "#e2e8f0";
  Chart.defaults.plugins.legend.labels.boxWidth = 10;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.padding = 10;

  const budgetLinePlugin = {
    id: "budgetLine",
    afterDatasetsDraw(chart, args, opts) {
      if (!opts || opts.budget == null) return;
      const x = chart.scales.x;
      if (!x) return;
      const b = opts.budget;
      if (b < x.min || b > x.max) return;
      const px = x.getPixelForValue(b);
      const { top, bottom, right } = chart.chartArea;
      const c = chart.ctx;
      c.save();
      c.strokeStyle = "rgba(15,92,140,.85)";
      c.setLineDash([5, 4]);
      c.lineWidth = 1.4;
      c.beginPath(); c.moveTo(px, top); c.lineTo(px, bottom); c.stroke();
      c.setLineDash([]);
      c.fillStyle = "#0b456b";
      c.font = "600 11px 'IBM Plex Mono', monospace";
      const txt = `seçili ${b} KB`;
      const tw = c.measureText(txt).width;
      c.fillText(txt, Math.min(px + 6, right - tw - 4), top + 13);
      c.restore();
    },
  };
  const skipBandsPlugin = {
    id: "skipBands",
    beforeDatasetsDraw(chart, args, opts) {
      if (!opts || !opts.skip) return;
      const xs = chart.scales.x;
      if (!xs) return;
      const { top, bottom } = chart.chartArea;
      const c = chart.ctx;
      const n = opts.skip.length;
      let half;
      if (n > 1) half = Math.abs(xs.getPixelForValue(1) - xs.getPixelForValue(0)) / 2;
      else half = (chart.chartArea.right - chart.chartArea.left) / 2;
      c.save();
      for (let i = 0; i < n; i++) {
        if (!opts.skip[i]) continue;
        const xc = xs.getPixelForValue(i);
        c.fillStyle = "rgba(100,116,139,.13)";
        c.fillRect(xc - half, top, 2 * half, bottom - top);
      }
      c.restore();
    },
  };
  Chart.register(budgetLinePlugin, skipBandsPlugin);
}
function destroyCharts(store) {
  Object.keys(store).forEach(k => { if (store[k] && typeof store[k].destroy === "function") store[k].destroy(); });
  Object.keys(store).forEach(k => delete store[k]);
}

/* =====================================================================
   SEKME YÖNETİMİ
   ===================================================================== */
function setupTabs() {
  $$("#tabs .tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      $$("#tabs .tab-btn").forEach(b => b.classList.toggle("active", b === btn));
      $$(".tab-panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + tab));
      if (tab === "video") ensureVideoLoaded();
      if (tab === "experiments") ensureExperiments();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

/* =====================================================================
   GÖRSEL SEKMESİ
   ===================================================================== */
function currentSampleMeta() {
  return state.meta.samples.find(s => s.id === state.sampleId) || state.meta.samples[0];
}

function buildSampleButtons() {
  const box = $("#sample-list");
  box.innerHTML = "";
  state.meta.samples.forEach(s => {
    const b = document.createElement("button");
    b.className = "sample-btn" + (s.id === state.sampleId ? " active" : "");
    b.dataset.id = s.id;
    b.style.backgroundImage = `url("${s.image_url}")`;
    b.title = s.desc + "\nKaynak: " + s.source;
    b.innerHTML = `<span>${esc(s.title)}</span>`;
    b.addEventListener("click", () => selectSample(s.id));
    box.appendChild(b);
  });
}
function buildPresetButtons() {
  const box = $("#preset-list");
  box.innerHTML = "";
  state.meta.presets.forEach(p => {
    const b = document.createElement("button");
    b.className = "preset-btn";
    b.dataset.kb = p.budget_kb;
    b.textContent = `${p.label} -> ${p.budget_kb} KB`;
    b.title = `${p.kbps} kbps x ${state.meta.duration_s} sn = ${p.budget_kb} KB`;
    b.addEventListener("click", () => {
      const budget = clamp(p.budget_kb, Number($("#budget-slider").min), Number($("#budget-slider").max));
      setBudgetValue(budget);
      solveImage();
    });
    box.appendChild(b);
  });
}
function updatePresetActive() {
  $$("#preset-list .preset-btn").forEach(b => b.classList.toggle("active", Math.abs(Number(b.dataset.kb) - state.budgetKb) < 0.01));
}
function updateBudgetDisplay() {
  const kb = state.budgetKb;
  const bytes = Math.round(kb * 1024);
  $("#budget-value").textContent = Number.isInteger(kb) ? kb : kb.toFixed(1);
  $("#budget-bytes").textContent = `${fmtInt(bytes)} bayt ~ ${fmtInt(bytes * 8 / (1000 * state.meta.duration_s))} kbps x ${state.meta.duration_s} sn / 8`;
  updatePresetActive();
}
function setBudgetValue(kb, updateSlider = true) {
  state.budgetKb = Math.round(kb * 10) / 10;
  if (updateSlider) $("#budget-slider").value = state.budgetKb;
  updateBudgetDisplay();
}
function syncBudgetControls(sample, kb) {
  const sl = $("#budget-slider");
  sl.min = sample.min_budget_kb;
  sl.max = Math.max(200, sample.max_budget_kb);
  sl.step = 1;
  setBudgetValue(clamp(kb, Number(sl.min), Number(sl.max)));
  $("#budget-min-note").textContent = `Bu görsel için önerilen aralık ${sample.min_budget_kb}-${sample.max_budget_kb} KB. Her karo için ${sample.n_modes} aday mod var.`;
}
function selectSample(id) {
  if (state.loading) return;
  state.sampleId = id;
  state.selection = null;
  state.rdTile = 0;
  $$("#sample-list .sample-btn").forEach(b => b.classList.toggle("active", b.dataset.id === id));
  const s = currentSampleMeta();
  syncBudgetControls(s, state.budgetKb);
  solveImage();
}
function setLoading(on) {
  $("#image-loading").classList.toggle("hidden", !on);
  $("#solve-btn").disabled = on;
}
async function solveImage() {
  if (state.loading) return;
  state.loading = true;
  setLoading(true);
  $("#solve-status").textContent = "Görüntüyü inceliyoruz: her karo ve mod gerçekten kodlanıyor, ardından dört tahsis yöntemi çalıştırılıp .yhnp dosyaları yeniden çözülüyor...";
  try {
    const url = `/api/image?id=${encodeURIComponent(state.sampleId)}&budget_kb=${encodeURIComponent(state.budgetKb)}`;
    const res = await fetchJSON(url);
    state.result = res;
    await loadAllImages(res);
    if (!state.selection) initDefaultSelection();
    clampSelection();
    state.rdTile = defaultRdTile(res);
    renderOriginal();
    renderTopTiles();
    renderMethodCards();
    updateModeLegend();
    renderZoom();
    setupAnim();
    renderCharts();
    renderRDPlane();
    $("#solve-status").textContent = `Hazır. ${res.image.n_tiles} karo ve ${res.image.n_modes} aday mod tarandı; dört yöntemin .yhnp dosyaları üretilip çözüldü.`;
  } catch (err) {
    console.error(err);
    $("#solve-status").textContent = "Hata: " + err.message;
  } finally {
    state.loading = false;
    setLoading(false);
  }
}
async function loadAllImages(res) {
  state.methodImgs = {};
  const tasks = [loadImage(res.image.image_url).then(im => { state.origImg = im; })];
  METHOD_ORDER.forEach(m => {
    const e = res.methods[m];
    if (e && e.image_url) tasks.push(loadImage(e.image_url).then(im => { state.methodImgs[m] = im; }));
  });
  await Promise.all(tasks);
}

/* ---------- Orijinal tuval + seçim ---------- */
function initDefaultSelection() {
  const res = state.result;
  const W = res.image.width, H = res.image.height;
  const ts = res.image.tile_size;
  const flat = [];
  res.image.weights.forEach((row, r) => row.forEach((w, c) => flat.push({ w, r, c })));
  flat.sort((a, b) => b.w - a.w);
  const best = flat[0] || { r: 0, c: 0 };
  const cw = Math.min(W, 300), ch = Math.min(H, 220);
  const cx = (best.c + 0.5) * ts, cy = (best.r + 0.5) * ts;
  state.selection = { x: clamp(cx - cw / 2, 0, W - cw), y: clamp(cy - ch / 2, 0, H - ch), w: cw, h: ch };
}
function clampSelection() {
  const res = state.result;
  if (!res || !state.selection) return;
  const W = res.image.width, H = res.image.height;
  const s = state.selection;
  s.w = clamp(s.w, 16, W); s.h = clamp(s.h, 16, H);
  s.x = clamp(s.x, 0, W - s.w); s.y = clamp(s.y, 0, H - s.h);
}
function canvasPointToImage(cv, e) {
  const r = cv.getBoundingClientRect();
  return {
    x: (e.clientX - r.left) * (cv.width / r.width),
    y: (e.clientY - r.top) * (cv.height / r.height),
  };
}
function setupOriginalEvents() {
  const cv = $("#original-canvas");
  let drag = null;
  cv.addEventListener("mousedown", e => {
    if (!state.result || e.button !== 0) return;
    e.preventDefault();
    const p = canvasPointToImage(cv, e);
    drag = { x0: p.x, y0: p.y, prevSel: { ...state.selection }, moved: false };
  });
  window.addEventListener("mousemove", e => {
    if (!drag || !state.result) return;
    const p = canvasPointToImage(cv, e);
    const W = state.result.image.width, H = state.result.image.height;
    const x0 = clamp(drag.x0, 0, W), y0 = clamp(drag.y0, 0, H);
    const x1 = clamp(p.x, 0, W), y1 = clamp(p.y, 0, H);
    const w = Math.abs(x1 - x0), h = Math.abs(y1 - y0);
    if (w > 8 || h > 8) drag.moved = true;
    if (drag.moved) {
      state.selection = { x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.max(16, w), h: Math.max(16, h) };
      clampSelection();
      renderOriginal();
      renderZoom();
    }
  });
  window.addEventListener("mouseup", e => {
    if (!drag || !state.result) return;
    const d = drag; drag = null;
    if (!d.moved) {
      // tıklama: zoom seçimini koru, RD düzleminde o karoyu seç
      state.selection = d.prevSel;
      const p = canvasPointToImage(cv, e);
      const res = state.result, ts = res.image.tile_size, cols = res.image.cols;
      const c = clamp(Math.floor(p.x / ts), 0, cols - 1);
      const r = clamp(Math.floor(p.y / ts), 0, res.image.rows - 1);
      state.rdTile = r * cols + c;
      renderOriginal();
      renderZoom();
      renderRDPlane();
    } else {
      clampSelection();
      renderOriginal();
      renderZoom();
    }
  });
}
function drawTileGrid(ctx, W, H, ts, rows, cols, alpha = 0.22) {
  ctx.save();
  ctx.strokeStyle = `rgba(255,255,255,${alpha})`;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let c = 0; c <= cols; c++) { const x = c * ts + 0.5; ctx.moveTo(Math.min(x, W), 0); ctx.lineTo(Math.min(x, W), H); }
  for (let r = 0; r <= rows; r++) { const y = r * ts + 0.5; ctx.moveTo(0, Math.min(y, H)); ctx.lineTo(W, Math.min(y, H)); }
  ctx.stroke();
  ctx.restore();
}
function renderOriginal() {
  const img = state.origImg, res = state.result;
  if (!img) return;
  const cv = $("#original-canvas");
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.drawImage(img, 0, 0);
  if (res) {
    const ts = res.image.tile_size, rows = res.image.rows, cols = res.image.cols;
    if ($("#toggle-importance").checked) {
      ctx.save();
      res.image.weights.forEach((row, r) => row.forEach((w, c) => {
        ctx.fillStyle = importanceColor(w);
        ctx.globalAlpha = 0.62;
        ctx.fillRect(c * ts, r * ts, ts, ts);
      }));
      ctx.restore();
    }
    if ($("#toggle-grid").checked) drawTileGrid(ctx, cv.width, cv.height, ts, rows, cols, 0.28);
    const sel = state.selection;
    if (sel) {
      ctx.save();
      ctx.fillStyle = "rgba(34,211,238,.08)";
      ctx.fillRect(sel.x, sel.y, sel.w, sel.h);
      ctx.strokeStyle = "#22d3ee";
      ctx.lineWidth = Math.max(2.2, cv.width / 380);
      ctx.setLineDash([9, 5]);
      ctx.strokeRect(sel.x, sel.y, sel.w, sel.h);
      ctx.setLineDash([]);
      ctx.fillStyle = "#22d3ee";
      const hs = Math.max(5, cv.width / 160);
      [[sel.x, sel.y], [sel.x + sel.w, sel.y], [sel.x, sel.y + sel.h], [sel.x + sel.w, sel.y + sel.h]]
        .forEach(([x, y]) => ctx.fillRect(x - hs, y - hs, hs * 2, hs * 2));
      ctx.restore();
    }
  }
}
function renderTopTiles() {
  const res = state.result;
  if (!res) return;
  $("#original-meta").textContent = `${res.image.title} - ${res.image.width}x${res.image.height} px - ${res.image.rows}x${res.image.cols} = ${res.image.n_tiles} karo (64x64) - ${res.image.n_modes} aday mod - başlık ${res.image.header_bytes} B`;
  const flat = [];
  res.image.weights.forEach((row, r) => row.forEach((w, c) => flat.push({ w, r, c })));
  flat.sort((a, b) => b.w - a.w);
  $("#top-tiles").innerHTML = flat.slice(0, 5).map(t =>
    `<div class="top-tile"><span>Karo (${t.r}, ${t.c})</span><span>w = ${fmtNum(t.w, 3)}</span></div>`).join("");
}

/* ---------- Yöntem kartları ---------- */
function renderMethodCards() {
  const res = state.result;
  const box = $("#method-cards");
  box.innerHTML = "";
  METHOD_ORDER.forEach(m => {
    const e = res.methods[m];
    const mm = state.meta.methods_meta[m];
    const color = METHOD_COLORS[m];
    const card = document.createElement("div");
    card.className = "method-card";
    card.style.setProperty("--mc", color);
    if (!e || e.status !== "ok") {
      card.innerHTML = `<div class="mc-head"><div><div class="mc-title">${esc(mm.title)}</div><div class="mc-sub">${esc(mm.tier)}</div></div></div>
        <div class="mc-extra">Bu bütçede sonuç üretilemedi: ${esc((e && (e.note || e.status)) || "bilinmiyor")}</div>`;
      box.appendChild(card);
      return;
    }
    const badgeClass = m === "uniform" ? "amber" : m === "greedy" ? "sky" : m === "lagrangian" ? "violet" : "green";
    let extra = "";
    if (m === "uniform") {
      extra = `Tüm karolar <b>${esc(e.mode_label)}</b> modunda kodlandı. Binary search ${e.probes} adımda karar verdi.`;
    } else if (m === "greedy") {
      extra = `<b>${e.upgrades}</b> yükseltme yapıldı. Her adımda eklenen bayt başına en yüksek kazancı getiren karo seçildi.`;
    } else if (m === "lagrangian") {
      extra = `Bitin gölge fiyatı lambda = <b>${fmtSci(e.lam)}</b>. ${e.iterations} iterasyon ve ${e.evals} değerlendirme sonunda karar verildi; greedy tamamlama ${e.completion_steps} adım sürdü.`;
    } else {
      extra = `Bütçe <b>${e.unit_bytes} B</b>'lik ${e.budget_units} birime bölündü (${esc(e.status)}). Geri izleme tablosu yaklaşık ${fmtNum(e.memory_mb || 0, 2)} MB tuttu; tahsis ${fmtMs(e.alloc_ms)} sürdü.`;
    }
    const pct = Math.min(100, e.budget_pct);
    card.innerHTML = `
      <div class="mc-head">
        <div><div class="mc-title">${esc(mm.title)}</div><div class="mc-sub">${esc(mm.tier)} - ${esc(mm.approach)}</div></div>
        <span class="badge ${badgeClass}">${esc(mm.complexity)}</span>
      </div>
      <div class="mc-canvas-wrap"><canvas id="mc-canvas-${m}" width="1024" height="768"></canvas></div>
      <div class="mc-metrics">
        <div class="metric" title="Dosyanın gerçek .yhnp boyutu"><div class="k">Dosya</div><div class="v">${fmtBytes(e.file_bytes)}</div></div>
        <div class="metric" title="Dosya boyutunun bütçeye oranı"><div class="k">Bütçe kullanımı</div><div class="v ${e.budget_pct <= 100 ? "good" : "bad"}">%${fmtNum(e.budget_pct, 1)}</div></div>
        <div class="metric"><div class="k">PSNR</div><div class="v">${fmtNum(e.psnr, 2)} dB</div></div>
        <div class="metric" title="Önem ağırlıklı PSNR (WPSNR)"><div class="k">WPSNR</div><div class="v">${fmtNum(e.wpsnr, 2)} dB</div></div>
        <div class="metric"><div class="k">SSIM</div><div class="v">${fmtNum(e.ssim, 4)}</div></div>
        <div class="metric" title="Tahsis ve kodlama için geçen toplam süre"><div class="k">Süre (tahsis+kodlama)</div><div class="v">${fmtMs(e.time_ms)}</div></div>
      </div>
      <div class="mc-budgetbar"><span style="width:${pct}%;background:${color}"></span></div>
      <div class="mc-extra">${extra}</div>
      <div class="mc-foot">
        <span>Tamam: ${fmtInt(e.file_bytes)} B <= ${fmtInt(e.budget_bytes)} B - dosya .yhnp olarak kodlanıp çözüldü</span>
        <a href="${e.image_url}" download>PNG olarak indir </a>
      </div>`;
    box.appendChild(card);
  });
  drawMethodCanvases();
}
function quantile(sorted, q) {
  if (!sorted.length) return 0;
  return sorted[clamp(Math.floor(q * (sorted.length - 1)), 0, sorted.length - 1)];
}
function drawMethodCanvas(m) {
  const res = state.result;
  const e = res && res.methods[m];
  const img = state.methodImgs[m];
  const cv = document.getElementById("mc-canvas-" + m);
  if (!e || !img || !cv) return;
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.drawImage(img, 0, 0);
  if (state.viewMode === "coded") return;
  const ts = res.image.tile_size, cols = res.image.cols, n = res.image.n_tiles, nm = res.image.n_modes;
  const modes = res.modes;
  let p95 = 1;
  if (state.viewMode === "quality") {
    const vals = e.tile_sse.map(s => s / (3 * ts * ts)).sort((a, b) => a - b);
    p95 = Math.max(1e-6, quantile(vals, 0.95));
  }
  ctx.save();
  for (let t = 0; t < n; t++) {
    const r = Math.floor(t / cols), c = t % cols;
    const mi = e.tile_modes[t];
    let color, alpha = 0.62;
    if (state.viewMode === "quality") {
      const wmse = e.tile_sse[t] / (3 * ts * ts);
      color = qualityColor(Math.sqrt(clamp(wmse / p95, 0, 1)));
      alpha = 0.68;
    } else if (state.viewMode === "resolution") {
      color = RES_COLORS[modes[mi].down] || "#94a3b8";
      alpha = 0.66;
    } else {
      color = modeColor(mi, nm);
      alpha = 0.7;
    }
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.fillRect(c * ts, r * ts, ts, ts);
  }
  ctx.restore();
  drawTileGrid(ctx, cv.width, cv.height, ts, res.image.rows, cols, 0.3);
}
function drawMethodCanvases() {
  METHOD_ORDER.forEach(drawMethodCanvas);
}
function updateModeLegend() {
  const res = state.result;
  const el = $("#mode-legend");
  if (!res) { el.innerHTML = ""; return; }
  let html = `<span class="ml-item"><b>Mod renkleri (maliyete göre sıralı):</b></span>`;
  res.modes.forEach((md, i) => {
    html += `<span class="ml-item"><span class="swatch" style="background:${modeColor(i, res.modes.length)}"></span>${esc(md.label)}</span>`;
  });
  if (state.viewMode === "quality") {
    html += `<span class="ml-item" style="margin-left:10px"><b>Kalite haritası:</b> karonun ortalama karesel hatası (p95'e göre) düşük <span class="swatch" style="background:${qualityColor(0.1)}"></span> -> yüksek <span class="swatch" style="background:${qualityColor(0.9)}"></span> (w*SSE / alan)</span>`;
  } else if (state.viewMode === "resolution") {
    html += `<span class="ml-item" style="margin-left:10px"><b>Etkin çözünürlük:</b>`;
    [[8, "1/8"], [4, "1/4"], [2, "1/2"], [1, "Tam"]].forEach(([d, lab]) => {
      html += ` <span class="swatch" style="background:${RES_COLORS[d]}"></span>${lab}`;
    });
    html += `</span>`;
  }
  el.innerHTML = html;
}

/* ---------- Senkron zoom ---------- */
function buildZoomRow() {
  const box = $("#zoom-row");
  const items = [["original", "Orijinal"], ["uniform", "Uniform + BS"], ["greedy", "Greedy"], ["lagrangian", "Modern (RDO)"], ["dp", "DP Referans"]];
  box.innerHTML = items.map(([k, title]) =>
    `<div class="zoom-cell"><canvas id="zoom-canvas-${k}" width="320" height="240"></canvas>
      <div class="zoom-label"><span>${title}</span><span id="zoom-label-${k}">-</span></div></div>`).join("");
}
function renderZoom() {
  if (!state.result || !state.origImg) return;
  if (!$("#zoom-canvas-original")) buildZoomRow();
  const res = state.result, sel = state.selection;
  if (!sel) return;
  const cw = 360;
  const ch = Math.round(clamp(cw * sel.h / sel.w, 80, 420));
  const keys = ["original", "uniform", "greedy", "lagrangian", "dp"];
  keys.forEach(k => {
    const cv = document.getElementById("zoom-canvas-" + k);
    const lab = document.getElementById("zoom-label-" + k);
    if (!cv) return;
    const src = k === "original" ? state.origImg : state.methodImgs[k];
    cv.width = cw; cv.height = ch;
    const ctx = cv.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = "#eef2f6"; ctx.fillRect(0, 0, cw, ch);
    if (src) ctx.drawImage(src, sel.x, sel.y, sel.w, sel.h, 0, 0, cw, ch);
    if (k !== "original" && res.methods[k]) {
      const e = res.methods[k];
      lab.textContent = `WPSNR ${fmtNum(e.wpsnr, 1)} dB`;
    } else {
      lab.textContent = `${Math.round(sel.w)}x${Math.round(sel.h)} px`;
    }
  });
  $("#zoom-info").textContent = `Seçtiğiniz bölge (x=${Math.round(sel.x)}, y=${Math.round(sel.y)}, ${Math.round(sel.w)}x${Math.round(sel.h)} px) aşağıda ${cw}x${ch} boyutunda büyütüldü. Bölgeyi değiştirmek için orijinal görüntüde yeniden sürükleyin; tek bir karoya tıklarsanız RD düzleminde o karoyu seçersiniz.`;
}

/* ---------- Greedy animasyonu ---------- */
function modeColorLegendHtml(modes) {
  return modes.map((md, i) =>
    `<span class="ml-item"><span class="swatch" style="background:${modeColor(i, modes.length)}"></span>${esc(md.label)}</span>`).join("");
}
function setupAnim() {
  const res = state.result;
  if (state.anim && state.anim.timer) clearInterval(state.anim.timer);
  const g = res.methods.greedy;
  const T = res.image.n_tiles;
  // Başlangıç modu: her karonun en düşük maliyetli modu (RD tablosundan)
  const baseModes = res.rd_tiles.map(t => {
    let best = t.points[0];
    t.points.forEach(p => { if (p.r < best.r || (p.r === best.r && p.d < best.d)) best = p; });
    return best.m;
  });
  const baseBytes = res.rd_tiles.reduce((acc, t) => acc + Math.min(...t.points.map(p => p.r)), 0);
  state.anim = {
    steps: (g && g.steps) || [], idx: -1, baseModes, modes: baseModes.slice(),
    baseBytes, headerBytes: res.image.header_bytes, budgetBytes: res.budget.bytes,
    playing: false, timer: null, speed: Number($("#anim-speed").value),
    finalModes: g ? g.tile_modes.slice() : baseModes.slice(), lastTile: -1,
  };
  $("#anim-legend").innerHTML = `<span class="ml-item"><b>Mod:</b></span>` + modeColorLegendHtml(res.modes);
  if (!g || g.status !== "ok") {
    $("#anim-step-info").textContent = "Greedy sonucu yok.";
    return;
  }
  renderAnim();
}
function animSetButton() {
  $("#anim-play").textContent = state.anim && state.anim.playing ? "Duraklat" : "Başlat";
}
function animStop() {
  if (!state.anim) return;
  state.anim.playing = false;
  if (state.anim.timer) { clearInterval(state.anim.timer); state.anim.timer = null; }
  animSetButton();
}
function animApplyStep(step) {
  state.anim.modes[step.tile] = step.to_mode;
  state.anim.lastTile = step.tile;
  state.anim.idx += 1;
}
function animAdvance() {
  const a = state.anim;
  if (!a) return;
  if (a.idx + 1 >= a.steps.length) { animStop(); return; }
  animApplyStep(a.steps[a.idx + 1]);
  renderAnim();
  if (a.idx + 1 >= a.steps.length) animStop();
}
function animTimerStart() {
  const a = state.anim;
  if (!a) return;
  if (a.speed <= 0) {
    // anında bitir
    while (a.idx + 1 < a.steps.length) animApplyStep(a.steps[a.idx + 1]);
    renderAnim(); animStop(); return;
  }
  if (a.timer) clearInterval(a.timer);
  a.timer = setInterval(animAdvance, a.speed);
}
function renderAnim() {
  const a = state.anim, res = state.result, img = state.origImg;
  if (!a || !res || !img) return;
  const cv = $("#anim-canvas");
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.drawImage(img, 0, 0);
  ctx.fillStyle = "rgba(5,8,15,.42)";
  ctx.fillRect(0, 0, cv.width, cv.height);
  const ts = res.image.tile_size, cols = res.image.cols, nm = res.modes.length;
  for (let t = 0; t < a.modes.length; t++) {
    const r = Math.floor(t / cols), c = t % cols;
    ctx.globalAlpha = 0.68;
    ctx.fillStyle = modeColor(a.modes[t], nm);
    ctx.fillRect(c * ts, r * ts, ts - 2, ts - 2);
  }
  ctx.globalAlpha = 1;
  if (a.lastTile >= 0) {
    const r = Math.floor(a.lastTile / cols), c = a.lastTile % cols;
    ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 5;
    ctx.strokeRect(c * ts + 2, r * ts + 2, ts - 4, ts - 4);
  }
  drawTileGrid(ctx, cv.width, cv.height, ts, res.image.rows, cols, 0.25);

  const steps = a.steps;
  const done = clamp(a.idx + 1, 0, steps.length);
  const curPayload = a.idx >= 0 ? (a.baseBytes + a.steps.slice(0, a.idx + 1).reduce((s, st) => s + st.delta_bytes, 0)) : a.baseBytes;
  const curFile = a.headerBytes + curPayload;
  const pct = Math.min(100, 100 * curFile / a.budgetBytes);
  $("#anim-progress-fill").style.width = pct.toFixed(2) + "%";
  $("#anim-progress-text").textContent = `Dosya ${fmtBytes(curFile)} / ${fmtKb(a.budgetBytes)} (%${fmtNum(pct, 1)}) - ${done}/${steps.length} adım`;
  if (a.idx < 0) {
    $("#anim-step-info").innerHTML = `Başlangıçta bütün karolar en düşük maliyetli modda. Payload ${fmtBytes(a.baseBytes)} bayt, başlık ${fmtInt(a.headerBytes)} bayt. Başlat'a bastığınızda her adımda tek bir karo yükselecek.`;
  } else {
    const st = steps[a.idx];
    const mdFrom = res.modes[st.from_mode], mdTo = res.modes[st.to_mode];
    const r = Math.floor(st.tile / cols), c = st.tile % cols;
    $("#anim-step-info").innerHTML = `Adım <b>${done}/${steps.length}</b>: <b>#${st.tile}</b> numaralı karo (satır ${r}, sütun ${c})
      <span style="color:${modeColor(st.from_mode, nm)}">[]</span> ${esc(mdFrom.label)} modundan <span style="color:${modeColor(st.to_mode, nm)}">[]</span> ${esc(mdTo.label)} moduna geçti.<br>
      Maliyet +<b>${fmtInt(st.delta_bytes)} B</b>, kazanç ${fmtInt(st.gain)}, oran <b>${st.ratio.toExponential(3)}</b>.`;
  }
  const remaining = a.budgetBytes - curFile;
  const counts = {};
  a.modes.forEach(m => { counts[m] = (counts[m] || 0) + 1; });
  const topMode = Object.keys(counts).map(Number).sort((x, y) => y - x)[0];
  $("#anim-stats").innerHTML = `
    <div>Yükseltme: <b>${done}/${steps.length}</b></div>
    <div>Kalan bütçe: <b>${fmtBytes(Math.max(0, remaining))}</b></div>
    <div>En yüksek mod: <b>${esc(res.modes[topMode].label)}</b> (${counts[topMode] || 0} karo)</div>
    <div>Başlangıç payload: <b>${fmtBytes(a.baseBytes)}</b></div>`;
}
function setupAnimEvents() {
  $("#anim-play").addEventListener("click", () => {
    const a = state.anim;
    if (!a) return;
    if (a.playing) { animStop(); return; }
    if (a.idx + 1 >= a.steps.length) { // baştan oynat
      a.idx = -1; a.modes = a.baseModes.slice(); a.lastTile = -1;
    }
    a.playing = true;
    a.speed = Number($("#anim-speed").value);
    animSetButton();
    if (a.speed <= 0) { animTimerStart(); return; }
    animTimerStart();
    renderAnim();
  });
  $("#anim-step").addEventListener("click", () => { animStop(); animAdvance(); });
  $("#anim-reset").addEventListener("click", () => {
    animStop();
    const a = state.anim; if (!a) return;
    a.idx = -1; a.modes = a.baseModes.slice(); a.lastTile = -1;
    renderAnim();
  });
  $("#anim-speed").addEventListener("change", () => {
    const a = state.anim; if (!a) return;
    a.speed = Number($("#anim-speed").value);
    if (a.playing && a.speed > 0) animTimerStart();
  });
}

/* ---------- Grafikler ---------- */
function renderCharts() {
  destroyCharts(state.charts);
  const res = state.result;
  if (!res || !window.Chart) return;
  const cur = res.curves;
  // 1) RD eğrisi
  if (cur) {
    const ds = METHOD_ORDER.map(m => ({
      label: METHOD_SHORT[m],
      data: cur.budgets_kb.map((b, i) => ({ x: b, y: cur[m].wpsnr[i] })),
      borderColor: METHOD_COLORS[m],
      backgroundColor: METHOD_COLORS[m],
      pointBackgroundColor: METHOD_COLORS[m],
      tension: 0.2, pointRadius: 3, pointHoverRadius: 6, spanGaps: true, borderWidth: 2,
    }));
    state.charts.rd = new Chart($("#chart-rd"), {
      type: "line",
      data: { datasets: ds },
      options: {
        parsing: false,
        interaction: { mode: "nearest", intersect: false },
        scales: {
          x: { type: "linear", title: { display: true, text: "Bütçe (KB)" } },
          y: { title: { display: true, text: "WPSNR (dB)" } },
        },
        plugins: {
          legend: { position: "bottom" },
          budgetLine: { budget: res.budget.kb },
          tooltip: {
            callbacks: {
              title: items => `Bütçe: ${fmtNum(items[0].parsed.x, 1)} KB`,
              label: ctx => `${ctx.dataset.label}: ${fmtNum(ctx.parsed.y, 2)} dB`,
            },
          },
        },
      },
    });
  }
  // 2) Tahsis süresi
  const times = METHOD_ORDER.map(m => Math.max(0.001, res.methods[m].alloc_ms || 0.001));
  state.charts.time = new Chart($("#chart-time"), {
    type: "bar",
    data: {
      labels: METHOD_ORDER.map(m => METHOD_SHORT[m]),
      datasets: [{
        label: "Tahsis süresi (ms)", data: times,
        backgroundColor: METHOD_ORDER.map(m => METHOD_COLORS[m]),
        borderRadius: 6, borderSkipped: false,
      }],
    },
    options: {
      scales: {
        y: {
          type: "logarithmic",
          title: { display: true, text: "ms (log)" },
          ticks: { callback: v => (v >= 1 ? v : Number(v).toPrecision(2)) },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: ctx => `${fmtMs(ctx.parsed.y)} (tahsis)` } },
      },
    },
  });
  // 3) Mod dağılımı
  const nm = res.modes.length;
  const modeDs = res.modes.map((md, mi) => ({
    label: md.label,
    data: METHOD_ORDER.map(m => res.methods[m].tile_modes.filter(x => x === mi).length),
    backgroundColor: modeColor(mi, nm),
    borderColor: "rgba(255,255,255,.75)", borderWidth: 1,
  }));
  state.charts.modes = new Chart($("#chart-modes"), {
    type: "bar",
    data: { labels: METHOD_ORDER.map(m => METHOD_SHORT[m]), datasets: modeDs },
    options: {
      scales: {
        x: { stacked: true },
        y: { stacked: true, title: { display: true, text: "karo sayısı" }, max: res.image.n_tiles },
      },
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 9, padding: 6, font: { size: 10 } } },
        tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${ctx.parsed.y} karo` } },
      },
    },
  });
  renderWaterfallChart();
}
function renderWaterfallChart() {
  if (state.charts.waterfall) { state.charts.waterfall.destroy(); delete state.charts.waterfall; }
  const res = state.result;
  if (!res || !window.Chart) return;
  const m = $("#waterfall-method").value;
  const e = res.methods[m];
  const note = $("#waterfall-note");
  if (!e || !e.symbol_stats || !e.tile_modes) { note.textContent = "Bu yöntem için veri yok."; return; }
  const st = e.symbol_stats;
  const ts = res.image.tile_size;
  let coeffBytes = 0;
  e.tile_modes.forEach(mi => {
    const down = res.modes[mi].down;
    const blocks = 3 * Math.pow((ts / down) / 8, 2);
    coeffBytes += blocks * 64 * 2; // int16 kuantize katsayılar (temsili ara gösterim)
  });
  const raw = res.image.width * res.image.height * 3;
  const labels = ["Ham RGB", "Kuantize katsayı (int16)", "8-bit sabit kod", "Huffman payload", ".yhnp dosyası"];
  const values = [raw, coeffBytes, st.fixed_bytes, st.payload_bytes, e.file_bytes];
  const colors = ["#64748b", "#0369a1", "#b45309", "#6d28d9", "#047857"];
  state.charts.waterfall = new Chart($("#chart-waterfall"), {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "bayt", data: values, backgroundColor: colors, borderRadius: 6, borderSkipped: false,
      }],
    },
    options: {
      scales: {
        y: {
          type: "logarithmic",
          afterBuildTicks: axis => { axis.ticks = niceLogTicks(Math.min(...values) * 0.8, Math.max(...values) * 1.2, 7).map(v => ({ value: v })); },
          title: { display: true, text: "bayt (log)" },
          ticks: { callback: v => fmtTickBytes(v) },
        },
        x: { ticks: { maxRotation: 25, minRotation: 0, font: { size: 10 } } },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ctx => `${fmtBytes(ctx.parsed.y)} (${fmtNum(100 * ctx.parsed.y / raw, 2)}% ham)`,
          },
        },
      },
    },
  });
  note.innerHTML = `${METHOD_SHORT[m]} - ${fmtInt(st.n_symbols)} sembol + ${fmtInt(st.amp_bits)} ek bit - Huffman, 8-bit sabit koda göre <b>%${fmtNum(st.huffman_saving_pct, 1)}</b> daha küçük - dosya = başlık ${fmtInt(e.header_bytes)} B + payload ${fmtInt(e.payload_bytes)} B`;
}

/* ---------- RD düzlemi ---------- */
function defaultRdTile(res) {
  let best = 0, bw = -1;
  res.image.weights.forEach((row, r) => row.forEach((w, c) => {
    if (w > bw) { bw = w; best = r * res.image.cols + c; }
  }));
  return best;
}
function renderRDPlane() {
  if (state.rdChart) { state.rdChart.destroy(); state.rdChart = null; }
  const res = state.result;
  if (!res || !window.Chart) return;
  const T = res.image.n_tiles;
  state.rdTile = clamp(Math.round(state.rdTile), 0, T - 1);
  const slider = $("#rd-tile-slider");
  slider.max = T - 1;
  slider.value = state.rdTile;
  const tile = res.rd_tiles[state.rdTile];
  const cols = res.image.cols;
  const tr = Math.floor(state.rdTile / cols), tc = state.rdTile % cols;
  const area = tile.area_rgb;
  const w = tile.weight;
  const lbl = res.methods.lagrangian;
  const lambda = lbl && lbl.status === "ok" ? lbl.lam : null;
  const areaRgb = area;
  const yOf = p => p.d / areaRgb;
  $("#rd-tile-info").textContent = `Karo #${state.rdTile} - satır ${tr}, sütun ${tc} - önem w = ${fmtNum(w, 3)}`;
  $("#rd-lambda-info").textContent = lambda == null ? "-" : fmtSci(lambda);
  $("#rd-area-info").textContent = `${fmtInt(areaRgb)} piksel (3 x ${res.image.tile_size}^2)`;
  const slope = lambda == null ? null : -lambda / areaRgb;
  $("#rd-slope-info").textContent = slope == null ? "-" : slope.toExponential(3);

  const pts = tile.points;
  const hullPts = pts.filter(p => p.hull).sort((a, b) => a.r - b.r);
  const datasets = [];
  datasets.push({
    label: "Tüm aday modlar",
    type: "scatter",
    data: pts.map(p => ({ x: p.r, y: yOf(p), p })),
    backgroundColor: pts.map(p => p.hull ? "rgba(109,40,217,.22)" : "rgba(100,116,139,.28)"),
    borderColor: pts.map(p => p.hull ? "#6d28d9" : "#64748b"),
    borderWidth: 1.5,
    pointRadius: pts.map(p => p.hull ? 5 : 3.5),
    pointHoverRadius: 8,
  });
  datasets.push({
    label: "Alt dışbükey zarf",
    type: "line",
    data: hullPts.map(p => ({ x: p.r, y: yOf(p), p })),
    borderColor: "#6d28d9", backgroundColor: "transparent",
    borderWidth: 2, pointRadius: 0, pointHoverRadius: 0, tension: 0, fill: false,
  });
  const yTop = Math.max(1e-6, Math.max(...pts.map(yOf)) * 1.08);
  const maxR = Math.max(...pts.map(p => p.r), 1);
  const xRight = maxR * 1.06;
  if (lambda != null && slope != null) {
    const k = lambda / areaRgb;
    let sel = hullPts[0];
    hullPts.forEach(p => { if (yOf(p) + k * p.r < yOf(sel) + k * sel.r) sel = p; });
    const x0 = sel.r, y0 = yOf(sel);
    // Teğeti çizim penceresine [0, xRight] x [0, yTop] aralığına kırp. Aksi halde
    // büyük negatif y değerleri gerçek noktaları grafiğin tepesine sıkıştırır.
    let p1, p2;
    if (Math.abs(slope) < 1e-15) {
      p1 = { x: 0, y: y0 }; p2 = { x: xRight, y: y0 };
    } else {
      const cand = [];
      const yL = y0 + slope * (0 - x0), yR = y0 + slope * (xRight - x0);
      if (yL >= 0 && yL <= yTop) cand.push({ x: 0, y: yL });
      if (yR >= 0 && yR <= yTop) cand.push({ x: xRight, y: yR });
      const xTop = x0 + (yTop - y0) / slope;
      if (xTop >= 0 && xTop <= xRight) cand.push({ x: xTop, y: yTop });
      const xZero = x0 + (0 - y0) / slope;
      if (xZero >= 0 && xZero <= xRight) cand.push({ x: xZero, y: 0 });
      if (cand.length >= 2) {
        cand.sort((a, b) => a.x - b.x);
        p1 = cand[0]; p2 = cand[cand.length - 1];
      } else {
        p1 = { x: 0, y: clamp(yL, 0, yTop) };
        p2 = { x: xRight, y: clamp(yR, 0, yTop) };
      }
      if (p2.x - p1.x < 1e-9) {
        p1 = { x: Math.max(0, x0 - xRight * 0.25), y: 0 };
        p2 = { x: Math.min(xRight, x0 + xRight * 0.25), y: 0 };
      }
    }
    datasets.push({
      label: `Teğet: eğim -lambda/A = ${slope.toExponential(2)}`,
      type: "line",
      data: [p1, p2],
      borderColor: "#b45309", backgroundColor: "transparent",
      borderWidth: 1.7, borderDash: [6, 4], pointRadius: 0, pointHoverRadius: 0, fill: false, tension: 0,
    });
    datasets.push({
      label: "Modern seçimi (lambda noktası)",
      type: "scatter",
      data: [{ x: sel.r, y: y0, p: sel }],
      backgroundColor: "transparent", borderColor: "#b45309", borderWidth: 2.3,
      pointRadius: 8, pointHoverRadius: 9, pointStyle: "circle",
    });
  }
  state.rdChart = new Chart($("#chart-rdplane"), {
    type: "scatter",
    data: { datasets },
    options: {
      parsing: false,
      interaction: { mode: "nearest", intersect: false },
      scales: {
        x: { type: "linear", min: 0, max: xRight, title: { display: true, text: "R = payload (bayt)" } },
        y: {
          type: "linear", min: 0, max: yTop,
          title: { display: true, text: "ağırlıklı MSE = D / A" },
          ticks: { callback: v => Number(v) >= 1000 ? fmtInt(v) : v },
        },
      },
      plugins: {
        legend: { position: "bottom", labels: { font: { size: 10 }, padding: 8 } },
        tooltip: {
          callbacks: {
            title: items => {
              const p = items[0].raw && items[0].raw.p;
              return p ? `Mod ${p.m + 1}: ${res.modes[p.m].label}` : "";
            },
            label: ctx => {
              const p = ctx.raw && ctx.raw.p;
              if (!p) return "";
              return [`R = ${fmtInt(p.r)} B`, `ağırlıklı MSE = ${fmtNum(ctx.parsed.y, 1)}`, `D = ${fmtInt(p.d)}`, p.hull ? "zarf üzerinde kaldığı için aday" : "zarfın dışında kaldığı için seçilmiyor"];
            },
          },
        },
      },
    },
  });

  let selHtml = "";
  METHOD_ORDER.forEach(m => {
    const e = res.methods[m];
    if (!e || e.status !== "ok") return;
    const mi = e.tile_modes[state.rdTile];
    const wmse = w * e.tile_sse[state.rdTile] / areaRgb;
    selHtml += `<div class="rd-sel-item"><span><span style="color:${METHOD_COLORS[m]}">[]</span> ${METHOD_SHORT[m]}</span><span><b>${esc(res.modes[mi].label)}</b> - ${fmtInt(e.tile_bytes[state.rdTile])} B - wMSE ${fmtInt(wmse)}</span></div>`;
  });
  $("#rd-selections").innerHTML = selHtml;
}

/* ---------- Görsel sekmesi olayları ---------- */
function setupImageEvents() {
  setupOriginalEvents();
  $("#budget-slider").addEventListener("input", e => { setBudgetValue(Number(e.target.value), false); });
  $("#budget-slider").addEventListener("change", () => { solveImage(); });
  $("#solve-btn").addEventListener("click", solveImage);
  $("#toggle-grid").addEventListener("change", renderOriginal);
  $("#toggle-importance").addEventListener("change", renderOriginal);
  $$(".view-switch .seg-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      state.viewMode = btn.dataset.view;
      $$(".view-switch .seg-btn").forEach(b => b.classList.toggle("active", b === btn));
      drawMethodCanvases();
      updateModeLegend();
    });
  });
  $("#waterfall-method").addEventListener("change", renderWaterfallChart);
  $("#rd-prev").addEventListener("click", () => { state.rdTile -= 1; renderRDPlane(); });
  $("#rd-next").addEventListener("click", () => { state.rdTile += 1; renderRDPlane(); });
  $("#rd-tile-slider").addEventListener("input", e => { state.rdTile = Number(e.target.value); renderRDPlane(); });
  setupAnimEvents();
}

/* =====================================================================
   VİDEO SEKMESİ
   ===================================================================== */
function ensureVideoLoaded() {
  if (!state.meta) return;
  buildVideoBudgetButtons();
  const b = state.video.budgetKb != null ? state.video.budgetKb : state.meta.video.default_budget_kb;
  if (!state.video.data || state.video.budgetKb !== b) loadVideoBudget(b);
}
function buildVideoBudgetButtons() {
  if (state.video.buttonsBuilt) return;
  state.video.buttonsBuilt = true;
  const box = $("#video-budget-buttons");
  box.innerHTML = "";
  state.meta.video.budgets_kb.forEach(b => {
    const btn = document.createElement("button");
    btn.className = "preset-btn";
    btn.dataset.kb = b;
    const kbps = Math.round(b * 1024 * 8 / 1000 / state.meta.video.duration_s);
    btn.textContent = `${b} KB (~ ${kbps} kbps x ${state.meta.video.duration_s} sn)`;
    btn.addEventListener("click", () => loadVideoBudget(b));
    box.appendChild(btn);
  });
}
async function loadVideoBudget(b) {
  if (!state.meta) return;
  pauseVideo();
  $$("#video-budget-buttons .preset-btn").forEach(btn => btn.classList.toggle("active", Number(btn.dataset.kb) === Number(b)));
  const status = $("#video-status");
  status.textContent = "Video sonuçları hazırlanıyor...";
  try {
    let data = state.video.loaded[b];
    if (!data) {
      data = await fetchJSON(`/api/video?budget_kb=${encodeURIComponent(b)}`);
      state.video.loaded[b] = data;
    }
    state.video.data = data;
    state.video.budgetKb = Number(b);
    state.video.frameIdx = 0;
    const frames = data.methods.uniform.frames.length;
    $("#video-seek").max = frames - 1;
    $("#video-seek").value = 0;
    const kbps = Math.round(data.budget.bytes * 8 / 1000 / data.video.duration_s);
    status.textContent = `Hazır. ${fmtBytes(data.budget.bytes)} bütçeyle (yaklaşık ${kbps} kbps x ${data.video.duration_s} sn) ${data.skip.count} kare atlandı ve .yhnv akışları çözüldü.`;
    renderVideo();
  } catch (err) {
    console.error(err);
    status.textContent = "Hata: " + err.message;
  }
}
function pauseVideo() {
  const v = state.video;
  v.playing = false;
  if (v.raf) cancelAnimationFrame(v.raf);
  v.raf = null;
  ["video-orig", "video-uniform", "video-modern"].forEach(id => { const el = document.getElementById(id); if (el) el.pause(); });
  const btn = $("#video-play"); if (btn) btn.textContent = "Oynat";
}
function videoEls() {
  return ["video-orig", "video-uniform", "video-modern"].map(id => document.getElementById(id));
}
function renderVideo() {
  const d = state.video.data;
  if (!d) return;
  const key = state.video.budgetKb + "|" + d.video.id;
  const srcs = [d.video.original_mp4, d.methods.uniform.mp4_url, d.methods.lagrangian.mp4_url];
  const els = videoEls();
  const srcKey = srcs.join("|");
  if (state.video.srcKey !== srcKey) {
    state.video.srcKey = srcKey;
    els.forEach((v, i) => { v.src = srcs[i]; v.load(); });
  }
  els.forEach(v => { v.pause(); try { v.currentTime = 0.001; } catch (e) { } });
  $("#video-play").textContent = "Oynat";
  const mu = d.methods.uniform, mm = d.methods.lagrangian;
  $("#vbadge-uniform").textContent = `${fmtBytes(mu.file_bytes)} - PSNR ${fmtNum(mu.psnr_mean, 2)}`;
  $("#vbadge-modern").textContent = `${fmtBytes(mm.file_bytes)} - PSNR ${fmtNum(mm.psnr_mean, 2)}`;
  $("#video-meta-line").textContent = `${d.video.duration_s} saniyelik klipte ${d.video.fps} fps hızında ${d.video.n_frames} kare var. Görüntü ${d.video.width}x${d.video.height} px ve ${d.video.rows}x${d.video.cols} = ${d.video.n_tiles} karodan oluşuyor; ortalama farkı ${d.skip.threshold} değerinin altında kalan kareler atlanıyor.`;
  $("#video-budget-formula").textContent = `Toplam bütçe ${fmtBytes(d.budget.bytes)}. Bunun ${fmtInt(d.budget.global_header_bytes)} baytı global başlığa, ${fmtInt(d.budget.skip_overhead_bytes)} baytı atlanan kare işaretlerine, ${fmtInt(d.budget.normal_header_bytes)} baytı normal kare başlıklarına gidiyor; karolara ${fmtInt(d.budget.payload_budget_bytes)} bayt kalıyor (en az ${fmtInt(d.budget.payload_min_bytes)} bayt gerekiyor).`;
  // Özet kartları
  const sumHtml = [["Uniform baseline", mu, "amber"], ["Modern: Lagrangian RDO", mm, "violet"]].map(([title, e, cls]) => `
    <div class="vsum-card">
      <h4><span class="badge ${cls}">${title}</span></h4>
      <div class="vsum-grid">
        <div>Dosya<b>${fmtBytes(e.file_bytes)}</b></div>
        <div>Bütçe<b>%${fmtNum(e.budget_pct, 1)}</b></div>
        <div>Payload<b>${fmtBytes(e.payload_bytes)}</b></div>
        <div>Ort. PSNR<b>${fmtNum(e.psnr_mean, 2)} dB</b></div>
        <div>Ort. SSIM<b>${fmtNum(e.ssim_mean, 4)}</b></div>
        <div>Kodlama/çözme<b>${fmtMs(e.encode_ms)} / ${fmtMs(e.decode_ms)}</b></div>
      </div>
    </div>`).join("");
  $("#video-summary").innerHTML = sumHtml;
  const keyName = String(state.video.budgetKb).replace(".", "p");
  $("#video-downloads").innerHTML = `
    <a href="${mu.stream_url}" download>Uniform .yhnv  (${fmtBytes(mu.file_bytes)})</a>
    <a href="${mm.stream_url}" download>Modern .yhnv  (${fmtBytes(mm.file_bytes)})</a>
    <a href="${mu.mp4_url}" target="_blank">Uniform mp4 (izleme)</a>
    <a href="${mm.mp4_url}" target="_blank">Modern mp4 (izleme)</a>`;
  // Mod renk açıklaması
  $("#video-mode-legend").innerHTML = `<span class="ml-item"><b>Mod renkleri:</b></span>` + modeColorLegendHtml(d.modes);
  // Kare görüntüleri + haritalar + grafikler
  setVideoFrame(0, false);
  renderVideoCharts();
}
function videoFrameMetrics(d, idx) {
  const mu = d.methods.uniform.frames[idx], mm = d.methods.lagrangian.frames[idx];
  return { mu, mm };
}
function setVideoFrame(idx, seek = true) {
  const d = state.video.data;
  if (!d) return;
  const N = d.video.n_frames;
  idx = clamp(Math.round(idx), 0, N - 1);
  state.video.frameIdx = idx;
  $("#video-seek").value = idx;
  $("#video-frame-label").textContent = `Kare ${idx} / ${N - 1}`;
  if (seek && !state.video.playing) {
    const t = Math.min(d.video.duration_s - 0.02, idx / d.video.fps + 0.001);
    videoEls().forEach(v => { try { v.currentTime = t; } catch (e) { } });
  }
  updateVideoFrameUI();
  drawVideoMaps();
}
function updateVideoFrameUI() {
  const d = state.video.data;
  if (!d) return;
  const idx = state.video.frameIdx;
  const { mu, mm } = videoFrameMetrics(d, idx);
  const skip = mu.skip;
  const origUrl = `/cache/video/frames/original/f_${String(idx).padStart(2, "0")}.jpg`;
  $("#video-frame-psnr").textContent = `Kare ${idx}: ${skip ? "önceki kareyle aynı olduğu için atlandı ve yalnızca 1 bayt harcandı" : "normal kare olarak kodlandı"}. Uniform ${fmtBytes(mu.bytes)} ile ${fmtNum(mu.psnr, 2)} dB, Modern ${fmtBytes(mm.bytes)} ile ${fmtNum(mm.psnr, 2)} dB.`;
  const cell = (title, url, info) => `<div class="vf-cell"><img src="${url}" alt="${esc(title)}"><div class="vf-label"><span>${title}</span><span>${info}</span></div></div>`;
  $("#video-frame-images").innerHTML =
    cell(`Orijinal - kare ${idx}`, origUrl, skip ? "SKIP" : "-") +
    cell(`Uniform baseline`, mu.image_url, skip ? "SKIP - 1 B" : `${fmtInt(mu.bytes)} B - ${fmtNum(mu.psnr, 2)} dB`) +
    cell(`Modern (RDO)`, mm.image_url, skip ? "SKIP - 1 B" : `${fmtInt(mm.bytes)} B - ${fmtNum(mm.psnr, 2)} dB`);
  $("#map-frame-label").textContent = `İncelenen kare: ${idx}${skip ? " (atlandı)" : ""}`;
}
const MAP_GEOM = { width: 900, height: 350, x0: 66, y0: 28, x1: 888, y1: 316 };
function drawModeMapCanvas(cv, d, methodKey) {
  const N = d.video.n_frames, T = d.video.n_tiles, cols = d.video.cols;
  const g = MAP_GEOM;
  const cw = (g.x1 - g.x0) / N, ch = (g.y1 - g.y0) / T;
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.fillStyle = "#f8fafc"; ctx.fillRect(0, 0, cv.width, cv.height);
  const frames = d.methods[methodKey].frames;
  // skip sütunları
  frames.forEach((fr, f) => {
    if (!fr.skip) return;
    ctx.fillStyle = "rgba(100,116,139,.20)";
    ctx.fillRect(g.x0 + f * cw, g.y0, cw, g.y1 - g.y0);
  });
  // hücreler
  frames.forEach((fr, f) => {
    if (fr.skip || !fr.modes) return;
    for (let t = 0; t < T; t++) {
      const mi = fr.modes[t];
      ctx.fillStyle = modeColor(mi, d.modes.length);
      ctx.fillRect(g.x0 + f * cw + 0.4, g.y0 + t * ch + 0.3, Math.max(1, cw - 0.8), Math.max(1, ch - 0.6));
    }
  });
  // ızgara / ayırıcılar
  ctx.strokeStyle = "rgba(15,23,42,.08)"; ctx.lineWidth = 1;
  ctx.beginPath();
  for (let t = 0; t <= T; t++) { const y = g.y0 + t * ch; ctx.moveTo(g.x0, y); ctx.lineTo(g.x1, y); }
  ctx.stroke();
  ctx.strokeStyle = "rgba(15,23,42,.24)";
  ctx.beginPath();
  for (let r = 0; r <= 5; r++) { const y = g.y0 + r * 8 * ch; ctx.moveTo(g.x0, y); ctx.lineTo(g.x1, y); }
  ctx.stroke();
  // etiketler
  ctx.fillStyle = "#475569"; ctx.font = "10px 'IBM Plex Mono', monospace"; ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  for (let f = 0; f < N; f += 5) ctx.fillText(String(f), g.x0 + (f + 0.5) * cw, g.y0 - 9);
  ctx.fillText(String(N - 1), g.x1 - cw * 0.5, g.y0 - 9);
  ctx.textAlign = "right";
  for (let r = 0; r < 5; r++) ctx.fillText(`karo ${r * 8}-${r * 8 + 7}`, g.x0 - 6, g.y0 + (r * 8 + 4) * ch);
  // skip etiketi
  ctx.fillStyle = "#475569"; ctx.textAlign = "center";
  // skip bölgeleri (ardışık bloklar)
  let f = 0;
  while (f < N) {
    if (!frames[f].skip) { f++; continue; }
    let f2 = f; while (f2 + 1 < N && frames[f2 + 1].skip) f2++;
    const xm = g.x0 + (f + f2 + 1) * cw / 2;
    ctx.save(); ctx.translate(xm, g.y1 + 14); ctx.fillStyle = "#64748b"; ctx.font = "9px 'IBM Plex Mono', monospace"; ctx.textAlign = "center"; ctx.fillText(`skip ${f}-${f2}`, 0, 0); ctx.restore();
    f = f2 + 1;
  }
  // seçili kare
  const si = state.video.frameIdx;
  ctx.strokeStyle = "#0f4c75"; ctx.lineWidth = 2.2;
  ctx.strokeRect(g.x0 + si * cw, g.y0, cw, g.y1 - g.y0);
}
function drawVideoMaps() {
  const d = state.video.data;
  if (!d) return;
  const cu = $("#map-uniform-canvas"), cm = $("#map-modern-canvas");
  if (cu && cm) {
    drawModeMapCanvas(cu, d, "uniform");
    drawModeMapCanvas(cm, d, "lagrangian");
  }
}
function mapCellAt(cv, e) {
  const r = cv.getBoundingClientRect();
  const x = (e.clientX - r.left) * (cv.width / r.width);
  const y = (e.clientY - r.top) * (cv.height / r.height);
  const g = MAP_GEOM;
  const d = state.video.data;
  if (!d || x < g.x0 || x > g.x1 || y < g.y0 || y > g.y1) return null;
  const N = d.video.n_frames, T = d.video.n_tiles;
  const f = clamp(Math.floor((x - g.x0) / ((g.x1 - g.x0) / N)), 0, N - 1);
  const t = clamp(Math.floor((y - g.y0) / ((g.y1 - g.y0) / T)), 0, T - 1);
  return { f, t };
}
function setupVideoEvents() {
  $("#video-play").addEventListener("click", () => {
    const d = state.video.data;
    if (!d) return;
    if (state.video.playing) { pauseVideo(); return; }
    const els = videoEls();
    if (els.some(v => !v.src)) return;
    if (els[0].ended || els[0].currentTime >= els[0].duration - 0.05) {
      els.forEach(v => { try { v.currentTime = 0; } catch (e) { } });
      state.video.frameIdx = 0;
    }
    const t0 = els[0].currentTime;
    els.forEach(v => { try { v.currentTime = t0; } catch (e) { } });
    state.video.playing = true;
    $("#video-play").textContent = "Duraklat";
    Promise.allSettled(els.map(v => v.play()));
    videoTick();
  });
  $("#video-seek").addEventListener("input", e => { pauseVideo(); setVideoFrame(Number(e.target.value)); });
  $("#video-prev").addEventListener("click", () => { pauseVideo(); setVideoFrame(state.video.frameIdx - 1); });
  $("#video-next").addEventListener("click", () => { pauseVideo(); setVideoFrame(state.video.frameIdx + 1); });
  ["map-uniform-canvas", "map-modern-canvas"].forEach((id, idx) => {
    const cv = document.getElementById(id);
    if (!cv) return;
    cv.addEventListener("mousemove", e => {
      const d = state.video.data; if (!d) return;
      const cell = mapCellAt(cv, e);
      const tip = $("#map-tooltip");
      if (!cell) { tip.classList.add("hidden"); return; }
      const methodKey = idx === 0 ? "uniform" : "lagrangian";
      const fr = d.methods[methodKey].frames[cell.f];
      const cols = d.video.cols;
      const r = Math.floor(cell.t / cols), c = cell.t % cols;
      let txt;
      if (fr.skip) txt = `Kare ${cell.f} - atlandı\nBu kare önceki kareyle aynı olduğu için yalnızca 1 baytlık işaret taşıyor.\n${METHOD_SHORT[methodKey]}`;
      else txt = `Kare ${cell.f}, karo #${cell.t} (satır ${r}, sütun ${c})\nMod: ${d.modes[fr.modes[cell.t]].label}\n${METHOD_SHORT[methodKey]}: kare ${fmtInt(fr.bytes)} bayt, PSNR ${fmtNum(fr.psnr, 2)} dB`;
      tip.textContent = txt;
      tip.classList.remove("hidden");
      const tw = tip.offsetWidth, th = tip.offsetHeight;
      tip.style.left = Math.min(window.innerWidth - tw - 8, e.clientX + 14) + "px";
      tip.style.top = Math.max(8, e.clientY - th - 10) + "px";
    });
    cv.addEventListener("mouseleave", () => $("#map-tooltip").classList.add("hidden"));
    cv.addEventListener("click", e => {
      const cell = mapCellAt(cv, e);
      if (cell) { pauseVideo(); setVideoFrame(cell.f); }
    });
  });
}
function videoTick() {
  const v = state.video;
  if (!v.playing || !v.data) return;
  const d = v.data;
  const els = videoEls();
  const main = els[0];
  if (main.ended || main.currentTime >= main.duration - 0.001) {
    pauseVideo();
    setVideoFrame(d.video.n_frames - 1, false);
    return;
  }
  const idx = clamp(Math.floor(main.currentTime * d.video.fps + 0.0005), 0, d.video.n_frames - 1);
  if (idx !== v.frameIdx) setVideoFrame(idx, false);
  // diğer videoları kılavuza yakın tut (kayma birikmesin)
  for (let i = 1; i < els.length; i++) {
    if (Math.abs(els[i].currentTime - main.currentTime) > 0.18) {
      try { els[i].currentTime = main.currentTime; } catch (e) { }
    }
  }
  v.raf = requestAnimationFrame(videoTick);
}
function renderVideoCharts() {
  destroyCharts(state.video.charts);
  const d = state.video.data;
  if (!d || !window.Chart) return;
  const N = d.video.n_frames;
  const labels = Array.from({ length: N }, (_, i) => String(i));
  const fu = d.methods.uniform.frames, fm = d.methods.lagrangian.frames;
  const skip = d.skip.flags;
  const baseScales = (yTitle) => ({
    x: { title: { display: true, text: "kare" }, ticks: { maxTicksLimit: 14 } },
    y: { title: { display: true, text: yTitle } },
  });
  state.video.charts.bits = new Chart($("#video-chart-bits"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Uniform", data: fu.map(f => f.bytes), backgroundColor: "rgba(180,83,9,.80)", borderRadius: 2, categoryPercentage: .82, barPercentage: .9 },
        { label: "Modern (RDO)", data: fm.map(f => f.bytes), backgroundColor: "rgba(109,40,217,.80)", borderRadius: 2, categoryPercentage: .82, barPercentage: .9 },
      ],
    },
    options: {
      scales: baseScales("kare başına bayt"),
      plugins: {
        legend: { position: "bottom" },
        skipBands: { skip },
        tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtInt(ctx.parsed.y)} B` } },
      },
    },
  });
  state.video.charts.psnr = new Chart($("#video-chart-psnr"), {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "Uniform", data: fu.map(f => f.psnr), borderColor: METHOD_COLORS.uniform, backgroundColor: METHOD_COLORS.uniform, tension: .2, pointRadius: 1.6, borderWidth: 2 },
        { label: "Modern (RDO)", data: fm.map(f => f.psnr), borderColor: METHOD_COLORS.lagrangian, backgroundColor: METHOD_COLORS.lagrangian, tension: .2, pointRadius: 1.6, borderWidth: 2 },
      ],
    },
    options: {
      scales: baseScales("PSNR (dB)"),
      plugins: {
        legend: { position: "bottom" },
        skipBands: { skip },
        tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtNum(ctx.parsed.y, 2)} dB` } },
      },
    },
  });
  const budgetUsed = fm.map((f, i) => f.skip ? 0 : ((d.budget.frame_budgets_modern_used[String(i)] || 0) + d.budget.normal_header_bytes) / 1024);
  state.video.charts.importance = new Chart($("#video-chart-importance"), {
    type: "bar",
    data: {
      labels,
      datasets: [
        { type: "bar", label: "Önem skoru (yumuşatılmış)", data: d.temporal.smooth_score, backgroundColor: "rgba(14,116,144,.36)", borderRadius: 2, yAxisID: "y", order: 2 },
        { type: "line", label: "Modern kare bütçesi (KB)", data: budgetUsed, borderColor: METHOD_COLORS.lagrangian, backgroundColor: METHOD_COLORS.lagrangian, borderWidth: 2, pointRadius: 1.8, tension: .15, yAxisID: "y1", order: 1 },
      ],
    },
    options: {
      scales: {
        x: { title: { display: true, text: "kare" }, ticks: { maxTicksLimit: 14 } },
        y: { position: "left", beginAtZero: true, title: { display: true, text: "önem skoru" } },
        y1: { position: "right", beginAtZero: true, title: { display: true, text: "kare bütçesi (KB)" }, grid: { drawOnChartArea: false } },
      },
      plugins: {
        legend: { position: "bottom" },
        skipBands: { skip },
      },
    },
  });
}

/* =====================================================================
   DENEYLER SEKMESİ
   ===================================================================== */
async function ensureExperiments() {
  if (state.expLoaded || state.expLoading) return;
  state.expLoading = true;
  try {
    state.experiments = await fetchJSON("/api/experiments");
    state.expLoaded = true;
    renderExperiments();
  } catch (err) {
    console.error(err);
    $("#exp-loading").textContent = "Deney sonuçları yüklenemedi: " + err.message + " Önce `python3 benchmark.py` komutunu çalıştırmanız gerekiyor.";
  } finally {
    state.expLoading = false;
  }
}
function methodBadge(m) {
  const cls = m === "uniform" ? "amber" : m === "greedy" ? "sky" : m === "lagrangian" ? "violet" : "green";
  return `<span class="badge ${cls}">${esc(METHOD_SHORT[m])}</span>`;
}
function renderExperiments() {
  const exp = state.experiments;
  if (!exp) return;
  $("#exp-loading").classList.add("hidden");
  $("#exp-content").classList.remove("hidden");
  const dt = new Date(exp.generated_at);
  $("#exp-generated").textContent = "Üretim: " + dt.toLocaleString("tr-TR");
  const cond = exp.conditions;
  const condItems = [
    ["Python", cond.python], ["NumPy", cond.numpy], ["Pillow", cond.pillow],
    ["Platform", cond.platform], ["İşlemci", cond.processor], ["CPU çekirdeği", cond.cpu_count],
    ["Deney süresi", exp.total_benchmark_s + " sn"], ["Proje dizini", cond.project_dir],
  ];
  $("#exp-conditions").innerHTML = condItems.map(([k, v]) =>
    `<div class="cond-item"><span class="k">${esc(k)}</span><span class="v">${esc(v)}</span></div>`).join("");
  $("#exp-total-time").textContent = "Bütün metrikler koddan hesaplanıyor. Süreler kısa bir ısınma turundan sonra alınan tekrarların medyanı; ayrıntılı koşullar için benchmark.py ve README.md dosyalarına bakabilirsiniz.";

  renderScalability(exp.scalability);
  renderOptimality(exp.optimality);
  renderExternal(exp.external_reference);
  renderHuffman(exp.huffman_vs_fixed);
}
function renderScalability(sc) {
  const sizes = sc.sizes;
  const g = sc.series.greedy, l = sc.series.lagrangian, dp = sc.series.dp;
  const refAnchorT = sizes[Math.min(sizes.length - 1, sizes.indexOf(10000) >= 0 ? sizes.indexOf(10000) : sizes.length - 1)];
  const gAnchor = g.find(e => e.T === refAnchorT) || g[g.length - 1];
  const mkRef = (label, fn, color) => ({
    label, data: sizes.map(T => ({ x: T, y: gAnchor.time_ms * fn(T) / fn(refAnchorT) })),
    borderColor: color, backgroundColor: "transparent", borderDash: [5, 5], borderWidth: 1.3,
    pointRadius: 0, pointHoverRadius: 0, showLine: true, tension: 0,
  });
  const ds = [
    { label: "Greedy", data: g.map(e => ({ x: e.T, y: e.time_ms })), borderColor: METHOD_COLORS.greedy, backgroundColor: METHOD_COLORS.greedy, showLine: true, pointRadius: 4, borderWidth: 2, tension: .15 },
    { label: "Lagrangian RDO", data: l.map(e => ({ x: e.T, y: e.time_ms })), borderColor: METHOD_COLORS.lagrangian, backgroundColor: METHOD_COLORS.lagrangian, showLine: true, pointRadius: 4, borderWidth: 2, tension: .15 },
    { label: "DP (tamamlanan)", data: dp.filter(e => e.status === "ok").map(e => ({ x: e.T, y: e.time_ms })), borderColor: METHOD_COLORS.dp, backgroundColor: METHOD_COLORS.dp, showLine: true, pointRadius: 6, pointStyle: "rectRot", borderWidth: 2, tension: 0 },
    mkRef("referans ~T", T => T, "rgba(100,116,139,.65)"),
    mkRef("referans ~T log T", T => T * Math.log2(T), "rgba(180,83,9,.55)"),
  ];
  if (state.expCharts.scalability) state.expCharts.scalability.destroy();
  const allTimes = [];
  g.forEach(e => allTimes.push(e.time_ms));
  l.forEach(e => allTimes.push(e.time_ms));
  dp.forEach(e => { if (e.status === "ok") allTimes.push(e.time_ms); });
  const scYMin = Math.min(...allTimes) * 0.7, scYMax = Math.max(...allTimes) * 1.4;
  state.expCharts.scalability = new Chart($("#chart-scalability"), {
    type: "scatter",
    data: { datasets: ds },
    options: {
      parsing: false,
      interaction: { mode: "nearest", intersect: false },
      scales: {
        x: {
          type: "logarithmic", min: Math.min(...sizes) * 0.75, max: Math.max(...sizes) * 1.35,
          afterBuildTicks: axis => { axis.ticks = sizes.map(v => ({ value: v })); },
          title: { display: true, text: "T = karo sayısı (log)" },
          ticks: { callback: v => Number(v).toLocaleString("tr-TR") },
        },
        y: {
          type: "logarithmic", min: scYMin, max: scYMax,
          afterBuildTicks: axis => { axis.ticks = niceLogTicks(scYMin, scYMax, 7).map(v => ({ value: v })); },
          title: { display: true, text: "süre (ms, log)" },
          ticks: { callback: v => { const n = Number(v); return n >= 1 ? (Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : n.toPrecision(2)) : n.toPrecision(2); } },
        },
      },
      plugins: {
        legend: { position: "bottom", labels: { font: { size: 10 }, padding: 7 } },
        tooltip: {
          callbacks: {
            title: items => `T = ${items[0].parsed.x ? fmtInt(items[0].parsed.x) : "?"}`,
            label: ctx => `${ctx.dataset.label}: ${ctx.parsed.y == null ? "-" : fmtMs(ctx.parsed.y)}`,
          },
        },
      },
    },
  });
  const statusBadge = e => {
    if (e.status === "ok") return `<span class="badge green">ok</span>`;
    if (e.status === "skipped_memory") return `<span class="badge amber">bellek sınırı</span>`;
    if (e.status === "timeout") return `<span class="badge red">zaman aşımı</span>`;
    return `<span class="badge red">${esc(e.status)}</span>`;
  };
  const comp = sc.comparison || [];
  let html = `<thead><tr><th>T</th><th>Greedy (ms)</th><th>Lagrangian (ms)</th><th>DP durum</th><th>DP süre (ms)</th><th>B<sub>u</sub></th><th>Tahmini işlem</th><th>DP bellek</th><th>L - DP</th></tr></thead><tbody>`;
  sizes.forEach((T, i) => {
    const gi = g[i], li = l[i], di = dp[i];
    const ci = comp[i] || {};
    let cmp = "-";
    if (ci.dp_status === "ok") {
      if (ci.diff_tiles === 0) cmp = `<span class="badge green">aynı seçim</span>`;
      else cmp = `${ci.diff_tiles}/${fmtInt(T)} karo - %${fmtNum(ci.lagrangian_gap_pct, 2)}`;
    }
    html += `<tr><td>${fmtInt(T)}</td><td>${fmtNum(gi.time_ms, 2)}</td><td>${fmtNum(li.time_ms, 2)}</td>
      <td>${statusBadge(di)}</td><td>${di.status === "ok" ? fmtNum(di.time_ms, 1) : "-"}</td>
      <td>${fmtInt(di.budget_units)}</td><td>${fmtInt(di.projected_ops)}</td>
      <td>${di.status === "ok" ? fmtNum(di.memory_mb, 1) + " MB" : "-"}</td><td>${cmp}</td></tr>`;
  });
  html += `</tbody>`;
  $("#scalability-table").innerHTML = html;
  $("#scalability-note").innerHTML = `Deneyde her karonun maliyeti 2-4 birimlik bir tabandan başlayıp adım adım artıyor; bozulma profili ise karoların yarısında kazançların daha sonra açılacağı şekilde kurgulandı (rastgelelik için seed = 2026 + T kullanıldı). Toplam bütçe, taban maliyetlerin toplamının 1.30 katı olarak belirlendi. DP ${sc.dp_unit_bytes} baytlık birimlerle çalıştı; süre sınırı ${sc.dp_time_limit_s} saniye, bellek sınırı ${sc.dp_memory_limit_mb} MB. T <= 5.000 için Greedy ve Lagrangian'da 3 tekrarın, daha büyük boyutlarda 2 tekrarın medyanı alındı; DP tek seferde ölçüldü. Bellek sınırına takılan noktalarda süre uydurmadık; yalnızca teorik işlem sayısını (T*B<sub>u</sub>*L) raporluyoruz. Büyük T'de Lagrangian ile DP'nin aynı seçimi bulması beklenen bir sonuç: Lagrangian dışbükey zarf üzerinde LP gevşetmesini, DP ise tam sayılı problemi çözüyor. Karo sayısı arttıkça integralite açığı tek bir karonun maliyetiyle sınırlı kaldığı için göreli fark ~O(1/T) kadar küçülüyor; bu sette T >= 500'de LP çözümü integral çıkıyor. Yani bu ölçekte asıl fark kalitede değil, süre ve bellekte.`;
  const hc = sc.hard_cases || [];
  if (hc.length) {
    let hh = `<div class="hard-title">Küçük ama zor örnekler: DP ile Lagrangian arasındaki fark burada belirginleşiyor</div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Örnek</th><th>T</th><th>Bütçe</th><th>Greedy - DP</th><th>Lagrangian - DP</th><th>Farklı seçim</th><th>DP zarf dışı</th></tr></thead><tbody>`;
    hc.forEach(c => {
      hh += `<tr><td>${esc(c.name)}</td><td>${c.T}</td><td>${fmtInt(c.budget)} B</td><td>%${fmtNum(c.greedy_gap_pct, 2)}</td><td>%${fmtNum(c.lagrangian_gap_pct, 2)}</td><td>${c.diff_tiles}/${c.T} karo</td><td>${c.dp_off_hull_tiles}/${c.T}</td></tr>`;
    });
    hh += `</tbody></table></div><div class="hard-note">Bu örneklerde maliyet adımları kaba, bazı ara modlar dışbükey zarfın dışında ve bütçe sıkı; DP 1 baytlık birimle tam optimal çalıştı. Lagrangian yalnızca zarf noktalarını kullanabildiği ve artan bütçeyi zarf üzerinde tamamlayabildiği için burada gözle görülür bir fark oluştu. Sütunlardaki yüzdeler, ilgili yöntemin DP referansına göre amaç değerinde ne kadar kötü olduğunu gösteriyor.</div>`;
    $("#hard-cases").innerHTML = hh;
  } else {
    $("#hard-cases").innerHTML = "";
  }
}
function renderOptimality(opt) {
  const methods = opt.methods;
  const budgets = opt.budgets_kb;
  const ds = METHOD_ORDER.map(m => ({
    label: METHOD_SHORT[m], data: methods[m].wpsnr, borderColor: METHOD_COLORS[m], backgroundColor: METHOD_COLORS[m],
    tension: .2, pointRadius: 3.5, borderWidth: 2,
  }));
  if (state.expCharts.optimality) state.expCharts.optimality.destroy();
  state.expCharts.optimality = new Chart($("#chart-optimality"), {
    type: "line",
    data: { labels: budgets.map(b => b + " KB"), datasets: ds },
    options: {
      scales: { x: { title: { display: true, text: "Bütçe" } }, y: { title: { display: true, text: "WPSNR (dB)" } } },
      plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtNum(ctx.parsed.y, 2)} dB` } } },
    },
  });
  let html = `<thead><tr><th>Bütçe</th><th>Yöntem</th><th>WPSNR (dB)</th><th>PSNR (dB)</th><th>Kullanım</th><th>Tahsis süresi</th></tr></thead><tbody>`;
  budgets.forEach((b, i) => {
    METHOD_ORDER.forEach((m, k) => {
      const e = methods[m];
      const best = methods.dp.wpsnr[i];
      const val = e.wpsnr[i];
      const cls = (k < 3 && val != null && best != null && (best - val) < 0.05) ? "best" : "";
      const budgetCell = k === 0 ? `<td rowspan="4"><b>${b} KB</b></td>` : "";
      html += `<tr>${budgetCell}<td>${methodBadge(m)}</td><td class="${cls}">${val == null ? "-" : fmtNum(val, 2)}</td>
        <td>${e.psnr[i] == null ? "-" : fmtNum(e.psnr[i], 2)}</td><td>${e.budget_pct[i] == null ? "-" : "%" + fmtNum(e.budget_pct[i], 1)}</td><td>${fmtMs(e.time_ms[i])}</td></tr>`;
    });
  });
  html += `</tbody>`;
  $("#optimality-table").innerHTML = html;
  $("#optimality-desc").textContent = `${opt.sample_title} görseli (${opt.image_size[0]}x${opt.image_size[1]}, ${opt.n_tiles} karo, ${opt.n_modes} mod, başlık ${opt.header_bytes} B) üzerinde ölçüldü. Buradaki WPSNR, PSNR ve amaç değeri, her karo ve modun gerçekten kodlanıp çözülmesiyle çıkarılan RD tablosundan hesaplandı.`;
  const gaps = opt.gaps_vs_dp;
  if (state.expCharts.gap) state.expCharts.gap.destroy();
  state.expCharts.gap = new Chart($("#chart-gap"), {
    type: "bar",
    data: {
      labels: budgets.map(b => b + " KB"),
      datasets: [
        { label: "Greedy amaç açığı (%)", data: gaps.greedy.objective_gap_pct, backgroundColor: "rgba(3,105,161,.78)", borderRadius: 5 },
        { label: "Lagrangian amaç açığı (%)", data: gaps.lagrangian.objective_gap_pct, backgroundColor: "rgba(109,40,217,.80)", borderRadius: 5 },
      ],
    },
    options: {
      scales: { x: { title: { display: true, text: "Bütçe" } }, y: { title: { display: true, text: "DP'ye göre amaç değeri farkı (%) - küçük daha iyi" }, suggestedMin: 0 } },
      plugins: {
        legend: { position: "bottom" },
        tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: %${fmtNum(ctx.parsed.y, 2)} (${ctx.dataset.label.startsWith("Greedy") ? "Greedy" : "Lagrangian"} DP'den bu kadar daha kötü amaç değeri)` } },
      },
    },
  });
  let gh = `<thead><tr><th>Bütçe</th><th>Greedy WPSNR farkı</th><th>Greedy amaç farkı</th><th>Lagrangian WPSNR farkı</th><th>Lagrangian amaç farkı</th><th>Uniform WPSNR farkı</th><th>Uniform amaç farkı</th></tr></thead><tbody>`;
  budgets.forEach((b, i) => {
    const cell = (arr, suffix, d) => arr[i] == null ? "-" : (arr[i] >= 0 ? "+" : "") + fmtNum(arr[i], d) + suffix;
    gh += `<tr><td><b>${b} KB</b></td>
      <td class="${gaps.greedy.wpsnr_gap_db[i] >= 0 && gaps.greedy.wpsnr_gap_db[i] < 0.05 ? "best" : ""}">${cell(gaps.greedy.wpsnr_gap_db, " dB", 2)}</td><td>${cell(gaps.greedy.objective_gap_pct, "%", 2)}</td>
      <td class="${gaps.lagrangian.wpsnr_gap_db[i] >= 0 && gaps.lagrangian.wpsnr_gap_db[i] < 0.05 ? "best" : ""}">${cell(gaps.lagrangian.wpsnr_gap_db, " dB", 2)}</td><td>${cell(gaps.lagrangian.objective_gap_pct, "%", 2)}</td>
      <td>${cell(gaps.uniform.wpsnr_gap_db, " dB", 2)}</td><td>${cell(gaps.uniform.objective_gap_pct, "%", 2)}</td></tr>`;
  });
  gh += `</tbody>`;
  $("#gap-table").innerHTML = gh;
}
function renderExternal(ext) {
  const ds = [
    { label: "Pillow JPEG (referans)", data: ext.jpeg_psnr, borderColor: "#be185d", backgroundColor: "#be185d", tension: .2, pointRadius: 4, borderWidth: 2 },
    { label: "Modern (Lagrangian RDO)", data: ext.modern_psnr, borderColor: METHOD_COLORS.lagrangian, backgroundColor: METHOD_COLORS.lagrangian, tension: .2, pointRadius: 4, borderWidth: 2 },
    { label: "Uniform + BS", data: ext.uniform_psnr, borderColor: METHOD_COLORS.uniform, backgroundColor: METHOD_COLORS.uniform, tension: .2, pointRadius: 3, borderWidth: 2 },
  ];
  if (state.expCharts.external) state.expCharts.external.destroy();
  state.expCharts.external = new Chart($("#chart-external"), {
    type: "line",
    data: { labels: ext.budgets_kb.map(b => b + " KB"), datasets: ds },
    options: {
      scales: { x: { title: { display: true, text: "Dosya boyutu bütçesi (KB)" } }, y: { title: { display: true, text: "PSNR (dB)" } } },
      plugins: { legend: { position: "bottom" }, tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtNum(ctx.parsed.y, 2)} dB` } } },
    },
  });
  let html = `<thead><tr><th>Bütçe</th><th>JPEG q</th><th>JPEG boyut</th><th>JPEG PSNR</th><th>JPEG SSIM</th><th>Modern boyut</th><th>Modern PSNR</th><th>Modern SSIM</th><th>Modern WPSNR</th><th>Uniform PSNR</th><th>Uniform SSIM</th></tr></thead><tbody>`;
  ext.budgets_kb.forEach((b, i) => {
    html += `<tr><td><b>${b} KB</b></td>
      <td>${ext.jpeg_quality[i] == null ? "-" : ext.jpeg_quality[i]}</td>
      <td>${ext.jpeg_bytes[i] == null ? "-" : fmtKb(ext.jpeg_bytes[i])}</td>
      <td>${ext.jpeg_psnr[i] == null ? "-" : fmtNum(ext.jpeg_psnr[i], 2)}</td>
      <td>${ext.jpeg_ssim[i] == null ? "-" : fmtNum(ext.jpeg_ssim[i], 4)}</td>
      <td>${fmtKb(ext.modern_bytes[i])}</td>
      <td class="${ext.jpeg_psnr[i] != null && ext.modern_psnr[i] > ext.jpeg_psnr[i] ? "best" : ""}">${fmtNum(ext.modern_psnr[i], 2)}</td>
      <td>${fmtNum(ext.modern_ssim[i], 4)}</td>
      <td>${fmtNum(ext.modern_wpsnr[i], 2)}</td>
      <td>${fmtNum(ext.uniform_psnr[i], 2)}</td>
      <td>${fmtNum(ext.uniform_ssim[i], 4)}</td></tr>`;
  });
  html += `</tbody>`;
  $("#external-table").innerHTML = html;
  $("#external-note").textContent = "Pillow JPEG'in kalitesini 1 ile 95 arasında binary search ile değiştirerek dosyayı verilen bütçeye sığdırdık ve sonucu gerçek .yhnp dosyalarımızla karşılaştırdık. Düşük bütçelerde 4:2:0 kroma alt örnekleme ve optimize edilmiş standart tablolar sayesinde JPEG bizden daha iyi olabiliyor; bu dürüst bir referans. Bizim avantajımız içerik-duyarlı karo tahsisi ve her adımı açıklanabilir bir mekanizma olması. Bütçe yükseldikçe Modern yöntem JPEG'e yaklaşıyor ve bazı noktalarda öne geçiyor.";
}
function renderHuffman(h) {
  const card = $("#huffman-card");
  card.innerHTML = `
    <div class="huff-big"><div class="num">${fmtBytes(h.huffman_payload_bytes)}</div><div class="lbl">Huffman payload (64 KB bütçe, Modern seçim)</div></div>
    <div class="huff-big"><div class="num" style="color:#9a4a05">${fmtBytes(h.fixed_bytes)}</div><div class="lbl">8-bit sabit kodla aynı sembol akışı</div></div>
    <div class="huff-big"><div class="num">%${fmtNum(h.huffman_saving_pct, 1)}</div><div class="lbl">Huffman kazancı (bit düzeyinde, byte hizalamasız)</div></div>
    <div class="huff-big"><div class="num" style="color:#553199">${fmtInt(h.n_symbols)}</div><div class="lbl">sembol + ${fmtInt(h.amp_bits)} ek bit (DC/AC genlik)</div></div>`;
}

/* =====================================================================
   BAŞLATMA
   ===================================================================== */
async function init() {
  setupTabs();
  setupImageEvents();
  setupVideoEvents();
  try {
    state.meta = await fetchJSON("/api/meta");
  } catch (err) {
    console.error(err);
    $("#solve-status").textContent = "Sunucuya bağlanılamadı: " + err.message;
    return;
  }
  buildSampleButtons();
  buildPresetButtons();
  const sample = currentSampleMeta();
  syncBudgetControls(sample, state.meta.default_budget_kb);
  // Orijinali önceden yükle (RD tablosu ilk kez inşa edilecekse ~1 sn)
  try {
    state.origImg = await loadImage(sample.image_url);
    renderOriginal();
  } catch (e) { console.warn(e); }
  await solveImage();
  // Video ve deney sekmeleri kendi sekmeleri ilk açıldığında yüklenir.
}
init();
