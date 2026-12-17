"""Fluidité. 0.10.0 : détection dans un worker, la file d'envoi ne relit plus les images pour compter, une file de
la version 1 est reprise sans perte. 0.11.0 : l'iPhone n'envoie que l'original et les coins, le NAS fait le rendu.
Caméra simulée (.y4m) : passé si Playwright ou les fichiers manquent."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
from tests.test_ecran import adresse  # noqa: F401,E402

CAMERAS = Path(os.environ.get("CN_CAMERAS", "/home/claude/e2e"))
pytestmark = pytest.mark.skipif(not (CAMERAS / "cam3.y4m").is_file(), reason="fichiers de caméra simulée absents")

# gels de l'écran (tâches longues) comptés à partir du moment où le tirage est détecté : la prise suit 0,9 s après
LONGUES = """() => { window.__longues = []; let go = false;
    new PerformanceObserver(l => l.getEntries().forEach(e => { if (go) window.__longues.push(e.duration) })).observe({type: 'longtask'});
    new MutationObserver(() => { const s = document.querySelector('[role=status]'); if (!go && s && s.textContent.includes('Tirage détecté')) go = true })
      .observe(document.body, {subtree: true, childList: true, characterData: true}) }"""


def _page(p, adresse, suffixe="", avant=""):
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                f"--use-file-for-fake-video-capture={CAMERAS / 'cam3.y4m'}"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"])
    if avant:
        ctx.add_init_script(avant)
    page = ctx.new_page()
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    page.goto(adresse + "/?essai" + suffixe)
    page.fill("#mot-de-passe", "demonstration-12")
    page.click("text=Se connecter")
    page.wait_for_selector("h1:has-text('À traiter')"); page.click("nav a[aria-label='Numériser']"); page.wait_for_selector("h1:has-text('Numériser')")
    page.evaluate("Object.assign(window.__reglagesCamera, {minPx: 1000, minPxPage: 400})")
    return b, page, erreurs


def _une_prise(page):
    page.evaluate(LONGUES)
    page.click("text=Rafale")
    page.wait_for_function("document.querySelector('[aria-live=polite]')?.textContent.includes('1 sur le NAS')", timeout=90000)
    page.wait_for_timeout(1000)
    return page.evaluate("window.__longues.reduce((a, b) => a + b, 0)"), page.evaluate("window.__detection.mode")


def test_detection_hors_de_l_ecran(adresse):
    with pw.sync_playwright() as p:
        b, page, erreurs = _page(p, adresse)
        longue_worker, mode_w = _une_prise(page)
        b.close()
        b, page, erreurs2 = _page(p, adresse, "&detection=page")
        longue_page, mode_p = _une_prise(page)
        b.close()
    assert not erreurs and not erreurs2, erreurs + erreurs2
    assert mode_w == "worker" and mode_p == "page", (mode_w, mode_p)
    # temps d'écran figé de la détection à la prise reçue : quasi nul avec les workers, au moins 4 fois moins que dans la page
    assert longue_worker * 4 < longue_page and longue_worker < 300, (longue_worker, longue_page)


def test_fiches_sans_images(adresse):
    # réseau du NAS coupé pour les prises : elles restent sur l'iPhone ; la liste ne contient aucune image
    with pw.sync_playwright() as p:
        b, page, erreurs = _page(p, adresse)
        page.route("**/api/prises", lambda r: r.abort() if r.request.method == "POST" else r.continue_())
        page.click("text=Rafale")
        page.wait_for_function("window.__fileEnvoi.etat.surIphone >= 1", timeout=90000)
        cles = page.evaluate("window.__fileEnvoi.fiches().then(l => l.map(f => Object.keys(f).sort().join(',')))")
        b.close()
    assert not erreurs, erreurs
    assert cles and all("rendu" not in c and "source" not in c for c in cles), cles


def test_reprise_d_une_file_version_1(adresse):
    # une prise laissée par la 0.9.x (fiche et images ensemble, base version 1) part bien vers le NAS
    avant = """(() => { if (sessionStorage.getItem('v1')) return; sessionStorage.setItem('v1', '1');
      window.__v1 = new Promise(ok => { const r = indexedDB.open('chambre-noire', 1);
        r.onupgradeneeded = () => r.result.createObjectStore('file', {keyPath: 'id'});
        r.onsuccess = () => { const c = document.createElement('canvas'); c.width = 64; c.height = 48;
          c.getContext('2d').fillRect(0, 0, 64, 48);
          c.toBlob(b => { const tx = r.result.transaction('file', 'readwrite');
            tx.objectStore('file').put({id: 'ancienne-prise-v1-000001', meta: {id: 'ancienne-prise-v1-000001', section: 'ancienne-section-v1-0001',
              mode: 'photo', ordre: 1, coins: [[0,0],[64,0],[64,48],[0,48]], rotation: 0, prise_le: new Date().toISOString()},
              rendu: b, source: b, ajoutee: Date.now()});
            tx.oncomplete = () => { r.result.close(); ok() } }, 'image/jpeg', 0.9) } }) })()"""
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.add_init_script(avant)
        page = ctx.new_page()
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(adresse + "/?essai")
        page.wait_for_function("window.__v1 !== undefined")
        page.evaluate("window.__v1")
        page.reload()
        page.fill("#mot-de-passe", "demonstration-12")
        page.click("text=Se connecter")
        page.wait_for_selector("h1:has-text('À traiter')"); page.click("nav a[aria-label='Numériser']"); page.wait_for_selector("h1:has-text('Numériser')")
        page.evaluate("window.__fileEnvoi.reprendre()")
        page.wait_for_function("window.__fileEnvoi.etat.surIphone === 0", timeout=20000)
        recue = page.evaluate("fetch('/api/sections').then(r => r.json()).then(j => j.sections.some(s => s.id === 'ancienne-section-v1-0001'))")
        b.close()
    assert not erreurs, erreurs
    assert recue


def test_l_iphone_envoie_l_original_et_le_nas_fait_le_rendu(adresse):
    # 0.11.0 : la prise part sans rendu (original + coins) ; la vignette apparaît une fois le rendu fait par le NAS
    with pw.sync_playwright() as p:
        espion = """(() => { window.__parties = []; const a = FormData.prototype.append;
            FormData.prototype.append = function (n, ...r) { window.__parties.push(n); return a.call(this, n, ...r) } })()"""
        b, page, erreurs = _page(p, adresse, avant=espion)
        page.click("text=1 photo")
        page.wait_for_function("document.querySelector('[aria-live=polite]')?.textContent.includes('1 sur le NAS')", timeout=90000)
        page.click("text=Terminer")
        page.wait_for_selector("h1:has-text('À traiter')")
        page.locator("button", has_text="1 photo").first.click()
        page.wait_for_function("[...document.querySelectorAll(\"ul[aria-label='Photos'] img\")].some(i => i.complete && i.naturalWidth > 0)", timeout=60000)
        p0 = page.evaluate("""async () => { const s = (await (await fetch('/api/sections')).json()).sections[0];
            return (await (await fetch('/api/sections/' + s.id + '/prises')).json()).prises[0] }""")
        parties = page.evaluate("window.__parties")
        b.close()
    assert not erreurs, erreurs
    assert "source" in parties and "meta" in parties and "rendu" not in parties, parties
    assert p0["rendu_pret"] and p0["taille_rendu"] > 0


def test_sans_imagebitmap_de_la_video(adresse):
    # 0.10.1 : createImageBitmap(vidéo) n'est plus utilisé pour figer la prise (cause de la panne sur l'iPhone)
    avant = """(() => { const c = window.createImageBitmap; window.createImageBitmap = function (src, ...r) {
        if (src instanceof HTMLVideoElement) return Promise.reject(new DOMException('The object is in an invalid state.', 'InvalidStateError'));
        return c.call(this, src, ...r) } })()"""
    with pw.sync_playwright() as p:
        b, page, erreurs = _page(p, adresse, avant=avant)
        page.click("text=Rafale")
        page.wait_for_function("document.querySelector('[aria-live=polite]')?.textContent.includes('1 sur le NAS')", timeout=90000)
        mode = page.evaluate("window.__detection.mode")
        b.close()
    assert not erreurs, erreurs
    assert mode == "worker"


def test_camera_coupee_le_scan_reste_ouvert_et_journal(adresse):
    # 0.10.2 : l'iPhone coupe la caméra et la reprise rate : le scan reste ouvert avec « Reprendre » ; tout est au journal
    with pw.sync_playwright() as p:
        b, page, erreurs = _page(p, adresse)
        page.click("text=Rafale")
        page.wait_for_function("document.querySelector('[aria-live=polite]')?.textContent.includes('1 sur le NAS')", timeout=90000)
        page.evaluate("""() => { window.__gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Caméra occupée', 'AbortError'));
            document.querySelector('video').srcObject.getVideoTracks()[0].dispatchEvent(new Event('ended')) }""")
        page.wait_for_selector("button:has-text('Reprendre')", timeout=30000)
        ouverte = page.locator("[role=dialog][aria-label=Caméra]").count()
        page.evaluate("() => { navigator.mediaDevices.getUserMedia = window.__gum }")
        page.click("button:has-text('Reprendre')")
        page.wait_for_function("(() => { const s = document.querySelector('[role=status]')?.textContent || ''; return s.includes('change de tirage') || s.includes('Tirage') || s.includes('Cherche') })()", timeout=30000)
        page.click("text=Terminer")
        page.wait_for_selector("h1:has-text('À traiter')")
        page.goto(page.url.split('#')[0] + "#/reglages")
        page.wait_for_selector("text=Journal de l’iPhone")
        journal = page.text_content("[aria-label='Lignes du journal de l’iPhone']")
        b.close()
    assert not erreurs, erreurs
    assert ouverte == 1
    for attendu in ("worker prêt", "compressé en", "piste terminée", "scan · ouvert", "scan · fermé"):
        assert attendu in journal, (attendu, journal[:600])
