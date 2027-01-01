// Jumeau numérique : carte vivante d'Ostral en cinq niveaux emboîtés.
// Règle d'or : toute animation provient d'un événement réel reçu de /api/sim/poll.
import { api } from "../api.js";
import { live } from "../live.js";
import { h, s, fmt, clear, icon, reducedMotion, tail } from "../util.js";
import { DEPTS, APPS, FLUX, NIVEAUX, evtLabel, evtFamille, NOTABLE, INCIDENTS, KPI } from "../lexique.js";
import { FW, FH, LEVELS, frameToWorld, frameWorldRect, deptCenter, ORG_EXT, APP_XY, PORT, MARITIME } from "../twin/layout.js";
import { drawAtlas, drawOrg, drawSI, drawDonnees, placeProcessSteps, defs, SISMO, SISMO_APPS } from "../twin/draw.js";
import { Particles } from "../twin/particles.js";
import { renderInspecteur, eventCard } from "../components/inspecteur.js";

export const title = "Jumeau numérique";

const LAYERS_BY_LEVEL = [
  ["physique", "metier", "incidents", "indicateurs"],
  ["metier", "causal", "incidents", "indicateurs"],
  ["metier", "physique", "incidents", "indicateurs"],
  ["donnees", "infra", "incidents", "indicateurs"],
  ["physique", "metier", "donnees", "incidents"],
];
const DEFAULT_ON = { physique: true, metier: true, donnees: true, infra: true, incidents: true, indicateurs: true, causal: true };
const TRAITS = { physique: "", metier: "", donnees: "pointille", infra: "points", incidents: "", indicateurs: "", causal: "pointille" };

let V = null; // état de la vue

export async function mount(el, params) {
  el.classList.add("vue-pleine");
  const company = await api.company().catch(() => null);
  if (!company) { el.append(h("div", { class: "indisponible" }, h("h2", {}, "Serveur injoignable"), h("p", {}, "Lancez « uv run datafactory serve »."))); return; }
  const css = getComputedStyle(document.documentElement);
  const col = (n) => css.getPropertyValue(n).trim();
  V = {
    el, company: company.company, processes: company.processes, eventTypes: company.event_types || {}, steps: company.steps || {}, interactions: company.interactions || [], refs: {}, level: 0, cam: null, anim: null, W: 0, H: 0,
    layers: { ...DEFAULT_ON, ...JSON.parse(localStorage.getItem("df.couches") || "{}") },
    colors: { physique: col("--flux-physique"), metier: col("--flux-metier"), donnees: col("--flux-donnees"), infra: col("--flux-infra"),
      causal: col("--flux-causal"), indicateurs: col("--flux-indicateurs"), critique: col("--etat-critique-trait"), attention: col("--etat-attention-trait"), encre: col("--encre") },
    eidInfo: new Map(), notable: [], counts: {}, selected: null, off: [], raf: 0, sampled: 1, lastTs: 0,
  };
  build(el);
  V.off.push(live.on("state", onState));
  V.off.push(live.on("events", onEvents));
  onState(live.state);
  const ro = new ResizeObserver(() => resize());
  ro.observe(V.scene); V.off.push(() => ro.disconnect());
  resize(true);
  loop();
  renderFil();
  amorcerSismo();
  if (params?.length >= 2) select(params[0], params[1], true);
}

export function update(params) { if (params?.length >= 2) select(params[0], params[1], true); }

export function unmount() {
  if (!V) return;
  cancelAnimationFrame(V.raf);
  V.off.forEach((f) => f());
  V = null;
}

// ------------------------------------------------------------------ construction
function build(el) {
  const R = V.refs;
  V.svg = s("svg", { class: "carte", role: "application", "aria-label": "Carte vivante d'Ostral" });
  V.svg.append(defs());
  V.g = {
    atlas: drawAtlas(V.company, R),
    org: drawOrg(V.company, V.processes, R, V.steps, V.interactions),
    si: drawSI(V.company, R),
    donnees: drawDonnees(R),
  };
  for (const g of Object.values(V.g)) V.svg.append(g);
  V.canvas = h("canvas", { class: "particules", "aria-hidden": "true" });
  V.parts = new Particles(V.canvas);
  V.levelTitle = h("div", { class: "titre-niveau", "aria-live": "polite" });
  V.cartouche = buildCartouche();
  V.fil = h("div", { class: "fil", "aria-label": "Fil des événements notables" }, h("span", { class: "fil-titre" }, "Fil"), h("div", { class: "fil-flux" }));
  V.scene = h("div", { class: "scene", id: "scene" }, V.svg, V.canvas, V.cartouche, V.levelTitle, V.fil);
  V.panel = h("aside", { class: "inspecteur", id: "inspecteur", hidden: true, "aria-label": "Élément sélectionné" });
  el.append(h("div", { class: "jumeau" }, V.scene, V.panel));
  placeProcessSteps(R);
  // interactions
  V.svg.addEventListener("click", onClick);
  V.svg.addEventListener("dblclick", onDbl);
  V.svg.addEventListener("keydown", (e) => {
    const t = e.target.closest("[data-sel]");
    if (t && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); activate(t, e.key === "Enter" && e.shiftKey); }
  });
  V.scene.addEventListener("wheel", onWheel, { passive: false });
  let drag = null;
  V.scene.addEventListener("pointerdown", (e) => { if (e.target.closest(".cartouche, .fil")) return; drag = { x: e.clientX, y: e.clientY, cam: { ...V.cam }, moved: false }; });
  window.addEventListener("pointermove", (e) => {
    if (!drag || !V) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    const k = V.W / drag.cam.w;
    V.cam = clampCam({ ...drag.cam, x: drag.cam.x - dx / k, y: drag.cam.y - dy / k });
    applyCam();
  });
  window.addEventListener("pointerup", () => { if (drag?.moved) V.justDragged = true; drag = null; setTimeout(() => V && (V.justDragged = false), 0); });
  const onKey = (e) => {
    if (!V || e.target.closest("input, textarea, select, dialog")) return;
    if (e.key === "+" || e.key === "=") setLevel(Math.min(4, V.level + 1));
    if (e.key === "-") setLevel(Math.max(0, V.level - 1));
    if (e.key === "Escape") closePanel();
  };
  document.addEventListener("keydown", onKey);
  V.off.push(() => document.removeEventListener("keydown", onKey));
}

