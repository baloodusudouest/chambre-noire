"""Adresses du module Dater › Scans (ancien Millésime 2.18.1), dans Chambre noire 1.0.0 (tranche 2, 17/12/2026).

Les adresses de l'écran passent sous `/api/dater-scans/…` (mêmes chemins que Millésime après ce préfixe). Deux
groupes gardent leur chemin d'origine pour que les autres n'aient rien à changer que l'adresse de l'appli :
- `/api/calcul/…` : le client du PC (image `millesime:calcul` gardée, choix du 17/12/2026 ; seuls changent dans son
  .env l'adresse, port 8100, et le jeton, `CHAMBRE_NOIRE_JETON_PC`) ;
- `/api/etat` : carnet (jeton commun `MAISON_JETON`).
Retirés de Millésime : `/ha/etat` (Home Assistant ne lit plus rien), session, connexion, `/health`, sauvegarde et
restauration (ceux de Chambre noire font foi ; les réglages du module voyagent dans la même sauvegarde).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .. import maison
from . import estimation as est
from .immich import ErreurImmich, LectureSeule
from .service import ACTIONS_REGLAGES, CONTRAT_SILLAGE, ErreurMillesime, Millesime, date_saisie

log = logging.getLogger("chambre-noire.dater-scans")

PREFIXE = "/api/dater-scans"
ETAT: dict = {}                       # {"m": Millesime, "services": maison.Services}
IMG = {"Cache-Control": "private, max-age=86400"}

TACHE_SYNCHRO = "synchro-immich"            # relecture régulière d'Immich (intervalle : Réglages › Dater › Scans)
TACHE_SILLAGE = "lecture-sillage"           # lecture des dates signalées par les invités chez Sillage
TACHE_SYNCHRO_COMPLETE = "synchro-complete"  # bouton « Synchroniser » (à la demande)
SILLAGE_MINUTES = 15


def m() -> Millesime:
    return ETAT["m"]


def pret() -> bool:
    return "m" in ETAT


def noter_service(sid: str, ok: bool, texte: str | None) -> None:
    if "services" in ETAT:
        ETAT["services"].noter(sid, ok, texte)


# ================================================================ boucles de fond (lancées par main.cycle)

def _periode_synchro() -> int:
    return max(5, m().synchro_minutes) * 60


def boucle_synchro(stop: threading.Event):
    while not stop.is_set():
        maison.TACHES.declarer(TACHE_SYNCHRO, periode_s=_periode_synchro(), type="reguliere")
        try:
            with maison.TACHES.tour(TACHE_SYNCHRO):
                m().synchroniser()
        except ErreurMillesime:
            pass
        except Exception as e:  # noqa: BLE001
            log.warning("Synchronisation en échec : %s", e)
        debut = time.monotonic()
        while not stop.is_set():
            reste = max(5, m().synchro_minutes) * 60 - (time.monotonic() - debut)
            if reste <= 0:
                break
            m().reveil.wait(reste)
            m().reveil.clear()


class _SillageMuet(Exception):
    """Sillage n'a pas répondu (déjà noté par lire_sillage dans « sillage_erreur »)."""


def _phrase_sillage(etat: dict) -> str:
    lu = (etat.get("lu") or {})
    n, attente = lu.get("avis", 0), etat.get("a_confirmer") or 0
    return (f"{n} date{'s' if n > 1 else ''} proposée{'s' if n > 1 else ''} par les invités à la dernière lecture"
            + (f" ; {attente} photo{'s' if attente > 1 else ''} traitée{'s' if attente > 1 else ''} à confirmer chez Sillage." if attente else "."))


def _lire_sillage_suivi() -> None:
    with maison.TACHES.tour(TACHE_SILLAGE):
        etat = m().lire_sillage()
        if etat and etat.get("erreur"):
            noter_service("sillage", False, (etat["erreur"] or {}).get("detail"))
            raise _SillageMuet((etat["erreur"] or {}).get("detail") or "Sillage ne répond pas")
        if etat:
            noter_service("sillage", True, _phrase_sillage(etat))


def boucle_sillage(stop: threading.Event):
    while not stop.is_set():
        try:
            _lire_sillage_suivi()
        except _SillageMuet:
            pass
        except Exception as e:  # noqa: BLE001
            log.warning("Lecture de Sillage en échec : %s", e)
        stop.wait(SILLAGE_MINUTES * 60)


