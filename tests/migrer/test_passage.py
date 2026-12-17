"""Repris de Transhumance 0.10.3 (tests/test_passage.py) pour le module Migrer de Chambre noire 1.0.0 (tranche 4).

Retirés : session, connexion et lecture seule propres à Transhumance, `/externe/demandes`, annuaire (ceux de
Chambre noire font foi et ont leurs tests). Adresses de l'écran sous `/api/migrer/…`.

Transhumance contre un faux Immich et un dossier de photos inventé.

Le test qui compte le plus : ce que « Supprimer » supprime, et ce qu'il ne supprime jamais."""
from __future__ import annotations

import pytest

from app.migrer.base import Base
from app.migrer.config import Config
from app.migrer.passage import Refus, Transhumance

from .outil import MDP_CN, client_migrer

from .faux_immich import CLE, RACINE, FauxImmich

MDP = "mot-de-passe-essai"
MAISON = ("MAISON_PASSWORD", "MAISON_JETON", "MAISON_JETON_ANCIEN", "MAISON_LECTURE_SEULE", "MAISON_ANNEAU_URL",
          "TRANSHUMANCE_PASSWORD", "TRANSHUMANCE_LECTURE_SEULE", "TRANSHUMANCE_JETON_MILLESIME", "TRANSHUMANCE_IMMICH_ADRESSE",
          "TRANSHUMANCE_EXCLUS")

@pytest.fixture(autouse=True)
def sans_variables_de_la_maison(monkeypatch):
    """0.6.0 : les variables communes posées sur la machine de test ne doivent ouvrir aucune porte."""
    for nom in MAISON:
        monkeypatch.delenv(nom, raising=False)


def poser(dossier, rel, contenu=None):
    p = dossier / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(contenu if contenu is not None else ("photo " + rel).encode() * 50)
    return rel


@pytest.fixture()
def monde(tmp_path):
    photos = tmp_path / "photos"
    im = FauxImmich(photos)
    fichiers = {
        "fete1": poser(photos, "Pellicule/2020/2020-05-01 Fête au jardin/IMG_0001.jpg"),
        "fete2": poser(photos, "Pellicule/2020/2020-05-01 Fête au jardin/IMG_0002.jpg"),
        "jour": poser(photos, "Pellicule/2020/2020-06-10/IMG_0003.jpg"),
        "italie": poser(photos, "Albums/Voyages/Italie 2019/DSC_1.jpg"),
        "pense": poser(photos, "Pense bete/Travaux/note.jpg"),
        "scan": poser(photos, "Scans/Boîte 1/scan1.jpg"),
        "anim_photo": poser(photos, "Pellicule/2021/2021-01-01 Neige/IMG_0100.heic"),
        "anim_video": poser(photos, "Pellicule/2021/2021-01-01 Neige/IMG_0100.mov"),
    }
    poser(photos, "Pellicule/2020/2020-05-01 Fête au jardin/pas-dans-immich.jpg")       # inconnu d'Immich
    poser(photos, "Pellicule/2020/2020-05-01 Fête au jardin/IMG_0001.jpg.xmp", b"<x/>")
    ids = {k: im.externe(rel) for k, rel in fichiers.items()}
    im.photos[ids["anim_photo"]]["livePhotoVideoId"] = ids["anim_video"]
    im.photos[ids["anim_video"]]["visibility"] = "hidden"
    im.visage(ids["fete1"], "pers-a", 100)                      # reconnue seule
    im.visage(ids["fete1"], "pers-b", 500, "timide")            # détectée mais pas rattachée
    im.visage(ids["fete2"], "pers-a", 100, "manuel")            # posée à la main : la détection ne la retrouve pas
    im.visage(ids["fete2"], None, 600)                          # visage sans nom : rien à garder
    im.albums["alb-vieux"] = {"nom": "Ancien album", "ids": {ids["fete1"]}}
    im.photos[ids["fete1"]]["tags"] = [{"id": "tag-1", "value": "Famille"}]
    im.photos[ids["fete2"]]["exifInfo"]["dateTimeOriginal"] = "2020-05-02T09:00:00.000Z"   # date corrigée dans Immich
    im.photos[ids["fete2"]]["exifInfo"]["description"] = "Sous le tilleul"
    cfg = Config(password=MDP, immich_url="http://immich", immich_cle=CLE, photos=photos, racine_immich=RACINE,
                 data=tmp_path / "data", static=tmp_path / "static", attente_connexion=False, attente_files=0)
    t = Transhumance(cfg, Base(cfg.data / "t.db"), im.transport())
    t.changer_reglages({"exclus": ["Scans"]})                  # 0.7.0 : réglage de l'appli, plus une variable
    t.inventaire()
    return t, im, ids, photos


def etats(t):
    return {l["rel"].rsplit("/", 1)[-1]: l["etat"] for l in t.base.tous("SELECT rel, etat FROM photos")}


