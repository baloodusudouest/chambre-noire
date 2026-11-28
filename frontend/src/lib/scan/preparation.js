// Préparation des prises (redressement, filtre, JPEG) hors de l'écran, dans le worker partagé (calcul.js).
// Si le worker ne tourne pas, la préparation se fait dans la page, comme avant la 0.10.0 : même code de rendu
// (rendu.js), même résultat. Les travaux passent un par un, dans l'ordre des prises.
//
// 0.10.1 : plus d'ImageBitmap (inutilisable dans le worker sur l'iPhone) : la prise est copiée en pixels.
// 0.10.2 : les pixels sont transférés au worker (aucune copie gardée : 48 Mo de moins par prise) ; si le worker
// échoue, il les rend avec sa réponse et la même prise est refaite dans la page.
import { chargerOpenCV } from './opencv.js'
import { newCanvas, release, toBlob, warp, applyFilter } from './rendu.js'
import { demarrer, actif, demander, arreter, etat } from './calcul.js'
import { noter } from '../journal.js'

let filePage = Promise.resolve()

const params = typeof location !== 'undefined' ? new URLSearchParams(location.search) : new URLSearchParams()
// banc d'essai : ?essai&preparation=page force la préparation dans la page ; ?essai&panne=preparation fait échouer le worker
const forcerPage = params.get('preparation') === 'page'
const panneSimulee = params.has('essai') && params.get('panne') === 'preparation'
let enPageDesormais = false
export const infos = {
  get mode() { return forcerPage || enPageDesormais ? 'page' : etat.mode },
  get raison() { return forcerPage ? 'forcé' : etat.raison },
  reprises: 0,
}
if (typeof window !== 'undefined' && params.has('essai')) window.__preparation = infos

/** À appeler à l'ouverture de la caméra : le worker charge OpenCV pendant qu'on cadre. */
export function prechauffer() { if (!forcerPage) demarrer() }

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

/**
 * Prépare une image (toile de la page, ImageBitmap ou ImageData) : un rendu JPEG par quadrilatère, et la source
 * en JPEG si avecSource. L'image d'entrée est lue puis libérée. Renvoie {source, rendus}.
 */
export async function preparer(image, quads, reglages, avecSource = true) {
  const r = { qualite: reglages.qualite, tailleMax: reglages.tailleMax, filtre: reglages.filtre, intensite: reglages.intensite }
  const q = quads.map((p) => p.map(({ x, y }) => ({ x, y })))
  const donnees = pixels(image)
  const t0 = performance.now()
  if (!forcerPage && !enPageDesormais && (await demarrer()) && actif()) {
    const { width, height } = donnees
    const m = await demander({ type: 'preparer', image: donnees, quads: q, reglages: r, avecSource, panne: panneSimulee }, [donnees.data.buffer])
    if (m.type === 'fait') {
      noter('prise', `préparée en ${Math.round(performance.now() - t0)} ms (worker, ${width}×${height})`)
      return { source: m.source, rendus: m.rendus }
    }
    infos.reprises++
    enPageDesormais = true
    noter('prise', `échec du worker (${m.message}) : refaite dans la page`)
    if (!m.image) { arreter('pixels perdus'); throw new Error(m.message || 'Préparation impossible.') }
    const res = await enPage(m.image, q, r, avecSource)
    noter('prise', `préparée en ${Math.round(performance.now() - t0)} ms (page, reprise)`)
    return res
  }
  const res = await enPage(donnees, q, r, avecSource)
  noter('prise', `préparée en ${Math.round(performance.now() - t0)} ms (page)`)
  return res
}

/** Image figée de la vidéo, en pixels de la caméra : une toile de la page (copie de l'image affichée). */
export function capturer(video) {
  const c = newCanvas(video.videoWidth, video.videoHeight)
  c.getContext('2d', { willReadFrequently: true }).drawImage(video, 0, 0, c.width, c.height)
  return c
}
