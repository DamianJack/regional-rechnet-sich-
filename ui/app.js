/* WoodMiles desktop UI logic. Talks to Python through window.pywebview.api (see woodmiles_desktop.py). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const OTHER = "__other";
const STEPS = ["Wood", "Route", "Prices", "Sawmill", "Result"];
const RADII = [25, 50, 75, 100, 150, 200];
const THRESHOLDS = [25, 50, 75, 100, 150, 200, 300];
const REGIONAL_TOWNS = ["Ochsenfurt, Germany", "Gemünden am Main, Germany", "Marktheidenfeld, Germany",
  "Kitzingen, Germany", "Karlstadt, Germany", "Bad Kissingen, Germany", "Lohr am Main, Germany"];

const S = { init: null, step: 0, maxStep: 0, search: null, millSel: null, result: null, maps: {}, priceTouched: false };

/* ---------------- helpers ---------------- */
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (x, d = 0) => Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const eur = (x, d = 0) => `${fmt(x, d)} €`;
const sign = (x, d = 2) => (x > 0 ? "+" : x < 0 ? "−" : "±") + fmt(Math.abs(x), d);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Desktop: pywebview's bridge. Web/Docker version: window.WM_API from web-mode.js.
function apiReady() {
  return new Promise((resolve) => {
    if (window.WM_API || (window.pywebview && window.pywebview.api)) return resolve();
    window.addEventListener("pywebviewready", () => resolve(), { once: true });
  });
}
async function api(name, ...args) {
  await apiReady();
  const bridge = window.WM_API || window.pywebview.api;
  const res = await bridge[name](...args);
  if (res && res.error) throw new Error(res.error);
  return res;
}

let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "show" + (err ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), err ? 5200 : 2800);
}

let loadTimer;
function loading(on, title = "Working…", msgs = []) {
  const el = $("#loading");
  clearInterval(loadTimer);
  if (!on) return el.classList.remove("show");
  $("#load-title").textContent = title;
  let i = 0;
  const p = $("#load-msg");
  p.textContent = msgs[0] || "";
  if (msgs.length > 1) {
    loadTimer = setInterval(() => {
      i = (i + 1) % msgs.length;
      p.style.opacity = 0;
      setTimeout(() => { p.textContent = msgs[i]; p.style.opacity = 1; }, 250);
    }, 2200);
  }
  el.classList.add("show");
}

function countUp(el, to, d = 0, suffix = "", ms = 1100) {
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / ms);
    const e = 1 - Math.pow(1 - k, 3);
    el.innerHTML = fmt(to * e, d) + suffix;
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function fillSelect(sel, items, value) {
  sel.innerHTML = items.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
  if (value !== undefined && items.some((o) => String(o.value) === String(value))) sel.value = value;
}

/* ---------------- maps ---------------- */
const ICONS = {
  ws: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M3 11l9-7 9 7v9H3z"/></svg>',
  tree: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2 4 14h5l-3 6h12l-3-6h5z"/></svg>',
};
function pin(kind) {
  return L.divIcon({ className: "", html: `<div class="mk ${kind}">${kind === "ws" ? ICONS.ws : ICONS.tree}</div>`, iconSize: [30, 30], iconAnchor: [15, 30], popupAnchor: [0, -28] });
}
const dot = (sel) => L.divIcon({ className: "", html: `<div class="mk-dot${sel ? " sel" : ""}"></div>`, iconSize: [14, 14], iconAnchor: [7, 7] });

function getMap(id) {
  if (S.maps[id]) { setTimeout(() => S.maps[id].map.invalidateSize(), 60); return S.maps[id]; }
  const map = L.map(id, { zoomControl: true, attributionControl: true });
  L.tileLayer("https://tile.openstreetmap.de/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · tiles openstreetmap.de',
  }).addTo(map);
  map.setView([49.79, 9.95], 9);
  const layer = L.layerGroup().addTo(map);
  S.maps[id] = { map, layer };
  setTimeout(() => map.invalidateSize(), 60);
  return S.maps[id];
}

function animateLine(line) {
  const el = line.getElement && line.getElement();
  if (!el || !el.getTotalLength) return;
  const len = el.getTotalLength();
  el.style.strokeDasharray = `${len}`;
  el.style.strokeDashoffset = `${len}`;
  el.getBoundingClientRect();
  el.classList.add("route-anim");
  requestAnimationFrame(() => (el.style.strokeDashoffset = "0"));
  el.addEventListener("transitionend", () => { el.style.strokeDasharray = ""; el.style.strokeDashoffset = ""; }, { once: true });
}

/* ---------------- navigation ---------------- */
function showPage(name) {
  $$(".nav button").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === `page-${name}`));
  $("#main").scrollTop = 0;
  if (name === "compare" && S.step === 3) getMap("map-mills");
  if (name === "compare" && S.step === 4 && $("#map-result")) getMap("map-result");
  if (name === "sawmills") getMap("map-explore");
  if (name === "home") renderHome();
}

/* ---------------- boot ---------------- */
async function boot() {
  const started = performance.now();
  const status = $("#sp-status");
  try {
    status.textContent = "Loading emission factors…";
    S.init = await api("get_init");
    status.textContent = "Ready";
  } catch (e) {
    status.textContent = "Could not start: " + e.message;
    return;
  }
  setupStatic();
  setupWizard();
  setupExplore();
  setupBadge();
  setupSettings();
  renderHome();
  const wait = Math.max(0, 3300 - (performance.now() - started));
  await sleep(wait);
  $("#splash").classList.add("hide");
  $("#app").classList.add("ready");
  setTimeout(() => $("#splash").remove(), 900);
}

function setupStatic() {
  $$(".nav button").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.page)));
  document.addEventListener("click", (e) => {
    const go = e.target.closest("[data-go]");
    if (go) showPage(go.dataset.go);
    const a = e.target.closest("a[href^='http']");
    if (a) { e.preventDefault(); api("open_url", a.href); }
  });
  $("#clear-history").addEventListener("click", async () => {
    await api("clear_history");
    S.init.history = [];
    renderHome();
  });
  renderSideFoot();
  renderDataPage();
}

function renderSideFoot() {
  const s = S.init.settings;
  $("#side-foot").innerHTML = s.key_set
    ? '<span class="dot ok"></span>Live truck routes<br><span style="opacity:.6">openrouteservice connected</span>'
    : '<span class="dot"></span>Estimated distances<br><span style="opacity:.6">Add an API key in Settings</span>';
}

