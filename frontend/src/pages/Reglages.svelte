<script>
  // « Réglages » : le journal (envois avec Annuler, réglages repris ou restaurés), les noms dans Immich,
  // la restauration depuis une sauvegarde de l'Anneau (0.7.0), l'écriture dans Immich. Toujours en bas : version, déconnexion.
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import { noms } from '$lib/noms.js'
  import { lire as lireJournalIphone, vider as viderJournalIphone } from '$lib/journal.js'
  // 1.0.0 (tranche 2) : Dater › Scans (ancien Millésime) a sa partie de Réglages et ses lignes dans le journal commun
  import ReglagesScans from '../scans/ReglagesScans.svelte'
  import { ACTIONS_REGLAGE, apercu as apercuScan, libelleJournal } from '../scans/lib/api.svelte.js'
  import ReglagesPellicule from '../pellicule/ReglagesPellicule.svelte'   // 1.0.0 (tranche 3)
  import ReglagesMigrer from '../migrer/ReglagesMigrer.svelte'           // 1.0.0 (tranche 4)
  let { session, deconnecter, relire, ondeconnecte } = $props()
  let libelle = $state(session.libelle || '')
  let albumNd = $state(session.album_non_datees || '')
  let messageNoms = $state('')
  const exemple = $derived(libelle.trim() ? noms(libelle, 1987, 5, false) : null)
  const exempleNd = $derived(libelle.trim() ? noms(libelle, 0, 0, true, albumNd.trim()) : null)
  const change = $derived(libelle.trim() !== (session.libelle || '') || albumNd.trim() !== (session.album_non_datees || ''))
  async function enregistrerNoms() {
    messageNoms = ''
    try {
      await api.put('/api/reglages', { libelle: libelle.trim(), album_non_datees: albumNd.trim() })
      messageNoms = 'Enregistré : utilisé dès le prochain envoi. Les albums et tags déjà dans Immich ne sont pas renommés.'
      await relire?.()
    } catch (err) { messageNoms = err.message }
  }
  // ---- 0.7.6 : purge de la zone d'attente (fichiers déjà envoyés effacés du NAS après ce nombre de jours)
  let purge = $state(30)
  let purgeLue = $state(30)
  let messagePurge = $state('')
  async function lirePurge() {
    try { purge = purgeLue = (await api.get('/api/reglages')).purge_jours } catch { /* reste à 30 */ }
  }
  async function enregistrerPurge() {
    messagePurge = ''
    try {
      purge = purgeLue = (await api.put('/api/reglages', { purge_jours: Number(purge) })).purge_jours
      messagePurge = 'Enregistré.'
    } catch (err) { messagePurge = err.message }
  }
  let journal = $state(null)
  let message = $state('')
  let confirmer = $state(null)
  const scansActif = $derived((session.modules ?? []).some((m) => m.id === 'dater_scans'))
  const pelliculeActif = $derived((session.modules ?? []).some((m) => m.id === 'dater_pellicule'))

  const date = (iso) => new Date(iso).toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })
  // 1.0.0 : un seul journal à l'écran. Chaque module garde le sien (Numériser dans la base de l'appli, Dater › Scans
  // dans sa base reprise de Millésime) ; ils sont réunis ici, du plus récent au plus ancien, et Annuler va au bon module.
  async function lire() {
    try {
      const [cn, sc, pe, mi] = await Promise.all([
        api.get('/api/journal').then((r) => r.journal),
        scansActif ? api.get('/api/dater-scans/journal').catch(() => []) : Promise.resolve([]),
        pelliculeActif ? api.get('/api/dater-pellicule/journal').catch(() => []) : Promise.resolve([]),
        api.get('/api/migrer/journal').catch(() => []),   // 1.0.0 : lu même coupé (affichage seulement)
      ])
      journal = [
        ...cn.map((e) => ({ ...e, cle: 'n' + e.id, origine: 'numeriser' })),
        ...sc.map((j) => ({ ...j, cle: 's' + j.id, origine: 'dater_scans', quand: j.le })),
        ...pe.map((j) => ({ ...j, cle: 'p' + j.id, origine: 'dater_pellicule' })),
        ...mi.map((j) => ({ ...j, cle: 'm' + j.id, origine: 'migrer', quand: j.le })),
      ].sort((a, b) => new Date(b.quand) - new Date(a.quand))
    } catch (err) { message = err.message }
  }
  async function annulerScan(j) {
    message = ''
    try {
      const r = await api.post(`/api/dater-scans/journal/${j.id}/annuler`)
      message = r?.message || 'Annulé : la photo a retrouvé sa date, son tag et son album d’avant.'
    } catch (err) { message = err.message }
    confirmer = null
    lire()
  }
  async function annuler(e) {
    message = ''
    try {
      const r = await api.post(`/api/journal/${e.id}/annuler`)
      message = `${r.photos} photo${r.photos > 1 ? 's' : ''} retirée${r.photos > 1 ? 's' : ''} de l’album et du tag, mise${r.photos > 1 ? 's' : ''} à la corbeille d’Immich. Elles sont revenues dans « À traiter ».`
      if (r.purgees) message += ` Sauf ${r.purgees} déjà effacée${r.purgees > 1 ? 's' : ''} du NAS par la purge : à reprendre en photo.`
    } catch (err) { message = err.message }
    confirmer = null
    lire()
  }
  // ---- 0.7.0 : restaurer les réglages depuis une sauvegarde de l'Anneau (réglages seulement, permis en lecture seule)
  const NOMS_REGLAGES = { libelle: 'Libellé des albums et des tags', album_non_datees: 'Album des photos non datées', purge_jours: 'Purge de la zone d’attente (jours)',
    scans_tag_prefixe: 'Dater › Scans : libellé des numérisations', scans_synchro_minutes: 'Dater › Scans : relecture d’Immich (minutes)',
    scans_album_non_datees: 'Dater › Scans : album des non datés', scans_modele_album: 'Dater › Scans : album par année',
    scans_libelles: 'Dater › Scans : libellés suivis',
    pellicule_sous_dossier: 'Dater › Pellicule : dossier analysé', pellicule_tolerance_jours: 'Dater › Pellicule : tolérance (jours)',
    migrer_coupe: 'Migrer coupé', migrer_exclus: 'Migrer : dossiers jamais migrés', migrer_auto_demandes: 'Migrer : passage automatique des demandes' }
  const valeur = (v) => (v === '' || v === null || v === undefined ? '(vide)' : String(v))
  let dates = $state(null)
  let choix = $state('')
  let apercu = $state(null)
  let confirmerRestaurer = $state(false)
  let messageRestaurer = $state('')
  async function lireDates() {
    messageRestaurer = ''
    try { dates = (await api.get('/api/restaurer')).dates } catch (err) { dates = []; messageRestaurer = err.message }
  }
  async function voir() {
    apercu = null
    confirmerRestaurer = false
    messageRestaurer = ''
    if (!choix) return
    try { apercu = await api.get(`/api/restaurer?le=${encodeURIComponent(choix)}`) } catch (err) { messageRestaurer = err.message }
  }
  async function restaurer() {
    messageRestaurer = ''
    try {
      const r = await api.post('/api/restaurer', { le: choix })
      libelle = r.reglages.libelle
      albumNd = r.reglages.album_non_datees
      purge = purgeLue = r.reglages.purge_jours
      messageRestaurer = r.appliques.length
        ? `Réglages restaurés depuis la sauvegarde du ${jour(choix)} (${r.appliques.length}).`
        : 'Rien à restaurer : les réglages sont déjà ceux de cette sauvegarde.'
      apercu = null
      await relire?.()
      lire()
    } catch (err) { messageRestaurer = err.message }
    confirmerRestaurer = false
  }
  const jour = (d) => new Date(`${d}T12:00:00`).toLocaleDateString('fr-FR', { dateStyle: 'long' })
  const ligneJournalPellicule = (e) => e.source === 'réglages' ? e.message
    : e.source === 'dossier' ? `Dossier renommé${e.statut !== 'ok' ? ' (échec)' : ''}`
    : `${e.nom} : ${e.avant || 'sans date'} → ${e.apres}${e.statut !== 'ok' ? ` (${e.statut}${e.message ? ' : ' + e.message : ''})` : ''}`
  const ligneJournal = (e) => e.action === 'restauration'
    ? `Réglages restaurés (sauvegarde du ${jour(e.details.le)})`
    : e.action === 'recadrage'
      ? 'Photo recadrée à la revue'
      : e.action === 'reprise_millesime'
        ? (e.details.erreur ? `Reprise de Millésime impossible : ${e.details.erreur}`
          : `Reprise de Millésime : ${e.details.scans} scans, ${e.details.visages} visages, ${e.details.journal} lignes de journal`)
        : e.action === 'reprise_ephemeride'
          ? (e.details.erreur ? `Reprise d’Éphéméride impossible : ${e.details.erreur}`
            : `Reprise d’Éphéméride : ${e.details.photos} photos analysées, ${e.details.corrigees} corrigées, ${e.details.journal} lignes de journal`)
          : e.action === 'reprise_transhumance'
            ? (e.details.erreur ? `Reprise de Transhumance impossible : ${e.details.erreur}`
              : `Reprise de Transhumance : ${e.details.photos} photos et vidéos suivies, ${e.details.dossiers ?? 0} dossiers, ${e.details.journal ?? 0} lignes de journal`)
            : `Réglage repris de la stack : ${NOMS_REGLAGES[e.details.cle] || e.details.cle}`
  // ---- 0.10.2 : journal de l'iPhone (caméra, préparation des prises), gardé sur l'appareil
  let journalIphone = $state([])
  let messageIphone = $state('')
  function lireIphone() { journalIphone = lireJournalIphone() }
  async function copierIphone() {
    const texte = `Chambre noire ${session.version || ''} — ${navigator.userAgent}\n` + journalIphone.join('\n')
    try { await navigator.clipboard.writeText(texte); messageIphone = 'Copié : colle-le dans la conversation.' }
    catch { messageIphone = 'Copie impossible : fais une capture d’écran.' }
  }
  function viderIphone() { viderJournalIphone(); lireIphone(); messageIphone = 'Journal vidé.' }
  onMount(() => { lire(); lireDates(); lirePurge(); lireIphone() })
