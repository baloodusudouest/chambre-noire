"""Chambre noire 1.0.0, tranche 3 : ce que la fusion ajoute à Dater › Pellicule (ancienne Éphéméride).

Reprise de l'état d'Éphéméride, verrou par dossier commun avec Migrer, lecture seule de l'appli, journal commun
(affichage seulement, sans Annuler), sauvegarde commune. Données inventées ; exiftool exigé (porte 2).
"""
import dataclasses
import os
import json
import shutil
import subprocess

import pytest
from PIL import Image

from app import verrous
from tests.pellicule.outil import charger, client
from tests.pellicule.test_dates import MDP, app, corriger, etat  # noqa: F401 — fixture commune


def _ecart(app, dossier="2019/2019-07-14 Mariage", nom="a.jpg"):
    d = app.SCAN_DIR / dossier
    d.mkdir(parents=True, exist_ok=True)
    photo = d / nom
    Image.new("RGB", (30, 30), "blue").save(photo)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-DateTimeOriginal=2010:01:01 10:00:00", str(photo)],
                   check=True)
    return photo


def _ancien_dossier(tmp_path):
    """Un dossier d'état d'Éphéméride « d'avant » (inventé) : 2 photos analysées, 1 corrigée, 1 dossier validé."""
    d = tmp_path / "ancienne-ephemeride"
    (d / "thumbs").mkdir(parents=True)
    (d / "originaux-avant-date" / "2019").mkdir(parents=True)
    items = [{"id": "i1", "name": "a.jpg", "folder": "2019", "path": "/photos/Pellicule/2019/a.jpg", "status": "écart",
              "kind": "photo", "result": None},
             {"id": "i2", "name": "b.jpg", "folder": "2019", "path": "/photos/Pellicule/2019/b.jpg", "status": "sans date",
              "kind": "photo", "result": None}]
    (d / "results.json").write_text(json.dumps({"items": items, "stats": {}, "folders": {}}), encoding="utf-8")
    (d / "corrigees.json").write_text(json.dumps({"/photos/Pellicule/2018/c.jpg": {
        "id": "c", "path": "/photos/Pellicule/2018/c.jpg", "folder": "2018", "name": "c.jpg", "kind": "photo",
        "avant": "2022-12-24 14:42:39", "apres": "2018-12-24 10:00:00", "quand": "2026-11-20T10:00:00"}}), encoding="utf-8")
    (d / "validees.json").write_text(json.dumps({"/photos/Pellicule/2017/d.jpg": "sig"}), encoding="utf-8")
    (d / "reglages.json").write_text(json.dumps({"sous_dossier": "Pellicule", "tolerance_jours": 3}), encoding="utf-8")
    (d / "corrections.csv").write_text("horodatage;fichier;ancienne_date;source;nouvelle_date;statut;detail\n"
                                       "2026-11-20T10:00:00;/photos/Pellicule/2018/c.jpg;2022;nom;24/12/2018 10:00:00;ok;\n",
                                       encoding="utf-8")
    (d / "originaux-avant-date" / "2019" / "c.jpg").write_bytes(b"copie")
    (d / "thumbs" / "i1.jpg").write_bytes(b"x")
    (d / "session_generation").write_text("4")
    return d


