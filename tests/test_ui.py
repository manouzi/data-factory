"""Parcours réel de l'interface dans Chromium (Playwright), contre un vrai serveur lancé sur 127.0.0.1:8474.

Parcours : ouvrir l'application → nouvelle simulation en profil découverte → +30 jours → carte (jumeau)
→ vie d'une commande (sélection, chronologie, détail d'étape) → sauvegarde → construction de la plateforme
data → « D'où vient un chiffre » (otd_rate) → descente jusqu'aux événements → ouverture d'une commande. Les captures vont dans
runs/_captures/ (dossier ignoré par git ; docs/captures/ garde les captures choisies et documentées). Le serveur est arrêté par /api/shutdown à la fin, et tué au besoin.
"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
CAPTURES = ROOT / "runs" / "_captures"
PORT = 8474
BASE = f"http://127.0.0.1:{PORT}"


def _port_libre() -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) != 0


def _get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.load(r)


def _post(path: str, body: dict | None = None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


@pytest.fixture(scope="module")
def serveur():
    if not _port_libre():
        pytest.skip(f"port {PORT} déjà occupé : arrêtez le serveur en cours avant les tests d'interface")
    exe = shutil.which("datafactory", path=str(Path(sys.executable).parent)) or shutil.which("datafactory")
    cmd = [exe, "serve", "--port", str(PORT)] if exe else [sys.executable, "-c", "import datafactory,sys; sys.argv=['datafactory','serve','--port','%d']; datafactory.main()" % PORT]
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(100):
        try:
            _get("/api/health")
            break
        except Exception:
            if proc.poll() is not None:
                pytest.fail("le serveur s'est arrêté : " + proc.stderr.read().decode()[-2000:])
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("le serveur ne répond pas")
    yield proc
    try:
        _post("/api/shutdown")
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
        proc.wait(timeout=5)
    assert _port_libre(), "le serveur n'a pas libéré le port"


@pytest.fixture(scope="module")
def page(serveur):
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1600, "height": 960})
        pg.erreurs = []
        pg.on("pageerror", lambda e: pg.erreurs.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and pg.erreurs.append(m.text))
        yield pg
        browser.close()


def _capture(pg, nom: str):
    CAPTURES.mkdir(parents=True, exist_ok=True)
    pg.screenshot(path=str(CAPTURES / f"test-{nom}.png"))


def test_api_modules_et_sante(serveur):
    assert _get("/api/health")["ok"] is True
    mods = _get("/api/modules")
    assert "platform" in mods and "lab" in mods


def test_parcours_complet(page):
    pg = page
    pg.goto(BASE + "/index.html#/controle")
    pg.wait_for_selector("#cmd-nouvelle")
    # nouvelle simulation en découverte (bouton « Démarrer une simulation (Découverte) », graine 42)
    pg.click("#cmd-nouvelle")
    pg.wait_for_function("() => document.querySelector('#bandeau')?.innerText.includes('Découverte')")
    # +30 jours
    pg.click("#cmd-30j")
    for _ in range(120):  # (wait_for_function ne sait pas attendre une promesse : on interroge depuis Python)
        st = _get("/api/sim/state")
        if st.get("clock", {}).get("day", 0) >= 30:
            break
        time.sleep(0.5)
    assert st["session"]["profile"] == "decouverte" and st["session"]["seed"] == 42
    assert st["counts"]["events"] > 10_000
    pg.wait_for_timeout(800)
    _capture(pg, "1-controle")

    # carte : niveau 1, puis niveaux 2 et 4
    pg.goto(BASE + "/index.html#/jumeau")
    pg.wait_for_selector("#niveau-1")
    pg.wait_for_timeout(1200)
    assert pg.locator("svg .entrepot, svg [data-sel^='warehouse:']").count() >= 3
    _capture(pg, "2-jumeau-niveau1")
    pg.click("#niveau-2")
    pg.wait_for_timeout(1200)
    _capture(pg, "3-jumeau-niveau2")
    pg.click("#niveau-4")
    pg.wait_for_timeout(1200)
    _capture(pg, "4-jumeau-niveau4")

    # vie d'une commande : filtre « réclamation », première commande, chronologie
    pg.goto(BASE + "/index.html#/commande")
    pg.click("button[data-f='reclamation']")
    pg.wait_for_selector("#vc-resultats a[data-oid]")
    oid = pg.get_attribute("#vc-resultats li:first-child a", "data-oid")
    pg.click("#vc-resultats li:first-child a")
    pg.wait_for_selector("#vc-frise .etape")
    n = pg.locator("#vc-frise .etape").count()
    assert n >= 5, f"chronologie trop courte pour {oid} : {n} étapes"
    assert oid in pg.inner_text("#vc-titre")
    pg.keyboard.press("ArrowRight")
    pg.keyboard.press("ArrowRight")
    assert pg.get_attribute("#vc-frise .etape[data-i='2']", "aria-selected") == "true"
    detail = pg.inner_text("#vc-detail")
    assert "Vue métier" in detail.title() or "VUE MÉTIER" in detail.upper()
    _capture(pg, "5-vie-commande")
    # la vue serveur doit concorder : même nombre d'étapes
    d = _get(f"/api/sim/order/{oid}")
    assert n == len(d["steps"]) + len(d["derived"])

    # sauvegarde
    avant = {r["run_id"] for r in _get("/api/runs")["runs"]}
    pg.click("#cmd-sauver")
    pg.fill("#ds-label", "test-ui")
    pg.click("#ds-ok")
    runs = []
    for _ in range(120):  # l'écriture Parquet prend quelques secondes ; le manifeste est écrit en dernier
        runs = [r for r in _get("/api/runs")["runs"] if r["run_id"] not in avant]
        if any(r.get("label") == "test-ui" for r in runs):
            break
        time.sleep(0.5)
    assert any(r.get("label") == "test-ui" for r in runs)
    _capture(pg, "6-sauvegarde")
    run_id = next(r["run_id"] for r in runs if r.get("label") == "test-ui")

    try:
        if _get("/api/modules")["platform"]["available"]:
            _parcours_plateforme(pg, run_id)
    finally:
        # ménage : le run écrit par le test (≈ 10 Mo) est retiré de runs/
        for r in runs:
            if r.get("label") == "test-ui" and r.get("run_id"):
                d = ROOT / "runs" / r["run_id"]
                if d.is_dir() and d.parent == ROOT / "runs":
                    shutil.rmtree(d)

    assert not pg.erreurs, "erreurs JavaScript : " + " | ".join(pg.erreurs[:5])


def _parcours_plateforme(pg, run_id):
    """Parcours de référence : construire la plateforme du run sauvegardé, tracer otd_rate, ouvrir une commande."""
    pg.goto(BASE + "/index.html#/plateforme")
    pg.wait_for_selector("#pf-build")  # la session vient d'être sauvegardée : c'est ce run, non construit
    assert run_id in pg.inner_text("#pf-construire")
    _capture(pg, "7-plateforme-a-construire")
    pg.click("#pf-build")
    pg.wait_for_selector(".progression:not([hidden])")
    pg.wait_for_selector("#onglet-catalogue", timeout=240_000)
    assert [r for r in _get("/api/runs")["runs"] if r["run_id"] == run_id][0]["has_platform"] is True
    for onglet in ("lignage", "qualite", "pipeline", "incidents"):
        pg.click(f"#onglet-{onglet}")
        pg.wait_for_function(f"() => location.hash.endsWith('/{onglet}') && document.querySelector('#pf-zone')?.innerText.length > 40")
    _capture(pg, "8-plateforme-incidents")
    # enquête data à cause cachée (A3) : symptômes neutres, pas de catalogue, diagnostic noté
    pg.click("#onglet-enquete")
    pg.wait_for_selector("#enq-pf-demarrer")
    pg.click("#enq-pf-demarrer")
    pg.wait_for_selector("#enq-pf-briefing", timeout=180_000)
    assert pg.locator("#inc-liste").count() == 0, "aucun catalogue des causes pendant une enquête"
    pg.select_option("#enq-pf-kind", index=1)
    pg.fill("#enq-pf-jour", "3")
    pg.click("#enq-pf-valider")
    pg.wait_for_selector("#enq-pf-resultat")
    _capture(pg, "8b-plateforme-enquete")
    # traçabilité : seuls les KPI publiés ont un bouton
    pg.goto(BASE + "/index.html#/kpi/otd_rate")
    pg.wait_for_selector(".descente li")
    publies = {k["id"] for k in _get(f"/api/platform/{run_id}/kpis")["kpis"]}
    boutons = pg.eval_on_selector_all("nav[aria-label='Indicateurs publiés'] a", "a => a.map(x => x.getAttribute('href').split('/')[2])")
    assert set(boutons) == publies
    couches = pg.eval_on_selector_all(".descente > li", "l => l.map(x => x.dataset.couche)")
    assert couches[0] == "Analytique" and couches[-1] == "Événements"
    _capture(pg, "9-kpi-trace")
    lien = pg.locator(".descente > li:last-child a[href^='#/commande/']").first
    oid = lien.get_attribute("href").split("/")[-1]
    eid = int(pg.locator(".descente > li:last-child tbody tr").first.locator("td").first.inner_text().replace("\u202f", "").replace(" ", "").replace("\xa0", ""))
    lien.click()
    pg.wait_for_selector("#vc-frise .etape")
    assert oid in pg.inner_text("#vc-titre")
    # l'événement cité par la plateforme est bien dans la chronologie de la commande (mêmes identifiants)
    assert eid in {st["id"] for st in _get(f"/api/sim/order/{oid}")["steps"]}
    _capture(pg, "10-commande-depuis-kpi")


def test_vues_plateforme_laboratoire_et_portail(page):
    """Chaque vue optionnelle s'affiche sans erreur, que son module soit présent ou non (jamais de 409 brut)."""
    pg = page
    for route in ("#/laboratoire", "#/kpi/otd_rate", "#/plateforme"):
        pg.goto(BASE + "/index.html" + route)
        pg.wait_for_timeout(800)
        texte = pg.inner_text("#vue")
        assert texte.strip(), route
        assert "409" not in texte and "Conflict" not in texte, route
    pg.goto(BASE + "/portal/index.html")
    assert pg.locator(".collection").count() == 25
    pg.goto(BASE + "/portal/systemique/goulots.html")
    pg.wait_for_timeout(800)
    assert pg.locator(".doc-sommaire a").count() >= 3
    pg.click(".doc-niveaux button[data-niveau='directeur']")
    assert pg.evaluate("localStorage.getItem('df.niveau')") == "directeur"
    assert pg.evaluate("document.documentElement.dataset.niveau") == "directeur"
    assert not pg.erreurs, "erreurs JavaScript : " + " | ".join(pg.erreurs[:5])


