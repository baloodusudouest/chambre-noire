"""Reprise de l'état de Millésime au premier démarrage du module Dater › Scans (Chambre noire 1.0.0, tranche 2).

Choix du 17/12/2026 : le module garde sa propre base (`<données>/dater-scans/millesime.db`, même schéma que
Millésime 2.18.1). L'import est une **copie cohérente** de l'ancienne base (API de sauvegarde de SQLite), lue dans
un dossier monté en lecture seule (`CHAMBRE_NOIRE_IMPORT_MILLESIME`, défaut `/import/millesime` ; dans la stack :
`${DOCKER_ROOT}/millesime/state:/import/millesime:ro`). Il ne se fait que si la base du module n'existe pas encore :
une base déjà là n'est jamais écrasée. L'ancien dossier n'est jamais modifié ; Millésime doit être arrêté avant.

Rejouable pour l'essai à blanc : effacer `dater-scans/millesime.db` (et ses -wal, -shm), redémarrer.
Comptes de contrôle rendus (et notés au journal de Chambre noire) : scans par statut, visages, journal.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

NOM_BASE = "millesime.db"


def dossier_import() -> Path:
    return Path(os.environ.get("CHAMBRE_NOIRE_IMPORT_MILLESIME", "/import/millesime").strip() or "/import/millesime")


def comptes(chemin: Path, immuable: bool = False) -> dict:
    """Comptes de contrôle d'une base de Millésime (lue sans rien écrire ; `immuable` : dossier en lecture seule)."""
    c = sqlite3.connect(f"file:{chemin}?mode=ro" + ("&immutable=1" if immuable else ""), uri=True)
    try:
        par_statut = {s: n for s, n in c.execute(
            "SELECT statut, COUNT(*) FROM scans WHERE type='non_datee' GROUP BY statut")}
        return {"scans": sum(n for (n,) in c.execute("SELECT COUNT(*) FROM scans")),
                "par_statut": par_statut,
                "visages": c.execute("SELECT COUNT(*) FROM visages").fetchone()[0],
                "journal": c.execute("SELECT COUNT(*) FROM journal").fetchone()[0]}
    finally:
        c.close()


def reprendre(etat_dir: Path, source_dir: Path | None = None) -> dict | None:
    """Copie l'ancienne base de Millésime dans le module si le module n'a pas encore de base.
    Rend les comptes de contrôle (source et copie, qui doivent être égaux), ou None si rien n'a été repris."""
    cible = Path(etat_dir) / NOM_BASE
    source = Path(source_dir or dossier_import()) / NOM_BASE
    if cible.exists() or not source.is_file():
        return None
    # L'ancien dossier est monté en lecture seule : la base et son journal WAL (-wal, s'il en reste un après un arrêt
    # brutal) sont d'abord recopiés à côté de la cible, puis ouverts normalement (SQLite rejoue le WAL), puis copiés par
    # l'API de sauvegarde. Rien n'est jamais écrit dans l'ancien dossier.
    tampon = Path(etat_dir) / "reprise-millesime"
    shutil.rmtree(tampon, ignore_errors=True)
    tampon.mkdir(parents=True)
    for suffixe in ("", "-wal"):
        f = source.with_name(source.name + suffixe)
        if f.is_file():
            shutil.copy2(f, tampon / f.name)
    provisoire = cible.with_suffix(".db.reprise")
    provisoire.unlink(missing_ok=True)
    src = sqlite3.connect(tampon / NOM_BASE)
    dst = sqlite3.connect(provisoire)
    try:
        src.backup(dst)
        dst.commit()
    finally:
        dst.close()
        src.close()
    avant, apres = comptes(tampon / NOM_BASE), comptes(provisoire)
    shutil.rmtree(tampon, ignore_errors=True)
    if avant != apres:
        provisoire.unlink(missing_ok=True)
        raise RuntimeError(f"Reprise de Millésime refusée : comptes différents après la copie ({avant} ≠ {apres}).")
    provisoire.rename(cible)
    return {"source": str(source.parent), **apres}
