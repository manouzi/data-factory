// Utilitaires DOM et formats — sans dépendance.
const SVGNS = "http://www.w3.org/2000/svg";

/** Crée un élément HTML : h("div", {class: "x", onclick: f}, enfant, "texte", ...) */
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  append(el, kids);
  return el;
}

/** Crée un élément SVG. */
export function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  setAttrs(el, attrs);
  append(el, kids);
  return el;
}

function setAttrs(el, attrs) {
  if (!attrs) return;
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") {
      for (const [sk, sv] of Object.entries(v)) { if (sk.startsWith("--")) el.style.setProperty(sk, sv); else el.style[sk] = sv; }
    }
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k === "html") el.innerHTML = v;
    else if (typeof v === "string" && v.includes("var(") && el instanceof SVGElement) el.style.setProperty(k, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
}

function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === undefined || k === null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}

export function icon(name, cls = "ico") {
  const svg = s("svg", { class: cls, "aria-hidden": "true", focusable: "false" });
  svg.append(s("use", { href: `assets/icones.svg#i-${name}` }));
  return svg;
}

export function clear(el) { while (el.firstChild) el.firstChild.remove(); return el; }

const nf0 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
const pf1 = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 1 });

export const fmt = {
  n(v, d = 0) { if (v === null || v === undefined || Number.isNaN(v)) return "—"; return (d === 0 ? nf0 : d === 1 ? nf1 : nf2).format(v); },
  pct(v) { if (v === null || v === undefined) return "—"; return pf1.format(v); },
  money(v) { if (v === null || v === undefined) return "—"; return "ƒ " + (Math.abs(v) >= 1e6 ? nf2.format(v / 1e6) + " M" : Math.abs(v) >= 1e4 ? nf1.format(v / 1e3) + " k" : nf2.format(v)); },
  auto(v, unit) {
    if (v === null || v === undefined) return "—";
    if (typeof v !== "number") return String(v);
    if (unit === "ratio") return pf1.format(v);
    if (unit === "ƒ") return fmt.money(v);
    return Math.abs(v) < 10 && !Number.isInteger(v) ? nf2.format(v) : nf1.format(v);
  },
  dateLongue(iso) {
    const d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  },
  dateCourte(iso) {
    const d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
  },
  /** durée en minutes virtuelles → « 3 min », « 14 h 05 », « 2 j 4 h » */
  duree(min) {
    if (min === null || min === undefined) return "";
    if (min < 60) return `${Math.round(min)} min`;
    if (min < 1440) { const hh = Math.floor(min / 60), mm = Math.round(min % 60); return mm ? `${hh} h ${String(mm).padStart(2, "0")}` : `${hh} h`; }
    const d = Math.floor(min / 1440), hh = Math.round((min % 1440) / 60);
    return hh ? `${d} j ${hh} h` : `${d} j`;
  },
};

export function debounce(fn, ms) {
  let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function toast(msg, etat) {
  let zone = document.querySelector(".toast-zone");
  if (!zone) { zone = h("div", { class: "toast-zone", role: "status", "aria-live": "polite" }); document.body.append(zone); }
  const t = h("div", { class: "toast", "data-etat": etat }, msg);
  zone.append(t);
  setTimeout(() => t.remove(), etat === "critique" ? 7000 : 3500);
}

/** Tronque un tableau en gardant la fin. */
export const tail = (arr, n) => (arr.length > n ? arr.slice(arr.length - n) : arr);

/** append qui ignore null/undefined/false et aplatit les tableaux (Element.append écrirait « null »). */
export function put(el, ...kids) { el.append(...kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false)); return el; }
