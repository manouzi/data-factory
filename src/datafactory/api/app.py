"""Application FastAPI unique de Data Factory (CONTRATS §5).

* `/api/sim/*`, `/api/runs/*` : session vivante et runs (ce paquet) ;
* `/api/platform/*` (A3) et `/api/lab/*` (A2) : inclus **seulement s'ils sont importables** ;
  sinon `/api/modules` l'indique et l'interface affiche « module non disponible » ;
* `/api/shutdown` : arrêt propre du serveur (équivalent de Ctrl+C) ;
* statique : `web/` servi à `/` (le portail est donc à `/portal/`) ; `/reports/` si le dossier existe.

Le serveur n'écoute que sur 127.0.0.1 (voir `datafactory serve`).
"""
from __future__ import annotations

import importlib
import os
import signal
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from ..sim.model import ROOT
from .processes import load_processes
from .routes import SESSION, runs_router, sim_router

WEB = ROOT / "web"
REPORTS = ROOT / "reports"

OPTIONAL = {
    "platform": ("datafactory.platform.api", "/api/platform", "Plateforme data (A3)"),
    "lab": ("datafactory.lab.api", "/api/lab", "Laboratoire d'expériences (A2)"),
}
MODULES: dict[str, dict] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    SESSION.close()   # arrête le fil de lecture continue


app = FastAPI(title="Data Factory", version="0.1.0", lifespan=lifespan,
              description="Entreprise virtuelle Ostral — API locale (127.0.0.1).")


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.client.host if request.client else "127.0.0.1"
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        return JSONResponse({"error": "accès local uniquement"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(sim_router)
app.include_router(runs_router)

for key, (modname, prefix, label) in OPTIONAL.items():
    try:
        mod = importlib.import_module(modname)
        router = getattr(mod, "router")
        app.include_router(router)
        MODULES[key] = {"available": True, "prefix": prefix, "label": label}
    except Exception as exc:  # module absent ou en construction : l'interface le dira
        MODULES[key] = {"available": False, "prefix": prefix, "label": label,
                        "reason": f"{type(exc).__name__}: {exc}"[:240]}


@app.get("/api/modules")
def modules():
    procs = load_processes()
    return {**MODULES, "processes": {"available": procs["source"] == "fichier", "source": procs["source"],
                                     "path": procs["path"], "error": procs.get("error")}}


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/shutdown")
def shutdown():
    """Arrêt propre : met la lecture en pause, puis envoie SIGINT au processus (comme Ctrl+C)."""
    SESSION.pause("arrêt du serveur")

    def _stop():
        SESSION.close()
        os.kill(os.getpid(), signal.SIGINT)

    threading.Timer(0.3, _stop).start()
    return {"ok": True, "message": "Arrêt du serveur en cours. La simulation non sauvegardée est perdue."}


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/index.html")


if REPORTS.exists() and not (WEB / "reports").exists():
    app.mount("/reports", StaticFiles(directory=REPORTS, html=True), name="reports")  # ancien emplacement ; web/reports/ est servi par le montage de web/
if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