function buildCartouche() {
  const echelle = h("ol", { class: "echelle", "aria-label": "Niveaux de zoom" },
    NIVEAUX.map((n, i) => h("li", {}, h("button", { "aria-pressed": "false", "data-niveau": i, id: `niveau-${n.no}`, onclick: () => setLevel(i) },
      h("span", { class: "cran" }), h("span", {}, `${n.no}. ${n.nom}`)))));
  V.echelle = echelle;
  V.couches = h("ul", { class: "couches" });
  V.legendNote = h("p", { class: "legende-note" });
  return h("div", { class: "cartouche", id: "cartouche" },
    h("header", {}, h("h2", {}, "Ostral"), h("p", {}, "Comptoir omnicanal des Marches d'Ilvane — carte vivante")),
    h("div", { class: "bloc" }, h("span", { class: "surtitre" }, "Niveau"), echelle,
      h("p", { class: "legende-note" }, "Molette : zoomer · double-clic sur un cadre : y entrer · ", h("kbd", {}, "+"), " ", h("kbd", {}, "−"))),
    h("div", { class: "bloc" }, h("span", { class: "surtitre" }, "Couches"), V.couches, V.legendNote));
}

function renderCouches() {
  const avail = LAYERS_BY_LEVEL[V.level];
  clear(V.couches);
  for (const k of ["physique", "metier", "donnees", "infra", "causal", "incidents", "indicateurs"]) {
    const ok = avail.includes(k);
    const cb = h("input", { type: "checkbox", checked: V.layers[k] && ok, disabled: !ok, "data-couche": k, onchange: (e) => {
      V.layers[k] = e.target.checked; localStorage.setItem("df.couches", JSON.stringify(V.layers)); applyLayers();
    } });
    V.couches.append(h("li", {}, h("label", { title: FLUX[k].desc + (ok ? "" : " — sans objet à ce niveau"), style: ok ? {} : { opacity: 0.45 } },
      cb, h("span", { class: `trait ${TRAITS[k]}`, style: { color: k === "incidents" ? V.colors.critique : k === "indicateurs" ? V.colors.indicateurs : V.colors[k] } }),
      h("span", {}, FLUX[k].nom), h("span", { class: "cpt", "data-cpt": k }, V.counts[k] ? fmt.n(V.counts[k]) : ""))));
  }
  V.legendNote.textContent = V.sampled > 1
    ? `Débit élevé : 1 particule ≈ ${V.sampled} événements (les événements rares sont tous montrés).`
    : "1 particule = 1 événement réel du simulateur. Position des clients dans une zone : illustrative.";
}

function applyLayers() {
  const L = V.layers, R = V.refs;
  const on = (k) => L[k] && LAYERS_BY_LEVEL[V.level].includes(k);
  for (const el of V.svg.querySelectorAll(".dyn-ind")) el.style.display = on("indicateurs") ? "" : "none";
  R.incidentLayer.style.display = on("incidents") ? "" : "none";
  if (R.interactionLayer) R.interactionLayer.style.display = on("causal") && V.level === 1 ? "" : "none";
  for (const e of Object.values(R.appEdges)) e.p.style.opacity = on("donnees") ? "" : "0.12";
}

// ------------------------------------------------------------------ caméra
function fitCam(frame) {
  const r = frameWorldRect(frame);
  const padL = 256, pad = 24, padB = 56;
  const k = Math.min((V.W - padL - pad) / r.w, (V.H - pad - padB) / r.h);
  const w = V.W / k;
  // centre : le cadre est centré dans la zone libre à droite du cartouche
  const cxScreen = padL + (V.W - padL - pad) / 2, cyScreen = pad / 2 + (V.H - padB) / 2;
  return { x: r.x + r.w / 2 - cxScreen / k, y: r.y + r.h / 2 - cyScreen / k, w };
}

