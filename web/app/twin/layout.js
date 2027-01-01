// Géométrie du jumeau : cadres emboîtés et positions des éléments dans chaque cadre.
// Chaque cadre a son propre repère 1000 × 640. Un cadre enfant est posé dans un rectangle de son parent :
// c'est ce qui permet un zoom continu de l'entreprise jusqu'au journal d'événements (« puissances de dix »).
export const FW = 1000, FH = 640;

// zones : coordonnées de company.yaml (0–1) → repère de l'atlas
export const zoneXY = (z) => [60 + z.x * 880, 20 + z.y * 600];

export const WAREHOUSE_OFFSET = { "W-BRV": [46, 34], "W-PSG": [30, 22], "W-CLM": [-34, 34] };
export const PORT = [196, 396];

// fournisseurs : placement cartographique selon l'origine déclarée (locale, maritime, terrestre)
export const SUPPLIER_XY = {
  "SUP-FER": [444, 376], "SUP-VER": [600, 488], "SUP-BRU": [262, 338],
  "SUP-NOR": [58, 250], "SUP-KES": [92, 566], "SUP-LUM": [960, 372],
};
export const MARITIME = new Set(["SUP-NOR", "SUP-KES"]);

// cadres : parent et rectangle (x, y, largeur) dans le repère du parent (hauteur = largeur × 0,64)
export const FRAMES = {
  atlas: { parent: null },
  org: { parent: "atlas", rect: [420, 168, 128] },
  si: { parent: "org", rect: [52, 424, 176] },
  donnees: { parent: "si", rect: [440, 548, 120] },
};

// niveaux de zoom : cadre affiché et mode
export const LEVELS = [
  { frame: "atlas", mode: "atlas" },
  { frame: "org", mode: "departements" },
  { frame: "org", mode: "processus" },
  { frame: "si", mode: "applications" },
  { frame: "donnees", mode: "donnees" },
];

// départements dans le cadre « org »
export const DEPT_BOX = {
  DG: [425, 36, 150, 86],
  MKT: [48, 160, 170, 118], COM: [288, 160, 170, 118], LOG: [542, 160, 170, 118], SAV: [782, 160, 170, 118],
  DSI: [40, 372, 200, 170], DATA: [288, 392, 170, 118], APR: [542, 392, 170, 118], RH: [782, 392, 170, 118],
};
export const deptCenter = (d) => { const b = DEPT_BOX[d]; return [b[0] + b[2] / 2, b[1] + b[3] / 2]; };
export const ORG_EXT = { clients: [18, 216], fournisseurs: [627, 600] };

// applications dans le cadre « si »
export const APP_XY = {
  OMS: [150, 150], WMS: [420, 150], TMS: [690, 150],
  CRM: [150, 400], ERP: [420, 400], HDK: [690, 400],
  DWH: [880, 270], BI: [880, 500],
};
export const APP_W = 150, APP_H = 84;

/** Matrice (échelle s, origine ox, oy) d'un cadre vers le repère monde (= atlas). */
export function frameToWorld(name) {
  const f = FRAMES[name];
  if (!f.parent) return { s: 1, ox: 0, oy: 0 };
  const p = frameToWorld(f.parent);
  const [x, y, w] = f.rect;
  const s = w / FW;
  return { s: p.s * s, ox: p.ox + p.s * x, oy: p.oy + p.s * y };
}

/** Rectangle monde d'un cadre. */
export function frameWorldRect(name) {
  const m = frameToWorld(name);
  return { x: m.ox, y: m.oy, w: FW * m.s, h: FH * m.s };
}
