"""Contrat 4 (0.12.0) : nombres « À traiter » lus par l'Anneau (GET /api/maison/a-traiter). Données inventées."""
from __future__ import annotations

from tests.test_api import client, connecter
from tests.test_attente import envoyer
from tests.test_envoi import attendre_fin, remplir


def lire(c, cle="cle-anneau"):
    return c.get("/api/maison/a-traiter", headers={"Authorization": f"Bearer {cle}"})


def nombres(r):
    return {t["id"]: t["nombre"] for t in r.json()["tuiles"]}


def test_acces_cle_de_l_anneau_seule(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNEAU_CLE", "cle-anneau")
    monkeypatch.setenv("MAISON_JETON", "jeton-commun")
    c, _ = client(tmp_path)
    with c:
        assert c.get("/api/maison/a-traiter").status_code == 401
        assert lire(c, "jeton-commun").status_code == 401
        r = lire(c)
        assert r.status_code == 200
        assert r.json()["lien"] == "#/a-traiter"
        ids = [t["id"] for t in r.json()["tuiles"]]
        assert ids == ["a-dater", "envoi-incomplet"]
        assert nombres(r) == {"a-dater": 0, "envoi-incomplet": 0}
        connecter(c)                                   # une session ouvre aussi la lecture
        assert c.get("/api/maison/a-traiter").status_code == 200


def test_nombres_egaux_a_ceux_de_l_ecran(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNEAU_CLE", "cle-anneau")
    c, _ = client(tmp_path)
    with c:
        connecter(c)
        remplir(c, 2, section="section-01")
        remplir(c, 1, section="section-02")
        remplir(c, 1, section="section-03")
        from app import main
        main.ETAT["attente"].maj_section("section-03", statut="incomplete")
        sections = c.get("/api/sections").json()["sections"]            # la route que lit l'écran
        attendu = {"a-dater": sum(s["statut"] not in ("incomplete", "envoi") for s in sections),
                   "envoi-incomplet": sum(s["statut"] == "incomplete" for s in sections)}
        main.A_TRAITER.oublier()
        assert nombres(lire(c)) == attendu == {"a-dater": 2, "envoi-incomplet": 1}
        for t in lire(c).json()["tuiles"]:                              # libellés génériques
            assert t["nom"] in ("Sections à dater", "Envois incomplets")


def test_un_geste_met_a_jour_le_nombre(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNEAU_CLE", "cle-anneau")
    c, _ = client(tmp_path)
    with c:
        connecter(c)
        assert nombres(lire(c))["a-dater"] == 0                          # calcul gardé 60 s…
        assert envoyer(c, pid="prise-neuve", section="section-neuve").status_code == 201
        assert nombres(lire(c))["a-dater"] == 1                          # …mais la réception l'oublie
        assert c.delete("/api/prises/prise-neuve").status_code == 200
        assert nombres(lire(c))["a-dater"] == 0                          # retirer aussi
        remplir(c, 1, section="section-01")
        assert nombres(lire(c))["a-dater"] == 1
        assert c.post("/api/sections/section-01/envoyer", json={"annee": 1987, "mois": 5}).status_code == 202
        assert attendre_fin(c) is None
        assert nombres(lire(c))["a-dater"] == 0                          # fin de l'envoi (fil à part)