function clampCam(c) {
  const fit = fitCam(LEVELS[V.level].frame);
  const w = Math.min(fit.w * 1.25, Math.max(fit.w * 0.3, c.w));
  const r = frameWorldRect(LEVELS[V.level].frame);
  const h = w * V.H / V.W;
  const x = Math.min(r.x + r.w * 0.8, Math.max(r.x - w + r.w * 0.2, c.x));
  const y = Math.min(r.y + r.h * 0.8, Math.max(r.y - h + r.h * 0.2, c.y));
  return { x, y, w };
}

function frameTf(name) {
  const m = frameToWorld(name), k = V.W / V.cam.w;
  const a = m.s * k;
  const wpx = FW * a;
  if (wpx < 28 || wpx > V.W * 30) return null;
  return { a, e: (m.ox - V.cam.x) * k, f: (m.oy - V.cam.y) * k, wpx };
}

function applyCam() {
  for (const [name, g] of Object.entries(V.g)) {
    const t = frameTf(name);
    if (!t) { g.style.display = "none"; continue; }
    g.style.display = "";
    g.setAttribute("transform", `matrix(${t.a},0,0,${t.a},${t.e},${t.f})`);
    g.dataset.lod = t.a < 0.42 ? "mini" : "plein";
    // textes trop petits : masqués (sinon bruit visuel)
    g.classList.toggle("sans-texte", t.a < 0.3);
    g.classList.toggle("agrandi", t.a > 2.4);
  }
}

function animateTo(target, dur = 900) {
  if (reducedMotion() || !V.cam) { V.cam = target; applyCam(); return; }
  const c0 = { ...V.cam }, t0 = performance.now();
  // zoom logarithmique : la vitesse perçue est constante quel que soit l'écart d'échelle
  const lw0 = Math.log(c0.w), lw1 = Math.log(target.w);
  const cx0 = c0.x + c0.w / 2, cy0 = c0.y + (c0.w * V.H / V.W) / 2, cx1 = target.x + target.w / 2, cy1 = target.y + (target.w * V.H / V.W) / 2;
  V.anim = (now) => {
    let t = Math.min(1, (now - t0) / dur); t = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    const w = Math.exp(lw0 + (lw1 - lw0) * t);
    const p = Math.abs(c0.w - target.w) > 1e-9 ? (c0.w - w) / (c0.w - target.w) : t;
    const cx = cx0 + (cx1 - cx0) * p, cy = cy0 + (cy1 - cy0) * p;
    V.cam = { x: cx - w / 2, y: cy - (w * V.H / V.W) / 2, w };
    applyCam();
    if (t >= 1) { V.anim = null; V.cam = target; applyCam(); }
  };
}

function resize(first) {
  const r = V.scene.getBoundingClientRect();
  V.W = Math.max(300, r.width); V.H = Math.max(300, r.height);
  V.svg.setAttribute("viewBox", `0 0 ${V.W} ${V.H}`);
  V.parts.resize(V.W, V.H);
  V.cam = fitCam(LEVELS[V.level].frame);
  applyCam();
  if (first) setLevel(0, true);
}

function setLevel(i, instant = false) {
  const prevFrame = LEVELS[V.level].frame;
  V.level = i;
  const lv = LEVELS[i], n = NIVEAUX[i];
  for (const b of V.echelle.querySelectorAll("button")) b.setAttribute("aria-pressed", String(Number(b.dataset.niveau) === i));
  clear(V.levelTitle).append(h("div", { class: "tn-no" }, `NIVEAU ${n.no} / 5`), h("div", { class: "tn-nom", id: "titre-niveau" }, n.nom), h("div", { class: "tn-q" }, n.q));
  V.refs.processLayer.setAttribute("opacity", i === 2 ? 1 : 0);
  V.g.org.classList.toggle("mode-processus", i === 2);
  for (const d of Object.values(V.refs.deps)) d.g.style.opacity = i === 2 ? 0.55 : 1;
  const target = fitCam(lv.frame);
  if (instant || prevFrame === lv.frame) { if (instant) { V.cam = target; applyCam(); } else animateTo(target, 500); }
  else animateTo(target);
  renderCouches(); applyLayers();
}

// ------------------------------------------------------------------ interactions
function onWheel(e) {
  e.preventDefault();
  if (V.anim) return;
  const f = Math.exp(e.deltaY * 0.0015);
  const k = V.W / V.cam.w, rect = V.scene.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const wx = V.cam.x + mx / k, wy = V.cam.y + my / k;
  const fit = fitCam(LEVELS[V.level].frame);
  const nw = V.cam.w * f;
  // zoom sémantique : dépasser les bornes fait changer de niveau
  if (nw < fit.w * 0.3 && V.level < 4) {
    const next = LEVELS[V.level + 1].frame;
    const r = frameWorldRect(next);
    if (next === LEVELS[V.level].frame || (wx > r.x - r.w && wx < r.x + 2 * r.w && wy > r.y - r.h && wy < r.y + 2 * r.h)) { setLevel(V.level + 1); return; }
  }
  if (nw > fit.w * 1.25 && V.level > 0) { setLevel(V.level - 1); return; }
  V.cam = clampCam({ x: wx - mx / (V.W / nw), y: wy - my / (V.W / nw), w: nw });
  applyCam();
}

function onClick(e) {
  if (V.justDragged) return;
  const t = e.target.closest("[data-sel]");
  if (t) { activate(t, false); return; }
  if (e.target.dataset?.sismo) { sismoPick(e); return; }
}
function onDbl(e) {
  const t = e.target.closest("[data-sel]");
  if (t) activate(t, true);
}

