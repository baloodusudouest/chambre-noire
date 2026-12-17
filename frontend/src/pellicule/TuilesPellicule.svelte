<script>
  // 1.0.0 (tranche 3) : tuiles de Dater › Pellicule dans « À traiter » (mêmes motifs que l'écran d'Éphéméride).
  // Ids « pellicule-… » : ceux de /api/maison/a-traiter (contrat 4). Une tuile ouvre l'écran Pellicule sur son filtre.
  import { ecran } from './lib/etat.svelte.js'
  let { onlu } = $props()
  const e = $derived(ecran.etat)
  $effect(() => { if (!ecran.etat) ecran.charger() })
  $effect(() => { if (e) onlu?.(e.a_traiter) })
  const tuiles = $derived(e ? [
    { id: 'ecart', nom: 'Écarts de date', n: e.compte['écart'] },
    { id: 'sans-date', nom: 'Sans date', n: e.compte['sans date'] },
    { id: 'a-trancher', nom: 'À trancher (nom ≠ dossier)', n: e.compte['à trancher'] },
    { id: 'extension', nom: 'Extension incorrecte', n: e.dossiers.flatMap((d) => d.photos).filter((p) => p.vrai_ext).length },
    { id: 'abime', nom: 'Fichiers abîmés', n: e.compte['abîmé'] },
  ] : [])
</script>

<section class="pellicule mt-8" aria-labelledby="titre-pellicule">
  <h2 id="titre-pellicule" class="text-lg font-semibold">Dater la Pellicule</h2>
  {#if e}
    <p class="mt-1 text-sm text-muted-foreground">
      {e.scanned_at ? `Analyse du ${e.scanned_at} · ${e.a_traiter} photo${e.a_traiter > 1 ? 's' : ''} à traiter · ${e.nb_corrigees} corrigée${e.nb_corrigees > 1 ? 's' : ''}`
                    : 'Pas encore d’analyse de la Pellicule.'}
      {e.dossier_present ? '' : ' Dossier introuvable.'}
    </p>
    <nav class="mt-3 grid grid-cols-2 gap-3 md:grid-cols-5" aria-label="Files de Dater › Pellicule">
      {#each tuiles as t (t.id)}
        <a id={'pellicule-' + t.id} href={'#/pellicule?tuile=' + t.id}
           class={['flex min-h-24 flex-col gap-1 rounded-2xl border p-4 transition-colors hover:border-primary', t.n ? 'bg-card' : 'bg-transparent']}>
          <span class={['chiffre text-3xl', !t.n && 'text-muted-foreground']}>{t.n}</span>
          <span class="text-sm text-muted-foreground">{t.nom}</span>
        </a>
      {/each}
    </nav>
  {:else if ecran.erreur}
    <p class="ko mt-2 text-sm" role="alert">{ecran.erreur}</p>
  {:else}
    <p class="mt-2 text-sm text-muted-foreground">Chargement…</p>
  {/if}
</section>
