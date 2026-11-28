// Préparation des prises (0.10.0) : confiée à un exemplaire du worker calcul.worker.js pour que la caméra reste
// fluide. Si le worker ne peut pas tourner (OffscreenCanvas absent, OpenCV qui ne démarre pas dans le worker), la
// préparation se fait dans la page, comme avant la 0.10.0 : même code de rendu (rendu.js), même résultat.
// Dans les deux cas, les travaux passent un par un, dans l'ordre des prises.
//
// 0.10.1 : plus d'ImageBitmap. Sur l'iPhone, une image figée de la vidéo par createImageBitmap puis transférée au
// worker arrivait inutilisable (« The object is in an invalid state ») et la caméra pouvait rester noire. L'image
// est maintenant copiée en pixels (ImageData) depuis une toile ; le worker en reçoit une copie, la page garde
// l'original jusqu'à la réponse : si le worker échoue, la même prise est refaite dans la page (rien de perdu),
// et la suite de la séance se prépare dans la page.
import { chargerOpenCV } from './opencv.js'
import { newCanvas, release, toBlob, warp, applyFilter } from './rendu.js'

let travailleur = null
let pret = null            // Promise<boolean> : le worker répond et OpenCV y tourne
let numero = 0
const attentes = new Map()
let filePage = Promise.resolve()

const params = typeof location !== 'undefined' ? new URLSearchParams(location.search) : new URLSearchParams()
// banc d'essai : ?essai&preparation=page force la préparation dans la page ; ?essai&panne=preparation fait échouer le worker
const forcerPage = params.get('preparation') === 'page'
const panneSimulee = params.has('essai') && params.get('panne') === 'preparation'
export const infos = { mode: 'inconnu', raison: '', reprises: 0 }
if (typeof window !== 'undefined' && params.has('essai')) window.__preparation = infos

function passerEnPage(raison) {
  infos.mode = 'page'; infos.raison = raison
  pret = Promise.resolve(false)
  if (travailleur) { try { travailleur.terminate() } catch { /* déjà arrêté */ } }
  travailleur = null
}

function demarrer() {
  if (pret) return pret
  pret = new Promise((ok) => {
    if (forcerPage || typeof Worker === 'undefined') { infos.mode = 'page'; infos.raison = 'forcé ou non pris en charge'; ok(false); return }
    let fini = false
    const conclure = (v, raison = '') => { if (fini) return; fini = true; infos.mode = v ? 'worker' : 'page'; infos.raison = raison; ok(v) }
    const minuterie = setTimeout(() => conclure(false, 'pas de réponse du worker'), 70000)
    try {
      travailleur = new Worker(new URL('./calcul.worker.js', import.meta.url))
    } catch (e) { clearTimeout(minuterie); conclure(false, e.message); return }
    travailleur.onmessage = (e) => {
      const m = e.data || {}
      if (m.type === 'pret') { clearTimeout(minuterie); conclure(!!m.ok, m.raison || ''); return }
      const a = attentes.get(m.id)
      if (!a) return
      attentes.delete(m.id)
      if (m.type === 'fait') a.ok({ source: m.source, rendus: m.rendus })
      else a.ko(new Error(m.message || 'Préparation impossible.'))
    }
    travailleur.onerror = (e) => {
      clearTimeout(minuterie)
      e.preventDefault?.()
      conclure(false, e.message || 'worker en erreur')
      // worker arrêté (mémoire ?) : chaque prise en cours est refaite dans la page (elle a gardé ses pixels)
      for (const a of attentes.values()) a.ko(new Error('worker arrêté'))
      attentes.clear()
      passerEnPage(e.message || 'worker arrêté')
    }
    travailleur.postMessage({ type: 'essai' })
  })
  return pret
}

/** À appeler à l'ouverture de la caméra : le worker charge OpenCV pendant qu'on cadre. */
export function prechauffer() { demarrer() }