function activate(t, enter) {
  const [kind, id] = t.dataset.sel.split(":");
  if (kind === "hq") { setLevel(1); return; }
  if (kind === "si") { if (enter || V.level >= 1) setLevel(3); return; }
  if (kind === "journal") { setLevel(4); return; }
  select(kind, id);
}

async function select(kind, id, fromRoute = false) {
  const levelFor = { warehouse: 0, supplier: 0, zone: 0, department: V.level === 2 ? 2 : 1, process: 2, application: 3 };
  if (fromRoute && levelFor[kind] !== undefined && levelFor[kind] !== V.level) setLevel(levelFor[kind]);
  for (const el of V.svg.querySelectorAll("[aria-selected]")) el.removeAttribute("aria-selected");
  const node = V.svg.querySelector(`[data-sel="${kind}:${CSS.escape(id)}"]`);
  if (node) node.setAttribute("aria-selected", "true");
  V.selected = { kind, id };
  await refreshPanel();
}

async function refreshPanel() {
  if (!V?.selected) return;
  const { kind, id } = V.selected;
  try {
    let data;
    if (kind === "process") data = processCard(id);
    else if (kind === "interaction") data = interactionCard(id);
    else if (kind === "event") data = eventCard(await api.event(id), (eid) => selectEvent(eid));
    else data = await api.entity(kind, id);
    if (!V || V.selected?.id !== id) return;
    renderInspecteur(V.panel, data, { onClose: closePanel, onEvent: (eid) => selectEvent(eid) });
  } catch (err) {
    renderInspecteur(V.panel, { kind, id, name: id, problems: [err.message] }, { onClose: closePanel });
  }
  resizeSoon();
}
function selectEvent(eid) { V.selected = { kind: "event", id: eid }; refreshPanel(); }
function closePanel() { if (!V) return; V.selected = null; V.panel.hidden = true; for (const el of V.svg.querySelectorAll("[aria-selected]")) el.removeAttribute("aria-selected"); resizeSoon(); }
function resizeSoon() { requestAnimationFrame(() => V && resize(false)); }

function interactionCard(iid) {
  const it = V.interactions.find((x) => x.id === iid) || {};
  return { kind: "interaction", id: iid, name: `${DEPTS[it.from]?.nom || it.from} → ${DEPTS[it.to]?.nom || it.to}`, function: it.what,
    state: { nature: it.kind, "par l'application": it.via, "modélisée par le moteur": it.modeled ? "oui" : "non — existe dans une vraie entreprise, absente de la simulation" },
    problems: it.modeled ? [] : ["Dépendance non modélisée : ses effets n'apparaîtront dans aucune expérience."],
    docs: [{ title: "Organisation d'Ostral", href: "portal/entreprise/02-organisation.html" }] };
}

function processCard(pid) {
  const p = V.processes.find((x) => x.id === pid) || { id: pid, name: pid, steps: [] };
  const bs = V.byStep || {};
  return { kind: "process", id: pid, name: p.name, function: p.description || `Processus porté par ${DEPTS[p.dept]?.nom || p.dept} ; applications : ${(p.apps || []).join(", ")}.`,
    state: { "porté par": DEPTS[p.dept]?.nom || p.dept, applications: (p.apps || []).join(", "), indicateurs: (p.kpis || []).join(", ") },
    indicators: (p.steps || []).map((st) => { const si = V.steps[st] || {}; return { label: `${si.name || st} · ${si.dept || ""}`, value: bs[st] || 0, unit: "évts / 24 h",
      status: /attente|blocage|annulation/.test(st) && bs[st] ? "attention" : "normal" }; }),
    inputs: p.inputs, outputs: p.outputs, dependencies: p.apps, consequences: (p.risks || []).map((r) => `Risque : ${r}`),
    docs: [{ title: "Suivre une commande dans ce processus", href: "#/commande" }] };
}

