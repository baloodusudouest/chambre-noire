"""Chambre noire 1.0.0 (fusion du 17/12/2026) : les modules de l'appli.

Une seule appli annexe d'Immich pour traiter les photos : Numériser (ancienne Chambre noire), Dater › Scans
(ancien Millésime), Dater › Pellicule (ancienne Éphéméride), Migrer (ancienne Transhumance). Chaque module arrive
par tranche (dossier « Chambre noire — dossier 1-0-0 » du coffre) : tant qu'il n'est pas construit, il n'est pas
« actif » et son entrée n'apparaît pas dans le rail. Ouverture module par module, chaque module d'abord en lecture
seule (porte 2 du 17/12/2026).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    id: str            # identifiant stable (journal, adresses)
    nom: str           # nom affiché
    page: str          # page de l'écran (« #/<page> »)
    etape: str         # étape du chemin des photos, dans À traiter
    actif: bool        # construit et branché dans cette version


# Ordre = chemin d'une photo, du tirage papier ou de la Pellicule jusqu'au stockage d'Immich.
MODULES: tuple[Module, ...] = (
    Module("numeriser", "Numériser", "numeriser", "1 · Numériser", True),
    Module("dater_pellicule", "Dater › Pellicule", "dater", "2a · Dater la Pellicule", True),    # tranche 3 (1.0.0-dev.3)
    Module("dater_scans", "Dater › Scans", "dater", "2b · Dater les scans", True),             # tranche 2 (1.0.0-dev.2)
    Module("migrer", "Migrer", "migrer", "3 · Migrer", True),                                   # tranche 4 (1.0.0-dev.4)
)


def actifs() -> list[Module]:
    return [m for m in MODULES if m.actif]


# Modules qu'un réglage peut couper (Réglages) : l'entrée disparaît du rail et rien ne tourne (critère 8 du dossier).
COUPABLES = ("migrer",)


def pour_session(coupes: set[str] | frozenset = frozenset()) -> list[dict]:
    """Ce que l'écran reçoit dans /api/session : les modules actifs et non coupés, dans l'ordre du chemin."""
    return [{"id": m.id, "nom": m.nom, "page": m.page, "etape": m.etape} for m in actifs() if m.id not in coupes]


def est_actif(module_id: str) -> bool:
    return any(m.id == module_id and m.actif for m in MODULES)
