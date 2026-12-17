"""Chambre noire 1.0.0 (tranche 4) : ce que la fusion ajoute au module Migrer (ancienne Transhumance 0.10.3).

Reprise de l'ancienne base au premier démarrage, module coupé par le réglage, verrou par dossier commun avec
Dater › Pellicule, porte du PC `/calcul/…` (jeton `CHAMBRE_NOIRE_JETON_PC`, jamais la session), réglage validé,
tuiles et santé. Faux Immich et dossier de photos inventés, comme les tests repris de Transhumance.
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from app import verrous
from app.migrer import reprise
from app.migrer.base import Base

from .outil import MDP_CN, client_migrer
from .test_passage import MAISON, monde  # noqa: F401 — fixture partagée

JETON = "jeton-pc-essai"


@pytest.fixture(autouse=True)
def sans_variables(monkeypatch):
    for nom in (*MAISON, "CHAMBRE_NOIRE_JETON_PC", "MAISON_JETON"):
        monkeypatch.delenv(nom, raising=False)
    yield
    verrous.liberer_tout("migrer")
    verrous.liberer_tout("dater_pellicule")


def connecter(c):
    assert c.post("/api/connexion", json={"mot_de_passe": MDP_CN}).status_code == 200


# ---------------------------------------------------------------- reprise de Transhumance
def _ancienne_transhumance(dossier):
    dossier.mkdir(parents=True)
    b = Base(dossier / "transhumance.db")
    b.executer("INSERT INTO photos(ancien_id, rel, dossier, type, etat) VALUES ('a', 'P/x.jpg', 'P', 'IMAGE', 'supprimee')")
    b.executer("INSERT INTO photos(ancien_id, rel, dossier, type, etat) VALUES ('b', 'P/y.jpg', 'P', 'IMAGE', 'prete')")
    b._c.execute("PRAGMA wal_checkpoint(TRUNCATE)")               # Transhumance arrêtée proprement (17/12/2026)
    b._c.close()
    (dossier / "reglages.json").write_text('{"exclus": ["Scans"]}', encoding="utf-8")
    (dossier / "encodes").mkdir()
    (dossier / "encodes" / "1.mp4").write_bytes(b"mp4")
    (dossier / "session_generation").write_text("3")              # propre à l'ancienne session : pas repris
    return dossier


def test_reprise_une_fois_sans_toucher_l_ancien_dossier(tmp_path):
    ancien = _ancienne_transhumance(tmp_path / "import")
    avant = sorted(p.relative_to(ancien).as_posix() for p in ancien.rglob("*"))
    cible = tmp_path / "data" / "migrer"
    r = reprise.reprendre(cible, ancien)
    assert r and r["source"] == str(ancien)
    assert (cible / "transhumance.db").is_file() and (cible / "encodes" / "1.mp4").read_bytes() == b"mp4"
    assert (cible / "reglages.json").is_file() and not (cible / "session_generation").exists()
    c = sqlite3.connect(cible / "transhumance.db")
    assert c.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 2
    c.close()
    assert sorted(p.relative_to(ancien).as_posix() for p in ancien.rglob("*")) == avant      # rien de changé là-bas
    assert reprise.reprendre(cible, ancien) is None                                         # une seule fois


def test_reprise_avec_un_journal_wal_reste_a_cote(tmp_path):
    """1.0.0-dev.5 : une écriture restée dans le -wal (arrêt sans dernier point de contrôle) est reprise : la base et
    son -wal sont relus dans un tampon inscriptible, la copie garde une base sans -wal, l'ancien dossier ne change pas."""
    ancien = _ancienne_transhumance(tmp_path / "import")
    b = Base(ancien / "transhumance.db")
    b._c.execute("PRAGMA wal_autocheckpoint=0")
    b.executer("INSERT INTO photos(ancien_id, rel, dossier, type, etat) VALUES ('c', 'P/z.jpg', 'P', 'IMAGE', 'vue')")
    try:
        assert (ancien / "transhumance.db-wal").stat().st_size > 0
        avant = {p.name: p.read_bytes() for p in ancien.iterdir() if p.is_file()}
        r = reprise.reprendre(tmp_path / "migrer", ancien)
        assert r["photos"] == 3 and r["journal_wal"] is True
        assert {p.name: p.read_bytes() for p in ancien.iterdir() if p.is_file()} == avant
    finally:
        b._c.close()
    assert not (tmp_path / "migrer" / "transhumance.db-wal").exists()
    assert not (tmp_path / "migrer.tampon").exists() and not (tmp_path / "migrer.reprise").exists()
    c = sqlite3.connect(tmp_path / "migrer" / "transhumance.db")
    assert c.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 3
    c.close()


