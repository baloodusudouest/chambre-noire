<script>
  // Navigation commune aux applis : rail à gauche sur PC, barre d'icônes collée en bas sur iPhone.
  // 1.0.0 (fusion du 17/12/2026) : une seule appli annexe d'Immich. Rail de la maquette : À traiter (ouverture),
  // Numériser, Dater, Migrer, Connexion, Réglages. Dater et Migrer n'apparaissent que quand leur module est actif
  // (session.modules, app/modules.py). « #/scanner » (anciens liens) mène à Numériser.
  // 1.0.0-dev.2 (tranche 2) : Dater › Scans (ancien Millésime) sous « Dater » ; ses files (#/dater, #/trancher,
  // #/datables, #/nommer[/id], #/verifier, #/recues) allument l'entrée Dater. Les liens de Millésime sans « / »
  // (#dater, #connexion/pc) sont compris aussi. Dans À dater et À trancher, sur iPhone, la pilule s'efface.
  // 1.0.0-dev.3 (tranche 3) : Dater › Pellicule (ancienne Éphéméride) : #/pellicule[?tuile=…], #/pellicule-corrigees.
  // 1.0.0-dev.4 (tranche 4) : Migrer (ancienne Transhumance) : #/migrer ; l'entrée disparaît quand Migrer est coupé.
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
  import EcranDater from './scans/EcranDater.svelte'
  import Migrer from './migrer/Migrer.svelte'
  import { session as sessionScans, suivrePc } from './scans/lib/api.svelte.js'
  import { ecran as ecranPellicule } from './pellicule/lib/etat.svelte.js'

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
  // Files de Dater › Scans : elles appartiennent à l'entrée « Dater » du rail
  const FILES_SCANS = ['dater', 'trancher', 'datables', 'nommer', 'verifier', 'recues']
  const FILES_PELLICULE = ['pellicule', 'pellicule-corrigees']
  const FILES_DATER = [...FILES_SCANS, ...FILES_PELLICULE]

  let connecte = $state(null) // null : on ne sait pas encore
  let session = $state({ version: '', lecture_seule: false, origine_lecture_seule: '', libelle: '', album_non_datees: '', modules: [] })
  const actifs = $derived(new Set((session.modules ?? []).map((m) => m.id)))
  const onglets = $derived(TOUS.filter((o) => !o.module || [o.module].flat().some((m) => actifs.has(m))))
  let route = $state(lireRoute())
  const page = $derived(route.page)
  const actif = $derived(FILES_DATER.includes(page) ? 'dater' : page)
  const enFile = $derived(page === 'dater' || page === 'trancher')
  let file = $state({ surIphone: 0, connexion: false })
  abonner((e) => { file = e; if (e.connexion && connecte) connecte = false })

  function lireRoute() {
    // « #/a-traiter?tuile=… » (contrat 4), « #/nommer/<id> », et les liens de Millésime sans « / » (« #connexion/pc »)
    const brut = location.hash.replace(/^#\/?/, '').split('?')[0]
    const [tete, param] = brut.split('/')
    const p = ALIAS[tete] ?? tete
    if (FILES_SCANS.includes(p) && actifs.has('dater_scans')) return { page: p, param: param || null }
    if (FILES_PELLICULE.includes(p) && actifs.has('dater_pellicule')) return { page: p, param: null }
    if (p === 'dater' && actifs.has('dater_pellicule')) return { page: 'pellicule', param: null }   // sans Scans
    if (p === 'migrer' && !actifs.has('migrer')) return { page: 'a-traiter', param: null }   // coupé (Réglages)
    return { page: TOUS.some((o) => o.page === p) ? p : 'a-traiter', param: null }
  }

  async function verifier() {
    try {
      const s = await api.get('/api/session')
      session = s
      connecte = s.connecte
      route = lireRoute()          // les modules actifs sont connus : une file de Dater peut s'ouvrir
      // 1.0.0 : la session de Dater › Scans est celle de l'appli
      Object.assign(sessionScans, { connecte: s.connecte, version: s.version, lecture_seule: !!s.lecture_seule,
                                    lecture_seule_origine: s.origine_lecture_seule || '' })
      if (connecte) reprendre()   // les prises gardées sur l'iPhone repartent
      if (connecte && actifs.has('dater_scans')) suivrePc()
    } catch {
      connecte = false
    }
  }

  async function deconnecter() {
    try { await api.post('/api/deconnexion') } catch { /* déjà déconnecté */ }
    connecte = false
  }

  // Une réponse 401 dans Dater › Scans ramène à l'écran de connexion
  $effect(() => { if (sessionScans.connecte === false && connecte) connecte = false })
  ecranPellicule.ondeconnecte = () => (connecte = false)

  // Geste de la fiche Immich (Connexion) : relire Immich pour Dater › Scans (ne fait que lire Immich)
  async function geste(service, g) {
    if (service.id === 'immich' && g.id === 'synchroniser') {
      const b = await api.post('/api/dater-scans/synchroniser')
      return `Relecture faite : ${b.scans} scan${b.scans > 1 ? 's' : ''} relus, ${b.visages} visage${b.visages > 1 ? 's' : ''}.`
    }
  }

  onMount(verifier)
</script>

<svelte:window onhashchange={() => (route = lireRoute())} />

{#if connecte === false}
  <Connexion onconnecte={verifier} />
{:else if connecte}
  <div class="md:pl-52">
    <nav
      aria-label="Sections"
      class="{enFile ? 'max-md:hidden' : ''} fixed inset-x-0 bottom-0 z-20 flex items-center justify-around gap-1 border-t bg-card/95 px-2 pt-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))] backdrop-blur-md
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
          aria-current={actif === o.page ? 'page' : undefined}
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
      class="mx-auto max-w-5xl px-[max(1rem,env(safe-area-inset-left))] pt-[calc(1.25rem+env(safe-area-inset-top))] md:px-8 md:pt-8 md:pb-10
             {enFile ? 'pb-[calc(1.5rem+env(safe-area-inset-bottom))]' : 'pb-[calc(6rem+env(safe-area-inset-bottom))]'}"
    >
      {#if session.lecture_seule}
        <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-sm" role="status">
          Mode lecture seule{session.origine_lecture_seule === 'maison' ? ' pour toute la maison' : ''} : Chambre noire lit tout mais n'écrit rien dans Immich ({session.origine_lecture_seule === 'maison' ? 'MAISON_LECTURE_SEULE' : 'CHAMBRE_NOIRE_LECTURE_SEULE'}).
        </p>
      {/if}
      {#key page + (route.param ?? '')}
        <div in:fly={{ y: 6, duration: 180 }}>
          {#if page === 'numeriser'}
            <Scanner />
          {:else if FILES_DATER.includes(page)}
            <EcranDater {page} param={route.param} {actifs} />
          {:else if page === 'migrer'}
            <Migrer lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'connexion'}
            <!-- lectureSeule={false} : le seul geste (Relire Immich) ne fait que lire Immich, comme dans Millésime -->
            <Services etiquette="Chambre noire" ongeste={geste} lectureSeule={false} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'reglages'}
            <Reglages {session} {deconnecter} relire={verifier} ondeconnecte={() => (connecte = false)} />
          {:else}
            <ATraiter ondeconnecte={() => (connecte = false)} {session} />
          {/if}
        </div>
      {/key}
    </main>
  </div>
{/if}
