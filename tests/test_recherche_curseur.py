"""Prêt pour Immich 4 : recherches par `filter` + `cursor` (valables en 3.4 comme en 4.0), envois sans identifiant d'appareil.

Les faux Immich refusent en 400 un champ à plat déconseillé mêlé à `filter`/`cursor`, comme le vrai.
Jamais essayé contre le vrai Immich.
"""
from __future__ import annotations

from tests import recherche_immich
from tests.faux_immich import FauxImmich
from tests.migrer.test_passage import monde  # noqa: F401  (fixture)
from tests.scans import faux_immich_app as faux_scans
from tests.test_api import client, connecter
from tests.test_envoi import remplir, attendre_fin

PLATS = ("page", "nextPage", "libraryId", "type", "personIds", "tagIds", "albumIds", "withDeleted", "takenAfter",
         "takenBefore", "isNotInAlbum", "deviceId", "deviceAssetId")


def sans_champ_a_plat(corps: list[dict]):
    assert corps, "aucune recherche reçue"
    for c in corps:
        assert "filter" in c and not (set(c) & set(PLATS)), c
        assert c["filter"]["trashedAt"] == {"eq": None}


def test_le_faux_refuse_le_melange():
    for mauvais in ({"filter": {}, "page": 1}, {"cursor": "x", "personIds": ["a"]}, {"filter": {"tagIds": {"any": ["a"]}}, "type": "IMAGE"}):
        try:
            recherche_immich.valider(mauvais)
        except recherche_immich.Refus:
            continue
        raise AssertionError(f"mélange accepté : {mauvais}")
    recherche_immich.valider({"filter": {"trashedAt": {"eq": None}}, "size": 250, "withExif": True, "cursor": "c"})


def test_scans_lit_toutes_les_pages_par_curseur():
    from app.scans.immich import Immich
    serveur, url, E = faux_scans.demarrer()
    try:
        for i in range(600):
            E["assets"][f"n{i:03}"] = {"id": f"n{i:03}", "type": "IMAGE", "faces": [], "tags": [], "originalFileName": f"n{i}.jpg"}
            E["tag_assets"]["t-nd"].add(f"n{i:03}")
        E["recherches"] = []
        lus = Immich(url, faux_scans.CLE).rechercher({"tagIds": ["t-nd"]})
        trouves = {a["id"] for a in lus}
        assert len(lus) == len(trouves) == len(E["tag_assets"]["t-nd"]) >= 600
        corps = E["recherches"]
        assert len(corps) >= 3                                         # 250 par page : plusieurs pages
        assert "cursor" not in corps[0] and all(c.get("cursor") for c in corps[1:])
        assert [c["cursor"] for c in corps[1:]] == [f"curseur-{250 * i}" for i in range(1, len(corps))]
        assert corps[0]["filter"]["tagIds"] == {"any": ["t-nd"]} and corps[0]["filter"]["type"] == {"eq": "IMAGE"}
        assert corps[0]["size"] == 250 and corps[0]["withExif"] is True
        sans_champ_a_plat(corps)
        # personnes : intersection (all), albums : any
        Immich(url, faux_scans.CLE).rechercher({"personIds": ["hugo"]})
        assert E["recherches"][-1]["filter"]["personIds"] == {"all": ["hugo"]}
        sans_champ_a_plat(E["recherches"])
    finally:
        serveur.shutdown()


def test_migrer_lit_toutes_les_pages_par_curseur(monde):  # noqa: F811
    t, im, ids, _ = monde
    attendus = {i for i, p in im.photos.items() if p["libraryId"] == "lib-1"}
    assert len(attendus) > 4                                           # pages de 2 : au moins 3 pages
    lues = list(t.immich().photos_externes("lib-1"))
    assert {p["id"] for p in lues} == attendus and len(lues) == len(attendus)
    recherches = im.recherches[-((len(attendus) + 1) // 2):]
    assert "cursor" not in recherches[0] and all(c.get("cursor") for c in recherches[1:])
    assert recherches[0]["filter"]["libraryId"] == {"eq": "lib-1"} and recherches[0]["size"] == 1000
    sans_champ_a_plat(im.recherches)


def test_pellicule_lit_toutes_les_pages_par_curseur(monkeypatch):
    from app.pellicule import immich as pim
    elements = [{"id": f"p{i}", "originalPath": f"/racine/x/{i}.jpg", "localDateTime": "2020-01-01T00:00:00.000Z"} for i in range(2500)]
    recus = []

    class Rep:
        status_code = 200

        def __init__(self, j):
            self.j = j

        def raise_for_status(self):
            pass

        def json(self):
            return self.j

    def post(url, headers=None, json=None, timeout=None):
        assert url.endswith("/api/search/metadata")
        recus.append(json)
        try:
            recherche_immich.valider(json)
        except recherche_immich.Refus as exc:
            raise AssertionError(str(exc))
        return Rep(recherche_immich.page(json, elements))

    monkeypatch.setattr(pim.R, "IMMICH_URL", "http://immich", raising=False)
    monkeypatch.setattr(pim.R, "IMMICH_API_KEY", "k", raising=False)
    monkeypatch.setattr(pim.R, "IMMICH_ROOT", "/racine", raising=False)
    monkeypatch.setattr(pim, "immich_asset_count", lambda: 2500)
    monkeypatch.setattr(pim.E, "step_start", lambda *a, **k: None)
    monkeypatch.setattr(pim.requests, "post", post)
    idx, _, vus = pim.immich_index({})
    assert vus == 2500 and len(idx) == 2500
    assert len(recus) == 3 and "cursor" not in recus[0] and [c["cursor"] for c in recus[1:]] == ["curseur-1000", "curseur-2000"]
    sans_champ_a_plat(recus)


def test_l_envoi_ne_transmet_plus_d_identifiant_d_appareil(tmp_path):
    faux = FauxImmich()
    c, _ = client(tmp_path, faux)
    with c:
        connecter(c)
        remplir(c)
        assert c.post("/api/sections/section-01/envoyer", json={"annee": 1987, "mois": 5}).status_code == 202
        assert attendre_fin(c) is None
    assert len(faux.assets) == 3
    for a in faux.assets.values():
        assert "deviceAssetId" not in a["champs"] and "deviceId" not in a["champs"]
        assert a["champs"]["fileCreatedAt"] and a["champs"]["fileModifiedAt"]
