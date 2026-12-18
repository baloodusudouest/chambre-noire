"""Chambre noire 1.0.0, tranche 2 : ce que la fusion ajoute à Dater › Scans (ancien Millésime).

Lien interne avec Numériser (noms des non datées sans /externe/noms), reprise de la base de Millésime, portes à jeton
gardées (PC, carnet), fiches Connexion, tuiles À traiter, sauvegarde commune. Données inventées (faux Immich).
"""
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
import faux_immich_app as faux  # noqa: E402
from test_scans_app import JC, JK, MDP, appli, calculer, connecter  # noqa: E402

from app.scans import routes as scans_r  # noqa: E402
from app.scans.reprise import comptes  # noqa: E402


@pytest.fixture
def immich():
    serveur, url, E = faux.demarrer()
    yield url, E
    serveur.shutdown()


def test_noms_lus_dans_numeriser_sans_reseau(tmp_path, monkeypatch, immich):
    """Le libellé réglé dans Numériser donne le tag et l'album des non datées au module, sans appel réseau."""
    url, E = immich
    monkeypatch.delenv("MILLESIME_TAG_PREFIXE", raising=False)
    main = appli(tmp_path, monkeypatch, url, libelle="Numérisation")
    monkeypatch.delenv("MILLESIME_TAG_PREFIXE", raising=False)
    with TestClient(main.app) as c:
        connecter(c)
        b = c.post("/api/dater-scans/synchroniser").json()
        assert b["scans"] == 32 + 8
        src = c.get("/api/dater-scans/sources").json()
        assert src["tag"]["nom"] == "Numérisation/Non datée" and src["tag"]["depuis_chambre_noire"]
        assert src["albums"]["non_datees"] == "Non datées Numérisation" and src["albums"]["depuis_chambre_noire"]
        cn = c.get("/api/dater-scans/accueil").json()["chambre_noire"]
        assert cn["relie"] and cn["erreur"] is None and cn["noms"]["libelle"] == "Numérisation"
        # le libellé change dans Numériser (Réglages › Noms dans Immich) : le module le suit à la relecture suivante
        assert c.put("/api/reglages", json={"libelle": "Autre lot"}).status_code == 200
        c.post("/api/dater-scans/synchroniser")
        assert c.get("/api/dater-scans/accueil").json()["chambre_noire"]["noms"]["libelle"] == "Autre lot"
    assert not any("/externe/noms" in chemin for _, chemin, _ in E["requetes"])


def test_libelle_vide_dans_numeriser_dit_et_retombe_sur_les_reglages(tmp_path, monkeypatch, immich):
    url, _ = immich
    main = appli(tmp_path, monkeypatch, url, libelle="")
    with TestClient(main.app) as c:
        connecter(c)
        assert c.post("/api/dater-scans/synchroniser").status_code == 200     # MILLESIME_TAG_PREFIXE repris
        cn = c.get("/api/dater-scans/accueil").json()["chambre_noire"]
        assert "pas encore réglé" in cn["erreur"]["detail"]