def test_reprise_d_une_base_tenue_entierement_dans_le_journal(tmp_path):
    """Essai à blanc du 18/12/2026 : « no such table: photos » — la base principale ne contenait pas encore les
    tables, tout était dans le -wal. Lue en lecture seule figée, elle paraissait vide ; relue dans le tampon, non."""
    ancien = tmp_path / "import"
    ancien.mkdir()
    c = sqlite3.connect(ancien / "transhumance.db")
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA wal_autocheckpoint=0")
    c.execute("CREATE TABLE photos (ancien_id TEXT PRIMARY KEY, rel TEXT, dossier TEXT, type TEXT, etat TEXT)")
    c.execute("INSERT INTO photos VALUES ('a', 'P/x.jpg', 'P', 'IMAGE', 'supprimee')")
    c.commit()
    try:
        r = reprise.reprendre(tmp_path / "migrer", ancien)
        assert r["photos"] == 1 and r["par_etat"] == {"supprimee": 1} and r["journal_wal"] is True
    finally:
        c.close()


def test_reprise_refusee_si_un_fichier_est_illisible(tmp_path, monkeypatch):
    ancien = _ancienne_transhumance(tmp_path / "import")
    vrai = reprise.shutil.copy2

    def copie(src, dst, *a, **k):
        if os.fspath(src).endswith("reglages.json"):
            raise PermissionError(13, "Permission denied", str(src))
        return vrai(src, dst, *a, **k)
    monkeypatch.setattr(reprise.shutil, "copy2", copie)
    with pytest.raises(RuntimeError, match="fichier illisible"):
        reprise.reprendre(tmp_path / "migrer", ancien)
    assert not (tmp_path / "migrer.reprise").exists() and not (tmp_path / "migrer.tampon").exists()


def test_reprise_sans_ancienne_base_ne_fait_rien(tmp_path):
    assert reprise.reprendre(tmp_path / "migrer", tmp_path / "rien") is None
    assert not (tmp_path / "migrer").exists()


def test_reprise_refusee_si_les_comptes_different(tmp_path, monkeypatch):
    ancien = _ancienne_transhumance(tmp_path / "import")
    vrais = reprise.comptes
    appels = []

    def comptes(base, immuable=False):                   # la copie compte une photo de moins que la source
        appels.append(base)
        r = vrais(base, immuable)
        return r if len(appels) == 1 else {**r, "photos": r["photos"] - 1}
    monkeypatch.setattr(reprise, "comptes", comptes)
    with pytest.raises(RuntimeError, match="comptes différents"):
        reprise.reprendre(tmp_path / "migrer", ancien)
    assert not (tmp_path / "migrer").exists() and not (tmp_path / "migrer.reprise").exists()


def test_reprise_au_demarrage_de_chambre_noire(tmp_path, monde):  # noqa: F811
    """Chambre noire reprend l'ancienne base au premier démarrage et le note au journal, une seule fois."""
    ancien = _ancienne_transhumance(tmp_path / "import")
    with client_migrer(monde, tmp_path / "cn", reprise_de=ancien) as c:
        assert (tmp_path / "cn" / "migrer" / "transhumance.db").is_file()
        assert [l for l in c.main.ETAT["attente"].journal(50) if l["action"] == "reprise_transhumance"]
        n = c.main.migrer.t().base.un("SELECT COUNT(*) AS n FROM photos")["n"]
        assert n == 2
    with client_migrer(monde, tmp_path / "cn", reprise_de=ancien) as c:      # second démarrage : rien de repris
        assert c.main.migrer.t().base.un("SELECT COUNT(*) AS n FROM photos")["n"] == 2


