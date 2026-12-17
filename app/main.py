"""Chambre noire : numérisation des tirages papier à l'iPhone vers Immich (FastAPI + interface Svelte).

0.1.0 (squelette) : /health (publique, sans aucun nom), /api/session, /api/connexion, /api/deconnexion,
/api/services (état d'Immich, permissions de la clé, service d'apprentissage), puis l'interface.
0.2.0 (zone d'attente) : /api/prises (réception idempotente), /api/sections, images des prises.
0.4.0 (envoi) : rotation d'une prise, /api/sections/{id}/envoyer (date, tag, album, description, rangement),
/api/journal et Annuler (limité aux photos du journal). Seules routes qui écrivent dans Immich.
0.7.0 (réglages et sauvegarde) : réglages d'usage dans l'appli seulement (variables reprises une fois),
/externe/sauvegarde (jeton commun, lue par l'Anneau), /api/restaurer ; anciens noms de variables retirés.
0.7.6 (audit, M33 et M35) : purge des fichiers déjà envoyés après « purge_jours » jours, réception refusée sous 1 Go
libre ; taille et pixels contrôlés à la réception, avant de lire l'image en entier.
0.8.0 (santé des tâches de fond, socle 0.9.0) : tâches suivies dans maison.TACHES (« purge » toutes les 6 h,
« envoi-immich » à la demande), copie cohérente de chambre-noire.db chaque nuit à 02:00 (heure de Paris) dans
/data/copies ; /health ajoute version_socle, taches et copie_base. Un seul worker uvicorn (registre en mémoire).
0.9.0 (fiches « Connexion » communes, contrat 3, socle 0.11.0) : /api/maison/services et son « Vérifier » (session ou
ANNEAU_CLE) ; services Immich, Visages d'Immich (immich-ml) et Millésime. /api/services (ancienne forme) gardée une
version, à retirer en 0.10.0.
1.0.0-dev.2 (tranche 2 de la fusion, 17/12/2026) : module Dater › Scans (ancien Millésime 2.18.1) dans `app/scans/`,
sa propre base (`/data/dater-scans/millesime.db`, reprise une fois de Millésime), adresses de l'écran sous
/api/dater-scans/, adresses du PC (/api/calcul/…) et de carnet (/api/etat) gardées. Fiche Millésime retirée de
Connexion (le lien est interne) ; fiches PC de calcul, carnet et Sillage ajoutées.
1.0.0-dev.3 (tranche 3, 17/12/2026) : module Dater › Pellicule (ancienne Éphéméride 3.5.0) dans `app/pellicule/`,
état JSON d'Éphéméride gardé tel quel dans /data/dater-pellicule (repris une fois), adresses sous
/api/dater-pellicule/, verrou par dossier commun (`app/verrous.py`), fiche « Dossier des photos ».
1.0.0-dev.4 (tranche 4, 18/12/2026) : module Migrer (ancienne Transhumance 0.10.3) dans `app/migrer/`, sa propre base
(/data/migrer/transhumance.db, reprise une fois), seconde clé Immich, adresses /api/migrer/ et /calcul/… (encodeur du
PC, jeton CHAMBRE_NOIRE_JETON_PC), réglage « migrer_coupe » qui coupe le module.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import time

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import __version__, maison, modules
from .attente import TAILLE_MAX, Attente, ErreurEspace, ErreurPrise
from .auth import COMMUN, DUREE, Sessions, en_https
from .config import APPLI, Config, charger
from .envoi import Envoyeur, ErreurEnvoi, ImmichEcriture, noms
from .rendeur import TACHE_RENDU, Rendeur
from .rendu import ErreurRendu, rendre
from .immich import ApprentissageImmich, Immich
from .scans import routes as scans
from .scans.config import depuis_chambre_noire as config_scans
from .scans.reprise import reprendre as reprendre_millesime
from .scans.service import Millesime
from .pellicule import reglages as pellicule_reglages
from .pellicule import routes as pellicule
from .pellicule.reprise import reprendre as reprendre_ephemeride
from .migrer import routes as migrer
from .migrer.base import Base as BaseMigrer
from .migrer.config import depuis_chambre_noire as config_migrer
from .migrer.passage import Transhumance
from .migrer.reprise import reprendre as reprendre_transhumance
import threading

log = logging.getLogger("chambre-noire")

ETAT: dict = {}
PUBLIQUES = ("/api/connexion", "/api/session")

# ---------------------------------------------------------------- réglages d'usage (0.7.0, contrat de sauvegarde 1)
# Gardés dans la table « reglage » de la base de l'appli (depuis 0.4.1) ; tous des textes.
REGLAGES = ("libelle", "album_non_datees", "purge_jours", "migrer_coupe")
# 0.7.6 (M33) : réglages sans ancienne variable, avec leur valeur de départ. « purge_jours » : les fichiers d'une prise
# envoyée dans Immich sont effacés de la zone d'attente après ce nombre de jours (entier, 1 à 365).
DEFAUTS = {"purge_jours": 30, "migrer_coupe": "non"}   # 1.0.0 : « oui » coupe le module Migrer
PURGE_MAX = 365
PURGE_TOUTES = 6 * 3600                  # la purge passe au démarrage puis toutes les 6 heures
# 0.8.0 (socle 0.9.0) : noms des tâches suivies dans maison.TACHES (lus par /health et la veille de l'Anneau)
TACHE_PURGE = "purge"                    # régulière, toutes les PURGE_TOUTES secondes
TACHE_ENVOI = "envoi-immich"             # à la demande (bouton Envoyer d'une section)
# Anciennes variables de la stack, lues UNE fois (premier démarrage) pour reprendre la valeur, puis plus jamais.
REGLAGES_VARIABLES = {"libelle": "CHAMBRE_NOIRE_LIBELLE", "album_non_datees": "CHAMBRE_NOIRE_ALBUM_NON_DATEES"}
# Clés à ne jamais sortir de l'appli, en plus de ce que maison.est_secret() écarte déjà. « millesime_vu » est dans
# la même table mais n'est pas un réglage (heure de la dernière lecture de Millésime).
EXCLUS_SAUVEGARDE: tuple[str, ...] = ("millesime_vu",)
JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _fichier_generation(cfg: Config) -> Path:
    return cfg.data / "session_generation"


def _lire_generation(cfg: Config) -> int:
    try:
        return int(_fichier_generation(cfg).read_text().strip())
    except (OSError, ValueError):
        return 0


@asynccontextmanager
async def cycle(app: FastAPI):
    cfg = ETAT.get("cfg") or charger()
    cfg.data.mkdir(parents=True, exist_ok=True)
    transport = ETAT.get("transport")        # faux Immich dans les tests
    ETAT.update(cfg=cfg, sessions=Sessions(APPLI, cfg.password, _lire_generation(cfg)),
                immich=Immich(cfg.immich_url, cfg.immich_cle, transport), attente=Attente(cfg.data),
                apprentissage=ApprentissageImmich(cfg.ml_url, transport))
    ETAT["envoyeur"] = Envoyeur(ETAT["attente"], ImmichEcriture(cfg.immich_url, cfg.immich_cle, transport), noms_actuels)
    ETAT["envoyeur"].apres = lambda: A_TRAITER.oublier()      # fin d'un envoi : l'Anneau relit le nouveau nombre
    reprendre_reglages(ETAT["attente"], cfg)
    ETAT["attente"].reprendre_envois_interrompus()          # 0.7.1 : section figée « envoi » après un redémarrage
    maison.TACHES.declarer(TACHE_PURGE, PURGE_TOUTES)
    maison.TACHES.declarer(TACHE_ENVOI, type="demande")
    maison.TACHES.declarer(TACHE_RENDU, type="demande")      # 0.11.0 : rendu des prises sur le NAS
    ETAT["rendeur"] = Rendeur(ETAT["attente"])
    ETAT["rendeur"].demarrer()
    stop = threading.Event()
    if modules.est_actif("dater_pellicule"):
        demarrer_pellicule(cfg)
    if modules.est_actif("migrer"):
        demarrer_migrer(cfg, stop)
    bases = [cfg.data / "chambre-noire.db"]
    if modules.est_actif("dater_scans"):
        demarrer_scans(cfg, stop)
        bases.append(scans.m().cfg.etat_dir / "millesime.db")   # 1.0.0 : base de Dater › Scans dans la même copie
    if migrer.pret():
        bases.append(migrer.t().cfg.data / "transhumance.db")   # 1.0.0 : base de Migrer
    taches = [asyncio.create_task(boucle_purge()),
              # 0.8.0 : copie cohérente des bases chaque nuit (heure de Paris), dans /data/copies
              asyncio.create_task(maison.planifier_copie(APPLI, bases, cfg.data / "copies", maison.HEURES_COPIE[APPLI]))]
    try:
        yield
    finally:
        stop.set()
        if scans.pret():
            scans.m().reveil.set()
        ETAT["rendeur"].arreter()
        for tache in taches:
            tache.cancel()


def demarrer_pellicule(cfg: Config) -> None:
    """1.0.0 (tranche 3) : module Dater › Pellicule. Au premier démarrage, reprise de l'état d'Éphéméride (copie,
    comptes contrôlés, ligne au journal) ; puis réglages, état relu, lecture seule de l'appli."""
    try:
        repris = reprendre_ephemeride(pellicule_reglages.dossier_du_module(cfg.data), ETAT.get("import_ephemeride"))
    except Exception as ex:   # noqa: BLE001 — fichier illisible (root), comptes différents : module vide, dit au journal
        log.error("Reprise d'Éphéméride impossible : %s", ex)
        ETAT["attente"].noter("", "reprise_ephemeride", {"erreur": str(ex)[:300]}, module="dater_pellicule")
        repris = None
    if repris:
        ETAT["attente"].noter("", "reprise_ephemeride", repris, module="dater_pellicule")
    pellicule_reglages.configurer(cfg.data, cfg.lecture_seule, cfg.origine_lecture_seule or "appli")
    pellicule.demarrer(lambda: A_TRAITER.oublier())


