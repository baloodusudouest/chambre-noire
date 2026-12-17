"""Réglages du module Dater › Pellicule (ancienne Éphéméride 3.5.0) dans Chambre noire 1.0.0 (tranche 3, 17/12/2026).

Même rôle et mêmes noms que `app/reglages.py` d'Éphéméride : le reste du module lit tout par le module (`R.SCAN_DIR`,
`R.LOG_FILE`…), jamais par `from … import`. Changements :
- les variables sont celles de Chambre noire : `CHAMBRE_NOIRE_PHOTOS` (ancien `LOCAL_ROOT`, défaut `/photos`),
  `CHAMBRE_NOIRE_IMMICH_URL` et `CHAMBRE_NOIRE_IMMICH_CLE` (une seule clé), `CHAMBRE_NOIRE_IMMICH_PHOTOS` (ancien
  `IMMICH_ROOT` : le dossier des photos vu depuis Immich), `CHAMBRE_NOIRE_ORIGINAUX` (ancien `ORIGINALS_DIR`) ;
- l'état vit dans `<données>/dater-pellicule/` (fichiers JSON et CSV d'Éphéméride gardés tels quels, décision de la
  porte 2) ; `configurer()` le prépare au démarrage de Chambre noire (rien n'est créé sur le disque à l'import) ;
- pas de mot de passe propre (celui de Chambre noire) ; la lecture seule est celle de Chambre noire, posée par
  `configurer()`.
"""
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import maison


def _env(nom: str, defaut: str = "") -> str:
    return os.environ.get(nom, defaut).strip()


LOCAL_ROOT = Path(_env("CHAMBRE_NOIRE_PHOTOS", "/photos") or "/photos")
IMMICH_URL = _env("CHAMBRE_NOIRE_IMMICH_URL", "http://immich_server:2283").rstrip("/")
IMMICH_API_KEY = _env("CHAMBRE_NOIRE_IMMICH_CLE")
IMMICH_ROOT = _env("CHAMBRE_NOIRE_IMMICH_PHOTOS").rstrip("/")   # dossier des photos tel que vu par Immich
TZ = ZoneInfo(os.environ.get("TZ", "Europe/Paris"))
ORIGINALS_DIR = _env("CHAMBRE_NOIRE_ORIGINAUX")                 # vide : originaux convertis supprimés

LECTURE_SEULE = maison.lecture_seule("CHAMBRE_NOIRE_LECTURE_SEULE")
ORIGINE_LECTURE_SEULE = maison.origine_lecture_seule("CHAMBRE_NOIRE_LECTURE_SEULE")
PASSWORD = "chambre-noire"            # plus lu : la session est celle de Chambre noire (gardé pour le code repris)
SANS_MOT_DE_PASSE = ""

VOISINES_MIN = 2         # nombre minimal d'autres photos datées pour juger la cohérence
VOISINES_PART = 0.5      # part minimale du jour dominant pour le proposer

# ---------------------------------------------------------------- réglages d'usage (écran Réglages)
APPLI_ID = "verif-dates-photos"
DEFAUTS = {"sous_dossier": "Pellicule", "tolerance_jours": 1}
ANCIENNES_VARIABLES = {"sous_dossier": "SCAN_SUBDIR", "tolerance_jours": "TOLERANCE_DAYS"}
TOLERANCE_MAX = 366
EXCLUS_SAUVEGARDE = ("lecture_seule", "lecture_seule_origine", "originaux_gardes", "dossier_present")


def _chemins(base: Path) -> None:
    """Tous les fichiers d'état sous `base` (le dossier du module)."""
    global DATA_DIR, THUMBS, RESULTS_FILE, LOG_FILE, CORRECTED_FILE, CACHE_FILE, META_FILE, REGLAGES_FILE
    global CLEANED_DIR, DOUBLONS_DIR, AVANT_DATE_DIR, VALIDATED_FILE, REALIGNED_FILE
    DATA_DIR = Path(base)
    THUMBS = DATA_DIR / "thumbs"
    RESULTS_FILE = DATA_DIR / "results.json"
    LOG_FILE = DATA_DIR / "corrections.csv"
    CORRECTED_FILE = DATA_DIR / "corrigees.json"   # photos corrigées (section « Déjà corrigées »)
    CACHE_FILE = DATA_DIR / "cache.json"           # résultat par fichier (taille + date de modification)
    META_FILE = DATA_DIR / "mesures.json"          # durées et volumes de la dernière analyse
    REGLAGES_FILE = DATA_DIR / "reglages.json"
    CLEANED_DIR = DATA_DIR / "originaux-nettoyes"  # JPEG d'origine avant retrait des octets parasites
    DOUBLONS_DIR = DATA_DIR / "doublons"           # fichiers mal nommés identiques à un fichier déjà présent
    AVANT_DATE_DIR = DATA_DIR / "originaux-avant-date"   # copie de chaque photo avant la première écriture de sa date
    VALIDATED_FILE = DATA_DIR / "validees.json"
    REALIGNED_FILE = DATA_DIR / "videos-realignees.json"


