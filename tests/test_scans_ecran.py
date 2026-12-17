"""1.0.0-dev.2 (tranche 2) : écrans de Dater › Scans (ancien Millésime) dans Chambre noire, sur PC et iPhone.

Serveur de démonstration (tools/demo.py) : faux Immich de Millésime, scans relus et calculés au démarrage, personnes
inventées. Repris des tests d'écran de Millésime (tests/interface/test_interface.py) et adaptés au rail de Chambre
noire. Aucune erreur de page, aucun débordement horizontal. Passé si Playwright n'est pas installé.
"""
from __future__ import annotations

import re

import pytest

from tests.test_ecran import adresse, pw  # noqa: F401  (fixture « adresse » du serveur de démonstration)

FILES = [("trancher", ""), ("datables", "Datables par le nom"), ("nommer", "Nommer"),
         ("verifier", "À vérifier"), ("recues", "Reçues des invités")]
VALIDER = re.compile(r"^(Valider|Confirmer) \d{4}")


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


def large(page):
    return page.viewport_size["width"] >= 768


def test_dater_valider_puis_annuler_pilule_effacee(page):
    """Le geste répété : le rail mène à Dater, l'année en Bodoni, Valider, Annuler. Sur iPhone, la pilule s'efface et
    « ‹ À traiter » la remplace ; sur PC, le rail reste et « Dater » y est allumé."""
    nav = page.locator("nav[aria-label='Sections']")
    if large(page):
        nav.locator("a[aria-label='Dater']").click()
    else:
        nav.locator("a[aria-label='Dater']").tap()
    valider = page.get_by_role("button", name=VALIDER)
    valider.wait_for()
    annee = re.search(r"\d{4}", valider.inner_text()).group(0)
    assert page.locator("[aria-live='polite']", has_text=annee).count() == 1
    assert page.locator(".scans .millesime").first.evaluate("e => getComputedStyle(e).fontFamily").startswith('"Bodoni')
    assert nav.is_visible() == large(page)
    assert page.get_by_role("link", name="‹ À traiter").is_visible() == (not large(page))
    if large(page):
        assert nav.locator("a[aria-current='page']").get_attribute("aria-label") == "Dater"
    sans_debordement(page)
    valider.click()
    message = page.get_by_role("status").filter(has_text=annee)
    message.wait_for()
    message.get_by_role("button", name="Annuler").click()                       # serveur partagé : on remet
    page.wait_for_function("!document.querySelector('[role=status] button')")
    if not large(page):
        page.get_by_role("link", name="‹ À traiter").click()
        page.wait_for_selector("h1:has-text('À traiter')")
        assert nav.is_visible()


@pytest.mark.parametrize("file,titre", FILES)
def test_files_de_dater(page, file, titre):
    page.goto(page.url.split("#")[0] + f"#/{file}")
    if titre:
        page.get_by_role("heading", name=titre, exact=True).first.wait_for()
    else:            # À trancher : écran du geste répété, sans titre (comme À dater)
        page.get_by_role("button", name=VALIDER).or_(page.get_by_text("Rien à trancher")).first.wait_for()
    assert page.locator("nav[aria-label='Files de Dater'] a[aria-current='page']").count() == 1
    sans_debordement(page)


def test_anciens_liens_de_millesime(page):
    """Les liens écrits dans les écrans de Millésime (« #nommer », « #connexion/pc ») mènent au bon écran."""
    base = page.url.split("#")[0]
    page.goto(base + "#nommer")
    page.get_by_role("heading", name="Nommer", exact=True).wait_for()
    page.goto(base + "#connexion/pc")
    page.locator("ul[aria-label='Services']").first.wait_for()


def test_a_traiter_tuiles_et_chemin(page):
    """À traiter : la section « Dater les scans » (bilan, tuiles ids « scans-… »), l'étape 2b du chemin avec son nombre ;
    une tuile ouvre sa file ; l'Anneau peut viser une tuile (contrat 4)."""
    page.get_by_role("heading", name="Dater les scans").wait_for()
    tuiles = page.locator("nav[aria-label='Files de Dater › Scans'] .tuile")
    tuiles.first.wait_for()
    ids = tuiles.evaluate_all("els => els.map(e => e.id)")
    assert {"scans-dater", "scans-datables", "scans-trancher", "scans-nommer", "scans-verifier", "scans-recues"} <= set(ids)
    assert int(page.locator("#scans-dater .chiffre").inner_text()) > 0
    etape = page.locator("section[aria-label='Chemin des photos'] a", has_text="2b · Dater les scans")
    page.wait_for_function("[...document.querySelectorAll(\"section[aria-label='Chemin des photos'] a\")]"
                           ".some(a => a.textContent.includes('2b') && /\\d/.test(a.querySelector('.text-3xl').textContent))")
    assert etape.count() == 1
    sans_debordement(page)
    page.locator("#scans-nommer").click()
    page.get_by_role("heading", name="Nommer", exact=True).wait_for()
    page.goto(page.url.split("#")[0] + "#/a-traiter?tuile=scans-nommer")
    page.reload()
    page.wait_for_function("document.activeElement && document.activeElement.id === 'scans-nommer'")


def test_connexion_et_reglages(page):
    """Connexion : plus de fiche Millésime ; PC de calcul, carnet, Sillage ; « Relire Immich » sur la fiche Immich.
    Réglages : journal commun, partie Dater › Scans (précision, lecture d'Immich, sources)."""
    page.goto(page.url.split("#")[0] + "#/connexion")
    services = page.locator("ul[aria-label='Services'] button[aria-expanded]")
    services.first.wait_for()
    noms = [n.split("\n")[0].strip() for n in services.all_inner_texts()]
    assert [n.replace("’", "'") for n in noms] == ["Immich", "Visages d'Immich", "PC de calcul", "carnet", "Sillage",
                                                    "Dossier des photos", "Immich (clé de Migrer)", "Reconnaissance d'Immich (PC ou NAS)",
                                                    "Encodeur du PC (vidéos)"], noms
    services.filter(has_text="Immich").first.click()
    fiche = page.locator("#fiche-ouverte")
    fiche.get_by_role("heading", name="Immich").wait_for()
    fiche.get_by_role("button", name="Relire Immich").click()
    fiche.get_by_role("status").filter(has_text="Relecture faite").wait_for()
    services.filter(has_text="PC de calcul").click()
    fiche.get_by_role("heading", name="PC de calcul").wait_for()
    assert "8100" in fiche.inner_text() or "Installation" in fiche.inner_text()
    sans_debordement(page)
    page.goto(page.url.split("#")[0] + "#/reglages")
    page.get_by_role("heading", name="Journal", exact=True).wait_for()
    page.get_by_role("heading", name="Précision de l'indice").wait_for()
    page.get_by_role("heading", name="Ce que Dater › Scans date").wait_for()
    page.get_by_role("heading", name="Lecture d'Immich").wait_for()
    page.locator("text=Dater › Scans · ").first.wait_for()                     # lignes du module dans le journal commun
    sans_debordement(page)
