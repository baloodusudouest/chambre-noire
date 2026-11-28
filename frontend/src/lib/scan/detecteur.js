// Détection des tirages hors de l'écran (0.10.0) : un exemplaire du worker calcul.worker.js reçoit l'image
// réduite (~420 px) de chaque instant et rend les quadrilatères. La page ne fait plus qu'afficher la vidéo.
// Si le worker ne démarre pas, camera.js détecte dans la page comme avant (même code, trouver.js).
let travailleur = null
let pret = null
let numero = 0
const attentes = new Map()

const forcerPage = typeof location !== 'undefined' && new URLSearchParams(location.search).get('detection') === 'page'
export const infos = { mode: 'inconnu', raison: '' }
if (typeof window !== 'undefined' && new URLSearchParams(location.search).has('essai')) window.__detection = infos

/** Promise<boolean> : le worker de détection répond et son OpenCV tourne. */
export function demarrerDetecteur() {
  if (pret) return pret
  pret = new Promise((ok) => {
    if (forcerPage || typeof Worker === 'undefined') { infos.mode = 'page'; infos.raison = 'forcé ou non pris en charge'; ok(false); return }
    let fini = false
    const conclure = (v, raison = '') => { if (fini) return; fini = true; infos.mode = v ? 'worker' : 'page'; infos.raison = raison; ok(v) }
    const minuterie = setTimeout(() => conclure(false, 'pas de réponse du worker'), 70000)
    try { travailleur = new Worker(new URL('./calcul.worker.js', import.meta.url)) }
    catch (e) { clearTimeout(minuterie); conclure(false, e.message); return }
    travailleur.onmessage = (e) => {
      const m = e.data || {}
      if (m.type === 'pret') { clearTimeout(minuterie); conclure(!!m.ok, m.raison || ''); return }
      const a = attentes.get(m.id)
      if (!a) return
      attentes.delete(m.id)
      a(m.type === 'quads' ? m.quads : [])
    }
    travailleur.onerror = (e) => {
      clearTimeout(minuterie)
      e.preventDefault?.()
      conclure(false, e.message || 'worker en erreur')
      for (const a of attentes.values()) a([])
      attentes.clear()
      try { travailleur.terminate() } catch { /* déjà arrêté */ }
      travailleur = null
      pret = Promise.resolve(false)
      infos.mode = 'page'
    }
    travailleur.postMessage({ type: 'essai' })
  })
  return pret
}

/** Le worker est-il toujours là (il peut s'arrêter en cours de route) ? */
export const detecteurActif = () => !!travailleur && infos.mode === 'worker'

/** Quadrilatères (en pixels de la caméra) de l'image réduite ; [] si rien ou si le worker s'est arrêté. */
export function detecter(image, mode, f) {
  if (!travailleur) return Promise.resolve([])
  return new Promise((ok) => {
    const id = ++numero
    attentes.set(id, ok)
    travailleur.postMessage({ type: 'detecter', id, image, mode, f }, [image.data.buffer])
  })
}
