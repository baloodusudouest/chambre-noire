<script>
  // 1.0.0 (tranche 3) : la partie « Dater › Pellicule » de Réglages (reprise de pages/Reglages.svelte d'Éphéméride) :
  // dossier analysé, tolérance, ce que deviennent les vidéos converties, corrections.csv à télécharger.
  // La restauration est celle de Chambre noire ; le journal est montré dans le journal commun (sans Annuler).
  import { onMount } from 'svelte'
  import Download from '@lucide/svelte/icons/download'
  import { ecran } from './lib/etat.svelte.js'
  import { api, ErreurApi } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  let { change } = $props()

  let vue = $state(null)
  let sousDossier = $state('')
  let tolerance = $state(1)
  let message = $state('')
  let erreur = $state('')
  let envoi = $state(false)

  function echec(err, poser) {
    if (err instanceof ErreurApi && err.statut === 401) return ecran.ondeconnecte()
    poser(err.message)
  }
  function remplir(v) {
    vue = v
    sousDossier = v.reglages.sous_dossier
    tolerance = v.reglages.tolerance_jours
  }
  async function charger() {
    try { remplir(await api.get('/api/dater-pellicule/reglages')) } catch (err) { echec(err, (m) => (erreur = m)) }
  }
  const modifie = $derived(vue && (sousDossier.trim() !== vue.reglages.sous_dossier || Number(tolerance) !== vue.reglages.tolerance_jours))
  async function enregistrer(ev) {
    ev.preventDefault()
    erreur = ''; message = ''; envoi = true
    try {
      remplir(await api.put('/api/dater-pellicule/reglages', { sous_dossier: sousDossier, tolerance_jours: tolerance ?? '' }))
      message = 'Réglages enregistrés. Relancer l’analyse pour les appliquer à la liste.'
      ecran.etat = null
      change?.()
    } catch (err) { echec(err, (m) => (erreur = m)) }
    envoi = false
  }
  onMount(charger)
</script>

<section class="pellicule mt-4 rounded-2xl border bg-card p-5" aria-labelledby="titre-dater-pellicule">
  <p class="etiquette">Dater › Pellicule</p>
  <h2 id="titre-dater-pellicule" class="mb-1 text-lg font-semibold">Règles</h2>
  <p class="mb-3 text-sm text-muted-foreground">Prennent effet tout de suite, sans redémarrer ; la liste change à la prochaine analyse.</p>
  {#if vue}
    <form class="grid gap-3 text-sm" onsubmit={enregistrer}>
      <label class="grid gap-1 sm:grid-cols-[12rem_1fr] sm:items-center">
        <span class="text-muted-foreground">Dossier analysé</span>
        <input class="champ w-full min-w-0" name="sous_dossier" bind:value={sousDossier} autocomplete="off" spellcheck="false" />
      </label>
      <p class="-mt-2 text-xs text-muted-foreground sm:ml-[12.75rem]">Dans le dossier des photos ; vide : le dossier entier.{vue.fixes.dossier_present ? '' : ' Introuvable pour l’instant.'}</p>
      <label class="grid gap-1 sm:grid-cols-[12rem_1fr] sm:items-center">
        <span class="text-muted-foreground">Tolérance (jours)</span>
        <input class="champ w-28" name="tolerance_jours" type="number" min="0" max={vue.tolerance_max} step="1" inputmode="numeric" bind:value={tolerance} />
      </label>
      <p class="-mt-2 text-xs text-muted-foreground sm:ml-[12.75rem]">Écart permis entre la date de la photo et celle du dossier.</p>
      <div class="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!modifie || envoi}>Enregistrer</Button>
        {#if message}<span role="status" class="text-muted-foreground">{message}</span>{/if}
        {#if erreur}<span role="alert" class="ko">{erreur}</span>{/if}
      </div>
    </form>
    <dl class="mt-4 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 border-t pt-3 text-sm">
      <dt class="text-muted-foreground">Vidéos converties</dt>
      <dd>{vue.fixes.originaux_gardes ? 'l’original est gardé à part' : 'l’original est supprimé après vérification du MP4'}</dd>
    </dl>
  {:else if erreur}
    <p role="alert" class="ko text-sm">{erreur}</p>
  {/if}
  <div class="mt-4 border-t pt-3">
    <Button variant="outline" href="/api/dater-pellicule/journal.csv" download="corrections.csv"><Download aria-hidden="true" />Télécharger corrections.csv</Button>
  </div>
</section>