def test_parcours_laboratoire(page):
    """Parcours de référence du laboratoire : prédire, comparer « Référence » et « Demande +30 % », lire les écarts
    par département, modifier la capacité, relancer, ouvrir l'explication, générer le rapport HTML."""
    if not _get("/api/modules")["lab"]["available"]:
        pytest.skip("laboratoire (A2) absent de cette installation")
    pg = page
    pg.goto(BASE + "/index.html#/laboratoire")
    pg.wait_for_selector("#lab-liste a[href$='demande-capacite']")
    pg.evaluate("localStorage.removeItem('df.prediction.demande-capacite')")  # prédiction mémorisée d'une exécution antérieure
    pg.click("#lab-liste a[href$='demande-capacite']")
    pg.wait_for_selector("#lab-lancer")
    assert pg.is_disabled("#lab-lancer"), "la simulation ne doit pas partir avant la prédiction"
    assert pg.locator("#lab-resultat").inner_text().strip() == "", "aucun résultat avant la prédiction"
    pg.check("input[name=prediction][value=plus]")
    pg.click("#lab-lancer")
    pg.wait_for_selector("#lab-confrontation", timeout=180_000)
    assert "Il augmente, mais bien moins que 30" in pg.inner_text("#lab-confrontation")
    entetes = pg.inner_text("#lab-ecarts thead")
    assert "Référence" in entetes and "Demande +30 %" in entetes
    depts = pg.eval_on_selector_all("#lab-ecarts th[scope=rowgroup]", "t => t.map(x => x.innerText)")
    assert {"Logistique", "Commerce", "Service client"} <= set(depts)
    _capture(pg, "11-laboratoire-resultat")
    premier = pg.inner_text("#lab-observations")
    # modifier la capacité et relancer
    pg.fill("#lab-p-capacity_uplift", "60")
    pg.click("#lab-lancer")
    pg.wait_for_function("(avant) => { const o = document.querySelector('#lab-observations'); return o && o.innerText !== avant; }", arg=premier, timeout=180_000)
    assert "+60 %" in pg.inner_text("#lab-observations")
    pg.click("#lab-explication summary")
    assert pg.locator("#lab-explication").get_attribute("open") is not None
    pg.click("#lab-rapport")
    pg.wait_for_selector("#lab-rapport-lien")
    url = pg.get_attribute("#lab-rapport-lien", "href")
    with urllib.request.urlopen(BASE + url, timeout=10) as r:
        html = r.read().decode()
    assert "capacity_uplift" in html and "Il augmente, mais bien moins que 30" in html
    _capture(pg, "12-laboratoire-explication")
    # verdict calculé par A2 à partir des bornes de réponse ; journal des prédictions tenu par le laboratoire
    pg.wait_for_selector("#lab-verdict[data-verdict]")
    assert pg.get_attribute("#lab-verdict", "data-verdict") in ("compatible", "incompatible", "indéterminé")
    assert pg.locator("#lab-verdicts li").count() >= 2
    j = _get("/api/lab/predictions")
    assert j["summary"]["total"] >= 1 and any(p["experiment"] == "demande-capacite" for p in j["predictions"])
    pg.goto(BASE + "/index.html#/laboratoire/calibrage")
    pg.wait_for_selector("#calib-mecanismes")
    assert "demande-capacite" in pg.inner_text("#calib-mecanismes")
    _capture(pg, "13-laboratoire-calibrage")
    assert not pg.erreurs, "erreurs JavaScript : " + " | ".join(pg.erreurs[:5])