def declarer_taches() -> None:
    maison.TACHES.declarer(TACHE_SYNCHRO, periode_s=_periode_synchro(), type="reguliere")
    maison.TACHES.declarer(TACHE_SILLAGE, periode_s=SILLAGE_MINUTES * 60, type="reguliere")
    maison.TACHES.declarer(TACHE_SYNCHRO_COMPLETE, type="demande")


# ================================================================ erreurs et écriture

def ecriture() -> None:
    """En tête de toute route qui écrit dans Immich : refus net en lecture seule, avant toute trace au journal."""
    if m().cfg.lecture_seule:
        quelle = ("MAISON_LECTURE_SEULE, toute la maison" if m().cfg.lecture_seule_origine == "maison"
                  else "CHAMBRE_NOIRE_LECTURE_SEULE")
        raise LectureSeule(f"Mode lecture seule ({quelle}) : rien n'est écrit dans Immich.")


def installer_erreurs(app) -> None:
    @app.exception_handler(ErreurMillesime)
    async def _erreur(_: Request, exc: ErreurMillesime):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(LectureSeule)
    async def _erreur_lecture_seule(_: Request, exc: LectureSeule):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ErreurImmich)
    async def _erreur_immich(_: Request, exc: ErreurImmich):
        return JSONResponse({"detail": str(exc)}, status_code=502)


ANNUAIRE = maison.Annuaire()


def adresse_immich(request: Request) -> str:
    return ANNUAIRE.adresse("Immich", prive=maison.est_prive(request.headers.get("host", "")), repli="")


# ================================================================ nombres (À traiter, /health)

_GARDE: dict = {}


def nombres_sante() -> dict:
    """Pour /health (gardé 60 s) : total à traiter du module et reçues des invités, des nombres seulement."""
    garde = _GARDE.get("sante")
    if not garde or time.monotonic() - garde[0] > 60:
        c = m().accueil()["compteurs"]
        total = c["a_dater"] + c["a_trancher"] + c["a_nommer"] + c["suspects"] + c["recues_invites"]
        garde = (time.monotonic(), {"scans_a_traiter": total, "recues_invites": c["recues_invites"]})
        _GARDE["sante"] = garde
    return garde[1]


def tuiles_a_traiter() -> list[dict]:
    """Contrat 4 : tuiles du module qui attendent une décision (même calcul que l'écran, /api/dater-scans/accueil).
    Ids repris de Millésime (préfixés « scans- » : uniques dans Chambre noire)."""
    c = m().accueil()["compteurs"]
    return [
        {"id": "scans-dater", "nom": "Scans à dater", "nombre": c["a_dater"]},
        {"id": "scans-datables", "nom": "Datables par le nom", "nombre": c["datables"]},
        {"id": "scans-trancher", "nom": "À trancher", "nombre": c["a_trancher"]},
        {"id": "scans-nommer", "nom": "Visages à nommer", "nombre": c["a_nommer"]},
        {"id": "scans-verifier", "nom": "À vérifier", "nombre": c["suspects"]},
        {"id": "scans-recues", "nom": "Reçues des invités", "nombre": c["recues_invites"]},
    ]


# ================================================================ portes à jeton (appelée par la garde de main)

def jeton_bearer(entete: str | None, attendu: str) -> bool:
    import hmac
    if not attendu:
        return False
    return hmac.compare_digest((entete or "").encode(), f"Bearer {attendu}".encode())


def porte(chemin: str, request: Request) -> JSONResponse | None:
    """Garde des deux adresses lues par des programmes. None : laisser passer ; sinon la réponse de refus.
    Rend aussi None pour toute autre adresse (la garde de Chambre noire exige alors la session)."""
    if chemin.startswith("/api/calcul/"):
        if not pret() or not jeton_bearer(request.headers.get("authorization"), m().cfg.jeton_calcul):
            return JSONResponse({"detail": "Jeton de calcul manquant ou invalide."}, status_code=401)
    elif chemin == "/api/etat":
        if not maison.jeton_valide(maison.jeton_propose(request.headers), maison.jetons()):
            return JSONResponse({"detail": "Jeton manquant ou invalide."}, status_code=401)
    return None


ADRESSES_A_JETON = ("/api/calcul/", "/api/etat")


def a_jeton(chemin: str) -> bool:
    return chemin == "/api/etat" or chemin.startswith("/api/calcul/")


