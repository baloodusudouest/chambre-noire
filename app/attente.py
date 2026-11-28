"""Zone d'attente (étape 2) : chaque prise est envoyée par l'iPhone dès qu'elle est faite, et gardée ici
jusqu'à l'envoi dans Immich. Rien n'entre dans Immich depuis ce module.

- L'identifiant de chaque prise est fixé par l'iPhone : un renvoi (réseau coupé, réponse perdue,
  appli rouverte) retrouve la prise déjà reçue au lieu d'en créer une seconde.
- Les fichiers sont écrits en entier dans un fichier temporaire, puis renommés : une coupure ne laisse
  jamais une image à moitié écrite. La prise n'existe dans la base qu'une fois ses fichiers en place ;
  l'iPhone ne l'efface de sa file qu'après cette réponse (accusé de réception).
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import sqlite3
import threading
import warnings
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MODES = ("rafale", "photo", "page")
TAILLE_MAX = 30 * 1024 * 1024        # par fichier
PIXELS_MAX = 64_000_000              # 0.7.6 (M35) : par image ; une source d'iPhone de 48 Mpx passe
ESPACE_MIN = 1024 ** 3               # 0.7.6 (M33) : moins de 1 Go libre sur le disque : réception refusée
JPEG = b"\xff\xd8\xff"


class ErreurPrise(ValueError):
    pass


class ErreurEspace(Exception):
    """0.7.6 (M33) : disque presque plein. L'iPhone garde la prise et réessaie plus tard (réponse 507)."""


def espace_libre(dossier: Path) -> int:
    return shutil.disk_usage(dossier).free