def dossier_du_module(donnees: Path | str | None = None) -> Path:
    return Path(donnees or _env("CHAMBRE_NOIRE_DATA", "/data") or "/data") / "dater-pellicule"


_chemins(dossier_du_module())
USAGE: "maison.Reglages | None" = None


def configurer(donnees: Path | str | None = None, lecture_seule: bool | None = None, origine: str | None = None) -> None:
    """Au démarrage de Chambre noire : dossier d'état du module (créé), réglages d'usage lus, lecture seule de l'appli."""
    global USAGE, LECTURE_SEULE, ORIGINE_LECTURE_SEULE
    _chemins(dossier_du_module(donnees))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS.mkdir(parents=True, exist_ok=True)
    USAGE = maison.Reglages(REGLAGES_FILE, DEFAUTS, ANCIENNES_VARIABLES)
    if lecture_seule is not None:
        LECTURE_SEULE = bool(lecture_seule)
        ORIGINE_LECTURE_SEULE = (origine or "appli") if lecture_seule else ""
    appliquer()


def verifier(valeurs: dict) -> dict:
    """Contrôle des valeurs reçues de l'écran ou d'une sauvegarde ; ValueError avec un message clair sinon."""
    if not isinstance(valeurs, dict):
        raise ValueError("Réglages attendus sous la forme {clé: valeur}.")
    propres = {}
    if "tolerance_jours" in valeurs:
        v = valeurs["tolerance_jours"]
        if isinstance(v, bool) or not isinstance(v, (int, str)) or not str(v).strip().lstrip("-").isdigit():
            raise ValueError("tolerance_jours : nombre entier de jours attendu.")
        v = int(str(v).strip())
        if not 0 <= v <= TOLERANCE_MAX:
            raise ValueError(f"tolerance_jours : entre 0 et {TOLERANCE_MAX} jours.")
        propres["tolerance_jours"] = v
    if "sous_dossier" in valeurs:
        v = valeurs["sous_dossier"]
        if not isinstance(v, str):
            raise ValueError("sous_dossier : texte attendu (nom du dossier dans le dossier des photos).")
        v = v.strip().strip("/")
        morceaux = v.split("/")
        if v.startswith("~") or "\\" in v or ":" in v or (v and any(m in ("", ".", "..") for m in morceaux)):
            raise ValueError("sous_dossier : un dossier à l'intérieur du dossier des photos, sans « .. » ni chemin complet.")
        propres["sous_dossier"] = v
    return propres


def appliquer() -> None:
    """Recopie les réglages d'usage dans R.SCAN_DIR et R.TOLERANCE_DAYS : effet immédiat, sans redémarrer."""
    global SCAN_DIR, TOLERANCE_DAYS
    valeurs = USAGE.tout() if USAGE else dict(DEFAUTS)
    SCAN_DIR = LOCAL_ROOT / valeurs["sous_dossier"] if valeurs["sous_dossier"] else LOCAL_ROOT
    TOLERANCE_DAYS = int(valeurs["tolerance_jours"])


def changer(valeurs: dict) -> dict:
    propres = verifier(valeurs)
    tout = USAGE.changer(propres)
    appliquer()
    return tout


SCAN_DIR: Path = LOCAL_ROOT
TOLERANCE_DAYS: int = 1
appliquer()


PHOTO_EXT = {"jpg", "jpeg", "heic", "heif", "png", "webp", "gif", "tif", "tiff"}
VIDEO_EXT = {"mov", "mp4", "m4v", "3gp", "avi", "mkv", "mts", "m2ts"}
RAW_EXT = {"dng", "cr2", "cr3", "nef", "arw", "orf", "rw2", "raf", "pef", "srw"}
ALL_EXT = PHOTO_EXT | VIDEO_EXT | RAW_EXT
NEEDS_MP4 = {"avi", "mts", "m2ts", "mkv"}   # exiftool ne sait pas y écrire de date
QUICKTIME_EXT = {"mov", "mp4", "m4v", "3gp"}
READ_TAGS = ["-DateTimeOriginal", "-CreationDate", "-CreateDate", "-MediaCreateDate", "-FileModifyDate",
             "-FileTypeExtension", "-Error", "-Warning"]
EXT_EQUIV = [{"jpg", "jpeg"}, {"tif", "tiff"}, {"heic", "heif"}, {"mts", "m2ts", "m2t", "ts"},
             {"mov", "mp4", "m4v", "3gp", "qt"}]
DATE_PRIORITY = ["DateTimeOriginal", "CreationDate", "CreateDate", "MediaCreateDate"]
FMT = "%Y-%m-%d %H:%M:%S"
SKIP_DIRS = {"@eaDir", "#recycle", "#snapshot"}
CHUNK = 100   # fichiers par appel exiftool : assez gros pour être rapide, assez petit pour la barre