# ================================================================ écran (session)

ecran = APIRouter(prefix=PREFIXE)


@ecran.get("/accueil")
def accueil():
    return m().accueil()


@ecran.get("/pc")
def etat_pc():
    return m().etat_pc()


@ecran.post("/synchroniser")
def synchroniser():
    with maison.TACHES.tour(TACHE_SYNCHRO_COMPLETE):
        try:
            bilan = m().synchroniser(complete=True)
        except ErreurImmich as e:
            noter_service("immich", False, maison.message_erreur(e))
            raise
    noter_service("immich", True, f"Relu : {bilan.get('scans', 0)} scans, {bilan.get('visages', 0)} visages.")
    return bilan


@ecran.post("/datables/dater")
def dater_datables(corps: dict = Body(default={})):
    ecriture()
    lot = str(corps.get("lot") or "")[:40] or datetime.now().strftime("nom-%Y%m%d-%H%M%S")
    groupe = str(corps["groupe"]) if corps.get("groupe") else None
    groupes = {str(k): (str(v) if v else None) for k, v in (corps.get("groupes") or {}).items()} or None
    return m().dater_par_nom(lot, min(max(int(corps.get("n") or 100), 1), 200), groupe, groupes)


@ecran.get("/datables/date")
def date_tapee(saisie: str):
    return {"date": date_saisie(saisie)}


@ecran.get("/datables/groupes")
def groupes_datables():
    return m().groupes_datables()


@ecran.get("/datables/photos")
def photos_datables(cle: str):
    return m().photos_groupe(cle)


@ecran.get("/vignette/{asset_id}")
def vignette(asset_id: str):
    return Response(m().vignette(asset_id), media_type="image/jpeg", headers=IMG)


@ecran.post("/lots/{lot}/annuler")
def annuler_lot(lot: str):
    ecriture()
    return m().annuler_lot(lot)


@ecran.get("/scans")
def scans(statut: str = "a_dater"):
    if statut not in ("a_dater", "a_trancher", "a_analyser", "validee", "plusieurs", "datables"):
        raise HTTPException(400, "Statut inconnu.")
    return m().liste(statut)


@ecran.get("/scans/{asset_id}")
def scan(asset_id: str, request: Request):
    return m().scan(asset_id, lien_immich=adresse_immich(request))


@ecran.post("/scans/{asset_id}/valider")
def valider(asset_id: str, corps: dict = Body(...)):
    ecriture()
    return m().valider(asset_id, corps.get("annee"), corps.get("marge", 1))


@ecran.post("/scans/{asset_id}/garder")
def garder_date(asset_id: str, corps: dict = Body(...)):
    laquelle = str(corps.get("laquelle", ""))
    if laquelle in ("nom", "dossier"):
        ecriture()
    return m().garder_date(asset_id, laquelle)


@ecran.post("/scans/{asset_id}/actualiser")
def actualiser(asset_id: str):
    return m().actualiser_scan(asset_id)


@ecran.post("/scans/{asset_id}/visages/{face_id}/detacher")
def detacher(asset_id: str, face_id: str):
    ecriture()
    return m().detacher_visage(asset_id, face_id)


@ecran.post("/scans/{asset_id}/plusieurs")
def plusieurs(asset_id: str):
    return m().plusieurs_annees(asset_id)


@ecran.get("/recues")
def recues():
    return m().recues()


@ecran.post("/recues/relire")
def relire_recues():
    m().lire_sillage()
    return m().recues()


@ecran.post("/recues/tout-accepter")
def tout_accepter_recues():
    ecriture()
    return m().tout_accepter()


@ecran.post("/recues/{asset_id}/{geste}")
def geste_recues(asset_id: str, geste: str, corps: dict = Body(default={})):
    if geste not in ("accepter", "corriger", "ecarter"):
        raise HTTPException(404, "Geste inconnu.")
    ecriture()
    return m().traiter_avis(asset_id, geste, corps.get("annee"))


@ecran.get("/sources")
def sources(choix: bool = False):
    return m().sources(avec_choix=choix)


@ecran.post("/sources")
def ajouter_sources(corps: dict = Body(...)):
    refs = corps.get("refs")
    return m().ajouter_sources(str(corps.get("sorte", "")), [str(r) for r in refs] if isinstance(refs, list) else [])