PROMO = {"seed": 42, "campaigns": [{"id": "PROMO-PRINTEMPS", "name": "Promotion de printemps", "start_day": 10, "days": 7,
                                    "uplift": 1.8, "discount": 0.15, "cost": 1500}]}


def test_vies_et_chaine_causale(page):
    """« La vie de… » : rupture (épuisement → bon → réception → déblocage), produit, fournisseur, réclamation,
    campagne, indicateur ; chaîne causale d'un événement ; étapes et textes lus dans processes.yaml (journeys)."""
    pg = page
    _post("/api/sim/new", {"overrides": PROMO})
    _post("/api/sim/advance", {"hours": 40 * 24})
    ruptures = _get("/api/sim/journeys/rupture?limit=60")["items"]
    attente = next(i for i in ruptures if i["label"].startswith("Attente"))
    pg.goto(BASE + f"/index.html#/vie/rupture/{attente['id']}")
    pg.wait_for_selector("#vie-frise .etape")
    types = _get(f"/api/sim/journey/rupture/{attente['id']}")
    assert {"order.backordered", "po.arrived", "stock.received", "order.allocated"} <= {s["type"] for s in types["steps"]}
    assert "processes.yaml" in pg.inner_text("#vie-lecons"), "textes pédagogiques attendus depuis la section journeys"
    assert pg.locator("#vie-etapes li").count() >= 3
    _capture(pg, "20-vie-rupture")
    # de la fiche d'une étape à la chaîne causale complète
    pg.click("#vie-detail a[href^='#/vie/chaine/']")
    pg.wait_for_selector("#vie-t-chaine")
    assert "Chaîne causale" in pg.inner_text("#vie-main")
    for kind in ("produit", "fournisseur", "reclamation", "campagne", "indicateur"):
        items = _get(f"/api/sim/journeys/{kind}?limit=5")["items"]
        assert items, f"aucune entité proposée pour {kind}"
        pg.goto(BASE + f"/index.html#/vie/{kind}/{items[0]['id']}")
        pg.wait_for_selector("#vie-titre")
        pg.wait_for_selector("#vie-lecons")
        _capture(pg, f"21-vie-{kind}")
    camp = _get("/api/sim/journey/campagne/PROMO-PRINTEMPS")
    assert camp["facts"][0]["value"] > 0, "commandes attribuées à la campagne"
    assert not pg.erreurs, "erreurs JavaScript : " + " | ".join(pg.erreurs[:5])


