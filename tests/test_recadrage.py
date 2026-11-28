"""0.10.0 : recadrage à la revue. Le rendu est remplacé par celui refait dans l'iPhone ; la source ne change pas,
la vignette est refaite, l'adresse d'image change (numéro de rendu), rien n'est écrit dans Immich."""
from __future__ import annotations

import io
import json
import sys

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


# ------------------------------------------------------------------ 0.11.0 : rendu et recadrage faits par le NAS

def photo_de_tirage():
    """Original de 1200×900 : un tirage clair, légèrement tourné, sur une table sombre."""
    from PIL import ImageDraw
    im = Image.new("RGB", (1200, 900), (30, 80, 50))
    ImageDraw.Draw(im).polygon([(150, 120), (1050, 90), (1080, 800), (120, 830)], fill=(210, 170, 130))
    t = io.BytesIO(); im.save(t, "JPEG", quality=90)
    return t.getvalue()


COINS_TIRAGE = [[150, 120], [1050, 90], [1080, 800], [120, 830]]


def envoyer_sans_rendu(c, pid="prise-0101", section="section-11"):
    m = {"id": pid, "section": section, "mode": "rafale", "ordre": 1, "coins": COINS_TIRAGE, "rotation": 0,
         "filtre": "restore", "intensite": 70}
    return c.post("/api/prises", data={"meta": json.dumps(m)}, files={"source": ("s.jpg", photo_de_tirage(), "image/jpeg")})


def test_rendu_fait_par_le_nas(tmp_path):
    c, faux = client(tmp_path)
    m_ = sys.modules["app.main"]
    with c:
        connecter(c)
        r = envoyer_sans_rendu(c)
        assert r.status_code == 201 and r.json() == {"ok": True, "id": "prise-0101", "deja": False}
        assert m_.ETAT["rendeur"].attendre_vide(30)
        p = c.get("/api/sections/section-11/prises").json()["prises"][0]
        assert p["rendu_pret"] and p["taille_rendu"] > 0
        im = Image.open(io.BytesIO(c.get("/api/prises/prise-0101/rendu.jpg").content))
        # tirage redressé : environ 930 × 720, couleur du tirage (pas la table) au centre
        assert 880 < im.size[0] < 980 and 660 < im.size[1] < 760, im.size
        r_, g_, b_ = im.convert("RGB").getpixel((im.size[0] // 2, im.size[1] // 2))
        assert r_ > g_ > b_ and r_ > 150
        assert c.get("/api/prises/prise-0101/vignette.jpg").status_code == 200
        assert c.get("/health").json()["a_rendre"] == 0
        # renvoi de l'iPhone (même original) : reconnu
        assert envoyer_sans_rendu(c).json()["deja"] is True
    assert faux.ecritures == []


def test_pas_d_envoi_tant_que_le_nas_prepare(tmp_path):
    c, _ = client(tmp_path)
    m_ = sys.modules["app.main"]
    with c:
        connecter(c)
        m_.ETAT["rendeur"].arreter()                    # le NAS n'a pas encore préparé la photo
        envoyer_sans_rendu(c)
        assert c.get("/api/prises/prise-0101/vignette.jpg").status_code == 404
        assert c.get("/api/sections").json()["sections"][0]["a_rendre"] == 1
        r = c.post("/api/sections/section-11/envoyer", json={"annee": 1987, "mois": 5})
        assert r.status_code in (409, 422) and "préparation" in r.json()["detail"]


def test_recadrage_fait_par_le_nas(tmp_path):
    c, _ = client(tmp_path)
    m_ = sys.modules["app.main"]
    with c:
        connecter(c)
        envoyer_sans_rendu(c)
        assert m_.ETAT["rendeur"].attendre_vide(30)
        avant = Image.open(io.BytesIO(c.get("/api/prises/prise-0101/rendu.jpg").content)).size
        # coins resserrés au centre du tirage : rendu plus petit
        r = c.post("/api/prises/prise-0101/recadrage", data={"coins": json.dumps([[400, 300], [800, 300], [800, 600], [400, 600]])})
        assert r.status_code == 200 and r.json()["version_rendu"] == 1
        apres = Image.open(io.BytesIO(c.get("/api/prises/prise-0101/rendu.jpg").content)).size
        assert apres == (400, 300) and apres != avant
        assert c.post("/api/prises/prise-0101/recadrage", data={"coins": "[[0,0],[1,1]]"}).status_code == 422


def test_reception_sans_rendu_ni_coins_refusee(tmp_path):
    c, _ = client(tmp_path)
    with c:
        connecter(c)
        m = {"id": "prise-0102", "section": "section-12", "mode": "rafale"}
        r = c.post("/api/prises", data={"meta": json.dumps(m)}, files={"source": ("s.jpg", photo_de_tirage(), "image/jpeg")})
        assert r.status_code == 422
        r = c.post("/api/prises", data={"meta": json.dumps({**m, "coins": COINS_TIRAGE})})
        assert r.status_code == 422


def test_rendu_perime_ignore(tmp_path):
    # un rendu fait avec les anciens coins (version lue avant un recadrage) n'écrase pas le recadrage
    c, _ = client(tmp_path)
    m_ = sys.modules["app.main"]
    with c:
        connecter(c)
        m_.ETAT["rendeur"].arreter()
        envoyer_sans_rendu(c)
        a = m_.ETAT["attente"]
        info = a.pour_rendu("prise-0101")
        assert c.post("/api/prises/prise-0101/recadrage",
                      data={"coins": json.dumps([[400, 300], [800, 300], [800, 600], [400, 600]])}).status_code == 200
        assert a.poser_rendu("prise-0101", jpeg(50, 50), info["version_rendu"]) is False
        assert Image.open(io.BytesIO(c.get("/api/prises/prise-0101/rendu.jpg").content)).size == (400, 300)


def test_acces_concurrents_a_la_base(tmp_path):
    # 0.11.0 : une connexion par fil ; lectures et écritures croisées depuis plusieurs fils sans erreur
    import threading
    from app.attente import Attente
    a = Attente(tmp_path)
    erreurs = []

    def ecrire(n):
        try:
            for i in range(40):
                a.recevoir({"id": f"prise-{n:02d}{i:04d}", "section": f"section-{n:04d}", "mode": "rafale",
                            "coins": COINS_TIRAGE}, None, b"\xff\xd8\xff\xe0" + b"z" * 100)
        except Exception as e:  # noqa: BLE001
            erreurs.append(repr(e))

    def lire():
        try:
            for _ in range(200):
                a.sections(); a.a_rendre(); a.en_attente()
        except Exception as e:  # noqa: BLE001
            erreurs.append(repr(e))

    fils = [threading.Thread(target=ecrire, args=(n,)) for n in range(4)] + [threading.Thread(target=lire) for _ in range(4)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    assert not erreurs, erreurs[:3]
    assert a.en_attente() == 160
