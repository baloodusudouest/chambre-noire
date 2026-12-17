"""Contrat 4 : « #/a-traiter?tuile=<id> » ouvre l'écran « À traiter » sur la tuile (serveur de démonstration).
Passé si Playwright n'est pas installé ; à lancer en local avant chaque livraison."""
from __future__ import annotations

import pytest

from tests.test_ecran import _jpeg, adresse, pw  # noqa: F401  (fixture « adresse » du serveur de démonstration)


def test_ouvrir_a_traiter_sur_une_tuile(adresse):  # noqa: F811
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 390, "height": 844})
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(adresse + "/?essai")
        page.fill("#mot-de-passe", "demonstration-12")
        page.click("text=Se connecter")
        page.wait_for_selector("h1:has-text('À traiter')"); page.click("nav a[aria-label='Numériser']"); page.wait_for_selector("h1:has-text('Numériser')")
        _jpeg(page)
        page.wait_for_function("window.__fileEnvoi.etat.surIphone === 0")
        page.goto(adresse + "/?essai#/a-traiter?tuile=a-dater")
        page.wait_for_selector("h1:has-text('À traiter')")
        page.wait_for_selector("#a-dater")
        page.wait_for_selector("#a-dater.tuile-visee")                   # AllerALaTuile l'a mise en avant
        assert page.locator("#envoi-incomplet").count() == 0              # aucune section incomplète ici
        b.close()
    assert not erreurs, erreurs
