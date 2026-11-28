"""0.10.0 : recadrage à la revue. Le rendu est remplacé par celui refait dans l'iPhone ; la source ne change pas,
la vignette est refaite, l'adresse d'image change (numéro de rendu), rien n'est écrit dans Immich."""
from __future__ import annotations

import io
import json

from PIL import Image

from tests.test_api import client, connecter
from tests.test_attente import SOURCE, envoyer


def jpeg(w=320, h=240, couleur=(200, 30, 30)):
    t = io.BytesIO()
    Image.new("RGB", (w, h), couleur).save(t, "JPEG")
    return t.getvalue()


COINS = [[10, 12], [300, 8], [310, 230], [5, 228]]


def recadrer(c, pid="prise-0001", coins=COINS, rendu=None):
    return c.post(f"/api/prises/{pid}/recadrage", data={"coins": json.dumps(coins)},
                  files={"rendu": ("r.jpg", rendu or jpeg(), "image/jpeg")})


def test_recadrage_remplace_le_rendu(tmp_path):
    c, faux = client(tmp_path)
    with c:
        connecter(c)
        envoyer(c, rendu=jpeg(400, 300, (0, 0, 200)))
        vieille = c.get("/api/prises/prise-0001/vignette.jpg").content
        nouveau = jpeg(320, 240)
        r = recadrer(c, rendu=nouveau)
        assert r.status_code == 200 and r.json() == {"id": "prise-0001", "version_rendu": 1}
        assert c.get("/api/prises/prise-0001/rendu.jpg").content == nouveau
        assert c.get("/api/prises/prise-0001/source.jpg").content == SOURCE
        assert c.get("/api/prises/prise-0001/vignette.jpg").content != vieille
        p = c.get("/api/sections/section-01/prises").json()["prises"][0]
        assert p["coins"] == COINS and p["version_rendu"] == 1 and p["taille_rendu"] == len(nouveau)
        assert any(j["action"] == "recadrage" for j in c.get("/api/journal").json()["journal"])
        # un renvoi de l'iPhone avec l'image d'origine reste reconnu (pas de refus « autre image »)
        assert envoyer(c, rendu=jpeg(400, 300, (0, 0, 200))).json()["deja"] is True
    assert faux.ecritures == []


def test_recadrage_refuse(tmp_path):
    c, _ = client(tmp_path)
    with c:
        connecter(c)
        envoyer(c, pid="prise-0002", source=None)
        assert recadrer(c, pid="prise-0002").status_code == 404              # sans source
        assert recadrer(c, pid="inconnue-0001").status_code == 404
        envoyer(c)
        assert recadrer(c, coins=[[0, 0], [1, 1]]).status_code == 422          # trois coins manquent
        assert recadrer(c, coins=[[0, 0], [1, "a"], [1, 1], [0, 1]]).status_code == 422
        assert recadrer(c, rendu=b"pas une image").status_code == 422
        r = c.post("/api/prises/prise-0001/recadrage", data={"coins": '[[0,0],[1,0],[NaN,1],[0,1]]'},
                   files={"rendu": ("r.jpg", jpeg(), "image/jpeg")})
        assert r.status_code == 422                                            # coin non fini
        assert recadrer(c, coins=[[0, 0], [1, 0], [1, 1], [-5, 1]]).status_code == 422
    c2, _ = client(tmp_path / "b")
    with c2:
        assert recadrer(c2).status_code == 401                                 # sans session
