"""Chargement de l'entreprise et génération déterministe du catalogue."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPANIES = ROOT / "companies"

NOUNS = {
    "CUI": ["Cocotte", "Poêle", "Planche à découper", "Couteau d'office", "Moulin à poivre", "Saladier", "Bocal",
            "Théière", "Plat à four", "Fouet", "Casserole", "Râpe", "Passoire", "Tablier", "Mandoline", "Sauteuse"],
    "MAI": ["Plaid", "Coussin", "Rideau", "Linge de lit", "Tapis", "Lampe", "Panier", "Serviette", "Nappe",
            "Bougeoir", "Couverture", "Housse", "Patère", "Miroir", "Vide-poche", "Paravent"],
    "JAR": ["Sécateur", "Arrosoir", "Bêche", "Jardinière", "Tuyau", "Râteau", "Composteur", "Serre de balcon",
            "Gants de jardin", "Brouette", "Semoir", "Treillage", "Tondeuse manuelle", "Bâche", "Pot", "Houe"],
    "PLA": ["Tente", "Sac de couchage", "Réchaud", "Lampe frontale", "Gourde", "Sac à dos", "Matelas", "Bâtons",
            "Hamac", "Glacière", "Couteau pliant", "Poncho", "Popote", "Tarp", "Boussole", "Chaise pliante"],
    "ELE": ["Bouilloire", "Grille-pain", "Blender", "Cafetière", "Robot pâtissier", "Fer à repasser", "Radiateur",
            "Ventilateur", "Balance", "Yaourtière", "Mixeur", "Extracteur", "Aspirateur", "Gaufrier", "Hachoir", "Purificateur"],
    "PAP": ["Carnet", "Agenda", "Stylo-plume", "Carte", "Coffret", "Papier cadeau", "Puzzle", "Bougie",
            "Calendrier", "Marque-page", "Jeu de société", "Encre", "Album", "Cahier", "Crayons", "Étiquettes"],
}
QUALIFIERS = ["Halde", "Sauge", "Ambre", "Brévin", "Lisière", "Comtois", "Varech", "Ilvane", "Galet", "Ardoise",
              "Bruyère", "Sel", "Cèdre", "Liège", "Grès", "Nacre", "Orme", "Tourbe", "Flanelle", "Basalte"]


@dataclass(slots=True)
class Product:
    sku: str
    name: str
    category: str
    supplier: str
    price: float
    cost: float
    weight: float
    popularity: float
    abc: str


@dataclass
class Company:
    raw: dict
    products: list[Product] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.raw["id"]

    def by_id(self, key: str) -> dict[str, dict]:
        return {x["id"]: x for x in self.raw[key]}


def load_company(company_id: str, products_per_category: int, seed: int = 7) -> Company:
    """Charge l'entreprise. Le catalogue dépend d'une graine propre (7) et non de
    la graine de simulation : deux simulations d'une même entreprise partagent le
    même catalogue, ce qui rend leurs résultats comparables."""
    raw = yaml.safe_load((COMPANIES / company_id / "company.yaml").read_text(encoding="utf-8"))
    rng = np.random.default_rng(seed)
    products: list[Product] = []
    for cat in raw["categories"]:
        names = NOUNS[cat["id"]]
        lo, hi = cat["price"]
        wlo, whi = cat["weight"]
        used = set()
        for i in range(products_per_category):
            for _ in range(50):
                nm = f"{names[rng.integers(len(names))]} {QUALIFIERS[rng.integers(len(QUALIFIERS))]}"
                if nm not in used:
                    break
            used.add(nm)
            price = float(round(np.exp(rng.uniform(np.log(lo), np.log(hi))), 2))
            margin = float(np.clip(rng.normal(cat["margin"], 0.05), 0.12, 0.75))
            products.append(Product(
                sku=f"{cat['id']}-{i + 1:03d}", name=nm, category=cat["id"], supplier=cat["supplier"],
                price=price, cost=round(price * (1 - margin), 2),
                weight=float(round(rng.uniform(wlo, whi), 2)),
                popularity=float((i + 1) ** -0.85), abc="C",
            ))
    # classes ABC par catégorie selon la popularité (A = 20 % des références)
    for cat in raw["categories"]:
        ps = sorted([p for p in products if p.category == cat["id"]], key=lambda p: -p.popularity)
        n = len(ps)
        for r, p in enumerate(ps):
            p.abc = "A" if r < max(1, round(0.2 * n)) else ("B" if r < round(0.5 * n) else "C")
    return Company(raw=raw, products=products)


# --- saisonnalités (facteurs multiplicatifs, moyenne ≈ 1 sur l'année) ---------

def season_factor(kind: str, doy: int) -> float:
    t = 2 * np.pi * doy / 365.0
    if kind == "flat":
        return 1.0
    if kind == "spring":   # pic fin avril
        return float(1 + 0.55 * np.cos(t - 2 * np.pi * 115 / 365))
    if kind == "summer":   # pic mi-juillet
        return float(1 + 0.6 * np.cos(t - 2 * np.pi * 195 / 365))
    if kind == "autumn":   # pic fin octobre
        return float(1 + 0.3 * np.cos(t - 2 * np.pi * 300 / 365))
    if kind == "winter":   # pic fin novembre (semaine d'Ambre)
        return float(1 + 0.35 * np.cos(t - 2 * np.pi * 330 / 365) + (0.6 if 325 <= doy <= 332 else 0))
    if kind == "gifts":    # décembre
        return float(0.8 + (1.6 * np.exp(-((doy - 352) / 12) ** 2)))
    return 1.0


WEEKDAY = [1.08, 1.02, 1.0, 0.98, 1.02, 0.95, 0.95]  # lundi..dimanche
# profil horaire des commandes (somme = 24)
_H = np.array([0.2, 0.1, 0.05, 0.05, 0.05, 0.1, 0.3, 0.6, 0.9, 1.1, 1.2, 1.3, 1.4, 1.3, 1.2, 1.2,
               1.3, 1.4, 1.6, 1.9, 2.1, 1.9, 1.3, 0.6])
HOURLY = (_H / _H.sum() * 24).tolist()
