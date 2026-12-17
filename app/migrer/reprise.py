"""Reprise de l'état de Transhumance au premier démarrage du module Migrer (Chambre noire 1.0.0, tranche 4).

Choix du 18/12/2026 : le module garde sa propre base (`<données>/migrer/transhumance.db`, schéma de Transhumance).
L'import recopie l'ancien dossier de données (base, `reglages.json`, `correspondance.csv`, `instantanes.jsonl`,
MP4 déjà fabriqués dans `encodes/`) depuis `CHAMBRE_NOIRE_IMPORT_TRANSHUMANCE` (défaut `/import/transhumance` ;
dans la stack : `${DOCKER_ROOT}/transhumance:/import/transhumance:ro`), seulement si le module n'a pas encore de base.
L'ancien dossier n'est jamais modifié. Comptes de contrôle (photos par état, dossiers, journal, file des vidéos)
égaux entre la source (base et -wal relus dans un tampon) et la copie, sinon refus. Le dossier est à root sur le NAS : un fichier illisible arrête la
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
    tampon = cible.with_name(cible.name + ".tampon")
    for d in (provisoire, tampon):
        shutil.rmtree(d, ignore_errors=True)
    try:
        shutil.copytree(source, provisoire, ignore=lambda _d, noms: [x for x in noms if x in IGNORES],
                        copy_function=shutil.copy2)
        # 1.0.0-dev.5 (essai à blanc du 18/12/2026, « no such table: photos ») : la base de Transhumance peut tenir
        # tout ou partie dans son journal -wal (arrêt sans dernier point de contrôle). L'ancien dossier étant monté en
        # lecture seule, SQLite ne peut pas y rejouer le journal : la base et son -wal sont recopiés dans un tampon
        # inscriptible, ouverts normalement (le journal est rejoué), et ce sont ces comptes-là qui font foi.
        tampon.mkdir(parents=True)
        for suffixe in ("", "-wal"):
            f = source / (NOM_BASE + suffixe)
            if f.is_file():
                shutil.copy2(f, tampon / f.name)
    except (PermissionError, shutil.Error) as e:
        for d in (provisoire, tampon):
            shutil.rmtree(d, ignore_errors=True)
        raise RuntimeError(f"Reprise de Transhumance refusée : fichier illisible dans l'ancien dossier ({e}). "
                           "Le rendre lisible (chmod -R a+rX), puis redémarrer.") from e
    wal = (source / (NOM_BASE + "-wal")).is_file()
    try:
        avant = comptes(tampon / NOM_BASE)
        _integrer_journal(provisoire / NOM_BASE)       # la copie garde une base sans -wal
        apres = comptes(provisoire / NOM_BASE)
    except sqlite3.Error as e:
        for d in (provisoire, tampon):
            shutil.rmtree(d, ignore_errors=True)
        raise RuntimeError(f"Reprise de Transhumance refusée : base illisible ({e}).") from e
    shutil.rmtree(tampon, ignore_errors=True)
    if avant != apres:
        shutil.rmtree(provisoire, ignore_errors=True)
        raise RuntimeError(f"Reprise de Transhumance refusée : comptes différents après la copie ({avant} ≠ {apres}).")
    if cible.exists():
        shutil.rmtree(cible)
    provisoire.rename(cible)
    return {"source": str(source), **apres, "journal_wal": wal}


def _integrer_journal(base: Path) -> None:
    """Rejoue le -wal recopié dans la base de la copie, puis le vide (la copie est la nôtre, inscriptible)."""
    c = sqlite3.connect(base)
    try:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("PRAGMA journal_mode=DELETE")       # le module la repasse en WAL à son ouverture
    finally:
        c.close()
    for suffixe in ("-wal", "-shm"):
        Path(str(base) + suffixe).unlink(missing_ok=True)
