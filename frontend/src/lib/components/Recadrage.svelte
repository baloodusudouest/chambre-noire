<script>
  // Recadrage d'une prise à la revue (0.10.0) : l'image d'origine (source) en plein écran, les quatre coins du
  // tirage à déplacer au doigt ou à la souris, une loupe au-dessus du doigt pour viser le coin au pixel près.
  // « Valider » refait le rendu dans l'iPhone (même redressement et même filtre qu'à la prise, preparation.js),
  // puis l'envoie au NAS, qui remplace le rendu et refait la vignette. Rien n'est écrit dans Immich.
  import { onMount, onDestroy } from 'svelte'
  import X from '@lucide/svelte/icons/x'
  import RotateCcw from '@lucide/svelte/icons/rotate-ccw'
  import { Button } from '$lib/components/ui/button/index.js'
  import { REGLAGES } from '$lib/scan/camera.js'
  import { preparer } from '$lib/scan/preparation.js'
  import { orderPts } from '$lib/scan/detection.js'

  let { prise, onfini, onannuler } = $props()

  const LOUPE = 132           // diamètre de la loupe (px d'écran)
  const GROSSI = 3            // grossissement par rapport à l'image affichée
  const SAISIE = 28           // rayon de saisie d'un coin (px d'écran) : assez grand pour le doigt

  let source = null           // Blob de l'image d'origine
  let image = null            // ImageBitmap de la source (loupe)
  let url = $state('')
  let largeur = $state(0), hauteur = $state(0)          // pixels de la source
  let boite = $state()                                  // conteneur de l'image
  let cadre = $state({ x: 0, y: 0, l: 1, h: 1 })        // image affichée dans la boîte (object-contain)
  let coins = $state([])                                // [{x, y}] en pixels de la source : tl, tr, br, bl
  let depart = []                                       // coins reçus (« Coins d'origine »)
  let actif = $state(-1)                                // coin déplacé
  let doigt = $state({ x: 0, y: 0 })                    // position du pointeur dans la boîte
  let loupe = $state()
  let etat = $state('chargement')                       // chargement | pret | calcul | erreur
  let message = $state('')

  const echelle = $derived(cadre.l / (largeur || 1))
  const ecran = (p) => ({ x: cadre.x + p.x * echelle, y: cadre.y + p.y * echelle })
  const points = $derived(coins.map(ecran))
  const trace = $derived(points.length === 4 ? points.map((p) => `${p.x},${p.y}`).join(' ') : '')

  function mesurer() {
    if (!boite || !largeur) return
    const bl = boite.clientWidth, bh = boite.clientHeight
    const s = Math.min(bl / largeur, bh / hauteur)
    cadre = { x: (bl - largeur * s) / 2, y: (bh - hauteur * s) / 2, l: largeur * s, h: hauteur * s }
  }

  onMount(async () => {
    try {
      const r = await fetch(`/api/prises/${prise.id}/source.jpg`, { credentials: 'same-origin' })
      if (!r.ok) throw new Error(r.status === 404 ? 'Image d’origine introuvable sur le NAS.' : `Le NAS a répondu ${r.status}.`)
      source = await r.blob()
      image = await createImageBitmap(source)
      largeur = image.width; hauteur = image.height
      url = URL.createObjectURL(source)
      const c = Array.isArray(prise.coins) && prise.coins.length === 4
        ? prise.coins.map(([x, y]) => ({ x: Number(x), y: Number(y) }))
        : [{ x: 0, y: 0 }, { x: largeur, y: 0 }, { x: largeur, y: hauteur }, { x: 0, y: hauteur }]
      depart = c.map((p) => ({ ...p }))
      coins = c
      etat = 'pret'
      requestAnimationFrame(mesurer)
    } catch (e) { etat = 'erreur'; message = e.message || 'Image d’origine illisible.' }
  })
  onDestroy(() => { if (url) URL.revokeObjectURL(url); try { image?.close() } catch { /* déjà fermée */ } })

  function position(e) {
    const r = boite.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  function saisir(e) {
    if (etat !== 'pret') return
    const p = position(e)
    let meilleur = -1, d = Infinity
    points.forEach((q, i) => { const di = Math.hypot(q.x - p.x, q.y - p.y); if (di < d) { d = di; meilleur = i } })
    if (meilleur < 0 || d > SAISIE * 1.6) return
    actif = meilleur
    doigt = p
    e.currentTarget.setPointerCapture?.(e.pointerId)
    e.preventDefault()
    dessinerLoupe()
  }

  function deplacer(e) {
    if (actif < 0) return
    const p = position(e)
    doigt = p
    const x = Math.max(0, Math.min(largeur, (p.x - cadre.x) / echelle))
    const y = Math.max(0, Math.min(hauteur, (p.y - cadre.y) / echelle))
    coins[actif] = { x, y }
    dessinerLoupe()
  }

  function lacher() { actif = -1 }

  // loupe : la région de la source autour du coin, grossie, avec une croix au centre
  function dessinerLoupe() {
    requestAnimationFrame(() => {
      if (!loupe || actif < 0 || !image) return
      const dpr = window.devicePixelRatio || 1
      if (loupe.width !== LOUPE * dpr) { loupe.width = LOUPE * dpr; loupe.height = LOUPE * dpr }
      const x = loupe.getContext('2d')
      const cote = LOUPE / (echelle * GROSSI)          // pixels de la source montrés dans la loupe
      const c = coins[actif]
      x.fillStyle = '#000'; x.fillRect(0, 0, loupe.width, loupe.height)
      x.imageSmoothingQuality = 'high'
      x.drawImage(image, c.x - cote / 2, c.y - cote / 2, cote, cote, 0, 0, loupe.width, loupe.height)
      // bords du tirage voisins du coin
      const k = loupe.width / cote
      const vers = (p) => ({ x: (p.x - c.x) * k + loupe.width / 2, y: (p.y - c.y) * k + loupe.height / 2 })
      x.strokeStyle = '#4fc1c9'; x.lineWidth = 2 * dpr
      for (const voisin of [coins[(actif + 3) % 4], coins[(actif + 1) % 4]]) {
        const a = vers(c), b = vers(voisin)
        x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.stroke()
      }
      x.strokeStyle = '#fff'; x.lineWidth = 1 * dpr
      const m = loupe.width / 2
      x.beginPath(); x.moveTo(m - 12 * dpr, m); x.lineTo(m + 12 * dpr, m); x.moveTo(m, m - 12 * dpr); x.lineTo(m, m + 12 * dpr); x.stroke()
    })
  }
  // loupe au-dessus du doigt (en dessous s'il est trop haut), jamais hors de l'écran
  const placeLoupe = $derived.by(() => {
    const l = boite?.clientWidth ?? 0
    const haut = doigt.y - LOUPE - 48 < 0
    return {
      x: Math.max(4, Math.min(l - LOUPE - 4, doigt.x - LOUPE / 2)),
      y: haut ? doigt.y + 48 : doigt.y - LOUPE - 48,
    }
  })

  function reinitialiser() { coins = depart.map((p) => ({ ...p })) }

  async function valider() {
    if (etat !== 'pret') return
    etat = 'calcul'; message = ''
    try {
      const q = orderPts(coins.map((p) => ({ ...p })))
      const reglages = { ...REGLAGES, filtre: prise.filtre || REGLAGES.filtre, intensite: prise.intensite ?? REGLAGES.intensite }
      const { rendus } = await preparer(await createImageBitmap(source), [q], reglages, false)
      const corps = new FormData()
      corps.append('coins', JSON.stringify(q.map((p) => [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10])))
      corps.append('rendu', rendus[0], `${prise.id}-rendu.jpg`)
      const r = await fetch(`/api/prises/${prise.id}/recadrage`, { method: 'POST', body: corps, credentials: 'same-origin' })
      let donnees = null
      try { donnees = await r.json() } catch { /* sans contenu */ }
      if (!r.ok) throw new Error(donnees?.detail || `Le NAS a répondu ${r.status}.`)
      onfini?.(donnees)
    } catch (e) { etat = 'pret'; message = e.message || 'Recadrage impossible.' }
  }

  function touche(e) { if (e.key === 'Escape') onannuler?.() }
</script>

<svelte:window onresize={mesurer} onkeydown={touche} />

<div class="fixed inset-0 z-50 flex flex-col bg-black text-white" role="dialog" aria-label="Recadrer la photo">
  <div class="flex items-center justify-between gap-2 px-4 pt-[calc(0.75rem+env(safe-area-inset-top))] pb-2">
    <button type="button" onclick={() => onannuler?.()} class="rounded-full bg-white/10 p-2" aria-label="Fermer sans recadrer"><X class="size-5" /></button>
    <p class="text-sm text-white/80">Place les 4 coins sur ceux du tirage</p>
    <span class="w-9"></span>
  </div>

  <div bind:this={boite} class="relative min-h-0 flex-1 touch-none select-none"
       onpointerdown={saisir} onpointermove={deplacer} onpointerup={lacher} onpointercancel={lacher}>
    {#if url}
      <img src={url} alt="Photo d’origine" draggable="false" onload={mesurer}
           class="pointer-events-none absolute" style="left:{cadre.x}px; top:{cadre.y}px; width:{cadre.l}px; height:{cadre.h}px" />
    {/if}
    {#if etat !== 'chargement' && etat !== 'erreur' && points.length === 4}
      <svg class="pointer-events-none absolute inset-0 size-full" aria-hidden="true">
        <path fill="rgba(0,0,0,.55)" fill-rule="evenodd"
              d="M{cadre.x},{cadre.y}h{cadre.l}v{cadre.h}h{-cadre.l}Z M{trace.replaceAll(' ', ' L')}Z" />
        <polygon points={trace} fill="none" stroke="#4fc1c9" stroke-width="2" />
        {#each points as p, i}
          <circle cx={p.x} cy={p.y} r={actif === i ? 6 : 11} fill={actif === i ? 'transparent' : 'rgba(79,193,201,.35)'} stroke="#4fc1c9" stroke-width="2.5" />
        {/each}
      </svg>
      {#each points as p, i}
        <span class="absolute block size-14 -translate-x-1/2 -translate-y-1/2 rounded-full" style="left:{p.x}px; top:{p.y}px"
              data-coin={i} aria-hidden="true"></span>
      {/each}
    {/if}
    {#if actif >= 0}
      <canvas bind:this={loupe} class="pointer-events-none absolute rounded-full border-2 border-white shadow-2xl"
              style="left:{placeLoupe.x}px; top:{placeLoupe.y}px; width:{LOUPE}px; height:{LOUPE}px" aria-hidden="true"></canvas>
    {/if}
    {#if etat === 'chargement'}<p class="absolute inset-x-0 top-1/2 text-center text-sm" role="status">Chargement de l’image d’origine…</p>{/if}
    {#if etat === 'erreur'}<p class="absolute inset-x-4 top-1/2 text-center text-sm text-destructive" role="alert">{message}</p>{/if}
  </div>

  <div class="flex flex-wrap items-center justify-between gap-2 px-4 pt-3 pb-[calc(1rem+env(safe-area-inset-bottom))]">
    <Button variant="outline" onclick={reinitialiser} disabled={etat !== 'pret'} class="border-white/30 bg-transparent text-white">
      <RotateCcw class="size-4" /> Coins d’origine
    </Button>
    {#if message && etat !== 'erreur'}<p class="order-last w-full text-sm text-destructive" role="alert">{message}</p>{/if}
    <Button onclick={valider} disabled={etat !== 'pret'}>{etat === 'calcul' ? 'Recadrage…' : 'Valider'}</Button>
  </div>
</div>
