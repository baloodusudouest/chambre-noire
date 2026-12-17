"""Configuration du module Dater › Scans (ancien Millésime 2.18.1), dans Chambre noire 1.0.0.

Tranche 2 de la fusion (17/12/2026). La stack ne donne plus de variable MILLESIME_* : le module lit les variables
de Chambre noire (une seule clé Immich, une seule lecture seule) et deux réglages propres :
- CHAMBRE_NOIRE_JETON_PC : jeton du client du PC (calcul de l'âge des visages) ; vide : le PC est refusé ;
- CHAMBRE_NOIRE_SILLAGE_URL : adresse de Sillage (dates proposées par les invités), défaut http://sillage:8093.
Les noms des non datées (libellé, tag, album) viennent de Numériser, dans la même appli : `noms_internes`
remplace la lecture de /externe/noms que faisait Millésime.

Les réglages d'usage (relecture d'Immich, noms d'albums, libellés suivis) restent dans la base du module
(`<données>/dater-scans/millesime.db`), reprise une fois de l'ancien Millésime (voir `app/scans/reprise.py`).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Anciennes variables de Millésime reprises au premier démarrage d'une base neuve (clé du réglage → variable).
# Chambre noire ne les a jamais dans sa stack : sur une base neuve, les valeurs par défaut s'appliquent ; sur une
# base reprise de Millésime, les clés existent déjà et rien n'est relu.
REPRISES = {
    "tag_prefixe": "MILLESIME_TAG_PREFIXE",
    "synchro_minutes": "MILLESIME_SYNCHRO_MINUTES",
    "album_non_datees": "MILLESIME_ALBUM_NON_DATEES",
    "modele_album": "MILLESIME_MODELE_ALBUM",
}

# Valeurs de Millésime gardées telles quelles (aucune variable MILLESIME_TAG_* ni MILLESIME_SEUIL_* dans la stack).
TAG_NON_DATEE = "Non datée"
TAG_ESTIMEE = "Date estimée"
SEUIL_DOUTE = 4.0
SEUIL_SUSPECT = 12.0


@dataclass
class Config:
    immich_url: str
    immich_cle: str
    mot_de_passe: str
    jeton_calcul: str
    tag_non_datee: str
    tag_estimee: str
    etat_dir: Path
    seuil_doute: float
    seuil_suspect: float
    lecture_seule: bool = False
    lecture_seule_origine: str = ""
    jeton_ha: str = ""                 # 1.0.0 : Home Assistant ne lit plus rien (décision du 17/12/2026) : toujours vide
    # Lien avec Numériser : « relié » dès que la fonction est posée ; l'URL et le jeton ne servent plus.
    chambre_noire_url: str = ""
    jeton_chambre_noire: str = ""
    noms_internes: Callable[[], dict | None] | None = None
    sillage_url: str = "http://sillage:8093"
    jeton_sillage: str = ""


def depuis_chambre_noire(cfg_cn, jeton_maison: str, noms: Callable[[], dict | None]) -> Config:
    """Configuration du module à partir de celle de Chambre noire (`app.config.Config`)."""
    etat = Path(cfg_cn.data) / "dater-scans"
    etat.mkdir(parents=True, exist_ok=True)
    return Config(
        immich_url=cfg_cn.immich_url,
        immich_cle=cfg_cn.immich_cle,
        mot_de_passe=cfg_cn.password,
        jeton_calcul=os.environ.get("CHAMBRE_NOIRE_JETON_PC", "").strip(),
        tag_non_datee=TAG_NON_DATEE,
        tag_estimee=TAG_ESTIMEE,
        etat_dir=etat,
        seuil_doute=SEUIL_DOUTE,
        seuil_suspect=SEUIL_SUSPECT,
        lecture_seule=cfg_cn.lecture_seule,
        lecture_seule_origine=cfg_cn.origine_lecture_seule,
        jeton_chambre_noire="interne",
        noms_internes=noms,
        sillage_url=os.environ.get("CHAMBRE_NOIRE_SILLAGE_URL", "http://sillage:8093").strip().rstrip("/"),
        jeton_sillage=jeton_maison,
    )
