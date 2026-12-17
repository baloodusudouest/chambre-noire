"""Configuration du module Migrer (ancienne Transhumance 0.10.3) dans Chambre noire 1.0.0 (tranche 4, 18/12/2026).

La classe `Config` est celle de Transhumance, inchangée (le code de `passage.py` et ses tests la construisent tels
quels). `depuis_chambre_noire()` la remplit depuis Chambre noire :
- **seconde clé Immich**, réservée à Migrer (porte 2 : suppression forcée des anciennes entrées) :
  `CHAMBRE_NOIRE_IMMICH_CLE_MIGRER` (compte administrateur : `systemConfig.read` pour la reconnaissance) ;
- dossier des photos `CHAMBRE_NOIRE_PHOTOS` (défaut `/photos`) et le même dossier vu par Immich
  `CHAMBRE_NOIRE_IMMICH_PHOTOS` (ancien `TRANSHUMANCE_RACINE_IMMICH`), partagés avec Dater › Pellicule ;
- état dans `<données>/migrer/` (base `transhumance.db`, `reglages.json`, `correspondance.csv`, `encodes/`…) ;
- lecture seule de Chambre noire ; sas des vidéos `CHAMBRE_NOIRE_SAS` (facultatif, défaut `<photos>/#recycle/transhumance-sas`).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import maison

APPLI = "transhumance"
VRAI = maison.VRAI


@dataclass
class Config:
    password: str
    immich_url: str
    immich_cle: str
    photos: Path                      # le dossier des photos, monté dans le conteneur
    racine_immich: str                # le même dossier, tel qu'Immich le voit (chemin des photos externes)
    data: Path
    static: Path
    pellicule: str = "Pellicule"      # dossier de premier niveau rangé année / évènement
    albums: str = "Albums"            # dossier de premier niveau dont le nom ne préfixe pas l'album
    lecture_seule: bool = False
    lecture_seule_origine: str = ""
    attente_connexion: bool = True
    attente_files: float = 5.0        # secondes entre deux regards sur les files d'Immich
    delai_files: float = 3600.0       # attente maximale des files pour un dossier
    marge_place: float = 0.8          # part de la place libre qu'un lot peut occuper
    sas: Path | None = None           # sas des originaux vidéo (30 jours) ; défaut : <photos>/#recycle/transhumance-sas
    jours_sas: int = 30
    extra: dict = field(default_factory=dict)

    @property
    def dossier_sas(self) -> Path:
        return self.sas or (self.photos / "#recycle" / "transhumance-sas")

    @property
    def encodes(self) -> Path:
        """Les MP4 fabriqués, gardés jusqu'à la suppression de leur original."""
        return self.data / "encodes"


def _env(nom: str, defaut: str = "") -> str:
    return os.environ.get(nom, defaut).strip()


def dossier_du_module(donnees) -> Path:
    return Path(donnees) / "migrer"


def depuis_chambre_noire(cfg_cn) -> Config:
    data = dossier_du_module(cfg_cn.data)
    data.mkdir(parents=True, exist_ok=True)
    return Config(
        password=cfg_cn.password,
        immich_url=cfg_cn.immich_url,
        immich_cle=_env("CHAMBRE_NOIRE_IMMICH_CLE_MIGRER"),
        photos=Path(_env("CHAMBRE_NOIRE_PHOTOS", "/photos") or "/photos"),
        racine_immich=_env("CHAMBRE_NOIRE_IMMICH_PHOTOS").rstrip("/"),
        data=data,
        static=cfg_cn.static,
        sas=Path(_env("CHAMBRE_NOIRE_SAS")) if _env("CHAMBRE_NOIRE_SAS") else None,
        lecture_seule=cfg_cn.lecture_seule,
        lecture_seule_origine=(cfg_cn.origine_lecture_seule or "appli") if cfg_cn.lecture_seule else "",
    )
