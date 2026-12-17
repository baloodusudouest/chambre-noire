"""1.0.0-dev.3 (tranche 3) : écrans de Dater › Pellicule (ancienne Éphéméride) dans Chambre noire, sur PC et iPhone.

Serveur de démonstration (tools/demo.py) : petite Pellicule inventée, analysée au démarrage (exiftool exigé).
À traiter (tuiles « pellicule-… »), écran Pellicule ouvert sur un filtre, correction d'une photo, Corrigées,
Réglages (partie Dater › Pellicule, journal commun sans Annuler). Aucune erreur de page, aucun débordement.
"""
from __future__ import annotations

import pytest

from tests.test_ecran import adresse, pw  # noqa: F401  (fixture « adresse » du serveur de démonstration)


@pytest.fixture(scope="module")
def navigateur():
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(params=["pc", "iphone"])
def page(request, navigateur, adresse):  # noqa: F811
    mobile = request.param == "iphone"
    ctx = navigateur.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 800},
                                 is_mobile=mobile, has_touch=mobile)
    pg = ctx.new_page()
    erreurs = []
    pg.on("pageerror", lambda e: erreurs.append(str(e)))
    pg.on("dialog", lambda d: d.accept())                       # confirmations d'Éphéméride (« Continuer ? »)
    pg.goto(adresse + "/?essai")
    pg.fill("#mot-de-passe", "demonstration-12")
    pg.click("text=Se connecter")
    pg.wait_for_selector("h1:has-text('À traiter')")
    yield pg
    assert not erreurs, erreurs
    ctx.close()


def sans_debordement(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_a_traiter_et_filtre_ouvert_par_une_tuile(page):
    page.get_by_role("heading", name="Dater la Pellicule").wait_for()
    tuiles = page.locator("nav[aria-label='Files de Dater › Pellicule'] a")
    tuiles.first.wait_for()
    ids = tuiles.evaluate_all("els => els.map(e => e.id)")
    assert ids == ["pellicule-ecart", "pellicule-sans-date", "pellicule-a-trancher", "pellicule-extension", "pellicule-abime"]
    assert int(page.locator("#pellicule-ecart .chiffre").inner_text()) >= 1
    page.wait_for_function("[...document.querySelectorAll(\"section[aria-label='Chemin des photos'] a\")]"
                           ".some(a => a.textContent.includes('2a') && /\\d/.test(a.querySelector('.text-3xl').textContent))")
    sans_debordement(page)
    page.locator("#pellicule-ecart").click()
    page.get_by_role("heading", name="Pellicule", exact=True).wait_for()
    assert page.locator("#ecart[aria-pressed='true']").count() == 1             # le filtre de la tuile est ouvert
    assert page.locator("nav[aria-label='Files de Dater'] a[aria-current='page']").inner_text() == "À traiter"
    sans_debordement(page)


def test_lien_de_l_anneau_vers_une_tuile(page):
    page.goto(page.url.split("#")[0] + "#/a-traiter?tuile=pellicule-sans-date")
    page.reload()
    page.wait_for_function("document.activeElement && document.activeElement.id === 'pellicule-sans-date'")


def test_corriger_une_photo_puis_corrigees_et_journal(page):
    if page.viewport_size["width"] < 768:
        pytest.skip("correction faite une fois, sur PC (serveur partagé)")
    page.goto(page.url.split("#")[0] + "#/pellicule?tuile=ecart")
    page.get_by_role("heading", name="Pellicule", exact=True).wait_for()
    avant = int(page.locator("#ecart .chiffre").inner_text())
    page.get_by_role("button", name="Tout cocher (visible)").click()
    page.get_by_role("button", name="Corriger la sélection").click()
    page.wait_for_function(f"Number(document.querySelector('#ecart .chiffre')?.textContent) < {avant}", timeout=60000)
    page.goto(page.url.split("#")[0] + "#/pellicule-corrigees")
    page.get_by_role("heading", name="Corrigées").wait_for()
    assert page.locator("#corrigees img").count() >= 1
    page.goto(page.url.split("#")[0] + "#/reglages")
    page.get_by_text("Dater › Pellicule · ").first.wait_for()
    ligne = page.locator("li", has_text="Dater › Pellicule · ").first
    assert ligne.get_by_role("button").count() == 0                            # pas d'Annuler sur les dates de fichiers


def test_reglages_et_connexion(page):
    page.goto(page.url.split("#")[0] + "#/reglages")
    section = page.get_by_role("region", name="Règles")
    section.wait_for()
    assert page.get_by_role("link", name="Télécharger corrections.csv").count() == 1
    sans_debordement(page)
    page.goto(page.url.split("#")[0] + "#/connexion")
    services = page.locator("ul[aria-label='Services'] button[aria-expanded]")
    services.filter(has_text="Dossier des photos").click()
    fiche = page.locator("#fiche-ouverte")
    fiche.get_by_role("heading", name="Dossier des photos").wait_for()
    fiche.get_by_role("button", name="Vérifier").click()
    fiche.get_by_text("inscriptible").first.wait_for()
    sans_debordement(page)
