// Détection des tirages hors de l'écran (0.10.0 ; 0.11.0 : détection seule). Un seul exemplaire (calcul.js) reçoit
// l'image réduite (~420 px) de chaque instant et rend les quadrilatères ; la page ne fait plus qu'afficher la vidéo.
// Le redressement et le filtre se font au NAS depuis la 0.11.0 (décision de Julien du 28/11/2026) : plus rien de
// lourd sur l'iPhone, plus d'OffscreenCanvas.
//
// Messages reçus :
//   {type: 'essai'}                                         → {type: 'pret', ok, raison?}
//   {type: 'detecter', id, image: ImageData, mode, f}       → {type: 'quads', id, quads} | {type: 'echec', id, message}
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
    chargerCv().then(() => self.postMessage({ type: 'pret', ok: true }),
                     (err) => self.postMessage({ type: 'pret', ok: false, raison: err.message }))
    return
  }
  if (m.type === 'detecter') {
    file = file.then(() => chargerCv()).then(() => self.postMessage({ type: 'quads', id: m.id, quads: detecter(m) }))
      .catch((err) => self.postMessage({ type: 'echec', id: m.id, message: err?.message || String(err) }))
  }
}
