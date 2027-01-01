// Accès à l'API locale (CONTRATS §8). Toutes les erreurs deviennent ApiError avec un message en français.
export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function call(method, path, body) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new ApiError(0, "Serveur injoignable : lancez « uv run datafactory serve ».");
  }
  let data = null;
  try { data = await res.json(); } catch { /* corps vide */ }
  if (!res.ok) throw new ApiError(res.status, (data && (data.error || data.detail)) || `Erreur ${res.status}`);
  return data;
}

export const api = {
  get: (p) => call("GET", p),
  post: (p, b = {}) => call("POST", p, b),
  modules: () => call("GET", "/api/modules"),
  state: () => call("GET", "/api/sim/state"),
  poll: (since, limit = 1500) => call("GET", `/api/sim/poll?since=${since}&limit=${limit}`),
  company: () => call("GET", "/api/sim/company"),
  newSim: (overrides) => call("POST", "/api/sim/new", { overrides }),
  advance: (hours) => call("POST", "/api/sim/advance", { hours }),
  play: (speed) => call("POST", "/api/sim/play", { speed_hours_per_s: speed }),
  speed: (speed) => call("POST", "/api/sim/speed", { speed_hours_per_s: speed }),
  pause: () => call("POST", "/api/sim/pause", {}),
  save: (label) => call("POST", "/api/sim/save", { label }),
  load: (run_id) => call("POST", "/api/sim/load", { run_id }),
  branch: (changes) => call("POST", "/api/sim/branch", { changes }),
  daily: (fields) => call("GET", "/api/sim/daily" + (fields ? `?fields=${fields.join(",")}` : "")),
  orders: (filter, q, limit = 40) => call("GET", `/api/sim/orders?filter=${filter}&limit=${limit}` + (q ? `&q=${encodeURIComponent(q)}` : "")),
  order: (id) => call("GET", `/api/sim/order/${encodeURIComponent(id)}`),
  entity: (kind, id) => call("GET", `/api/sim/entity/${kind}/${encodeURIComponent(id)}`),
  event: (id) => call("GET", `/api/sim/event/${id}`),
  events: (q) => call("GET", "/api/sim/events?" + new URLSearchParams(q)),
  runs: () => call("GET", "/api/runs"),
  runDaily: (id, fields) => call("GET", `/api/runs/${encodeURIComponent(id)}/daily` + (fields ? `?fields=${fields.join(",")}` : "")),
  system: () => call("GET", "/api/sim/system"),
  shutdown: () => call("POST", "/api/shutdown", {}),
};

let modulesCache = null;
export async function modules(force = false) {
  if (!modulesCache || force) {
    try { modulesCache = await api.modules(); }
    catch { modulesCache = { platform: { available: false }, lab: { available: false }, processes: { available: false } }; }
  }
  return modulesCache;
}
