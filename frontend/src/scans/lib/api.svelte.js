// Dater › Scans (ancien Millésime 2.18.1) dans Chambre noire 1.0.0 : appels à l'API du module (/api/dater-scans/…).
// Copie de lib/api.svelte.js de Millésime ; seuls changements : adresses sous /api/dater-scans/, et la session est
// celle de Chambre noire (App.svelte la remplit ; une réponse 401 la passe à « non connecté », App le voit).
export const session = $state({ connecte: true, version: '', lecture_seule: false, lecture_seule_origine: '' })

async function appel(methode, chemin, corps) {
  const r = await fetch(chemin, {
    method: methode,
    headers: corps ? { 'Content-Type': 'application/json' } : {},
    body: corps ? JSON.stringify(corps) : undefined,
    credentials: 'same-origin',
  })
  if (r.status === 401) {
    session.connecte = false
    throw new Error('Connexion nécessaire.')
  }
  const donnees = r.headers.get('content-type')?.includes('json') ? await r.json() : null
  if (!r.ok) throw new Error(donnees?.detail || `Erreur ${r.status}`)
  return donnees
}

export const api = {
  get: (c) => appel('GET', c),
  post: (c, corps = {}) => appel('POST', c, corps),
  put: (c, corps = {}) => appel('PUT', c, corps),
}

export const visage = (asset, face) => `/api/dater-scans/visage/${asset}/${face}`
export const apercu = (asset) => `/api/dater-scans/apercu/${asset}`

// Lien vers Immich ouvert dans le navigateur. Le serveur renvoie une adresse complète si l'Anneau la connaît
// (tuile « Immich »), sinon un chemin (/photos/…) : Immich est alors cherché sur la même machine, port 2283.
export function versImmich(lien) {
  if (!lien || !lien.startsWith('/')) return lien
  return `http://${location.hostname}:2283${lien}`
}

export function pluriel(n, mot, motPluriel) {
  return `${n} ${n > 1 ? motPluriel || mot + 's' : mot}`
}

// Une date seule (« 12 avr. 2005 »), sans décalage de fuseau.
export function dateJour(iso) {
  if (!iso) return '—'
  const [a, m, j] = iso.slice(0, 10).split('-').map(Number)
  return new Date(a, m - 1, j).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function dateCourte(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

// État du client du PC, interrogé toutes les 10 s pendant un calcul, toutes les 30 s sinon (pas quand l'onglet est
// caché). Lancé par App.svelte quand le module Dater › Scans est actif.
export const pc = $state({ etat: null })
let minuteur = null
export async function suivrePc() {
  clearTimeout(minuteur)
  if (session.connecte && !document.hidden) {
    try { Object.assign(pc, { pourcentage: null, reste_min: null, total: null, fait: null }, await api.get('/api/dater-scans/pc')) } catch {}
  }
  minuteur = setTimeout(suivrePc, pc.etat === 'en_cours' || pc.etat === 'en_attente' ? 10000 : 30000)
}
if (typeof document !== 'undefined') document.addEventListener('visibilitychange', () => !document.hidden && suivrePc())

// Libellés des lignes du journal du module (repris de pages/Journal.svelte de Millésime), pour le journal commun
// de Réglages.
const NOMS = { tag_prefixe: 'libellé des numérisations', synchro_minutes: 'relecture d\'Immich',
               album_non_datees: 'album des non datés', modele_album: 'album par année', libelles: 'libellés suivis' }
export const ACTIONS_REGLAGE = ['reglage_repris', 'reglages_restaures']
export function libelleJournal(j) {
  if (j.action === 'valider') return `Datée ${j.apres.tag?.split('/').pop() ?? ''}` + (j.apres.album ? `, album « ${j.apres.album} »` : '')
    + (j.apres.source ? ` (${j.apres.source})` : '')
  if (j.action === 'plusieurs') return 'Mise de côté : plusieurs années'
  if (j.action === 'nommer') return `Groupe de visages nommé « ${j.apres.nom} »`
  if (j.action === 'detacher') return `Visage retiré de ${j.avant.nom || 'la personne'} (ce n'était pas elle)`
  if (j.action === 'fusionner') return `${j.avant.faces?.length ?? 0} visages rattachés à ${j.apres.cible_nom}`
  if (j.action === 'reglage_repris') return `Réglage « ${NOMS[j.apres.cle] ?? j.apres.cle} » repris de la stack (${j.avant.variable})`
  if (j.action === 'reglages_restaures') return `Réglages restaurés depuis la sauvegarde du ${j.apres.le} (${j.apres.cles?.length ?? 0})`
  return j.action
}