/** Pixels (ImageData) d'une image : toile de la page, ImageBitmap (recadrage) ou ImageData. L'entrée est libérée. */
function pixels(image) {
  if (typeof ImageData !== 'undefined' && image instanceof ImageData) return image
  const c = newCanvas(image.width, image.height)
  const x = c.getContext('2d', { willReadFrequently: true })
  x.drawImage(image, 0, 0)
  const d = x.getImageData(0, 0, c.width, c.height)
  release(c)
  if (typeof image.close === 'function') image.close()
  else if (image.getContext) release(image)
  return d
}

async function dansLaPage(donnees, quads, reglages, avecSource) {
  const cv = await chargerOpenCV()
  const toile = newCanvas(donnees.width, donnees.height)
  toile.getContext('2d', { willReadFrequently: true }).putImageData(donnees, 0, 0)
  try {
    const source = avecSource ? await toBlob(toile, 'image/jpeg', reglages.qualite) : null
    const rendus = []
    for (const q of quads) {
      const redresse = warp(cv, toile, q, reglages.tailleMax)
      const filtre = applyFilter(redresse, reglages.filtre, reglages.intensite)
      rendus.push(await toBlob(filtre, 'image/jpeg', reglages.qualite))
      if (filtre !== redresse) release(filtre)
      release(redresse)
      await new Promise((r) => setTimeout(r, 0))     // laisse respirer l'écran entre deux tirages
    }
    return { source, rendus }
  } finally {
    release(toile)
  }
}

function enPage(donnees, q, r, avecSource) {
  const travail = filePage.then(() => dansLaPage(donnees, q, r, avecSource))
  filePage = travail.catch(() => {})
  return travail
}

function parWorker(donnees, q, r, avecSource) {
  return new Promise((ok, ko) => {
    const id = ++numero
    // jamais d'attente sans fin (« Terminer » attend les préparations) : 60 s au plus par prise
    const t = setTimeout(() => { if (attentes.delete(id)) ko(new Error('Préparation trop longue.')) }, 60000)
    attentes.set(id, { ok: (v) => { clearTimeout(t); ok(v) }, ko: (e) => { clearTimeout(t); ko(e) } })
    // copie des pixels (pas de transfert) : la page garde l'original pour refaire la prise si le worker échoue
    travailleur.postMessage({ type: 'preparer', id, image: donnees, quads: q, reglages: r, avecSource, panne: panneSimulee })
  })
}

/**
 * Prépare une image (toile de la page, ImageBitmap ou ImageData) : un rendu JPEG par quadrilatère, et la source
 * en JPEG si avecSource. L'image d'entrée est lue puis libérée. Renvoie {source, rendus}.
 */
export async function preparer(image, quads, reglages, avecSource = true) {
  const r = { qualite: reglages.qualite, tailleMax: reglages.tailleMax, filtre: reglages.filtre, intensite: reglages.intensite }
  const q = quads.map((p) => p.map(({ x, y }) => ({ x, y })))
  const donnees = pixels(image)
  const viaWorker = await demarrer()
  if (viaWorker && travailleur) {
    try {
      return await parWorker(donnees, q, r, avecSource)
    } catch (e) {
      // le worker n'y arrive pas sur cet appareil : la prise est refaite dans la page, et la suite aussi
      infos.reprises++
      passerEnPage('échec du worker : ' + (e?.message || e))
    }
  }
  return enPage(donnees, q, r, avecSource)
}

/**
 * Image figée de la vidéo, en pixels de la caméra : une toile de la page (copie de l'image affichée).
 * 0.10.1 : pas de createImageBitmap(video), qui sur l'iPhone rendait l'image inutilisable dans le worker.
 */
export function capturer(video) {
  const c = newCanvas(video.videoWidth, video.videoHeight)
  c.getContext('2d', { willReadFrequently: true }).drawImage(video, 0, 0, c.width, c.height)
  return c
}
