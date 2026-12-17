"""3.5.0 — contrat 4 (socle 0.12.0) : les tuiles « À traiter » lues par l'Anneau (GET /api/maison/a-traiter).
Données inventées ; pas besoin d'exiftool (les photos à traiter sont posées dans l'état)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from tests.pellicule.outil import client  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests.pellicule.test_dates import MDP, app  # noqa: E402,F401 — fixture commune

CLE = "cle-anneau-essai"
IDS = {"ecart", "sans-date", "a-trancher", "extension", "abime"}


def _poser(app, tmp_path):
    """Cinq photos à traiter (inventées) : 2 écarts, 1 sans date, 1 à trancher + extension, 1 abîmée."""
    dossier = tmp_path / "pellicule" / "2001-05 Essai"
    dossier.mkdir(parents=True)
    statuts = ["écart", "écart", "sans date", "à trancher", "abîmé"]
    items = []
    for n, st in enumerate(statuts):
        chemin = dossier / f"p{n}.jpg"
        chemin.write_bytes(b"x" * (n + 1))
        items.append({"id": f"id{n}", "name": chemin.name, "folder": "2001-05 Essai", "kind": "photo", "status": st,
                      "ref": ["mois", 2001, 5, None], "date": "2001-05-04T10:00:00", "path": str(chemin),
                      "vrai_ext": "png" if st == "à trancher" else ""})
    app.STATE["items"] = items
    app.ITEMS.clear()
    app.ITEMS.update({i["id"]: i for i in items})


def _lire(app, monkeypatch, cle=True):
    monkeypatch.setenv("ANNEAU_CLE", CLE)
    return client(app).get("/api/maison/a-traiter", headers={"Authorization": f"Bearer {CLE}"})


def _nombres(corps):
    """Chambre noire 1.0.0 : seules les tuiles de Dater › Pellicule (ids « pellicule-… »), préfixe retiré."""
    return {t["id"][len("pellicule-"):]: t["nombre"] for t in corps["tuiles"] if t["id"].startswith("pellicule-")}


def test_acces_session_ou_cle_de_l_anneau_seulement(app, monkeypatch):
    monkeypatch.setenv("MAISON_JETON", "jeton-commun-essai")
    monkeypatch.setenv("ANNEAU_CLE", CLE)
    anonyme = client(app)
    assert anonyme.get("/api/maison/a-traiter").status_code == 401                       # rien
    assert anonyme.get("/api/maison/a-traiter",
                       headers={"Authorization": "Bearer jeton-commun-essai"}).status_code == 401   # jeton commun : non
    r = anonyme.get("/api/maison/a-traiter", headers={"Authorization": f"Bearer {CLE}"})
    assert r.status_code == 200 and r.json()["lien"] == "#/a-traiter"
    assert app.app.test_client().get("/api/maison/a-traiter").status_code == 200         # session de l'appli


def test_tuiles_et_nombres_egaux_a_ceux_de_l_ecran(app, monkeypatch, tmp_path):
    _poser(app, tmp_path)
    r = _lire(app, monkeypatch)
    corps = r.json()
    assert set(_nombres(corps)) == IDS
    ecran = app.app.test_client().get("/api/dater-pellicule/etat").json()
    attendu = {"ecart": ecran["compte"]["écart"], "sans-date": ecran["compte"]["sans date"],
               "a-trancher": ecran["compte"]["à trancher"], "abime": ecran["compte"]["abîmé"],
               "extension": sum(1 for d in ecran["dossiers"] for p in d["photos"] if p["vrai_ext"])}
    assert _nombres(corps) == attendu == {"ecart": 2, "sans-date": 1, "a-trancher": 1, "abime": 1, "extension": 1}
    lien = next(t["lien"] for t in corps["tuiles"] if t["id"] == "pellicule-ecart")
    assert corps["total"] == 6 and lien == "#/a-traiter?tuile=pellicule-ecart"      # 1.0.0 : ids « pellicule-… »
    assert {t["nom"] for t in corps["tuiles"]} >= {"Écarts de date", "Sans date", "Fichiers abîmés"}


def test_un_geste_change_le_nombre_a_la_lecture_suivante(app, monkeypatch, tmp_path):
    _poser(app, tmp_path)
    assert _nombres(_lire(app, monkeypatch).json())["ecart"] == 2
    c = app.app.test_client()
    assert c.post("/api/dater-pellicule/valider", json={"folder": "2001-05 Essai"}).json()["n"] == 3     # écart ×2 et à trancher validés
    corps = _lire(app, monkeypatch).json()                                               # < 60 s : sans « oublier », ancien nombre
    assert _nombres(corps)["ecart"] == 0 and _nombres(corps)["a-trancher"] == 0 and _nombres(corps)["abime"] == 1


def test_fin_de_tache_de_fond_fait_relire(app, monkeypatch, tmp_path):
    _poser(app, tmp_path)
    assert _nombres(_lire(app, monkeypatch).json())["sans-date"] == 1
    app.STATE["items"][2]["result"] = {"ok": True, "msg": "corrigée"}                    # ce que fait un worker de corrections
    app.set_progress(running=False, kind="", phase="")                                   # …puis il se termine
    assert _nombres(_lire(app, monkeypatch).json())["sans-date"] == 0
