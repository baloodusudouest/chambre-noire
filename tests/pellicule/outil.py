"""Accès des tests repris d'Éphéméride (tests/outil.py du dépôt verif-dates-photos) au module Dater › Pellicule de
Chambre noire 1.0.0 (tranche 3).

`charger()` relit l'environnement (rechargement des modules de `app/pellicule/` dans l'ordre de leurs dépendances,
puis de `app/main.py`), prépare Chambre noire comme le ferait la stack (`config.charger()`, sans attente après un
mauvais mot de passe, sans relecture de fond ni reprise) et rend un objet qui se comporte comme l'ancien module
unique d'Éphéméride : `outil.STATE`, `outil.scan_worker`, `outil.app`… Remplacer un nom le remplace dans le module
qui le définit. `client(outil)` rend un client de test démarré (cycle de Chambre noire), comme `TestClient(app)`
le faisait pour Éphéméride, qui n'avait pas de cycle obligatoire.
"""
import dataclasses
import importlib
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

ORDRE = ["reglages", "etat", "dates", "exif", "immich", "analyse", "actions", "routes"]
_CLIENTS: list = []


class Outil:
    def __init__(self, modules):
        object.__setattr__(self, "_modules", modules)

    def __getattr__(self, nom):
        for m in reversed(self._modules):
            if nom in vars(m):
                return vars(m)[nom]
        raise AttributeError(nom)

    def module_de(self, nom):
        for m in self._modules:
            if nom in vars(m) and not isinstance(vars(m)[nom], type(sys)):
                return m
        raise AttributeError(nom)

    def __setattr__(self, nom, valeur):
        cibles = [m for m in self._modules if nom in vars(m)] or [self._modules[-1]]
        for m in cibles:
            setattr(m, nom, valeur)


def charger(recharger=True):
    from app import config as config_mod
    modules = []
    for nom in ORDRE:
        m = importlib.import_module(f"app.pellicule.{nom}")
        modules.append(importlib.reload(m) if recharger else m)
    main = importlib.import_module("app.main")
    main = importlib.reload(main) if recharger else main
    cfg = dataclasses.replace(config_mod.charger(), attente_connexion=False,
                              static=Path(main.__file__).parent / "static")
    main.ETAT.clear()
    main.ETAT.update(cfg=cfg, synchro_auto=False, boucle_auto=False, encodeur_nas=False,
                     import_transhumance=cfg.data / "pas-de-transhumance", import_millesime=cfg.data / "pas-de-millesime",
                     import_ephemeride=cfg.data / "pas-d-ephemeride")
    R = modules[0]
    R.configurer(cfg.data, cfg.lecture_seule, cfg.origine_lecture_seule or "appli")   # comme au démarrage
    return Outil([main] + modules)        # un nom présent des deux côtés (LectureSeule…) : celui du module


def client(outil) -> TestClient:
    """Client démarré (cycle de Chambre noire), non connecté."""
    c = TestClient(outil.app)
    c.__enter__()
    _CLIENTS.append(c)
    return c


def fermer() -> None:
    while _CLIENTS:
        try:
            _CLIENTS.pop().__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass
