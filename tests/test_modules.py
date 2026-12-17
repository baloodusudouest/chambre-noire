"""1.0.0 (fusion du 17/12/2026) : modules de l'appli et journal commun."""
import sqlite3

from app import modules
from tests.test_api import client, connecter


def test_modules_tranche_4():
    """Tranche 4 : les quatre modules sont actifs ; Migrer peut être coupé ; l'ordre suit le chemin d'une photo."""
    assert [m.id for m in modules.MODULES] == ["numeriser", "dater_pellicule", "dater_scans", "migrer"]
    assert [m["id"] for m in modules.pour_session()] == ["numeriser", "dater_pellicule", "dater_scans", "migrer"]
    assert [m["id"] for m in modules.pour_session({"migrer"})] == ["numeriser", "dater_pellicule", "dater_scans"]
    assert modules.est_actif("dater_scans") and modules.est_actif("migrer")
    assert modules.pour_session()[0]["page"] == "numeriser"


def test_session_donne_les_modules(tmp_path):
    c, _ = client(tmp_path)
    with c:
        connecter(c)
        assert c.get("/api/session").json()["modules"] == modules.pour_session()


def test_journal_commun_colonne_module(tmp_path):
    """Une base 0.12 (journal sans colonne module) reçoit la colonne ; les anciennes lignes sont « numeriser »."""
    from app.attente import Attente
    base = tmp_path / "chambre-noire.db"
    c = sqlite3.connect(base)
    c.executescript("""CREATE TABLE journal (id INTEGER PRIMARY KEY AUTOINCREMENT, quand TEXT NOT NULL,
                       section_id TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL, annule_le TEXT);
                       INSERT INTO journal(quand, section_id, action, details) VALUES ('2026-12-01T10:00:00+01:00','s1','envoi','{}');""")
    c.commit(); c.close()
    a = Attente(tmp_path)
    jid = a.noter("s2", "envoi", {}, module="dater_scans")
    lignes = {l["id"]: l for l in a.journal()}
    assert lignes[1]["module"] == "numeriser" and lignes[jid]["module"] == "dater_scans"