/* ---------------- home ---------------- */
function renderHome() {
  const h = S.init.history || [];
  $("#history").innerHTML = h.length
    ? h.slice(0, 6).map((x) => `
      <div class="history-item">
        <div class="ic ${x.pays_off ? "yes" : "no"}">${x.pays_off ? "✓" : "≈"}</div>
        <div style="flex:1;min-width:0">
          <b>${esc(x.material)} · ${fmt(x.volume)} m³</b>
          <div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(x.from)} → ${esc(x.regional)}</div>
        </div>
        <div style="text-align:right"><b class="num">${fmt(x.co2_saved, 2)} t</b><div class="small muted">${esc(x.when)}</div></div>
      </div>`).join("")
    : '<div class="empty">No comparisons yet.<br><button class="btn btn-primary" data-go="compare" style="margin-top:12px">Start your first one</button></div>';
  const s = S.init.settings;
  const mode = S.init.modes.find((m) => m.id === s.transport_mode) || S.init.modes[0];
  $("#home-facts").innerHTML = `<table class="tbl"><tbody>
    <tr><td>Truck emission factor</td><td class="r"><b>${fmt(mode.g, 1)} g CO₂e / tkm</b></td></tr>
    <tr><td>CO₂ price today (BEHG)</td><td class="r"><b>${eur(s.market_price)} / t</b></td></tr>
    <tr><td>Climate cost (UBA)</td><td class="r"><b>${eur(s.climate_price)} / t</b></td></tr>
    <tr><td>Sawmill search radius</td><td class="r"><b>${fmt(s.radius_km)} km</b></td></tr>
  </tbody></table>`;
}

/* ---------------- wizard ---------------- */
function renderBar() {
  $("#wz-bar").innerHTML = STEPS.map((t, i) => {
    const cls = i === S.step ? "current" : i <= S.maxStep ? "done" : "";
    return (i ? '<div class="sb-sep"></div>' : "") +
      `<div class="sb-step ${cls}" data-i="${i}"><div class="n">${i < S.step || (i <= S.maxStep && i !== S.step) ? "✓" : i + 1}</div><div class="t">${t}</div></div>`;
  }).join("");
  $$("#wz-bar .sb-step.done").forEach((el) => el.addEventListener("click", () => goStep(+el.dataset.i)));
}

function goStep(i) {
  const back = i < S.step;
  S.step = i;
  S.maxStep = Math.max(S.maxStep, i);
  $$(".wz-panel").forEach((p) => {
    const on = +p.dataset.step === i;
    p.classList.toggle("active", on);
    p.classList.toggle("back", on && back);
  });
  renderBar();
  $("#main").scrollTop = 0;
  if (i === 1) updateRouteVisual();
  if (i === 2) updatePrices();
  if (i === 3) { getMap("map-mills"); drawMills(); }
  if (i === 4 && $("#map-result")) getMap("map-result");
}

function wsValue(selId, otherId) {
  const v = $(selId).value;
  return v === OTHER ? $(otherId).value.trim() : v;
}

function formData() {
  return {
    material_id: $("#f-material").value,
    volume: +$("#f-volume").value,
    workshop: wsValue("#f-workshop", "#f-workshop-other"),
    supplier: wsValue("#f-supplier", "#f-supplier-other"),
    current_price: +$("#f-cur").value,
    regional_price: +$("#f-reg").value,
    transport_mode: $("#f-mode").value,
    radius_km: +$("#f-radius").value,
  };
}

function setupWizard() {
  const I = S.init, st = I.settings;
  fillSelect($("#f-material"), I.materials.map((m) => ({ value: m.id, label: `${m.label}` })), "spruce_fir");
  fillSelect($("#f-volume"), I.volumes.map((v) => ({ value: v, label: `${fmt(v)} m³ per year` })), 60);
  const ws = [...I.workshops, { value: OTHER, label: "Other address…" }];
  fillSelect($("#f-workshop"), ws, I.workshops[0].value);
  fillSelect($("#f-supplier"), [...I.suppliers.map((s) => ({ value: s.value, label: s.label })), { value: OTHER, label: "Other location…" }], "Växjö, Sweden");
  fillSelect($("#f-mode"), I.modes.map((m) => ({ value: m.id, label: `${m.label}` })), st.transport_mode);
  fillSelect($("#f-radius"), RADII.map((r) => ({ value: r, label: `${r} km around the workshop` })), st.radius_km);

  $("#f-material").addEventListener("change", () => { S.priceTouched = false; updateMaterial(); setDefaultPrices(); });
  $("#f-volume").addEventListener("change", updateMaterial);
  $("#f-workshop").addEventListener("change", () => { $("#f-workshop-other-wrap").classList.toggle("hidden", $("#f-workshop").value !== OTHER); updateRouteVisual(); });
  $("#f-supplier").addEventListener("change", () => { $("#f-supplier-other-wrap").classList.toggle("hidden", $("#f-supplier").value !== OTHER); updateRouteVisual(); });
  $("#f-workshop-other").addEventListener("input", updateRouteVisual);
  $("#f-supplier-other").addEventListener("input", updateRouteVisual);
  $("#f-mode").addEventListener("change", updateRouteVisual);

  ["cur", "reg"].forEach((k) => $(`#f-${k}`).addEventListener("input", () => { S.priceTouched = true; updatePrices(); }));
  $$("[data-step-price]").forEach((b) => b.addEventListener("click", () => {
    const r = $(`#f-${b.dataset.stepPrice}`);
    r.value = Math.min(+r.max, Math.max(+r.min, +r.value + +b.dataset.d));
    S.priceTouched = true;
    updatePrices();
  }));

  $$("[data-next]").forEach((b) => b.addEventListener("click", () => {
    if (S.step === 1) {
      const d = formData();
      if (!d.workshop) return toast("Please enter the workshop address.", true);
      if (!d.supplier) return toast("Please enter the supplier location.", true);
    }
    goStep(S.step + 1);
  }));
  $$("[data-back]").forEach((b) => b.addEventListener("click", () => goStep(S.step - 1)));
  $("#btn-search").addEventListener("click", runSearch);
  $("#btn-compare").addEventListener("click", runCompare);
  $("#f-mill").addEventListener("change", () => {
    const v = $("#f-mill").value;
    $("#f-mill-other-wrap").classList.toggle("hidden", v !== OTHER);
    if (v !== OTHER) selectMill(+v);
  });
  setupHeatControls();

  updateMaterial();
  setDefaultPrices();
  renderBar();
}

function material() { return S.init.materials.find((m) => m.id === $("#f-material").value); }

function updateMaterial() {
  const m = material(), v = +$("#f-volume").value;
  $("#mat-name").textContent = `${m.label} · ${fmt(m.density, 2)} t/m³`;
  $("#mat-note").textContent = m.note;
  $("#mat-swatch").style.filter = `brightness(${1.25 - m.density * 0.55}) saturate(${0.8 + m.density * 0.4})`;
  $("#tonnes-line").innerHTML = `<span>${fmt(v)} m³</span> × <span>${fmt(m.density, 2)} t/m³</span> = <b>${fmt(v * m.density, 1)} tonnes</b> <span class="muted">of wood on the road every year</span>`;
}