def test_inventaire_et_arbre(monde):
    t, im, ids, photos = monde
    a = t.arbre()
    n = a["noeuds"]
    assert a["inventaire"]["photos"] == 8 and a["inventaire"]["inconnus"] == 1
    assert n["."]["photos"] == 7 and n["."]["videos"] == 0            # la partie vidéo d'une photo animée n'est pas comptée à part
    assert n["Pellicule/2020"]["photos"] == 3 and n["Pellicule/2020"]["inconnus"] == 1
    assert n["Pellicule"]["enfants"] == ["Pellicule/2020", "Pellicule/2021"]
    assert n["Scans"]["exclu"] and not n["Albums"]["exclu"]
    assert im.ecrits == []                                             # l'inventaire n'écrit rien dans Immich


def test_noms_d_albums_proposes(monde):
    t = monde[0]
    assert t.album_propose("Pellicule/2020/2020-05-01 Fête au jardin") == "2020-05-01 Fête au jardin"
    assert t.album_propose("Pellicule/2020/2020-06-10") is None        # un dossier qui n'est qu'une date : pas d'album
    assert t.album_propose("Pellicule/2020") is None
    assert t.album_propose("Albums/Voyages/Italie 2019") == "Voyages – Italie 2019"
    assert t.album_propose("Pense bete/Travaux") == "Pense bete – Travaux"
    t.regler_dossier("Albums/Voyages/Italie 2019", album="Italie")
    assert t.album_de("Albums/Voyages/Italie 2019") == "Italie"
    t.regler_dossier("Albums/Voyages/Italie 2019", album="")           # vidé à l'écran : pas d'album
    assert t.album_de("Albums/Voyages/Italie 2019") is None
    t.regler_dossier("Albums/Voyages/Italie 2019", defaut=True)
    assert t.album_de("Albums/Voyages/Italie 2019") == "Voyages – Italie 2019"


def test_la_case_d_un_parent_dit_tout_partiel_ou_rien(monde):
    t, im, ids, photos = monde
    n = t.arbre()["noeuds"]
    assert {n[c]["selection"] for c in n} == {"rien"}
    t.regler_dossier("Pellicule/2020/2020-06-10", coche=True)
    n = t.arbre()["noeuds"]
    assert n["Pellicule/2020/2020-06-10"]["selection"] == "tout"
    assert n["Pellicule/2020"]["selection"] == n["Pellicule"]["selection"] == n["."]["selection"] == "partiel"
    assert (n["Pellicule/2020"]["coches"], n["Pellicule/2020"]["a_cocher"]) == (1, 2)
    assert n["Albums"]["selection"] == "rien" and n["Scans"]["a_cocher"] == 0          # exclu : rien à cocher
    t.regler_dossier("Pellicule/2020", coche=True)
    n = t.arbre()["noeuds"]
    assert n["Pellicule/2020"]["selection"] == "tout" and n["Pellicule"]["selection"] == "partiel"
    t.regler_dossier(".", coche=True)
    assert t.arbre()["noeuds"]["."]["selection"] == "tout"                              # tout, sauf l'exclu
    # Fichiers inconnus : comptés une fois, à chaque niveau, et listés dans le bilan
    (photos / "orphelin.jpg").write_bytes(b"x")
    t.inventaire()
    n = t.arbre()["noeuds"]
    assert n["."]["inconnus"] == 2 and n["Pellicule"]["inconnus"] == 1 and n["Albums"]["inconnus"] == 0
    assert t.bilan(".")["fichiers_inconnus"] == ["Pellicule/2020/2020-05-01 Fête au jardin/pas-dans-immich.jpg", "orphelin.jpg"]
    assert t.bilan("Pellicule/2020")["fichiers_inconnus"] == ["Pellicule/2020/2020-05-01 Fête au jardin/pas-dans-immich.jpg"]


def test_cocher_un_parent_coche_ses_enfants_sauf_les_exclus(monde):
    t = monde[0]
    t.regler_dossier(".", coche=True)
    assert "Scans/Boîte 1" not in t.a_migrer() and "Pellicule/2020/2020-06-10" in t.a_migrer()
    t.regler_dossier("Pellicule/2020", coche=False)
    assert not [d for d in t.a_migrer() if d.startswith("Pellicule/2020")]
    assert "Pellicule/2021/2021-01-01 Neige" in t.a_migrer()


