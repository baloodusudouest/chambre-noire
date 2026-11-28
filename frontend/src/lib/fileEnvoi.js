// File d'envoi de l'iPhone (étape 2). Chaque prise est d'abord écrite dans le stockage de l'iPhone
// (IndexedDB), puis envoyée au NAS. Elle n'est effacée de l'iPhone qu'après la réponse 201 du NAS
// (accusé de réception). Ce qui peut arriver pendant une rafale :
//  - réseau coupé, Tailscale qui décroche, NAS lent : nouvel essai, de plus en plus espacé (2 s → 30 s) ;
//  - session expirée (401) : la file s'arrête et demande la connexion, puis repart toute seule ;
//  - prise refusée (422, image illisible) : gardée sur l'iPhone, montrée dans « À traiter » ;
//  - appli fermée ou écran verrouillé : la file repart à la réouverture (rien n'est perdu).
// L'identifiant de chaque prise est fixé ici : un renvoi ne crée jamais de doublon sur le NAS.

const BASE = 'chambre-noire'
const MAGASIN = 'file'        // fiches légères : {id, meta, ajoutee, refusee?} — jamais d'image (0.10.0)
const IMAGES = 'images'       // images de chaque prise : {id, rendu, source}
const VERSION = 2
const PAUSES = [2000, 5000, 15000, 30000]

let base = null
let enCours = false
let minuterie = 0
let echecs = 0
const abonnes = new Set()
export const etat = { surIphone: 0, refusees: 0, envoi: false, connexion: false, horsLigne: false, erreur: '' }

/**
 * 0.10.0 : les images vivent à part. Avant, compter ou lister la file relisait toutes les photos en attente
 * (plusieurs Mo chacune) : l'appli ralentissait à mesure que la file grandissait. Passage de la version 1
 * (fiche et images ensemble) à la version 2 au premier lancement, sans rien perdre.
 */
function ouvrir() {
  if (base) return base
  base = new Promise((ok, ko) => {
    const r = indexedDB.open(BASE, VERSION)
    r.onupgradeneeded = (e) => {
      const db = r.result
      const fiches = db.objectStoreNames.contains(MAGASIN) ? r.transaction.objectStore(MAGASIN) : db.createObjectStore(MAGASIN, { keyPath: 'id' })
      if (!db.objectStoreNames.contains(IMAGES)) db.createObjectStore(IMAGES, { keyPath: 'id' })
      if (e.oldVersion < 2 && e.oldVersion > 0) {
        const images = r.transaction.objectStore(IMAGES)
        fiches.openCursor().onsuccess = (ev) => {
          const c = ev.target.result
          if (!c) return
          const { rendu, source, ...fiche } = c.value
          if (rendu) images.put({ id: fiche.id, rendu, source: source || null })
          c.update(fiche)
          c.continue()
        }
      }
    }
    r.onsuccess = () => ok(r.result)
    r.onerror = () => { base = null; ko(r.error) }
    r.onblocked = () => { base = null; ko(new Error('Chambre noire est ouverte dans un autre onglet : ferme-le.')) }
  })
  return base
}

/** faire(magasins) reçoit {fiches, images} ; renvoie le résultat de la requête rendue (s'il y en a une). */
async function transaction(mode, faire, magasins = [MAGASIN]) {
  const db = await ouvrir()
  return new Promise((ok, ko) => {
    const tx = db.transaction(magasins, mode)
    const m = { fiches: magasins.includes(MAGASIN) ? tx.objectStore(MAGASIN) : null, images: magasins.includes(IMAGES) ? tx.objectStore(IMAGES) : null }
    const resultat = faire(m)
    tx.oncomplete = () => ok(resultat?.result)
    tx.onerror = () => ko(tx.error)
    tx.onabort = () => ko(tx.error || new Error('Stockage de l’iPhone plein ?'))
  })
}

/** Fiches seules (aucune image lue). */
const fiches = () => transaction('readonly', (m) => m.fiches.getAll())
const images = (id) => transaction('readonly', (m) => m.images.get(id), [IMAGES])

function prevenir() { for (const f of abonnes) f({ ...etat }) }

export function abonner(f) {
  abonnes.add(f)
  f({ ...etat })
  return () => abonnes.delete(f)
}

async function recompter() {
  const liste = await fiches()
  etat.surIphone = liste.length
  etat.refusees = liste.filter((p) => p.refusee).length
  prevenir()
}

