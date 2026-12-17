<script>
  // 1.0.0 (tranche 2) : tuiles de Dater › Scans dans « À traiter » (reprises de pages/ATraiter.svelte de Millésime).
  // Bilan des scans datés, puis une tuile par file. Ids « scans-… » : ceux de /api/maison/a-traiter (contrat 4).
  import { api, pc } from './lib/api.svelte.js'
  import { ICONES } from './lib/icones.js'
  let { onlu } = $props()            // onlu(nombre à décider) : étape « Dater les scans » du chemin des photos
  let a = $state(null)
  let erreur = $state('')
  api.get('/api/dater-scans/accueil').then((r) => {
    a = r
    const c = r.compteurs
    onlu?.(c.a_dater + c.a_trancher + c.a_nommer + c.suspects + (c.recues_invites || 0))
  }).catch((e) => (erreur = e.message))

  const attente = $derived(a ? a.taches.calibrage + a.taches.a_dater : 0)
  const tuiles = $derived(a ? [
    { cle: 'dater', id: 'scans-dater', lien: '#/dater', n: a.compteurs.a_dater, nom: 'Scans à dater', resume: 'Une année proposée, à valider' },
    { cle: 'datables', id: 'scans-datables', lien: '#/datables', n: a.compteurs.datables, nom: 'Datables par le nom', resume: 'Dossier, sous-dossier ou album qui porte une date' },
    { cle: 'trancher', id: 'scans-trancher', lien: '#/trancher', n: a.compteurs.a_trancher, nom: 'À trancher', resume: 'Marge large ou visages en désaccord' },
    { cle: 'nommer', id: 'scans-nommer', lien: '#/nommer', n: a.compteurs.a_nommer, nom: 'Visages à nommer', resume: 'Groupes de visages sans nom' },
    { cle: 'verifier', id: 'scans-verifier', lien: '#/verifier', n: a.compteurs.suspects, nom: 'À vérifier', resume: 'Âge estimé qui contredit l\'âge connu' },
    { cle: 'recues', id: 'scans-recues', lien: '#/recues', n: a.compteurs.recues_invites, nom: 'Reçues des invités',
      resume: a.sillage?.erreur ? 'Sillage injoignable : dernière lecture gardée' : a.sillage?.relie ? 'Années proposées par les invités de Sillage' : 'Sillage non relié' },
    { cle: 'naissance', id: 'scans-naissance', lien: '#/nommer', n: a.compteurs.sans_naissance, nom: 'Sans naissance', resume: 'À compléter dans carnet' },
    { cle: 'pc', id: 'scans-pc', lien: '#/connexion', n: attente, nom: pc.etat === 'en_cours' ? 'En calcul sur le PC' : 'À calculer sur le PC', resume: 'Visages en attente d\'analyse' },
  ] : [])
</script>

<section class="scans mt-8" aria-labelledby="titre-scans">
  <h2 id="titre-scans" class="text-lg font-semibold">Dater les scans</h2>
  {#if erreur}<p class="mt-3 text-alerte" role="alert">{erreur}</p>{/if}
  {#if a}
    <p class="mt-2 flex items-baseline gap-3">
      <span class="millesime text-5xl font-semibold text-or">{a.compteurs.validees}</span>
      <span>datées sur {a.compteurs.total} <span class="secondaire">scans sans date</span></span>
    </p>
    <div class="mt-3 h-1.5 overflow-hidden rounded-full bg-filet" role="img"
         aria-label="{a.compteurs.validees} photos datées sur {a.compteurs.total}">
      <div class="h-full bg-or" style="width: {a.compteurs.total ? (100 * a.compteurs.validees) / a.compteurs.total : 0}%"></div>
    </div>
    <nav class="tuiles mt-4" aria-label="Files de Dater › Scans">
      {#each tuiles as t (t.cle)}
        <a class="tuile" id={t.id} class:vide={!t.n} href={t.lien}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{@html ICONES[t.cle]}</svg>
          <span class="chiffre">{t.n}</span>
          <span class="nom-tuile">{t.nom}</span>
          <span class="resume">{t.resume}</span>
        </a>
      {/each}
    </nav>
  {:else if !erreur}
    <p class="secondaire mt-3">Chargement…</p>
  {/if}
</section>