def test_reprise_de_l_etat_d_ephemeride(app, tmp_path):
    """Premier démarrage : copie de tout l'état, comptes égaux, ligne au journal commun ; état relu (À traiter,
    réglages) ; l'ancien dossier n'est pas modifié ; au démarrage suivant, rien n'est recopié."""
    ancien = _ancien_dossier(tmp_path)
    avant = {p.relative_to(ancien): p.read_bytes() for p in ancien.rglob("*") if p.is_file()}
    shutil.rmtree(app.DATA_DIR)                      # le module n'a encore aucun état
    app.STATE["items"] = []
    app.ETAT["import_ephemeride"] = ancien
    c = client(app)
    assert c.post("/api/connexion", json={"mot_de_passe": MDP}).status_code == 200
    ligne = next(j for j in c.get("/api/journal").json()["journal"] if j["action"] == "reprise_ephemeride")
    assert ligne["module"] == "dater_pellicule"
    assert {k: ligne["details"][k] for k in ("photos", "corrigees", "validees", "journal", "originaux_avant_date")} == \
        {"photos": 2, "corrigees": 1, "validees": 1, "journal": 2, "originaux_avant_date": 1}
    assert etat(c)["a_traiter"] == 2 and etat(c)["tolerance"] == 3
    assert not (app.DATA_DIR / "session_generation").exists()
    assert {p.relative_to(ancien): p.read_bytes() for p in ancien.rglob("*") if p.is_file()} == avant
    c2 = client(app)
    c2.post("/api/connexion", json={"mot_de_passe": MDP})
    assert [j["action"] for j in c2.get("/api/journal").json()["journal"]].count("reprise_ephemeride") == 1


def test_reprise_refusee_si_un_fichier_est_illisible(tmp_path, monkeypatch):
    from app.pellicule import reprise
    ancien = _ancien_dossier(tmp_path)

    def illisible(*a, **k):
        raise PermissionError(13, "Permission denied", str(ancien / "results.json"))
    monkeypatch.setattr(reprise.shutil, "copytree", illisible)
    cible = tmp_path / "donnees" / "dater-pellicule"
    with pytest.raises(RuntimeError, match="chmod -R a\\+rX"):
        reprise.reprendre(cible, ancien)
    assert not cible.exists()


def test_reprise_laisse_l_ancienne_cle_de_session(tmp_path, monkeypatch):
    """1.0.0-dev.5 (essai à blanc du 18/12/2026) : « cle-session », clé de session d'une ancienne Éphéméride, est à
    root et illisible depuis le conteneur sur le NAS. Elle n'est jamais copiée (ni même ouverte) : la reprise passe."""
    from app.pellicule import reprise
    ancien = _ancien_dossier(tmp_path)
    (ancien / "cle-session").write_text("secret-ancien")
    vrai = reprise.shutil.copy2

    def copie(src, dst, *a, **k):
        if os.fspath(src).endswith("cle-session"):
            raise PermissionError(13, "Permission denied", os.fspath(src))
        return vrai(src, dst, *a, **k)
    monkeypatch.setattr(reprise.shutil, "copy2", copie)
    cible = tmp_path / "donnees" / "dater-pellicule"
    assert reprise.reprendre(cible, ancien)
    assert not (cible / "cle-session").exists()


def test_verrou_par_dossier_avec_migrer(app):
    """Un dossier pris par Migrer refuse les corrections (409, rien d'écrit) ; une fois rendu, la correction passe et
    Dater › Pellicule rend ses verrous à la fin de sa tâche."""
    photo = _ecart(app)
    app.scan_worker()
    it = next(i for i in app.STATE["items"] if i["name"] == "a.jpg")
    c = app.app.test_client()
    verrous.prendre([app.SCAN_DIR / "2019"], "migrer")               # le parent du dossier de la photo
    try:
        empreinte = photo.read_bytes()
        r = corriger(c, (it["id"], it["proposed"]))
        assert r.status_code == 409 and "Migrer" in r.json()["detail"]
        assert photo.read_bytes() == empreinte
    finally:
        verrous.liberer_tout("migrer")
    assert corriger(c, (it["id"], it["proposed"])).json() == {"ok": True, "n": 1}
    app.APPLY_THREAD.join(timeout=60)
    assert it["result"]["ok"]
    assert verrous.pris() == {}


def test_verrous_croises():
    verrous.prendre(["/photos/Pellicule/2019"], "dater_pellicule")
    try:
        with pytest.raises(verrous.Occupe):
            verrous.prendre(["/photos/Pellicule"], "migrer")            # parent
        with pytest.raises(verrous.Occupe):
            verrous.prendre(["/photos/Pellicule/2019/Mariage"], "migrer")  # sous-dossier
        verrous.prendre(["/photos/Pellicule/2018"], "migrer")           # voisin : libre
        verrous.prendre(["/photos/Pellicule/2019/Mariage"], "dater_pellicule")   # le même module ne se bloque pas
    finally:
        verrous.liberer_tout("migrer")
        verrous.liberer_tout("dater_pellicule")