@ecran.post("/sources/retirer")
def retirer_source(corps: dict = Body(...)):
    return m().retirer_source(str(corps.get("cle", "")))


@ecran.post("/libelles")
def ajouter_libelle(corps: dict = Body(...)):
    return m().ajouter_libelle(str(corps.get("libelle", "")), str(corps.get("album_non_datees", "")))


@ecran.post("/libelles/retirer")
def retirer_libelle(corps: dict = Body(...)):
    return m().retirer_libelle(str(corps.get("libelle", "")))


@ecran.post("/reglages/albums")
def regler_albums(corps: dict = Body(...)):
    return m().regler_albums(str(corps.get("non_datees", "")), str(corps.get("modele", "")))


@ecran.get("/reglages")
def lire_reglages():
    return {"reglages": m().reglages(), "chambre_noire": bool(m().noms_chambre_noire())}


@ecran.put("/reglages")
def changer_reglages(corps: dict = Body(...)):
    """Réglages internes du module : permis même en lecture seule (rien n'est écrit dans Immich)."""
    return {"reglages": m().changer_reglages(corps.get("reglages", corps)),
            "chambre_noire": bool(m().noms_chambre_noire())}


@ecran.get("/journal")
def journal():
    return m().journal()


@ecran.post("/journal/{jid}/annuler")
def annuler(jid: int):
    ecriture()
    return m().annuler(jid)


@ecran.get("/nommer")
def a_nommer(request: Request):
    return {"groupes": m().groupes_a_nommer(lien_immich=adresse_immich(request)), "sans_naissance": m().sans_naissance()}


@ecran.get("/nommer/suggestions")
def suggestions():
    return m().suggestions()


@ecran.post("/nommer/{person_id}")
def nommer(person_id: str, corps: dict = Body(...)):
    ecriture()
    return m().nommer(person_id, str(corps.get("nom", "")))


@ecran.get("/nommer/{source_id}/apercu/{cible_id}")
def apercu_fusion(source_id: str, cible_id: str):
    return m().apercu_fusion(source_id, cible_id)


@ecran.post("/nommer/{source_id}/fusionner")
def fusionner(source_id: str, corps: dict = Body(...)):
    ecriture()
    return m().fusionner(source_id, str(corps.get("cible", "")))


@ecran.post("/nommer/{person_id}/ignorer")
def ignorer(person_id: str):
    return m().ignorer_groupe(person_id)


@ecran.get("/suspects")
def suspects():
    return est.suspects(m().base, m().cfg.seuil_suspect)


@ecran.get("/personnes/{person_id}/frise")
def frise(person_id: str, forcer: bool = False):
    return m().frise(person_id, forcer)


@ecran.get("/calibrage")
def calibrage():
    return m().base.tous("SELECT * FROM calibrages ORDER BY version DESC LIMIT 10")


@ecran.get("/apercu/{asset_id}")
def apercu(asset_id: str):
    return Response(m().apercu(asset_id), media_type="image/jpeg", headers=IMG)


@ecran.get("/boite/{asset_id}/{face_id}")
def boite(asset_id: str, face_id: str):
    return m().boite_visage(asset_id, face_id)


@ecran.get("/visage/{asset_id}/{face_id}")
def visage(asset_id: str, face_id: str):
    return Response(m().visage_jpeg(asset_id, face_id), media_type="image/jpeg", headers=IMG)


# ================================================================ programmes (jeton) : PC et carnet

programmes = APIRouter()


@programmes.get("/api/calcul/taches")
def taches(n: int = 20, veille: bool = False, machine: str = ""):
    signal = m().signal_pc(veille, machine)
    return {"taches": m().taches(max(1, min(n, 100))), "restants": m().compter_taches(), **signal}


@programmes.post("/api/calcul/resultats")
def resultats(corps: dict = Body(...)):
    return m().recevoir_resultats(corps.get("resultats", []))


@programmes.get("/api/calcul/apercu/{asset_id}")
def apercu_calcul(asset_id: str):
    # le jeton du PC n'ouvre que les photos qui attendent un calcul (pas toute la photothèque)
    if not m().base.un("SELECT 1 AS x FROM visages WHERE asset_id=? AND age_visage IS NULL", asset_id):
        raise HTTPException(404, "Pas de calcul en attente pour cette photo.")
    return Response(m().apercu(asset_id), media_type="image/jpeg")