def test_094_la_case_d_un_parent_va_de_vide_a_pleine_puis_vide(monde):
    """Vu le 21/11/2026 : la case de la Pellicule restait barrée (dossiers finis comptés mais jamais cochés) et
    décocher une case pleine rendait l'ancien choix. Vide → pleine → vide ; barrée → pleine."""
    t = monde[0]
    t.base.executer("UPDATE photos SET etat = 'supprimee' WHERE dossier = 'Pellicule/2020/2020-06-10'")   # dossier fini
    sel = lambda: t.arbre()["noeuds"]["Pellicule"]["selection"]                                             # noqa: E731
    assert sel() == "rien"
    t.regler_dossier("Pellicule", coche=True)
    assert sel() == "tout" and "Pellicule/2020/2020-06-10" not in t.a_migrer()
    t.regler_dossier("Pellicule", coche=False)
    assert sel() == "rien" and t.a_migrer() == []
    seul = "Pellicule/2021/2021-01-01 Neige"
    t.regler_dossier(seul, coche=True)
    assert sel() == "partiel"
    t.regler_dossier("Pellicule", coche=True)                       # barrée → pleine
    assert sel() == "tout"
    t.regler_dossier("Pellicule", coche=False)                      # pleine → vide, sans revenir au choix d'avant
    assert sel() == "rien" and t.a_migrer() == []
    t.regler_dossier(seul, coche=True)
    t.regler_dossier("Pellicule", coche=False, vider=True)          # « tout décocher »
    assert t.a_migrer() == []


def test_un_rattachement_refuse_ne_coupe_pas_le_lot(monde):
    """0.1.6 : Immich refuse de rattacher un visage → la photo part en écart, les autres passent, on peut relancer."""
    t, im, ids, photos = monde
    im.personnes_refusees.add("pers-b")
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.tache["erreur"] is None                                   # le lot va au bout
    e = etats(t)
    assert e["IMG_0001.jpg"] == "ecart" and e["IMG_0002.jpg"] == e["IMG_0003.jpg"] == "prete"
    b = t.bilan("Pellicule/2020")
    assert b["visages"]["perdu"] == 1 and not b["supprimable"]         # rien n'est supprimable tant que l'écart est là
    assert any(m == "PUT" and c == "/faces/pers-b" for m, c in im.ecrits)   # l'adresse porte la personne, comme dans Immich


def test_un_tag_refuse_n_arrete_pas_le_lot(monde):
    """0.2.1 : Immich répond parfois 500 au report d'un tag. Le lot continue, le contrôle reprend le tag."""
    t, im, ids, photos = monde
    im.tags_refuses = 1
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.tache["erreur"] is None
    neuf = {l["rel"].rsplit("/", 1)[-1]: l["nouveau_id"] for l in t.base.tous("SELECT rel, nouveau_id FROM photos")}
    assert neuf["IMG_0001.jpg"] in im.tags["tag-1"]                      # repris au contrôle
    assert im.photos[neuf["IMG_0002.jpg"]]["exifInfo"]["description"] == "Sous le tilleul"
    assert etats(t)["IMG_0001.jpg"] == "prete" and t.bilan("Pellicule/2020")["ecarts"] == []


def test_un_tag_toujours_refuse_devient_un_ecart(monde):
    t, im, ids, photos = monde
    im.tags_refuses = 99
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.tache["erreur"] is None                                     # le lot va au bout
    e = etats(t)
    assert e["IMG_0001.jpg"] == "ecart" and e["IMG_0002.jpg"] == "prete"
    b = t.bilan("Pellicule/2020")
    assert [x["sorte"] for x in b["ecarts"]] == ["tag"] and not b["ecarts"][0]["bloquant"] and not b["supprimable"]
    assert all((photos / l["rel"]).is_file() for l in t.base.tous("SELECT rel FROM photos"))


def test_un_lot_interrompu_est_repare_au_controle(monde):
    """Une photo envoyée dont les reports n'ont pas été faits (lot coupé) les retrouve au passage suivant."""
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    neuf = {l["rel"].rsplit("/", 1)[-1]: l["nouveau_id"] for l in t.base.tous("SELECT rel, nouveau_id FROM photos")}
    n1, n2 = neuf["IMG_0001.jpg"], neuf["IMG_0002.jpg"]
    # On défait ce qu'un lot coupé n'aurait pas eu le temps de faire, et on remet les photos « envoyées »
    im.tags["tag-1"].discard(n1); im.photos[n1]["tags"] = []
    im.photos[n2]["exifInfo"]["description"] = ""
    im.albums["alb-vieux"]["ids"].discard(n1)
    t.base.executer("UPDATE photos SET etat = 'envoyee' WHERE nouveau_id IN (?, ?)", (n1, n2))
    t.migrer()
    assert t.tache["erreur"] is None
    assert n1 in im.tags["tag-1"] and n1 in im.albums["alb-vieux"]["ids"]
    assert im.photos[n2]["exifInfo"]["description"] == "Sous le tilleul"
    assert etats(t)["IMG_0001.jpg"] == etats(t)["IMG_0002.jpg"] == "prete"


