"""File de rendu du NAS (0.11.0) : chaque prise reçue avec son original et ses coins (sans rendu) est redressée et
filtrée ici, une à la fois, dans un fil à part. Au démarrage, les prises restées sans rendu (redémarrage pendant
le travail) sont reprises. Tâche « rendu » suivie dans /health (à la demande)."""
from __future__ import annotations

import logging
import threading

from . import maison
from .attente import Attente
from .rendu import ErreurRendu, rendre

TACHE_RENDU = "rendu"
journal = logging.getLogger("chambre-noire.rendu")


class Rendeur:
    def __init__(self, attente: Attente):
        self.attente = attente
        self._reveil = threading.Event()
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self.faits = 0

    def demarrer(self) -> None:
        if self._fil and self._fil.is_alive():
            return
        self._arret.clear()
        self._fil = threading.Thread(target=self._boucle, name="rendu", daemon=True)
        self._fil.start()
        self.signaler()

    def arreter(self) -> None:
        self._arret.set()
        self._reveil.set()

    def signaler(self) -> None:
        """Une prise à rendre vient d'arriver."""
        self._reveil.set()

    def rendre_une(self, pid: str) -> bool:
        """Rend une prise maintenant (dans le fil appelant). Vrai si un rendu a été écrit."""
        info = self.attente.pour_rendu(pid)
        if not info:
            return False
        try:
            contenu = rendre(info["source"].read_bytes(), info["coins"], info["filtre"], info["intensite"])
        except (ErreurRendu, OSError, ValueError) as e:
            self.attente.rendu_rate(pid, f"Rendu impossible sur le NAS : {e}")
            journal.warning("rendu de %s impossible : %s", pid, e)
            return False
        ok = self.attente.poser_rendu(pid, contenu, info["version_rendu"])
        if ok:
            self.faits += 1
        return ok

    def _boucle(self) -> None:
        while not self._arret.is_set():
            self._reveil.wait(timeout=60)
            self._reveil.clear()
            if self._arret.is_set():
                break
            pids = self.attente.a_rendre()
            if not pids:
                continue
            try:
                with maison.TACHES.tour(TACHE_RENDU):
                    for pid in pids:
                        if self._arret.is_set():
                            break
                        self.rendre_une(pid)
            except Exception:                             # noqa: BLE001 — le fil ne doit jamais mourir
                journal.exception("file de rendu")
            if self.attente.a_rendre():                   # arrivées pendant le tour
                self._reveil.set()

    def attendre_vide(self, delai: float = 30.0) -> bool:
        """Tests : attend que plus aucune prise ne soit à rendre."""
        import time
        fin = time.time() + delai
        while time.time() < fin:
            if not self.attente.a_rendre():
                return True
            time.sleep(0.05)
        return False
