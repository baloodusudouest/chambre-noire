"""Adresses du module Dater › Pellicule (ancienne Éphéméride 3.5.0) dans Chambre noire 1.0.0 (tranche 3, 17/12/2026).

Mêmes adresses qu'Éphéméride, sous `/api/dater-pellicule/…` (session de Chambre noire). Les fonctions qui lisent et
écrivent les fichiers (`etat`, `dates`, `exif`, `immich`, `analyse`, `actions`) sont recopiées telles quelles.
Ajouts de la fusion :
- verrou par dossier commun avec Migrer (`app/verrous.py`) : pris avant une analyse, des corrections, un
  réalignement ou un renommage, rendu à la fin de la tâche ;
- `GET /journal` : les lignes de `corrections.csv` pour le journal commun de Réglages, **sans Annuler** (porte 2 :
  pas d'Annuler sur les dates de fichiers ; la copie d'avant date reste dans `originaux-avant-date/`).
Retirés (ceux de Chambre noire font foi) : session, connexion, `/health`, sauvegarde et restauration propres.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .. import maison, verrous
from . import actions as C
from . import analyse as A
from . import etat as E
from . import immich as I
from . import reglages as R

PREFIXE = "/api/dater-pellicule"
MODULE = "dater_pellicule"
ecran = APIRouter(prefix=PREFIXE)


def declarer_taches() -> None:
    for nom in (A.TACHE_ANALYSE, C.TACHE_CORRECTIONS, C.TACHE_REALIGNEMENT):
        maison.TACHES.declarer(nom, type="demande")


def demarrer(apres_tache) -> None:
    """Au démarrage de Chambre noire, après `R.configurer()` : état relu, reprises notées, tâches déclarées.
    `apres_tache` : appelé à la fin de chaque tâche (l'Anneau relit l'À traiter) ; les verrous du module sont rendus."""
    if not E.STATE.get("items"):          # un redémarrage du cycle (tests) ne remplace pas l'état déjà en mémoire
        E.load_results()
    E.load_corrected()
    E.load_validated()
    for k in list(R.USAGE.repris):
        E.noter_journal([dt.datetime.now().isoformat(timespec="seconds"), "", "", "réglages", "", "réglage",
                         f"réglage {k} repris de la variable {R.ANCIENNES_VARIABLES[k]} : {R.USAGE.get(k)}"])
    R.USAGE.repris.clear()
    declarer_taches()

    def fin():
        verrous.liberer_tout(MODULE)
        if apres_tache:
            apres_tache()
    E.APRES_TACHE = fin


def installer_erreurs(app) -> None:
    @app.exception_handler(E.LectureSeule)
    async def _lecture_seule(_: Request, exc: E.LectureSeule):
        return JSONResponse({"detail": str(exc) or "Mode lecture seule : rien n'est écrit."}, status_code=409)

    @app.exception_handler(C.Refus)
    async def _refus(_: Request, exc: C.Refus):
        return JSONResponse({"detail": str(exc)}, status_code=exc.statut)

    @app.exception_handler(verrous.Occupe)
    async def _occupe(_: Request, exc: verrous.Occupe):
        return JSONResponse({"detail": str(exc)}, status_code=409)


def _prendre(dossiers) -> None:
    """Verrou par dossier ; rendu à la fin de la tâche (E.APRES_TACHE), ou tout de suite si elle ne part pas."""
    verrous.prendre(dossiers, MODULE)


def _lancer(dossiers, lancer):
    _prendre(dossiers)
    try:
        return lancer()
    except Exception:
        verrous.liberer_tout(MODULE)
        raise


# ================================================================ travail (adresses d'Éphéméride)

@ecran.get("/etat")
def etat():
    return C.etat_complet()


@ecran.get("/progression")
def progression():
    return C.progression()


@ecran.post("/analyse")
def analyse(corps: dict = Body(default={})):
    # l'analyse peut réécrire un JPEG abîmé ou ranger un doublon : tout le dossier analysé est pris
    return {"ok": True, "mode": _lancer([R.SCAN_DIR], lambda: C.lancer_analyse(corps.get("mode", "tout")))}


@ecran.post("/corriger")
def corriger(corps: dict = Body(...)):
    """corps : {"photos": [{"id": …, "date": "AAAA-MM-JJTHH:MM:SS"}, …]}"""
    choix = [(str(p.get("id", "")), str(p.get("date", ""))) for p in corps.get("photos") or [] if isinstance(p, dict)]
    dossiers = {Path(E.ITEMS[i]["path"]).parent for i, _ in choix if i in E.ITEMS}
    return {"ok": True, "n": _lancer(dossiers, lambda: C.lancer_corrections(choix))}


@ecran.post("/realigner")
def realigner():
    dossiers = {Path(p).parent for p in C.videos_a_realigner()}
    return {"ok": True, "n": _lancer(dossiers, C.lancer_realignement)}


@ecran.post("/valider")
def valider(corps: dict = Body(...)):
    return {"ok": True, "n": C.valider_dossier(str(corps.get("folder", "")))}


@ecran.post("/renommer")
def renommer(corps: dict = Body(...)):
    ancien = str(corps.get("folder", ""))
    nouveau = str(corps.get("nouveau") or "")
    dossiers = [R.SCAN_DIR / ancien, R.SCAN_DIR / nouveau.strip().strip("/")]
    _prendre(dossiers)
    try:
        C.renommer_dossier(ancien, nouveau)       # déplace, puis relance une analyse (rend ses verrous à la fin)
    finally:
        with E.LOCK:
            en_cours = E.STATE.get("running")
        if not en_cours:
            verrous.liberer_tout(MODULE)
    return {"ok": True}


@ecran.get("/miniature/{item_id}")
def miniature(item_id: str):
    item = E.ITEMS.get(item_id) or next((r for r in list(E.CORRECTED.values()) if r["id"] == item_id), None)
    if item is None:
        raise HTTPException(404, "photo inconnue")
    cache = R.THUMBS / f"{item_id}.jpg"
    if not cache.exists():
        I.make_thumb(item, cache)
    if cache.exists() and cache.stat().st_size > 0:
        return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
    return Response(I.PLACEHOLDER, media_type="image/svg+xml")


@ecran.get("/journal.csv")
def journal_csv():
    if not R.LOG_FILE.exists():
        raise HTTPException(404, "aucune correction écrite pour l'instant")
    return FileResponse(R.LOG_FILE, media_type="text/csv", filename="corrections.csv")


COLONNES = ("quand", "fichier", "avant", "source", "apres", "statut", "message")


def lignes_journal(n: int = 200) -> list[dict]:
    """Les dernières lignes de corrections.csv, de la plus récente à la plus ancienne (affichage seulement)."""
    if not R.LOG_FILE.exists():
        return []
    with open(R.LOG_FILE, encoding="utf-8", newline="") as f:
        lignes = [l for l in csv.reader(f, delimiter=";") if l and l[0] != "horodatage"]
    sortie = []
    for i, l in enumerate(lignes):
        d = dict(zip(COLONNES, l + [""] * (len(COLONNES) - len(l))))
        d["id"] = i
        d["nom"] = Path(d["fichier"]).name if d["fichier"] else ""
        d.pop("fichier")                          # jamais le chemin complet à l'écran
        sortie.append(d)
    return sortie[::-1][:n]


@ecran.get("/journal")
def journal():
    return lignes_journal()


# ================================================================ réglages d'usage

def vue_reglages() -> dict:
    return {"reglages": R.USAGE.tout(),
            "fixes": {"lecture_seule": R.LECTURE_SEULE, "lecture_seule_origine": R.ORIGINE_LECTURE_SEULE,
                      "originaux_gardes": bool(R.ORIGINALS_DIR), "dossier_present": R.SCAN_DIR.is_dir()},
            "tolerance_max": R.TOLERANCE_MAX}


def sans_tache() -> None:
    with E.LOCK:
        if E.STATE.get("running"):
            raise HTTPException(409, "Une tâche est en cours : changer les réglages à la fin.")


def journal_reglages(origine: str, avant: dict, apres: dict) -> None:
    changes = [f"{k} : {avant.get(k)!r} → {apres.get(k)!r}" for k in apres if avant.get(k) != apres.get(k)]
    if changes:
        E.noter_journal([dt.datetime.now().isoformat(timespec="seconds"), "", "", "réglages", "", "réglage",
                         f"{origine} : " + ", ".join(changes)])


def changer_reglages_verifies(valeurs: dict, origine: str) -> dict:
    """Pour l'écran et pour la restauration de Chambre noire : vérifie tout, ou rien n'est changé (ValueError)."""
    sans_tache()
    avant = R.USAGE.tout()
    apres = R.changer(valeurs)
    journal_reglages(origine, avant, apres)
    return apres


@ecran.get("/reglages")
def lire_reglages():
    return vue_reglages()


@ecran.put("/reglages")
def changer_reglages(corps: dict = Body(...)):
    try:
        changer_reglages_verifies(corps, "Réglages")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return vue_reglages()


# ================================================================ À traiter, /health, Connexion

def tuiles_a_traiter() -> list[dict]:
    """Contrat 4 : tuiles d'Éphéméride, ids préfixés « pellicule- » (uniques dans Chambre noire)."""
    return [{**t, "id": "pellicule-" + t["id"]} for t in C.tuiles_a_traiter()]