def test_run_ancien_moteur_refuse_puis_relance(page):
    """Un instantané d'une autre version du moteur est refusé (409) ; « Relancer » rejoue le run (mêmes
    paramètres, même graine) jusqu'au même jour avec le moteur actuel."""
    pg = page
    _post("/api/sim/new", {"overrides": {"seed": 7}})
    _post("/api/sim/advance", {"hours": 48})
    st = _post("/api/sim/save", {"label": "test ancien moteur"})
    rid = st["run_id"]
    d = ROOT / "runs" / rid
    try:
        m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        m["engine_version"] = "0.9.0"
        (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        req = urllib.request.Request(BASE + "/api/sim/load", data=json.dumps({"run_id": rid}).encode(), headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(req, timeout=20)
        assert err.value.code == 409
        pg.goto(BASE + "/index.html#/controle")
        bouton = pg.locator(f"#cc-runs button[data-run='{rid}']")
        bouton.wait_for()
        assert bouton.inner_text() == "Relancer"
        pg.once("dialog", lambda dlg: dlg.accept())
        bouton.click()
        pg.wait_for_function("() => (document.querySelector('#cc-titre')?.nextElementSibling?.innerText || '').includes('relance du run')", timeout=30_000)
        s2 = _get("/api/sim/state")
        assert s2["session"]["origin"]["kind"] == "replay" and s2["clock"]["hour"] == 48
        _post("/api/sim/advance", {"hours": 24})   # la session relancée avance sans erreur
        pg.erreurs[:] = [e for e in pg.erreurs if "status of 409" not in e]   # le refus (409) est attendu
        _capture(pg, "30-relance-ancien-run")
    finally:
        shutil.rmtree(d, ignore_errors=True)


FIX = ROOT / "tests" / "fixtures" / "incidents"


def test_laboratoire_incidents(page):
    """Vue #/incidents : état « à venir » si le routeur A2 est absent ; sinon (ou avec les réponses réelles du code
    A2 enregistrées dans tests/fixtures/incidents), prédiction → propagation → indicateurs → enquête notée."""
    pg = page
    reel = True
    try:
        _get("/api/lab/incidents")
    except urllib.error.HTTPError:
        reel = False
        pg.goto(BASE + "/index.html#/incidents")
        pg.wait_for_selector("#inc-a-venir")
        pg.erreurs[:] = [e for e in pg.erreurs if "status of 404" not in e]   # routeur absent : 404 attendu
    inv = json.loads((FIX / "inv.json").read_text(encoding="utf-8"))

    def repondre(route):
        url = route.request.url.split("?")[0].replace(BASE, "")
        nom = {"/api/lab/incidents": "catalogue.json", "/api/lab/incidents/run": "run.json", "/api/lab/investigations": "inv.json"}.get(url)
        if nom is None and url.endswith("/answer"):
            nom = "answer.json"
        elif nom is None and "/clues/" in url:
            nom = "clue_" + url.rsplit("/", 1)[1] + ".json"
        elif nom is None and url.startswith("/api/lab/investigations/"):
            nom = "inv_get.json"
        if nom is None:
            return route.continue_()
        route.fulfill(status=200, content_type="application/json", body=(FIX / nom).read_text(encoding="utf-8"))

    if not reel:
        pg.route("**/api/lab/**", repondre)
    try:
        pg.goto(BASE + "/index.html#/incidents/supplier_delay")
        pg.wait_for_selector("#inc-lancer")
        assert pg.is_disabled("#inc-lancer"), "pas d'incident sans prédiction"
        for dpt in ("APR", "LOG", "COM"):
            pg.click(f"#inc-pred-depts [data-d='{dpt}']")
        pg.click("#inc-lancer")
        pg.wait_for_selector("#inc-confrontation", timeout=120_000)
        assert pg.locator("#inc-frise rect").count() > 0 and pg.locator("#inc-carte svg").count() == 2
        pg.fill("#inc-jour", "14")
        pg.dispatch_event("#inc-jour", "input")
        assert pg.locator("#inc-carte g[data-touche=oui]").count() >= 1
        assert pg.locator("#inc-kpis tbody tr").count() >= 3
        _capture(pg, "40-incidents-propagation")
        if reel:
            # vraie enquête : l'incident est tiré et simulé par le routeur A2 (≈ 3 s), l'identifiant vient de la réponse
            pg.goto(BASE + "/index.html#/incidents/enquete")
            pg.wait_for_selector("#enq-ouvrir")
            pg.select_option("#enq-difficulte", "facile")
            pg.click("#enq-ouvrir")
            pg.wait_for_function("() => /#\\/incidents\\/enquete\\/enq-/.test(location.hash)", timeout=60_000)
        else:
            pg.goto(BASE + f"/index.html#/incidents/enquete/{inv['investigation_id']}")
        pg.wait_for_selector("#enq-briefing", timeout=60_000)
        iid = pg.evaluate("location.hash").rsplit("/", 1)[1]
        assert iid.startswith("enq-")
        assert pg.locator("#inc-catalogue").count() == 0, "en enquête, la liste des incidents possibles est masquée"
        pg.click("#inc-enquete [data-c='kpis']")
        pg.wait_for_selector("#enq-indice figure")
        pg.select_option("#enq-kind", index=1)
        pg.fill("#enq-jour", "12")
        pg.click("#enq-verifier")
        pg.wait_for_selector("#enq-resultat")
        pg.wait_for_selector("#enq-corrige dl div")        # le corrigé décrit l'incident caché
        assert pg.is_disabled("#enq-verifier"), "une fois le corrigé donné, l'enquête est close"
        _capture(pg, "41-incidents-enquete")
        if reel:
            st = _get(f"/api/lab/investigations/{iid}")
            assert st["status"] == "answered" and st["attempts"] == 1
            # le corrigé révélé (/solution) a une autre forme ({incident, mechanism…}) : même affichage
            pg.reload()
            pg.wait_for_selector("#enq-reveler:enabled")
            pg.once("dialog", lambda d: d.accept())
            pg.click("#enq-reveler")
            pg.wait_for_selector("#enq-corrige dl div")
            assert pg.locator("#enq-corrige .lecon").count() == 1
    finally:
        if not reel:
            pg.unroute("**/api/lab/**")
    assert not pg.erreurs, "erreurs JavaScript : " + " | ".join(pg.erreurs[:5])
