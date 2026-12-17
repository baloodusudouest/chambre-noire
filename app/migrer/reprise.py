"""Reprise de l'état de Transhumance au premier démarrage du module Migrer (Chambre noire 1.0.0, tranche 4).

Choix du 18/12/2026 : le module garde sa propre base (`<données>/migrer/transhumance.db`, schéma de Transhumance).
L'import recopie l'ancien dossier de données (base, `reglages.json`, `correspondance.csv`, `instantanes.jsonl`,
MP4 déjà fabriqués dans `encodes/`) depuis `CHAMBRE_NOIRE_IMPORT_TRANSHUMANCE` (défaut `/import/transhumance` ;
dans la stack : `${DOCKER_ROOT}/transhumance:/import/transhumance:ro`), seulement si le module n'a pas encore de base.
L'ancien dossier n'est jamais modifié. Comptes de contrôle (photos par état, dossiers, journal, file des vidéos)
égaux entre la source et la copie, sinon refus. Le dossier est à root sur le NAS : un fichier illisible arrête la
reprise avec un message clair (`chmod -R a+rX`). Transhumance doit avoir été arrêtée proprement (fait le 17/12/2026).
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

NOM_BASE = "transhumance.db"
IGNORES = {"session_generation", "copies"}


def dossier_import() -> Path:
    return Path(os.environ.get("CHAMBRE_NOIRE_IMPORT_TRANSHUMANCE", "/import/transhumance").strip() or "/import/transhumance")


def comptes(base: Path, immuable: bool = False) -> dict:
    c = sqlite3.connect(f"file:{base}?mode=ro" + ("&immutable=1" if immuable else ""), uri=True)
    try:
        par_etat = {e: n for e, n in c.execute("SELECT etat, COUNT(*) FROM photos GROUP BY etat")}
        def n(table):
            try:
                return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:      # base d'avant la 0.10.0 : table absente
                return 0
        return {"photos": sum(par_etat.values()), "par_etat": par_etat, "dossiers": n("dossiers"),
                "journal": n("journal"), "encodages": n("encodages")}
    finally:
        c.close()


def reprendre(cible: Path, source: Path | None = None) -> dict | None:
    cible = Path(cible)
    source = Path(source or dossier_import())
    if (cible / NOM_BASE).exists() or not (source / NOM_BASE).is_file():
        return None
    provisoire = cible.with_name(cible.name + ".reprise")
    shutil.rmtree(provisoire, ignore_errors=True)
    try:
        shutil.copytree(source, provisoire, ignore=lambda _d, noms: [x for x in noms if x in IGNORES],
                        copy_function=shutil.copy2)
    except (PermissionError, shutil.Error) as e:
        shutil.rmtree(provisoire, ignore_errors=True)
        raise RuntimeError(f"Reprise de Transhumance refusée : fichier illisible dans l'ancien dossier ({e}). "
                           "Le rendre lisible (chmod -R a+rX), puis redémarrer.") from e
    try:
        avant = comptes(source / NOM_BASE, immuable=True)
        apres = comptes(provisoire / NOM_BASE)
    except sqlite3.Error as e:
        shutil.rmtree(provisoire, ignore_errors=True)
        raise RuntimeError(f"Reprise de Transhumance refusée : base illisible ({e}).") from e
    if avant != apres:
        shutil.rmtree(provisoire, ignore_errors=True)
        wal = " Un journal -wal traîne à côté de l'ancienne base : Transhumance n'a pas été arrêtée proprement." \
            if (source / (NOM_BASE + "-wal")).exists() else ""
        raise RuntimeError(f"Reprise de Transhumance refusée : comptes différents après la copie ({avant} ≠ {apres}).{wal}")
    if cible.exists():
        shutil.rmtree(cible)
    provisoire.rename(cible)
    return {"source": str(source), **apres}
