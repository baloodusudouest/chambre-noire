"""Cœur de Millésime : synchronisation avec Immich, file de calcul, écriture, Nommer, frise, état.

Chambre noire 1.0.0 (tranche 2, 17/12/2026) : module Dater › Scans. Copie de Millésime 2.18.1 ; seuls changements :
`maison` vient de l'appli (`from .. import maison`) et les noms des non datées sont lus dans Numériser, dans la même
appli (`cfg.noms_internes`), au lieu de /externe/noms.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import logging
import os
import re
import threading
from collections import OrderedDict
from datetime import datetime

from PIL import Image

from . import estimation as est
from .. import maison
from .base import Base
from .config import REPRISES, Config
from .immich import ErreurImmich, Immich

log = logging.getLogger("millesime")


def maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


_DATE_DANS_NOM = re.compile(r"(?<!\d)((?:19|20)\d{2})[-_. ]?(0[1-9]|1[0-2])[-_. ]?(0[1-9]|[12]\d|3[01])(?!\d)")


# 2.4.0-2.5.0 : une date lue dans un nom de dossier, de sous-dossier ou d'album (jamais le nom du fichier) :
#   …/1983/01/…, …/1983-07 Vacances/…, « Noël 1992 chez mamie », « juillet 1985 », « 1989-1992 ».
_MOIS_NOMS = {"janv": 1, "janvier": 1, "fev": 2, "fevr": 2, "fevrier": 2, "mars": 3, "avr": 4, "avril": 4, "mai": 5,
              "juin": 6, "juil": 7, "juillet": 7, "aout": 8, "sept": 9, "septembre": 9, "oct": 10, "octobre": 10,
              "nov": 11, "novembre": 11, "dec": 12, "decembre": 12}
_MOIS_ANNEE = re.compile(r"\b(" + "|".join(sorted(_MOIS_NOMS, key=len, reverse=True)) + r")\.?\s+(1[89]\d{2}|20\d{2})\b")
_ANNEE_MOIS = re.compile(r"^(1[89]\d{2}|20\d{2})[-_. ](0[1-9]|1[0-2])(?:\b|$)")
_ANNEE = re.compile(r"(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)")
_MOIS = re.compile(r"^(0[1-9]|1[0-2])(?:\b|$)")
# 2.7.3 : un jour précis dans le nom : « 1985-12-25 Noël », « 25.12.1985 », « 9 avril 1988 »
_AMJ = re.compile(r"(?<!\d)(1[89]\d{2}|20\d{2})[-_.](0[1-9]|1[0-2])[-_.](0[1-9]|[12]\d|3[01])(?!\d)")
_JMA = re.compile(r"(?<!\d)(0?[1-9]|[12]\d|3[01])[-_./](0?[1-9]|1[0-2])[-_./](1[89]\d{2}|20\d{2})(?!\d)")
_J_MOIS_A = re.compile(r"(?<!\d)(0?[1-9]|[12]\d|3[01])(?:er)?\s+(" + "|".join(sorted(_MOIS_NOMS, key=len, reverse=True))
                       + r")\.?\s+(1[89]\d{2}|20\d{2})\b")


def _jour(a: str, mo: str | int, j: str) -> str | None:
    try:
        d = datetime(int(a), int(mo), int(j))
    except ValueError:
        return None
    return d.strftime("%Y-%m-%d") if d <= datetime.now() else None
ECART_MAX = 20                                       # « 1923-2023 » ne dit rien d'une photo
# un nom de lot dit quand la photo a été numérisée, importée ou sauvegardée, pas quand elle a été prise
_LOT = re.compile(r"\b(numeris\w*|scans?|scanne\w*|import\w*|sauvegardes?|backups?|exports?|telecharg\w*)\b")


def _sans_accents(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def date_d_un_nom(nom: str, suivant: str = "") -> str | None:
    """« AAAA-MM-JJ » (2.7.3), « AAAA-MM », « AAAA » ou « AAAA/AAAA » (une fourchette) lue dans un nom ; `suivant` : le sous-dossier
    qui suit, pour « …/1983/01/… ». None si le nom ne dit pas de date. 2.18.1 : jamais 1900 (date fictive des non datés)."""
    d = _date_d_un_nom(nom, suivant)
    return None if d and d.startswith(ANNEE_NON_DATEE) and "/" not in d else d


def _date_d_un_nom(nom: str, suivant: str = "") -> str | None:
    n = _sans_accents(nom.strip())
    if _LOT.search(n):
        return None                                  # « Numérisations 2010 » : l'année du scan, pas de la photo
    maintenant_ = datetime.now().year
    for motif, ordre in ((_AMJ, "amj"), (_JMA, "jma"), (_J_MOIS_A, "jnoma")):
        m = motif.search(n)
        if m:
            g = m.groups()
            jour = (_jour(g[0], g[1], g[2]) if ordre == "amj" else _jour(g[2], g[1], g[0]) if ordre == "jma"
                    else _jour(g[2], _MOIS_NOMS[g[1]], g[0]))
            if jour:
                return jour
    m = _MOIS_ANNEE.search(n)
    if m and int(m.group(2)) <= maintenant_:
        return f"{m.group(2)}-{_MOIS_NOMS[m.group(1)]:02d}"
    m = _ANNEE_MOIS.match(n)
    if m and int(m.group(1)) <= maintenant_:
        return f"{m.group(1)}-{m.group(2)}"
    annees = sorted({int(a) for a in _ANNEE.findall(n) if 1850 <= int(a) <= maintenant_})
    if not annees or annees[-1] - annees[0] > ECART_MAX:
        return None
    if len(annees) == 1:
        mois = _MOIS.match(suivant.strip()) if re.fullmatch(r"\d{4}", n) and suivant else None
        return f"{annees[0]}-{mois.group(1)}" if mois else str(annees[0])
    return f"{annees[0]}/{annees[-1]}"


# 2.18.1 : un fichier du stockage d'Immich est rangé par son modèle de stockage (« Pellicule/{{y}}/{{album}}/… ») :
# l'année de son dossier est la date qu'Immich lui donne déjà (1900 pour un scan non daté de Chambre noire),
# jamais une date écrite par Julien. Aucune date n'est donc lue dans ces chemins ; celle d'un album reste lue à part.
_STOCKAGE_IMMICH = ("/data/library/", "/usr/src/app/upload/library/", "/usr/src/app/upload/upload/", "/data/upload/")
ANNEE_NON_DATEE = "1900"          # date fictive des scans non datés (Chambre noire) : jamais une date de dossier


def range_par_immich(chemin: str | None) -> bool:
    c = (chemin or "").replace("\\", "/")
    return any(c.startswith(r) or r in c for r in _STOCKAGE_IMMICH)


def date_du_dossier(chemin: str | None) -> str | None:
    """La date du dossier le plus profond du chemin qui en porte une (le nom du fichier ne compte pas).
    2.18.1 : rien pour un fichier rangé par Immich (son dossier redit la date d'Immich)."""
    if range_par_immich(chemin):
        return None
    morceaux = (chemin or "").replace("\\", "/").split("/")[:-1]
    trouvee = None
    for i, m in enumerate(morceaux):
        d = date_d_un_nom(m, morceaux[i + 1] if i + 1 < len(morceaux) else "")
        if d:
            trouvee = d
    return trouvee


def dossier_date(chemin: str | None) -> tuple[str, str] | None:
    """2.6.0 : (le dossier qui porte la date, la date) : « …/Noël 1992 » → (« …/Noël 1992 », « 1992 ») ; pour
    « …/1983/01/… », le dossier est « …/1983/01 ». None si aucun dossier du chemin ne porte de date
    (2.18.1 : ni pour un fichier rangé par Immich)."""
    if range_par_immich(chemin):
        return None
    morceaux = (chemin or "").replace("\\", "/").split("/")[:-1]
    trouve = None
    for i, m in enumerate(morceaux):
        suivant = morceaux[i + 1] if i + 1 < len(morceaux) else ""
        d = date_d_un_nom(m, suivant)
        if d:
            seul = date_d_un_nom(m) or ""
            fin = i + 2 if len(d) == 7 and len(seul) not in (7, 10) else i + 1     # le mois vient du sous-dossier « 01 »
            trouve = ("/".join(morceaux[:fin]), d)
    return trouve


def date_saisie(texte: str) -> str | None:
    """2.7.0 : une date tapée à la main pour un dossier → « AAAA-MM-JJ » écrite : « 1992 » (1er juillet),
    « 07/1992 » ou « 1992-07 » (le 15), « 14/07/1992 » ou « 1992-07-14 ». None si illisible."""
    t = (texte or "").strip()
    m = re.fullmatch(r"(1[89]\d{2}|20\d{2})", t)
    if m:
        return f"{m.group(1)}-07-01"
    m = re.fullmatch(r"(\d{1,2})[/.-](1[89]\d{2}|20\d{2})", t) or re.fullmatch(r"(1[89]\d{2}|20\d{2})-(\d{1,2})", t)
    if m:
        a, mo = (m.group(2), m.group(1)) if len(m.group(1)) <= 2 else (m.group(1), m.group(2))
        return f"{a}-{int(mo):02d}-15" if 1 <= int(mo) <= 12 else None
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](1[89]\d{2}|20\d{2})", t) or re.fullmatch(r"(1[89]\d{2}|20\d{2})-(\d{1,2})-(\d{1,2})", t)
    if m:
        if len(m.group(1)) == 4:
            a, mo, j = m.group(1), m.group(2), m.group(3)
        else:
            j, mo, a = m.group(1), m.group(2), m.group(3)
        try:
            return datetime(int(a), int(mo), int(j)).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def bornes(d: str) -> tuple[int, int]:
    """Les années couvertes par une date de nom : (1985, 1985) ou (1989, 1992)."""
    if "/" in d:
        a, b = d.split("/")
        return int(a), int(b)
    return int(d[:4]), int(d[:4])


def jour_du_dossier(d: str) -> str:
    """La date écrite : le 15 du mois, le 1er juillet pour une année seule, le 1er juillet de l'année du milieu
    pour une fourchette."""
    if len(d) == 10:
        return d                                     # 2.7.3 : le jour lu dans le nom
    if len(d) == 7 and "/" not in d:
        return f"{d}-15"
    a, b = bornes(d)
    return f"{(a + b) // 2}-07-01"


def dates_connues(a: dict, deja_estime: bool = False) -> tuple[str | None, str | None]:
    """La date que la photo porte déjà, hors de toute estimation : celle d'Immich (EXIF) quand ce n'est pas
    le 1900 des scans non datés, et celle écrite dans le nom du fichier (AAAAMMJJ, AAAA-MM-JJ)."""
    brut = ((a.get("exifInfo") or {}).get("dateTimeOriginal") or a.get("localDateTime") or "")[:10]
    connue = brut if re.fullmatch(r"\d{4}-\d{2}-\d{2}", brut) and int(brut[:4]) > 1901 and not deja_estime else None
    m = _DATE_DANS_NOM.search(a.get("originalFileName") or "")
    du_nom = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m and int(m.group(1)) <= datetime.now().year else None
    return connue, du_nom


class ErreurMillesime(Exception):
    pass


# 2.13.0 : dates signalées par les invités de Sillage (contrat 1 entre les deux applis)
SOURCE_AVIS = "avis d'invité"
CONTRAT_SILLAGE = 1
ISSUES_AVIS = ("acceptee", "corrigee", "ecartee")
ACCORD_TOUT_ACCEPTER = 2          # « Tout accepter » : avis à ±2 ans de l'estimation de Millésime


class Cache(OrderedDict):
    def __init__(self, taille: int):
        super().__init__()
        self.taille = taille
        self.verrou = threading.Lock()

    def obtenir(self, cle, fabrique):
        with self.verrou:
            if cle in self:
                self.move_to_end(cle)
                return self[cle]
        val = fabrique()
        with self.verrou:
            self[cle] = val
            while len(self) > self.taille:
                self.popitem(last=False)
        return val


# ---------------------------------------------------------------- réglages d'usage (2.12.0)
REGLAGES_DEFAUTS = {
    "tag_prefixe": "",            # libellé des numérisations (préfixe des tags) ; facultatif si Chambre noire est reliée
    "synchro_minutes": 60,        # relecture d'Immich, en minutes (5 à 1440)
    "album_non_datees": "",       # album des scans tagués non datés (2.2.0)
    "modele_album": "",           # album par année, doit contenir {annee} (2.2.0)
    "libelles": [],               # libellés suivis (2.10.0)
}
CLES_LIBELLE = ("libelle", "tag_non_datee", "album_non_datees")
ACTIONS_REGLAGES = ("reglage_repris", "reglages_restaures")
# Clés de la table `reglages` qui ne sont pas des réglages d'usage et ne sortent jamais de Millésime
EXCLUS_SAUVEGARDE = ("session_generation", "chambre_noire_noms", "chambre_noire_erreur", "derniere_synchro",
                     "dernier_calcul", "carnet_vu", "ha_vu")


