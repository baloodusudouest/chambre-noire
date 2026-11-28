// Calculs hors de l'écran (0.10.0). 0.10.2 : un seul exemplaire (calcul.js) détecte les tirages à chaque image
// de la caméra (detecteur.js) et prépare les prises (preparation.js) : redressement, filtre, JPEG.
// Avant, tout se faisait dans la page : l'image saccadait pendant la détection et se figeait 1 à 3 s à chaque prise.
// Même code que la page (detection.js, rendu.js) : ce que l'on voit est ce qui part.
//
// Messages reçus :
//   {type: 'essai'}                                         → {type: 'pret', ok, raison?}
//   {type: 'detecter', id, image: ImageData, mode, f}       → {type: 'quads', id, quads} | {type: 'echec', id, message}
//   {type: 'preparer', id, image: ImageData, quads, reglages, avecSource}   (0.10.1 : pixels, plus d'ImageBitmap)
//                                                           → {type: 'fait', id, source?, rendus: [Blob]} | {type: 'echec', id, message, image}
//   (0.10.2 : en cas d'échec, les pixels reçus sont rendus avec la réponse, pour refaire la prise dans la page)
// Les travaux passent l'un après l'autre (une seule image pleine définition en mémoire à la fois).
import { newCanvas, release, toBlob, warp, applyFilter } from './rendu.js'
import { trouverQuads } from './trouver.js'

let cvPret = null

function attendreCv(delai) {
  return new Promise((ok) => {
    const t0 = Date.now(); let accroche = false
    ;(function voir() {
      const c = self.cv
      if (c && c.Mat) return ok(c)
      if (c && typeof c.then === 'function' && !accroche) {
        accroche = true
        c.then((m) => { if (m && m.Mat) { try { delete m.then } catch { /* rien */ } self.cv = m; ok(m) } })
      } else if (c && !accroche) {
        accroche = true; c.onRuntimeInitialized = () => ok(self.cv)
      }
      if (Date.now() - t0 > delai) return ok(null)
      setTimeout(voir, 100)
    })()
  })
}

function chargerCv() {
  if (!cvPret) {
    cvPret = (async () => {
      if (!self.cv) importScripts('/opencv.js')
      const cv = await attendreCv(60000)
      if (!cv) { cvPret = null; throw new Error('Le module de détection ne répond pas.') }
      return cv
    })()
  }
  return cvPret
}

async function preparer({ image, quads, reglages, avecSource, panne }) {
  let etape = 'chargement de la détection'
  try {
    const cv = await chargerCv()
    if (panne) throw new Error('panne simulée (banc d’essai)')
    etape = 'lecture de l’image'
    const toile = newCanvas(image.width, image.height)
    toile.getContext('2d', { willReadFrequently: true }).putImageData(image, 0, 0)
    try {
      etape = 'JPEG de l’original'
      const source = avecSource ? await toBlob(toile, 'image/jpeg', reglages.qualite) : null
      const rendus = []
      for (const q of quads) {
        etape = 'redressement'
        const redresse = warp(cv, toile, q, reglages.tailleMax)
        etape = 'filtre'
        const filtre = applyFilter(redresse, reglages.filtre, reglages.intensite)
        etape = 'JPEG du rendu'
        rendus.push(await toBlob(filtre, 'image/jpeg', reglages.qualite))
        if (filtre !== redresse) release(filtre)
        release(redresse)
      }
      return { source, rendus }
    } finally {
      release(toile)
    }
  } catch (e) {
    // l'étape en cause accompagne le message : il remonte à l'écran si la reprise dans la page échoue aussi
    throw new Error(`${etape} : ${e?.name && e.name !== 'Error' ? e.name + ' — ' : ''}${e?.message || e}`)
  }
}

function detecter({ image, mode, f }) {
  const cv = self.cv
  let mat = null
  try {
    mat = cv.matFromImageData(image)
    return trouverQuads(cv, mat, mode, f)
  } catch { return [] } finally { if (mat) mat.delete() }
}

let file = Promise.resolve()

self.onmessage = (e) => {
  const m = e.data || {}
  if (m.type === 'essai') {
    const ok = typeof OffscreenCanvas !== 'undefined' && !!new OffscreenCanvas(1, 1).getContext('2d') &&
               typeof OffscreenCanvas.prototype.convertToBlob === 'function'
    if (!ok) { self.postMessage({ type: 'pret', ok: false, raison: 'OffscreenCanvas absent' }); return }
    chargerCv().then(() => self.postMessage({ type: 'pret', ok: true }),
                     (err) => self.postMessage({ type: 'pret', ok: false, raison: err.message }))
    return
  }
  if (m.type === 'detecter') {
    file = file.then(() => chargerCv()).then(() => self.postMessage({ type: 'quads', id: m.id, quads: detecter(m) }))
      .catch((err) => self.postMessage({ type: 'echec', id: m.id, message: err?.message || String(err) }))
    return
  }
  if (m.type === 'preparer') {
    file = file.then(() => preparer(m))
      .then((r) => self.postMessage({ type: 'fait', id: m.id, ...r }))
      .catch((err) => {
        const rendre = m.image && m.image.data && m.image.data.buffer.byteLength ? [m.image.data.buffer] : []
        self.postMessage({ type: 'echec', id: m.id, message: err?.message || String(err), image: rendre.length ? m.image : null }, rendre)
      })
  }
}
