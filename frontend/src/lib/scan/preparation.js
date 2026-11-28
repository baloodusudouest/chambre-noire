// Préparation des prises (0.10.0) : confiée à un exemplaire du worker calcul.worker.js pour que la caméra reste fluide.
// Si le worker ne peut pas tourner (OffscreenCanvas absent, OpenCV qui ne démarre pas dans le worker), la
// préparation se fait dans la page, comme avant la 0.10.0 : même code de rendu (rendu.js), même résultat.
// Dans les deux cas, les travaux passent un par un, dans l'ordre des prises.
import { chargerOpenCV } from './opencv.js'
import { newCanvas, release, toBlob, warp, applyFilter } from './rendu.js'

let travailleur = null
let pret = null            // Promise<boolean> : le worker répond et OpenCV y tourne
let numero = 0
const attentes = new Map()
let filePage = Promise.resolve()

// banc d'essai : ?essai&preparation=page force la préparation dans la page
const forcerPage = typeof location !== 'undefined' && new URLSearchParams(location.search).get('preparation') === 'page'
export const infos = { mode: 'inconnu', raison: '' }
if (typeof window !== 'undefined' && new URLSearchParams(location.search).has('essai')) window.__preparation = infos

function demarrer() {
  if (pret) return pret
  pret = new Promise((ok) => {
    if (forcerPage || typeof Worker === 'undefined' || typeof createImageBitmap === 'undefined') { infos.mode = 'page'; infos.raison = 'forcé ou non pris en charge'; ok(false); return }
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
      // worker arrêté (mémoire ?) : les travaux en cours sont perdus, on repart dans la page pour la suite
      for (const a of attentes.values()) a.ko(new Error('Préparation interrompue : refais cette prise.'))
      attentes.clear()
      try { travailleur.terminate() } catch { /* déjà arrêté */ }
      travailleur = null
      pret = Promise.resolve(false)
    }
    travailleur.postMessage({ type: 'essai' })
  })
  return pret
}

/** À appeler à l'ouverture de la caméra : le worker charge OpenCV pendant qu'on cadre. */
export function prechauffer() { demarrer() }

async function dansLaPage(image, quads, reglages, avecSource) {
  const cv = await chargerOpenCV()
  const toile = newCanvas(image.width, image.height)
  toile.getContext('2d').drawImage(image, 0, 0)
  if (typeof image.close === 'function') image.close(); else release(image)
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

/**
 * Prépare une image (ImageBitmap de préférence, sinon une toile) : un rendu JPEG par quadrilatère, et la
 * source en JPEG si avecSource. L'image est fermée (ou vidée) une fois lue. Renvoie {source, rendus}.
 */
export async function preparer(image, quads, reglages, avecSource = true) {
  const r = { qualite: reglages.qualite, tailleMax: reglages.tailleMax, filtre: reglages.filtre, intensite: reglages.intensite }
  const q = quads.map((p) => p.map(({ x, y }) => ({ x, y })))
  const viaWorker = await demarrer()
  if (viaWorker && travailleur && typeof ImageBitmap !== 'undefined' && image instanceof ImageBitmap) {
    return new Promise((ok, ko) => {
      const id = ++numero
      // jamais d'attente sans fin (« Terminer » attend les préparations) : 60 s au plus par prise
      const t = setTimeout(() => { if (attentes.delete(id)) ko(new Error('Préparation trop longue.')) }, 60000)
      attentes.set(id, { ok: (v) => { clearTimeout(t); ok(v) }, ko: (e) => { clearTimeout(t); ko(e) } })
      travailleur.postMessage({ type: 'preparer', id, image, quads: q, reglages: r, avecSource }, [image])
    })
  }
  const travail = filePage.then(() => dansLaPage(image, q, r, avecSource))
  filePage = travail.catch(() => {})
  return travail
}

/** Image figée de la vidéo, au plus vite (ImageBitmap ; une toile si createImageBitmap manque). */
export async function capturer(video) {
  if (typeof createImageBitmap === 'function') {
    try { return await createImageBitmap(video) } catch { /* certains iOS refusent la vidéo directe */ }
  }
  const c = newCanvas(video.videoWidth, video.videoHeight)
  c.getContext('2d').drawImage(video, 0, 0, c.width, c.height)
  if (typeof createImageBitmap === 'function') {
    try { const b = await createImageBitmap(c); release(c); return b } catch { /* on garde la toile */ }
  }
  return c
}
