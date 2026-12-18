"""1.0.0-dev.4 (tranche 4) : écrans de Migrer (ancienne Transhumance) dans Chambre noire, sur PC et iPhone.

Serveur de démonstration (tools/demo.py) : faux Immich de Transhumance sur un dossier inventé, un dossier déjà passé
(« Pense bête inventé »), un à cocher, « Scans » jamais migré. À traiter (tuiles « migrer-… », étape 3), entrée du
rail, arbre et bilan, Réglages (partie Migrer, couper puis rallumer), Connexion (fiche de l'encodeur du PC).
Aucune erreur de page, aucun débordement horizontal.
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
    pg.goto(adresse + "/?essai")
    pg.fill("#mot-de-passe", "demonstration-12")
    pg.click("text=Se connecter")
    pg.wait_for_selector("h1:has-text('À traiter')")
    yield pg
    assert not erreurs, erreurs
    ctx.close()


def sans_debordement(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def aller(page, ancre):
    page.goto(page.url.split("#")[0] + ancre)


def test_tuiles_et_etape_de_migrer(page):
    page.get_by_role("heading", name="Migrer", exact=True).wait_for()
    tuiles = page.locator("nav[aria-label='Files de Migrer'] a")
    tuiles.first.wait_for()
    assert tuiles.evaluate_all("els => els.map(e => e.id)") == ["migrer-a-supprimer", "migrer-ecarts"]
    assert page.locator("#migrer-a-supprimer .text-3xl").inner_text() == "1"
    page.wait_for_function("[...document.querySelectorAll(\"section[aria-label='Chemin des photos'] a\")]"
                           ".some(a => a.getAttribute('href') === '#/migrer' && /\\d/.test(a.querySelector('.text-3xl').textContent))")
    sans_debordement(page)
    page.locator("#migrer-a-supprimer").click()
    page.get_by_role("heading", name="Migrer", level=1).wait_for()
    assert page.locator("nav[aria-label='Sections'] a[aria-current='page']").get_attribute("aria-label") == "Migrer"


def test_arbre_et_bilan(page):
    aller(page, "#/migrer")
    page.get_by_role("heading", name="Migrer", level=1).wait_for()
    arbre = page.get_by_role("region", name="Dossiers")
    arbre.get_by_text("Pense bête inventé").first.wait_for()
    assert arbre.get_by_text("jamais migré").count() >= 1                       # Scans
    page.get_by_role("button", name="Relire Immich et le dossier").wait_for()
    sans_debordement(page)
    ligne = page.locator(".ligne", has_text="Pense bête inventé").first
    ligne.get_by_role("button", name="Bilan").click()
    bilan = page.get_by_role("region", name="Bilan")
    bilan.wait_for()
    bilan.get_by_text("Supprimer définitivement 1 fichier(s) d'origine").wait_for()
    assert bilan.get_by_role("button", name="Supprimer les 1 originaux").is_disabled()   # case « j'ai ouvert » d'abord
    page.wait_for_selector("#reconnaissance-courte")
    sans_debordement(page)


def test_journaux_en_fin_des_reglages(page):
    """1.0.1 (choix de Julien, 18/12/2026) : les réglages d'abord, les journaux en fin, juste avant la version."""
    aller(page, "#/reglages")
    page.get_by_role("region", name="Journal", exact=True).wait_for()
    noms = page.locator("main section[aria-label]").evaluate_all("l => l.map(s => s.getAttribute('aria-label'))")
    assert noms[-2:] == ["Journal", "Journal de l’iPhone"], noms
    assert noms[0] == "Noms dans Immich", noms
    sans_debordement(page)


def test_reglages_couper_puis_rallumer(page):
    if page.viewport_size["width"] < 768:
        aller(page, "#/reglages")
        page.get_by_role("region", name="Passage vers le stockage d’Immich").wait_for()
        sans_debordement(page)
        pytest.skip("coupure faite une fois, sur PC (serveur partagé)")
    aller(page, "#/reglages")
    section = page.get_by_role("region", name="Passage vers le stockage d’Immich")
    section.wait_for()
    assert section.locator("#migrer-exclus").input_value() == "Scans"
    section.get_by_role("button", name="Couper Migrer").click()
    section.get_by_role("button", name="Rallumer Migrer").wait_for()
    page.wait_for_function("!document.querySelector(\"nav[aria-label='Sections'] a[aria-label='Migrer']\")")
    aller(page, "#/migrer")                                                      # un vieux lien mène à À traiter
    page.get_by_role("heading", name="À traiter", level=1).wait_for()
    aller(page, "#/reglages")
    section = page.get_by_role("region", name="Passage vers le stockage d’Immich")
    section.get_by_role("button", name="Rallumer Migrer").click()
    section.get_by_role("button", name="Couper Migrer").wait_for()
    page.locator("nav[aria-label='Sections'] a[aria-label='Migrer']").wait_for()
    sans_debordement(page)


def test_fiche_de_l_encodeur_du_pc(page):
    aller(page, "#/connexion")
    services = page.locator("ul[aria-label='Services'] button[aria-expanded]")
    services.filter(has_text="Encodeur du PC (vidéos)").click()
    fiche = page.locator("#fiche-ouverte")
    fiche.get_by_role("heading", name="Encodeur du PC (vidéos)").wait_for()
    fiche.get_by_text("CHAMBRE_NOIRE_JETON_PC").first.wait_for()
    sans_debordement(page)
