<script>
  // 1.0.0 (tranche 4) : la partie « Migrer » de Réglages.
  // - Couper Migrer (réglage de Chambre noire « migrer_coupe ») : l'entrée disparaît du rail, rien ne tourne en fond,
  //   l'encodeur du PC reçoit 409 ; rallumer rend tout tel quel (rien n'est effacé). Montré même quand Migrer est coupé.
  // - Dossiers jamais migrés et passage automatique des demandes : réglages de Transhumance 0.10.3, inchangés
  //   (/api/migrer/reglages), permis aussi en lecture seule (ils ne touchent ni Immich ni le dossier des photos).
  import { onMount } from 'svelte'
  import { api, ErreurApi } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  let { session, relire, ondeconnecte, change } = $props()

  const coupe = $derived(!(session?.modules ?? []).some((m) => m.id === 'migrer'))
  let reglages = $state(null)
  let exclusTexte = $state('')
  let auto = $state(false)
  let message = $state('')
  let erreur = $state('')
  let envoi = $state(false)

  function echec(err, poser) {
    if (err instanceof ErreurApi && err.statut === 401) return ondeconnecte?.()
    poser(err.message)
  }
  function prendre(r) { reglages = r; exclusTexte = r.exclus.join('\n'); auto = r.auto_demandes }
  const exclusSaisis = () => exclusTexte.split('\n').map((x) => x.trim()).filter(Boolean)
  const modifie = $derived(reglages && (exclusSaisis().join('\n') !== reglages.exclus.join('\n') || auto !== reglages.auto_demandes))

  async function enregistrer(ev) {
    ev.preventDefault()
    message = ''; erreur = ''; envoi = true
    try {
      prendre(await api.put('/api/migrer/reglages', { exclus: exclusSaisis(), auto_demandes: auto }))
      message = 'Réglages enregistrés.'
      change?.()
    } catch (err) { echec(err, (m) => (erreur = m)) }
    envoi = false
  }
  async function basculer() {
    message = ''; erreur = ''; envoi = true
    try {
      await api.put('/api/reglages', { migrer_coupe: !coupe })
      message = coupe ? 'Migrer est rallumé.' : 'Migrer est coupé : rien ne tourne, rien n’est effacé.'
      await relire?.()
      change?.()
    } catch (err) { echec(err, (m) => (erreur = m)) }
    envoi = false
  }
  onMount(async () => { try { prendre(await api.get('/api/migrer/reglages')) } catch (err) { echec(err, (m) => (erreur = m)) } })
</script>

<section class="migrer-reglages mt-4 rounded-2xl border bg-card p-5" aria-labelledby="titre-migrer-reglages">
  <p class="etiquette">Migrer</p>
  <h2 id="titre-migrer-reglages" class="mb-1 text-lg font-semibold">Passage vers le stockage d’Immich</h2>
  <div class="mt-2 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-secondary p-4 text-sm">
    <span class="min-w-0"><strong class="font-semibold">{coupe ? 'Migrer est coupé' : 'Migrer est allumé'}</strong>
      <span class="block text-muted-foreground">{coupe
        ? 'L’écran est caché, le passage automatique et la puce vidéo du NAS sont arrêtés, l’encodeur du PC est refusé. Rien n’est effacé.'
        : 'Une fois toute la bibliothèque passée, tu peux couper Migrer : l’écran disparaît, l’état reste.'}</span></span>
    <Button variant="outline" onclick={basculer} disabled={envoi} id="migrer-basculer">{coupe ? 'Rallumer Migrer' : 'Couper Migrer'}</Button>
  </div>
  {#if reglages}
    <form class="mt-4 grid gap-3 text-sm" onsubmit={enregistrer}>
      <label class="grid gap-1" for="migrer-exclus"><span class="font-medium">Dossiers jamais migrés</span>
        <span class="text-xs text-muted-foreground">Un nom de dossier de premier niveau par ligne (ex. Scans). Ils restent dans la bibliothèque externe.</span></label>
      <textarea id="migrer-exclus" class="champ" rows="3" bind:value={exclusTexte} spellcheck="false"></textarea>
      <label class="flex min-h-11 items-start gap-3">
        <input type="checkbox" class="mt-0.5 size-5 flex-none accent-[var(--app)]" bind:checked={auto} />
        <span>Faire passer tout seuls les dossiers demandés
          <span class="block text-xs text-muted-foreground">Demandes reprises de Transhumance (Millésime ne demande plus depuis sa 2.18.0). Envoi et contrôle seulement, jamais de suppression.</span></span>
      </label>
      <div class="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!modifie || envoi}>Enregistrer</Button>
      </div>
    </form>
  {/if}
  {#if message}<p role="status" class="mt-2 text-sm text-muted-foreground">{message}</p>{/if}
  {#if erreur}<p role="alert" class="ko mt-2 text-sm">{erreur}</p>{/if}
</section>