</script>

<header class="mb-5">
  <p class="etiquette">Chambre noire</p>
  <h1 class="titre">Réglages</h1>
</header>

<section class="rounded-2xl border bg-card p-5" aria-label="Noms dans Immich">
  <h2 class="text-lg font-semibold">Noms dans Immich</h2>
  <div class="mt-3 grid gap-3">
    <label class="grid gap-1 text-sm">Libellé des albums et des tags
      <input bind:value={libelle} maxlength="80" class="h-11 rounded-lg border bg-background px-3" placeholder="Numérisation …" />
    </label>
    <label class="grid gap-1 text-sm">Album des photos non datées <span class="text-muted-foreground">(vide : « Non datées » + libellé)</span>
      <input bind:value={albumNd} maxlength="120" class="h-11 rounded-lg border bg-background px-3" placeholder={libelle.trim() ? `Non datées ${libelle.trim()}` : ''} />
    </label>
    {#if exemple}
      <p class="text-sm text-muted-foreground">Exemple : album <b class="text-foreground">{exemple.album}</b>, tag <b class="text-foreground">{exemple.tag}</b> ;
        non datées : album <b class="text-foreground">{exempleNd.album}</b>, tag <b class="text-foreground">{exempleNd.tag}</b>.</p>
    {/if}
    <p class="text-xs text-muted-foreground">Dater › Scans suit ces noms à sa relecture suivante (même appli). Changer le libellé démarre de nouveaux albums et tags : les anciens restent dans Immich et restent suivis par Dater › Scans (Libellés suivis).</p>
    <div><Button onclick={enregistrerNoms} disabled={!change || !libelle.trim()}>Enregistrer</Button></div>
    {#if messageNoms}<p class="text-sm" role="status">{messageNoms}</p>{/if}
  </div>
</section>

{#if pelliculeActif}<ReglagesPellicule change={lire} />{/if}
{#if scansActif}<ReglagesScans change={lire} />{/if}
<ReglagesMigrer {session} {relire} {ondeconnecte} change={lire} />

<section class="mt-4 rounded-2xl border bg-card p-5" aria-label="Zone d’attente">
  <h2 class="text-lg font-semibold">Zone d’attente</h2>
  <div class="mt-3 flex flex-wrap items-end gap-3">
    <label class="grid gap-1 text-sm">Effacer du NAS les photos envoyées depuis (jours)
      <input type="number" min="1" max="365" bind:value={purge} class="h-11 w-28 rounded-lg border bg-background px-3" />
    </label>
    <Button onclick={enregistrerPurge} disabled={Number(purge) === purgeLue}>Enregistrer</Button>
  </div>
  <p class="mt-2 text-xs text-muted-foreground">Les photos restent dans Immich. Une fois effacées du NAS, annuler leur envoi ne les ramène plus dans « À traiter ». Sous 1 Go libre, le NAS refuse les nouvelles prises : elles attendent sur l’iPhone.</p>
  {#if messagePurge}<p class="mt-2 text-sm" role="status">{messagePurge}</p>{/if}
</section>

<section class="mt-4 rounded-2xl border bg-card p-5" aria-label="Restaurer les réglages">
  <h2 class="text-lg font-semibold">Restaurer les réglages</h2>
  <p class="mt-1 text-sm text-muted-foreground">L’Anneau garde chaque nuit une copie des réglages de Chambre noire (noms dans Immich, jamais de clé ni de mot de passe). Choisir une date pour voir ce qui changerait.</p>
  {#if dates && dates.length}
    <div class="mt-3 flex flex-wrap items-end gap-3">
      <label class="grid min-w-0 gap-1 text-sm">Sauvegarde du
        <select bind:value={choix} onchange={voir} class="h-11 rounded-lg border bg-background px-3">
          <option value="">Choisir une date…</option>
          {#each dates as d (d)}<option value={d}>{jour(d)}</option>{/each}
        </select>
      </label>
    </div>
  {:else if dates}
    {#if !messageRestaurer}<p class="mt-3 text-sm text-muted-foreground">Aucune sauvegarde chez l’Anneau pour l’instant.</p>{/if}
  {/if}
  {#if apercu}
    {#if apercu.differences.length}
      <ul class="mt-3 grid gap-2 text-sm" aria-label="Différences">
        {#each apercu.differences as d (d.cle)}
          <li class="min-w-0 break-words border-t pt-2 first:border-t-0 first:pt-0">
            <span class="text-muted-foreground">{NOMS_REGLAGES[d.cle] || d.cle} :</span>
            {valeur(d.actuel)} → <b>{valeur(d.sauve)}</b>
          </li>
        {/each}
      </ul>
      <div class="mt-3 flex flex-wrap gap-2">
        {#if confirmerRestaurer}
          <Button onclick={restaurer}>Confirmer la restauration</Button>
          <Button variant="outline" onclick={() => (confirmerRestaurer = false)}>Non</Button>
        {:else}
          <Button onclick={() => (confirmerRestaurer = true)}>Restaurer ces réglages</Button>
        {/if}
      </div>
    {:else}
      <p class="mt-3 text-sm text-muted-foreground">Les réglages sont déjà ceux de cette sauvegarde.</p>
    {/if}
  {/if}
  {#if messageRestaurer}<p class="mt-3 text-sm" role="status">{messageRestaurer}</p>{/if}
</section>

<section class="mt-4 rounded-2xl border bg-card p-5">
  <h2 class="text-lg font-semibold">Écriture dans Immich</h2>
  <p class="mt-1 text-sm text-muted-foreground">
    <!-- 0.6.0 : la lecture seule vient de toute la maison (MAISON_LECTURE_SEULE) ou de cette appli seule -->
    {session.lecture_seule
      ? session.origine_lecture_seule === 'maison'
        ? 'Lecture seule pour toute la maison (MAISON_LECTURE_SEULE) : Chambre noire lit tout mais n\'écrit rien dans Immich. Pour écrire ici seulement : CHAMBRE_NOIRE_LECTURE_SEULE=non dans la stack.'
        : 'Lecture seule pour cette appli (CHAMBRE_NOIRE_LECTURE_SEULE) : Chambre noire lit tout mais n\'écrit rien dans Immich. À retirer dans la stack quand le premier jour s\'est bien passé.'
      : 'Chambre noire peut écrire dans Immich. Pour le premier jour d\'une nouvelle version : CHAMBRE_NOIRE_LECTURE_SEULE=oui dans la stack (MAISON_LECTURE_SEULE=oui : toute la maison).'}
  </p>
</section>

<!-- 1.0.1 (choix de Julien, 18/12/2026) : les journaux passent en fin des Réglages, avant la version -->
<section class="mt-4 rounded-2xl border bg-card p-5" aria-label="Journal">
  <h2 class="text-lg font-semibold">Journal</h2>
  {#if journal && !journal.length}
    <p class="mt-1 text-sm text-muted-foreground">Rien n’a encore été écrit dans Immich.</p>
  {:else if journal}
    <ul class="mt-3 grid gap-3">
      {#each journal as e (e.cle)}
        {#if e.origine === 'migrer'}
          <!-- Migrer : pas d'Annuler ici ; les retours arrière sont dans l'écran Migrer (Défaire, Remettre du sas) -->
          <li class="border-t pt-3 text-sm first:border-t-0 first:pt-0">
            <span class="min-w-0 break-words">
              <span class="text-xs text-muted-foreground">Migrer · </span>{e.quoi}{e.detail ? ` — ${e.detail}` : ''}
              <br /><span class="text-muted-foreground">{date(e.quand)}</span>
            </span>
          </li>
        {:else if e.origine === 'dater_pellicule'}
          <!-- Porte 2 : pas d'Annuler sur les dates de fichiers ; la copie d'avant reste dans originaux-avant-date -->
          <li class="border-t pt-3 text-sm first:border-t-0 first:pt-0">
            <span class="min-w-0 break-words">
              <span class="text-xs text-muted-foreground">Dater › Pellicule · </span>{ligneJournalPellicule(e)}
              <br /><span class="text-muted-foreground">{date(e.quand)}</span>
            </span>
          </li>
        {:else if e.origine === 'dater_scans'}
          <li class="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-sm first:border-t-0 first:pt-0" class:opacity-60={e.annule_le}>
            <span class="flex min-w-0 items-center gap-3">
              {#if e.action === 'valider' || e.action === 'plusieurs'}
                <img src={apercuScan(e.asset_id)} alt="" width="44" height="44" loading="lazy" class="size-11 shrink-0 rounded object-cover" />
              {/if}
              <span class="min-w-0 break-words">
                <span class="text-xs text-muted-foreground">Dater › Scans · </span>{libelleJournal(e)}
                <br /><span class="text-muted-foreground">{date(e.quand)}{e.annule_le ? ` · annulé le ${date(e.annule_le)}` : ''}{e.apres?.erreur ? ' · écriture interrompue' : ''}{e.apres?.non_defaits?.length ? ' · annulé en partie' : ''}</span>
              </span>
            </span>
            {#if !e.annule_le && !ACTIONS_REGLAGE.includes(e.action)}
              {#if confirmer === e.cle}
                <span class="flex gap-2">
                  <Button variant="destructive" size="sm" onclick={() => annulerScan(e)}>Confirmer</Button>
                  <Button variant="outline" size="sm" onclick={() => (confirmer = null)}>Non</Button>
                </span>
              {:else}
                <Button variant="outline" size="sm" onclick={() => (confirmer = e.cle)} disabled={session.lecture_seule}>Annuler</Button>
              {/if}
            {/if}
          </li>
        {:else if e.action !== 'envoi'}
          <li class="border-t pt-3 text-sm first:border-t-0 first:pt-0">
            <span class="min-w-0 break-words">{ligneJournal(e)}</span>
            <br /><span class="text-muted-foreground">{date(e.quand)}</span>
          </li>
        {:else}
        <li class="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-sm first:border-t-0 first:pt-0">
          <span>
            <span class="font-medium">{e.details.album}</span> — {e.details.assets.length} photo{e.details.assets.length > 1 ? 's' : ''}
            <br /><span class="text-muted-foreground">{date(e.quand)}{e.annule_le ? ` · annulé le ${date(e.annule_le)}` : ''}</span>
          </span>
          {#if !e.annule_le}
            {#if confirmer === e.cle}
              <span class="flex gap-2">
                <Button variant="destructive" size="sm" onclick={() => annuler(e)}>Confirmer</Button>
                <Button variant="outline" size="sm" onclick={() => (confirmer = null)}>Non</Button>
              </span>
            {:else}
              <Button variant="outline" size="sm" onclick={() => (confirmer = e.cle)} disabled={session.lecture_seule}>Annuler l’envoi</Button>
            {/if}
          {/if}
        </li>
        {/if}
      {/each}
    </ul>
    <p class="mt-3 text-xs text-muted-foreground">Annuler un envoi ne touche que les photos de cet envoi : retirées de l’album et du tag, puis mises à la corbeille d’Immich (récupérables 30 jours). Annuler une ligne de Dater › Scans remet la date, le tag et l’album d’avant (la plus récente d’une photo d’abord).</p>
  {/if}
  {#if message}<p class="mt-3 text-sm" role="status">{message}</p>{/if}
</section>

<section class="mt-4 rounded-2xl border bg-card p-5" aria-label="Journal de l’iPhone">
  <h2 class="text-lg font-semibold">Journal de l’iPhone</h2>
  <p class="mt-1 text-sm text-muted-foreground">Ce que la caméra a fait sur cet appareil (ouvertures, coupures, préparation des prises, erreurs). Aucune image.</p>
  {#if journalIphone.length}
    <ol class="mt-3 max-h-72 overflow-y-auto rounded-lg border bg-background p-3 font-mono text-xs leading-relaxed break-words" aria-label="Lignes du journal de l’iPhone">
      {#each journalIphone as l}<li>{l}</li>{/each}
    </ol>
    <div class="mt-3 flex flex-wrap gap-2">
      <Button variant="outline" size="sm" onclick={copierIphone}>Copier</Button>
      <Button variant="outline" size="sm" onclick={viderIphone}>Vider</Button>
    </div>
  {:else}
    <p class="mt-3 text-sm text-muted-foreground">Vide pour l’instant.</p>
  {/if}
  {#if messageIphone}<p class="mt-2 text-sm" role="status">{messageIphone}</p>{/if}
</section>

<p class="mt-6 flex items-center justify-between gap-3 text-sm text-muted-foreground">
  <span>Chambre noire {session.version}</span>
  <Button variant="outline" onclick={deconnecter}>Se déconnecter</Button>
</p>
