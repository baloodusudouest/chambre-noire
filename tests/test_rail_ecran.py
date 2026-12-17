"""1.0.0 (fusion du 17/12/2026) : rail de la maquette, À traiter à l'ouverture, chemin des photos, ancien lien
« #/scanner ». Sur PC et iPhone (serveur de démonstration). Passé si Playwright n'est pas installé.
1.0.0-dev.2 (tranche 2) : Dater apparaît (module Dater › Scans actif) ; Migrer reste absent."""
from __future__ import annotations

import pytest

from tests.test_ecran import adresse, pw  # noqa: F401  (fixture « adresse » du serveur de démonstration)


@pytest.mark.parametrize("largeur,hauteur", [(1280, 800), (390, 844)])
def test_rail_et_ouverture(adresse, largeur, hauteur):  # noqa: F811
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": largeur, "height": hauteur})
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(adresse + "/?essai")
        page.fill("#mot-de-passe", "demonstration-12")
        page.click("text=Se connecter")
        page.wait_for_selector("h1:has-text('À traiter')")                 # écran d'ouverture
        noms = page.locator("nav[aria-label='Sections'] a").evaluate_all("l => l.map(a => a.getAttribute('aria-label'))")
        assert noms == ["À traiter", "Numériser", "Dater", "Connexion", "Réglages"]    # Migrer : module pas encore actif
        assert page.locator("section[aria-label='Chemin des photos'] a").count() == 3     # 1.0.0-dev.3 : + 2a
        for etape in ("1 · Numériser", "2a · Dater la Pellicule", "2b · Dater les scans"):
            assert page.locator(f"text={etape}").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")   # aucun débordement
        page.goto(adresse + "/?essai#/scanner")                               # ancien lien
        page.wait_for_selector("h1:has-text('Numériser')")
        page.goto(adresse + "/?essai#/migrer")                                # module inactif : retour à À traiter
        page.wait_for_selector("h1:has-text('À traiter')")
        b.close()
    assert not erreurs, erreurs