def test_reprise_de_la_base_de_millesime(tmp_path, monkeypatch, immich):
    """Premier démarrage : copie cohérente de l'ancienne base, comptes égaux, ligne au journal commun ; au démarrage
    suivant, la base du module n'est jamais écrasée ; l'ancien dossier n'est pas modifié."""
    url, E = immich
    ancien = tmp_path / "ancien"
    main = appli(ancien, monkeypatch, url)
    with TestClient(main.app) as c:
        connecter(c)
        c.post("/api/dater-scans/synchroniser")
        calculer(c, E)
        a_dater = c.get("/api/dater-scans/scans?statut=a_dater").json()
        s = c.get(f"/api/dater-scans/scans/{a_dater[0]['asset_id']}").json()
        assert c.post(f"/api/dater-scans/scans/{s['asset_id']}/valider",
                      json={"annee": s["annee_proposee"], "marge": s["marge"]}).status_code == 200
        avant_ecran = c.get("/api/dater-scans/accueil").json()["compteurs"]
    # 1.0.1 : la première appli peut encore écrire une date de relecture dans sa base juste après sa fermeture (fil de
    # fond) ; vu une fois dans la CI. La reprise lit donc une copie figée de l'ancien dossier, dont on vérifie qu'elle
    # n'est jamais modifiée (c'est la propriété testée : la reprise n'écrit pas dans l'ancien dossier).
    import shutil
    import time
    time.sleep(0.5)
    source = tmp_path / "ancien-fige"
    shutil.copytree(ancien / "dater-scans", source)
    empreinte = (source / "millesime.db").read_bytes()
    attendu = comptes(source / "millesime.db")

    neuf = tmp_path / "neuf"
    main = appli(neuf, monkeypatch, url)
    main.ETAT["import_millesime"] = source
    with TestClient(main.app) as c:
        connecter(c)
        assert comptes(neuf / "dater-scans" / "millesime.db") == attendu
        assert c.get("/api/dater-scans/accueil").json()["compteurs"] == avant_ecran    # mêmes nombres qu'avant
        ligne = next(j for j in c.get("/api/journal").json()["journal"] if j["action"] == "reprise_millesime")
        assert ligne["module"] == "dater_scans" and ligne["details"]["scans"] == attendu["scans"]
        j = c.get("/api/dater-scans/journal").json()
        assert j and j[0]["action"] == "valider"                                          # journal de Millésime repris
        assert c.post(f"/api/dater-scans/journal/{j[0]['id']}/annuler").status_code == 200  # Annuler d'une écriture reprise
    assert (source / "millesime.db").read_bytes() == empreinte                            # ancien dossier intact

    # deuxième démarrage : rien n'est recopié par-dessus la base du module
    main = appli(neuf, monkeypatch, url)
    main.ETAT["import_millesime"] = source
    with TestClient(main.app) as c:
        connecter(c)
        actions = [j["action"] for j in c.get("/api/journal").json()["journal"]]
        assert actions.count("reprise_millesime") == 1
        assert c.get("/api/dater-scans/journal").json()[0]["annule_le"]                   # l'annulation est restée


def test_reprise_refusee_si_les_comptes_different(tmp_path, monkeypatch):
    from app.scans import reprise
    source = tmp_path / "src"
    source.mkdir()
    db = sqlite3.connect(source / "millesime.db")
    db.executescript("CREATE TABLE scans(asset_id, type, statut); CREATE TABLE visages(face_id);"
                     "CREATE TABLE journal(id); INSERT INTO scans VALUES('a','non_datee','a_dater');")
    db.commit()
    db.close()
    vrais = reprise.comptes
    appels = []

    def faux_comptes(chemin, immuable=False):
        appels.append(chemin)
        r = vrais(chemin, immuable)
        return r if len(appels) == 1 else {**r, "scans": 99}
    monkeypatch.setattr(reprise, "comptes", faux_comptes)
    cible = tmp_path / "cible"
    cible.mkdir()
    with pytest.raises(RuntimeError, match="comptes différents"):
        reprise.reprendre(cible, source)
    assert not (cible / "millesime.db").exists() and not list(cible.iterdir())     # ni base, ni copie provisoire


def test_portes_a_jeton_du_pc_et_de_carnet(tmp_path, monkeypatch, immich):
    url, _ = immich
    main = appli(tmp_path, monkeypatch, url)
    monkeypatch.setenv("MAISON_JETON", JK)
    with TestClient(main.app) as c:
        assert c.get("/api/dater-scans/accueil").status_code == 401                       # session exigée
        assert c.get("/api/calcul/taches").status_code == 401
        assert c.get("/api/calcul/taches", headers={"Authorization": f"Bearer {JK}"}).status_code == 401
        assert c.get("/api/calcul/taches", headers={"Authorization": f"Bearer {JC}"}).status_code == 200
        assert c.get("/api/etat", headers={"Authorization": f"Bearer {JK}"}).status_code == 200
        assert c.get("/api/etat", headers={"Authorization": f"Bearer {JC}"}).status_code == 401
        assert c.get("/ha/etat", headers={"Authorization": f"Bearer {JK}"}).status_code == 404   # HA abandonné
    # jeton du PC vide dans la stack : porte fermée, même avec « Bearer » vide
    monkeypatch.setenv("CHAMBRE_NOIRE_JETON_PC", "")
    main = appli(tmp_path / "b", monkeypatch, url)
    monkeypatch.setenv("CHAMBRE_NOIRE_JETON_PC", "")
    with TestClient(main.app) as c:
        scans_r.m().cfg.jeton_calcul = ""
        assert c.get("/api/calcul/taches", headers={"Authorization": "Bearer "}).status_code == 401