def migrer_coupe() -> bool:
    return "attente" in ETAT and ETAT["attente"].reglage("migrer_coupe") == "oui"


def demarrer_migrer(cfg: Config, stop: threading.Event) -> None:
    """1.0.0 (tranche 4) : module Migrer. Au premier démarrage, reprise de la base de Transhumance ; puis la file
    automatique et l'encodeur du NAS en fond (ils ne font rien quand le module est coupé)."""
    cfg_m = ETAT.get("migrer_cfg") or config_migrer(cfg)
    try:
        repris = reprendre_transhumance(cfg_m.data, ETAT.get("import_transhumance"))
    except Exception as ex:   # noqa: BLE001 — fichier illisible (root), comptes différents : module vide, dit au journal
        log.error("Reprise de Transhumance impossible : %s", ex)
        ETAT["attente"].noter("", "reprise_transhumance", {"erreur": str(ex)[:300]}, module="migrer")
        repris = None
    if repris:
        ETAT["attente"].noter("", "reprise_transhumance", repris, module="migrer")
    migrer.ETAT["t"] = ETAT.get("migrer_t") or Transhumance(cfg_m, BaseMigrer(cfg_m.data / "transhumance.db"),
                                                            ETAT.get("migrer_transport"))
    migrer.ETAT["coupe"] = migrer_coupe
    migrer.declarer_taches()
    if ETAT.get("boucle_auto", True):
        threading.Thread(target=migrer.boucle_auto, args=(stop,), daemon=True, name="migrer-auto").start()
    if ETAT.get("encodeur_nas", True):
        threading.Thread(target=migrer.boucle_encodeur, args=(stop,), daemon=True, name="encodeur-nas").start()


def noms_pour_scans() -> dict:
    """1.0.0 : les noms des non datées pour Dater › Scans, mêmes clés que /externe/noms (lien interne)."""
    libelle, nd = noms_actuels()
    if not libelle:
        return {"regle": False}
    album_nd, tag_nd = noms(libelle, 0, 0, True, nd)
    return {"regle": True, "libelle": libelle, "album_non_datees": album_nd, "tag_non_datee": tag_nd}


