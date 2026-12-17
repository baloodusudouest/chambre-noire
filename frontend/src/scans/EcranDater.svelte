<script>
  // 1.0.0 (tranche 2) : entrée « Dater » du rail. Pour l'instant un seul module, Dater › Scans (ancien Millésime) :
  // ses files en pastilles, puis l'écran de Millésime tel quel. Dater › Pellicule s'ajoutera ici (tranche 3).
  // Dans Dater et À trancher, sur iPhone, la pilule du bas s'efface (App.svelte) : un lien « ‹ À traiter » la remplace.
  import Dater from './pages/Dater.svelte'
  import Datables from './pages/Datables.svelte'
  import Nommer from './pages/Nommer.svelte'
  import Verifier from './pages/Verifier.svelte'
  import Recues from './pages/Recues.svelte'
  let { page, param = null } = $props()

  const FILES = [
    { page: 'dater', nom: 'À dater' },
    { page: 'trancher', nom: 'À trancher' },
    { page: 'datables', nom: 'Par le nom' },
    { page: 'nommer', nom: 'Nommer' },
    { page: 'verifier', nom: 'À vérifier' },
    { page: 'recues', nom: 'Reçues' },
  ]
</script>

<div class="scans">
  <p class="mb-3 text-sm md:hidden"><a class="lien" href="#/a-traiter">‹ À traiter</a></p>
  <p class="etiquette">Dater › Scans</p>
  <nav class="mt-2 mb-5 flex gap-2 overflow-x-auto pb-1" aria-label="Files de Dater › Scans">
    {#each FILES as f (f.page)}
      <a href={'#/' + f.page} aria-current={page === f.page ? 'page' : undefined}
         class="shrink-0 rounded-full border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground
                aria-[current=page]:border-primary aria-[current=page]:text-foreground">{f.nom}</a>
    {/each}
  </nav>
  {#if page === 'trancher'}<Dater statut="a_trancher" />
  {:else if page === 'datables'}<Datables />
  {:else if page === 'nommer'}<Nommer cible={param} />
  {:else if page === 'verifier'}<Verifier />
  {:else if page === 'recues'}<Recues />
  {:else}<Dater statut="a_dater" />{/if}
</div>
