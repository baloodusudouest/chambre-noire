"""Recherche `POST /api/search/metadata` du faux Immich, d'après le vrai (Immich 3.4.3 et 4.0.0, `search.dto.ts`).

Comme le vrai : dès qu'une requête contient `filter`, `orderBy` ou `cursor`, un champ à plat déconseillé donne
400 ; `filter` n'accepte que ses champs connus ; la réponse porte `nextCursor` (nul à la dernière page).
Le curseur est ici un simple décalage, opaque pour l'appli. Jamais essayé contre le vrai Immich.
"""
from __future__ import annotations

NOUVELLE_FORME = ("filter", "orderBy", "cursor")
# Champs non déconseillés, qui restent à côté de `filter`
AUTORISES_A_COTE = {"filter", "orderBy", "cursor", "size", "withExif", "withPeople", "withStacked"}
CHAMPS_FILTRE = {"libraryId", "type", "trashedAt", "personIds", "tagIds", "albumIds", "takenAt", "hasAlbums"}


class Refus(Exception):
    pass


def valider(corps: dict) -> None:
    if any(c in corps for c in NOUVELLE_FORME):
        for cle in corps:
            if cle not in AUTORISES_A_COTE:
                raise Refus(f"Deprecated field {cle} cannot be combined with filter/orderBy/cursor")
    f = corps.get("filter")
    if f is not None:
        inconnus = set(f) - CHAMPS_FILTRE
        if inconnus:
            raise Refus(f"Unrecognized key(s) in filter: {sorted(inconnus)}")
    taille = corps.get("size", 250)
    if not 1 <= taille <= 1000:
        raise Refus("size must be between 1 and 1000")


def ids_filtres(f: dict | None, elements: list[dict], *, bibliotheque=lambda e: e.get("libraryId"),
                corbeille=lambda e: e.get("corbeille"), type_=lambda e: e.get("type"),
                tags=lambda e: set(e.get("tags", ())), albums=lambda e: set(e.get("albums", ())),
                personnes=lambda e: set(e.get("personnes", ()))) -> list[dict]:
    """Applique `filter` (eq / any / all) à une liste d'éléments ; `trashedAt: {eq: null}` = hors corbeille."""
    f = f or {}
    sortie = []
    for e in elements:
        if "libraryId" in f and bibliotheque(e) != f["libraryId"].get("eq"):
            continue
        if "type" in f and type_(e) not in (None, f["type"].get("eq")):
            continue
        if "trashedAt" in f and f["trashedAt"].get("eq", 0) is None and corbeille(e):
            continue
        ok = True
        for cle, lire in (("tagIds", tags), ("albumIds", albums), ("personIds", personnes)):
            if cle in f:
                voulus = set(f[cle].get("any") or f[cle].get("all") or ())
                if "all" in f[cle] and not voulus <= lire(e):
                    ok = False
                if "any" in f[cle] and not (voulus & lire(e)):
                    ok = False
        if ok:
            sortie.append(e)
    return sortie


def page(corps: dict, elements: list, taille_max: int | None = None) -> dict:
    """Une page de réponse : `{"assets": {"count", "items", "nextCursor"}}` ; ni `page` ni `nextPage`."""
    taille = min(corps.get("size", 250), taille_max or 1000)
    debut = int(corps["cursor"].removeprefix("curseur-")) if corps.get("cursor") else 0
    tranche = elements[debut: debut + taille]
    suivant = f"curseur-{debut + taille}" if debut + taille < len(elements) else None
    return {"assets": {"count": len(tranche), "items": tranche, "nextCursor": suivant}}
