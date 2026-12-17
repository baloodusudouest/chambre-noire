"""Reprise de l'état d'Éphéméride au premier démarrage du module Dater › Pellicule (Chambre noire 1.0.0, tranche 3).

Porte 2 (17/12/2026) : l'état JSON d'Éphéméride est gardé tel quel. L'import recopie tout l'ancien dossier de données
(`results.json`, `corrections.csv`, `corrigees.json`, `validees.json`, `reglages.json`, `cache.json`, miniatures,
`originaux-avant-date/`…) dans `<données>/dater-pellicule/`, depuis un dossier monté en lecture seule
(`CHAMBRE_NOIRE_IMPORT_EPHEMERIDE`, défaut `/import/ephemeride` ; dans la stack :
`${DOCKER_ROOT}/verif-dates-photos/data:/import/ephemeride:ro`). Seulement si le module n'a encore aucun état ;
l'ancien dossier n'est jamais modifié. Copie d'abord dans un dossier provisoire, comptes de contrôle comparés, puis
mise en place d'un coup.

Ce dossier appartient à root sur le NAS (relevé du 17/12/2026) et Chambre noire ne tourne pas en root : un fichier
illisible arrête la reprise avec un message qui le nomme (à rendre lisible : `chmod -R a+rX` sur l'ancien dossier).
"""
from __future__ import annotations

import csv
import json
import os
import shutil
from pathlib import Path

ETAT = ("results.json", "reglages.json", "corrections.csv", "corrigees.json", "validees.json")
IGNORES = {"session_generation", "cle-session"}   # 1.0.0-dev.5 : « cle-session », clé de session d'une ancienne Éphéméride
# (fichier à root, illisible depuis le conteneur sur le NAS, essai à blanc du 18/12/2026) : jamais utile à la reprise


def dossier_import() -> Path:
    return Path(os.environ.get("CHAMBRE_NOIRE_IMPORT_EPHEMERIDE", "/import/ephemeride").strip() or "/import/ephemeride")


def _json(chemin: Path, cle: str | None = None) -> int:
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0
    return len(d.get(cle) or []) if cle else len(d)


def comptes(dossier: Path) -> dict:
    """Comptes de contrôle d'un dossier d'état d'Éphéméride (lecture seule)."""
    dossier = Path(dossier)
    lignes = 0
    if (dossier / "corrections.csv").is_file():
        with open(dossier / "corrections.csv", encoding="utf-8", newline="") as f:
            lignes = sum(1 for _ in csv.reader(f))
    avant_date = dossier / "originaux-avant-date"
    return {"photos": _json(dossier / "results.json", "items"),
            "corrigees": _json(dossier / "corrigees.json"),
            "validees": _json(dossier / "validees.json"),
            "journal": lignes,
            "originaux_avant_date": sum(1 for p in avant_date.rglob("*") if p.is_file()) if avant_date.is_dir() else 0}


def deja_la(cible: Path) -> bool:
    return any((Path(cible) / f).exists() for f in ETAT)


def reprendre(cible: Path, source: Path | None = None) -> dict | None:
    """Recopie l'état d'Éphéméride dans `cible` si le module n'en a pas encore. Rend les comptes (ou None)."""
    cible = Path(cible)
    source = Path(source or dossier_import())
    if deja_la(cible) or not source.is_dir() or not any((source / f).is_file() for f in ETAT):
        return None
    provisoire = cible.with_name(cible.name + ".reprise")
    shutil.rmtree(provisoire, ignore_errors=True)
    try:
        shutil.copytree(source, provisoire, ignore=lambda _d, noms: [n for n in noms if n in IGNORES],
                        copy_function=shutil.copy2)
    except (PermissionError, shutil.Error) as e:
        shutil.rmtree(provisoire, ignore_errors=True)
        raise RuntimeError(f"Reprise d'Éphéméride refusée : fichier illisible dans l'ancien dossier ({e}). "
                           "Le rendre lisible (chmod -R a+rX), puis redémarrer.") from e
    avant, apres = comptes(source), comptes(provisoire)
    if avant != apres:
        shutil.rmtree(provisoire, ignore_errors=True)
        raise RuntimeError(f"Reprise d'Éphéméride refusée : comptes différents après la copie ({avant} ≠ {apres}).")
    if cible.exists():                     # dossier vide (ou miniatures seules) laissé par un démarrage précédent
        shutil.rmtree(cible)
    provisoire.rename(cible)
    return {"source": str(source), **apres}