function setDefaultPrices() {
  if (S.priceTouched) return;
  const p = material().price;
  $("#f-cur").value = p;
  $("#f-reg").value = p + 15;
  updatePrices();
}

function updatePrices() {
  ["cur", "reg"].forEach((k) => {
    const r = $(`#f-${k}`);
    r.style.setProperty("--p", `${((r.value - r.min) / (r.max - r.min)) * 100}%`);
    $(`#v-${k}`).innerHTML = `${fmt(r.value)} € <small>/ m³</small>`;
  });
  const diff = $("#f-reg").value - $("#f-cur").value;
  const el = $("#premium");
  el.textContent = `${sign(diff, 0)} € / m³`;
  el.style.color = diff > 0 ? "var(--wood-600)" : "var(--forest-600)";
}

function updateRouteVisual() {
  const d = formData();
  $("#rv-from").textContent = (d.supplier || "Supplier").split(",")[0];
  $("#rv-to").textContent = (d.workshop || "Workshop").split(",").slice(-1)[0].replace(/\d{5}\s*/, "").trim() || "Workshop";
  const s = S.init.suppliers.find((x) => x.value === $("#f-supplier").value);
  $("#supplier-hint").textContent = s ? s.hint : "";
  const m = S.init.modes.find((x) => x.id === $("#f-mode").value);
  $("#mode-g").textContent = `${fmt(m.g, 1)} g CO₂e per tonne-km`;
}

/* ---------------- score colours + heat map layer ---------------- */
const HEAT_STOPS = [[0, [43, 89, 255]], [0.25, [0, 200, 255]], [0.5, [34, 197, 94]], [0.75, [255, 212, 0]], [1, [255, 43, 43]]];
function heatRGB(v) {
  v = Math.max(0, Math.min(1, v));
  for (let k = 1; k < HEAT_STOPS.length; k++) {
    const [p1, c1] = HEAT_STOPS[k], [p0, c0] = HEAT_STOPS[k - 1];
    if (v <= p1) { const t = (v - p0) / (p1 - p0); return c0.map((x, j) => Math.round(x + (c1[j] - x) * t)); }
  }
  return HEAT_STOPS[HEAT_STOPS.length - 1][1];
}
const heatCSS = (v, a = 1) => `rgba(${heatRGB(v).join(",")},${a})`;

// Each sawmill is drawn as a soft blob in the colour of ITS OWN value (red core fading to a blue halo
// for the best ones), so a cluster of weak sawmills never adds up to red like a density heat map would.
const ScoreHeat = L.Layer.extend({
  initialize(points, opts) { this._pts = points; L.setOptions(this, opts); },
  onAdd(map) {
    this._map = map;
    this._c = L.DomUtil.create("canvas", "wm-heat leaflet-zoom-hide");
    map.getPanes().overlayPane.appendChild(this._c);
    map.on("moveend zoomend resize viewreset", this._draw, this);
    this._draw();
  },
  onRemove(map) { L.DomUtil.remove(this._c); map.off("moveend zoomend resize viewreset", this._draw, this); },
  update(points, opts) { if (points) this._pts = points; if (opts) L.setOptions(this, opts); if (this._map) this._draw(); },
  _draw() {
    const map = this._map, size = map.getSize(), c = this._c, dpr = window.devicePixelRatio || 1;
    L.DomUtil.setPosition(c, map.containerPointToLayerPoint([0, 0]));
    c.width = size.x * dpr; c.height = size.y * dpr; c.style.width = size.x + "px"; c.style.height = size.y + "px";
    const ctx = c.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.globalAlpha = this.options.opacity;
    const kmPx = (lat, lon) => {
      const a = map.latLngToContainerPoint([lat, lon]);
      const b = map.latLngToContainerPoint([lat, lon + this.options.radiusKm / (111.32 * Math.cos(lat * Math.PI / 180))]);
      return Math.max(18, Math.abs(b.x - a.x));
    };
    [...this._pts].sort((p, q) => p.v - q.v).forEach((p) => {
      const pt = map.latLngToContainerPoint([p.lat, p.lon]), r = kmPx(p.lat, p.lon);
      const g = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, r);
      g.addColorStop(0, heatCSS(p.v, .95));
      g.addColorStop(.3, heatCSS(p.v * .72, .75));
      g.addColorStop(.6, heatCSS(p.v * .42, .45));
      g.addColorStop(1, heatCSS(0, 0));
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2); ctx.fill();
    });
  },
});

const metricRaw = (m, metric) => (metric === "score" ? m.score : m.parts[metric]);
// Colours are relative to this search: the best sawmill is red, the weakest blue (like a heat map).
function scaler(list, metric) {
  const vals = list.map((m) => metricRaw(m, metric));
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const f = (m) => (hi - lo < 1e-9 ? 1 : (metricRaw(m, metric) - lo) / (hi - lo));
  f.lo = lo; f.hi = hi;
  return f;
}
const scoreDot = (v, sel) => L.divIcon({ className: "", html: `<div class="mk-score" style="background:${heatCSS(v)}${sel ? ";transform:scale(1.6)" : ""}"></div>`, iconSize: [12, 12], iconAnchor: [6, 6] });
const HEAT = { metric: "score", radiusKm: 10, opacity: .85, min: 0, points: true, layer: null };

/* ---------------- step 4: sawmills with scores and heat map ---------------- */
async function runSearch() {
  const d = formData();
  loading(true, "Finding regional sawmills", [
    "Locating your workshop and supplier…", "Asking OpenStreetMap for sawmills nearby…",
    "Routing trucks with openrouteservice…", "Scoring every sawmill…",
  ]);
  try {
    S.search = await api("find_sawmills", d);
    S.millSel = S.search.sawmills.length ? S.search.sawmills[0].i : null;   // best score first
    $("#f-mill-other-wrap").classList.toggle("hidden", S.search.sawmills.length > 0);
    $("#search-warnings").innerHTML = S.search.warnings.map((w) => `<div class="warn">⚠️ ${esc(w)}</div>`).join("");
    fillMillSelect();
    S.maxStep = 3;
    goStep(3);
  } catch (e) {
    toast(e.message, true);
  } finally {
    loading(false);
  }
}

function sortedMills() {
  const list = [...S.search.sawmills];
  if ($("#f-mill-sort").value === "km") list.sort((a, b) => a.road_km - b.road_km);
  return list;
}

function fillMillSelect() {
  const opts = sortedMills().map((m) => ({ value: m.i, label: `${m.name}${m.city ? " · " + m.city : ""} — ${fmt(m.road_km)} km · score ${fmt(m.score)}` }));
  opts.push({ value: OTHER, label: "Enter my own regional supplier…" });
  fillSelect($("#f-mill"), opts, S.millSel ?? OTHER);
  if (S.millSel == null) $("#f-mill").value = OTHER;
}

