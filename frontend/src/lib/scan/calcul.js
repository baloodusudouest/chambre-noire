// Un seul worker de calcul pour la caméra (0.10.2) : détection des tirages et préparation des prises
// (calcul.worker.js), un seul OpenCV en mémoire. La 0.10.0 en lançait deux, plus un troisième dans la page
// en cas de repli : trop pour l'iPhone, qui finissait par couper la caméra.
import { noter } from '../journal.js'

let travailleur = null
let pret = null
let numero = 0
const attentes = new Map()
export const etat = { mode: 'inconnu', raison: '' }

/** Promise<boolean> : le worker répond et son OpenCV tourne. */
export function demarrer() {
  if (pret) return pret
  pret = new Promise((ok) => {
    if (typeof Worker === 'undefined') { conclure(false, 'Worker absent'); return }
    let fini = false
    function conclure(v, raison = '') {
      if (fini) return; fini = true
      etat.mode = v ? 'worker' : 'page'; etat.raison = raison
      noter('calcul', v ? 'worker prêt' : `dans la page (${raison})`)
      ok(v)
    }
    const minuterie = setTimeout(() => conclure(false, 'pas de réponse du worker'), 70000)
    try { travailleur = new Worker(new URL('./calcul.worker.js', import.meta.url)) }
    catch (e) { clearTimeout(minuterie); conclure(false, e.message); return }
    travailleur.onmessage = (e) => {
      const m = e.data || {}
      if (m.type === 'pret') { clearTimeout(minuterie); conclure(!!m.ok, m.raison || ''); return }
      const a = attentes.get(m.id)
      if (!a) return
      attentes.delete(m.id)
      a(m)
    }
    travailleur.onerror = (e) => {
      clearTimeout(minuterie)
      e.preventDefault?.()
      noter('calcul', `worker arrêté : ${e.message || 'sans message'}`)
      conclure(false, e.message || 'worker en erreur')
      arreter(e.message || 'worker arrêté')
    }
    travailleur.postMessage({ type: 'essai' })
  })
  return pret
}

export const actif = () => !!travailleur && etat.mode === 'worker'

/** Arrête le worker : la suite se fait dans la page. Les demandes en cours répondent {type: 'echec'}. */
export function arreter(raison) {
  etat.mode = 'page'; etat.raison = raison
  pret = Promise.resolve(false)
  if (travailleur) { try { travailleur.terminate() } catch { /* déjà arrêté */ } }
  travailleur = null
  for (const a of attentes.values()) a({ type: 'echec', message: raison })
  attentes.clear()
}

/** Envoie une demande ; répond le message du worker ({type: 'quads'|'fait'|'echec', …}). delai en ms. */
export function demander(message, transfert = [], delai = 60000) {
  if (!travailleur) return Promise.resolve({ type: 'echec', message: 'worker absent' })
  return new Promise((ok) => {
    const id = ++numero
    const t = setTimeout(() => { if (attentes.delete(id)) ok({ type: 'echec', message: 'trop long' }) }, delai)
    attentes.set(id, (m) => { clearTimeout(t); ok(m) })
    travailleur.postMessage({ ...message, id }, transfert)
  })
}