def test_connexion_a_traiter_et_sante(tmp_path, monkeypatch, immich):
    url, E = immich
    monkeypatch.setenv("ANNEAU_CLE", "cle-anneau")
    main = appli(tmp_path, monkeypatch, url)
    with TestClient(main.app) as c:
        connecter(c)
        c.post("/api/dater-scans/synchroniser")
        calculer(c, E)
        fiches = {s["id"]: s for s in c.get("/api/maison/services").json()["services"]}
        assert list(fiches)[:6] == ["immich", "immich-ml", "pc-calcul", "carnet", "sillage", "dossier-photos"]
        assert fiches["immich"]["gestes"] and fiches["immich"]["gestes"][0]["id"] == "synchroniser"
        assert fiches["pc-calcul"]["etat"] != "pas_relie"
        guide = c.post("/api/maison/services/pc-calcul/verifier").json()["guide"]
        assert any("8100" in x["commande"] for x in guide["une_fois"])
        assert JC not in str(guide)                                                         # jamais le jeton
        tuiles = {t["id"]: t["nombre"] for t in
                  c.get("/api/maison/a-traiter", headers={"Authorization": "Bearer cle-anneau"}).json()["tuiles"]}
        cpt = c.get("/api/dater-scans/accueil").json()["compteurs"]
        assert tuiles["scans-dater"] == cpt["a_dater"] and tuiles["scans-trancher"] == cpt["a_trancher"]
        sante = c.get("/health").json()
        assert sante["scans_a_traiter"] == cpt["a_dater"] + cpt["a_trancher"] + cpt["a_nommer"] + cpt["suspects"]
        assert sante["copie_base"]["bases"] == ["chambre-noire.db", "millesime.db", "transhumance.db"]
        texte = str(sante)
        for nom in ("Personne E", "Alex", "Numérisation"):                                  # aucun nom dans la sonde
            assert nom not in texte


def test_sauvegarde_et_restauration_des_reglages_du_module(tmp_path, monkeypatch, immich):
    url, _ = immich
    monkeypatch.setenv("MAISON_JETON", JK)
    main = appli(tmp_path, monkeypatch, url, libelle="Numérisation")
    with TestClient(main.app) as c:
        connecter(c)
        r = c.get("/externe/sauvegarde", headers={"Authorization": f"Bearer {JK}"}).json()["reglages"]
        assert r["scans_synchro_minutes"] == 60 and r["scans_modele_album"] == "{annee} Numérisation"
        sauve = {**r, "scans_synchro_minutes": 120, "scans_modele_album": "Scans de {annee}"}
        main.ETAT["lire_anneau"] = lambda adresse, jeton: (
            {"le": "2026-12-16T03:00:00+01:00", "version": "1.0.0-dev.1", "reglages": sauve} if "?le=" in adresse
            else {"dates": ["2026-12-16"]})
        diff = c.get("/api/restaurer?le=2026-12-16").json()["differences"]
        assert {d["cle"] for d in diff} == {"scans_synchro_minutes", "scans_modele_album"}
        r = c.post("/api/restaurer", json={"le": "2026-12-16"}).json()
        assert r["appliques"] == ["scans_modele_album", "scans_synchro_minutes"]
        lus = c.get("/api/dater-scans/reglages").json()["reglages"]
        assert lus["synchro_minutes"] == 120 and lus["modele_album"] == "Scans de {annee}"
        # une valeur refusée par le module : rien n'est changé (400)
        sauve["scans_synchro_minutes"] = 1
        assert c.post("/api/restaurer", json={"le": "2026-12-16"}).status_code == 400
        assert c.get("/api/dater-scans/reglages").json()["reglages"]["synchro_minutes"] == 120


def test_permissions_de_la_cle_unique():
    from app.immich import PERMISSIONS_UTILES
    for p in ("folder.read", "face.update", "person.merge", "asset.view", "albumAsset.delete"):
        assert p in PERMISSIONS_UTILES