def demarrer_scans(cfg: Config, stop: threading.Event) -> None:
    """1.0.0 (tranche 2) : module Dater › Scans. Au premier démarrage, reprise de la base de Millésime (copie cohérente,
    comptes contrôlés, ligne au journal) ; puis relecture d'Immich et lecture de Sillage en fond."""
    cfg_s = config_scans(cfg, maison.jeton_a_envoyer(), noms_pour_scans)
    try:
        repris = reprendre_millesime(cfg_s.etat_dir, ETAT.get("import_millesime"))
    except Exception as ex:   # noqa: BLE001 — comptes différents, fichier illisible : on part d'une base vide, dit au journal
        log.error("Reprise de Millésime impossible : %s", ex)
        ETAT["attente"].noter("", "reprise_millesime", {"erreur": str(ex)[:300]}, module="dater_scans")
        repris = None
    if repris:
        ETAT["attente"].noter("", "reprise_millesime", repris, module="dater_scans")
    scans.ETAT["m"] = Millesime(cfg_s, immich=ETAT.get("scans_immich"))     # faux Immich dans les tests
    scans.declarer_taches()
    if ETAT.get("synchro_auto", True):
        threading.Thread(target=scans.boucle_synchro, args=(stop,), daemon=True).start()
        threading.Thread(target=scans.boucle_sillage, args=(stop,), daemon=True).start()


def purger() -> int:
    """0.7.6 (M33) : efface les fichiers des prises envoyées depuis plus de « purge_jours » jours."""
    return ETAT["attente"].purger(reglages_actuels()["purge_jours"])


async def boucle_purge() -> None:
    while True:
        try:
            async with maison.TACHES.tour_async(TACHE_PURGE):     # 0.8.0 : un tour suivi (réussite ou erreur)
                await asyncio.to_thread(purger)
        except Exception as ex:  # noqa: BLE001 — une purge ratée n'arrête pas l'appli ; nouvel essai au tour suivant
            log.warning("Purge de la zone d'attente en échec (%s : %s)", type(ex).__name__, str(ex)[:160])
        await asyncio.sleep(PURGE_TOUTES)


def reprendre_reglages(attente: Attente, cfg: Config) -> list[str]:
    """0.7.0 : au premier démarrage, un réglage absent de la base prend la valeur de son ancienne variable (si elle est
    posée), sinon reste vide. Il est alors écrit dans la base : au démarrage suivant, la variable n'est plus regardée.
    Une ligne au journal par réglage repris."""
    repris = []
    for k in REGLAGES:
        if attente.reglage(k) is not None:
            continue
        if k in DEFAUTS:                     # pas d'ancienne variable : valeur de départ
            attente.regler(k, str(DEFAUTS[k]))
            continue
        valeur = str(getattr(cfg, k) or "").strip()
        attente.regler(k, valeur)
        if valeur:
            attente.noter("", "reglage", {"cle": k, "variable": REGLAGES_VARIABLES[k]})
            repris.append(k)
    return repris


app = FastAPI(title=APPLI, version=__version__, lifespan=cycle, docs_url=None, redoc_url=None)


# ================================================================ sécurité
# Le garde ne regarde que /api/… : /externe/… (portes à jeton) et /health passent sans session.

@app.middleware("http")
async def garde(request: Request, appel):
    chemin = request.url.path
    if chemin.startswith(pellicule.PREFIXE + "/") and not modules.est_actif("dater_pellicule"):
        return JSONResponse({"detail": "Adresse inconnue."}, status_code=404)
    if chemin.startswith("/calcul/"):
        # 1.0.0 (tranche 4) : encodeur du PC de Migrer (image de Transhumance gardée), jeton CHAMBRE_NOIRE_JETON_PC
        refus = migrer.porte(request) if modules.est_actif("migrer") else JSONResponse({"detail": "Adresse inconnue."}, 404)
        if refus is not None:
            return refus
    if scans.a_jeton(chemin):
        # 1.0.0 : client du PC (/api/calcul/…, jeton CHAMBRE_NOIRE_JETON_PC) et carnet (/api/etat, MAISON_JETON)
        refus = scans.porte(chemin, request)
        if refus is not None:
            return refus
    elif chemin.startswith("/api/"):
        if chemin not in PUBLIQUES and not ETAT["sessions"].connecte(request.cookies):
            return JSONResponse({"detail": "Connexion nécessaire."}, status_code=401)
        # 0.7.6 (M35) : une prise annoncée plus lourde que deux fichiers au plafond est refusée avant d'être reçue
        if chemin == "/api/prises" and request.method == "POST":
            try:
                annonce = int(request.headers.get("content-length") or 0)
            except ValueError:
                annonce = 0
            if annonce > 2 * TAILLE_MAX + 1024 * 1024:
                return JSONResponse({"detail": "Prise trop lourde."}, status_code=422)
    reponse = await appel(request)
    if chemin.startswith("/api/"):
        reponse.headers["Cache-Control"] = "no-store"
    return reponse


class LectureSeule(Exception):
    """Écriture refusée : l'appli tourne en lecture seule (MAISON_LECTURE_SEULE, ou CHAMBRE_NOIRE_LECTURE_SEULE qui l'emporte)."""


def exiger_ecriture(quoi: str = "") -> None:
    """À appeler en tête de toute route, et de toute fonction, qui écrit chez un service extérieur
    (ici Immich). Le refus arrive avant toute trace dans un journal."""
    if ETAT["cfg"].lecture_seule:
        raise LectureSeule(f"Mode lecture seule : rien n'est écrit{' dans ' + quoi if quoi else ''}.")


@app.exception_handler(LectureSeule)
async def _lecture_seule(_: Request, exc: LectureSeule):
    return JSONResponse({"detail": str(exc)}, status_code=409)


scans.installer_erreurs(app)      # 1.0.0 : erreurs du module Dater › Scans (400, 409 lecture seule, 502 Immich)
pellicule.installer_erreurs(app)  # 1.0.0 : Dater › Pellicule (409 lecture seule, refus d'Éphéméride, dossier occupé)
migrer.installer_erreurs(app)     # 1.0.0 : Migrer (refus de Transhumance, 502 Immich, 409 module coupé)


# ================================================================ public

