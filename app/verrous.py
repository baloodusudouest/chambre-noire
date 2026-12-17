"""Verrou par dossier commun aux modules qui écrivent dans le dossier des photos (Chambre noire 1.0.0).

Correction de la porte 2 (17/12/2026) : Dater › Pellicule (dates des fichiers, renommage) et Migrer (copie puis
suppression des originaux) ne doivent jamais travailler en même temps dans le même dossier. Un module prend les
dossiers qu'il va toucher avant d'écrire ; un dossier est occupé si lui, l'un de ses parents ou l'un de ses
sous-dossiers est déjà pris par un **autre** module. Un module ne se bloque pas lui-même (ses tâches sont déjà mises
à la file par son propre verrou). Les verrous vivent en mémoire : un seul worker uvicorn (déjà la règle de l'appli) ;
un redémarrage les libère tous, et aucune tâche ne survit à un redémarrage.
"""
from __future__ import annotations

import threading
from pathlib import Path


class Occupe(Exception):
    """Un dossier demandé est pris par un autre module."""

    def __init__(self, dossier: str, module: str):
        super().__init__(f"Le dossier « {Path(dossier).name or dossier} » est en cours de traitement par {NOMS.get(module, module)} : "
                         "réessaie à la fin.")
        self.dossier, self.module = dossier, module


NOMS = {"dater_pellicule": "Dater › Pellicule", "migrer": "Migrer"}
_verrou = threading.Lock()
_pris: dict[str, str] = {}          # chemin absolu normalisé → module


def _cle(dossier) -> str:
    return str(Path(dossier).resolve(strict=False))


def _croise(a: str, b: str) -> bool:
    return a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/")


def prendre(dossiers, module: str) -> None:
    """Prend tous les dossiers d'un coup, ou aucun (Occupe si l'un croise un dossier d'un autre module)."""
    cles = {_cle(d) for d in dossiers}
    with _verrou:
        for c in cles:
            for autre, qui in _pris.items():
                if qui != module and _croise(c, autre):
                    raise Occupe(autre, qui)
        for c in cles:
            _pris[c] = module


def liberer(dossiers, module: str) -> None:
    with _verrou:
        for c in {_cle(d) for d in dossiers}:
            if _pris.get(c) == module:
                del _pris[c]


def liberer_tout(module: str) -> None:
    with _verrou:
        for c in [c for c, qui in _pris.items() if qui == module]:
            del _pris[c]


def pris() -> dict[str, str]:
    with _verrou:
        return dict(_pris)
