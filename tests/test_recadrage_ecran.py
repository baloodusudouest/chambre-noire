"""0.10.0 : recadrage à la revue, de bout en bout dans le navigateur (format iPhone) : une prise, la revue,
l'éditeur (image d'origine, coins, loupe), Valider, nouveau rendu sur le NAS. Caméra simulée (.y4m)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
from tests.test_ecran import adresse  # noqa: F401,E402

CAMERAS = Path(os.environ.get("CN_CAMERAS", "/home/claude/e2e"))
CAPTURES = Path(os.environ.get("CN_CAPTURES", "/tmp/captures-chambre-noire"))
pytestmark = pytest.mark.skipif(not (CAMERAS / "cam3.y4m").is_file(), reason="fichiers de caméra simulée absents")


def test_recadrer_une_prise(adresse):
    CAPTURES.mkdir(parents=True, exist_ok=True)
    with pw.sync_playwright() as p:
        b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                    f"--use-file-for-fake-video-capture={CAMERAS / 'cam3.y4m'}"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], has_touch=True)
        page = ctx.new_page()
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(adresse + "/?essai")
        page.fill("#mot-de-passe", "demonstration-12")
        page.click("text=Se connecter")
        page.wait_for_selector("h1:has-text('À traiter')"); page.click("nav a[aria-label='Numériser']"); page.wait_for_selector("h1:has-text('Numériser')")
        page.evaluate("Object.assign(window.__reglagesCamera, {minPx: 1000})")
        page.click("text=1 photo")
        page.wait_for_function("document.querySelector('[aria-live=polite]')?.textContent.includes('1 sur le NAS')", timeout=90000)
        page.click("text=Terminer")
        page.wait_for_selector("h1:has-text('À traiter')")
        page.locator("button", has_text="1 photo").first.click()
        page.wait_for_selector("text=à dater")
        page.get_by_label("Recadrer").first.wait_for(timeout=60000)      # 0.11.0 : rendu fait par le NAS d'abord
        avant = page.evaluate("""async () => { const s = (await (await fetch('/api/sections')).json()).sections[0];
            return (await (await fetch('/api/sections/' + s.id + '/prises')).json()).prises[0] }""")
        page.get_by_label("Recadrer").first.click()
        page.wait_for_selector("[role=dialog][aria-label='Recadrer la photo'] img")
        page.wait_for_function("document.querySelectorAll('[data-coin]').length === 4")
        page.wait_for_timeout(300)
        coin = page.locator("[data-coin='0']").bounding_box()
        x, y = coin["x"] + coin["width"] / 2, coin["y"] + coin["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 25, y + 18, steps=6)
        loupe = page.locator("canvas[aria-hidden=true]").count()
        page.screenshot(path=str(CAPTURES / "recadrage-iphone.png"))
        page.mouse.up()
        large = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
        page.click("text=Valider")
        page.wait_for_selector("[role=dialog][aria-label='Recadrer la photo']", state="detached", timeout=30000)
        apres = page.evaluate("""async () => { const s = (await (await fetch('/api/sections')).json()).sections[0];
            return (await (await fetch('/api/sections/' + s.id + '/prises')).json()).prises[0] }""")
        src = page.locator("ul[aria-label='Photos'] img").first.get_attribute("src")
        page.wait_for_function("[...document.querySelectorAll(\"ul[aria-label='Photos'] img\")].every(i => i.complete && i.naturalWidth > 0)")
        page.screenshot(path=str(CAPTURES / "revue-apres-recadrage.png"))
        b.close()
    assert not erreurs, erreurs
    assert loupe == 1, "pas de loupe pendant le déplacement"
    assert not large
    assert apres["version_rendu"] == 1 and "v=1" in src
    assert apres["coins"] != avant["coins"]
    assert apres["coins"][0][0] > avant["coins"][0][0]          # coin haut-gauche poussé vers la droite