@app.get("/health")
def sante(request: Request):
    # Pour la tuile de l'Anneau : des nombres, jamais de nom. Prises en attente et photos envoyées
    # arrivent avec la zone d'attente (étape 2) et l'envoi (étape 4).
    # 0.11.0 : + a_rendre. 0.8.0 : + version_socle, taches, copie_base (messages d'erreur seulement avec le jeton commun ou une session).
    return {"ok": True, "appli": APPLI, "version": __version__,
            "en_attente": ETAT["attente"].en_attente(), "envoyees": ETAT["attente"].envoyees(),
            "a_rendre": len(ETAT["attente"].a_rendre()),          # 0.11.0 : photos que le NAS doit encore préparer
            **_nombres_scans(),                                    # 1.0.0 : scans_a_traiter, recues_invites
            **(pellicule.nombres_sante() if modules.est_actif("dater_pellicule") else {}),   # pellicule_a_traiter, _en_cours
            **(migrer.nombres_sante() if migrer.pret() else {}),   # migrer_ecarts, migrer_en_cours, migrer_coupe
            **maison.sante(request, jeton_commun=maison.jetons(),
                           session_ok=ETAT["sessions"].connecte(request.cookies))}


def _nombres_scans() -> dict:
    if not scans.pret():
        return {}
    try:
        return scans.nombres_sante()
    except Exception as ex:  # noqa: BLE001 — la sonde répond toujours
        log.warning("Nombres de Dater › Scans illisibles : %s", ex)
        return {}


@app.get("/externe/noms")
def noms_pour_millesime(request: Request):
    """0.5.0 : Millésime lit ici les noms qu'utilisent les envois (libellé, album et tag des non datées),
    pour suivre le réglage fait dans Chambre noire. 0.7.0 : jeton commun seul (MAISON_JETON, MAISON_JETON_ANCIEN
    pendant un changement) ; vide : adresse fermée. N'écrit rien, sauf l'heure de la lecture (montrée dans Connexion)."""
    acceptes = maison.jetons()
    if not acceptes:
        raise HTTPException(404, "Adresse fermée : MAISON_JETON n'est pas posé.")
    # « Authorization: Bearer … » (ou X-Maison-Jeton) ; l'en-tête historique acceptait aussi le jeton sans « Bearer ».
    propose = maison.jeton_propose(request.headers) or request.headers.get("authorization", "").strip()
    if not maison.jeton_valide(propose, acceptes):      # temps constant
        raise HTTPException(401, "Jeton refusé.")
    libelle, nd = noms_actuels()
    vu = time.strftime("%Y-%m-%dT%H:%M:%S")
    ETAT["attente"].regler("millesime_vu", vu)     # 1.0.0 : plus de fiche Millésime (le lien est interne)
    if not libelle:
        return {"regle": False, "version": __version__}
    album_nd, tag_nd = noms(libelle, 0, 0, True, nd)
    return {"regle": True, "version": __version__, "libelle": libelle,
            "album_non_datees": album_nd, "tag_non_datee": tag_nd}


# ================================================================ connexion

def reglages_actuels() -> dict:
    """Réglages d'usage, lus dans la base de l'appli (seule source depuis 0.7.0)."""
    a = ETAT["attente"]
    sortie = {k: a.reglage(k) or "" for k in REGLAGES}
    try:
        sortie["purge_jours"] = int(sortie["purge_jours"])
    except ValueError:
        sortie["purge_jours"] = DEFAUTS["purge_jours"]
    sortie["migrer_coupe"] = sortie.get("migrer_coupe") == "oui"
    return sortie


def noms_actuels() -> tuple[str, str]:
    """Libellé et album des non datées (Réglages › Noms dans Immich)."""
    r = reglages_actuels()
    return r["libelle"], r["album_non_datees"]


def _origine_lecture_seule() -> str:
    """0.6.0 : « maison » (toute la maison, MAISON_LECTURE_SEULE) ou « appli » (CHAMBRE_NOIRE_LECTURE_SEULE) ; « » : écriture permise."""
    c = ETAT["cfg"]
    return (c.origine_lecture_seule or "appli") if c.lecture_seule else ""


@app.get("/api/session")
def session(request: Request):
    s = ETAT["sessions"]
    connecte = s.connecte(request.cookies)
    sortie = {"connecte": connecte, "version": __version__, "lecture_seule": ETAT["cfg"].lecture_seule,
              "origine_lecture_seule": _origine_lecture_seule(),
              "modules": modules.pour_session({"migrer"} if migrer_coupe() else set())}   # 1.0.0 : modules actifs, non coupés
    if connecte:   # le libellé (nom d'album et de tag) n'est donné qu'une fois connecté
        libelle, nd = noms_actuels()
        sortie.update(libelle=libelle, album_non_datees=nd)
    return sortie


@app.post("/api/connexion")
async def connexion(request: Request, corps: dict = Body(...)):
    s = ETAT["sessions"]
    if ETAT["cfg"].attente_connexion:
        await asyncio.sleep(s.attente())
    if not s.verifier_mot_de_passe(str(corps.get("mot_de_passe", ""))):
        raise HTTPException(401, "Mot de passe incorrect.")
    r = JSONResponse({"ok": True})
    r.set_cookie(s.cookie, s.creer(), max_age=DUREE, httponly=True, samesite="strict", secure=en_https(request))
    return r


@app.post("/api/deconnexion")
def deconnexion():
    s = ETAT["sessions"]
    s.generation += 1
    try:
        _fichier_generation(ETAT["cfg"]).write_text(str(s.generation))
    except OSError:
        pass  # volume en lecture seule : la déconnexion vaut jusqu'au prochain redémarrage
    r = JSONResponse({"ok": True})
    r.delete_cookie(s.cookie)
    r.delete_cookie(COMMUN)      # « Se déconnecter » ferme aussi la connexion commune
    return r


# ================================================================ services (ancienne forme de l'écran « Connexion »)

@app.get("/api/services")
def services():
    """Lit l'état d'Immich (version, clé, permissions) et du service d'apprentissage. N'écrit rien.
    0.9.0 : plus lue par l'interface (écran commun sur /api/maison/services) ; gardée une version,
    à retirer à la version suivante (0.10.0)."""
    return {"immich": asdict(ETAT["immich"].etat()), "apprentissage": ETAT["apprentissage"].etat(),
            "lecture_seule": ETAT["cfg"].lecture_seule, "origine_lecture_seule": _origine_lecture_seule(),
            "libelle": noms_actuels()[0],
            "millesime": {"ouvert": bool(maison.jetons()), "vu": ETAT["attente"].reglage("millesime_vu")}}


