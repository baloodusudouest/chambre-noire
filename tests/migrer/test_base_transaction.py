"""0.10.2 : une écriture groupée qui échoue est annulée et ne laisse pas la base dans une transaction ouverte.

Avant la 0.10.2, `Base.plusieurs` faisait BEGIN / executemany / COMMIT sans ROLLBACK : si l'executemany
échouait (disque plein, contrainte), la connexion partagée restait dans la transaction ; les écritures suivantes
n'étaient jamais validées et le BEGIN suivant échouait (« cannot start a transaction within a transaction »).
"""
import sqlite3

import pytest

from app.migrer.base import Base


def test_ecriture_groupee_en_echec_annulee(tmp_path):
    base = Base(tmp_path / "t.db")
    base.executer("CREATE TABLE essai(cle TEXT PRIMARY KEY)")
    with pytest.raises(sqlite3.IntegrityError):
        # deuxième ligne en double : l'executemany échoue au milieu du lot
        base.plusieurs("INSERT INTO essai(cle) VALUES (?)", [("a",), ("a",)])
    # la première ligne du lot raté n'a pas été gardée
    assert base.tous("SELECT cle FROM essai") == []
    # une écriture groupée suivante passe et reste écrite, même vue d'une autre connexion
    base.plusieurs("INSERT INTO essai(cle) VALUES (?)", [("b",), ("c",)])
    base.ecrire("essai", 1)
    autre = sqlite3.connect(tmp_path / "t.db")
    try:
        assert [r[0] for r in autre.execute("SELECT cle FROM essai ORDER BY cle")] == ["b", "c"]
    finally:
        autre.close()
