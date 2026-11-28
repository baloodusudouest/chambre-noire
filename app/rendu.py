"""Rendu d'une prise sur le NAS (0.11.0) : redressement de perspective depuis l'image d'origine et les quatre coins,
puis filtre de restauration, en JPEG. Remplace le rendu fait dans l'iPhone (décision de Julien du 28/11/2026 :
la web-app de l'iPhone manquait de mémoire et chauffait). Pillow seul, aucune autre dépendance.

Même recette que l'ancien rendu de l'iPhone (frontend 0.10.x, rendu.js, repris de Scan Immich v3.9) :
- taille du tirage redressé = plus grands côtés opposés du quadrilatère, ramenée à TAILLE_MAX au plus ;
- niveaux automatiques par canal (centiles 0,5 % et 99,5 %), courbe tonale, saturation, vignettage, grain ;
- mélange avec l'image redressée selon l'intensité (0 à 100).
Aspect très proche de l'ancien rendu, pas identique au pixel près (grain et vignettage approchés).
"""
from __future__ import annotations

import io
import math

from PIL import Image, ImageChops, ImageEnhance

TAILLE_MAX = 4000
QUALITE = 92

# paramètres des filtres (rendu.js : P)
FILTRES = {
    "restore":   {"contrast": 0.15, "lift": 0.00, "roll": 1.00, "sat": 1.12, "grain": 0, "vig": 0.00, "stretch": 1.0},
    "authentic": {"contrast": 0.30, "lift": 0.07, "roll": 0.90, "sat": 0.80, "grain": 9, "vig": 0.28, "stretch": 0.6},
    "bw":        {"contrast": 0.45, "lift": 0.03, "roll": 0.96, "sat": 0.0,  "grain": 7, "vig": 0.20, "stretch": 1.0},
    "sepia":     {"contrast": 0.30, "lift": 0.05, "roll": 0.93, "sat": 0.0,  "grain": 6, "vig": 0.22, "stretch": 1.0},
}


class ErreurRendu(Exception):
    """Image d'origine illisible ou coins inutilisables."""


# ------------------------------------------------------------------ redressement

def _resoudre(a: list[list[float]], b: list[float]) -> list[float]:
    """Système linéaire 8×8 par élimination de Gauss avec pivot partiel."""
    n = len(b)
    m = [ligne[:] + [b[i]] for i, ligne in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ErreurRendu("Coins alignés : impossible de redresser.")
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                if f:
                    for c in range(col, n + 1):
                        m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def coefficients(sortie: list[tuple[float, float]], entree: list[tuple[float, float]]) -> list[float]:
    """Coefficients PERSPECTIVE de Pillow : pour chaque point (x, y) de la sortie, le point de l'entrée
    ((a x + b y + c) / (g x + h y + 1), (d x + e y + f) / (g x + h y + 1))."""
    a, b = [], []
    for (x, y), (u, v) in zip(sortie, entree):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return _resoudre(a, b)


def ordonner(coins) -> list[tuple[float, float]]:
    """Coins dans l'ordre haut-gauche, haut-droite, bas-droite, bas-gauche (detection.js : orderPts)."""
    p = [(float(x), float(y)) for x, y in coins]
    cx, cy = sum(x for x, _ in p) / 4, sum(y for _, y in p) / 4
    s = sorted(p, key=lambda q: math.atan2(q[1] - cy, q[0] - cx))
    k = min(range(4), key=lambda i: s[i][0] + s[i][1])
    return [s[k], s[(k + 1) % 4], s[(k + 2) % 4], s[(k + 3) % 4]]


def redresser(image: Image.Image, coins, taille_max: int = TAILLE_MAX) -> Image.Image:
    tl, tr, br, bl = ordonner(coins)
    d = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])  # noqa: E731
    w, h = max(d(tl, tr), d(bl, br)), max(d(tl, bl), d(tr, br))
    f = min(1.0, taille_max / max(w, h, 1))
    w, h = max(16, round(w * f)), max(16, round(h * f))
    c = coefficients([(0, 0), (w, 0), (w, h), (0, h)], [tl, tr, br, bl])
    return image.transform((w, h), Image.Transform.PERSPECTIVE, c, Image.Resampling.BICUBIC)


# ------------------------------------------------------------------ filtre

def _centile(hist: list[int], total: int, p: float) -> int:
    cible, cumul = total * p, 0
    for v in range(256):
        cumul += hist[v]
        if cumul >= cible:
            return v
    return 255