// ------------------------------------------------------------------ état → éléments dynamiques
function onState(st) {
  if (!V || !st?.session?.exists) return;
  const R = V.refs;
  // entrepôts
  for (const w of st.warehouses) {
    const r = R.warehouses[w.id]; if (!r) continue;
    const vals = [w.pick_queue, w.ready, w.backorders];
    const caps = [Math.max(20, w.pick_capacity_h * 8), Math.max(20, w.carrier_capacity_d), 40];
    vals.forEach((v, i) => {
      r.bars[i].bar.setAttribute("width", Math.min(26, (v / caps[i]) * 26));
      r.bars[i].bar.style.fill = i === 2 && v > 0 ? "var(--etat-attention-trait)" : "var(--encre-2)";
      r.bars[i].val.textContent = fmt.n(v);
    });
    const bh = w.backlog_hours || 0;
    const etat = bh > 32 ? "critique" : bh > 16 ? "attention" : (w.storage_util || 0) > 0.92 ? "attention" : "normal";
    r.ring.style.stroke = etat === "critique" ? "var(--etat-critique-trait)" : etat === "attention" ? "var(--etat-attention-trait)" : "transparent";
    r.alert.textContent = etat === "normal" ? "" : bh > 16 ? `${fmt.n(bh, 0)} h de travail en attente` : "stockage saturé";
  }
  // fournisseurs
  for (const sp of st.suppliers) {
    const r = R.suppliers[sp.id]; if (!r) continue;
    r.info.textContent = `${fmt.n(sp.open_pos)} bons ouverts${sp.delayed ? ` · ${sp.delayed} en retard` : ""}`;
    r.info.style.fill = sp.delayed ? "var(--etat-attention)" : "";
  }
  // départements
  const wk = st.week;
  // indicateurs de département : 7 derniers jours clôturés (plus stables qu'un seul jour, dimanche compris)
  const deptKpi = { DG: ["op_margin", "Marge op. 7 j", "ratio"], COM: ["orders_per_day", "Commandes/j (7 j)", ""], MKT: ["active_customers_end", "Clients actifs", ""],
    APR: ["fill_rate", "Taux de service 7 j", "ratio"], LOG: ["otd_rate", "Ponctualité 7 j", "ratio"], SAV: ["response_hours", "Réponse SAV 7 j", "h"] };
  for (const dep of st.departments) {
    const r = R.deps[dep.id]; if (!r) continue;
    r.act.textContent = `${fmt.n(dep.events_24h)} évts / 24 h`;
    const k = deptKpi[dep.id];
    if (k && wk) { r.kpi.textContent = `${k[1]} : ${fmt.auto(wk[k[0]], k[2])}${k[2] === "h" ? " h" : ""}`; }
    else if (dep.id === "DSI") { const down = st.apps.filter((a) => !a.up).length; r.kpi.textContent = down ? `${down} application(s) en panne` : ""; r.kpi.style.fill = down ? "var(--etat-critique)" : ""; }
    else r.kpi.textContent = "";
  }
  // applications
  for (const a of st.apps) {
    const r = R.apps[a.id]; if (!r) continue;
    const etat = !a.up ? "critique" : a.degraded ? "attention" : "normal";
    r.st.textContent = `${!a.up ? "INDISPONIBLE" : a.degraded ? "ralentie" : a.simulated_state ? "disponible" : "non simulée"} · ${fmt.n(a.events_24h)} msg/24 h`;
    r.st.style.fill = etat === "critique" ? "var(--etat-critique)" : etat === "attention" ? "var(--etat-attention)" : "";
    r.box.style.fill = etat === "critique" ? "url(#hachure-critique)" : "var(--calque)";
    r.flag.style.fill = etat === "critique" ? "var(--etat-critique-trait)" : etat === "attention" ? "var(--etat-attention-trait)" : "var(--encre)";
  }
  const down = st.apps.filter((a) => !a.up).map((a) => a.id);
  R.hqApps.textContent = down.length ? `${down.join(", ")} en panne` : "";
  // étapes des processus : activité sur 24 h
  const act = st.activity_24h || {};
  const bystep = {};
  for (const [t, n] of Object.entries(act)) { const sid = V.eventTypes[t]?.step_id; if (sid) bystep[sid] = (bystep[sid] || 0) + n; }
  V.byStep = bystep;
  for (const p of Object.values(R.processes || {})) for (const [stp, m] of Object.entries(p.marks)) m.t.textContent = fmt.n(bystep[stp] || 0);
  // incidents : cercles hachurés autour des cibles
  clear(R.incidentLayer);
  for (const inc of st.incidents) {
    const pts = incidentTargets(inc);
    for (const [x, y] of pts) {
      R.incidentLayer.append(s("circle", { cx: x, cy: y, r: 30, fill: "url(#hachure-critique)", opacity: 0.45 }),
        s("circle", { cx: x, cy: y, r: 30, fill: "none", stroke: "var(--etat-critique-trait)", "stroke-width": 1.5 }));
    }
    if (pts.length) {
      const [x, y] = pts[0];
      R.incidentLayer.append(s("text", { x: x, y: y - 36, "text-anchor": "middle", class: "lbl", "font-size": 10.5, style: "fill: var(--etat-critique)" }, `⚠ ${INCIDENTS[inc.kind] || inc.kind}`));
    }
  }
  if (V.selected && st.session.playing && (!V._lastPanel || performance.now() - V._lastPanel > 3000)) { V._lastPanel = performance.now(); refreshPanel(); }
}

function incidentTargets(inc) {
  const R = V.refs;
  if (["warehouse_capacity", "carrier_capacity"].includes(inc.kind)) return inc.target && R.whXY[inc.target] ? [R.whXY[inc.target]] : Object.values(R.whXY);
  if (inc.kind === "supplier_delay") return inc.target && R.supXY[inc.target] ? [R.supXY[inc.target]] : Object.values(R.supXY);
  if (inc.kind === "demand_spike") return Object.values(R.zXY);
  const [ix, iy, iw] = [432, 176, 104];
  return [[ix + iw / 2, iy + 30]]; // applications, règles, prévision : au siège
}

