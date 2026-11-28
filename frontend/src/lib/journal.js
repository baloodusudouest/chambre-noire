// Journal de l'iPhone (0.10.2) : ce que fait la caméra sur l'appareil, gardé dans le stockage du navigateur
// (localStorage, 300 lignes au plus) pour survivre à un rechargement. Lu dans Réglages › Journal de l'iPhone,
// copiable pour le transmettre. Aucune image, aucun nom : des étapes, des durées et des messages d'erreur.
const CLE = 'chambre-noire-journal'
const MAX = 300
let lignes = null

function charger() {
  if (lignes) return lignes
  try { lignes = JSON.parse(localStorage.getItem(CLE) || '[]') } catch { lignes = [] }
  if (!Array.isArray(lignes)) lignes = []
  return lignes
}

let minuterie = 0
function sauver() {
  clearTimeout(minuterie)
  minuterie = setTimeout(() => { try { localStorage.setItem(CLE, JSON.stringify(lignes.slice(-MAX))) } catch { /* stockage plein */ } }, 300)
}

/** Note un évènement : noter('prise', 'préparée en 840 ms (worker)'). */
export function noter(quoi, detail = '') {
  const l = charger()
  const t = new Date()
  l.push(`${t.toLocaleDateString('fr-FR')} ${t.toLocaleTimeString('fr-FR')} · ${quoi}${detail ? ' · ' + detail : ''}`)
  if (l.length > MAX + 50) l.splice(0, l.length - MAX)
  sauver()
}

export function lire() { return charger().slice(-MAX).reverse() }

export function vider() { lignes = []; try { localStorage.removeItem(CLE) } catch { /* rien */ } }

// Une séance de scan restée ouverte au chargement : la page a été rechargée en plein scan (mémoire de l'iPhone ?)
const SEANCE = 'chambre-noire-seance'
export function debutSeance(mode) { try { localStorage.setItem(SEANCE, JSON.stringify({ mode, depuis: Date.now() })) } catch { /* rien */ } }
export function finSeance() { try { localStorage.removeItem(SEANCE) } catch { /* rien */ } }
if (typeof window !== 'undefined') {
  try {
    const s = JSON.parse(localStorage.getItem(SEANCE) || 'null')
    if (s) { noter('rechargement', `page rechargée pendant un scan (${s.mode}, ouvert ${Math.round((Date.now() - s.depuis) / 1000)} s avant) : mémoire de l'iPhone ?`); finSeance() }
  } catch { /* rien */ }
  window.addEventListener('error', (e) => noter('erreur de page', String(e.message || e.error || '').slice(0, 200)))
  window.addEventListener('unhandledrejection', (e) => noter('promesse rejetée', String(e.reason?.message || e.reason || '').slice(0, 200)))
}