def filtrer(image: Image.Image, nom: str = "restore", intensite: int = 70) -> Image.Image:
    if nom not in FILTRES or intensite <= 0:
        return image
    p = FILTRES[nom]
    k = min(1.0, intensite / 100)
    rgb = image.convert("RGB")

    # 1) niveaux automatiques par canal, mesurés sur une copie réduite (rendu.js : un pixel sur quatre)
    petite = rgb.reduce(4) if min(rgb.size) >= 64 else rgb
    hists = petite.histogram()
    total = petite.size[0] * petite.size[1]
    luts = []
    for c in range(3):
        h = hists[c * 256:(c + 1) * 256]
        lo, hi = _centile(h, total, 0.005), _centile(h, total, 0.995)
        if hi - lo < 24:
            lo, hi = 0, 255
        luts += [round(v + (max(0.0, min(255.0, (v - lo) * 255 / (hi - lo))) - v) * p["stretch"]) for v in range(256)]
    etire = rgb.point(luts)

    # 2) courbe tonale (douce en S, relevée, plafonnée)
    courbe = []
    for v in range(256):
        x = v / 255
        s = x * x * (3 - 2 * x)
        y = x + (s - x) * p["contrast"]
        courbe.append(max(0, min(255, round((p["lift"] + y * (p["roll"] - p["lift"])) * 255))))

    if nom in ("restore", "authentic"):
        # saturation autour de la luminance (mêmes coefficients 0,299 / 0,587 / 0,114 que rendu.js), puis courbe
        sature = ImageEnhance.Color(etire).enhance(p["sat"])
        out = sature.point(courbe * 3)
        if nom == "authentic":
            out = out.point([max(0, min(255, round(v * 1.05 + 4))) for v in range(256)]
                            + [max(0, min(255, v + 2)) for v in range(256)]
                            + [max(0, min(255, round(v * 0.90))) for v in range(256)])
    else:
        gris = etire.convert("L").point(courbe)
        if nom == "bw":
            r = [min(255, v + 3) for v in range(256)]; g = list(range(256)); b = [max(0, v - 3) for v in range(256)]
        else:   # sépia
            t = [(v / 255) * (1 - v / 255) * 4 for v in range(256)]
            r = [max(0, min(255, round(v + 30 * t[v] + 6))) for v in range(256)]
            g = [max(0, min(255, round(v + 10 * t[v]))) for v in range(256)]
            b = [max(0, min(255, round(v - 24 * t[v]))) for v in range(256)]
        out = Image.merge("RGB", (gris.point(r), gris.point(g), gris.point(b)))

    # 3) vignettage : assombrit les bords selon la distance au centre (exposant 1,3)
    if p["vig"]:
        # radial_gradient : 0 au centre, 255 au bord de l'ellipse inscrite (r = 1) ; rendu.js mesure la distance au
        # carré rapportée à la demi-diagonale, soit r² / 2 ici (les coins, au-delà de r = 1, sont un peu moins sombres)
        rayon = Image.radial_gradient("L").resize(out.size)
        facteur = [round(255 * max(0.0, 1 - p["vig"] * ((v / 255) ** 2 / 2) ** 1.3)) for v in range(256)]
        masque = rayon.point(facteur)
        out = ImageChops.multiply(out, Image.merge("RGB", (masque, masque, masque)))

    # 4) grain gaussien, graine implicite de Pillow (le rendu de l'iPhone avait une graine fixe)
    if p["grain"]:
        bruit = Image.effect_noise(out.size, p["grain"]).convert("L")
        out = ImageChops.add(out, Image.merge("RGB", (bruit,) * 3), scale=1.0, offset=-128)

    # 5) intensité : mélange avec l'image redressée d'origine
    return Image.blend(rgb, out, k)


# ------------------------------------------------------------------ tout

def rendre(source: bytes, coins, filtre: str | None = "restore", intensite: int | None = 70,
           taille_max: int = TAILLE_MAX, qualite: int = QUALITE) -> bytes:
    """JPEG du tirage redressé et filtré, à partir des octets de l'image d'origine et de ses quatre coins
    (pixels de l'image d'origine)."""
    if not isinstance(coins, (list, tuple)) or len(coins) != 4:
        raise ErreurRendu("Quatre coins attendus.")
    try:
        with Image.open(io.BytesIO(source)) as im:
            im.load()
            image = im.convert("RGB")
    except Exception as e:                                # noqa: BLE001 — image illisible
        raise ErreurRendu(f"Image d'origine illisible : {e}") from e
    l, h = image.size
    bornes = [(min(max(float(x), 0.0), l), min(max(float(y), 0.0), h)) for x, y in coins]
    redresse = redresser(image, bornes, taille_max)
    image.close()
    final = filtrer(redresse, filtre or "restore", 70 if intensite is None else int(intensite))
    tampon = io.BytesIO()
    final.save(tampon, "JPEG", quality=qualite)
    return tampon.getvalue()