def nombres_sante() -> dict:
    with E.LOCK:
        a_traiter = sum(1 for it in E.STATE["items"] if not (it.get("result") or {}).get("ok"))
        en_cours = bool(E.STATE.get("running"))
    return {"pellicule_a_traiter": a_traiter, "pellicule_en_cours": en_cours}


def essai_dossier():
    """Le dossier des photos : présent, lisible, inscriptible par Chambre noire (rien n'est écrit)."""
    d = R.SCAN_DIR
    if not d.is_dir():
        return False, f"Dossier « {d.name} » introuvable dans le dossier des photos (montage {R.LOCAL_ROOT} ?)."
    ecrit = os.access(d, os.W_OK)
    n = sum(1 for _ in d.iterdir())
    return True, (f"Dossier « {d.name} » présent, {n} élément{'s' if n > 1 else ''} au premier niveau ; "
                  + ("inscriptible." if ecrit else "PAS inscriptible par Chambre noire : les corrections échoueront."))


def ajouter_fiches(services: maison.Services) -> None:
    services.ajouter(
        "dossier-photos", "Dossier des photos",
        lit="Les dates des fichiers de la Pellicule (exiftool), pour Dater › Pellicule.",
        ecrit="À ta demande seulement : la date d'une photo ou d'une vidéo (copie gardée avant la première écriture), "
              "le renommage d'un dossier, la conversion en MP4 des vidéos qui ne prennent pas de date.",
        regle=lambda: True, reglage="montage du dossier des photos sur CHAMBRE_NOIRE_PHOTOS (/photos)",
        essai=essai_dossier)