// ------------------------------------------------------------------ événements → particules
function onEvents(batch) {
  if (!V) return;
  const evs = batch.events;
  V.sampled = batch.sampled || 1;
  const now = performance.now();
  const ts0 = evs[0].ts, ts1 = evs[evs.length - 1].ts;
  const span = Math.max(1, ts1 - ts0);
  const realSpan = batch.speed ? Math.min(2400, (span / 60 / batch.speed) * 1000) : Math.min(2400, 400 + span / 30);
  const counts = {};
  for (const e of evs) {
    V.eidInfo.set(e.id, { dept: e.dept, app: e.app, type: e.type });
    const fam = evtFamille(e.type);
    counts[fam] = (counts[fam] || 0) + (e.weight || 1);
    V.lastTs = Math.max(V.lastTs, e.ts);
    V.parts.mark({ ts: e.ts, app: e.app, fam, id: e.id, w: e.weight || 1 });
    const t = now + ((e.ts - ts0) / span) * realSpan;
    spawn(e, t, fam);
    if (NOTABLE.has(e.type)) V.notable.push(e);
  }
  if (V.eidInfo.size > 60000) { const it = V.eidInfo.keys(); for (let i = 0; i < 20000; i++) V.eidInfo.delete(it.next().value); }
  V.counts = counts;
  V.notable = tail(V.notable, 40);
  for (const c of V.couches.querySelectorAll("[data-cpt]")) c.textContent = counts[c.dataset.cpt] ? fmt.n(counts[c.dataset.cpt]) : "";
  renderFil();
  if ((batch.sampled || 1) > 1) amorcerSismo();
  if (batch.sampled > 1 !== V._wasSampled) { V._wasSampled = batch.sampled > 1; renderCouches(); }
}

function rnd(seed) { const x = Math.sin(seed * 12.9898) * 43758.5453; return x - Math.floor(x); }
function inZone(zid, seed) {
  const z = V.refs.zones[zid]; if (!z) return [500, 300];
  const a = rnd(seed) * Math.PI * 2, r = Math.sqrt(rnd(seed + 1.7)) * z.r * 0.8;
  return [z.x + Math.cos(a) * r, z.y + Math.sin(a) * r];
}
const curve = (a, b, bend = 0.18) => { const mx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, my = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend; return [mx, my]; };