# ---------------------------------------------------------------- module coupé
def test_module_coupe_se_tait_partout(monde, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHAMBRE_NOIRE_JETON_PC", JETON)
    with client_migrer(monde, tmp_path / "cn", coupe=True) as c:
        connecter(c)
        assert "migrer" not in [m["id"] for m in c.get("/api/session").json()["modules"]]
        for chemin in ("/api/migrer/arbre", "/api/migrer/lot", "/api/migrer/bilan"):
            assert c.get(chemin).status_code == 409, chemin
        assert c.post("/api/migrer/migrer", json={"dossiers": []}).status_code == 409
        h = {"Authorization": f"Bearer {JETON}"}
        assert c.post("/calcul/prendre", json={}, headers=h).status_code == 409
        assert c.get("/health").json()["migrer_coupe"] is True
        ids = [x["id"] for x in c.get("/api/maison/a-traiter").json()["tuiles"]]
        assert not any(i.startswith("migrer-") for i in ids)
        # rallumé par les Réglages : tout revient
        assert c.put("/api/reglages", json={"migrer_coupe": False}).status_code == 200
        assert "migrer" in [m["id"] for m in c.get("/api/session").json()["modules"]]
        assert c.get("/api/migrer/arbre").status_code == 200
        assert c.get("/health").json()["migrer_coupe"] is False


def test_reglage_migrer_coupe_valide(monde, tmp_path):  # noqa: F811
    with client_migrer(monde, tmp_path / "cn") as c:
        connecter(c)
        assert c.put("/api/reglages", json={"migrer_coupe": "peut-être"}).status_code == 400
        assert c.get("/api/reglages").json()["migrer_coupe"] is False
        assert c.put("/api/reglages", json={"migrer_coupe": True}).json()["migrer_coupe"] is True


# ---------------------------------------------------------------- verrou commun avec Dater › Pellicule
def test_un_dossier_pris_par_dater_pellicule_ne_part_pas(monde, tmp_path):  # noqa: F811
    t, im, ids, photos = monde
    with client_migrer(monde, tmp_path / "cn") as c:
        connecter(c)
        c.post("/api/migrer/dossier", json={"chemin": "Pense bete", "coche": True})
        lot = c.get("/api/migrer/lot").json()["dossiers"]
        verrous.prendre([photos / "Pense bete"], "dater_pellicule")
        avant = list(im.ecrits)
        r = c.post("/api/migrer/migrer", json={"dossiers": lot})
        assert r.status_code == 409 and "Dater › Pellicule" in r.json()["detail"]
        assert im.ecrits == avant and not t.verrou_lot.locked() and not t.tache["en_cours"]
        verrous.liberer([photos / "Pense bete"], "dater_pellicule")
        assert c.post("/api/migrer/migrer", json={"dossiers": lot}).status_code == 200


def test_une_suppression_prend_puis_rend_le_verrou(monde, tmp_path):  # noqa: F811
    t, im, ids, photos = monde
    t.regler_dossier("Pense bete", coche=True)
    t.migrer(["Pense bete/Travaux"])
    with client_migrer(monde, tmp_path / "cn") as c:
        connecter(c)
        verrous.prendre([photos / "Pense bete/Travaux"], "dater_pellicule")
        assert c.post("/api/migrer/supprimer", json={"chemin": "Pense bete", "nombre": 1}).status_code == 409
        assert (photos / "Pense bete/Travaux/note.jpg").is_file()
        verrous.liberer_tout("dater_pellicule")
        assert c.post("/api/migrer/supprimer", json={"chemin": "Pense bete", "nombre": 1}).json()["supprimes"] == 1
        assert not verrous.pris()


# ---------------------------------------------------------------- porte du PC
def test_porte_du_pc_jamais_par_la_session(monde, tmp_path, monkeypatch):  # noqa: F811
    with client_migrer(monde, tmp_path / "cn") as c:
        connecter(c)
        assert c.post("/calcul/prendre", json={}).status_code == 404                  # jeton vide : fermée
        monkeypatch.setenv("CHAMBRE_NOIRE_JETON_PC", JETON)
        assert c.post("/calcul/prendre", json={}).status_code == 401                  # le cookie n'ouvre pas
        monkeypatch.setenv("MAISON_JETON", "jeton-commun")
        assert c.post("/calcul/prendre", json={}, headers={"Authorization": "Bearer jeton-commun"}).status_code == 401
        assert c.post("/calcul/prendre", json={}, headers={"Authorization": f"Bearer {JETON}"}).status_code == 204
        assert c.get("/calcul/inconnue", headers={"Authorization": f"Bearer {JETON}"}).status_code == 404
        assert "text/html" not in c.get("/calcul/prendre").headers.get("content-type", "")


# ---------------------------------------------------------------- tuiles, santé, fiches
def test_tuiles_sante_et_fiches(monde, tmp_path):  # noqa: F811
    t, im, ids, photos = monde
    t.regler_dossier("Pense bete", coche=True)
    t.migrer(["Pense bete/Travaux"])
    with client_migrer(monde, tmp_path / "cn") as c:
        sante = c.get("/health").json()
        assert sante["migrer_coupe"] is False and sante["migrer_en_cours"] is False and sante["migrer_ecarts"] >= 0
        connecter(c)
        tuiles = {x["id"]: x for x in c.get("/api/maison/a-traiter").json()["tuiles"]}
        assert tuiles["migrer-a-supprimer"]["nombre"] == 1
        assert "migrer-ecarts" in tuiles
        fiches = [f["id"] for f in c.get("/api/maison/services").json()["services"]]
        assert {"immich-migrer", "reconnaissance", "encodeur-pc"} <= set(fiches)