def _valider_reglage(cle: str, valeur, relie: bool = True, tag_nd: str = "Non datée", libre: bool = False):
    """Vérifie un réglage et rend sa valeur propre ; ErreurMillesime (message clair) sinon.
    `libre` : reprise depuis une ancienne variable, sans exiger ce qu'elle n'exigeait pas."""
    def texte(v, nom):
        if not isinstance(v, str):
            raise ErreurMillesime(f"Réglage « {nom} » : texte attendu.")
        v = v.strip()
        if len(v) > 120:
            raise ErreurMillesime(f"Réglage « {nom} » : 120 caractères au plus.")
        return v
    if cle == "tag_prefixe":
        v = texte(valeur, cle)
        if "/" in v:
            raise ErreurMillesime("Réglage « tag_prefixe » : pas de « / » (il sépare les niveaux du tag).")
        if not v and not relie and not libre:
            raise ErreurMillesime("Réglage « tag_prefixe » : à remplir tant que Chambre noire n'est pas reliée.")
        return v
    if cle == "synchro_minutes":
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            raise ErreurMillesime("Réglage « synchro_minutes » : nombre entier de minutes attendu.")
        if not 5 <= valeur <= 1440:
            raise ErreurMillesime("Réglage « synchro_minutes » : entre 5 et 1440 minutes.")
        return valeur
    if cle == "album_non_datees":
        return texte(valeur, cle)
    if cle == "modele_album":
        v = texte(valeur, cle)
        if v and "{annee}" not in v:
            raise ErreurMillesime("Réglage « modele_album » : doit contenir {annee}, par exemple « {annee} Numérisation ».")
        return v
    if cle == "libelles":
        if not isinstance(valeur, list):
            raise ErreurMillesime("Réglage « libelles » : liste attendue.")
        propres, vus = [], set()
        for x in valeur:
            if isinstance(x, str):
                x = {"libelle": x}
            if not isinstance(x, dict) or not isinstance(x.get("libelle"), str):
                raise ErreurMillesime("Réglage « libelles » : chaque libellé est un texte ou un objet avec « libelle ».")
            lib = x["libelle"].strip()
            if not lib or "/" in lib or len(lib) > 80:
                raise ErreurMillesime("Réglage « libelles » : libellé vide, trop long ou avec « / ».")
            if lib in vus:
                continue
            vus.add(lib)
            tnd, alb = x.get("tag_non_datee") or f"{lib}/{tag_nd}", x.get("album_non_datees") or f"Non datées {lib}"
            if not isinstance(tnd, str) or not isinstance(alb, str):
                raise ErreurMillesime("Réglage « libelles » : tag et album sont des textes.")
            propres.append({"libelle": lib, "tag_non_datee": tnd.strip(), "album_non_datees": alb.strip()})
        return propres
    raise ErreurMillesime(f"Réglage inconnu : {cle}.")


