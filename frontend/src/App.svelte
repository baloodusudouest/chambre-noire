<script>
  // Navigation commune aux applis : rail à gauche sur PC, barre d'icônes collée en bas sur iPhone.
  // 1.0.0 (fusion du 17/12/2026) : une seule appli annexe d'Immich. Rail de la maquette : À traiter (ouverture),
  // Numériser, Dater, Migrer, Connexion, Réglages. Dater et Migrer n'apparaissent que quand leur module est actif
  // (session.modules, app/modules.py). « #/scanner » (anciens liens) mène à Numériser.
  import { onMount } from 'svelte'
  import { fly } from 'svelte/transition'
  import Camera from '@lucide/svelte/icons/camera'
  import CalendarCheck from '@lucide/svelte/icons/calendar-check'
  import ArrowRightLeft from '@lucide/svelte/icons/arrow-right-left'
  import Network from '@lucide/svelte/icons/network'
  import Inbox from '@lucide/svelte/icons/inbox'
  import { abonner, reprendre } from '$lib/fileEnvoi.js'
  import ATraiter from './pages/ATraiter.svelte'
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal'
  import { api } from '$lib/api.js'
  import Connexion from './pages/Connexion.svelte'
  import Scanner from './pages/Scanner.svelte'
  import Services from '$lib/services/Services.svelte'   // 0.9.0 : écran « Connexion » commun (contrat 3, socle 0.11.0)
  import Reglages from './pages/Reglages.svelte'

  // Toutes les entrées possibles ; `module` : présente seulement si ce module est actif.
  const TOUS = [
    { page: 'a-traiter', nom: 'À traiter', icone: Inbox },
    { page: 'numeriser', nom: 'Numériser', icone: Camera, module: 'numeriser' },
    { page: 'dater', nom: 'Dater', icone: CalendarCheck, module: ['dater_scans', 'dater_pellicule'] },
    { page: 'migrer', nom: 'Migrer', icone: ArrowRightLeft, module: 'migrer' },
    { page: 'connexion', nom: 'Connexion', icone: Network },
    { page: 'reglages', nom: 'Réglages', icone: SlidersHorizontal },
  ]
  const ALIAS = { scanner: 'numeriser' }

  let connecte = $state(null) // null : on ne sait pas encore
  let session = $state({ version: '', lecture_seule: false, origine_lecture_seule: '', libelle: '', album_non_datees: '', modules: [] })
  const actifs = $derived(new Set((session.modules ?? []).map((m) => m.id)))
  const onglets = $derived(TOUS.filter((o) => !o.module || [o.module].flat().some((m) => actifs.has(m))))
  let page = $state(lirePage())
  let file = $state({ surIphone: 0, connexion: false })
  abonner((e) => { file = e; if (e.connexion && connecte) connecte = false })

  function lirePage() {
    const brut = location.hash.replace('#/', '').split('?')[0]   // « #/a-traiter?tuile=… » (contrat 4)
    const p = ALIAS[brut] ?? brut
    return TOUS.some((o) => o.page === p) ? p : 'a-traiter'
  }

  async function verifier() {
    try {
      const s = await api.get('/api/session')
      session = s
      connecte = s.connecte
      if (connecte) reprendre()   // les prises gardées sur l'iPhone repartent
    } catch {
      connecte = false
    }
  }

  async function deconnecter() {
    try { await api.post('/api/deconnexion') } catch { /* déjà déconnecté */ }
    connecte = false
  }

  onMount(verifier)
</script>

<svelte:window onhashchange={() => (page = lirePage())} />

{#if connecte === false}
  <Connexion onconnecte={verifier} />
{:else if connecte}
  <div class="md:pl-52">
    <nav
      aria-label="Sections"
      class="fixed inset-x-0 bottom-0 z-20 flex items-center justify-around gap-1 border-t bg-card/95 px-2 pt-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))] backdrop-blur-md
             md:inset-y-0 md:left-0 md:right-auto md:justify-start md:w-52 md:translate-x-0 md:flex-col md:items-stretch md:gap-1 md:rounded-none md:border-0 md:border-r md:bg-transparent md:p-4 md:shadow-none md:backdrop-blur-none"
    >
      <span class="mb-4 hidden px-2 md:block">
        <span class="block text-xl font-light tracking-tight">Chambre noire</span>
        <span class="block text-xs text-muted-foreground">annexe d’Immich</span>
      </span>
      {#each onglets as o}
        {@const Icone = o.icone}
        <a
          href={'#/' + o.page}
          aria-label={o.nom}
          aria-current={page === o.page ? 'page' : undefined}
          class="flex h-11 items-center gap-2 rounded-full px-4 text-sm font-medium text-muted-foreground transition-colors
                 hover:text-foreground aria-[current=page]:bg-foreground aria-[current=page]:text-background
                 md:h-10 md:rounded-lg md:px-3 md:aria-[current=page]:bg-secondary md:aria-[current=page]:text-foreground"
        >
          <Icone class="size-[1.15rem]" aria-hidden="true" />
          <span class="sr-only md:not-sr-only">{o.nom}</span>
          {#if o.page === 'a-traiter' && file.surIphone}
            <span class="rounded-full bg-primary px-1.5 text-xs text-primary-foreground tabular-nums" aria-label="{file.surIphone} sur l’iPhone">{file.surIphone}</span>
          {/if}
        </a>
      {/each}
    </nav>

    <main
      class="mx-auto max-w-5xl px-[max(1rem,env(safe-area-inset-left))] pt-[calc(1.25rem+env(safe-area-inset-top))] pb-[calc(6rem+env(safe-area-inset-bottom))] md:px-8 md:pt-8 md:pb-10"
    >
      {#if session.lecture_seule}
        <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-sm" role="status">
          Mode lecture seule{session.origine_lecture_seule === 'maison' ? ' pour toute la maison' : ''} : Chambre noire lit tout mais n'écrit rien dans Immich ({session.origine_lecture_seule === 'maison' ? 'MAISON_LECTURE_SEULE' : 'CHAMBRE_NOIRE_LECTURE_SEULE'}).
        </p>
      {/if}
      {#key page}
        <div in:fly={{ y: 6, duration: 180 }}>
          {#if page === 'numeriser'}
            <Scanner />
          {:else if page === 'connexion'}
            <Services etiquette="Chambre noire" lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'reglages'}
            <Reglages {session} {deconnecter} relire={verifier} />
          {:else}
            <ATraiter ondeconnecte={() => (connecte = false)} {session} />
          {/if}
        </div>
      {/key}
    </main>
  </div>
{/if}