@programmes.post("/api/calcul/fin")
def fin_calcul(corps: dict = Body(default={})):
    t = m().compter_taches()
    m()._suivre_passe(t["calibrage"] + t["a_dater"], fini=not (t["calibrage"] + t["a_dater"]))
    m().base.ecrire("dernier_calcul", {**(m().base.lire("dernier_calcul") or {}), "fin": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                       "machine": str(corps.get("machine", ""))[:80]})
    return {"ok": True}


@programmes.get("/api/etat")
def etat():
    m().base.ecrire("carnet_vu", {"le": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return m().etat()


# ================================================================ fiches « Connexion » du module (contrat 3)

def _il_y_a(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        s = max(0.0, (datetime.now() - datetime.fromisoformat(iso)).total_seconds())
    except ValueError:
        return ""
    if s < 60:
        return "à l'instant"
    if s < 3600:
        return f"il y a {round(s / 60)} min"
    if s < 86400:
        return f"il y a {round(s / 3600)} h"
    j = round(s / 86400)
    return f"il y a {j} jour{'s' if j > 1 else ''}"


def _date_courte(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m à %H:%M") if iso else "—"
    except ValueError:
        return str(iso)


def _visiteur_recent(cle: str, heures: float) -> bool:
    le = (m().base.lire(cle) or {}).get("le")
    try:
        return bool(le) and (datetime.now() - datetime.fromisoformat(le)).total_seconds() < heures * 3600
    except ValueError:
        return False


def derniere_ecriture_immich() -> str | None:
    """Dernière ligne du journal du module qui a écrit dans Immich (les lignes de réglage n'y écrivent rien)."""
    if not pret():
        return None
    marques = ",".join("?" * len(ACTIONS_REGLAGES))
    r = m().base.un(f"SELECT MAX(le) AS fait, MAX(annule_le) AS annule FROM journal WHERE action NOT IN ({marques})",
                    *ACTIONS_REGLAGES) or {}
    dates = [d for d in (r.get("fait"), r.get("annule")) if d]
    if not dates:
        return None
    try:
        return datetime.fromisoformat(max(dates)).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


TITRES_PC = {
    "en_cours": "Calcul en cours sur le PC",
    "en_attente": "PC disponible, calcul imminent",
    "disponible": "PC disponible",
    "indisponible": "PC non disponible",
    "jamais_vu": "Calculateur jamais lancé",
}


def _phrase_pc(pc: dict) -> str:
    e, n = pc["etat"], pc.get("restants", 0)
    if e == "en_cours":
        reste = pc.get("reste_min")
        temps = ("estimation du temps restant…" if reste is None else "moins d’une minute" if reste < 1
                 else f"encore ~{reste} min")
        return f"{pc['fait']} / {pc['total']} visages · {pc['pourcentage']} % · {temps}"
    if e == "en_attente":
        return f"{n} visage{'s' if n > 1 else ''} en attente : le PC les prend à son prochain passage (moins de 5 min)."
    if e == "disponible":
        return ("Rien à calculer. Le PC revérifie toutes les 5 min et Chambre noire relit Immich au passage "
                f"(dernier contact il y a {pc['il_y_a_min']} min).")
    if e == "indisponible":
        attente = (f"{n} visage{'s' if n > 1 else ''} attendent : allume" if n else "Pour le prochain calcul, allume")
        return f"Dernier contact {_date_courte(pc.get('le'))}. {attente} le PC et ouvre Docker Desktop."
    return "Voir « Installation (une seule fois) » ci-dessous."


def _titre_pc(pc: dict) -> str:
    return TITRES_PC.get(pc["etat"], "") + (f" ({pc['machine']})" if pc.get("machine") else "")


def essai_pc():
    """Relit seulement le dernier contact du client du PC (aucun appel au PC : il vient lui-même chercher le travail)."""
    pc = m().etat_pc()
    actif = pc["etat"] in ("en_cours", "en_attente", "disponible")
    if pc["etat"] == "indisponible":
        return False, (f"{_titre_pc(pc)} : dernier contact {_il_y_a(pc.get('le'))} "
                       "(PC éteint ou en veille, ou Docker Desktop fermé).")
    if pc["etat"] == "jamais_vu":
        return False, "Calculateur jamais lancé : voir « Installation (une seule fois) »."
    return actif, f"{_titre_pc(pc)}, dernier contact {_il_y_a(pc.get('le'))}."


DEPOT_CALCUL = "https://raw.githubusercontent.com/baloodusudouest/Millesime/main/pc/calcul.yml"


def guide_pc() -> dict | None:
    """Marche à suivre du client du PC. Image `millesime:calcul` gardée (choix du 17/12/2026) : seuls l'adresse et le
    jeton de son .env changent pour Chambre noire. Le jeton n'est jamais montré."""
    if not pret():
        return None
    mm = m()
    pc = mm.etat_pc()
    t = mm.compter_taches()
    total = t["calibrage"] + t["a_dater"]
    dernier = mm.base.lire("dernier_calcul") or {}
    reglages = [
        {"nom": "État du PC", "valeur": _titre_pc(pc)},
        {"nom": "En ce moment", "valeur": _phrase_pc(pc)},
        {"nom": "Visages en attente",
         "valeur": (f"{total} ({t['calibrage']} pour le calibrage, {t['a_dater']} pour dater). Compte environ "
                    f"{max(1, round(total * 3 / 60))} min." if total else "Aucun visage en attente : rien à lancer.")},
        {"nom": "Dernier calcul", "valeur": _date_courte(dernier.get("fin") or dernier.get("le")) if dernier else "aucun"},
        {"nom": "Jeton du client du PC",
         "valeur": "réglé (CHAMBRE_NOIRE_JETON_PC, même valeur que MILLESIME_JETON_CALCUL dans le .env du PC)"
         if mm.cfg.jeton_calcul else "pas réglé : CHAMBRE_NOIRE_JETON_PC est vide dans la stack, le PC est refusé"},
        {"nom": "Passage du PC", "valeur": "toutes les 5 minutes tant que Docker Desktop est ouvert"},
        {"nom": "PC non disponible", "valeur": f"après {mm.PC_ACTIF_MINUTES} minutes sans contact"},
    ]
    dossier = "cd C:\\millesime"
    journal_ = "docker compose -f calcul.yml logs --tail 30"
    return {
        "reglages": reglages,
        "allumer": [
            "Allumer le PC (ou le sortir de veille), puis ouvrir Docker Desktop.",
            "Le client repart tout seul (conteneur millesime_calcul). S'il n'est pas en marche : dans C:\\millesime, "
            "« docker compose -f calcul.yml up -d ».",
            "Dans les 5 minutes, il passe demander du travail : « Vérifier » dit alors « PC disponible ».",
            "Des visages attendent : le calcul démarre seul, sur le processeur (Docker Desktop ne voit pas la carte "
            "graphique).",
        ],
        "pannes": [
            {"signe": "« PC non disponible » alors que le PC est allumé",
             "faire": ["Docker Desktop est-il ouvert ? Le conteneur millesime_calcul doit être « Up » (première commande).",
                       "Il redemande du travail toutes les 5 minutes : attendre, puis Vérifier."],
             "commandes": ["docker ps --filter name=millesime_calcul", f"{dossier}; docker compose -f calcul.yml up -d"]},
            {"signe": "« Jeton refusé » dans le journal du client",
             "faire": ["MILLESIME_JETON_CALCUL dans C:\\millesime\\.env doit valoir exactement CHAMBRE_NOIRE_JETON_PC "
                       "de la stack (Portainer), sans espace ni guillemets.",
                       "Puis relancer le client pour qu'il relise le .env."],
             "commandes": [f"{dossier}; docker compose -f calcul.yml up -d", f"{dossier}; {journal_}"]},
            {"signe": "« Millésime injoignable à … »",
             "faire": ["MILLESIME_URL (dans le .env du PC) doit être l'adresse de Chambre noire vue depuis le PC : "
                       "adresse locale du NAS ou son nom Tailscale, port 8100.",
                       "Adresse corrigée : relancer le client."],
             "commandes": ["Select-String -Path C:\\millesime\\.env -Pattern MILLESIME_URL",
                           "Test-NetConnection <adresse du NAS> -Port 8100"]},
        ],
        "une_fois": [
            {"texte": "Installer Docker Desktop et le lancer.", "commande": ""},
            {"texte": "Créer le dossier C:\\millesime et s'y placer :",
             "commande": "New-Item -ItemType Directory -Force C:\\millesime; cd C:\\millesime"},
            {"texte": "Télécharger le fichier du client :", "commande": f"curl.exe -L -o calcul.yml {DEPOT_CALCUL}"},
            {"texte": "Dans C:\\millesime\\.env, ces deux lignes (adresse de Chambre noire, port 8100 ; le jeton : "
                      "la valeur de CHAMBRE_NOIRE_JETON_PC de la stack) :",
             "commande": "MILLESIME_URL=http://<adresse du NAS>:8100\nMILLESIME_JETON_CALCUL=…   (la valeur de la stack)"},
            {"texte": "Le démarrer :", "commande": "docker compose -f calcul.yml up -d"},
        ],
        "terminal": "Les commandes se tapent dans PowerShell sur le PC.",
        "note": "L'âge des visages des scans est estimé par MiVOLO sur ton PC : le NAS est trop lent pour ce modèle. "
                "Le client n'ouvre aucun port : il vient chercher le travail chez Chambre noire toutes les 5 minutes. "
                "Rien n'est écrit dans Immich pendant le calcul.",
    }


def essai_carnet():
    le = (m().base.lire("carnet_vu") or {}).get("le")
    n = len(m().sans_naissance())
    manque = f" {n} personne{'s' if n > 1 else ''} des scans sans date de naissance." if n else ""
    if not le:
        return False, "carnet n'est encore jamais venu lire." + manque
    return _visiteur_recent("carnet_vu", 48), f"Dernière lecture : {_date_courte(le)}." + manque


def essai_sillage():
    import requests
    cfg = m().cfg
    r = requests.get(cfg.sillage_url + "/externe/signalements", timeout=5,
                     headers={"Authorization": f"Bearer {cfg.jeton_sillage}"})
    if r.status_code == 404:
        return False, "Sillage a répondu 404 (adresse fermée : MAISON_JETON vide chez lui)."
    if r.status_code == 401:
        return False, "Sillage a répondu 401 (jeton refusé)."
    if r.status_code != 200:
        return False, f"Sillage a répondu {r.status_code}."
    j = r.json()
    if not isinstance(j, dict) or j.get("contrat") != CONTRAT_SILLAGE or not isinstance(j.get("signalements"), list):
        return False, f"Contrat inconnu : Chambre noire attend le contrat {CONTRAT_SILLAGE} de Sillage."
    n = len(j["signalements"])
    return True, f"{n} date{'s' if n > 1 else ''} proposée{'s' if n > 1 else ''} par les invités, en attente chez Sillage."


def ajouter_fiches(services: maison.Services) -> None:
    """Fiches du module dans l'écran Connexion de Chambre noire (après Immich et Visages d'Immich)."""
    ETAT["services"] = services
    services.ajouter(
        "pc-calcul", "PC de calcul",
        lit="Les âges estimés par MiVOLO, visage par visage, que le client du PC renvoie (Dater › Scans), et son "
            "passage toutes les 5 minutes (nom du PC, dernier contact).",
        ecrit="Rien sur le PC : il vient lui-même chercher les visages à analyser et leurs aperçus, que Chambre noire lit "
              "dans Immich pour lui (la clé Immich reste sur le NAS).",
        regle=lambda: pret() and bool(m().cfg.jeton_calcul),
        reglage="CHAMBRE_NOIRE_JETON_PC",
        essai=essai_pc, guide=guide_pc)
    services.ajouter(
        "carnet", "carnet", genre="maison", cible="carnet",
        lit="carnet vient lire l'état de Dater › Scans (photos à dater, calcul en attente, personnes sans date de "
            "naissance) avec le jeton commun.",
        ecrit="Chambre noire n'écrit rien dans carnet. Les dates de naissance qui manquent se complètent dans carnet.",
        regle=lambda: bool(maison.jetons()),
        reglage="MAISON_JETON",
        essai=essai_carnet)
    services.ajouter(
        "sillage", "Sillage", genre="maison", cible="sillage",
        lit="Les années que les invités proposent sous leurs photos dans Sillage. Relues toutes les 15 minutes et sur "
            "« Relire », elles arrivent dans « Reçues des invités ».",
        ecrit="Quand tu acceptes, corriges ou écartes une proposition, Chambre noire dit à Sillage que la photo est "
              "traitée. Rien d'autre ; jamais en lecture seule.",
        regle=lambda: pret() and bool(m().cfg.jeton_sillage),
        reglage="CHAMBRE_NOIRE_SILLAGE_URL et MAISON_JETON",
        essai=essai_sillage)