function spawn(e, start, fam) {
  const L = V.layers, lv = V.level, P = V.parts, C = V.colors, R = V.refs;
  const w = e.weight || 1, r = Math.min(4.5, 1.8 + Math.log10(w + 0.5));
  const on = (k) => L[k] && LAYERS_BY_LEVEL[lv].includes(k);
  if (lv === 0) {
    const d = e.data || {};
    if (e.type === "order.allocated" && on("metier")) {
      const zid = V._orderZone?.get(e.entity_id); const a = zid ? inZone(zid, e.id) : null; const b = R.whXY[d.warehouse];
      if (a && b) P.add({ frame: "atlas", pts: [a, b], q: curve(a, b, 0.1), start, dur: 1100, color: C.metier, r });
    } else if (e.type === "order.created") {
      (V._orderZone ||= new Map()).set(e.entity_id, d.zone);
      if (V._orderZone.size > 20000) { const it = V._orderZone.keys(); for (let i = 0; i < 5000; i++) V._orderZone.delete(it.next().value); }
      if (on("metier") && w > 1) { const a = inZone(d.zone, e.id); P.add({ frame: "atlas", pts: [a], kind: "pulse", start, dur: 700, color: C.metier, r: 6, r0: 1 }); }
    } else if (e.type === "order.backordered" && on("metier")) {
      const b = R.whXY[d.warehouse]; if (b) P.add({ frame: "atlas", pts: [b], kind: "pulse", start, dur: 1200, color: C.attention, r: 14 });
    } else if (e.type === "order.shipped" && on("physique")) {
      const zid = V._orderZone?.get(e.entity_id); const a = R.whXY[d.warehouse]; const b = zid ? inZone(zid, e.id + 0.3) : null;
      if (a && b) P.add({ frame: "atlas", pts: [a, b], q: curve(a, b, -0.12), start, dur: 1500, color: C.physique, r });
      else if (a) P.add({ frame: "atlas", pts: [a], kind: "pulse", start, dur: 900, color: C.physique, r: 10 });
    } else if (e.type === "delivery.failed" && on("physique")) {
      const zid = V._orderZone?.get(e.entity_id); if (zid) P.add({ frame: "atlas", pts: [inZone(zid, e.id)], kind: "croix", start, dur: 1400, color: C.attention });
    } else if (e.type === "po.sent" && on("metier")) {
      const a = R.whXY[d.warehouse], b = R.supXY[d.supplier];
      if (a && b) P.add({ frame: "atlas", pts: [a, b], q: curve(a, b, 0.15), start, dur: 1600, color: C.metier, r: r * 0.8, ring: null });
    } else if ((e.type === "po.arrived") && on("physique")) {
      const sp = V._poSupplier?.get(e.entity_id); const b = R.whXY[d.warehouse]; const a = sp ? R.supXY[sp] : null;
      const big = Math.min(6, 2 + Math.log10((d.units || 10) + 1));
      if (a && b) P.add({ frame: "atlas", pts: MARITIME.has(sp) ? [a, PORT, b] : [a, b], start, dur: 1900, color: C.physique, r: big, ring: C.encre });
      else if (b) P.add({ frame: "atlas", pts: [b], kind: "pulse", start, dur: 1200, color: C.physique, r: 16 });
    } else if (e.type === "stock.received" && on("physique") && w > 1) {
      const b = R.whXY[d.warehouse]; if (b) P.add({ frame: "atlas", pts: [b], kind: "pulse", start, dur: 800, color: C.physique, r: 8 });
    } else if (e.type === "demand.lost" && on("incidents")) {
      P.add({ frame: "atlas", pts: [inZone(["PSG", "BRV", "CLM", "LIS", "HCT"][e.id % 5], e.id)], kind: "croix", start, dur: 1500, color: C.critique });
    } else if (e.type === "shipment.missed_pickup" && on("incidents")) {
      const b = R.whXY[e.entity_id]; if (b) P.add({ frame: "atlas", pts: [b], kind: "pulse", start, dur: 2000, color: C.critique, r: 26 });
    } else if (e.type === "incident.started" && on("incidents")) {
      for (const p of incidentTargets(e.data || {})) P.add({ frame: "atlas", pts: [p], kind: "pulse", start, dur: 2200, color: C.critique, r: 40 });
    }
    if (e.type === "po.sent") (V._poSupplier ||= new Map()).set(e.entity_id, e.data?.supplier);
    return;
  }
  if (e.type === "po.sent") (V._poSupplier ||= new Map()).set(e.entity_id, e.data?.supplier);
  if (e.type === "order.created") (V._orderZone ||= new Map()).set(e.entity_id, e.data?.zone);
  if (lv === 1) {
    const dc = R.deps[e.dept]; if (!dc) return;
    const famOk = fam === "incidents" ? on("incidents") : on("metier") || fam === "physique";
    V._lastPulse ||= {};
    const pk = "d" + e.dept;
    if (famOk && (!V._lastPulse[pk] || start - V._lastPulse[pk] > 300)) V._lastPulse[pk] = start, P.add({ frame: "org", pts: [deptCenter(e.dept)], kind: "pulse", start, dur: 900, color: fam === "incidents" ? C.critique : C[fam] || C.metier, r: 60, r0: 20 });
    if (on("causal") && e.cause) {
      const ci = V.eidInfo.get(e.cause);
      if (ci && ci.dept !== e.dept && R.deps[ci.dept]) {
        const a = deptCenter(ci.dept), b = deptCenter(e.dept);
        P.add({ frame: "org", pts: [a, b], q: curve(a, b, 0.2), start, dur: 1400, color: C.causal, r: 3.2 });
      }
    }
    return;
  }
  if (lv === 2) {
    const sid = V.eventTypes[e.type]?.step_id || e.type;
    for (const p of Object.values(R.processes)) {
      const m = p.marks[sid]; if (!m) continue;
      const fOk = on(fam === "physique" ? "physique" : "metier"); if (!fOk) continue;
      const i = p.steps.indexOf(sid);
      const prev = i > 0 ? p.marks[p.steps[i - 1]] : null;
      // particule seulement lors d'un passage de relais entre départements ; sinon une impulsion sur l'étape
      if (prev && prev.d !== m.d) {
        const pts = []; for (let k = 0; k <= 8; k++) { const pt = p.path.getPointAtLength(prev.at + (m.at - prev.at) * (k / 8)); pts.push([pt.x, pt.y]); }
        P.add({ frame: "org", pts, start, dur: 1100, color: fam === "physique" ? C.physique : C.metier, r: 2.6 });
      } else P.add({ frame: "org", pts: [[m.x, m.y]], kind: "pulse", start, dur: 700, color: C.metier, r: 10, r0: 3 });
    }
    return;
  }
  if (lv === 3) {
    if (!R.apps[e.app]) return;
    const ci = e.cause ? V.eidInfo.get(e.cause) : null;
    if (ci && ci.app !== e.app && R.apps[ci.app] && on("donnees")) {
      const a = APP_XY[ci.app], b = APP_XY[e.app];
      const edge = R.appEdges[`${ci.app}>${e.app}`];
      P.add({ frame: "si", pts: [a, b], q: edge ? edge.q : curve(a, b, 0.25), start, dur: 1100, color: edge ? C.donnees : C.causal, r: 3 });
    } else if (on("infra")) {
      // une impulsion au plus toutes les 350 ms par application : l'activité se lit sans saturer l'œil
      V._lastPulse ||= {};
      if (!V._lastPulse[e.app] || start - V._lastPulse[e.app] > 350) {
        V._lastPulse[e.app] = start;
        P.add({ frame: "si", pts: [APP_XY[e.app]], kind: "pulse", start, dur: 900, color: C.donnees, r: 22, r0: 46 });
      }
    }
  }
}

/** Fil vide (simulation en pause, vue ouverte après coup, lot échantillonné) : on relit les derniers
 * événements notables réels du journal plutôt que d'afficher un fil vide. */
/** Sismographe (niveau 5) après un saut de temps : le lot reçu est échantillonné ; on recharge les
 * dernières 24 h virtuelles réelles (5 000 événements au plus) pour que le niveau ne soit pas vide. */
