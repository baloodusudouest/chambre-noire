"""Adresses du module Migrer (ancienne Transhumance 0.10.3) dans Chambre noire 1.0.0 (tranche 4, 18/12/2026).

Écran : mêmes adresses que Transhumance, sous `/api/migrer/…` (session de Chambre noire). Encodeur du PC : `/calcul/…`
gardé tel quel (choix du 18/12/2026 : l'image `transhumance:encodeur` reste ; seuls changent l'adresse, port 8100,
et le jeton de son .env : `TRANSHUMANCE_JETON_CALCUL` = `CHAMBRE_NOIRE_JETON_PC`, un seul jeton pour le PC).
Ajouts de la fusion :
- **module coupé** (réglage de Chambre noire « migrer_coupe ») : l'entrée disparaît du rail, les adresses de l'écran
  et du PC répondent 409, les boucles de fond ne font plus rien ;
- **verrou par dossier** commun avec Dater › Pellicule (`app/verrous.py`) : pris pour un lot, une suppression, un
  retour arrière ; un dossier occupé est refusé (409) ou laissé au tour suivant (passage automatique).
Retirés : session, connexion, `/health`, sauvegarde et restauration propres (ceux de Chambre noire font foi),
`/externe/demandes` (Millésime ne demande plus depuis sa 2.18.0).
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import threading
import time

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .. import maison, verrous
from . import video
from .immich import ErreurImmich
from .passage import Refus, Transhumance

log = logging.getLogger("chambre-noire.migrer")

PREFIXE = "/api/migrer"
MODULE = "migrer"
ETAT: dict = {}            # {"t": Transhumance, "coupe": callable, "services": maison.Services, "reconnaissance": dict}

TACHE_AUTO = "passage-auto"
TACHE_LOT = "lot"
TACHE_INVENTAIRE = "inventaire"
TACHE_ENCODEUR = "encodeur-nas"
AUTO_S = 60
ENCODEUR_S = 20
SAS_S = 3600


def t() -> Transhumance:
    return ETAT["t"]


def pret() -> bool:
    return "t" in ETAT


def coupe() -> bool:
    f = ETAT.get("coupe")
    return bool(f and f())


def _abs(chemins):
    return [t().cfg.photos / c for c in chemins]


class Coupe(Exception):
    pass


def installer_erreurs(app) -> None:
    @app.exception_handler(Refus)
    async def _refus(_: Request, exc: Refus):
        return JSONResponse({"detail": str(exc)}, status_code=exc.code)

    @app.exception_handler(ErreurImmich)
    async def _immich(_: Request, exc: ErreurImmich):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.exception_handler(Coupe)
    async def _coupe(_: Request, exc: Coupe):
        return JSONResponse({"detail": "Migrer est coupé (Réglages › Migrer) : rien ne tourne."}, status_code=409)


def declarer_taches() -> None:
    maison.TACHES.declarer(TACHE_AUTO, periode_s=AUTO_S, type="reguliere")
    maison.TACHES.declarer(TACHE_LOT, type="demande")
    maison.TACHES.declarer(TACHE_INVENTAIRE, type="demande")
    maison.TACHES.declarer(TACHE_ENCODEUR, periode_s=ENCODEUR_S, type="reguliere")


# ================================================================ lots et boucles de fond

class _LotInterrompu(Exception):
    pass


def lot_suivi(dossiers: list[str] | None = None, origine: str | None = None, verrou_pris: bool = False) -> None:
    """Un lot suivi dans /health ; verrou du lot passé à migrer qui le rend ; verrous des dossiers rendus à la fin."""
    remis = False
    try:
        with maison.TACHES.tour(TACHE_LOT):
            remis = True
            t().migrer(dossiers, origine=origine, verrou_pris=verrou_pris)
            if t().tache.get("erreur"):
                raise _LotInterrompu(t().tache["erreur"])
    finally:
        if verrou_pris and not remis:
            t().verrou_lot.release()
        verrous.liberer_tout(MODULE)


def boucle_auto(stop: threading.Event) -> None:
    while not stop.wait(AUTO_S):
        if coupe():
            continue
        try:
            tr = t()
            if not tr.verrou_lot.acquire(blocking=False):
                continue
            try:
                with maison.TACHES.tour(TACHE_AUTO):
                    chemin = tr.demande_suivante()
                prets = [chemin] if chemin else (tr.dossiers_a_envoyer() if not tr.tache.get("en_cours") else [])
                if prets:
                    verrous.prendre(_abs(prets), MODULE)     # occupé par Dater › Pellicule : tour suivant
            except verrous.Occupe:
                tr.verrou_lot.release()
                continue
            except BaseException:
                tr.verrou_lot.release()
                raise
            if not prets:
                tr.verrou_lot.release()
                continue
            lot_suivi(prets, origine="Millésime" if chemin else "l'encodage des vidéos", verrou_pris=True)
        except _LotInterrompu:
            pass
        except Exception as exc:  # noqa: BLE001
            log.warning("Passage automatique interrompu : %s", exc)


def boucle_encodeur(stop: threading.Event) -> None:
    tr = t()
    tr.materiel_nas = {**video.essai_vaapi(), "mode": "vaapi"}
    tr.base.noter("Puce vidéo du NAS essayée", {"ok": tr.materiel_nas["ok"], "pilote": tr.materiel_nas.get("pilote")})
    dernier_sas = 0.0
    while not stop.is_set():
        travaille = False
        if not coupe():
            try:
                with maison.TACHES.tour(TACHE_ENCODEUR):
                    if time.monotonic() - dernier_sas > SAS_S:
                        dernier_sas = time.monotonic()
                        tr.vider_sas()
                    travaille = tr.encodeur_nas_tour()
            except Exception as exc:  # noqa: BLE001
                log.warning("Encodeur du NAS : %s", exc)
        if not travaille:
            stop.wait(ENCODEUR_S)


# ================================================================ écran (session)

ecran = APIRouter(prefix=PREFIXE)
ANNUAIRE = maison.Annuaire()


def _actif() -> None:
    if coupe():
        raise Coupe()


def arbre_vu(request: Request) -> dict:
    adresse = ANNUAIRE.adresse("Immich", prive=maison.est_prive(request.headers.get("host", "")))
    return {**t().arbre(), "immich_adresse": adresse}


@ecran.get("/arbre")
def arbre(request: Request):
    _actif()
    return arbre_vu(request)


@ecran.post("/inventaire")
def inventaire(request: Request):
    _actif()
    with maison.TACHES.tour(TACHE_INVENTAIRE):
        t().inventaire()
    return arbre_vu(request)


@ecran.get("/bilan")
def bilan(chemin: str = "."):
    _actif()
    return t().bilan(chemin)


@ecran.get("/reconnaissance")
def reconnaissance():
    _actif()
    r = t().reconnaissance()
    noter_reconnaissance(r)
    return r


@ecran.get("/connexions")
def connexions():
    _actif()
    cfg = t().cfg
    inscriptible = cfg.photos.is_dir() and os.access(cfg.photos, os.W_OK | os.X_OK)
    return {"dossier": {"lisible": cfg.photos.is_dir(), "inscriptible": inscriptible, "exclus": t().exclus()},
            "lecture_seule": cfg.lecture_seule, "lecture_seule_origine": cfg.lecture_seule_origine,
            "journal": [dict(l) for l in t().base.tous("SELECT le, quoi, detail FROM journal ORDER BY id DESC LIMIT 60")]}


@ecran.get("/journal")
def journal(n: int = 200):
    """Pour le journal commun de Réglages : le journal de Migrer (affichage ; les gestes ont leur propre retour
    arrière dans l'écran Migrer : Défaire, Remettre du sas)."""
    return [dict(l) for l in t().base.tous("SELECT id, le, quoi, detail FROM journal ORDER BY id DESC LIMIT ?",
                                           max(1, min(n, 500)))]


@ecran.get("/reglages")
def lire_reglages():
    return t().reglages_tout()


@ecran.put("/reglages")
def changer_reglages(corps: dict = Body(...)):
    try:
        return t().changer_reglages(corps)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@ecran.post("/auto-demandes")
def auto_demandes(request: Request, corps: dict = Body(...)):
    _actif()
    t().regler_auto(bool(corps.get("oui")))
    return arbre_vu(request)


@ecran.post("/demande/oublier")
def oublier_demande(request: Request, corps: dict = Body(...)):
    _actif()
    t().oublier_demande(str(corps.get("chemin", "")))
    return arbre_vu(request)


@ecran.post("/dossier")
def regler_dossier(request: Request, corps: dict = Body(...)):
    _actif()
    chemin = str(corps.get("chemin", ""))
    if not chemin:
        raise HTTPException(422, "Dossier manquant.")
    if t().tache["en_cours"] or t().verrou_lot.locked():
        raise HTTPException(409, "Un lot est en cours : les cases et les albums se changent quand il est fini.")
    t().regler_dossier(chemin, album=corps.get("album"), coche=corps.get("coche"), defaut=bool(corps.get("defaut")),
                       vider=bool(corps.get("vider")))
    return arbre_vu(request)


@ecran.get("/lot")
def lot():
    _actif()
    dossiers = t().a_migrer()
    return {"dossiers": dossiers, **(t().verifier_place(dossiers) if dossiers else {"besoin": 0, "libre": 0, "possible": True})}


@ecran.post("/migrer")
def migrer(corps: dict | None = Body(None)):
    """Lance le passage des dossiers cochés (liste affichée redonnée, sinon 409). Aucune suppression."""
    _actif()
    tr = t()
    tr.exiger_ecriture()
    vus = (corps or {}).get("dossiers")
    if not isinstance(vus, list) or not all(isinstance(d, str) for d in vus):
        raise HTTPException(422, "La liste des dossiers affichés manque : recharge la page.")
    if tr.tache["en_cours"] or not tr.verrou_lot.acquire(blocking=False):
        raise HTTPException(409, "Un lot est déjà en cours.")
    try:
        dossiers = tr.a_migrer()
        if not dossiers:
            raise HTTPException(422, "Aucun dossier coché.")
        if sorted(vus) != dossiers:
            raise HTTPException(409, "Les cases ont changé depuis l'affichage : relis la liste avant de faire passer.")
        if not tr.verifier_place(dossiers)["possible"]:
            raise HTTPException(409, "Pas assez de place libre pour ce lot.")
        verrous.prendre(_abs(dossiers), MODULE)
    except BaseException:
        tr.verrou_lot.release()
        raise
    tr.tache.update(en_cours=True, erreur=None, message="Démarrage…", fait=0, total=0, origine=None, dossiers=len(dossiers))

    def faire():
        try:
            lot_suivi(dossiers, verrou_pris=True)
        except _LotInterrompu:
            pass
        except Exception as exc:  # noqa: BLE001
            tr.tache.update(en_cours=False, erreur=str(exc))
    threading.Thread(target=faire, daemon=True, name="lot").start()
    return tr.tache


@ecran.post("/accepter")
def accepter(corps: dict = Body(...)):
    _actif()
    t().accepter(str(corps.get("ancien", "")), bool(corps.get("oui", True)))
    return {"ok": True}


def _sous_verrou(chemin: str, geste):
    verrous.prendre(_abs([chemin]), MODULE)
    try:
        return geste()
    finally:
        verrous.liberer(_abs([chemin]), MODULE)


@ecran.post("/supprimer")
def supprimer(corps: dict = Body(...)):
    """Supprime les originaux prouvés copiés sous ce dossier ; le nombre attendu doit être redonné."""
    _actif()
    chemin = str(corps.get("chemin", ""))
    tr = t()
    tr.exiger_ecriture()
    attendu = tr.bilan(chemin)["a_supprimer"]
    if not chemin or corps.get("nombre") != attendu:
        raise HTTPException(409, "Le bilan a changé depuis l'affichage : relis-le avant de supprimer.")
    return _sous_verrou(chemin, lambda: tr.supprimer(chemin))


@ecran.get("/suppression")
def suppression():
    return t().suppression


@ecran.post("/defaire")
def defaire(corps: dict = Body(...)):
    _actif()
    chemin = str(corps.get("chemin", ""))
    return _sous_verrou(chemin, lambda: t().defaire(chemin))


@ecran.get("/encodage")
def encodage():
    _actif()
    return t().etat_encodage()


@ecran.post("/sas/remettre")
def remettre(corps: dict = Body(...)):
    _actif()
    return t().remettre(str(corps.get("ancien", "")))


# ================================================================ encodeur du PC (jeton CHAMBRE_NOIRE_JETON_PC)

pc = APIRouter(prefix="/calcul")


def jeton_pc() -> str:
    return os.environ.get("CHAMBRE_NOIRE_JETON_PC", "").strip()


def porte(request: Request) -> JSONResponse | None:
    """Garde de /calcul/… (appelée par la garde de Chambre noire). Jeton vide : 404 ; faux : 401 ; coupé : 409."""
    attendu = jeton_pc()
    if not attendu:
        return JSONResponse({"detail": "Adresse fermée."}, status_code=404)
    propose = maison.jeton_propose(request.headers)
    if not propose or not hmac.compare_digest(propose.encode(), attendu.encode()):
        return JSONResponse({"detail": "Jeton manquant ou invalide."}, status_code=401)
    if not pret() or coupe():
        return JSONResponse({"detail": "Migrer est coupé : pas de vidéo à encoder."}, status_code=409)
    return None


@pc.post("/signal")
def calcul_signal(corps: dict | None = Body(None)):
    t().pc_vu((corps or {}).get("machine", ""))
    return {"ok": True}


@pc.post("/prendre")
def calcul_prendre(corps: dict | None = Body(None)):
    tr = t()
    tr.pc_vu((corps or {}).get("machine", ""))
    job = tr.prendre("pc", (corps or {}).get("machine", ""), ("encode",))
    return job if job else Response(status_code=204)


@pc.get("/fichier/{ident}")
def calcul_fichier(ident: int):
    f = t().fichier_a_encoder(ident, "pc")
    if not f.is_file():
        raise HTTPException(404, "L'original n'est plus dans le dossier.")
    return FileResponse(f, media_type="application/octet-stream", filename=f.name)


@pc.post("/vie/{ident}")
def calcul_vie(ident: int, corps: dict | None = Body(None)):
    t().pc_vu((corps or {}).get("machine", ""))
    return {"continuer": t().vie(ident, (corps or {}).get("avance"), "pc")}


@pc.post("/rendre/{ident}")
async def calcul_rendre(ident: int, request: Request, nom: str = "video.mp4", grossi: bool = False, leger: bool = False):
    tr = t()
    tr._encodage(ident, "pc")
    cible = tr.chemin_produit(ident, nom)
    cible.parent.mkdir(parents=True, exist_ok=True)
    temp = cible.with_name(cible.name + ".part")
    try:
        with temp.open("wb") as f:
            async for bloc in request.stream():
                f.write(bloc)
        os.replace(temp, cible)
    finally:
        temp.unlink(missing_ok=True)
    tr.pc_vu()
    await asyncio.to_thread(tr.finir, ident, cible, {"grossi": grossi, "leger": leger, "materiel": "processeur du PC"}, "pc")
    return {"ok": True}


@pc.post("/erreur/{ident}")
def calcul_erreur(ident: int, corps: dict | None = Body(None)):
    t().echouer(ident, str((corps or {}).get("message", "erreur sans message"))[:400], "pc")
    return {"ok": True}


# ================================================================ À traiter, /health, Connexion

def tuiles_a_traiter() -> list[dict]:
    """Contrat 4 : ce qui attend une décision dans Migrer (lu dans la base, sans appel à Immich) : dossiers dont des
    copies sont prouvées et dont les originaux attendent ton clic « Supprimer », écarts pas encore acceptés."""
    tr = t()
    prets = tr.base.un("SELECT COUNT(DISTINCT dossier) AS n FROM photos WHERE etat = 'prete'")
    return [{"id": "migrer-a-supprimer", "nom": "Dossiers prêts à supprimer", "nombre": prets["n"] if prets else 0},
            {"id": "migrer-ecarts", "nom": "Écarts de migration", "nombre": _ecarts()}]


def _ecarts() -> int:
    r = t().base.un("SELECT COUNT(*) AS n FROM photos WHERE etat = 'ecart' AND accepte = 0")
    return r["n"] if r else 0


def nombres_sante() -> dict:
    return {"migrer_ecarts": _ecarts(), "migrer_en_cours": bool(t().tache.get("en_cours")), "migrer_coupe": coupe()}


def _verdict(r: dict | None) -> str:
    if not r:
        return "Pas encore lu."
    if not r.get("lisible"):
        return "Réglages d'Immich illisibles"
    if not r.get("active"):
        return "Reconnaissance désactivée dans Immich"
    if r.get("utilisee") is None:
        return "Aucun service de reconnaissance ne répond"
    return ("Le PC fait la reconnaissance" if r.get("sur_pc")
            else "Le NAS fait la reconnaissance (le PC ne répond pas ou n'est pas déclaré)")


def _resultat_reconnaissance(r: dict) -> tuple[bool, str]:
    reste = sum(f.get("attente", 0) + f.get("en_cours", 0) for f in r.get("files") or [])
    phrase = _verdict(r) + (f" · {reste} tâche(s) de reconnaissance en attente" if r.get("files") else "")
    if r.get("lisible") is False and r.get("raison"):
        phrase += " : " + r["raison"]
    return bool(r.get("lisible") and r.get("active") and r.get("sur_pc")), phrase


def noter_reconnaissance(r: dict) -> None:
    ETAT["reconnaissance"] = r
    if "services" in ETAT:
        ETAT["services"].noter("reconnaissance", *_resultat_reconnaissance(r))


def essai_reconnaissance():
    r = t().reconnaissance()
    ETAT["reconnaissance"] = r
    return _resultat_reconnaissance(r)


def guide_reconnaissance() -> dict:
    r = ETAT.get("reconnaissance")
    reglages = []
    if not r:
        reglages.append({"nom": "Adresses de reconnaissance", "valeur": "pas encore lues : Vérifier"})
    elif not r.get("lisible"):
        reglages.append({"nom": "Réglages d'Immich", "valeur": r.get("raison") or "illisibles"})
    else:
        reglages.append({"nom": "Reconnaissance dans Immich", "valeur": "activée" if r.get("active") else "désactivée"})
        for i, a in enumerate(r.get("adresses") or []):
            etat = (("répond : c'est lui qui travaille" if i == r.get("utilisee") else "répond, en secours")
                    if a.get("repond") else "ne répond pas")
            reglages.append({"nom": f"{i + 1}. {'NAS' if a.get('nas') else 'PC'}", "valeur": f"{a.get('adresse')} · {etat}"})
    return {"reglages": reglages,
            "allumer": ["Allumer le PC et ouvrir Docker Desktop : le conteneur immich_ml_pc redémarre tout seul.",
                        "PC éteint : Immich retombe tout seul sur le NAS, plus lent."],
            "pannes": [{"signe": "« Réglages d'Immich illisibles »",
                        "faire": ["La seconde clé (CHAMBRE_NOIRE_IMMICH_CLE_MIGRER) doit être celle d'un compte "
                                  "administrateur, avec la permission « systemConfig.read »."], "commandes": []}],
            "note": "Chambre noire ne change rien aux réglages d'Immich. Jamais essayé sur la vraie installation."}


def essai_encodeur():
    e = t().etat_encodage()
    p = e["pc"]
    if not jeton_pc():
        return False, "CHAMBRE_NOIRE_JETON_PC n'est pas posé : la porte de l'encodeur est fermée."
    if p["actif"]:
        return True, f"Le PC ({p['machine'] or 'sans nom'}) est là · {e['file']['attente']} vidéo(s) en attente."
    nas = "la puce vidéo du NAS encode à sa place" if e["nas"]["ok"] else "le NAS ne peut pas réencoder : les vidéos attendent le PC"
    return False, ("Le PC n'a jamais fait signe" if not p["vu_le"] else
                   f"Le PC n'a pas fait signe depuis le {p['vu_le'][:16].replace('T', ' ')}") + f" ; {nas}."


def guide_encodeur() -> dict | None:
    if not pret():
        return None
    e = t().etat_encodage()
    return {
        "reglages": [
            {"nom": "Porte de l'encodeur", "valeur": "ouverte (CHAMBRE_NOIRE_JETON_PC posé)" if jeton_pc() else "fermée : CHAMBRE_NOIRE_JETON_PC absent"},
            {"nom": "PC", "valeur": (f"{e['pc']['machine'] or 'sans nom'}, vu le {e['pc']['vu_le']}" if e["pc"]["vu_le"] else "jamais vu")},
            {"nom": "Puce vidéo du NAS", "valeur": (f"prête (pilote {e['nas']['pilote']})" if e["nas"]["ok"] else (e["nas"]["raison"] or "pas prête"))},
            {"nom": "File", "valeur": f"{e['file']['attente']} en attente · {e['file']['pris']} en cours · {e['file']['faits']} faites · {e['file']['erreurs']} en erreur"},
        ],
        "allumer": ["Allumer le PC et ouvrir Docker Desktop : le conteneur transhumance_encodeur redémarre tout seul et "
                    "demande une vidéo toutes les minutes.",
                    "PC éteint : la puce vidéo du NAS réencode à sa place si elle a réussi son essai ; sinon les vidéos attendent."],
        "pannes": [{"signe": "« Jeton manquant ou invalide » dans le journal de l'encodeur",
                    "faire": ["Dans le .env du PC : TRANSHUMANCE_JETON_CALCUL = la valeur de CHAMBRE_NOIRE_JETON_PC (stack), "
                              "TRANSHUMANCE_URL = l'adresse de Chambre noire, port 8100."], "commandes": []}],
        "une_fois": [{"texte": "Dans le dossier de l'encodeur sur le PC, avec Docker Desktop ouvert :",
                      "commande": "docker compose -f encodeur.yml up -d"}],
        "terminal": "Les commandes se tapent dans PowerShell sur le PC.",
        "note": "Image de l'encodeur de Transhumance gardée (choix du 18/12/2026). Jamais essayé sur la vraie installation.",
    }


def essai_immich_migrer():
    if not t().cfg.immich_cle:
        return False, "Seconde clé absente (CHAMBRE_NOIRE_IMMICH_CLE_MIGRER) : Migrer ne peut ni lire ni écrire."
    im = t().immich()
    try:
        v, place = im.version(), im.place_libre()
    finally:
        im.fermer()
    return True, f"Seconde clé acceptée · Immich {v} · {place / 1024 ** 3:.1f} Go libres.".replace(".", ",")


def ajouter_fiches(services: maison.Services) -> None:
    ETAT["services"] = services
    services.ajouter(
        "immich-migrer", "Immich (clé de Migrer)",
        lit="Migrer y lit la bibliothèque externe (le dossier des photos vu par Immich).",
        ecrit="Il y envoie les copies, y reporte albums, tags et visages, puis, sur ton clic, retire les anciennes "
              "entrées. Clé à part, réservée à Migrer (suppression).",
        regle=lambda: pret() and bool(t().cfg.immich_cle), reglage="CHAMBRE_NOIRE_IMMICH_CLE_MIGRER",
        essai=essai_immich_migrer)
    services.ajouter(
        "reconnaissance", "Reconnaissance d'Immich (PC ou NAS)",
        lit="Qui fait la reconnaissance d'Immich — le PC ou le NAS ? Relu toutes les dix secondes par l'écran Migrer.",
        ecrit="Rien.",
        regle=lambda: pret() and bool(t().cfg.immich_cle), reglage="CHAMBRE_NOIRE_IMMICH_CLE_MIGRER",
        essai=essai_reconnaissance, guide=guide_reconnaissance)
    services.ajouter(
        "encodeur-pc", "Encodeur du PC (vidéos)",
        lit="L'encodeur du PC vient chercher les vidéos à réencoder, une à la fois, et renvoie un MP4.",
        ecrit="Rien chez lui : le MP4 est rangé dans le dossier de Chambre noire, puis envoyé à Immich par Migrer.",
        regle=lambda: bool(jeton_pc()), reglage="CHAMBRE_NOIRE_JETON_PC",
        essai=essai_encodeur, guide=guide_encodeur)