def verifier_pixels(nom: str, contenu: bytes) -> None:
    """0.7.6 (M35) : lit seulement l'en-tête du JPEG (aucun décodage) et refuse une image trop grande.
    Un en-tête illisible n'est pas refusé ici (même comportement qu'avant)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contenu)) as im:
                largeur, hauteur = im.size
    except Image.DecompressionBombError:
        raise ErreurPrise(f"Image {nom} trop grande.") from None
    except Exception:  # noqa: BLE001 — en-tête illisible : laissé passer
        return
    if largeur * hauteur > PIXELS_MAX:
        raise ErreurPrise(f"Image {nom} trop grande ({largeur} × {hauteur} pixels).")


class Attente:
    def __init__(self, dossier: Path):
        self.dossier = dossier
        (dossier / "attente").mkdir(parents=True, exist_ok=True)
        self._verrou = threading.Lock()
        self._db = sqlite3.connect(dossier / "chambre-noire.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS section (
                id TEXT PRIMARY KEY, mode TEXT NOT NULL, creee_le TEXT NOT NULL,
                statut TEXT NOT NULL DEFAULT 'en_cours');
            CREATE TABLE IF NOT EXISTS prise (
                id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES section(id),
                ordre INTEGER NOT NULL, prise_le TEXT NOT NULL, recue_le TEXT NOT NULL,
                coins TEXT, rotation INTEGER NOT NULL DEFAULT 0, filtre TEXT, intensite INTEGER,
                taille_rendu INTEGER NOT NULL, taille_source INTEGER NOT NULL DEFAULT 0,
                statut TEXT NOT NULL DEFAULT 'attente');
            CREATE TABLE IF NOT EXISTS reglage (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT, quand TEXT NOT NULL, section_id TEXT NOT NULL,
                action TEXT NOT NULL, details TEXT NOT NULL, annule_le TEXT);
        """)
        # 0.4.0 : colonnes de l'envoi (ajoutées à une base 0.2/0.3 existante)
        for table, colonne, defn in (
            ("prise", "asset_id", "TEXT"), ("prise", "erreur", "TEXT"),
            ("section", "annee", "INTEGER"), ("section", "mois", "INTEGER"), ("section", "non_datee", "INTEGER"),
            ("section", "album", "TEXT"), ("section", "tag", "TEXT"), ("section", "etapes", "TEXT"),
            ("section", "progression", "TEXT"), ("section", "erreur", "TEXT"),
            # 0.7.6 (M33) : date de l'envoi dans Immich, et date où ses fichiers ont été effacés de la zone d'attente
            ("prise", "envoyee_le", "TEXT"), ("prise", "purgee_le", "TEXT"),
            # 0.10.0 : recadrage à la revue (numéro du rendu, pour les adresses d'image ; taille reçue de l'iPhone)
            ("prise", "version_rendu", "INTEGER NOT NULL DEFAULT 0"), ("prise", "taille_recue", "INTEGER")):
            if colonne not in [c[1] for c in self._db.execute(f"PRAGMA table_info({table})")]:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {defn}")
        self._db.commit()

    # ------------------------------------------------------------------ réception
    def reprendre_envois_interrompus(self) -> int:
        """0.7.1 : une section restée « envoi » vient d'un redémarrage pendant l'envoi : elle redevient
        « incomplète », donc relançable (les photos déjà envoyées ne sont pas renvoyées)."""
        with self._verrou:
            n = self._db.execute("UPDATE section SET statut='incomplete', progression=NULL, "
                                 "erreur='Envoi interrompu par un redémarrage : relancer' WHERE statut='envoi'").rowcount
            self._db.commit()
        return n

    def recevoir(self, meta: dict, rendu: bytes, source: bytes | None) -> dict:
        pid, sid = str(meta.get("id", "")), str(meta.get("section", ""))
        if not ID.match(pid) or not ID.match(sid):
            raise ErreurPrise("Identifiant de prise ou de section invalide.")
        mode = meta.get("mode")
        if mode not in MODES:
            raise ErreurPrise("Mode inconnu.")
        for nom, contenu in (("rendu", rendu), ("source", source)):
            if contenu is None:
                continue
            if len(contenu) > TAILLE_MAX:
                raise ErreurPrise(f"Fichier {nom} trop lourd.")
            if not contenu.startswith(JPEG):
                raise ErreurPrise(f"Le fichier {nom} n'est pas un JPEG.")
            verifier_pixels(nom, contenu)
        if not rendu:
            raise ErreurPrise("Image rendue absente.")
        with self._verrou:
            deja = self._db.execute("SELECT taille_rendu, taille_recue FROM prise WHERE id=?", (pid,)).fetchone()
            if deja:
                # 0.10.0 : un rendu recadré change de taille ; un renvoi de l'iPhone se compare à la taille reçue
                if (deja["taille_recue"] or deja["taille_rendu"]) != len(rendu):
                    raise ErreurPrise("Cet identifiant de prise est déjà pris par une autre image.")
                return {"ok": True, "id": pid, "deja": True}
            if espace_libre(self.dossier) - len(rendu) - len(source or b"") < ESPACE_MIN:
                raise ErreurEspace("Disque du NAS presque plein (moins de 1 Go libre) : la prise attend sur l'iPhone.")
            dossier = self.dossier / "attente" / sid
            dossier.mkdir(parents=True, exist_ok=True)
            self._ecrire(dossier / f"{pid}-rendu.jpg", rendu)
            if source:
                self._ecrire(dossier / f"{pid}-source.jpg", source)
            maintenant = datetime.now().astimezone().isoformat(timespec="seconds")
            self._db.execute("INSERT OR IGNORE INTO section(id, mode, creee_le) VALUES (?,?,?)", (sid, mode, maintenant))
            self._db.execute(
                "INSERT INTO prise(id, section_id, ordre, prise_le, recue_le, coins, rotation, filtre, intensite,"
                " taille_rendu, taille_source, taille_recue) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, sid, int(meta.get("ordre", 0)), str(meta.get("prise_le") or maintenant), maintenant,
                 json.dumps(meta.get("coins")) if meta.get("coins") is not None else None,
                 int(meta.get("rotation", 0)) % 4, meta.get("filtre"), meta.get("intensite"),
                 len(rendu), len(source or b""), len(rendu)))
            self._db.commit()
        return {"ok": True, "id": pid, "deja": False}

    # ------------------------------------------------------------------ recadrage (0.10.0)
    def recadrer(self, pid: str, coins, rendu: bytes) -> dict | None:
        """Remplace le rendu d'une prise pas encore envoyée par celui refait dans l'iPhone à partir de la source
        et de quatre coins déplacés à la main. La source ne change pas ; la vignette est refaite. Rend
        {id, version_rendu} ou None (prise introuvable, déjà envoyée, ou sans source)."""
        if not ID.match(pid):
            return None
        if (not isinstance(coins, list) or len(coins) != 4 or
                not all(isinstance(c, (list, tuple)) and len(c) == 2 and
                        all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 100_000 for v in c)
                        for c in coins)):
            raise ErreurPrise("Coins illisibles : quatre points [x, y] attendus.")
        if not rendu or len(rendu) > TAILLE_MAX:
            raise ErreurPrise("Image rendue absente ou trop lourde.")
        if not rendu.startswith(JPEG):
            raise ErreurPrise("Le fichier rendu n'est pas un JPEG.")
        verifier_pixels("rendu", rendu)
        with self._verrou:
            ligne = self._db.execute("SELECT section_id, statut, taille_source, version_rendu FROM prise WHERE id=?", (pid,)).fetchone()
            if not ligne or ligne["statut"] != "attente" or not ligne["taille_source"]:
                return None
            dossier = self.dossier / "attente" / ligne["section_id"]
            if not (dossier / f"{pid}-source.jpg").is_file():
                return None
            self._ecrire(dossier / f"{pid}-rendu.jpg", rendu)
            (dossier / f"{pid}-vignette.jpg").unlink(missing_ok=True)
            version = int(ligne["version_rendu"] or 0) + 1
            self._db.execute("UPDATE prise SET coins=?, taille_rendu=?, version_rendu=?, erreur=NULL WHERE id=?",
                             (json.dumps([[round(float(x), 1), round(float(y), 1)] for x, y in coins]), len(rendu), version, pid))
            self._db.commit()
            sid = ligne["section_id"]
        self.noter(sid, "recadrage", {"prise": pid, "version": version})
        return {"id": pid, "version_rendu": version}

    @staticmethod
    def _ecrire(chemin: Path, contenu: bytes) -> None:
        tmp = chemin.with_suffix(".part")
        with open(tmp, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, chemin)

    # ------------------------------------------------------------------ lecture
    def sections(self) -> list[dict]:
        """Sections à traiter : prises encore en attente, envoi en cours ou envoi incomplet."""
        lignes = self._db.execute("""
            SELECT s.id, s.mode, s.creee_le, s.statut, s.album, s.tag, s.progression, s.erreur, s.etapes,
                   SUM(p.statut = 'attente') AS prises, SUM(p.statut = 'envoyee') AS envoyees,
                   SUM(p.erreur IS NOT NULL AND p.statut = 'attente') AS en_erreur, MAX(p.recue_le) AS derniere
            FROM section s JOIN prise p ON p.section_id = s.id
            GROUP BY s.id HAVING prises > 0 OR s.statut IN ('envoi', 'incomplete')
            ORDER BY s.creee_le DESC""").fetchall()
        sortie = []
        for l in lignes:
            d = dict(l)
            d["etapes"] = json.loads(d["etapes"]) if d["etapes"] else []
            sortie.append(d)
        return sortie

    def section(self, sid: str) -> dict | None:
        l = self._db.execute("SELECT * FROM section WHERE id=?", (sid,)).fetchone()
        return dict(l) if l else None

    def prises_a_envoyer(self, sid: str) -> list[dict]:
        lignes = self._db.execute(
            "SELECT * FROM prise WHERE section_id=? AND statut IN ('attente', 'envoyee') ORDER BY ordre, prise_le",
            (sid,)).fetchall()
        return [dict(l) for l in lignes]

    def maj_section(self, sid: str, **champs) -> None:
        if "etapes" in champs and not isinstance(champs["etapes"], (str, type(None))):
            champs["etapes"] = json.dumps(champs["etapes"])
        cles = ", ".join(f"{k}=?" for k in champs)
        with self._verrou:
            self._db.execute(f"UPDATE section SET {cles} WHERE id=?", (*champs.values(), sid))
            self._db.commit()

    def maj_prise(self, pid: str, **champs) -> None:
        cles = ", ".join(f"{k}=?" for k in champs)
        with self._verrou:
            self._db.execute(f"UPDATE prise SET {cles} WHERE id=?", (*champs.values(), pid))
            self._db.commit()

    def tourner(self, pid: str, rotation: int) -> bool:
        with self._verrou:
            n = self._db.execute("UPDATE prise SET rotation=? WHERE id=? AND statut='attente'", (int(rotation) % 4, pid)).rowcount
            self._db.commit()
        return n > 0

    def envoyees(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM prise WHERE statut='envoyee'").fetchone()[0]

    # ------------------------------------------------------------------ réglages (écran Réglages)
    def reglage(self, cle: str) -> str | None:
        l = self._db.execute("SELECT valeur FROM reglage WHERE cle=?", (cle,)).fetchone()
        return l["valeur"] if l else None

    def regler(self, cle: str, valeur: str) -> None:
        with self._verrou:
            self._db.execute("INSERT INTO reglage(cle, valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                             (cle, valeur))
            self._db.commit()

    # ------------------------------------------------------------------ journal des écritures
    def noter(self, sid: str, action: str, details: dict) -> int:
        quand = datetime.now().astimezone().isoformat(timespec="seconds")
        with self._verrou:
            c = self._db.execute("INSERT INTO journal(quand, section_id, action, details) VALUES (?,?,?,?)",
                                 (quand, sid, action, json.dumps(details, ensure_ascii=False)))
            self._db.commit()
            return c.lastrowid

    def journal(self, limite: int = 50) -> list[dict]:
        lignes = self._db.execute("SELECT * FROM journal ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
        return [dict(l, details=json.loads(l["details"])) for l in lignes]

    def entree(self, jid: int) -> dict | None:
        l = self._db.execute("SELECT * FROM journal WHERE id=?", (jid,)).fetchone()
        return dict(l, details=json.loads(l["details"])) if l else None

    def marquer_annule(self, jid: int) -> None:
        quand = datetime.now().astimezone().isoformat(timespec="seconds")
        with self._verrou:
            self._db.execute("UPDATE journal SET annule_le=? WHERE id=?", (quand, jid))
            self._db.commit()

    def prises(self, section: str) -> list[dict]:
        lignes = self._db.execute(
            "SELECT id, ordre, prise_le, rotation, filtre, intensite, coins, taille_rendu, taille_source, version_rendu, erreur"
            " FROM prise WHERE section_id=? AND statut='attente' ORDER BY ordre, prise_le", (section,)).fetchall()
        prises = []
        for l in lignes:
            d = dict(l)
            try:
                d["coins"] = json.loads(d["coins"]) if d["coins"] else None
            except ValueError:
                d["coins"] = None
            prises.append(d)
        return prises

    def fichier(self, pid: str, quoi: str = "rendu") -> Path | None:
        if not ID.match(pid) or quoi not in ("rendu", "source"):
            return None
        ligne = self._db.execute("SELECT section_id FROM prise WHERE id=?", (pid,)).fetchone()
        if not ligne:
            return None
        chemin = self.dossier / "attente" / ligne["section_id"] / f"{pid}-{quoi}.jpg"
        return chemin if chemin.is_file() else None

    def vignette(self, pid: str, cote: int = 480) -> Path | None:
        """0.5.1 : petite image pour la revue (la grille chargeait les rendus de 4000 px, que Safari sur iPhone
        n'arrive pas toujours à afficher en nombre). Faite une fois, gardée à côté du rendu."""
        rendu = self.fichier(pid, "rendu")
        if not rendu:
            return None
        chemin = rendu.with_name(f"{pid}-vignette.jpg")
        if not chemin.is_file():
            import io
            from PIL import Image
            with Image.open(rendu) as im:
                im.draft("RGB", (cote, cote))          # décodage réduit : rapide, peu de mémoire
                im = im.convert("RGB")
                im.thumbnail((cote, cote))
                tampon = io.BytesIO()
                im.save(tampon, "JPEG", quality=80)
            self._ecrire(chemin, tampon.getvalue())
        return chemin

    def en_attente(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM prise WHERE statut='attente'").fetchone()[0]

    # ------------------------------------------------------------------ purge (0.7.6, M33)
    def purger(self, jours: int, maintenant: datetime | None = None) -> int:
        """Efface de la zone d'attente les fichiers des prises envoyées dans Immich depuis plus de « jours » jours.
        La ligne de la prise reste (journal, Annuler) ; seuls ses fichiers partent. Rend le nombre de prises purgées."""
        limite = ((maintenant or datetime.now().astimezone()) - timedelta(days=int(jours))).isoformat(timespec="seconds")
        with self._verrou:
            lignes = self._db.execute(
                "SELECT id, section_id FROM prise WHERE statut='envoyee' AND purgee_le IS NULL"
                " AND COALESCE(envoyee_le, recue_le) < ?", (limite,)).fetchall()
            quand = datetime.now().astimezone().isoformat(timespec="seconds")
            for l in lignes:
                dossier = self.dossier / "attente" / l["section_id"]
                for quoi in ("rendu", "source", "vignette"):
                    (dossier / f"{l['id']}-{quoi}.jpg").unlink(missing_ok=True)
                self._db.execute("UPDATE prise SET purgee_le=? WHERE id=?", (quand, l["id"]))
                try:
                    dossier.rmdir()                    # seulement s'il est vide
                except OSError:
                    pass
            self._db.commit()
        return len(lignes)

    # ------------------------------------------------------------------ abandon (avant tout envoi)
    def retirer(self, pid: str) -> bool:
        with self._verrou:
            ligne = self._db.execute("SELECT section_id, statut FROM prise WHERE id=?", (pid,)).fetchone()
            if not ligne or ligne["statut"] != "attente":
                return False
            for quoi in ("rendu", "source", "vignette"):
                (self.dossier / "attente" / ligne["section_id"] / f"{pid}-{quoi}.jpg").unlink(missing_ok=True)
            self._db.execute("DELETE FROM prise WHERE id=?", (pid,))
            self._db.commit()
            return True