# ================================================================ fiches « Connexion » (0.9.0, contrat 3, socle 0.11.0)
# GET /api/maison/services et POST /api/maison/services/{id}/verifier (session ou ANNEAU_CLE) : écran commun
# $lib/services/Services.svelte, et fiche « État » de l'Anneau. Le GET ne lance aucun essai. Essais légers, rien
# d'écrit : Immich lit sa version et la clé (GET /api/server/version, GET /api/api-keys/me), le service
# d'apprentissage répond à /ping, Millésime : heure de sa dernière lecture des noms (aucun appel réseau).
# Aucun geste qui écrit dans cet écran : « Dater et envoyer » et Annuler restent dans À traiter et Réglages.



def _cfg_prete() -> Config | None:
    return ETAT.get("cfg") if "attente" in ETAT else None


def _quand(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return iso
    return d.strftime("%d/%m/%Y à %H:%M")


def _essai_immich():
    """Lecture courte (version, clé, permissions) ; le résultat sert aussi au guide de la fiche."""
    e = ETAT["immich"].etat()
    ETAT["immich_dernier"] = e
    if not e.ok:
        return False, e.erreur or "Immich ne répond pas."
    morceaux = [f"Immich {e.version}."]
    if e.cle_nom:
        morceaux.append(f"Clé « {e.cle_nom} ».")
    if e.erreur:
        morceaux.append(e.erreur)
    elif e.permissions_lues:
        n = len(e.manquantes)
        morceaux.append(f"{n} permission{'s' if n > 1 else ''} manquante{'s' if n > 1 else ''} (voir plus bas)."
                        if n else "Toutes les permissions utiles sont là.")
    if not noms_actuels()[0]:
        morceaux.append("Libellé absent.")
    return True, " ".join(morceaux)


def _guide_immich() -> dict | None:
    """Ce que montrait l'ancien écran sous Immich : libellé, nom de la clé, permissions à ajouter. Lu dans la base
    et dans le dernier essai (aucun appel réseau ici : le GET ne lance rien)."""
    if "attente" not in ETAT:
        return None
    libelle = noms_actuels()[0]
    reglages = [{"nom": "Libellé", "valeur": f"« {libelle} »" if libelle
                 else "absent : à régler dans Réglages › Noms dans Immich"}]
    e = ETAT.get("immich_dernier")
    pannes, note = [], ""
    if e is not None and e.ok:
        reglages.insert(0, {"nom": "Version", "valeur": e.version})
        if e.cle_nom:
            reglages.append({"nom": "Clé", "valeur": f"« {e.cle_nom} »"})
        if e.permissions_lues and e.manquantes:
            pannes.append({"signe": f"{len(e.manquantes)} permission{'s' if len(e.manquantes) > 1 else ''} "
                                    "manquante" + ("s" if len(e.manquantes) > 1 else "") + " à la clé",
                           "faire": ["À ajouter à la clé dans Immich (avatar › Paramètres du compte › Clés API › Modifier) :"]
                           + [f"{m['permission']} — {m['pour']}" for m in e.manquantes]})
        elif e.permissions_lues:
            note = "Toutes les permissions utiles sont là."
    elif e is None:
        note = "Vérifier lit la version d'Immich, le nom de la clé et ses permissions."
    return {"reglages": reglages, "pannes": pannes, "note": note}


def _essai_apprentissage():
    r = ETAT["apprentissage"].etat()
    return (True, f"Répond en {r['ms']} ms.") if r.get("ok") else (False, r.get("erreur") or "Hors service.")


def _derniere_ecriture_immich() -> str | None:
    """1.0.0 : dernière écriture dans Immich, tous modules (envois de Numériser, journal de Dater › Scans)."""
    dates = []
    for e in ETAT["attente"].journal(200) if "attente" in ETAT else []:
        if e.get("module", "numeriser") == "numeriser" and e["action"] not in ("reglage", "restauration"):
            dates.extend(d for d in (e.get("quand"), e.get("annule_le")) if d)
    d = scans.derniere_ecriture_immich()
    if d:
        dates.append(d)
    try:
        return max(datetime.fromisoformat(x) for x in dates).isoformat(timespec="seconds") if dates else None
    except (TypeError, ValueError):
        return None


SERVICES = maison.Services(APPLI)
SERVICES.ajouter(
    "immich", "Immich",
    lit="La version, la clé et ses permissions, les albums. Dater › Scans : les scans, leurs visages, les personnes et "
        "leur date de naissance, relus tout seuls (fréquence dans Réglages › Dater › Scans) et sur « Relire Immich ».",
    ecrit="Numériser : les photos datées, l'album du mois, le tag, la description (nom de l'album), le lancement du "
          "rangement ; Annuler : retrait et corbeille. Dater › Scans, à ta demande seulement : la date, un tag et l'album "
          "d'un scan validé, le nom d'un groupe de visages, une fusion. Tout est au journal (Réglages) et s'annule.",
    regle=lambda: bool((c := _cfg_prete()) and c.immich_url and c.immich_cle),
    reglage="CHAMBRE_NOIRE_IMMICH_URL et CHAMBRE_NOIRE_IMMICH_CLE",
    essai=_essai_immich, guide=_guide_immich,
    geste={"id": "synchroniser", "nom": "Relire Immich"} if modules.est_actif("dater_scans") else None,
    derniere_ecriture=_derniere_ecriture_immich)
SERVICES.ajouter(
    "immich-ml", "Visages d'Immich",
    lit="Le service d'apprentissage d'Immich donnera le « haut » de chaque photo, sur le NAS, après la prise "
        "(étape 5). Il ne reçoit que des images réduites.",
    ecrit="Rien.",
    regle=lambda: bool((c := _cfg_prete()) and c.ml_url), reglage="CHAMBRE_NOIRE_ML_URL",
    essai=_essai_apprentissage)
# 1.0.0 (tranche 2) : plus de fiche Millésime (Dater › Scans est dans l'appli) ; fiches du module à la place.
if modules.est_actif("dater_scans"):
    scans.ajouter_fiches(SERVICES)
if modules.est_actif("dater_pellicule"):
    pellicule.ajouter_fiches(SERVICES)      # 1.0.0 (tranche 3) : « Dossier des photos »
if modules.est_actif("migrer"):
    migrer.ajouter_fiches(SERVICES)         # 1.0.0 (tranche 4) : clé de Migrer, reconnaissance, encodeur du PC
# Monté APRÈS la garde : le dernier middleware ajouté passe en premier.
maison.monter_services(app, SERVICES, lambda r: "sessions" in ETAT and ETAT["sessions"].connecte(r.cookies))


def _session_ok(r) -> bool:
    return "sessions" in ETAT and ETAT["sessions"].connecte(r.cookies)


def _tuiles_a_traiter() -> list[dict]:
    """Contrat 4 (0.12.0) : les tuiles de l'écran « À traiter » qui attendent une décision, même calcul que
    /api/sections (l'écran). Une tuile par genre de section : les identifiants de section sont aléatoires et ne
    peuvent pas servir d'id. Les prises encore sur l'iPhone ou refusées ne sont connues que de l'iPhone."""
    sections = ETAT["attente"].sections()
    incompletes = sum(1 for s in sections if s["statut"] == "incomplete")
    a_dater = sum(1 for s in sections if s["statut"] not in ("incomplete", "envoi"))
    tuiles = [{"id": "a-dater", "nom": "Sections à dater", "nombre": a_dater},
              {"id": "envoi-incomplet", "nom": "Envois incomplets", "nombre": incompletes}]
    if modules.est_actif("dater_pellicule") and pellicule_reglages.USAGE is not None:
        tuiles += pellicule.tuiles_a_traiter()   # 1.0.0 : Dater › Pellicule (ids « pellicule-… »)
    if scans.pret():
        tuiles += scans.tuiles_a_traiter()       # 1.0.0 : Dater › Scans (ids « scans-… »)
    if migrer.pret() and not migrer_coupe():
        tuiles += migrer.tuiles_a_traiter()      # 1.0.0 : Migrer (ids « migrer-… »)
    return tuiles


A_TRAITER = maison.monter_a_traiter(app, _tuiles_a_traiter, _session_ok, lien="#/a-traiter")


@app.middleware("http")
async def _oublier_a_traiter_scans(request: Request, appel):
    """1.0.0 : un geste réussi de Dater › Scans (ou un résultat du PC) peut changer l'« À traiter » : l'Anneau relit."""
    r = await appel(request)
    if (request.method in ("POST", "PUT", "PATCH", "DELETE") and r.status_code < 400
            and request.url.path.startswith((scans.PREFIXE + "/", "/api/calcul/", pellicule.PREFIXE + "/",
                                             migrer.PREFIXE + "/", "/calcul/"))):
        A_TRAITER.oublier()
    return r


app.include_router(scans.ecran)          # 1.0.0 : /api/dater-scans/… (session)
app.include_router(pellicule.ecran)      # 1.0.0 : /api/dater-pellicule/… (session)
app.include_router(migrer.ecran)         # 1.0.0 : /api/migrer/… (session)
app.include_router(migrer.pc)            # 1.0.0 : /calcul/… (encodeur du PC, jeton)
app.include_router(scans.programmes)     # 1.0.0 : /api/calcul/… (PC) et /api/etat (carnet), portes à jeton


# ================================================================ zone d'attente (étape 2)

@app.post("/api/prises", status_code=201)
async def recevoir_prise(meta: str = Form(...), rendu: UploadFile | None = File(None), source: UploadFile | None = File(None)):
    """Reçoit une prise de l'iPhone. Réponse 201 = prise en sécurité sur le NAS (l'iPhone peut l'effacer
    de sa file). Un renvoi du même identifiant répond aussi 201, avec « deja ».
    0.11.0 : l'iPhone n'envoie plus que l'original (source) et les coins ; le NAS fait le rendu (file de rendu).
    Une prise d'une version antérieure arrive encore avec son rendu, gardé tel quel."""
    try:
        donnees = json.loads(meta)
        corps_rendu = await _lire_plafonne(rendu, "rendu") if rendu else None
        corps_source = await _lire_plafonne(source, "source") if source else None
        r = await asyncio.to_thread(ETAT["attente"].recevoir, donnees, corps_rendu, corps_source)
        if r.pop("a_rendre", False):
            ETAT["rendeur"].signaler()
        A_TRAITER.oublier()
        return r
    except ErreurEspace as e:                # 507 : l'iPhone garde la prise et réessaie plus tard
        raise HTTPException(507, str(e))
    except (ErreurPrise, json.JSONDecodeError, TypeError, ValueError) as e:
        raise HTTPException(422, str(e) or "Prise illisible.")


async def _lire_plafonne(fichier: UploadFile, nom: str) -> bytes:
    """0.7.6 (M35) : jamais plus de TAILLE_MAX + 1 octets en mémoire ; taille annoncée vérifiée avant toute lecture.
    Les pixels (PIXELS_MAX) sont lus dans l'en-tête par Attente.recevoir, sans décoder l'image."""
    if fichier.size is not None and fichier.size > TAILLE_MAX:
        raise ErreurPrise(f"Fichier {nom} trop lourd.")
    contenu = await fichier.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise ErreurPrise(f"Fichier {nom} trop lourd.")
    return contenu


@app.get("/api/sections")
def sections():
    return {"sections": ETAT["attente"].sections()}


@app.get("/api/sections/{section}/prises")
def prises_de_section(section: str):
    return {"prises": ETAT["attente"].prises(section)}


@app.get("/api/prises/{pid}/{quoi}.jpg")
def image_de_prise(pid: str, quoi: str):
    chemin = ETAT["attente"].vignette(pid) if quoi == "vignette" else ETAT["attente"].fichier(pid, quoi)
    if not chemin:
        raise HTTPException(404, "Prise introuvable.")
    return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/prises/{pid}/recadrage")
async def recadrer_prise(pid: str, coins: str = Form(...), rendu: UploadFile | None = File(None)):
    """0.10.0 : nouveau rendu d'une prise depuis l'original et quatre coins placés à la main (revue).
    0.11.0 : le NAS refait le rendu lui-même (même recette que la file de rendu) ; un rendu envoyé par une
    interface 0.10.x est encore accepté. N'écrit rien dans Immich ; l'original reste celui reçu."""
    try:
        points = json.loads(coins)
        if rendu is not None:
            corps = await _lire_plafonne(rendu, "rendu")
        else:
            info = ETAT["attente"].pour_rendu(pid)
            if not info:
                raise HTTPException(404, "Prise introuvable, déjà envoyée ou sans image d'origine.")
            ETAT["attente"].valider_coins(points)
            corps = await asyncio.to_thread(rendre, info["source"].read_bytes(), points, info["filtre"], info["intensite"])
        r = await asyncio.to_thread(ETAT["attente"].recadrer, pid, points, corps)
    except ErreurRendu as e:
        raise HTTPException(422, str(e))
    except (ErreurPrise, json.JSONDecodeError, TypeError, ValueError) as e:
        raise HTTPException(422, str(e) or "Recadrage illisible.")
    if not r:
        raise HTTPException(404, "Prise introuvable, déjà envoyée ou sans image d'origine.")
    return r


@app.patch("/api/prises/{pid}")
def modifier_prise(pid: str, corps: dict = Body(...)):
    """Rotation à la main à la revue (quarts de tour, sens horaire). N'écrit rien dans Immich."""
    if "rotation" not in corps or not ETAT["attente"].tourner(pid, int(corps["rotation"])):
        raise HTTPException(404, "Prise introuvable ou déjà envoyée.")
    return {"ok": True}


@app.post("/api/sections/{sid}/envoyer", status_code=202)
def envoyer_section(sid: str, corps: dict = Body(default={})):
    """Date la section et l'envoie dans Immich (en arrière-plan ; l'état se lit dans /api/sections).
    Une section « incomplète » est relancée avec sa date : les photos déjà envoyées ne repartent pas."""
    exiger_ecriture("Immich")
    try:
        ETAT["envoyeur"].lancer(sid, int(corps.get("annee") or 0), int(corps.get("mois") or 0), bool(corps.get("non_datee")))
    except ErreurEnvoi as e:
        raise HTTPException(409, str(e))
    A_TRAITER.oublier()
    return {"ok": True}


# ================================================================ réglages (0.4.1 ; 0.7.0 : seule source)
# Réglages internes de l'appli : les changer ou les restaurer est permis même en lecture seule
# (la lecture seule ne protège qu'Immich).

def valider_reglages(valeurs: dict) -> dict:
    """Vérifie les réglages reçus (écran ou sauvegarde) ; seules les clés connues comptent. HTTPException 400 sinon."""
    propres = {}
    for k, v in valeurs.items():
        if k not in REGLAGES or k in DEFAUTS:      # « purge_jours » (entier) est vérifié plus bas
            continue
        if not isinstance(v, str):
            raise HTTPException(400, f"Valeur refusée pour « {k} » : texte attendu.")
        propres[k] = v.strip()
    if "libelle" in propres:
        libelle = propres["libelle"]
        if not libelle or len(libelle) > 80:
            raise HTTPException(400, "Libellé obligatoire (80 caractères au plus).")
        if "/" in libelle or "\\" in libelle:
            raise HTTPException(400, "Le libellé ne peut pas contenir « / » : il sépare les niveaux du tag.")
    if "migrer_coupe" in valeurs:
        v = valeurs["migrer_coupe"]
        if v not in (True, False, "oui", "non"):
            raise HTTPException(400, "Migrer coupé : oui ou non.")
        propres["migrer_coupe"] = "oui" if v in (True, "oui") else "non"
    if "purge_jours" in valeurs:
        v = valeurs["purge_jours"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= PURGE_MAX:
            raise HTTPException(400, f"Purge de la zone d'attente : nombre entier de jours, de 1 à {PURGE_MAX}.")
        propres["purge_jours"] = v
    if len(propres.get("album_non_datees", "")) > 120:
        raise HTTPException(400, "Album des non datées : 120 caractères au plus.")
    return propres


def appliquer_reglages(propres: dict) -> dict:
    for k, v in propres.items():
        ETAT["attente"].regler(k, str(v))
    return reglages_actuels()


@app.get("/api/reglages")
def lire_reglages():
    return reglages_actuels()


@app.put("/api/reglages")
def changer_reglages(corps=Body(...)):
    """Noms utilisés aux prochains envois (rien n'est renommé dans Immich). N'écrit que dans la base de l'appli.
    Seules les clés envoyées changent."""
    if not isinstance(corps, dict):
        raise HTTPException(400, "Réglages attendus sous la forme {clé: valeur}.")
    return appliquer_reglages(valider_reglages(corps))


# ================================================================ sauvegarde (0.7.0, contrat de sauvegarde 1)
# 1.0.0 (tranche 2) : les réglages d'usage de Dater › Scans voyagent dans la même sauvegarde, préfixés « scans_ »
# (scans_tag_prefixe, scans_synchro_minutes, scans_album_non_datees, scans_modele_album, scans_libelles).
PREFIXE_SCANS = "scans_"
PREFIXE_PELLICULE = "pellicule_"         # 1.0.0 (tranche 3) : pellicule_sous_dossier, pellicule_tolerance_jours
PREFIXE_MIGRER = "migrer_"               # 1.0.0 (tranche 4) : migrer_exclus, migrer_auto_demandes


def reglages_sauves() -> dict:
    r = dict(reglages_actuels())
    if scans.pret():
        r.update({PREFIXE_SCANS + k: v for k, v in scans.m().reglages().items()})
    if modules.est_actif("dater_pellicule") and pellicule_reglages.USAGE is not None:
        r.update({PREFIXE_PELLICULE + k: v for k, v in pellicule_reglages.USAGE.tout().items()})
    if migrer.pret():
        r.update({PREFIXE_MIGRER + k: v for k, v in migrer.t().reglages_tout().items()})
    return r


@app.get("/externe/sauvegarde")
def externe_sauvegarde(request: Request):
    """Lue chaque nuit par l'Anneau, avec le jeton commun. Réglages publics et version seulement."""
    acceptes = maison.jetons()
    if not acceptes:
        raise HTTPException(404, "Not Found")                 # MAISON_JETON vide : porte fermée
    if not maison.jeton_valide(maison.jeton_propose(request.headers), acceptes):
        raise HTTPException(401, "Jeton commun manquant ou invalide.")
    return maison.sauvegarde(APPLI, __version__, reglages_sauves(), exclus=EXCLUS_SAUVEGARDE)


def _demander_anneau(le: str = "") -> dict:
    """Demande à l'Anneau ; ses pannes deviennent des messages clairs (404 rien à restaurer, 503 injoignable)."""
    if le and not JOUR.match(le):
        raise HTTPException(400, "Date attendue sous la forme AAAA-MM-JJ.")
    if not maison.jeton_a_envoyer():
        raise HTTPException(503, "MAISON_JETON n'est pas posé dans la stack : l'Anneau ne peut pas être interrogé.")
    try:
        reponse = maison.lire_sauvegarde(APPLI, le, lire=ETAT.get("lire_anneau"))
    except Exception as exc:                                  # noqa: BLE001 — urllib, réseau, JSON…
        if getattr(exc, "code", None) == 404:
            raise HTTPException(404, "L'Anneau n'a aucune sauvegarde de Chambre noire"
                                     f"{' le ' + le if le else ''}.") from exc
        raise HTTPException(503, "L'Anneau ne répond pas : restauration impossible pour l'instant "
                                 f"({exc.__class__.__name__}).") from exc
    if not isinstance(reponse, dict):
        raise HTTPException(503, "Réponse de l'Anneau illisible.")
    if le and not isinstance(reponse.get("reglages"), dict):
        raise HTTPException(404, f"L'Anneau n'a aucune sauvegarde de Chambre noire le {le}.")
    return reponse


@app.get("/api/restaurer")
def restaurer_voir(le: str = ""):
    if not le:
        dates = _demander_anneau().get("dates") or []
        return {"dates": [d for d in dates if isinstance(d, str)]}
    sauve = _demander_anneau(le)
    return {"le": le, "version": sauve.get("version", ""),
            "differences": maison.differences(reglages_sauves(), sauve["reglages"], EXCLUS_SAUVEGARDE)}


@app.post("/api/restaurer")
def restaurer(corps=Body(...)):
    """Applique les réglages d'une sauvegarde de l'Anneau qui diffèrent de l'actuel (réglages seulement)."""
    le = str(corps.get("le", "")) if isinstance(corps, dict) else ""
    if not le:
        raise HTTPException(400, "Choisis la date de la sauvegarde à restaurer.")
    sauve = _demander_anneau(le)
    diffs = maison.differences(reglages_sauves(), sauve["reglages"], EXCLUS_SAUVEGARDE)
    des_scans = {d["cle"][len(PREFIXE_SCANS):]: d["sauve"] for d in diffs if d["cle"].startswith(PREFIXE_SCANS)}
    de_pellicule = {d["cle"][len(PREFIXE_PELLICULE):]: d["sauve"] for d in diffs if d["cle"].startswith(PREFIXE_PELLICULE)}
    de_migrer = {d["cle"][len(PREFIXE_MIGRER):]: d["sauve"] for d in diffs
                 if d["cle"].startswith(PREFIXE_MIGRER) and d["cle"] != "migrer_coupe"}
    propres = valider_reglages({d["cle"]: d["sauve"] for d in diffs
                                if not d["cle"].startswith((PREFIXE_SCANS, PREFIXE_PELLICULE))
                                and (d["cle"] == "migrer_coupe" or not d["cle"].startswith(PREFIXE_MIGRER))})
    try:
        pellicule_reglages.verifier(de_pellicule)   # tout est vérifié avant la première écriture
    except ValueError as exc:
        raise HTTPException(400, f"Sauvegarde du {le} inutilisable : {exc}") from None
    if des_scans and scans.pret():
        scans.m().changer_reglages(des_scans)       # vérifie tout avant d'écrire ; refus : 400, rien n'est changé
    if de_pellicule:
        pellicule.changer_reglages_verifies(de_pellicule, f"Restauré depuis la sauvegarde du {le}")
    if de_migrer and migrer.pret():
        try:
            migrer.t().changer_reglages(de_migrer, par=f"Réglage restauré (sauvegarde du {le})")
        except ValueError as exc:
            raise HTTPException(400, f"Sauvegarde du {le} inutilisable : {exc}") from None
    reglages = appliquer_reglages(propres)
    appliques = (sorted(propres) + (sorted(PREFIXE_SCANS + k for k in des_scans) if scans.pret() else [])
                 + sorted(PREFIXE_PELLICULE + k for k in de_pellicule)
                 + (sorted(PREFIXE_MIGRER + k for k in de_migrer) if migrer.pret() else []))
    if appliques:
        ETAT["attente"].noter("", "restauration", {"le": le, "cles": appliques})
    return {"le": le, "appliques": appliques, "reglages": reglages}


@app.get("/api/journal")
def journal():
    return {"journal": ETAT["attente"].journal()}


@app.post("/api/journal/{jid}/annuler")
def annuler_envoi(jid: int):
    """Retire de l'album et du tag, puis met à la corbeille d'Immich (30 jours), les seules photos de cet envoi."""
    exiger_ecriture("Immich")
    try:
        r = ETAT["envoyeur"].annuler(jid)
        A_TRAITER.oublier()
        return r
    except ErreurEnvoi as e:
        raise HTTPException(409, str(e))


@app.delete("/api/prises/{pid}")
def retirer_prise(pid: str):
    """Retire une prise pas encore envoyée (ratée, en double). N'écrit rien dans Immich."""
    if not ETAT["attente"].retirer(pid):
        raise HTTPException(404, "Prise introuvable ou déjà envoyée.")
    A_TRAITER.oublier()
    return {"ok": True}


# ================================================================ interface

# socle 0.12.5 : adresses lues par des programmes, jamais la page d'accueil ; 1.0.0 : + calcul (encodeur du PC)
PREFIXES_MACHINE = ("api", "ha", "externe", "calcul")


@app.get("/{chemin:path}")
def interface(chemin: str):
    # socle 0.12.5 : une adresse de programme inconnue répond 404 en JSON. Avant, elle recevait index.html en 200 :
    # l'écran n'arrivait pas à lire le JSON et restait sur « Lecture… » (audit du 12/12/2026).
    if chemin.split("/", 1)[0] in PREFIXES_MACHINE:
        raise HTTPException(404, "Adresse inconnue.")
    statique = ETAT["cfg"].static
    fichier = (statique / chemin).resolve() if chemin else None
    if fichier and fichier.is_file() and statique.resolve() in fichier.parents:
        return FileResponse(fichier)
    index = statique / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Interface non compilée."}, status_code=404)
