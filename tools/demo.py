"""Serveur de démonstration pour les tests d'écran : vraie appli, faux Immich (aucun réseau).

python -m tools.demo  →  http://127.0.0.1:8100 , mot de passe « demonstration-12 »
DEMO_PERMISSIONS=manque : la clé n'a pas queue.update (voyant orange dans Connexion).
0.7.0 : faux Anneau pour « Restaurer les réglages » (deux sauvegardes inventées).
1.0.0-dev.2 (tranche 2) : Dater › Scans contre le faux Immich de Millésime (serveur local, personnes inventées),
relu puis calculé au démarrage (faux PC : âge vrai + biais + bruit). Le fichier « pret » de DEMO_PRET dit quand.
1.0.0-dev.3 (tranche 3) : Dater › Pellicule sur une petite Pellicule inventée (dossier temporaire, dates posées par
exiftool), analysée au démarrage.
1.0.0-dev.4 (tranche 4) : Migrer sur le même dossier de photos, contre le faux Immich de Transhumance (dossiers et
personnes inventés) : un dossier déjà passé (prêt à supprimer), un à cocher, un jamais migré (Scans).
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn

# Dater › Pellicule lit le dossier des photos à l'import : posé avant d'importer l'appli
PHOTOS = Path(tempfile.mkdtemp()) / "photos"
os.environ["CHAMBRE_NOIRE_PHOTOS"] = str(PHOTOS)

from app import config as config_mod
from app import main
from tests.faux_immich import FauxImmich, TOUTES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests" / "scans"))
import faux_immich_app as faux_scans  # noqa: E402

from app.scans import routes as scans  # noqa: E402
from app.scans.immich import Immich as ImmichScans  # noqa: E402

perms = [p for p in TOUTES if p != "queue.update"] if os.environ.get("DEMO_PERMISSIONS") == "manque" else None
main.ETAT["cfg"] = config_mod.Config(password="demonstration-12", data=Path(tempfile.mkdtemp()),
                                     static=Path(main.__file__).parent / "static",
                                     immich_url="http://immich", immich_cle="cle-de-test", ml_url="http://ml",
                                     attente_connexion=False, libelle="Numérisation Démo")
main.ETAT["transport"] = httpx.MockTransport(FauxImmich(permissions=perms))

os.environ.setdefault("MAISON_JETON", "jeton-de-demonstration")
os.environ.setdefault("CHAMBRE_NOIRE_JETON_PC", "jeton-pc-de-demonstration")
os.environ.setdefault("MILLESIME_MODELE_ALBUM", "{annee} Numérisation")      # repris une fois (base neuve du module)
SAUVEGARDES = {"2026-11-15": {"libelle": "Numérisation Sauvée", "album_non_datees": "Sans date"},
               "2026-11-14": {"libelle": "Numérisation Démo", "album_non_datees": ""}}


def faux_anneau(adresse: str, jeton: str) -> dict:
    if "?le=" not in adresse:
        return {"dates": sorted(SAUVEGARDES, reverse=True)}
    le = adresse.split("?le=")[1]
    return {"le": le, "version": "0.7.0", "reglages": SAUVEGARDES[le]}


main.ETAT["lire_anneau"] = faux_anneau

# Dater › Scans : faux Immich de Millésime (serveur HTTP local), pas de relecture de fond, pas de reprise
_, URL_SCANS, E = faux_scans.demarrer()
main.ETAT["scans_immich"] = ImmichScans(URL_SCANS, faux_scans.CLE)
main.ETAT["synchro_auto"] = False
main.ETAT.update(boucle_auto=False, encodeur_nas=False, import_transhumance=Path(tempfile.mkdtemp()) / "pas-de-transhumance")
main.ETAT["import_millesime"] = Path(tempfile.mkdtemp()) / "pas-de-millesime"


def preparer_migrer() -> None:
    """Migrer : faux Immich de Transhumance sur le dossier des photos ; un dossier passé, un à faire, Scans exclu."""
    import dataclasses
    from app.migrer.base import Base as BaseMigrer
    from app.migrer.config import depuis_chambre_noire
    from app.migrer.passage import Transhumance
    from tests.migrer.faux_immich import RACINE, FauxImmich as FauxImmichMigrer
    im = FauxImmichMigrer(PHOTOS)
    for rel in ("Albums/Voyages inventés/Lac 2019/DSC_1.jpg", "Albums/Voyages inventés/Lac 2019/DSC_2.jpg",
                "Pense bête inventé/Travaux/note.jpg", "Scans/Boîte inventée/scan1.jpg"):
        f = PHOTOS / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(("photo " + rel).encode() * 50)
        ident = im.externe(rel)
        if rel.endswith("DSC_1.jpg"):
            im.visage(ident, "pers-inventee", 100)
    cfg = dataclasses.replace(depuis_chambre_noire(main.ETAT["cfg"]), immich_cle="cle-essai", racine_immich=RACINE,
                              attente_connexion=False, attente_files=0)
    t = Transhumance(cfg, BaseMigrer(cfg.data / "transhumance.db"), im.transport())
    t.changer_reglages({"exclus": ["Scans"]})
    t.inventaire()
    t.regler_dossier("Pense bête inventé", coche=True)
    t.migrer(["Pense bête inventé/Travaux"])
    t.regler_dossier("Albums/Voyages inventés/Lac 2019", album="Lac 2019 (inventé)")
    main.ETAT.update(migrer_t=t, migrer_cfg=cfg)


preparer_migrer()


def preparer_pellicule() -> None:
    """Une petite Pellicule inventée : une photo en écart de date, une sans date, une à trancher, une juste."""
    import shutil
    import subprocess
    from PIL import Image
    from app.pellicule import analyse, reglages
    if not shutil.which("exiftool"):
        return
    photos = [("2019/2019-07-14 Mariage inventé", "a.jpg", "2010:01:01 10:00:00"),
              ("2019/2019-07-14 Mariage inventé", "b.jpg", "2019:07:14 15:00:00"),
              ("2019/2019-07-14 Mariage inventé", "c.jpg", None),
              ("2008/2008 - Vacances inventées", "2008-08-10-014136052.jpg", "2022:12:24 14:42:39"),
              ("2011/2011-05 Printemps inventé", "IMG_20110502_101010.jpg", None)]
    for dossier, nom, date in photos:
        d = PHOTOS / "Pellicule" / dossier
        d.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 40), "steelblue").save(d / nom)
        if date:
            subprocess.run(["exiftool", "-q", "-overwrite_original", f"-DateTimeOriginal={date}", str(d / nom)], check=True)
    for _ in range(300):
        if reglages.USAGE is not None:
            break
        time.sleep(0.1)
    analyse.scan_worker("tout")


def preparer_scans() -> None:
    """Relecture et calcul des scans de démonstration, dès que le module est prêt."""
    for _ in range(300):
        if scans.pret():
            break
        time.sleep(0.1)
    m = scans.m()
    # Le faux Immich range ses scans sous le libellé « Numérisation » : suivi comme un ancien libellé
    m.ajouter_libelle("Numérisation", "Non datées Numérisation")
    m.ajouter_sources("dossier", ["/bibliotheque/Avant/Numérisations 2010"])
    E["assets"]["nd-sans"]["originalPath"] = "/photos/Noël 1992 chez mamie/nd-sans.jpg"
    E["albums"]["al-ete"] = {"id": "al-ete", "albumName": "Vacances juillet 1987", "assets": {"nd2"}}
    E["assets"]["nd2"]["faces"] = []
    m.synchroniser()
    rnd = random.Random(1)
    while True:
        taches = m.taches(20)
        if not taches:
            break
        m.recevoir_resultats([{"face_id": x["face_id"], "age_visage": E["verite"][x["face_id"]] + 2.5 + rnd.gauss(0, 1),
                               "age_corps": E["verite"][x["face_id"]] + 2.5 + rnd.gauss(0, 1)} for x in taches])
    if os.environ.get("DEMO_PRET"):
        Path(os.environ["DEMO_PRET"]).write_text("ok")


if __name__ == "__main__":
    def preparer() -> None:
        preparer_pellicule()
        preparer_scans()
    threading.Thread(target=preparer, daemon=True).start()
    uvicorn.run(main.app, host="127.0.0.1", port=int(os.environ.get("DEMO_PORT", "8100")), log_level="warning")