async function amorcerSismo() {
  const key = live.state?.counts?.events;
  if (!V || !live.state?.session?.exists || V._sismo === key) return;
  V._sismo = key;
  try {
    const r = await api.events({ limit: 5000, before: 1e12 });
    if (!V) return;
    const now = (live.state?.clock?.hour || 0) * 60;
    const seen = new Set(V.parts.marks.map((m) => m.id));
    for (const e of r.events) if (now - e.ts <= 24 * 60 && !seen.has(e.id)) V.parts.mark({ ts: e.ts, app: e.app, fam: evtFamille(e.type), id: e.id, w: 1 });
  } catch { /* niveau 5 partiellement vide : pas bloquant */ }
}

async function amorcerFil() {
  const last = live.state?.counts?.events ?? live.state?.clock?.hour;
  if (!V || !live.state?.session?.exists || V._amorce === last) return;
  V._amorce = last;
  try {
    const types = [...NOTABLE].filter((t) => t !== "delivery.failed");   // trop fréquents : ils masqueraient les décisions
    const r = await api.events({ limit: 5000, before: 1e12 });
    if (!V || V.notable.length) return;
    V.notable = tail(r.events.filter((e) => types.includes(e.type)), 40);
    if (V.notable.length) { V.filRelu = true; renderFil(); }
  } catch { /* le fil reste vide : pas bloquant */ }
}

function renderFil() {
  const flux = V.fil.querySelector(".fil-flux"); clear(flux);
  if (V.filRelu && V.notable.length && !live.state?.session?.playing) flux.append(h("span", { class: "fil-note", title: "Derniers événements notables relus dans le journal" }, "derniers :"));
  // regroupe les répétitions consécutives d'un même type (« Attente de stock ×6 ») : moins de bruit
  const groups = [];
  for (const e of [...V.notable].reverse()) {
    const g = groups[groups.length - 1];
    if (g && g.type === e.type) g.n++; else groups.push({ type: e.type, e, n: 1 });
  }
  for (const { e, n } of groups) {
    const isOrder = e.entity === "order";
    flux.append(h("button", { onclick: () => (isOrder ? (location.hash = `#/commande/${e.entity_id}`) : selectEvent(e.id)), title: `événement n° ${e.id}` },
      h("time", {}, e.at.slice(11)), evtLabel(e.type), n > 1 ? h("strong", {}, ` ×${n}`) : "", " ", h("span", { style: { color: "var(--encre-3)" } }, e.entity_id)));
  }
  if (!V.notable.length) amorcerFil();
  if (!V.notable.length) flux.append(h("span", { class: "vide" }, live.state?.session?.playing ? "en attente d'événements notables…" : "Lancez la lecture ou avancez le temps : les événements apparaîtront ici et sur la carte."));
}

// ------------------------------------------------------------------ sismographe (niveau 5)
function drawSismo(ctx) {
  if (V.level < 3) return;
  const m = frameTf("donnees"); if (!m) return;
  const span = SISMO.hours * 60, now = (live.state?.clock?.hour || 0) * 60;
  const on = (k) => V.layers[k];
  const row = Object.fromEntries(SISMO_APPS.map((a, i) => [a, i]));
  const off = { metier: -14, physique: 0, donnees: 8, incidents: -22, infra: 14 };
  for (const mk of V.parts.marks) {
    const age = now - mk.ts; if (age < 0 || age > span) continue;
    const fam = mk.fam === "incidents" ? "incidents" : mk.fam;
    if (!on(fam === "incidents" ? "incidents" : fam) && V.level === 4) continue;
    const x = SISMO.x1 - (age / span) * (SISMO.x1 - SISMO.x0);
    const y = SISMO.y0 + (row[mk.app] ?? 7) * SISMO.rowH + SISMO.rowH / 2 + (off[fam] || 0);
    ctx.fillStyle = fam === "incidents" ? V.colors.critique : V.colors[fam] || V.colors.metier;
    ctx.globalAlpha = 0.25 + 0.75 * (1 - age / span);
    const hh = Math.min(12, 3 + Math.log2(mk.w + 1) * 2) * m.a;
    ctx.fillRect(m.e + x * m.a, m.f + y * m.a - hh / 2, Math.max(1, 1.2 * m.a), hh);
  }
  ctx.globalAlpha = 1;
}

function sismoPick(e) {
  const m = frameTf("donnees"); if (!m) return;
  const rect = V.scene.getBoundingClientRect();
  const x = (e.clientX - rect.left - m.e) / m.a, y = (e.clientY - rect.top - m.f) / m.a;
  const span = SISMO.hours * 60, now = (live.state?.clock?.hour || 0) * 60;
  const ts = now - ((SISMO.x1 - x) / (SISMO.x1 - SISMO.x0)) * span;
  const rowI = Math.floor((y - SISMO.y0) / SISMO.rowH), app = SISMO_APPS[rowI];
  let best = null, bd = Infinity;
  for (const mk of V.parts.marks) { if (mk.app !== app) continue; const d = Math.abs(mk.ts - ts); if (d < bd) { bd = d; best = mk; } }
  if (best && bd < span / 40) selectEvent(best.id);
}

function loop() {
  const tick = (now) => {
    if (!V) return;
    if (V.anim) V.anim(now);
    V.parts.draw(now, (f) => frameTf(f), drawSismo);
    V.raf = requestAnimationFrame(tick);
  };
  V.raf = requestAnimationFrame(tick);
}