class Millesime:
    def __init__(self, cfg: Config, immich: Immich | None = None):
        self.cfg = cfg
        self.base = Base(cfg.etat_dir / "millesime.db")
        self.immich = immich or Immich(cfg.immich_url, cfg.immich_cle, cfg.lecture_seule)
        self.verrou_synchro = threading.Lock()
        self.apercus = Cache(24)
        self.vignettes = Cache(600)                  # 2.6.0 : grilles de « Datables par le nom »
        self.visages_immich = Cache(256)
        self.suggestions_cache = None
        self.reveil = threading.Event()             # 2.12.0 : réveille la boucle de synchro quand l'intervalle change
        self._reprendre_reglages()

    # ------------------------------------------------------------------ synchro
    def synchroniser(self, complete: bool = False) -> dict:
        """Relit les scans « Non datée » et datés, leurs visages et les personnes, puis recalcule."""
        if not self.verrou_synchro.acquire(blocking=False):
            raise ErreurMillesime("Synchronisation déjà en cours.")
        try:
            debut = datetime.now()
            self.lire_chambre_noire()
            if not self.tag_prefixe:
                raise ErreurMillesime("Libellé des numérisations inconnu : Chambre noire n'a pas encore répondu et "
                                      "le libellé n'est pas réglé (Réglages › Lecture d'Immich). Rien n'a été modifié.")
            tags = self.immich.tags()
            par_valeur = {(t.get("value") or ""): t for t in tags}
            # 2.10.0 : tous les libellés suivis (l'actuel et les anciens) sont relus.
            suivis = self.libelles()
            trouves = [l for l in suivis if l["tag_non_datee"] in par_valeur]
            perdus = [l for l in suivis if l["tag_non_datee"] not in par_valeur and l.get("vu_le")]
            if perdus or not trouves:
                # 1.5.1 : un nom mal saisi, ou un tag disparu d'Immich, ne doit pas vider la liste des scans en silence.
                # Un libellé jamais trouvé (nouveau, aucun envoi encore) n'arrête rien tant qu'un autre est trouvé.
                manquant = (perdus or suivis)[0]["tag_non_datee"]
                origine = ("le libellé réglé dans Chambre noire (aucun envoi de non datées encore fait ?)" if self.noms_chambre_noire()
                           else "le libellé des numérisations dans Réglages › Lecture d'Immich")
                conseil = ("S'il a été supprimé ou renommé exprès, retire ce libellé dans Réglages › Libellés suivis."
                           if perdus else f"Vérifie {origine}.")
                raise ErreurMillesime(f"Le tag « {manquant} » est introuvable dans Immich. {conseil} Rien n'a été modifié.")
            non_datees = [par_valeur[l["tag_non_datee"]] for l in trouves]
            dates = []
            for l in suivis:
                pref = l["libelle"] + "/"
                for t in tags:
                    v = t.get("value") or ""
                    m = re.fullmatch(re.escape(pref) + r"(\d{4})-(\d{2})(?:-(\d{2}))?", v)
                    if m:
                        dates.append((t, f"{m.group(1)}-{m.group(2)}-{m.group(3) or '15'}"))
            estimees = set()
            for t in tags:
                if (t.get("value") or "").startswith(self.cfg.tag_estimee + "/"):
                    estimees.update(a["id"] for a in self.immich.rechercher({"tagIds": [t["id"]]}))

            vus = set()
            maj: dict[str, str] = {}                     # 2.4.0 : dernière modification de chaque photo dans Immich
            comptes: dict[str, int] = {}
            for non_datee in non_datees:
                photos_nd = self.immich.rechercher({"tagIds": [non_datee["id"]]})
                comptes[non_datee.get("value") or ""] = len(photos_nd)
                for a in photos_nd:
                    vus.add(a["id"])
                    maj[a["id"]] = a.get("updatedAt") or ""
                    envoi = est.parse_date(a.get("createdAt") or a.get("fileCreatedAt"))
                    self._enregistrer_scan(a["id"], "non_datee", None, envoi.isoformat() if envoi else None,
                                           envoi.year if envoi else None, a["id"] in estimees, chemin=a.get("originalPath"))
            for t, d in dates:
                for a in self.immich.rechercher({"tagIds": [t["id"]]}):
                    if a["id"] not in vus:
                        vus.add(a["id"])
                        maj[a["id"]] = a.get("updatedAt") or ""
                        self._enregistrer_scan(a["id"], "datee", d, None, None, False, chemin=a.get("originalPath"))
            # 2.2.0 : les albums et les dossiers choisis dans l'appli. Toutes leurs images sont à dater,
            # sauf celles déjà vues par un tag (le tag passe devant) ; une image déjà estimée est comptée faite.
            for src in self.base.tous("SELECT * FROM sources ORDER BY ajoutee_le"):
                try:
                    photos = self.immich.photos_album(src["ref"]) if src["sorte"] == "album" else self.immich.photos_dossier(src["ref"])
                except ErreurImmich as e:
                    # Un album supprimé ou un dossier parti (migration) : on garde ce qu'on connaît, on le dit
                    log.warning("Source illisible (%s) : %s", src["sorte"], e)
                    vus.update(r["asset_id"] for r in self.base.tous("SELECT asset_id FROM scans WHERE source=?", src["cle"]))
                    continue
                for a in photos:
                    if a["id"] in vus:
                        continue
                    vus.add(a["id"])
                    maj[a["id"]] = a.get("updatedAt") or ""
                    envoi = est.parse_date(a.get("createdAt") or a.get("fileCreatedAt"))
                    self._enregistrer_scan(a["id"], "non_datee", None, envoi.isoformat() if envoi else None,
                                           envoi.year if envoi else None, a["id"] in estimees, source=src["cle"],
                                           chemin=a.get("originalPath"))
                    connue, du_nom = dates_connues(a, a["id"] in estimees)
                    self.base.executer("UPDATE scans SET date_connue=?, date_nom=? WHERE asset_id=?", connue, du_nom, a["id"])
            self._noter_libelles_trouves(comptes)
            # scans disparus d'Immich (ou retagués) : retirés
            for r in self.base.tous("SELECT asset_id FROM scans"):
                if r["asset_id"] not in vus:
                    self.base.executer("DELETE FROM visages WHERE asset_id=?", r["asset_id"])
                    self.base.executer("DELETE FROM scans WHERE asset_id=?", r["asset_id"])
            # 2.4.0 : la date écrite dans le chemin des dossiers ; 2.5.0 : à défaut, dans le titre d'un album
            par_album = self._dates_des_albums()
            for r in self.base.tous("SELECT asset_id, chemin, date_dossier, date_nom_source FROM scans"):
                d, src = date_du_dossier(r["chemin"]), "dossier"
                if not d and r["asset_id"] in par_album:
                    d, src = par_album[r["asset_id"]]
                src = src if d else None
                if (d, src) != (r["date_dossier"], r["date_nom_source"]):
                    self.base.executer("UPDATE scans SET date_dossier=?, date_nom_source=? WHERE asset_id=?", d, src, r["asset_id"])
            # 2.4.0 : synchro légère. Les visages ne sont relus que pour une photo changée dans Immich, jamais lue,
            # ou dont c'est le tour (chaque photo une fois par jour, réparties sur les 24 heures) ; `complete` : toutes.
            # Les noms, dates de naissance et masquages viennent d'une seule lecture des personnes.
            n_visages, relues, heure, lu_le = 0, 0, datetime.now().hour, maintenant()
            for r in self.base.tous("SELECT asset_id, maj_immich, visages_lus_le FROM scans WHERE statut <> 'validee' OR type='datee'"):
                m_ = maj.get(r["asset_id"], "")
                tour = int(hashlib.md5(r["asset_id"].encode()).hexdigest(), 16) % 24 == heure
                if complete or not r["visages_lus_le"] or m_ != (r["maj_immich"] or "") or tour:
                    n_visages += self._synchro_visages(r["asset_id"])
                    relues += 1
                    self.base.executer("UPDATE scans SET maj_immich=?, visages_lus_le=? WHERE asset_id=?", m_, lu_le, r["asset_id"])
            self._rafraichir_personnes()
            cal = est.calibrer(self.base)
            est.recalculer_propositions(self.base, self.cfg.seuil_doute)
            bilan = {"le": maintenant(), "duree_s": round((datetime.now() - debut).total_seconds(), 1),
                     "scans": len(vus), "visages": n_visages, "relues": relues, "complete": complete,
                     "calibrage": cal["version"] if cal else None}
            self.base.ecrire("derniere_synchro", bilan)
            log.info("Synchronisation : %s", bilan)
            return bilan
        finally:
            self.verrou_synchro.release()

    def _enregistrer_scan(self, asset_id, type_, date_tampon, lot, annee_envoi, deja_estime, source=None, chemin=None):
        existant = self.base.un("SELECT * FROM scans WHERE asset_id=?", asset_id)
        if chemin:                                       # 2.3.0 : pour filtrer « Dater » par dossier
            self.base.executer("UPDATE scans SET chemin=? WHERE asset_id=?", chemin, asset_id) if existant else None
        if existant:
            self.base.executer("UPDATE scans SET type=?, date_tampon=?, lot=COALESCE(?, lot), "
                               "annee_envoi=COALESCE(?, annee_envoi), source=? WHERE asset_id=?",
                               type_, date_tampon, lot, annee_envoi, source, asset_id)
            if deja_estime and existant["statut"] != "validee":
                self.base.executer("UPDATE scans SET statut='validee' WHERE asset_id=?", asset_id)
        else:
            self.base.executer("INSERT INTO scans(asset_id, type, date_tampon, lot, annee_envoi, statut, source, chemin) "
                               "VALUES(?,?,?,?,?,?,?,?)", asset_id, type_, date_tampon, lot, annee_envoi,
                               "validee" if deja_estime else ("a_analyser" if type_ == "non_datee" else "datee"), source,
                               chemin)

    def _dates_des_albums(self) -> dict[str, tuple[str, str]]:
        """2.5.0 : les photos des albums dont le titre porte une date (« Vacances 1985 », « juillet 1992 »).
        Une photo dans plusieurs albums datés prend la date la plus précise."""
        res: dict[str, tuple[str, str]] = {}
        try:
            albums = self.immich.albums()
        except ErreurImmich as e:
            log.warning("Albums illisibles : %s", e)
            return res
        precision = lambda d: (0 if "/" in d else len(d), -(bornes(d)[1] - bornes(d)[0]))   # jour > mois > année
        for al in albums:
            d = date_d_un_nom(al.get("albumName") or "")
            if not d:
                continue
            try:
                photos = self.immich.photos_album(al["id"])
            except ErreurImmich:
                continue
            for a in photos:
                avant = res.get(a["id"])
                if not avant or precision(d) > precision(avant[0]):
                    res[a["id"]] = (d, f"album:{al.get('albumName', '').strip()}")
        return res

    def _rafraichir_personnes(self) -> int:
        """2.4.0 : noms, dates de naissance et masquage des personnes des visages connus, en une lecture."""
        try:
            gens = {p["id"]: p for p in self.immich.personnes(masquees=True)}
        except ErreurImmich as e:
            log.warning("Personnes illisibles : %s", e)
            return 0
        changes = 0
        for v in self.base.tous("SELECT DISTINCT person_id, person_nom, naissance, person_masque FROM visages WHERE person_id IS NOT NULL"):
            p = gens.get(v["person_id"])
            if not p:
                continue                              # fusionnée ou supprimée : la relecture de ses photos le dira
            nom, naissance, masque = p.get("name") or None, p.get("birthDate") or None, 1 if p.get("isHidden") else 0
            if (nom, naissance, masque) != (v["person_nom"], v["naissance"], v["person_masque"]):
                self.base.executer("UPDATE visages SET person_nom=?, naissance=?, person_masque=? WHERE person_id=?",
                                   nom, naissance, masque, v["person_id"])
                changes += 1
        if changes:
            self.suggestions_cache = None
        return changes

    def _synchro_visages(self, asset_id: str) -> int:
        faces = self.immich.visages(asset_id)
        ids = set()
        for f in faces:
            p = f.get("person") or {}
            ids.add(f["id"])
            self.base.executer("""
                INSERT INTO visages(face_id, asset_id, person_id, person_nom, naissance, x1, y1, x2, y2, img_w, img_h,
                                    person_masque)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(face_id) DO UPDATE SET person_id=excluded.person_id, person_nom=excluded.person_nom,
                    naissance=excluded.naissance, x1=excluded.x1, y1=excluded.y1, x2=excluded.x2, y2=excluded.y2,
                    img_w=excluded.img_w, img_h=excluded.img_h, person_masque=excluded.person_masque""",
                f["id"], asset_id, p.get("id"), p.get("name") or None, (p.get("birthDate") or None),
                f["boundingBoxX1"], f["boundingBoxY1"], f["boundingBoxX2"], f["boundingBoxY2"],
                f.get("imageWidth"), f.get("imageHeight"), 1 if p.get("isHidden") else 0)
        for r in self.base.tous("SELECT face_id FROM visages WHERE asset_id=?", asset_id):
            if r["face_id"] not in ids:
                self.base.executer("DELETE FROM visages WHERE face_id=?", r["face_id"])
        return len(ids)

    # ------------------------------------------------------------------ calcul (PC)
    def taches(self, n: int = 20) -> list[dict]:
        """Visages à calculer : personne avec date de naissance, âge encore inconnu. Scans datés d'abord (calibrage)."""
        lignes = self.base.tous("""
            SELECT v.face_id, v.asset_id, v.x1, v.y1, v.x2, v.y2, v.img_w, v.img_h FROM visages v
            JOIN scans s ON s.asset_id = v.asset_id
            WHERE v.naissance IS NOT NULL AND v.age_visage IS NULL AND s.statut <> 'validee'
              AND (v.calcule_le IS NULL OR v.calcule_le <> 'erreur')
            ORDER BY CASE s.type WHEN 'datee' THEN 0 ELSE 1 END, v.asset_id LIMIT ?""", n)
        return [{"face_id": l["face_id"], "asset_id": l["asset_id"],
                 "boite": {"x1": l["x1"], "y1": l["y1"], "x2": l["x2"], "y2": l["y2"],
                           "imageWidth": l["img_w"], "imageHeight": l["img_h"]}} for l in lignes]

    VEILLE_SYNCHRO_MINUTES = 15      # relecture d'Immich déclenchée par le PC en veille, au plus souvent
    PC_ACTIF_MINUTES = 12            # le PC est « en veille » s'il a demandé du travail récemment

    def signal_pc(self, veille: bool, machine: str = "") -> dict:
        """Le calculateur vient demander du travail : on le note et, en veille avec une file vide,
        on relance une synchronisation Immich (en arrière-plan) si la dernière date de plus de 15 min."""
        self.base.ecrire("pc_vu", {"le": maintenant(), "veille": bool(veille), "machine": machine[:80]})
        lancee = False
        t = self.compter_taches()
        self._suivre_passe(t["calibrage"] + t["a_dater"])
        if veille and not (t["calibrage"] + t["a_dater"]):
            derniere = (self.base.lire("derniere_synchro") or {}).get("le")
            age = (datetime.now() - datetime.fromisoformat(derniere)).total_seconds() / 60 if derniere else 1e9
            if age >= self.VEILLE_SYNCHRO_MINUTES and not self.verrou_synchro.locked():
                def _synchro():
                    try:
                        self.synchroniser()
                    except Exception as e:  # noqa: BLE001
                        log.warning("Synchronisation demandée par le PC en échec : %s", e)
                threading.Thread(target=_synchro, daemon=True).start()
                lancee = True
        return {"synchro_lancee": lancee}

    def _suivre_passe(self, restants: int, fini: bool = False) -> None:
        """Mémorise l'avancement du calcul en cours (pour la barre de progression)."""
        passe = self.base.lire("pc_passe")
        en_cours = passe and not passe.get("fini")
        if fini or not restants:
            if en_cours:
                self.base.ecrire("pc_passe", {**passe, "restants": 0, "fini": maintenant()})
            return
        if en_cours and (datetime.now() - datetime.fromisoformat(passe.get("maj", passe["debut"]))).total_seconds() > 900:
            en_cours = False   # passe interrompue (PC éteint en route) : on repart de zéro pour l'estimation
        if not en_cours:
            passe = {"debut": maintenant(), "total": restants}
        passe["total"] = max(passe["total"], restants)   # de nouveaux visages peuvent arriver en route
        passe.update(restants=restants, maj=maintenant())
        self.base.ecrire("pc_passe", passe)

    def etat_pc(self) -> dict:
        """État du calculateur pour l'interface :
        indisponible (pas de contact depuis 12 min), disponible (rien à calculer),
        en_attente (des visages attendent, le PC les prendra à son prochain passage, ≤ 5 min),
        en_cours (calcul en route, avec avancement et temps restant estimé)."""
        pc = self.pc_actif()
        t = self.compter_taches()
        restants = t["calibrage"] + t["a_dater"]
        if not pc:
            return {"etat": "jamais_vu", "restants": restants}
        base = {"machine": pc.get("machine") or "", "le": pc["le"], "il_y_a_min": pc["il_y_a_min"], "restants": restants}
        if not pc["actif"]:
            return {**base, "etat": "indisponible"}
        if not restants:
            return {**base, "etat": "disponible"}
        passe = self.base.lire("pc_passe")
        if not passe or passe.get("fini"):
            return {**base, "etat": "en_attente"}
        total = max(passe["total"], restants)
        fait = total - restants
        ecoule = (datetime.now() - datetime.fromisoformat(passe["debut"])).total_seconds()
        reste_min = round(ecoule / fait * restants / 60) if fait else None
        return {**base, "etat": "en_cours", "total": total, "fait": fait,
                "pourcentage": round(100 * fait / total) if total else 0, "reste_min": reste_min,
                "debut": passe["debut"]}

    def pc_actif(self) -> dict | None:
        vu = self.base.lire("pc_vu")
        if not vu:
            return None
        minutes = (datetime.now() - datetime.fromisoformat(vu["le"])).total_seconds() / 60
        return {**vu, "il_y_a_min": round(minutes), "actif": minutes <= self.PC_ACTIF_MINUTES}

    def compter_taches(self) -> dict:
        r = self.base.un("""
            SELECT SUM(CASE WHEN s.type='datee' THEN 1 ELSE 0 END) AS datees,
                   SUM(CASE WHEN s.type='non_datee' THEN 1 ELSE 0 END) AS non_datees
            FROM visages v JOIN scans s ON s.asset_id = v.asset_id
            WHERE v.naissance IS NOT NULL AND v.age_visage IS NULL AND s.statut <> 'validee'
              AND (v.calcule_le IS NULL OR v.calcule_le <> 'erreur')""") or {}
        return {"calibrage": r.get("datees") or 0, "a_dater": r.get("non_datees") or 0}

    def recevoir_resultats(self, resultats: list[dict]) -> dict:
        n = 0
        with self.base.transaction() as cx:
            for r in resultats:
                # 2.12.2 : un âge non fini ou hors de 0-120 (Infinity bloquait toutes les synchronisations) vaut un échec
                for champ in ("age_visage", "age_corps"):
                    v = r.get(champ)
                    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
                                          or not math.isfinite(v) or not 0 <= v <= 120):
                        r = {**r, "age_visage": None} if champ == "age_visage" else {**r, "age_corps": None}
                if r.get("age_visage") is None:
                    # échec du calcul sur ce visage : marqué pour ne pas le redemander en boucle
                    cx.execute("UPDATE visages SET calcule_le='erreur' WHERE face_id=?", (r.get("face_id"),))
                    continue
                n += cx.execute(
                    "UPDATE visages SET age_visage=?, age_corps=?, calcule_le=? WHERE face_id=?",
                    (float(r["age_visage"]), None if r.get("age_corps") is None else float(r["age_corps"]),
                     maintenant(), r["face_id"])).rowcount
        self.base.ecrire("dernier_calcul", {"le": maintenant(), "recus": n, **self.compter_taches()})
        if n:
            est.calibrer(self.base)
            est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        t = self.compter_taches()
        self._suivre_passe(t["calibrage"] + t["a_dater"])
        vu = self.base.lire("pc_vu")
        if vu:
            self.base.ecrire("pc_vu", {**vu, "le": maintenant()})
        return {"enregistres": n, "restants": t}

    # ------------------------------------------------------------------ images
    def vignette(self, asset_id: str) -> bytes:
        return self.vignettes.obtenir(asset_id, lambda: self.immich.vignette(asset_id))

    def apercu(self, asset_id: str) -> bytes:
        return self.apercus.obtenir(asset_id, lambda: self.immich.apercu(asset_id))

    def visage_jpeg(self, asset_id: str, face_id: str, taille: int = 192) -> bytes:
        """Vignette carrée d'un visage (1,4 × la boîte), recadrée dans l'aperçu Immich."""
        v = self.base.un("SELECT * FROM visages WHERE face_id=?", face_id)
        if not v:
            faces = self.visages_immich.obtenir(asset_id, lambda: self.immich.visages(asset_id))
            f = next((x for x in faces if x["id"] == face_id), None)
            if not f:
                raise ErreurMillesime("Visage introuvable.")
            v = {"x1": f["boundingBoxX1"], "y1": f["boundingBoxY1"], "x2": f["boundingBoxX2"],
                 "y2": f["boundingBoxY2"], "img_w": f.get("imageWidth"), "img_h": f.get("imageHeight")}
        img = Image.open(io.BytesIO(self.apercu(asset_id))).convert("RGB")
        sx = img.width / max(1, v["img_w"] or img.width)
        sy = img.height / max(1, v["img_h"] or img.height)
        x1, y1, x2, y2 = v["x1"] * sx, v["y1"] * sy, v["x2"] * sx, v["y2"] * sy
        cote = max(x2 - x1, y2 - y1) * 1.4
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        crop = img.crop(tuple(int(round(c)) for c in (cx - cote / 2, cy - cote / 2, cx + cote / 2, cy + cote / 2)))
        crop = crop.resize((taille, taille), Image.LANCZOS)
        buf = io.BytesIO()
        crop.save(buf, "JPEG", quality=85)
        return buf.getvalue()

    def boite_visage(self, asset_id: str, face_id: str) -> dict:
        """Boîte d'un visage en fractions de l'image (0-1), pour l'encadrer sur la photo en grand."""
        v = self.base.un("SELECT x1, y1, x2, y2, img_w, img_h, person_nom FROM visages WHERE face_id=?", face_id)
        if not v:
            faces = self.visages_immich.obtenir(asset_id, lambda: self.immich.visages(asset_id))
            f = next((x for x in faces if x["id"] == face_id), None)
            if not f:
                raise ErreurMillesime("Visage introuvable.")
            v = {"x1": f["boundingBoxX1"], "y1": f["boundingBoxY1"], "x2": f["boundingBoxX2"], "y2": f["boundingBoxY2"],
                 "img_w": f.get("imageWidth"), "img_h": f.get("imageHeight"),
                 "person_nom": (f.get("person") or {}).get("name")}
        w, h = v["img_w"] or 1, v["img_h"] or 1
        return {"x": v["x1"] / w, "y": v["y1"] / h, "l": (v["x2"] - v["x1"]) / w, "h": (v["y2"] - v["y1"]) / h,
                "nom": v.get("person_nom") or ""}

    # ------------------------------------------------------------------ écrans
    def accueil(self) -> dict:
        c = {r["statut"]: r["n"] for r in self.base.tous(
            "SELECT statut, COUNT(*) AS n FROM scans WHERE type='non_datee' GROUP BY statut")}
        cal = self.base.un("SELECT version, cree_le, n_visages, cv_mediane, cv_3ans FROM calibrages "
                           "ORDER BY version DESC LIMIT 1")
        return {"compteurs": {"a_analyser": c.get("a_analyser", 0), "a_dater": c.get("a_dater", 0),
                              "a_trancher": c.get("a_trancher", 0), "validees": c.get("validee", 0),
                              "plusieurs": c.get("plusieurs", 0), "total": sum(c.values()),
                              "a_nommer": len(self.groupes_a_nommer()),
                              "sans_naissance": len(self.sans_naissance()),
                              "suspects": len(est.suspects(self.base, self.cfg.seuil_suspect)),
                              "datables": len(self.datables()),
                              "recues_invites": self.compter_recues()},
                "taches": self.compter_taches(), "calibrage": cal,
                "derniere_synchro": self.base.lire("derniere_synchro"),
                "pc": self.etat_pc(),
                "lu_par": {"carnet": (self.base.lire("carnet_vu") or {}).get("le"),
                           "ha": (self.base.lire("ha_vu") or {}).get("le"),
                           "ha_ouvert": bool(self.cfg.jeton_ha)},
                "chambre_noire": self.etat_chambre_noire(),
                "sillage": self.etat_sillage(),
                "synchro_minutes": self.synchro_minutes,
                "dernier_calcul": self.base.lire("dernier_calcul")}

    def datables(self) -> list[dict]:
        """2.5.0 : les photos qu'un nom de dossier, de sous-dossier ou d'album date : sans visage pour dater, ou dont
        les visages disent la même chose que le nom. Celles où les visages le contredisent n'y sont pas."""
        res = []
        for r in self.base.tous("SELECT * FROM scans WHERE type='non_datee' AND statut IN ('a_dater', 'a_trancher') "
                                "AND date_dossier IS NOT NULL ORDER BY asset_id"):
            c = self._comparer(r)
            if (r.get("raison") or "").startswith("date lue dans") or (c and c["coherent"]):
                res.append(r)
        return res

    def _groupe_de(self, r: dict) -> tuple[str, str, str, str]:
        """(clé, sorte, nom, date) du dossier ou de l'album qui date la photo."""
        src = r.get("date_nom_source") or "dossier"
        if src.startswith("album:"):
            return src, "album", src[6:], r["date_dossier"]
        dd = dossier_date(r.get("chemin")) or ((r.get("chemin") or "").rsplit("/", 1)[0], r["date_dossier"])
        return f"dossier:{dd[0]}", "dossier", dd[0], r["date_dossier"]

    def groupes_datables(self) -> list[dict]:
        """2.6.0 : les dossiers et les albums qui datent des photos, avec leur date et le nombre de photos."""
        g: dict[str, dict] = {}
        for r in self.datables():
            cle, sorte, nom, d = self._groupe_de(r)
            x = g.setdefault(cle, {"cle": cle, "sorte": sorte, "nom": nom, "date": d, "n": 0, "sans_visage": 0})
            x["n"] += 1
            x["sans_visage"] += 1 if (r.get("raison") or "").startswith("date lue dans") else 0
        return sorted(g.values(), key=lambda x: (x["date"], x["nom"].lower()))

    def photos_groupe(self, cle: str) -> list[dict]:
        return [{"asset_id": r["asset_id"], "fichier": (r.get("chemin") or "").rsplit("/", 1)[-1],
                 "annee_proposee": r["annee_proposee"], "marge": r["marge"], "raison": r["raison"]}
                for r in self.datables() if self._groupe_de(r)[0] == cle]

    def dater_par_nom(self, lot: str, n: int = 100, groupe: str | None = None,
                      groupes: dict[str, str | None] | None = None) -> dict:
        """2.5.0 : « Tout dater d'un coup » par lots de `n` : chaque photo prend la date de son nom (écrite dans Immich,
        notée au journal avec le numéro du lot, pour tout annuler d'un geste)."""
        # 2.7.0 : `groupes` = {clé du dossier ou de l'album: date tapée à la main ou None (celle du nom)}
        forcees: dict[str, str | None] = {}
        for cle, saisie in (groupes or {}).items():
            forcees[cle] = date_saisie(saisie) if saisie else None
            if saisie and not forcees[cle]:
                raise ErreurMillesime(f"Date « {saisie} » illisible : écris 1992, 07/1992 ou 14/07/1992.")
        voulus = set(forcees) or ({groupe} if groupe else None)
        faites, erreurs = 0, []
        choix = [r for r in self.datables() if not voulus or self._groupe_de(r)[0] in voulus]
        for r in choix[:n]:
            try:
                self.garder_date(r["asset_id"], "dossier", lot=lot, date_forcee=forcees.get(self._groupe_de(r)[0]))
                faites += 1
            except ErreurMillesime as e:
                erreurs.append(str(e))
                if len(erreurs) >= 3:
                    break
        reste = [r for r in self.datables() if not voulus or self._groupe_de(r)[0] in voulus]
        return {"lot": lot, "faites": faites, "restant": len(reste), "erreurs": erreurs[:3]}

    def annuler_lot(self, lot: str) -> dict:
        """Annule toutes les écritures d'un lot, de la plus récente à la plus ancienne."""
        ids = [j["id"] for j in self.base.tous("SELECT id, apres FROM journal WHERE annule_le IS NULL ORDER BY id DESC")
               if json.loads(j["apres"] or "{}").get("lot") == lot]
        faites, erreurs = 0, []
        for jid in ids:
            try:
                self.annuler(jid)
                faites += 1
            except (ErreurMillesime, ErreurImmich) as e:
                erreurs.append(str(e))
        return {"annulees": faites, "erreurs": erreurs[:3]}

    def liste(self, statut: str) -> list[dict]:
        ordre = "marge ASC, asset_id" if statut == "a_dater" else "asset_id"
        # 2.3.0 : chemin (dossier + fichier) et noms des personnes sur la photo, pour filtrer la liste
        noms: dict[str, list[str]] = {}
        for v in self.base.tous("SELECT asset_id, person_nom FROM visages WHERE person_nom IS NOT NULL AND person_nom <> ''"):
            noms.setdefault(v["asset_id"], []).append(v["person_nom"])
        if statut == "datables":
            lignes = [{k: r[k] for k in ("asset_id", "annee_proposee", "marge", "raison", "source", "chemin")} for r in self.datables()]
        else:
            lignes = self.base.tous(f"SELECT asset_id, annee_proposee, marge, raison, source, chemin FROM scans "
                                    f"WHERE type='non_datee' AND statut=? ORDER BY {ordre}", statut)
        return [{**r, "origine": (r.pop("source") or "tag:").split(":", 1)[0], "noms": sorted(set(noms.get(r["asset_id"], [])))}
                for r in lignes]

    def scan(self, asset_id: str, lien_immich: str | None = None) -> dict:
        s = self.base.un("SELECT * FROM scans WHERE asset_id=?", asset_id)
        if not s:
            raise ErreurMillesime("Scan inconnu.")
        s["details"] = json.loads(s["details"] or "{}")
        s["visages"] = self.base.tous("SELECT face_id, person_id, person_nom, naissance, x1, y1, x2, y2, img_w, img_h, "
                                      "age_visage, age_corps, person_masque FROM visages WHERE asset_id=?", asset_id)
        # État de chaque visage, vérifié en direct auprès d'Immich (sans modifier la base : la synchro s'en charge)
        try:
            live = {f["id"]: f for f in self.immich.visages(asset_id)}
        except ErreurImmich:
            live = None
        for v in s["visages"]:
            f = live.get(v["face_id"]) if live is not None else None
            p = (f or {}).get("person") or {}
            if live is not None and f is None:
                v["etat"] = "supprime"        # n'existe plus dans Immich depuis la dernière synchro
            elif not (p.get("id") if f else v["person_id"]):
                v["etat"] = "non_attribue"    # détecté par Immich, rattaché à aucune personne
            elif (p.get("isHidden") if f else v["person_masque"]):
                v["etat"] = "masque"          # personne masquée dans Immich
            elif not (p.get("name") if f else v["person_nom"]):
                v["etat"] = "groupe_sans_nom"
            else:
                v["etat"] = "nomme"
        s["origine"] = (s.get("source") or "tag:").split(":", 1)[0]
        s["comparaison"] = self._comparer(s)
        etats = {v["face_id"]: v["etat"] for v in s["visages"]}
        # 2.12.0 : adresse d'Immich pour le navigateur donnée par main.py (annuaire de l'Anneau) ; vide : chemin seul,
        # que le navigateur complète (même machine, port 2283)
        immich = lien_immich or ""
        s["lien_immich"] = f"{immich}/photos/{asset_id}"
        # groupes sans nom présents sur la photo, avec leur nombre total de visages (pour les nommer sur place)
        s["a_nommer"] = self.base.tous(f"""
            SELECT v.person_id, MIN(v.face_id) AS face_id, ? AS asset_id,
                   (SELECT COUNT(*) FROM visages w WHERE w.person_id = v.person_id) AS visages
            FROM visages v WHERE v.asset_id=? AND v.person_id IS NOT NULL
              AND (v.person_nom IS NULL OR v.person_nom = '')
            GROUP BY v.person_id""", asset_id, asset_id)
        for g in s["a_nommer"]:
            g["exemples"] = [{"face_id": g["face_id"], "asset_id": asset_id}]
            g["lien_immich"] = f"{immich}/people/{g['person_id']}"
        # un groupe dont tous les visages de la photo ont disparu d'Immich n'est plus à nommer ici
        s["a_nommer"] = [g for g in s["a_nommer"] if any(
            etats.get(v["face_id"]) in ("groupe_sans_nom", "masque") for v in s["visages"] if v["person_id"] == g["person_id"])]
        for g in s["a_nommer"]:
            g["masque"] = any(etats.get(v["face_id"]) == "masque" for v in s["visages"] if v["person_id"] == g["person_id"])
        s["sans_personne"] = [{"face_id": v["face_id"], "etat": v["etat"]} for v in s["visages"]
                              if v["etat"] in ("non_attribue", "supprime")]
        return s

    @staticmethod
    def _comparer(s: dict) -> dict | None:
        """2.2.0 : la photo porte déjà une date (Immich, nom du fichier). On la met en regard de l'estimation,
        on dit s'il y a une incohérence, et c'est l'utilisateur qui choisit."""
        connue, du_nom, dossier = s.get("date_connue"), s.get("date_nom"), s.get("date_dossier")
        if not connue and not du_nom and not dossier:
            return None
        estimee, marge = s.get("annee_proposee"), s.get("marge") or 0
        if (s.get("raison") or "").startswith("date lue dans"):
            estimee = None                           # la proposition vient du nom lui-même : rien à comparer
        # chaque date connue couvre une ou plusieurs années (une fourchette « 1989/1992 » lue dans un nom)
        plages = [(int(d[:4]), int(d[:4])) for d in (connue, du_nom) if d] + ([bornes(dossier)] if dossier else [])
        distance = lambda a, p: 0 if p[0] <= a <= p[1] else min(abs(a - p[0]), abs(a - p[1]))
        ecart = max(distance(estimee, p) for p in plages) if estimee is not None else None
        entre_elles = len(plages) > 1 and max(p[0] for p in plages) > min(p[1] for p in plages)
        if estimee is None:
            coherent, phrase = (None if not entre_elles else False,
                                "Les dates connues ne disent pas la même année." if entre_elles
                                else "Aucun visage pour vérifier cette date." if dossier and not connue and not du_nom
                                else "Pas encore d'estimation à comparer.")
        elif ecart > marge + 1 or entre_elles:
            coherent = False
            phrase = (f"Incohérence : {ecart} an{'s' if ecart > 1 else ''} d'écart avec l'estimation ({estimee} ±{marge})."
                      if ecart > marge + 1 else "Les dates connues ne disent pas la même année.")
        else:
            coherent, phrase = True, f"Cohérent avec l'estimation ({estimee} ±{marge})."
        source = s.get("date_nom_source") or ("dossier" if dossier else None)
        return {"date_connue": connue, "date_nom": du_nom if du_nom != connue else None, "date_dossier": dossier,
                "date_dossier_source": ("l'album « " + source[6:] + " »") if source and source.startswith("album:") else "le dossier",
                "annee_estimee": estimee,
                "marge": marge if estimee is not None else None, "coherent": coherent, "phrase": phrase}

    def garder_date(self, asset_id: str, laquelle: str, lot: str | None = None, date_forcee: str | None = None) -> dict:
        """La photo garde sa date d'Immich (rien n'est écrit), ou prend celle de son nom de fichier (une écriture,
        annulable). Dans les deux cas elle est comptée comme datée."""
        s = self.base.un("SELECT * FROM scans WHERE asset_id=? AND type='non_datee'", asset_id)
        if not s:
            raise ErreurMillesime("Scan inconnu.")
        choisie = {"actuelle": s.get("date_connue"), "nom": s.get("date_nom"),
                   "dossier": date_forcee or (jour_du_dossier(s["date_dossier"]) if s.get("date_dossier") else None)}.get(laquelle)
        if not choisie:
            raise ErreurMillesime("Cette photo n'a pas cette date.")
        avant = {"statut": s["statut"]}
        apres = {"origine": laquelle, "date_gardee": choisie, **({"lot": lot} if lot else {})}
        ecrit = laquelle in ("nom", "dossier")
        if ecrit:
            a = self.immich.asset(asset_id)
            avant["date"] = (a.get("exifInfo") or {}).get("dateTimeOriginal") or a.get("localDateTime")
            apres["date"] = f"{choisie}T12:00:00.000Z"
        jid = self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                 asset_id, "valider" if ecrit else "garder", json.dumps(avant), json.dumps(apres), maintenant())
        if ecrit:
            try:
                self.immich.changer_date(asset_id, apres["date"])
            except ErreurImmich as e:
                apres["erreur"] = str(e)
                self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps(apres), jid)
                raise ErreurMillesime(f"Écriture interrompue ({e}). Voir le journal pour annuler.") from e
        self.base.executer("UPDATE scans SET statut='validee', annee_validee=?, vu_le=? WHERE asset_id=?",
                           int(choisie[:4]), maintenant(), asset_id)
        return {"journal": jid, **apres}

    def actualiser_scan(self, asset_id: str) -> dict:
        """Relit tout de suite dans Immich les visages et les noms d'une photo, puis recalcule sa proposition."""
        s = self.base.un("SELECT * FROM scans WHERE asset_id=?", asset_id)
        if not s:
            raise ErreurMillesime("Scan inconnu.")
        avant = {v["face_id"]: (v["person_id"], v["person_nom"]) for v in
                 self.base.tous("SELECT face_id, person_id, person_nom FROM visages WHERE asset_id=?", asset_id)}
        self.visages_immich.pop(asset_id, None)
        self._synchro_visages(asset_id)
        apres = {v["face_id"]: (v["person_id"], v["person_nom"]) for v in
                 self.base.tous("SELECT face_id, person_id, person_nom FROM visages WHERE asset_id=?", asset_id)}
        personnes = {p for p, _ in list(avant.values()) + list(apres.values()) if p}
        for pid in personnes:
            self.base.executer("DELETE FROM frises WHERE person_id=?", pid)
        if s["type"] == "non_datee" and s["statut"] not in ("validee", "plusieurs"):
            version, p = est.calibrage_courant(self.base)
            r = est.proposer(self.base, s, version, p, self.cfg.seuil_doute)
            self.base.executer("UPDATE scans SET statut=?, annee_proposee=?, marge=?, raison=?, details=? WHERE asset_id=?",
                               r["statut"], r["annee_proposee"], r["marge"], r["raison"], json.dumps(r["details"]), asset_id)
        self.suggestions_cache = None
        nouveaux = [f for f in apres if f not in avant]
        changes = [f for f in apres if f in avant and avant[f] != apres[f]]
        return {"nouveaux": len(nouveaux), "changes": len(changes), "retires": len([f for f in avant if f not in apres]),
                "a_calculer": self.base.valeur("SELECT COUNT(*) FROM visages WHERE asset_id=? AND naissance IS NOT NULL "
                                               "AND age_visage IS NULL", asset_id)}

    # ------------------------------------------------------------------ écriture
    def _album_par_nom(self, nom: str) -> dict | None:
        return next((a for a in self.immich.albums() if a.get("albumName") == nom), None)

    def valider(self, asset_id: str, annee: int, marge: int, source: str | None = None) -> dict:
        """Écrit l'année dans Immich (date au 1er juillet, tag « Date estimée/AAAA ±marge », albums des scans tagués),
        note tout au journal (Annuler). 2.13.0 : `source` (« avis d'invité ») est noté au journal ; avec lui, une photo
        que Millésime ne date pas (photo d'appareil, scan daté par tampon) est acceptée : date et tag seulement."""
        s = self.base.un("SELECT * FROM scans WHERE asset_id=? AND type='non_datee'", asset_id)
        hors_scans = not s and source == SOURCE_AVIS
        if hors_scans:
            s = {"statut": None, "source": None, "annee_envoi": None}
        if not s:
            raise ErreurMillesime("Scan inconnu.")
        annee, marge = int(annee), max(0, int(marge))
        if not 1880 <= annee <= datetime.now().year:
            raise ErreurMillesime("Année hors bornes.")
        if s["annee_envoi"] and annee > s["annee_envoi"]:
            raise ErreurMillesime(f"Année postérieure à l'envoi du scan ({s['annee_envoi']}).")
        a = self.immich.asset(asset_id)
        tags_estimes = [t for t in (a.get("tags") or [])
                        if (t.get("value") or "").startswith(self.cfg.tag_estimee + "/")]
        albums_avant = [{"id": al["id"], "nom": al.get("albumName")} for al in self.immich.albums(asset_id)]
        avant = {"date": (a.get("exifInfo") or {}).get("dateTimeOriginal") or a.get("localDateTime"),
                 "tags_estimes": [{"id": t["id"], "valeur": t.get("value")} for t in tags_estimes],
                 "albums": albums_avant, "statut": s["statut"]}
        apres = {"date": f"{annee}-07-01T12:00:00.000Z", "tag": f"{self.cfg.tag_estimee}/{annee} ±{marge}"}
        if source:
            apres["source"] = source
        # un scan tagué change d'album ; une photo d'un album ou d'un dossier choisi, ou hors scans (2.13.0), reste où elle est
        ranger = not s.get("source") and not hors_scans
        if ranger:
            if not self.modele_album or not self.album_non_datees:
                raise ErreurMillesime("Les deux noms d'albums des scans ne sont pas réglés : renseigne-les dans Réglages. Rien n'a été modifié.")
            apres["album"] = self.modele_album.format(annee=annee)
        jid = self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                 asset_id, "valider", json.dumps(avant), json.dumps(apres), maintenant())
        try:
            for t in tags_estimes:
                self.immich.detaguer(t["id"], [asset_id])
            self.immich.changer_date(asset_id, apres["date"])
            tag = self.immich.tag_existant_ou_cree(apres["tag"])
            self.immich.taguer(tag["id"], [asset_id])
            apres["tag_id"] = tag["id"]
            if ranger:
                # Un scan tagué quitte l'album des non datées pour celui de son année.
                # Une photo d'un album ou d'un dossier choisi reste où elle est (2.2.0) : date et tag seulement.
                nd = next((al for al in albums_avant if al["nom"] in self.albums_non_datees()), None)
                if nd:
                    self.immich.retirer_album(nd["id"], [asset_id])
                album = self._album_par_nom(apres["album"])
                if album:
                    self.immich.ajouter_album(album["id"], [asset_id])
                else:
                    album = self.immich.creer_album(apres["album"], [asset_id])
                apres["album_id"] = album["id"]
        except ErreurImmich as e:
            apres["erreur"] = str(e)
            self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps(apres), jid)
            raise ErreurMillesime(f"Écriture interrompue ({e}). Voir le journal pour annuler.") from e
        self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps(apres), jid)
        self.base.executer("UPDATE scans SET statut='validee', annee_validee=?, vu_le=? WHERE asset_id=?",
                           annee, maintenant(), asset_id)
        return {"journal": jid, **apres}

    def plusieurs_annees(self, asset_id: str) -> dict:
        s = self.base.un("SELECT statut FROM scans WHERE asset_id=? AND type='non_datee'", asset_id)
        if not s:
            raise ErreurMillesime("Scan inconnu.")
        jid = self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                 asset_id, "plusieurs", json.dumps({"statut": s["statut"]}),
                                 json.dumps({"statut": "plusieurs"}), maintenant())
        self.base.executer("UPDATE scans SET statut='plusieurs', vu_le=? WHERE asset_id=?", maintenant(), asset_id)
        return {"journal": jid}

    # ------------------------------------------------------------------ noms lus dans Chambre noire (2.9.0)
    def noms_chambre_noire(self) -> dict | None:
        """Derniers noms lus dans Chambre noire (gardés si elle ne répond plus) ; None si non reliée."""
        if not self.cfg.jeton_chambre_noire:
            return None
        return self.base.lire("chambre_noire_noms")

    def lire_chambre_noire(self) -> dict | None:
        """Lit le libellé, l'album et le tag des non datées dans Chambre noire. N'écrit rien chez elle.
        En cas d'échec, l'erreur est notée et les derniers noms lus restent en usage."""
        if not self.cfg.jeton_chambre_noire:
            return None
        if self.cfg.noms_internes is not None:      # Chambre noire 1.0.0 : Numériser est dans la même appli
            try:
                j = self.cfg.noms_internes() or {}
                if not j.get("regle"):
                    raise ErreurMillesime("le libellé n'est pas encore réglé (Réglages › Noms dans Immich)")
                noms = {k: str(j[k]) for k in ("libelle", "album_non_datees", "tag_non_datee")}
            except (KeyError, ErreurMillesime) as e:
                detail = str(e) if isinstance(e, ErreurMillesime) else "noms de Numériser illisibles"
                self.base.ecrire("chambre_noire_erreur", {"le": maintenant(), "detail": detail})
                return self.noms_chambre_noire()
            noms["le"] = maintenant()
            self.base.ecrire("chambre_noire_noms", noms)
            self.base.ecrire("chambre_noire_erreur", None)
            return noms
        import requests
        try:
            r = requests.get(self.cfg.chambre_noire_url + "/externe/noms", timeout=10,
                             headers={"Authorization": f"Bearer {self.cfg.jeton_chambre_noire}"})
            if r.status_code != 200:
                raise ErreurMillesime(f"Chambre noire a répondu {r.status_code}"
                                      + (" (adresse fermée : MAISON_JETON vide chez elle)" if r.status_code == 404 else
                                         " (jeton refusé)" if r.status_code == 401 else ""))
            j = r.json()
            if not j.get("regle"):
                raise ErreurMillesime("le libellé n'est pas encore réglé dans Chambre noire (Réglages › Noms dans Immich)")
            noms = {k: str(j[k]) for k in ("libelle", "album_non_datees", "tag_non_datee")}
        except (requests.RequestException, ValueError, KeyError, ErreurMillesime) as e:
            detail = str(e) if isinstance(e, ErreurMillesime) else f"Chambre noire ne répond pas ({e.__class__.__name__})"
            self.base.ecrire("chambre_noire_erreur", {"le": maintenant(), "detail": detail})
            return self.noms_chambre_noire()
        noms["le"] = maintenant()
        self.base.ecrire("chambre_noire_noms", noms)
        self.base.ecrire("chambre_noire_erreur", None)
        return noms

    @property
    def tag_prefixe(self) -> str:
        cn = self.noms_chambre_noire()
        return cn["libelle"] if cn else self.base.lire("tag_prefixe", "")

    @property
    def tag_non_datee_complet(self) -> str:
        cn = self.noms_chambre_noire()
        return cn["tag_non_datee"] if cn else f"{self.base.lire('tag_prefixe', '')}/{self.cfg.tag_non_datee}"

    # ------------------------------------------------------------------ reçues des invités (2.13.0)
    # Sillage garde les dates que les invités signalent (« Pas la bonne année ? ») ; Millésime vient les lire
    # (GET /externe/signalements, jeton commun), les montre une ligne par photo, et c'est Julien qui accepte, corrige
    # ou écarte. Accepter et corriger passent par valider() (même écriture, même journal, même Annuler), puis Millésime
    # dit à Sillage que la photo est traitée (POST /externe/signalements/traite, qui ferme tous ses avis).
    # Si ce POST échoue, la ligne reste « à confirmer chez Sillage » et il est refait à la lecture suivante,
    # sans rien réécrire dans Immich.

    def _sillage(self, methode: str, chemin: str, corps: dict | None = None):
        import requests
        try:
            r = requests.request(methode, self.cfg.sillage_url + chemin, json=corps, timeout=15,
                                 headers={"Authorization": f"Bearer {self.cfg.jeton_sillage}"})
        except requests.RequestException as e:
            raise ErreurMillesime(f"Sillage ne répond pas ({e.__class__.__name__})") from e
        if r.status_code != 200:
            raise ErreurMillesime(f"Sillage a répondu {r.status_code}"
                                  + (" (adresse fermée : MAISON_JETON vide chez lui)" if r.status_code == 404 else
                                     " (jeton refusé)" if r.status_code == 401 else ""))
        try:
            return r.json()
        except ValueError as e:
            raise ErreurMillesime("réponse de Sillage illisible") from e

    def _confirmer_chez_sillage(self, asset_id: str, issue: str) -> bool:
        """POST traite chez Sillage ; vrai si Sillage a répondu (les avis de la photo sont alors oubliés ici)."""
        try:
            r = self._sillage("POST", "/externe/signalements/traite", {"asset": asset_id, "issue": issue})
            if not isinstance(r, dict) or not isinstance(r.get("fermes"), int):
                raise ErreurMillesime("réponse de Sillage illisible")
        except ErreurMillesime as e:
            self.base.ecrire("sillage_erreur", {"le": maintenant(), "detail": str(e)})
            log.warning("Sillage : photo traitée non confirmée (%s), nouvel essai à la prochaine lecture.", e)
            return False
        self.base.executer("DELETE FROM avis_invite WHERE asset=? AND traite IS NOT NULL", asset_id)
        return True

    def lire_sillage(self) -> dict | None:
        """Relit chez Sillage les avis non traités (toutes les 15 min et sur « Relire »). Refait d'abord les
        confirmations restées en route. Sillage injoignable : rien n'est perdu, la dernière lecture reste."""
        if not self.cfg.jeton_sillage:
            return None
        if not self.cfg.lecture_seule:            # confirmer chez Sillage est une écriture : pas en lecture seule
            for r in self.base.tous("SELECT asset, MIN(traite) AS issue FROM avis_invite WHERE traite IS NOT NULL GROUP BY asset"):
                self._confirmer_chez_sillage(r["asset"], r["issue"])
        try:
            j = self._sillage("GET", "/externe/signalements")
            if not isinstance(j, dict) or j.get("contrat") != CONTRAT_SILLAGE or not isinstance(j.get("signalements"), list):
                raise ErreurMillesime(f"contrat inconnu ({j.get('contrat') if isinstance(j, dict) else '?'}) : "
                                      f"Millésime attend le contrat {CONTRAT_SILLAGE}")
        except ErreurMillesime as e:
            self.base.ecrire("sillage_erreur", {"le": maintenant(), "detail": str(e)})
            return self.etat_sillage()
        lu, vus = maintenant(), set()
        for x in j["signalements"]:
            if not isinstance(x, dict):
                continue
            ident, asset, annee = x.get("id"), x.get("asset"), x.get("annee")
            if (not isinstance(ident, str) or not ident or not isinstance(asset, str) or not asset
                    or isinstance(annee, bool) or not isinstance(annee, int)):
                continue
            invites = [str(p)[:60] for p in (x.get("invites") or []) if isinstance(p, str)][:20]
            date_aff = x.get("date_affichee") if isinstance(x.get("date_affichee"), str) else None
            vus.add(ident)
            self.base.executer("""
                INSERT INTO avis_invite(id, asset, annee, environ, mot, date_affichee, invites, le, lu_le)
                VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET asset=excluded.asset, annee=excluded.annee, environ=excluded.environ,
                    mot=excluded.mot, date_affichee=excluded.date_affichee, invites=excluded.invites, le=excluded.le,
                    lu_le=excluded.lu_le""",
                ident, asset, annee, 1 if x.get("environ") else 0, str(x.get("mot") or "")[:120] or None,
                date_aff[:10] if date_aff else None, json.dumps(invites, ensure_ascii=False),
                str(x.get("le") or "")[:40] or None, lu)
        # un avis qui n'est plus chez Sillage (l'invité a changé d'avis) quitte la liste ; ceux à confirmer restent
        for r in self.base.tous("SELECT id FROM avis_invite WHERE traite IS NULL"):
            if r["id"] not in vus:
                self.base.executer("DELETE FROM avis_invite WHERE id=?", r["id"])
        self.base.ecrire("sillage_lu", {"le": lu, "avis": len(vus)})
        self.base.ecrire("sillage_erreur", None)
        return self.etat_sillage()

    def etat_sillage(self) -> dict:
        return {"relie": bool(self.cfg.jeton_sillage), "lu": self.base.lire("sillage_lu"),
                "erreur": self.base.lire("sillage_erreur") if self.cfg.jeton_sillage else None,
                "a_confirmer": self.base.valeur("SELECT COUNT(DISTINCT asset) FROM avis_invite WHERE traite IS NOT NULL") or 0}

    def compter_recues(self) -> int:
        """Photos qui attendent Julien (avis non traités), une par photo."""
        return self.base.valeur("SELECT COUNT(DISTINCT asset) FROM avis_invite WHERE traite IS NULL") or 0

    def recues(self) -> dict:
        """Une ligne par photo : tous ses avis, la date actuelle dans Immich, l'estimation de Millésime s'il y en a une."""
        par_photo: dict[str, list[dict]] = {}
        for a in self.base.tous("SELECT * FROM avis_invite ORDER BY le, id"):
            a["invites"] = json.loads(a["invites"] or "[]")
            a["environ"] = bool(a["environ"])
            par_photo.setdefault(a["asset"], []).append(a)
        lignes, a_confirmer = [], []
        for asset, avis in par_photo.items():
            try:
                infos = self.immich.asset(asset) or {}
                date_immich = ((infos.get("exifInfo") or {}).get("dateTimeOriginal") or infos.get("localDateTime") or "")[:10] or None
                lisible = True
            except ErreurImmich:
                date_immich, lisible = None, False
            for a in avis:
                a["deja_changee"] = bool(lisible and a["date_affichee"] and date_immich != a["date_affichee"][:10])
            s = self.base.un("SELECT annee_proposee, marge, statut, annee_validee FROM scans WHERE asset_id=?", asset) or {}
            estimation = ({"annee": s["annee_proposee"], "marge": s["marge"]}
                          if s.get("annee_proposee") is not None and s.get("statut") != "validee" else None)
            ligne = {"asset_id": asset, "avis": [{k: a[k] for k in ("id", "annee", "environ", "mot", "date_affichee",
                                                                     "invites", "le", "deja_changee")} for a in avis],
                     "annees": sorted({a["annee"] for a in avis}), "date_immich": date_immich,
                     "date_lisible": lisible, "estimation": estimation,
                     "deja_changee": any(a["deja_changee"] for a in avis)}
            if any(a["traite"] for a in avis):
                ligne["issue"] = next(a["traite"] for a in avis if a["traite"])
                a_confirmer.append(ligne)
            else:
                ligne["tout_accepter"] = self._concorde(ligne)
                lignes.append(ligne)
        return {"lignes": lignes, "a_confirmer": a_confirmer, "sillage": self.etat_sillage()}

    @staticmethod
    def _concorde(ligne: dict) -> bool:
        """« Tout accepter » : un seul avis, et il concorde (±2 ans) avec l'estimation de Millésime."""
        est_ = ligne.get("estimation")
        return (len(ligne["avis"]) == 1 and est_ is not None
                and abs(ligne["avis"][0]["annee"] - est_["annee"]) <= ACCORD_TOUT_ACCEPTER)

    def _avis_en_attente(self, asset_id: str) -> list[dict]:
        avis = self.base.tous("SELECT * FROM avis_invite WHERE asset=? AND traite IS NULL", asset_id)
        if not avis:
            raise ErreurMillesime("Aucun avis d'invité en attente pour cette photo (déjà traitée, ou l'invité a changé d'avis).")
        return avis

    def _clore_avis(self, asset_id: str, issue: str) -> bool:
        """Marque les avis de la photo traités ici, puis le dit à Sillage ; faux si Sillage n'a pas confirmé."""
        self.base.executer("UPDATE avis_invite SET traite=?, traite_le=? WHERE asset=? AND traite IS NULL",
                           issue, maintenant(), asset_id)
        return self._confirmer_chez_sillage(asset_id, issue)

    def traiter_avis(self, asset_id: str, geste: str, annee: int | None = None) -> dict:
        """accepter (l'année d'un avis), corriger (une année tapée par Julien) ou ecarter. Accepter et corriger
        écrivent par valider() avec la source « avis d'invité » ; écarter n'écrit rien dans Immich."""
        avis = self._avis_en_attente(asset_id)
        res: dict = {}
        if geste == "ecarter":
            issue = "ecartee"
        elif geste in ("accepter", "corriger"):
            if isinstance(annee, bool):
                raise ErreurMillesime("Année illisible.")
            try:
                annee = int(annee)
            except (TypeError, ValueError) as e:
                raise ErreurMillesime("Année illisible.") from e
            if geste == "accepter":
                memes = [a for a in avis if a["annee"] == annee]
                if not memes:
                    raise ErreurMillesime(f"Aucun invité n'a proposé {annee} pour cette photo : utilise « Corriger ».")
                marge = 3 if all(a["environ"] for a in memes) else 1      # « environ » : ±3 ans
                issue = "acceptee"
            else:
                marge, issue = 1, "corrigee"
            res = self.valider(asset_id, annee, marge, source=SOURCE_AVIS)
        else:
            raise ErreurMillesime("Geste inconnu.")
        confirme = self._clore_avis(asset_id, issue)
        return {**res, "issue": issue, "confirme": confirme,
                "message": "" if confirme else "Sillage n'a pas répondu : à confirmer chez Sillage, nouvel essai à la prochaine lecture."}

    def tout_accepter(self) -> dict:
        """Accepte d'un geste les lignes à un seul avis qui concorde (±2 ans) avec l'estimation de Millésime."""
        faites, a_confirmer, erreurs = 0, 0, []
        for l in self.recues()["lignes"]:
            if not l["tout_accepter"]:
                continue
            try:
                r = self.traiter_avis(l["asset_id"], "accepter", l["avis"][0]["annee"])
                faites += 1
                a_confirmer += 0 if r["confirme"] else 1
            except (ErreurMillesime, ErreurImmich) as e:
                erreurs.append(str(e))
                if len(erreurs) >= 3:
                    break
        return {"faites": faites, "a_confirmer": a_confirmer, "erreurs": erreurs[:3]}

    # ------------------------------------------------------------------ libellés suivis (2.10.0)
    def libelles(self) -> list[dict]:
        """Libellés relus à chaque synchro : l'actuel (Chambre noire ou Réglages), ajouté de lui-même et mis à jour,
        et tous les anciens, gardés jusqu'à ce qu'on les retire dans Réglages."""
        liste = self.base.lire("libelles") or []
        actuel = self.tag_prefixe
        if actuel:
            nd_tag, nd_album = self.tag_non_datee_complet, self.album_non_datees
            origine = "chambre_noire" if self.noms_chambre_noire() else "reglages"
            l = next((x for x in liste if x["libelle"] == actuel), None)
            if not l:
                liste.append({"libelle": actuel, "tag_non_datee": nd_tag, "album_non_datees": nd_album,
                              "origine": origine, "ajoute_le": maintenant(), "vu_le": None, "photos": 0})
                self.base.ecrire("libelles", liste)
            elif (l["tag_non_datee"], l["album_non_datees"]) != (nd_tag, nd_album):
                l.update(tag_non_datee=nd_tag, album_non_datees=nd_album)
                self.base.ecrire("libelles", liste)
        for x in liste:
            x["actuel"] = x["libelle"] == actuel
        return liste

    def albums_non_datees(self) -> set[str]:
        return {l["album_non_datees"] for l in self.libelles() if l.get("album_non_datees")} | {self.album_non_datees}

    def _noter_libelles_trouves(self, comptes: dict[str, int]) -> None:
        liste = self.base.lire("libelles") or []
        for l in liste:
            if l["tag_non_datee"] in comptes:
                l.update(vu_le=maintenant(), photos=comptes[l["tag_non_datee"]])
        self.base.ecrire("libelles", liste)

    def ajouter_libelle(self, libelle: str, album_non_datees: str = "") -> dict:
        libelle = (libelle or "").strip()
        if not libelle or "/" in libelle or len(libelle) > 80:
            raise ErreurMillesime("Libellé vide, trop long ou avec « / » (le « / » sépare les niveaux du tag).")
        liste = self.libelles()
        if any(l["libelle"] == libelle for l in liste):
            raise ErreurMillesime("Ce libellé est déjà suivi.")
        liste.append({"libelle": libelle, "tag_non_datee": f"{libelle}/{self.cfg.tag_non_datee}",
                      "album_non_datees": (album_non_datees or "").strip() or f"Non datées {libelle}",
                      "origine": "manuel", "ajoute_le": maintenant(), "vu_le": None, "photos": 0})
        self.base.ecrire("libelles", [{k: v for k, v in l.items() if k != "actuel"} for l in liste])
        return self.sources()

    def retirer_libelle(self, libelle: str) -> dict:
        """Ne touche rien dans Immich : Millésime cesse seulement de relire ce tag ; ses photos non validées
        quittent la liste à la prochaine synchro. Le journal (et ses Annuler) reste."""
        liste = self.libelles()
        l = next((x for x in liste if x["libelle"] == libelle), None)
        if not l:
            raise ErreurMillesime("Libellé inconnu.")
        if l["actuel"]:
            raise ErreurMillesime("C'est le libellé actuel : il se change dans Chambre noire (ou Réglages › Lecture d'Immich), pas ici.")
        self.base.ecrire("libelles", [{k: v for k, v in x.items() if k != "actuel"} for x in liste if x["libelle"] != libelle])
        return self.sources()

    def etat_chambre_noire(self) -> dict:
        cn = self.noms_chambre_noire()
        return {"relie": bool(self.cfg.jeton_chambre_noire), "noms": cn,
                "erreur": self.base.lire("chambre_noire_erreur") if self.cfg.jeton_chambre_noire else None}

    # ------------------------------------------------------------------ réglages d'usage (2.12.0)
    # Gardés dans la table `reglages` de la base (comme les noms d'albums depuis la 2.2.0 et les libellés suivis depuis
    # la 2.10.0). Au premier démarrage, une clé absente prend la valeur de son ancienne variable de la stack (REPRISES),
    # une ligne au journal le dit ; la clé est alors écrite (même vide) et la variable n'est plus jamais lue.

    def _reprendre_reglages(self) -> None:
        self.repris: list[str] = []
        for cle_, variable in REPRISES.items():
            if self.base.valeur("SELECT 1 FROM reglages WHERE cle=?", cle_):
                continue
            defaut = REGLAGES_DEFAUTS[cle_]
            brut = os.environ.get(variable, "").strip()
            valeur, repris = defaut, False
            if brut:
                try:
                    valeur = _valider_reglage(cle_, brut if not isinstance(defaut, int) else int(brut), libre=True)
                    repris = True
                except (ValueError, ErreurMillesime) as e:
                    log.warning("Variable %s ignorée (%s) : valeur par défaut.", variable, e)
            self.base.ecrire(cle_, valeur)
            if repris:
                self.repris.append(cle_)
                self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                   "", "reglage_repris", json.dumps({"variable": variable}),
                                   json.dumps({"cle": cle_, "valeur": valeur}), maintenant())
                log.info("Réglage « %s » repris de %s.", cle_, variable)

    @property
    def synchro_minutes(self) -> int:
        return int(self.base.lire("synchro_minutes", REGLAGES_DEFAUTS["synchro_minutes"]))

    def reglages(self) -> dict:
        """Les réglages d'usage, tels que l'écran Réglages et la sauvegarde les voient (valeurs gardées ici ;
        Chambre noire peut passer devant pour le libellé et l'album des non datées)."""
        r = {k: self.base.lire(k, d) for k, d in REGLAGES_DEFAUTS.items() if k != "libelles"}
        # le libellé actuel n'y est pas : il vient du réglage tag_prefixe (ou de Chambre noire) et se remet de lui-même
        actuel = self.tag_prefixe
        r["libelles"] = [{k: l.get(k, "") for k in CLES_LIBELLE} for l in (self.base.lire("libelles") or [])
                         if l.get("libelle") != actuel]
        return r

    def changer_reglages(self, valeurs: dict) -> dict:
        """Change les réglages connus (les autres clés sont refusées). Tout est vérifié avant d'écrire quoi que ce
        soit : une valeur de mauvais type lève ErreurMillesime (400) et rien n'est changé."""
        if not isinstance(valeurs, dict):
            raise ErreurMillesime("Réglages attendus sous forme d'objet.")
        inconnues = [k for k in valeurs if k not in REGLAGES_DEFAUTS]
        if inconnues:
            raise ErreurMillesime(f"Réglage inconnu : {', '.join(sorted(inconnues))}.")
        propres = {k: _valider_reglage(k, v, relie=bool(self.cfg.jeton_chambre_noire), tag_nd=self.cfg.tag_non_datee)
                   for k, v in valeurs.items()}
        avant = self.synchro_minutes
        for k, v in propres.items():
            if k == "libelles":
                self._remplacer_libelles(v)
            else:
                self.base.ecrire(k, v)
        if self.synchro_minutes != avant:
            self.reveil.set()                    # la boucle de synchro recalcule son attente sans redémarrage
        return self.reglages()

    def _remplacer_libelles(self, nouveaux: list[dict]) -> None:
        """Remplace la liste des anciens libellés suivis ; ce qu'on sait déjà d'un libellé gardé (vu le, photos) reste.
        L'actuel est toujours gardé (ou remis de lui-même par libelles())."""
        anciens = {l["libelle"]: l for l in (self.base.lire("libelles") or [])}
        actuel = self.tag_prefixe
        liste = [anciens[actuel]] if actuel in anciens and all(n["libelle"] != actuel for n in nouveaux) else []
        for n in nouveaux:
            a = anciens.get(n["libelle"], {})
            liste.append({"origine": a.get("origine", "manuel"), "ajoute_le": a.get("ajoute_le", maintenant()),
                          "vu_le": a.get("vu_le"), "photos": a.get("photos", 0), **n})
        self.base.ecrire("libelles", liste)

    def noter_restauration(self, le: str, appliquees: list[dict]) -> None:
        self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                           "", "reglages_restaures",
                           json.dumps({d["cle"]: d["actuel"] for d in appliquees}, ensure_ascii=False),
                           json.dumps({"le": le, "cles": [d["cle"] for d in appliquees]}, ensure_ascii=False), maintenant())

    # ------------------------------------------------------------------ réglages et sources (2.2.0)
    @property
    def album_non_datees(self) -> str:
        cn = self.noms_chambre_noire()
        if cn:
            return cn["album_non_datees"]        # 2.9.0 : Chambre noire passe devant les Réglages
        return self.base.lire("album_non_datees") or ""

    @property
    def modele_album(self) -> str:
        return self.base.lire("modele_album") or ""

    def regler_albums(self, album_non_datees: str, modele_album: str) -> dict:
        album_non_datees, modele_album = (album_non_datees or "").strip(), (modele_album or "").strip()
        depuis_cn = bool(self.noms_chambre_noire())
        if depuis_cn:
            album_non_datees = self.album_non_datees    # réglé dans Chambre noire : on ne garde que le modèle
        if not album_non_datees:
            raise ErreurMillesime("Le nom de l'album des scans non datés est vide.")
        if "{annee}" not in modele_album:
            raise ErreurMillesime("Le modèle d'album doit contenir {annee}, par exemple « {annee} Numérisation ».")
        if not depuis_cn:
            self.base.ecrire("album_non_datees", album_non_datees)
        self.base.ecrire("modele_album", modele_album)
        return self.sources()

    def _source(self, cle: str) -> dict:
        src = self.base.un("SELECT * FROM sources WHERE cle=?", cle)
        if not src:
            raise ErreurMillesime("Source inconnue.")
        return src

    def sources(self, avec_choix: bool = False) -> dict:
        """Ce que Millésime date : les scans tagués, et les albums et dossiers choisis ici."""
        comptes = {r["source"]: r for r in self.base.tous(
            "SELECT source, COUNT(*) AS total, SUM(statut='validee') AS faites FROM scans "
            "WHERE type='non_datee' GROUP BY source")}
        tag = comptes.get(None, {"total": 0, "faites": 0})
        liste = [{**s, "total": (comptes.get(s["cle"]) or {}).get("total", 0), "faites": (comptes.get(s["cle"]) or {}).get("faites") or 0}
                 for s in self.base.tous("SELECT * FROM sources ORDER BY sorte, nom")]
        sortie = {"tag": {"nom": self.tag_non_datee_complet, "total": tag["total"], "faites": tag["faites"] or 0,
                          "depuis_chambre_noire": bool(self.noms_chambre_noire())},
                  "sources": liste,
                  "albums": {"non_datees": self.album_non_datees, "modele": self.modele_album,
                             "depuis_chambre_noire": bool(self.noms_chambre_noire())},
                  "libelles": self.libelles()}
        if avec_choix:
            pris = {s["cle"] for s in liste}
            sortie["choix"] = {
                "albums": sorted(({"id": a["id"], "nom": a.get("albumName") or "", "nombre": a.get("assetCount", 0)}
                                  for a in self.immich.albums() if "album:" + a["id"] not in pris),
                                 key=lambda a: a["nom"].casefold()),
                "dossiers": [d for d in self.immich.dossiers() if "dossier:" + d not in pris]}
        return sortie

    def ajouter_sources(self, sorte: str, refs: list[str]) -> dict:
        """Ajoute des albums ou des dossiers à dater. Lecture seule d'Immich : rien n'y est écrit."""
        if sorte not in ("album", "dossier") or not refs:
            raise ErreurMillesime("Choix invalide.")
        if sorte == "album":
            connus = {a["id"]: a.get("albumName") or "" for a in self.immich.albums()}
        else:
            connus = {d: d.rstrip("/").rsplit("/", 1)[-1] for d in self.immich.dossiers()}
        for ref in refs:
            if ref not in connus:
                raise ErreurMillesime("Album ou dossier inconnu d'Immich : recharge la liste.")
            self.base.executer("INSERT OR IGNORE INTO sources(cle, sorte, ref, nom, ajoutee_le) VALUES(?,?,?,?,?)",
                               f"{sorte}:{ref}", sorte, ref, connus[ref], maintenant())
        return self.sources()

    def retirer_source(self, cle: str) -> dict:
        """Retire une source. Ses photos pas encore datées quittent Millésime ; celles déjà datées gardent
        leur date dans Immich et leur ligne au journal."""
        self._source(cle)
        for r in self.base.tous("SELECT asset_id FROM scans WHERE source=? AND statut<>'validee'", cle):
            self.base.executer("DELETE FROM visages WHERE asset_id=?", r["asset_id"])
            self.base.executer("DELETE FROM scans WHERE asset_id=?", r["asset_id"])
        self.base.executer("UPDATE scans SET source=NULL WHERE source=?", cle)
        self.base.executer("DELETE FROM sources WHERE cle=?", cle)
        return self.sources()

    def journal(self, n: int = 100) -> list[dict]:
        lignes = self.base.tous("SELECT * FROM journal ORDER BY id DESC LIMIT ?", n)
        for l in lignes:
            l["avant"], l["apres"] = json.loads(l["avant"] or "{}"), json.loads(l["apres"] or "{}")
        return lignes

    def annuler(self, journal_id: int) -> dict:
        j = self.base.un("SELECT * FROM journal WHERE id=?", journal_id)
        if not j or j["annule_le"]:
            raise ErreurMillesime("Entrée inconnue ou déjà annulée.")
        if j["action"] in ACTIONS_REGLAGES:
            raise ErreurMillesime("Un réglage ne s'annule pas ici : change-le dans Réglages, ou restaure une sauvegarde.")
        dernier = self.base.valeur("SELECT MAX(id) FROM journal WHERE asset_id=? AND annule_le IS NULL", j["asset_id"])
        if dernier != j["id"]:
            raise ErreurMillesime("Annule d'abord la modification la plus récente de cette photo.")
        avant, apres = json.loads(j["avant"]), json.loads(j["apres"])
        aid = j["asset_id"]
        if j["action"] == "nommer":
            self.immich.nommer_personne(aid, avant.get("nom") or "")
            self.base.executer("UPDATE visages SET person_nom=? WHERE person_id=?", avant.get("nom") or None, aid)
            self.base.executer("UPDATE journal SET annule_le=? WHERE id=?", maintenant(), journal_id)
            self.suggestions_cache = None
            return {"ok": True}
        if j["action"] == "fusionner":
            return self._annuler_fusion(j, avant, apres)
        if j["action"] == "detacher":
            return self._annuler_detacher(j, avant)
        if j["action"] == "valider":
            if avant.get("date"):
                self.immich.changer_date(aid, avant["date"])
            if apres.get("tag_id"):
                self.immich.detaguer(apres["tag_id"], [aid])
            for t in avant.get("tags_estimes", []):
                self.immich.taguer(t["id"], [aid])
            if apres.get("album_id") and apres["album_id"] not in {a["id"] for a in avant.get("albums", [])}:
                self.immich.retirer_album(apres["album_id"], [aid])
            for al in avant.get("albums", []):
                if al["nom"] in self.albums_non_datees():
                    self.immich.ajouter_album(al["id"], [aid])
        self.base.executer("UPDATE journal SET annule_le=? WHERE id=?", maintenant(), journal_id)
        # 2.13.0 : une photo datée sur l'avis d'un invité peut être un scan daté par tampon : son statut ne bouge pas
        self.base.executer("UPDATE scans SET statut='a_analyser', annee_validee=NULL WHERE asset_id=? AND type='non_datee'", aid)
        est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        return {"ok": True}

    # ------------------------------------------------------------------ Nommer
    def groupes_a_nommer(self, lien_immich: str | None = None) -> list[dict]:
        lignes = self.base.tous("""
            SELECT v.person_id, COUNT(*) AS visages,
                   SUM(CASE WHEN s.type='non_datee' THEN 1 ELSE 0 END) AS sur_non_datees,
                   MIN(v.face_id) AS face_id, MIN(v.asset_id) AS asset_id
            FROM visages v JOIN scans s ON s.asset_id = v.asset_id
            WHERE v.person_id IS NOT NULL AND (v.person_nom IS NULL OR v.person_nom = '')
              AND v.person_id NOT IN (SELECT person_id FROM groupes_ignores)
            GROUP BY v.person_id ORDER BY sur_non_datees DESC, visages DESC""")
        for g in lignes:
            g["exemples"] = self.base.tous("SELECT face_id, asset_id FROM visages WHERE person_id=? LIMIT 6",
                                           g["person_id"])
            g["lien_immich"] = f"{lien_immich or ''}/people/{g['person_id']}"
        return lignes

    @staticmethod
    def _cle_nom(nom: str) -> str:
        import unicodedata
        n = unicodedata.normalize("NFKD", " ".join((nom or "").split()).casefold())
        return "".join(c for c in n if not unicodedata.combining(c))

    def suggestions(self) -> list[dict]:
        """Personnes nommées d'Immich : celles présentes sur des scans d'abord (par nombre de scans), puis les autres."""
        import time as _t
        if self.suggestions_cache and _t.monotonic() - self.suggestions_cache[0] < 300:
            return self.suggestions_cache[1]
        sur_scans = {r["person_id"]: r["n"] for r in self.base.tous(
            "SELECT person_id, COUNT(DISTINCT asset_id) AS n FROM visages WHERE person_id IS NOT NULL GROUP BY person_id")}
        res = [{"person_id": p["id"], "nom": p["name"], "naissance": p.get("birthDate"),
                "sur_scans": sur_scans.get(p["id"], 0)}
               for p in self.immich.personnes() if (p.get("name") or "").strip()]
        res.sort(key=lambda p: (-p["sur_scans"], self._cle_nom(p["nom"])))
        self.suggestions_cache = (_t.monotonic(), res)
        return res

    def personne_existante(self, nom: str, sauf: str | None = None) -> dict | None:
        cle = self._cle_nom(nom)
        return next((p for p in self.suggestions() if self._cle_nom(p["nom"]) == cle and p["person_id"] != sauf), None)

    def nommer(self, person_id: str, nom: str) -> dict:
        nom = " ".join((nom or "").split())
        if len(nom) < 2:
            raise ErreurMillesime("Nom trop court.")
        existe = self.personne_existante(nom, sauf=person_id)
        if existe:
            raise ErreurMillesime(f"« {existe['nom']} » existe déjà dans Immich : choisis-le pour fusionner, "
                                  "sinon Immich aurait deux personnes du même nom.")
        self.suggestions_cache = None
        self.immich.nommer_personne(person_id, nom)
        self.base.executer("UPDATE visages SET person_nom=? WHERE person_id=?", nom, person_id)
        self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                           person_id, "nommer", json.dumps({"nom": ""}), json.dumps({"nom": nom}), maintenant())
        return {"ok": True, "nom": nom}

    def _visages_de_personne(self, person_id: str) -> list[str]:
        """Tous les visages d'une personne dans Immich (pas seulement ceux des scans)."""
        ids = []
        for a in self.immich.rechercher({"personIds": [person_id]}, 5000):
            ids += [f["id"] for f in self.immich.visages(a["id"]) if (f.get("person") or {}).get("id") == person_id]
        return ids

    def apercu_fusion(self, source_id: str, cible_id: str) -> dict:
        cible = next((p for p in self.suggestions() if p["person_id"] == cible_id), None)
        if not cible:
            raise ErreurMillesime("Personne cible introuvable dans Immich.")
        src = self.base.tous("SELECT face_id, asset_id FROM visages WHERE person_id=? LIMIT 6", source_id)
        exemples = self.base.tous("SELECT face_id, asset_id FROM visages WHERE person_id=? LIMIT 6", cible_id)
        if len(exemples) < 6:
            vus = {e["asset_id"] for e in exemples}
            for a in self.immich.rechercher({"personIds": [cible_id]}, 30):
                if len(exemples) >= 6:
                    break
                if a["id"] in vus:
                    continue
                f = next((x for x in self.immich.visages(a["id"]) if (x.get("person") or {}).get("id") == cible_id), None)
                if f:
                    exemples.append({"face_id": f["id"], "asset_id": a["id"]})
        return {"source": src, "cible": {**cible, "exemples": exemples}}

    def fusionner(self, source_id: str, cible_id: str) -> dict:
        """Fusionne le groupe sans nom dans une personne existante, en notant ses visages pour pouvoir annuler."""
        if source_id == cible_id:
            raise ErreurMillesime("Impossible de fusionner une personne avec elle-même.")
        cible = next((p for p in self.suggestions() if p["person_id"] == cible_id), None)
        if not cible:
            raise ErreurMillesime("Personne cible introuvable dans Immich.")
        source = self.immich.personne(source_id)
        faces = self._visages_de_personne(source_id)
        avant = {"source_id": source_id, "nom": source.get("name") or "", "naissance": source.get("birthDate"),
                 "faces": faces}
        apres = {"cible_id": cible_id, "cible_nom": cible["nom"]}
        jid = self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                 source_id, "fusionner", json.dumps(avant), json.dumps(apres), maintenant())
        try:
            reponse = self.immich.fusionner_personnes(cible_id, [source_id])
            # M29 : Immich répond 200 même quand il refuse ; chaque personne dit alors « success: false »
            refus = [x for x in reponse or [] if isinstance(x, dict) and x.get("id") == source_id and not x.get("success", True)]
            if refus:
                raise ErreurImmich(f"fusion refusée ({refus[0].get('error') or 'sans motif'})")
        except ErreurImmich as e:
            apres["erreur"] = str(e)
            self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps(apres), jid)
            raise ErreurMillesime(f"Immich a refusé la fusion : {e}. Rien n'a changé dans Millésime ; voir le journal.") from e
        self.base.executer("UPDATE visages SET person_id=?, person_nom=?, naissance=? WHERE person_id=?",
                           cible_id, cible["nom"], cible.get("naissance"), source_id)
        self.base.executer("DELETE FROM frises WHERE person_id IN (?, ?)", source_id, cible_id)
        self.suggestions_cache = None
        est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        return {"ok": True, "journal": jid, "visages": len(faces), "cible": cible["nom"]}

    def detacher_visage(self, asset_id: str, face_id: str) -> dict:
        """2.3.0 : « ce visage n'est pas cette personne ». Immich ne sait pas laisser un visage sans personne :
        il passe dans une personne neuve, sans nom (un groupe à nommer). Noté au journal, annulable."""
        v = self.base.un("SELECT * FROM visages WHERE face_id=? AND asset_id=?", face_id, asset_id)
        if not v or not v["person_id"] or not v["person_nom"]:
            raise ErreurMillesime("Ce visage n'est rattaché à aucune personne nommée sur cette photo.")
        avant = {"face_id": face_id, "person_id": v["person_id"], "nom": v["person_nom"] or "", "naissance": v["naissance"]}
        jid = self.base.executer("INSERT INTO journal(asset_id, action, avant, apres, le) VALUES(?,?,?,?,?)",
                                 asset_id, "detacher", json.dumps(avant), json.dumps({}), maintenant())
        try:
            nouvelle = self.immich.creer_personne("")
            self.immich.reassigner_visage(face_id, nouvelle["id"])
        except ErreurImmich as e:
            raise ErreurMillesime(f"Immich a refusé : {e}. Voir le journal.") from e
        self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps({"person_id": nouvelle["id"]}), jid)
        self.base.executer("UPDATE visages SET person_id=?, person_nom=NULL, naissance=NULL, person_masque=0 WHERE face_id=?",
                           nouvelle["id"], face_id)
        self.base.executer("DELETE FROM frises WHERE person_id=?", v["person_id"])
        self.suggestions_cache = None
        est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        return {"ok": True, "journal": jid, "nom": avant["nom"]}

    def _annuler_detacher(self, j: dict, avant: dict) -> dict:
        self.immich.reassigner_visage(avant["face_id"], avant["person_id"])
        self.base.executer("UPDATE visages SET person_id=?, person_nom=?, naissance=? WHERE face_id=?",
                           avant["person_id"], avant.get("nom") or None, avant.get("naissance"), avant["face_id"])
        self.base.executer("DELETE FROM frises WHERE person_id=?", avant["person_id"])
        self.base.executer("UPDATE journal SET annule_le=? WHERE id=?", maintenant(), j["id"])
        self.suggestions_cache = None
        est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        return {"ok": True}

    def _annuler_fusion(self, j: dict, avant: dict, apres: dict) -> dict:
        """Recrée une personne et lui rend les visages notés avant la fusion. M29 : une fusion en échec dont la
        personne d'origine existe encore n'a rien à défaire ; un visage qu'Immich refuse de rendre est dit."""
        if apres.get("erreur"):
            try:
                self.immich.personne(avant["source_id"])
                existe = True
            except ErreurImmich:                     # disparue : la fusion a peut-être eu lieu malgré l'erreur
                existe = False
            if existe:
                self.base.executer("UPDATE journal SET annule_le=? WHERE id=?", maintenant(), j["id"])
                return {"ok": True, "visages": 0, "non_defaits": [], "message": "La fusion n'avait pas eu lieu : rien à défaire."}
        try:
            nouvelle = self.immich.creer_personne(avant.get("nom") or "")
        except ErreurImmich as e:
            raise ErreurMillesime(f"Immich a refusé de recréer la personne : {e}. Rien n'a été défait.") from e
        rendus, non_defaits = [], []
        for fid in avant.get("faces", []):
            try:
                self.immich.reassigner_visage(fid, nouvelle["id"])
                rendus.append(fid)
            except ErreurImmich as e:
                log.warning("Annulation de fusion : visage %s non rendu (%s)", fid, e)
                non_defaits.append(fid)
        if rendus:
            marque = ",".join("?" * len(rendus))
            self.base.executer(f"UPDATE visages SET person_id=?, person_nom=?, naissance=NULL WHERE face_id IN ({marque})",
                               nouvelle["id"], avant.get("nom") or None, *rendus)
        if non_defaits:
            self.base.executer("UPDATE journal SET apres=? WHERE id=?", json.dumps({**apres, "non_defaits": non_defaits}), j["id"])
        self.base.executer("DELETE FROM frises WHERE person_id=?", apres.get("cible_id"))
        self.base.executer("UPDATE journal SET annule_le=? WHERE id=?", maintenant(), j["id"])
        self.suggestions_cache = None
        est.recalculer_propositions(self.base, self.cfg.seuil_doute)
        message = (f"Annulée en partie : {len(non_defaits)} visage{'s' if len(non_defaits) > 1 else ''} refusé"
                   f"{'s' if len(non_defaits) > 1 else ''} par Immich reste{'nt' if len(non_defaits) > 1 else ''} chez "
                   f"{apres.get('cible_nom') or 'la personne cible'} : à défaire dans Immich." if non_defaits else "")
        return {"ok": True, "person_id": nouvelle["id"], "visages": len(rendus), "non_defaits": non_defaits, "message": message}

    def ignorer_groupe(self, person_id: str) -> dict:
        self.base.executer("INSERT OR IGNORE INTO groupes_ignores(person_id) VALUES(?)", person_id)
        return {"ok": True}

    def sans_naissance(self) -> list[dict]:
        return self.base.tous("""
            SELECT v.person_id, v.person_nom AS nom, COUNT(DISTINCT v.asset_id) AS scans
            FROM visages v JOIN scans s ON s.asset_id = v.asset_id
            WHERE v.person_nom IS NOT NULL AND v.person_nom <> '' AND v.naissance IS NULL
            GROUP BY v.person_id ORDER BY scans DESC""")

    # ------------------------------------------------------------------ frise
    def frise(self, person_id: str, forcer: bool = False) -> dict:
        """Visages d'une personne aux âges connus : scans datés + photos numériques (hors scans non datés)."""
        c = self.base.un("SELECT * FROM frises WHERE person_id=?", person_id)
        if c and not forcer and c["maj"][:10] == maintenant()[:10]:
            return json.loads(c["contenu"])
        p = self.immich.personne(person_id)
        naissance = est.parse_date(p.get("birthDate"))
        exclus = {r["asset_id"] for r in self.base.tous("SELECT asset_id FROM scans WHERE type='non_datee'")}
        datees = {r["asset_id"]: r["date_tampon"] for r in self.base.tous("SELECT asset_id, date_tampon FROM scans "
                                                                           "WHERE type='datee'")}
        candidats = []
        for a in self.immich.rechercher({"personIds": [person_id]}, 600):
            if a["id"] in exclus:
                continue
            d = est.parse_date(datees.get(a["id"]) or (a.get("exifInfo") or {}).get("dateTimeOriginal")
                               or a.get("localDateTime"))
            if d and (not naissance or d >= naissance):
                candidats.append((d, a["id"]))
        candidats.sort()
        if len(candidats) > 12:
            pas = len(candidats) / 12
            candidats = [candidats[int(i * pas)] for i in range(12)]
        elements = []
        for d, aid in candidats:
            f = next((x for x in self.immich.visages(aid) if (x.get("person") or {}).get("id") == person_id), None)
            if f:
                elements.append({"asset_id": aid, "face_id": f["id"], "date": d.isoformat(),
                                 "age": round((d - naissance).days / 365.25, 1) if naissance else None,
                                 "source": "tampon" if aid in datees else "numérique"})
        contenu = {"person_id": person_id, "nom": p.get("name") or "", "naissance": p.get("birthDate"),
                   "elements": elements}
        self.base.executer("INSERT INTO frises(person_id, contenu, maj) VALUES(?,?,?) ON CONFLICT(person_id) "
                           "DO UPDATE SET contenu=excluded.contenu, maj=excluded.maj",
                           person_id, json.dumps(contenu), maintenant())
        return contenu

    # ------------------------------------------------------------------ état (carnet)
    def etat_ha(self) -> dict:
        """Pour Home Assistant : des nombres et l'état du calculateur, jamais un nom de personne."""
        a = self.accueil()["compteurs"]
        pc = self.etat_pc()
        return {"a_dater": a["a_dater"], "a_trancher": a["a_trancher"], "a_nommer": a["a_nommer"],
                "validees": a["validees"], "total": a["total"], "sans_naissance": len(self.sans_naissance()),
                "a_analyser": pc["restants"], "pc": pc["etat"], "pc_pourcentage": pc.get("pourcentage"),
                "pc_reste_min": pc.get("reste_min"), "pc_dernier_contact": pc.get("le")}

    def etat(self) -> dict:
        a = self.accueil()["compteurs"]
        t = self.compter_taches()
        pc = self.pc_actif()
        n = t["calibrage"] + t["a_dater"]
        en_veille = bool(pc and pc["actif"] and pc.get("veille"))
        if not n:
            message = None
        elif en_veille:
            message = f"Millésime : {n} visage(s) en cours d'analyse sur le PC"
        else:
            message = f"Millésime : {n} visage(s) à analyser — allume le PC et ouvre Docker Desktop"
        return {"a_analyser": n, "scans_a_analyser": a["a_analyser"], "pc_connecte": en_veille, "pc_en_veille": en_veille,
                "a_dater": a["a_dater"], "a_trancher": a["a_trancher"], "a_nommer": a["a_nommer"],
                "validees": a["validees"], "sans_naissance": self.sans_naissance(), "message": message}
