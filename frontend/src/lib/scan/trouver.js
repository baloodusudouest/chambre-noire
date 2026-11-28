// Quadrilatères des tirages dans une image réduite (cv.Mat RGBA), pour un mode de prise. Même règle partout
// (worker de détection et repli dans la page) : tirage seul (findPrintNested) ou page d'album (findPrint multi),
// rempli à plus de 88 %. f : facteur de réduction (coordonnées rendues en pixels de la caméra).
import { findPrint, findPrintNested } from './detection.js'

export function trouverQuads(cv, mat, mode, f) {
  if (mode === 'page') {
    const r = findPrint(cv, mat, true)
    return (r ? r.prints : []).filter((p) => p.fill > 0.88).map((p) => p.pts.map((q) => ({ x: q.x / f, y: q.y / f })))
  }
  const r = findPrintNested(cv, mat)
  return r && r.fill > 0.88 ? [r.pts.map((p) => ({ x: p.x / f, y: p.y / f }))] : []
}
