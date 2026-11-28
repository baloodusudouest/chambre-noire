// Détection des tirages hors de l'écran (0.10.0 ; 0.10.2 : worker partagé, calcul.js). Le worker reçoit l'image
// réduite (~420 px) de chaque instant et rend les quadrilatères. La page ne fait plus qu'afficher la vidéo.
// Si le worker ne tourne pas, camera.js détecte dans la page comme avant (même code, trouver.js).
import { demarrer, actif, demander, etat } from './calcul.js'

const forcerPage = typeof location !== 'undefined' && new URLSearchParams(location.search).get('detection') === 'page'
export const infos = {
  get mode() { return forcerPage ? 'page' : etat.mode },
  get raison() { return forcerPage ? 'forcé' : etat.raison },
}
if (typeof window !== 'undefined' && new URLSearchParams(location.search).has('essai')) window.__detection = infos

/** Promise<boolean> : la détection peut se faire dans le worker. */
export async function demarrerDetecteur() { return forcerPage ? false : demarrer() }

export const detecteurActif = () => !forcerPage && actif()

/** Quadrilatères (en pixels de la caméra) de l'image réduite ; [] si rien ou si le worker s'est arrêté. */
export async function detecter(image, mode, f) {
  const m = await demander({ type: 'detecter', image, mode, f }, [image.data.buffer], 10000)
  return m.type === 'quads' ? m.quads : []
}
