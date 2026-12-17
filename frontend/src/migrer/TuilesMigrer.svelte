<script>
  // 1.0.0 (tranche 4) : tuiles de Migrer dans « À traiter ». Nombres lus dans /api/maison/a-traiter (contrat 4, ids
  // « migrer-… », comptés dans la base de Migrer sans appel à Immich). Une tuile ouvre l'écran Migrer.
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  let { onlu } = $props()
  let tuiles = $state(null)
  let erreur = $state('')
  onMount(async () => {
    try {
      tuiles = (await api.get('/api/maison/a-traiter')).tuiles.filter((t) => t.id.startsWith('migrer-'))
      onlu?.(tuiles.reduce((s, t) => s + (t.nombre || 0), 0))
    } catch (e) { erreur = e.message }
  })
</script>

<section class="mt-8" aria-labelledby="titre-migrer">
  <h2 id="titre-migrer" class="text-lg font-semibold">Migrer</h2>
  {#if tuiles}
    <nav class="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="Files de Migrer">
      {#each tuiles as t (t.id)}
        <a id={t.id} href="#/migrer"
           class={['flex min-h-24 flex-col gap-1 rounded-2xl border p-4 transition-colors hover:border-primary', t.nombre ? 'bg-card' : 'bg-transparent']}>
          <span class={['text-3xl font-light tabular-nums', !t.nombre && 'text-muted-foreground']}>{t.nombre}</span>
          <span class="text-sm text-muted-foreground">{t.nom}</span>
        </a>
      {/each}
    </nav>
  {:else if erreur}
    <p class="ko mt-2 text-sm" role="alert">{erreur}</p>
  {:else}
    <p class="mt-2 text-sm text-muted-foreground">Chargement…</p>
  {/if}
</section>
