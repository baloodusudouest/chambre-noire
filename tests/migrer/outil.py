"""Client de test du module Migrer dans Chambre noire 1.0.0 (tranche 4).

`client_migrer(monde, dossier)` démarre Chambre noire (cycle complet, comme `TestClient(main.app)` le faisait pour
Transhumance) avec le `Transhumance` déjà préparé par le test (faux Immich, dossier de photos inventé), sans
boucle automatique, sans encodeur du NAS, sans relecture de Dater › Scans et sans reprise d'une ancienne base.
Le mot de passe est celui de Chambre noire (`MDP_CN`) : Migrer n'a plus de session à lui.
"""
from __future__ import annotations

import importlib
from contextlib import contextmanager
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app import config as config_mod
from tests.faux_immich import FauxImmich as FauxImmichCN

MDP_CN = "mot-de-passe-chambre-noire"


@contextmanager
def client_migrer(monde, dossier: Path, coupe: bool = False, reprise_de: Path | None = None):
    """`reprise_de` : au lieu du Transhumance du test, laisser Chambre noire reprendre l'ancien dossier donné."""
    from app import main
    importlib.reload(main)
    t = monde[0]
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    main.ETAT.clear()
    main.ETAT["cfg"] = config_mod.Config(password=MDP_CN, data=dossier, static=dossier / "static",
                                         immich_url="http://immich", immich_cle="cle-de-test", ml_url="http://ml",
                                         attente_connexion=False)
    main.ETAT["transport"] = httpx.MockTransport(FauxImmichCN())
    main.ETAT.update(synchro_auto=False, boucle_auto=False, encodeur_nas=False,
                     import_millesime=dossier / "pas-de-millesime", import_ephemeride=dossier / "pas-d-ephemeride",
                     import_transhumance=dossier / "pas-de-transhumance", migrer_t=t, migrer_cfg=t.cfg)
    if reprise_de is not None:
        import dataclasses
        main.ETAT.pop("migrer_t")
        main.ETAT.update(import_transhumance=Path(reprise_de), migrer_transport=monde[1].transport(),
                         migrer_cfg=dataclasses.replace(t.cfg, data=dossier / "migrer"))
    with TestClient(main.app) as c:
        if coupe:
            main.ETAT["attente"].regler("migrer_coupe", "oui")
        c.monde = monde
        c.main = main
        yield c
    main.ETAT.clear()


class PasserelleClient(httpx.BaseTransport):
    """Fait passer les requêtes d'un `httpx.Client` (l'encodeur du PC) par le client de test.

    Starlette 1.x prend `httpx2` pour son client de test quand il est installé : son transport rend des réponses
    que `httpx` refuse. La passerelle rejoue chaque requête par le client de test et rend une réponse `httpx`."""

    def __init__(self, client: TestClient):
        self.client = client

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        r = self.client.request(request.method, str(request.url), content=request.read(),
                                headers={k: v for k, v in request.headers.items() if k.lower() != "content-length"})
        entetes = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length")}
        return httpx.Response(r.status_code, headers=entetes, content=r.content, request=request)