def test_le_passage_garde_personnes_albums_tags_dates(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.tache["erreur"] is None and not t.tache["en_cours"]
    e = etats(t)
    assert e["IMG_0001.jpg"] == e["IMG_0002.jpg"] == e["IMG_0003.jpg"] == "prete" and e["DSC_1.jpg"] == "vue"
    neuf = {l["rel"].rsplit("/", 1)[-1]: l["nouveau_id"] for l in t.base.tous("SELECT rel, nouveau_id FROM photos")}
    n1, n2 = neuf["IMG_0001.jpg"], neuf["IMG_0002.jpg"]
    # Personnes : les mêmes identifiants, par les trois chemins (seule, réaffectée, recréée)
    assert {f["person"]["id"] for f in im.visages[n1]} == {"pers-a", "pers-b"}
    assert {(f.get("person") or {}).get("id") for f in im.visages[n2]} == {"pers-a", None} or \
           {(f.get("person") or {}).get("id") for f in im.visages[n2]} == {"pers-a"}
    b = t.bilan("Pellicule/2020")
    assert b["visages"] == {"seul": 1, "reaffecte": 1, "recree": 1, "perdu": 0} and b["ecarts"] == []
    # Albums : celui du dossier (créé), l'ancien (reporté) ; le dossier qui n'est qu'une date n'en a pas
    album = next(a for a in im.albums.values() if a["nom"] == "2020-05-01 Fête au jardin")
    assert album["ids"] == {n1, n2} and n1 in im.albums["alb-vieux"]["ids"]
    assert not any(neuf["IMG_0003.jpg"] in a["ids"] for a in im.albums.values())
    # Tag, description, date corrigée dans Immich
    assert n1 in im.tags["tag-1"]
    assert im.photos[n2]["exifInfo"]["description"] == "Sous le tilleul"
    assert im.photos[n2]["exifInfo"]["dateTimeOriginal"].startswith("2020-05-02T09:00:00")
    # Rien n'a été supprimé : ni fichier, ni ancienne photo
    assert all((photos / l["rel"]).is_file() for l in t.base.tous("SELECT rel FROM photos"))
    assert set(ids.values()) <= set(im.photos)
    assert ("DELETE", "/assets") not in im.ecrits
    # La correspondance est écrite hors de l'appli
    lignes = (t.cfg.data / "correspondance.csv").read_text(encoding="utf-8").splitlines()
    assert lignes[0].startswith("ancien_id;nouveau_id") and len(lignes) == 4
    assert "Personne inventée" not in str([dict(l) for l in t.base.tous("SELECT * FROM journal")])   # aucun nom au journal


def test_rejouer_ne_renvoie_rien(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    envois = im.ecrits.count(("POST", "/assets"))
    t.migrer()
    assert im.ecrits.count(("POST", "/assets")) == envois


def test_photo_animee(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2021", coche=True)
    t.migrer()
    l = {x["rel"].rsplit(".", 1)[-1]: x for x in t.base.tous("SELECT * FROM photos WHERE dossier LIKE 'Pellicule/2021%'")}
    assert l["heic"]["etat"] == l["mov"]["etat"] == "prete"
    assert im.photos[l["heic"]["nouveau_id"]]["livePhotoVideoId"] == l["mov"]["nouveau_id"]   # la paire est reformée
    assert t.bilan("Pellicule/2021")["fichiers"] == 1


def test_supprimer_ne_supprime_que_ce_qui_est_prouve(monde):
    """Ce test fige ce que le clic fait. À ne modifier qu'en connaissance de cause."""
    t, im, ids, photos = monde
    dossier = photos / "Pellicule/2020/2020-05-01 Fête au jardin"
    with pytest.raises(Refus):                                         # rien n'est passé : rien à supprimer
        t.supprimer("Pellicule/2020")
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    b = t.bilan("Pellicule/2020")
    assert b["supprimable"] and b["a_supprimer"] == 3 and b["inconnus"] == 1 and len(b["echantillon"]) == 3
    assert "3 fichiers" in b["phrase"] and "1 qu'Immich ne connaît pas" in b["phrase"]
    assert t.suppression == {"en_cours": False, "dossier": "", "fait": 0, "total": 0, "etape": ""}
    r = t.supprimer("Pellicule/2020")
    assert r == {"supprimes": 3, "gardes": 0, "bilan": r["bilan"]}
    # 0.1.8 : l'avancement a été tenu jusqu'au bout, puis rendu
    assert t.suppression == {"en_cours": False, "dossier": "Pellicule/2020", "fait": 3, "total": 3, "etape": "immich"}
    # Les originaux passés sont partis, avec leur fichier d'accompagnement
    assert not (dossier / "IMG_0001.jpg").exists() and not (dossier / "IMG_0001.jpg.xmp").exists()
    assert not (photos / "Pellicule/2020/2020-06-10/IMG_0003.jpg").exists()
    # Le fichier qu'Immich ne connaissait pas est toujours là, et son dossier aussi
    assert (dossier / "pas-dans-immich.jpg").is_file()
    # Hors du dossier demandé : rien n'a bougé
    assert (photos / "Albums/Voyages/Italie 2019/DSC_1.jpg").is_file() and (photos / "Scans/Boîte 1/scan1.jpg").is_file()
    # Dans Immich : les anciennes photos du dossier sont retirées, les copies sont là, les autres anciennes aussi
    assert ids["fete1"] not in im.photos and ids["fete2"] not in im.photos and ids["italie"] in im.photos
    neufs = [l["nouveau_id"] for l in t.base.tous("SELECT nouveau_id FROM photos WHERE etat = 'supprimee'")]
    assert len(neufs) == 3 and all(n in im.photos for n in neufs)
    assert {f["person"]["id"] for f in im.visages[neufs[0]] if f.get("person")} <= {"pers-a", "pers-b"}
    with pytest.raises(Refus):                                         # une seconde fois : plus rien à faire
        t.supprimer("Pellicule/2020")
    # 0.1.7 : le bilan dit que c'est fini, et le dossier ne reste pas coché
    b = t.bilan("Pellicule/2020")
    assert b["termine"] and b["supprimes"] == 3 and not b["supprimable"] and b["phrase"].startswith("Terminé")
    assert "1 fichier(s) qu'Immich ne connaît pas" in b["phrase"]
    t.arbre()
    assert t.a_migrer() == []


def test_une_copie_abimee_bloque_la_suppression(monde):
    t, im, ids, photos = monde
    im.abimer.add("DSC_1.jpg")
    t.regler_dossier("Albums", coche=True)
    t.migrer()
    b = t.bilan("Albums")
    assert not b["supprimable"] and b["ecarts"][0]["sorte"] == "empreinte" and b["ecarts"][0]["bloquant"]
    with pytest.raises(Refus, match="ne s'accepte pas"):
        t.accepter(ids["italie"])
    with pytest.raises(Refus):
        t.supprimer("Albums")
    assert (photos / "Albums/Voyages/Italie 2019/DSC_1.jpg").is_file() and ids["italie"] in im.photos


def test_fichier_change_ou_copie_disparue_entre_le_bilan_et_le_clic(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    neuf = {l["rel"].rsplit("/", 1)[-1]: l["nouveau_id"] for l in t.base.tous("SELECT rel, nouveau_id FROM photos")}
    (photos / "Pellicule/2020/2020-06-10/IMG_0003.jpg").write_bytes(b"retouchee depuis")      # l'original a changé
    del im.photos[neuf["IMG_0002.jpg"]]                                                         # la copie a disparu d'Immich
    r = t.supprimer("Pellicule/2020")
    assert r["supprimes"] == 1 and r["gardes"] == 2
    assert (photos / "Pellicule/2020/2020-06-10/IMG_0003.jpg").is_file()
    assert (photos / "Pellicule/2020/2020-05-01 Fête au jardin/IMG_0002.jpg").is_file() and ids["fete2"] in im.photos


def test_un_visage_perdu_demande_un_accord(monde, monkeypatch):
    t, im, ids, photos = monde
    from app.migrer import immich as client

    def refus(self, *a, **k):
        raise client.ErreurImmich("Immich a refusé la création d'un visage (400).")
    monkeypatch.setattr(client.Immich, "creer_visage", refus)
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    b = t.bilan("Pellicule/2020")
    assert not b["supprimable"] and b["visages"]["perdu"] == 1
    e = b["ecarts"][0]
    assert e["sorte"] == "visage" and not e["bloquant"] and e["personnes"] == ["Personne inventée"]
    t.accepter(e["ancien"])
    assert t.bilan("Pellicule/2020")["supprimable"] and t.supprimer("Pellicule/2020")["supprimes"] == 3


def test_defaire_tant_que_les_originaux_sont_la(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.defaire("Pellicule/2020")["copies_retirees"] == 3
    assert set(etats(t).values()) == {"vue"}
    assert sorted(im.photos) == sorted(ids.values())                   # Immich est revenu à son état de départ
    assert all((photos / l["rel"]).is_file() for l in t.base.tous("SELECT rel FROM photos"))


def test_pas_assez_de_place(monde):
    t, im, ids, photos = monde
    im.libre = 100
    t.regler_dossier("Pellicule/2020", coche=True)
    assert not t.verifier_place(t.a_migrer())["possible"]
    with pytest.raises(Refus, match="place"):
        t.migrer()
    assert ("POST", "/assets") not in im.ecrits


def test_lecture_seule_n_envoie_rien_et_ne_supprime_rien(monde):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    avant = list(im.ecrits)
    t.cfg.lecture_seule = True
    for geste in (t.migrer, lambda: t.supprimer("Pellicule/2020"), lambda: t.defaire("Pellicule/2020")):
        with pytest.raises(Refus, match="lecture seule"):
            geste()
    from app.migrer.immich import LectureSeule
    im2 = t.immich()
    for ecriture in (lambda: im2.retirer(["x"]), lambda: im2.envoyer(photos / "Pense bete/Travaux/note.jpg"),
                     lambda: im2.reaffecter_visage("v", "p"), lambda: im2.ajouter_album("a", ["x"])):
        with pytest.raises(LectureSeule):                              # refusé une seconde fois, au plus près d'Immich
            ecriture()
    assert im.ecrits == avant and (photos / "Pellicule/2020/2020-06-10/IMG_0003.jpg").is_file()
    t.inventaire()                                                     # lire reste permis


# ---------------------------------------------------------------- par l'API

@pytest.fixture()
def client(monde, tmp_path):
    with client_migrer(monde, tmp_path) as c:
        yield c


def test_la_reconnaissance_dit_qui_travaille(monde):
    t, im = monde[0], monde[1]
    avant = list(im.ecrits)
    r = t.reconnaissance(repond=lambda u: True)
    assert r["lisible"] and r["active"] and r["utilisee"] == 0 and r["sur_pc"]
    assert [a["nas"] for a in r["adresses"]] == [False, True]
    assert {"nom": "Lecture du texte (OCR)", "attente": 99, "en_cours": 1} in r["files"]
    r = t.reconnaissance(repond=lambda u: "pc-invente" not in u)                # PC éteint : Immich retombe sur le NAS
    assert r["utilisee"] == 1 and not r["sur_pc"]
    r = t.reconnaissance(repond=lambda u: False)
    assert r["utilisee"] is None and not r["sur_pc"]
    im.reconnaissance = None                                                    # clé sans le droit de lire les réglages
    r = t.reconnaissance(repond=lambda u: True)
    assert not r["lisible"] and "systemConfig.read" in r["raison"] and r["files"]
    assert im.ecrits == avant                                                   # rien n'est écrit dans Immich


def test_tout_est_ferme_sans_session(client):
    for chemin in ("/api/migrer/arbre", "/api/migrer/bilan", "/api/migrer/connexions", "/api/migrer/lot", "/api/migrer/reconnaissance", "/api/migrer/suppression"):
        assert client.get(chemin).status_code == 401, chemin
    for chemin in ("/api/migrer/inventaire", "/api/migrer/dossier", "/api/migrer/migrer", "/api/migrer/supprimer", "/api/migrer/defaire", "/api/migrer/accepter"):
        assert client.post(chemin, json={}).status_code == 401, chemin
    assert client.get("/health").json()["ok"] and client.post("/api/connexion", json={"mot_de_passe": "non"}).status_code == 401


def test_parcours_par_l_api(client):
    import time
    t, im, ids, photos = client.monde
    assert client.post("/api/connexion", json={"mot_de_passe": MDP_CN}).status_code == 200
    assert client.post("/api/migrer/migrer", json={"dossiers": []}).status_code == 422  # rien de coché
    assert client.post("/api/migrer/migrer").status_code == 422                      # 0.9.3 : la liste affichée est obligatoire
    a = client.post("/api/migrer/dossier", json={"chemin": "Pense bete", "coche": True}).json()
    assert a["noeuds"]["Pense bete/Travaux"]["coche"] and a["noeuds"]["Pense bete/Travaux"]["album"] == "Pense bete – Travaux"
    client.post("/api/migrer/dossier", json={"chemin": "Pense bete/Travaux", "album": "Travaux maison"})
    lot = client.get("/api/migrer/lot").json()
    assert lot["possible"]
    assert client.post("/api/migrer/migrer", json={"dossiers": lot["dossiers"]}).status_code == 200
    for _ in range(100):
        if not client.get("/api/migrer/arbre").json()["tache"]["en_cours"]:
            break
        time.sleep(0.05)
    b = client.get("/api/migrer/bilan", params={"chemin": "Pense bete"}).json()
    assert b["supprimable"] and b["a_supprimer"] == 1
    assert any(x["nom"] == "Travaux maison" for x in im.albums.values())
    # Un clic sur un écran périmé (mauvais nombre) ne supprime rien
    assert client.post("/api/migrer/supprimer", json={"chemin": "Pense bete", "nombre": 5}).status_code == 409
    assert (photos / "Pense bete/Travaux/note.jpg").is_file()
    r = client.post("/api/migrer/supprimer", json={"chemin": "Pense bete", "nombre": 1}).json()
    assert r["supprimes"] == 1 and not (photos / "Pense bete/Travaux/note.jpg").exists()
    c = client.get("/api/migrer/connexions").json()
    assert "immich" not in c and c["dossier"]["inscriptible"]          # 0.10.0 : partie « immich » retirée and c["dossier"]["exclus"] == ["Scans"]
    assert client.get("/api/migrer/bilan", params={"chemin": "../.."}).json()["fichiers"] == 0


# ---------------------------------------------------------------- 0.6.0 / 0.7.0 : variables communes de la maison

MDP_COMMUN = "mot-de-passe-commun"


def _charger(monkeypatch, **variables):
    from app.config import charger
    monkeypatch.setenv("TRANSHUMANCE_IMMICH_CLE", "cle-essai")
    monkeypatch.setenv("TRANSHUMANCE_RACINE_IMMICH", "/racine-essai")
    for nom, valeur in variables.items():
        monkeypatch.setenv(nom, valeur)
    return charger()


# ---------------------------------------------------------------- 0.7.1 (audit du 17/11/2026)

def test_071_un_dossier_ne_designe_pas_ses_voisins(tmp_path):
    """« _ » n'est plus un joker et la casse compte : Voyage_2019 ne prend ni « Voyage 2019 » ni « voyage_2019 »."""
    photos = tmp_path / "photos"
    im = FauxImmich(photos)
    for rel in ("Voyage_2019/a/1.jpg", "Voyage 2019/a/2.jpg", "voyage_2019/b/3.jpg", "VoyageX2019/c/4.jpg"):
        im.externe(poser(photos, rel))
    cfg = Config(password=MDP, immich_url="http://immich", immich_cle=CLE, photos=photos, racine_immich=RACINE,
                 data=tmp_path / "data", static=tmp_path / "static", attente_connexion=False, attente_files=0)
    t = Transhumance(cfg, Base(cfg.data / "t.db"), im.transport())
    t.inventaire()
    assert [l["rel"] for l in t._photos_sous("Voyage_2019")] == ["Voyage_2019/a/1.jpg"]


def test_071_xmp_partage_garde(monde):
    """« IMG_0002.xmp » sert aussi à un autre IMG_0002.* : il reste quand IMG_0002.jpg part."""
    t, im, ids, photos = monde
    dossier = photos / "Pellicule/2020/2020-05-01 Fête au jardin"
    (dossier / "IMG_0002.xmp").write_bytes(b"<x/>")
    (dossier / "IMG_0002.png").write_bytes(b"autre")
    assert Transhumance._accompagnement_propre(dossier / "IMG_0002.jpg") is None
    (dossier / "IMG_0002.png").unlink()
    assert Transhumance._accompagnement_propre(dossier / "IMG_0002.jpg") == dossier / "IMG_0002.xmp"


def test_071_retrait_d_immich_fait_meme_si_la_boucle_s_arrete(monde, monkeypatch):
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    vrai = t._fichier
    vus = []

    def fichier(rel):
        vus.append(rel)
        if len(vus) == 2:
            raise OSError("partage déconnecté")
        return vrai(rel)
    monkeypatch.setattr(t, "_fichier", fichier)
    with pytest.raises(OSError):
        t.supprimer("Pellicule/2020")
    supprimees = t.base.tous("SELECT ancien_id FROM photos WHERE etat = 'supprimee'")
    assert len(supprimees) == 1 and supprimees[0]["ancien_id"] not in im.photos    # l'ancienne est bien retirée


def test_073_un_fichier_refuse_ne_bloque_pas_le_lot(monde):
    t, im, ids, photos = monde
    im.refuser.add("IMG_0001.jpg")
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    e = etats(t)
    assert e["IMG_0001.jpg"] == "ecart" and e["IMG_0002.jpg"] == "prete" and e["IMG_0003.jpg"] == "prete"
    # 0.9.6 : le fichier refusé ne s'accepte pas, mais il ne bloque plus le dossier (constaté le 23/11/2026)
    b = t.bilan("Pellicule/2020")
    assert b["supprimable"] and b["refuses"] == 1 and b["a_supprimer"] == 2
    ec = next(x for x in b["ecarts"] if x["sorte"] == "refuse")
    assert ec["bloquant"] and ec["reste"] and "n'empêche pas" in ec["phrase"]
    assert "laissé(s) dans le dossier (refusés par Immich" in b["phrase"]          # 0.10.0 : phrase élargie (sans image, MP4 impossible)


def test_096_un_dossier_avec_un_fichier_refuse_se_supprime_et_le_fichier_reste(monde):
    """0.9.6 : un fichier refusé par Immich et des photos prêtes : le dossier est supprimable ; les photos prêtes sont
    supprimées, le fichier refusé reste dans le dossier, le dossier est « terminé » et n'a plus de case."""
    t, im, ids, photos = monde
    im.refuser.add("IMG_0001.jpg")
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    with pytest.raises(Exception):
        t.accepter(next(l["ancien_id"] for l in t.base.tous("SELECT ancien_id, rel FROM photos") if l["rel"].endswith("IMG_0001.jpg")))
    r = t.supprimer("Pellicule/2020")
    assert r["supprimes"] == 2
    e = etats(t)
    assert e["IMG_0001.jpg"] == "ecart" and e["IMG_0002.jpg"] == e["IMG_0003.jpg"] == "supprimee"
    restants = {p.name for p in photos.rglob("*.jpg")}
    assert "IMG_0001.jpg" in restants and not {"IMG_0002.jpg", "IMG_0003.jpg"} & restants
    b = t.bilan("Pellicule/2020")
    assert b["termine"] and "laissé(s) dans le dossier (refusés par Immich" in b["phrase"]   # 0.10.0 : phrase élargie
    dossier = t.base.un("SELECT dossier FROM photos WHERE rel LIKE ?", ("%IMG_0001.jpg",))["dossier"]
    assert dossier in t._finis()                                   # plus de case pour ce dossier


def test_096_un_autre_ecart_bloquant_bloque_toujours(monde):
    """0.9.6 : empreinte, copie absente et fichier introuvable bloquent toujours le dossier."""
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    l = next(l for l in t.base.tous("SELECT ancien_id, rel FROM photos") if l["rel"].endswith("IMG_0002.jpg"))
    for sorte in ("empreinte", "copie_absente", "introuvable"):
        t._etat(l["ancien_id"], "ecart", [sorte])
        assert not t.bilan("Pellicule/2020")["supprimable"], sorte


# ------------------------------------------------------------------ 0.9.3 : rien ne part sans être coché
def test_093_faire_passer_refuse_une_liste_perimee(client):
    """L'écran redonne la liste qu'il montrait : si une case a changé entre-temps, rien ne part."""
    t, im, ids, photos = client.monde
    assert client.post("/api/connexion", json={"mot_de_passe": MDP_CN}).status_code == 200
    client.post("/api/migrer/dossier", json={"chemin": "Pellicule", "coche": True})
    vue = client.get("/api/migrer/lot").json()["dossiers"]
    assert any(d.startswith("Pellicule/2020") for d in vue)
    client.post("/api/migrer/dossier", json={"chemin": "Pellicule/2020", "coche": False})  # décoché après l'affichage
    avant = list(im.ecrits)
    r = client.post("/api/migrer/migrer", json={"dossiers": vue})
    assert r.status_code == 409 and "ont changé" in r.json()["detail"]
    assert im.ecrits == avant and not t.verrou_lot.locked() and not t.tache["en_cours"]


def test_093_un_seul_lot_a_la_fois_et_cases_figees_pendant_un_lot(client):
    t, im, ids, photos = client.monde
    assert client.post("/api/connexion", json={"mot_de_passe": MDP_CN}).status_code == 200
    client.post("/api/migrer/dossier", json={"chemin": "Pense bete", "coche": True})
    lot = client.get("/api/migrer/lot").json()["dossiers"]
    assert t.verrou_lot.acquire(blocking=False)                                   # un passage automatique tourne
    try:
        assert client.post("/api/migrer/migrer", json={"dossiers": lot}).status_code == 409
        assert client.post("/api/migrer/dossier", json={"chemin": "Pense bete", "coche": False}).status_code == 409
        with pytest.raises(Refus):
            t.migrer(["Pense bete/Travaux"])
    finally:
        t.verrou_lot.release()
    assert client.get("/api/migrer/arbre").json()["noeuds"]["Pense bete/Travaux"]["coche"]   # rien n'a changé
    assert client.post("/api/migrer/dossier", json={"chemin": "Pense bete", "coche": False}).status_code == 200


def test_093_le_lot_fait_passer_exactement_la_liste_verifiee(monde):
    """Les dossiers donnés passent, et eux seuls ; une case décochée pendant ce temps ne change pas la liste figée."""
    t, im, ids, photos = monde
    t.regler_dossier("Pellicule/2020/2020-06-10", coche=True)
    t.migrer(["Pellicule/2020/2020-06-10"])
    assert t.base.un("SELECT etat FROM photos WHERE rel = ?", ("Pellicule/2020/2020-06-10/IMG_0003.jpg",))["etat"] == "prete"
    assert t.base.un("SELECT etat FROM photos WHERE rel = ?", ("Pellicule/2020/2020-05-01 Fête au jardin/IMG_0002.jpg",))["etat"] == "vue"
    assert not t.verrou_lot.locked()


# ------------------------------------------------------------------ 0.9.7 : la taille montrée est ce qui reste sur le NAS
def test_097_l_arbre_compte_ce_qui_reste_sur_le_nas(monde):
    """Vu le 24/11/2026 : « Photos » montrait encore 219,3 Go après la suppression de presque toute la Pellicule.
    Les comptes de l'arbre gardaient les originaux supprimés ; `restants` et `poids_restant` ne les comptent plus,
    jusqu'à la racine. `photos`, `videos` et `poids` restent le total de départ (l'avancement s'en sert)."""
    t, im, ids, photos = monde
    t.base.executer("UPDATE photos SET taille = 1000")
    im.refuser.add("IMG_0001.jpg")
    avant = t.arbre()["noeuds"]
    assert avant["."]["restants"] == avant["."]["photos"] + avant["."]["videos"]
    assert avant["."]["poids_restant"] == avant["."]["poids"]
    t.regler_dossier("Pellicule/2020", coche=True)
    t.migrer()
    assert t.supprimer("Pellicule/2020")["supprimes"] == 2
    n = t.arbre()["noeuds"]
    for c in ("Pellicule/2020", "Pellicule", "."):
        assert n[c]["poids"] == avant[c]["poids"], c                   # le total de départ ne bouge pas
        assert n[c]["restants"] == avant[c]["restants"] - 2, c         # les deux originaux supprimés ne comptent plus
        assert n[c]["poids_restant"] == avant[c]["poids_restant"] - 2000, c
    assert n["Pellicule/2020"]["restants"] == 1                        # le fichier refusé reste dans le dossier