/** Identifiant de prise ou de section : 22 caractères aléatoires, sûrs dans une adresse. */
export function nouvelId() {
  const o = crypto.getRandomValues(new Uint8Array(16))
  return btoa(String.fromCharCode(...o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/** Garde une prise sur l'iPhone puis lance l'envoi. meta : {section, mode, ordre, coins, rotation, filtre…} ;
 *  0.11.0 : rendu = null (le NAS le fait), source = l'original en JPEG. */
export async function ajouter(meta, rendu, source = null) {
  const id = meta.id || nouvelId()
  const fiche = { id, meta: { ...meta, id, prise_le: meta.prise_le || new Date().toISOString() }, ajoutee: Date.now() }
  await transaction('readwrite', (m) => { m.images.put({ id, rendu, source }); m.fiches.put(fiche) }, [MAGASIN, IMAGES])
  await recompter()
  pousser()
  return id
}

function plusTard(ms) {
  clearTimeout(minuterie)
  minuterie = setTimeout(pousser, ms)
}

/** Envoie ce qui attend sur l'iPhone, une prise à la fois, dans l'ordre d'arrivée. */
export async function pousser() {
  if (enCours) return
  enCours = true
  clearTimeout(minuterie)
  try {
    const liste = (await fiches()).filter((p) => !p.refusee).sort((a, b) => a.ajoutee - b.ajoutee)
    for (const fiche of liste) {
      etat.envoi = true; prevenir()
      const img = await images(fiche.id)          // une seule prise en mémoire à la fois
      if (!img || (!img.rendu && !img.source)) {  // images perdues (stockage vidé par iOS) : fiche refusée, montrée
        await transaction('readwrite', (m) => m.fiches.put({ ...fiche, refusee: 'Images effacées de l’iPhone.' }))
        await recompter()
        continue
      }
      const prise = { ...fiche, rendu: img.rendu, source: img.source }
      const corps = new FormData()
      corps.append('meta', JSON.stringify(prise.meta))
      // 0.11.0 : plus de rendu fait dans l'iPhone (le NAS le fait) ; une prise d'avant la mise à jour en a encore un
      if (prise.rendu) corps.append('rendu', prise.rendu, `${prise.id}-rendu.jpg`)
      if (prise.source) corps.append('source', prise.source, `${prise.id}-source.jpg`)
      let r
      try {
        r = await fetch('/api/prises', { method: 'POST', body: corps, credentials: 'same-origin' })
      } catch {
        etat.horsLigne = true; etat.erreur = 'NAS injoignable : nouvel essai bientôt.'
        plusTard(PAUSES[Math.min(echecs++, PAUSES.length - 1)])
        return
      }
      etat.horsLigne = false
      if (r.status === 201) {
        await transaction('readwrite', (m) => { m.fiches.delete(prise.id); m.images.delete(prise.id) }, [MAGASIN, IMAGES])   // accusé de réception : effacé de l'iPhone
        echecs = 0; etat.erreur = ''
        await recompter()
        continue
      }
      if (r.status === 401) {
        etat.connexion = true; etat.erreur = 'Connexion nécessaire : les prises attendent sur l’iPhone.'
        return
      }
      if (r.status === 422) {
        let detail = ''
        try { detail = (await r.json()).detail } catch { /* sans détail */ }
        await transaction('readwrite', (m) => m.fiches.put({ ...fiche, refusee: detail || 'Prise refusée par le NAS.' }))
        await recompter()
        continue
      }
      etat.erreur = `Le NAS a répondu ${r.status} : nouvel essai bientôt.`
      plusTard(PAUSES[Math.min(echecs++, PAUSES.length - 1)])
      return
    }
  } finally {
    enCours = false
    etat.envoi = false
    prevenir()
  }
}

/** À appeler après une connexion réussie. */
export function reprendre() {
  etat.connexion = false
  echecs = 0
  pousser()
}

export async function refusees() {
  return (await fiches()).filter((p) => p.refusee)
}

export async function abandonner(id) {
  await transaction('readwrite', (m) => { m.fiches.delete(id); m.images.delete(id) }, [MAGASIN, IMAGES])
  await recompter()
}

// La file repart d'elle-même : au lancement, au retour du réseau, au retour au premier plan, et toutes les 30 s.
if (typeof window !== 'undefined') {
  window.addEventListener('online', () => { echecs = 0; pousser() })
  document.addEventListener('visibilitychange', () => { if (!document.hidden) pousser() })
  setInterval(() => { if (!enCours && etat.surIphone) pousser() }, 30000)
  recompter().then(pousser).catch(() => { etat.erreur = 'Stockage de l’iPhone indisponible.'; prevenir() })
  if (new URLSearchParams(location.search).has('essai')) window.__fileEnvoi = { ajouter, pousser, reprendre, etat, refusees, nouvelId, fiches }
}
