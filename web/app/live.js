// Lien vivant avec la simulation : interroge /api/sim/poll et diffuse l'état et les événements.
// Pas de WebSocket : un sondage adaptatif suffit (400 ms en lecture, 2,5 s à l'arrêt, ralenti si l'onglet est caché).
import { api } from "./api.js";

const subs = { state: new Set(), events: new Set(), error: new Set() };
export const live = {
  state: null,
  lastId: 0,
  connected: false,
  error: null,
  on(kind, fn) { subs[kind].add(fn); return () => subs[kind].delete(fn); },
  /** Force une interrogation immédiate (après une commande). */
  async refresh() { await tick(true); },
  /** À appeler quand une commande a remplacé la simulation (nouvelle, reprise, branche). */
  reset(newState) {
    this.lastId = newState?.counts?.events ?? 0;
    if (newState) this._setState(newState);
  },
  _setState(st) { this.state = st; for (const f of subs.state) f(st); },
};

let timer = null;
let busy = false;

async function tick(force = false) {
  if (busy && !force) return;
  busy = true;
  try {
    const r = await api.poll(live.lastId, 1500);
    const st = r.state;
    if (!st.session.exists) {
      live.lastId = 0;
    } else if (r.last_id < live.lastId) {
      live.lastId = r.last_id; // simulation remplacée : on repart de son journal
    }
    if (r.events.length) {
      const batch = { events: r.events, sampled: r.sampled_every, total: r.total_new, counts: r.counts,
        speed: st.session.playing ? st.session.achieved_speed || st.session.speed : 0 };
      // au premier branchement sur une simulation déjà avancée, on n'anime pas tout l'historique
      const first = live.lastId === 0 && r.total_new > 3000;
      live.lastId = r.last_id;
      if (!first) for (const f of subs.events) f(batch);
    } else {
      live.lastId = Math.max(live.lastId, r.last_id);
    }
    live.connected = true; live.error = null;
    live._setState(st);
  } catch (e) {
    live.connected = false; live.error = e.message;
    for (const f of subs.error) f(e);
  } finally {
    busy = false;
  }
}

function schedule() {
  clearTimeout(timer);
  const playing = live.state?.session?.playing;
  let delay = playing ? 400 : 2500;
  if (document.hidden) delay = playing ? 2000 : 8000;
  if (!live.connected) delay = 4000;
  timer = setTimeout(async () => { await tick(); schedule(); }, delay);
}

export function startLive() {
  tick().then(schedule);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick().then(schedule); });
  live.on("state", () => { /* la cadence suit l'état (lecture / pause) */ });
}

export function kick() { tick(true).then(schedule); }