def test_lecture_seule_de_chambre_noire(tmp_path, monkeypatch, app):
    """Une seule lecture seule : CHAMBRE_NOIRE_LECTURE_SEULE (ou MAISON_LECTURE_SEULE) coupe aussi Dater › Pellicule."""
    photo = _ecart(app)
    monkeypatch.setenv("CHAMBRE_NOIRE_LECTURE_SEULE", "oui")
    module = charger()
    module.scan_worker()
    it = next(i for i in module.STATE["items"] if i["name"] == "a.jpg")
    c = client(module)
    assert c.post("/api/connexion", json={"mot_de_passe": MDP}).status_code == 200
    assert c.get("/api/session").json()["lecture_seule"] is True
    e = etat(c)
    assert e["lecture_seule"] is True and e["lecture_seule_origine"] == "appli"
    empreinte = photo.read_bytes()
    r = corriger(c, (it["id"], it["proposed"]))
    assert r.status_code == 409 and "lecture seule" in r.json()["detail"]
    assert photo.read_bytes() == empreinte and verrous.pris() == {}


def test_journal_commun_sans_annuler_ni_chemin(app):
    _ecart(app)
    app.scan_worker()
    it = next(i for i in app.STATE["items"] if i["name"] == "a.jpg")
    c = app.app.test_client()
    corriger(c, (it["id"], it["proposed"]))
    app.APPLY_THREAD.join(timeout=60)
    lignes = c.get("/api/dater-pellicule/journal").json()
    assert lignes[0]["nom"] == "a.jpg" and lignes[0]["statut"] == "ok" and "fichier" not in lignes[0]
    assert str(app.SCAN_DIR) not in json.dumps(lignes)                 # jamais le chemin complet
    assert c.post(f"/api/dater-pellicule/journal/{lignes[0]['id']}/annuler").status_code in (404, 405)


def test_sauvegarde_et_restauration_des_reglages_du_module(app, monkeypatch):
    monkeypatch.setenv("MAISON_JETON", "jeton-commun-essai")
    c = app.app.test_client()
    r = c.get("/externe/sauvegarde", headers={"Authorization": "Bearer jeton-commun-essai"}).json()["reglages"]
    assert r["pellicule_sous_dossier"] == "Pellicule" and r["pellicule_tolerance_jours"] == 1
    sauve = {**r, "pellicule_tolerance_jours": 5}
    app.ETAT["lire_anneau"] = lambda adresse, jeton: (
        {"le": "2026-12-16", "version": "1.0.0-dev.2", "reglages": sauve} if "?le=" in adresse else {"dates": ["2026-12-16"]})
    diff = c.get("/api/restaurer?le=2026-12-16").json()["differences"]
    assert [d["cle"] for d in diff] == ["pellicule_tolerance_jours"]
    assert c.post("/api/restaurer", json={"le": "2026-12-16"}).json()["appliques"] == ["pellicule_tolerance_jours"]
    assert etat(c)["tolerance"] == 5
    sauve["pellicule_sous_dossier"] = "../dehors"                       # refusé : rien n'est changé
    assert c.post("/api/restaurer", json={"le": "2026-12-16"}).status_code == 400
    assert c.get("/api/dater-pellicule/reglages").json()["reglages"]["sous_dossier"] == "Pellicule"


def test_cle_unique_et_fiche_dossier(app):
    from app.immich import PERMISSIONS_UTILES
    assert "asset.statistics" in PERMISSIONS_UTILES
    app.SCAN_DIR.mkdir(parents=True, exist_ok=True)
    c = app.app.test_client()
    f = c.post("/api/maison/services/dossier-photos/verifier").json()
    assert f["etat"] == "repond" and "inscriptible" in f["detail"]
    assert str(app.SCAN_DIR) not in json.dumps(f)
