<script>
  // 1.0.0 (tranche 2) : la partie « Dater › Scans » de Réglages (reprise de pages/Reglages.svelte de Millésime) :
  // précision de l'indice, Lecture d'Immich, ce que le module date (sources, albums, libellés suivis).
  // Le journal est dans le journal commun de Chambre noire ; la restauration est celle de Chambre noire.
  import { api, pluriel } from './lib/api.svelte.js'
  import LectureImmich from './pages/LectureImmich.svelte'
  import Sources from './pages/Sources.svelte'
  let { change } = $props()       // après un enregistrement : le journal commun se relit
  let enregistre = $state(0)
  let a = $state(null)
  api.get('/api/dater-scans/accueil').then((r) => (a = r)).catch(() => {})
</script>

<section class="scans mt-4 rounded-2xl border bg-card p-5" aria-labelledby="titre-dater-scans">
  <p class="etiquette">Dater › Scans</p>
  <h2 id="titre-dater-scans" class="text-lg font-semibold">Précision de l'indice</h2>
  {#if a?.calibrage}
    <p class="secondaire mt-1 text-sm">
      Calibrage n° {a.calibrage.version} sur {pluriel(a.calibrage.n_visages, 'visage')} de scans datés par tampon.
      {#if a.calibrage.cv_mediane !== null}
        Erreur médiane mesurée : <strong class="text-etiquette">{a.calibrage.cv_mediane} ans</strong>,
        {a.calibrage.cv_3ans} % des photos à moins de 3 ans.
      {:else}
        Pas encore assez de visages pour mesurer la précision.
      {/if}
    </p>
  {:else if a}
    <p class="secondaire mt-1 text-sm">Aucun calibrage : lance l'analyse sur le PC (<a class="lien" href="#/connexion">Connexion › PC de calcul</a>).</p>
  {:else}
    <p class="secondaire mt-1 text-sm">Chargement…</p>
  {/if}
  <LectureImmich change={() => { enregistre += 1; change?.() }} />
  {#key enregistre}<Sources />{/key}
</section>