function selectMill(i) {
  S.millSel = i;
  $("#f-mill").value = i;
  $("#f-mill-other-wrap").classList.add("hidden");
  drawMills(true);
}

function drawMills(keepView = false) {
  if (!S.search) return;
  const all = sortedMills();
  const shown = all.filter((m) => m.score >= HEAT.min);
  const val = scaler(all, HEAT.metric), sval = scaler(all, "score");
  $("#heat-lo").textContent = fmt(val.lo);
  $("#heat-hi").textContent = fmt(val.hi);
  const hidden = all.length - shown.length;
  $("#mill-count").textContent = `${all.length} sawmills${hidden ? ` · ${hidden} below score ${HEAT.min} hidden` : ""}`;
  const list = $("#mill-list");
  list.innerHTML = shown.map((m, k) => `
    <div class="mill ${m.i === S.millSel ? "sel" : ""}" data-i="${m.i}" style="animation-delay:${Math.min(k, 12) * 30}ms">
      <div class="score-pill" style="background:${heatCSS(sval(m))}">${fmt(m.score)}</div>
      <div class="info"><b title="${esc(m.name)}">${esc(m.name)}</b><span>#${m.rank} · ${esc(m.city || m.source)}${m.pays_off ? "" : " · costs more than it saves"}</span></div>
      <div class="km num">${fmt(m.road_km)} km<small>${sign(m.net_eur_per_m3)} €/m³</small></div>
    </div>`).join("") || '<div class="empty">No sawmills to show. Lower the minimum score, or choose "Enter my own regional supplier".</div>';
  $$(".mill", list).forEach((el) => el.addEventListener("click", () => selectMill(+el.dataset.i)));
  const sel = $(".mill.sel", list);
  if (sel && keepView) sel.scrollIntoView({ block: "nearest", behavior: "smooth" });

  const { map, layer } = getMap("map-mills");
  layer.clearLayers();
  const w = S.search.workshop;
  const heatPts = shown.map((m) => ({ lat: m.lat, lon: m.lon, v: val(m) }));
  if (!HEAT.layer) HEAT.layer = new ScoreHeat(heatPts, { radiusKm: HEAT.radiusKm, opacity: HEAT.opacity }).addTo(map);
  else HEAT.layer.update(heatPts, { radiusKm: HEAT.radiusKm, opacity: HEAT.opacity });
  L.marker([w.lat, w.lon], { icon: pin("ws"), zIndexOffset: 1000 }).bindPopup(`<b>Your workshop</b><br>${esc(w.label)}`).addTo(layer);
  const pts = [[w.lat, w.lon]];
  shown.forEach((m) => {
    const isSel = m.i === S.millSel;
    if (!isSel && !HEAT.points) return;
    const mk = L.marker([m.lat, m.lon], { icon: isSel ? pin("reg") : scoreDot(val(m)), zIndexOffset: isSel ? 900 : 0 })
      .bindPopup(`<b>${esc(m.name)}</b><br>${esc(m.city)}<br>Score <b>${fmt(m.score)}</b> (#${m.rank}) · ${fmt(m.road_km)} km<br>Distance ${fmt(m.parts.distance)} · Cost ${fmt(m.parts.cost)} · Contact ${fmt(m.parts.contact)}`)
      .addTo(layer);
    mk.on("click", () => selectMill(m.i));
    pts.push([m.lat, m.lon]);
  });
  const m = S.search.sawmills.find((x) => x.i === S.millSel);
  if (m) L.polyline([[w.lat, w.lon], [m.lat, m.lon]], { color: "#12331f", weight: 2.5, dashArray: "6 8" }).addTo(layer);
  if (!keepView) map.fitBounds(pts.length > 1 ? pts : [[w.lat - .5, w.lon - .5], [w.lat + .5, w.lon + .5]], { padding: [30, 30], maxZoom: 11 });
}

function setupHeatControls() {
  const upd = () => {
    HEAT.metric = $("#h-metric").value;
    HEAT.radiusKm = +$("#h-radius").value;
    HEAT.opacity = +$("#h-opacity").value / 100;
    HEAT.min = +$("#h-min").value;
    HEAT.points = $("#h-points").checked;
    $("#h-radius-v").textContent = `${HEAT.radiusKm} km`;
    $("#h-opacity-v").textContent = `${Math.round(HEAT.opacity * 100)} %`;
    $("#h-min-v").textContent = HEAT.min;
    ["h-radius", "h-opacity", "h-min"].forEach((id) => { const r = $("#" + id); r.style.setProperty("--p", `${((r.value - r.min) / (r.max - r.min)) * 100}%`); });
    drawMills(true);
  };
  ["h-metric", "h-radius", "h-opacity", "h-min", "h-points"].forEach((id) => $("#" + id).addEventListener("input", upd));
  $("#f-mill-sort").addEventListener("change", () => { fillMillSelect(); drawMills(true); });
  $("#score-help-btn").addEventListener("click", () => $("#score-help").classList.toggle("hidden"));
  upd();
}

