<script>
  // 1.0.0 : entrée « Dater » du rail. Deux modules, chacun avec ses files en pastilles :
  //  - Dater › Pellicule (ancienne Éphéméride, tranche 3) : Pellicule (analyse, motifs, dossiers), Corrigées ;
  //  - Dater › Scans (ancien Millésime, tranche 2) : À dater, À trancher, Par le nom, Nommer, À vérifier, Reçues.
  // Les écrans des anciennes applis sont repris tels quels. Dans À dater et À trancher, sur iPhone, la pilule du bas
  // s'efface (App.svelte) : un lien « ‹ À traiter » la remplace.
  import Dater from './pages/Dater.svelte'
  import Datables from './pages/Datables.svelte'
  import Nommer from './pages/Nommer.svelte'
  import Verifier from './pages/Verifier.svelte'
  import Recues from './pages/Recues.svelte'
  import Pellicule from '../pellicule/pages/Pellicule.svelte'
  import Corrigees from '../pellicule/pages/Corrigees.svelte'
  import Progression from '../pellicule/components/Progression.svelte'
  import { ecran } from '../pellicule/lib/etat.svelte.js'
  let { page, param = null, actifs = new Set() } = $props()

  const GROUPES = [
    { module: 'dater_pellicule', nom: 'Pellicule', files: [
      { page: 'pellicule', nom: 'À traiter' },
      { page: 'pellicule-corrigees', nom: 'Corrigées' },
    ] },
    { module: 'dater_scans', nom: 'Scans', files: [
      { page: 'dater', nom: 'À dater' },
      { page: 'trancher', nom: 'À trancher' },
      { page: 'datables', nom: 'Par le nom' },
      { page: 'nommer', nom: 'Nommer' },
      { page: 'verifier', nom: 'À vérifier' },
      { page: 'recues', nom: 'Reçues' },
    ] },
  ]
  const groupes = $derived(GROUPES.filter((g) => actifs.has(g.module)))
  const pellicule = $derived(page === 'pellicule' || page === 'pellicule-corrigees')
  $effect(() => { if (pellicule && !ecran.etat) ecran.charger() })
</script>

<div class={pellicule ? 'pellicule' : 'scans'}>
  <p class="mb-3 text-sm md:hidden"><a class="underline underline-offset-4" href="#/a-traiter">‹ À traiter</a></p>
  <nav class="mb-5 grid gap-2" aria-label="Files de Dater">
    {#each groupes as g (g.module)}
      <div class="flex items-center gap-2 overflow-x-auto pb-1" role="group" aria-label={'Dater › ' + g.nom}>
        <span class="etiquette w-20 shrink-0">{g.nom}</span>
        {#each g.files as f (f.page)}
          <a href={'#/' + f.page} aria-current={page === f.page ? 'page' : undefined}
             class="shrink-0 rounded-full border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground
                    aria-[current=page]:border-primary aria-[current=page]:text-foreground">{f.nom}</a>
        {/each}
      </div>
    {/each}
  </nav>
  {#if pellicule}
    {#if ecran.erreur}<p class="ko mb-4 rounded-xl border px-4 py-2 text-sm" role="alert">{ecran.erreur}</p>{/if}
    {#if !ecran.etat}
      <p class="text-muted-foreground">Chargement…</p>
    {:else if page === 'pellicule-corrigees'}
      <Progression />
      <Corrigees />
    {:else}
      <Pellicule />
    {/if}
  {:else if page === 'trancher'}<Dater statut="a_trancher" />
  {:else if page === 'datables'}<Datables />
  {:else if page === 'nommer'}<Nommer cible={param} />
  {:else if page === 'verifier'}<Verifier />
  {:else if page === 'recues'}<Recues />
  {:else}<Dater statut="a_dater" />{/if}
</div>
