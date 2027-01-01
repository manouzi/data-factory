// Point d'entrée de l'application : routeur par fragment (#/vue/param), bandeau, lien vivant.
import { startLive } from "./live.js";
import { mountBandeau } from "./components/bandeau.js";
import { clear } from "./util.js";

const ROUTES = {
  controle: () => import("./views/controle.js"),
  jumeau: () => import("./views/jumeau.js"),
  commande: () => import("./views/commande.js"),
  vie: () => import("./views/vie.js"),
  incidents: () => import("./views/incidents.js"),
  laboratoire: () => import("./views/laboratoire.js"),
  kpi: () => import("./views/kpi.js"),
  plateforme: () => import("./views/plateforme.js"),
};

const vue = document.getElementById("vue");
let current = null;

async function route() {
  const hash = location.hash.replace(/^#\/?/, "") || "controle";
  const [name, ...params] = hash.split("/").map(decodeURIComponent);
  const key = ROUTES[name] ? name : "controle";
  for (const a of document.querySelectorAll(".rail nav a[data-route]")) {
    if (a.dataset.route === key) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (current && current.key === key && current.mod.update) { current.mod.update(params); return; }
  if (current?.mod.unmount) current.mod.unmount();
  clear(vue);
  vue.className = "vue";
  const mod = await ROUTES[key]();
  current = { key, mod };
  document.title = `${mod.title || "Data Factory"} — Data Factory · Ostral`;
  await mod.mount(vue, params);
}

mountBandeau(document.getElementById("bandeau"));
startLive();
window.addEventListener("hashchange", route);
route();