/* ---------------- result: score card ---------------- */
function renderScore(r) {
  const sc = r.score, box = $("#score-card");
  if (!sc) { box.innerHTML = ""; return; }
  const C = 2 * Math.PI * 54, v = sc.score / 100, isBest = sc.rank === 1, ringV = scaler(sc.points, "score")(sc);
  const parts = [["distance", "Distance & CO₂", `${fmt(r.regional.km)} km by truck`], ["cost", "Cost incl. climate", `${sign(sc.net)} €/m³ net`], ["contact", "Contact", sc.parts.contact ? "website / own list" : "no website known"]];
  box.innerHTML = `
    <div class="score-card">
      <div class="card">
        <h3>WoodMiles score</h3>
        <p class="sub">How ${esc(r.regional.name)} compares with every sawmill found around your workshop.</p>
        <div class="score-top">
          <svg class="score-ring" viewBox="0 0 132 132"><circle cx="66" cy="66" r="54" fill="none" stroke="#eef1ef" stroke-width="14"/>
            <circle class="fg" id="score-fg" cx="66" cy="66" r="54" fill="none" stroke="${heatCSS(ringV)}" stroke-width="14" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C}" transform="rotate(-90 66 66)"/>
            <text x="66" y="66" text-anchor="middle" font-size="32" font-weight="700" fill="#12331f" id="score-num">0</text>
            <text x="66" y="88" text-anchor="middle" font-size="12" fill="#6b786f">of 100</text></svg>
          <div class="score-rank"><b>Rank ${sc.rank} of ${sc.total}</b>${isBest ? "The best-scoring sawmill in this search." : `Best match: ${esc(sc.best.name)} (${fmt(sc.best.score)})`}</div>
        </div>
        ${parts.map(([k, label, sub]) => `<div class="part-row"><div>${label} · ${Math.round(sc.weights[k] * 100)} %<small>${sub}</small></div><div class="track"><div class="fill" data-w="${sc.parts[k]}" style="background:linear-gradient(90deg,var(--forest-400),var(--forest-600))"></div></div><b>${fmt(sc.parts[k])}</b></div>`).join("")}
        <div class="best-note ${isBest ? "top" : ""}">${isBest ? "★ You picked the top-ranked sawmill." : `Want the best match? <button class="link-btn" id="try-best">Compare ${esc(sc.best.name)} →</button>`}</div>
      </div>
      <div class="card" style="padding:14px">
        <div class="map score" id="map-score"></div>
        <div class="heat-legend"><span>Lowest ${fmt(Math.min(...sc.points.map((p) => p.score)))}</span><i class="grad"></i><span>Highest ${fmt(sc.best.score)}</span><span class="spacer"></span><span>Your pick is the green pin</span></div>
      </div>
    </div>`;
  const num = $("#score-num");
  const t0 = performance.now();
  const tick = (t) => { const k = Math.min(1, (t - t0) / 1200); num.textContent = fmt(sc.score * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  setTimeout(() => {
    $("#score-fg").style.strokeDashoffset = C * (1 - v);
    $$(".part-row .fill", box).forEach((f) => (f.style.width = `${f.dataset.w}%`));
  }, 150);
  const tb = $("#try-best");
  if (tb) tb.onclick = () => { S.millSel = sc.best.i; $("#f-mill").value = sc.best.i; runCompare(); };

  if (S.maps["map-score"]) { S.maps["map-score"].map.remove(); delete S.maps["map-score"]; }
  const { map, layer } = getMap("map-score");
  const sv = scaler(sc.points, "score");
  new ScoreHeat(sc.points.map((p) => ({ lat: p.lat, lon: p.lon, v: sv(p) })), { radiusKm: 10, opacity: .85 }).addTo(map);
  const w = r.workshop;
  L.marker([w.lat, w.lon], { icon: pin("ws"), zIndexOffset: 1000 }).bindPopup("Your workshop").addTo(layer);
  sc.points.forEach((p) => {
    L.marker([p.lat, p.lon], { icon: p.chosen ? pin("reg") : scoreDot(sv(p)), zIndexOffset: p.chosen ? 900 : 0 })
      .bindPopup(`<b>${esc(p.name)}</b><br>Score ${fmt(p.score)}`).addTo(layer);
  });
  map.fitBounds([[w.lat, w.lon], ...sc.points.map((p) => [p.lat, p.lon])], { padding: [20, 20], maxZoom: 11 });
}

async function runCompare() {
  const d = formData();
  const custom = $("#f-mill").value === OTHER ? $("#f-mill-other").value.trim() : "";
  if ($("#f-mill").value === OTHER && !custom) return toast("Enter the location of your regional supplier.", true);
  loading(true, "Calculating your result", ["Routing both trucks…", "Applying UBA emission factors…", "Pricing the CO₂ in euros…"]);
  try {
    const [res] = await Promise.all([api("compare", d, custom ? 0 : S.millSel, custom), sleep(900)]);
    S.result = res;
    S.init.history = [{ material: res.material, volume: res.volume, from: res.current.location, regional: res.regional.name, co2_saved: res.co2_saved, pays_off: res.pays_off, when: "just now" }, ...(S.init.history || [])];
    S.maxStep = 4;
    goStep(4);
    renderResult(res);
  } catch (e) {
    toast(e.message, true);
  } finally {
    loading(false);
  }
}

/* ---------------- result ---------------- */
function renderResult(r) {
  const yes = r.pays_off;
  const leaves = yes ? Array.from({ length: 22 }, (_, i) =>
    `<i style="left:${4 + Math.random() * 92}%;top:${-10 + Math.random() * 20}px;background:${["#bfe0c8", "#e3b980", "#7cc293", "#fff"][i % 4]};animation-delay:${Math.random() * .9}s"></i>`).join("") : "";
  const diff = r.price_difference;
  $("#result").innerHTML = `
    <div class="verdict ${yes ? "" : "no"}">
      <div class="confetti">${leaves}</div>
      <div class="big-ic">${yes
        ? '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 12 10 18 20 6"/></svg>'
        : '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round"><path d="M5 9h14M5 15h14"/></svg>'}</div>
      <div style="flex:1">
        <h3>${yes ? "Yes — regional pays off." : "Not on CO₂ alone."}</h3>
        <p>${yes
          ? `${esc(r.regional.name)} may cost up to <b>${fmt(r.break_even_climate, 2)} €/m³</b> more once the climate cost is counted. It costs <b>${sign(diff)} €/m³</b>, so switching is the better deal.`
          : `The CO₂ saving covers <b>${fmt(r.break_even_climate, 2)} €/m³</b>, but the regional wood costs <b>${sign(diff)} €/m³</b> more. Weigh local jobs, reliable logistics and shorter lead times too.`}</p>
      </div>
      <div style="text-align:right"><div style="opacity:.8;font-size:12.5px">${esc(r.material)}</div><b style="font-size:20px">${fmt(r.volume)} m³ / year</b></div>
    </div>

    <div class="grid g4">
      ${kpi("route", "Km saved per delivery", "k1", `${fmt(r.regional.km)} km instead of ${fmt(r.current.km)} km`)}
      ${kpi("leaf", "CO₂ saved per year", "k2", `−${fmt(r.co2_saved_pct)} % transport emissions`)}
      ${kpi("euro", `CO₂ cost saved · today`, "k3", `at ${eur(r.p_market)} per tonne (BEHG)`)}
      ${kpi("globe", `Climate cost saved · UBA`, "k4", `at ${eur(r.p_climate)} per tonne`)}
    </div>

    <div id="score-card"></div>

    <div class="grid" style="grid-template-columns: 1.15fr 1fr; margin-top:18px">
      <div class="card">
        <h3>How much more may regional wood cost?</h3>
        <p class="sub">The break-even premium is the CO₂ saving in euros, spread over every m³.</p>
        <div class="be-wrap">
          ${beRow("Actual price difference", "what the regional quote costs extra", diff, "var(--wood-500)", "be1")}
          ${beRow("Break-even · climate cost", `CO₂ at ${eur(r.p_climate)}/t (UBA)`, r.break_even_climate, "var(--forest-500)", "be2")}
          ${beRow("Break-even · today's price", `CO₂ at ${eur(r.p_market)}/t (BEHG)`, r.break_even_market, "var(--forest-200)", "be3")}
        </div>
      </div>
      <div class="card co2-bars">
        <h3>Transport CO₂ per year</h3>
        <p class="sub">${fmt(r.tonnes, 1)} t of wood × road km × ${fmt(r.g_per_tkm, 1)} g/tkm</p>
        <div class="bar-row"><span><b>Current</b></span><div class="track"><div class="fill" id="bar-cur" style="background:linear-gradient(90deg,#e07b62,var(--red-500))"></div></div><b class="num" style="text-align:right">${fmt(r.current.co2, 2)} t</b></div>
        <div class="bar-row"><span><b>Regional</b></span><div class="track"><div class="fill" id="bar-reg" style="background:linear-gradient(90deg,var(--forest-400),var(--forest-600))"></div></div><b class="num" style="text-align:right">${fmt(r.regional.co2, 2)} t</b></div>
        <p class="small muted" style="margin:12px 0 0">Switching saves <b>${fmt(r.co2_saved, 2)} t CO₂</b> a year (−${fmt(r.co2_saved_pct)} %). Road distances: ${esc(r.regional.method)}.</p>
      </div>
    </div>

    <div class="grid" style="grid-template-columns: 1fr 1.25fr; margin-top:18px">
      <div class="card" style="padding:0;overflow:hidden">
        <table class="tbl">
          <thead><tr><th></th><th class="r">Current</th><th class="r">Regional</th></tr></thead>
          <tbody>
            <tr><td>Supplier</td><td class="r"><b>${esc(r.current.location.split(",")[0])}</b></td><td class="r"><b>${esc(r.regional.name)}</b></td></tr>
            <tr><td>Road km (one way)</td><td class="r num">${fmt(r.current.km, 1)}</td><td class="r num">${fmt(r.regional.km, 1)}</td></tr>
            <tr><td>Tonne-km / year</td><td class="r num">${fmt(r.current.tonne_km)}</td><td class="r num">${fmt(r.regional.tonne_km)}</td></tr>
            <tr><td>CO₂ t / year</td><td class="r num">${fmt(r.current.co2, 3)}</td><td class="r num">${fmt(r.regional.co2, 3)}</td></tr>
            <tr><td>CO₂ cost today</td><td class="r num">${eur(r.current.co2_market, 2)}</td><td class="r num">${eur(r.regional.co2_market, 2)}</td></tr>
            <tr><td>Climate cost (UBA)</td><td class="r num">${eur(r.current.co2_climate, 2)}</td><td class="r num">${eur(r.regional.co2_climate, 2)}</td></tr>
            <tr><td>Price €/m³</td><td class="r num">${eur(r.current.price)}</td><td class="r num">${eur(r.regional.price)}</td></tr>
            <tr><td>Wood cost / year</td><td class="r num">${eur(r.current.material_cost)}</td><td class="r num">${eur(r.regional.material_cost)}</td></tr>
            <tr><td><b>Total incl. climate cost</b></td><td class="r num"><b>${eur(r.current.total)}</b></td><td class="r num"><b>${eur(r.regional.total)}</b></td></tr>
          </tbody>
        </table>
        <div class="small muted" style="padding:10px 14px">Routes: ${esc(r.current.method)}</div>
      </div>
      <div class="card" style="padding:14px">
        <div class="map short" id="map-result"></div>
        <div class="legend"><span><i style="background:var(--red-500)"></i>Current supplier · ${fmt(r.current.km)} km</span><span><i style="background:var(--forest-500)"></i>Regional · ${fmt(r.regional.km)} km</span><span><i style="background:var(--ink-900)"></i>Workshop</span></div>
      </div>
    </div>

    <div class="row" style="margin-top:20px;flex-wrap:wrap">
      <button class="btn btn-ghost" id="r-prices">← Change prices</button>
      <button class="btn btn-ghost" id="r-mill">Try another sawmill</button>
      <span class="spacer"></span>
      <button class="btn btn-ghost" id="r-csv">Save table (CSV)</button>
      <button class="btn btn-ghost" id="r-txt">Save summary (TXT)</button>
      <button class="btn btn-primary" id="r-new">New comparison</button>
    </div>`;

  countUp($("#k1"), r.km_saved, 0, '<small>km</small>');
  countUp($("#k2"), r.co2_saved, 2, '<small>t</small>');
  countUp($("#k3"), r.saved_market, 0, '<small>€</small>');
  countUp($("#k4"), r.saved_climate, 0, '<small>€</small>');

  const maxBE = Math.max(Math.abs(diff), r.break_even_climate, r.break_even_market, 1) * 1.12;
  const maxCO2 = Math.max(r.current.co2, r.regional.co2, 0.001);
  requestAnimationFrame(() => setTimeout(() => {
    $("#be1").style.width = `${(Math.max(diff, 0) / maxBE) * 100}%`;
    $("#be2").style.width = `${(r.break_even_climate / maxBE) * 100}%`;
    $("#be3").style.width = `${(r.break_even_market / maxBE) * 100}%`;
    $("#bar-cur").style.width = `${(r.current.co2 / maxCO2) * 100}%`;
    $("#bar-reg").style.width = `${Math.max(1.5, (r.regional.co2 / maxCO2) * 100)}%`;
  }, 120));

  $("#r-prices").onclick = () => goStep(2);
  $("#r-mill").onclick = () => goStep(3);
  $("#r-new").onclick = () => { S.maxStep = 0; S.search = null; goStep(0); };
  $("#r-csv").onclick = () => saveFile(r.csv, "woodmiles_comparison.csv");
  $("#r-txt").onclick = () => saveFile(r.summary, "woodmiles_summary.txt");

  // the result map was replaced with new HTML: rebuild it
  if (S.maps["map-result"]) { S.maps["map-result"].map.remove(); delete S.maps["map-result"]; }
  const { map, layer } = getMap("map-result");
  const w = r.workshop;
  const cur = L.polyline(r.current.path, { color: "#d0563c", weight: 4, opacity: .9 }).addTo(layer);
  const reg = L.polyline(r.regional.path, { color: "#2e7d4a", weight: 5 }).addTo(layer);
  L.marker([w.lat, w.lon], { icon: pin("ws"), zIndexOffset: 1000 }).bindPopup(`<b>Your workshop</b><br>${esc(w.label)}`).addTo(layer);
  L.marker([r.current.lat, r.current.lon], { icon: pin("cur") }).bindPopup(`<b>Current: ${esc(r.current.name)}</b><br>${fmt(r.current.km)} km`).addTo(layer);
  L.marker([r.regional.lat, r.regional.lon], { icon: pin("reg") }).bindPopup(`<b>Regional: ${esc(r.regional.name)}</b><br>${fmt(r.regional.km)} km`).addTo(layer);
  map.fitBounds(cur.getBounds().extend(reg.getBounds()), { padding: [30, 30] });
  setTimeout(() => { map.invalidateSize(); animateLine(cur); animateLine(reg); }, 250);
  renderScore(r);
}

function kpi(icon, label, id, foot) {
  const ic = {
    route: '<path d="M4 19h4a4 4 0 0 0 0-8H8a4 4 0 0 1 0-8h12"/>',
    leaf: '<path d="M11 20A7 7 0 0 1 4 13c0-6 8-10 16-10 0 8-4 16-10 16z"/><path d="M4 21c4-6 7-8 11-10"/>',
    euro: '<path d="M18 7a7 7 0 1 0 0 10"/><path d="M4 10h10M4 14h10"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  }[icon];
  return `<div class="card kpi"><div class="lbl"><span class="ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${ic}</svg></span>${label}</div><div class="val num" id="${id}">0</div><div class="foot">${foot}</div></div>`;
}
function beRow(name, sub, v, color, id) {
  return `<div class="be-row"><div class="name">${name}<small>${sub}</small></div><div class="be-track"><div class="be-fill" id="${id}" style="background:${color}"></div></div><div class="v num">${sign(v)} €</div></div>`;
}

async function saveFile(content, name) {
  try {
    const r = await api("save_file", content, name);
    if (r.saved) toast(`Saved to ${r.path}`);
  } catch (e) { toast(e.message, true); }
}

/* ---------------- sawmill explorer ---------------- */
let EX = [];
function setupExplore() {
  fillSelect($("#x-workshop"), S.init.workshops, S.init.workshops[0].value);
  fillSelect($("#x-radius"), RADII.map((r) => ({ value: r, label: `${r} km` })), S.init.settings.radius_km);
  $("#x-search").addEventListener("click", runExplore);
  $("#x-filter").addEventListener("input", () => drawExplore(false));
}
async function runExplore() {
  loading(true, "Searching OpenStreetMap", ["Finding the location…", "Collecting sawmills…", "Measuring truck distances to the nearest ones…"]);
  try {
    const r = await api("explore", $("#x-workshop").value, +$("#x-radius").value);
    EX = r.sawmills;
    S.exploreWs = r.workshop;
    if (r.warning) toast(r.warning, true);
    drawExplore(true);
  } catch (e) { toast(e.message, true); } finally { loading(false); }
}
function drawExplore(fit) {
  const q = $("#x-filter").value.trim().toLowerCase();
  const rows = EX.filter((m) => !q || m.name.toLowerCase().includes(q) || m.city.toLowerCase().includes(q));
  $("#x-count").textContent = EX.length ? `${rows.length} of ${EX.length} sawmills · road km for the ${Math.min(25, EX.length)} nearest` : "";
  $("#x-list").innerHTML = rows.map((m, i) => `
    <div class="mill" data-lat="${m.lat}" data-lon="${m.lon}" style="animation-delay:${Math.min(i, 14) * 30}ms">
      <div class="rank">${EX.indexOf(m) + 1}</div>
      <div class="info"><b title="${esc(m.name)}">${esc(m.name)}</b><span>${esc(m.city || m.source)}${m.website ? ` · <a href="${esc(m.website)}">website</a>` : ""}</span></div>
      <div class="km num">${m.road_km != null ? fmt(m.road_km) + " km" : `<span class="muted" style="font-weight:500">~${fmt(m.straight_km)} km</span>`}</div>
    </div>`).join("") || '<div class="empty">No sawmills match.</div>';
  const { map, layer } = getMap("map-explore");
  layer.clearLayers();
  if (!S.exploreWs) return;
  const w = S.exploreWs;
  L.circle([w.lat, w.lon], { radius: +$("#x-radius").value * 1000, color: "#2e7d4a", weight: 1, fillOpacity: .04 }).addTo(layer);
  L.marker([w.lat, w.lon], { icon: pin("ws"), zIndexOffset: 1000 }).bindPopup(esc(w.label)).addTo(layer);
  const markers = rows.map((m) => L.marker([m.lat, m.lon], { icon: dot(false) })
    .bindPopup(`<b>${esc(m.name)}</b><br>${esc(m.city)}<br>${m.road_km != null ? fmt(m.road_km) + " km by truck" : "~" + fmt(m.straight_km) + " km straight line"}`).addTo(layer));
  $$("#x-list .mill").forEach((el, i) => el.addEventListener("click", () => {
    $$("#x-list .mill").forEach((x) => x.classList.remove("sel"));
    el.classList.add("sel");
    map.flyTo([+el.dataset.lat, +el.dataset.lon], 12, { duration: .8 });
    markers[i].openPopup();
  }));
  if (fit) map.fitBounds(L.circle([w.lat, w.lon], { radius: +$("#x-radius").value * 1000 }).addTo(layer).getBounds(), { padding: [10, 10] });
}

/* ---------------- badge ---------------- */
let PURCHASES = [];
function supplierOptions(cur) {
  const vals = [...S.init.suppliers.map((s) => s.value), ...REGIONAL_TOWNS];
  if (cur && !vals.includes(cur)) vals.unshift(cur);
  return vals.map((v) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(v)}</option>`).join("") +
    `<option value="${OTHER}">Other location…</option>`;
}
function setupBadge() {
  fillSelect($("#b-workshop"), S.init.workshops, S.init.workshops[0].value);
  fillSelect($("#b-threshold"), THRESHOLDS.map((t) => ({ value: t, label: `${t} km` })), S.init.settings.threshold_km);
  $("#b-add").addEventListener("click", () => {
    PURCHASES.push({ material_id: "spruce_fir", volume: 20, supplier: REGIONAL_TOWNS[0], price: 480 });
    drawPurchases();
  });
  $("#b-run").addEventListener("click", runBadge);
  api("get_purchases").then((rows) => { PURCHASES = rows; drawPurchases(); }).catch((e) => toast(e.message, true));
}
function drawPurchases() {
  const mats = S.init.materials, vols = S.init.volumes;
  $("#b-rows").innerHTML = PURCHASES.map((p, i) => `
    <tr data-i="${i}">
      <td><select class="select" data-k="material_id">${mats.map((m) => `<option value="${m.id}" ${m.id === p.material_id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}</select></td>
      <td><select class="select" data-k="volume">${[...new Set([...vols, p.volume])].sort((a, b) => a - b).map((v) => `<option value="${v}" ${v === p.volume ? "selected" : ""}>${fmt(v)} m³</option>`).join("")}</select></td>
      <td>${p._other ? `<input class="input" data-k="supplier" value="${esc(p.supplier)}" placeholder="Town, country">` : `<select class="select" data-k="supplier">${supplierOptions(p.supplier)}</select>`}</td>
      <td><input class="input num" type="number" step="10" min="0" data-k="price" value="${p.price}"></td>
      <td><button class="icon-btn" data-del title="Remove"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg></button></td>
    </tr>`).join("");
  $$("#b-rows tr").forEach((tr) => {
    const i = +tr.dataset.i;
    $$("[data-k]", tr).forEach((el) => el.addEventListener("change", () => {
      const k = el.dataset.k;
      if (k === "supplier" && el.value === OTHER) { PURCHASES[i]._other = true; PURCHASES[i].supplier = ""; return drawPurchases(); }
      PURCHASES[i][k] = k === "volume" || k === "price" ? +el.value : el.value;
    }));
    $("[data-del]", tr).addEventListener("click", () => { PURCHASES.splice(i, 1); drawPurchases(); });
  });
}
async function runBadge() {
  const rows = PURCHASES.filter((p) => p.supplier).map(({ _other, ...p }) => p);
  if (!rows.length) return toast("Add at least one purchase.", true);
  loading(true, "Building your badge", ["Locating every supplier…", "Routing the trucks…", "Adding up the regional share…"]);
  try {
    const t = +$("#b-threshold").value;
    const r = await api("run_badge", rows, $("#b-workshop").value, t, $("#b-company").value.trim());
    const C = 2 * Math.PI * 60;
    $("#b-result").classList.remove("hidden");
    $("#b-result").innerHTML = `
      <div class="grid" style="grid-template-columns: 1fr 1.3fr">
        <div class="card">
          <h3>Your badge</h3><p class="sub">Ready for your website, email signature or quotes.</p>
          <div class="badge-preview">${r.svg}</div>
          <div class="row" style="margin-top:14px"><span class="spacer"></span><button class="btn btn-wood" id="b-save">Save badge (SVG)</button></div>
        </div>
        <div class="card">
          <div class="row" style="gap:22px;align-items:center">
            <svg class="donut" viewBox="0 0 150 150"><circle cx="75" cy="75" r="60" fill="none" stroke="#eef1ef" stroke-width="16"/>
              <circle id="donut-fill" cx="75" cy="75" r="60" fill="none" stroke="#2e7d4a" stroke-width="16" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C}" transform="rotate(-90 75 75)"/>
              <text x="75" y="82" text-anchor="middle" font-size="26" font-weight="700" fill="#12331f">${fmt(r.share)} %</text></svg>
            <div><h3>${fmt(r.share)} % from under ${t} km</h3><p class="sub" style="margin:0">Total transport CO₂ of all purchases: <b>${fmt(r.total_co2, 2)} t / year</b>${r.skipped.length ? `<br>Not found: ${esc(r.skipped.join(", "))}` : ""}</p></div>
          </div>
          <table class="tbl" style="margin-top:14px"><thead><tr><th>Wood</th><th>From</th><th class="r">Volume</th><th class="r">Road km</th><th class="r">CO₂ t/yr</th><th></th></tr></thead><tbody>
            ${r.rows.map((x) => `<tr><td>${esc(x.material.replace(" (sawn timber)", ""))}</td><td>${esc(x.supplier)}</td><td class="r num">${fmt(x.volume)} m³</td><td class="r num">${fmt(x.road_km)}</td><td class="r num">${fmt(x.co2, 3)}</td><td>${x.regional ? '<span class="pill">regional</span>' : '<span class="pill grey">far</span>'}</td></tr>`).join("")}
          </tbody></table>
        </div>
      </div>`;
    requestAnimationFrame(() => setTimeout(() => ($("#donut-fill").style.strokeDashoffset = C * (1 - r.share / 100)), 80));
    $("#b-save").onclick = () => saveFile(r.svg, "woodmiles_badge.svg");
    $("#b-result").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { toast(e.message, true); } finally { loading(false); }
}

/* ---------------- data page ---------------- */
function renderDataPage() {
  const I = S.init;
  $("#d-modes").innerHTML = `<thead><tr><th>Mode</th><th class="r">g CO₂e / tkm</th><th>UBA ID</th></tr></thead><tbody>` +
    I.modes.map((m) => `<tr><td>${esc(m.label)}</td><td class="r num"><b>${fmt(m.g, 1)}</b></td><td class="small muted">${esc(m.uba_id)}</td></tr>`).join("") + "</tbody>";
  $("#d-materials").innerHTML = `<thead><tr><th>Wood</th><th class="r">t / m³</th></tr></thead><tbody>` +
    I.materials.map((m) => `<tr><td>${esc(m.label)}</td><td class="r num"><b>${fmt(m.density, 2)}</b></td></tr>`).join("") + "</tbody>";
  $("#d-prices").innerHTML = `<thead><tr><th>Price</th><th class="r">€ / t</th></tr></thead><tbody>` +
    I.co2_prices.map((p) => `<tr><td>${esc(p.label)}<div class="small muted">${esc(p.source)}</div></td><td class="r num"><b>${fmt(p.eur)}</b></td></tr>`).join("") + "</tbody>";
  $("#d-folder").textContent = `Your data folder: ${I.data_folder}`;
}

/* ---------------- settings ---------------- */
function setupSettings() {
  const I = S.init, s = I.settings;
  const prices = I.co2_prices.map((p) => ({ value: p.eur, label: `${fmt(p.eur)} €/t · ${p.label}` }));
  fillSelect($("#s-market"), prices.filter((p) => p.value < 200), s.market_price);
  fillSelect($("#s-climate"), prices.filter((p) => p.value >= 200), s.climate_price);
  fillSelect($("#s-mode"), I.modes.map((m) => ({ value: m.id, label: `${m.label} · ${fmt(m.g, 1)} g/tkm` })), s.transport_mode);
  fillSelect($("#s-radius"), RADII.map((r) => ({ value: r, label: `${r} km` })), s.radius_km);
  fillSelect($("#s-threshold"), THRESHOLDS.map((t) => ({ value: t, label: `${t} km` })), s.threshold_km);
  $("#s-key").value = s.key_masked;
  $("#s-folder").textContent = `Settings, saved routes and results are kept in ${I.data_folder}`;
  $("#s-save").addEventListener("click", async () => {
    try {
      const pub = await api("save_settings", {
        ors_api_key: $("#s-key").value, market_price: +$("#s-market").value, climate_price: +$("#s-climate").value,
        transport_mode: $("#s-mode").value, radius_km: +$("#s-radius").value, threshold_km: +$("#s-threshold").value,
      });
      S.init.settings = pub;
      $("#s-key").value = pub.key_masked;
      $("#f-mode").value = pub.transport_mode;
      $("#f-radius").value = pub.radius_km;
      $("#b-threshold").value = pub.threshold_km;
      renderSideFoot();
      renderHome();
      toast("Settings saved");
    } catch (e) { toast(e.message, true); }
  });
  $("#s-test").addEventListener("click", async () => {
    $("#s-test-out").textContent = "Testing…";
    try {
      const r = await api("test_key");
      $("#s-test-out").innerHTML = r.ok ? '<span class="pill">✓ Connected · live truck routes</span>' : `<span class="pill red">Not connected · ${esc(r.route)}</span>`;
    } catch (e) { $("#s-test-out").innerHTML = `<span class="pill red">${esc(e.message)}</span>`; }
  });
}

boot();
