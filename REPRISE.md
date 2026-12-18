# Reprise — Chambre noire

À lire en premier ; mis à jour dans le même commit que le code.

> **1.0.2 (18 décembre 2026, `main`)** : prêt pour Immich 4 (et toujours Immich 3.4.3). Recherches `POST /api/search/metadata` en forme structurée `filter` + `cursor` / `nextCursor` : `app/scans/immich.py` (`rechercher`, `tagIds`/`albumIds` en `any`, `personIds` en `all`, `type` IMAGE), `app/migrer/immich.py` (`photos_externes`, `libraryId` `eq`), `app/pellicule/immich.py` (`immich_index`) ; corbeille écartée par `trashedAt` `eq` nul. Envoi : plus de `deviceAssetId` ni `deviceId` (`app/envoi.py`). Faux Immich : `tests/recherche_immich.py` (400 si champ à plat mêlé à `filter`/`cursor`), `tests/test_recherche_curseur.py`. **À reprendre** : le client de l'image du PC (`millesime:calcul`, dépôt de Millésime) a la même recherche à plat (copie de test `tests/scans/pc_millesime/mesure.py` déjà passée). `package-lock.json` garde l'ancienne version `1.0.0-dev.2` (non tenu à jour depuis). Jamais essayé contre le vrai Immich.

> **1.0.1 (18 décembre 2026, `main`)** : Réglages — journaux en fin d'écran (`frontend/src/pages/Reglages.svelte`), test `test_journaux_en_fin_des_reglages`. La 1.0.0 est dans `main` depuis la bascule (étape 4 de la note « Bascule Chambre noire 1-0-0 » du coffre). Jamais essayé sur la vraie installation.

> **1.0.0 (18 décembre 2026)** : version de bascule, préparée sur la branche `fusion` (image `:1.0.0` et `:next`), **pas encore fusionnée dans `main`** : la fusion (et donc `latest`) se fait seulement quand la stack homelab a été mise à jour (montages d'import, Millésime arrêté), sinon Watchtower lancerait la 1.0.0 sans ses imports et les modules partiraient vides. Ordre dans la note « Bascule Chambre noire 1-0-0 » du coffre. Jamais essayé sur la vraie installation en écriture.

> **1.0.0-dev.5 (18 décembre 2026, branche `fusion`)** : corrections de l'**essai à blanc** (stack `essai-chambre-noire` sur le NAS, port 8097, lecture seule ; note du coffre « Essai Chambre noire 1-0-0 — 18 décembre 2026 »). Reprise de Millésime passée ; reprise de Transhumance relue par un tampon (`app/migrer/reprise.py` : base + `-wal` recopiés et relus, copie remise sans `-wal`) ; `cle-session` ignorée par la reprise d'Éphéméride (`app/pellicule/reprise.py`). Pour rejouer une reprise sur l'essai : arrêter le conteneur, effacer dans la copie `migrer/` et `dater-pellicule/` (pas `dater-scans/`, déjà reprise), redémarrer. Jamais essayé sur la vraie installation.

> **1.0.0-dev.4 (18 décembre 2026, branche `fusion`)** : **tranche 4 faite**, Migrer (ancienne Transhumance 0.10.3) dans `app/migrer/` (modules recopiés ; `config.py` : `depuis_chambre_noire`), sa propre base `/data/migrer/transhumance.db`, reprise par `app/migrer/reprise.py` (`/import/transhumance` en lecture seule), adresses `/api/migrer/` et `/calcul/…`, réglage `migrer_coupe` (`main.migrer_coupe`, `modules.pour_session`), verrou par dossier partagé avec Dater › Pellicule. Écrans dans `frontend/src/migrer/` (`Migrer.svelte`, `Encodage.svelte`, `Reconnaissance.svelte` repris ; `TuilesMigrer.svelte`, `ReglagesMigrer.svelte`, `migrer.css`). Tests : `tests/migrer/` (client `outil.client_migrer`, passerelle pour l'encodeur du PC : Starlette 1.x prend `httpx2` s'il est installé) et `tests/test_migrer_ecran.py`. **À la bascule de Migrer** : Transhumance **arrêtée proprement** avant le premier démarrage (sinon refus : `-wal`), montage `${DOCKER_ROOT}/transhumance:/import/transhumance:ro` (rendre lisible), `CHAMBRE_NOIRE_IMMICH_CLE_MIGRER` (**nouvelle** clé, compte administrateur : celle de Transhumance a été révoquée le 17/12/2026), `CHAMBRE_NOIRE_IMMICH_PHOTOS=/synologyphotos`, `/dev/dri` si la puce du NAS doit encoder. L'encodeur du PC a été supprimé le 17/12/2026 : seulement s'il revient du travail vidéo, le réinstaller depuis `pc/encodeur.yml` de Transhumance avec `TRANSHUMANCE_URL` vers le port 8100 et `TRANSHUMANCE_JETON_CALCUL` = `CHAMBRE_NOIRE_JETON_PC`. La migration étant finie (dossier des photos vide), Migrer peut être **coupé** dès la bascule (Réglages › Migrer) : l'historique et `correspondance.csv` restent. **Reste** : essai à blanc, restauration d'essai Hyper Backup, contrôle des copies de nuit. Jamais essayé sur la vraie installation.

> **1.0.0-dev.3 (17 décembre 2026, branche `fusion`)** : **tranche 3 faite**, Dater › Pellicule (ancienne Éphéméride 3.5.0) dans `app/pellicule/` (modules d'Éphéméride recopiés ; `reglages.py` adapté avec `configurer()` appelé par `main.demarrer_pellicule`), état JSON gardé dans `/data/dater-pellicule/`, reprise par `app/pellicule/reprise.py` (`/import/ephemeride` en lecture seule), verrou par dossier `app/verrous.py` (à utiliser aussi par Migrer), adresses `/api/dater-pellicule/`, écrans copiés dans `frontend/src/pellicule/` (liaison : `TuilesPellicule.svelte`, `ReglagesPellicule.svelte`, `pellicule.css`, `scans/EcranDater.svelte` qui groupe les deux modules). Tests : `tests/pellicule/` (harnais `outil.py` : `charger()`, `client()`) et `tests/test_pellicule_ecran.py` ; exiftool et ffmpeg exigés. **À la bascule de Dater › Pellicule** : montages `${HOME_ROOT}/Photos:/photos` (écriture) et `${DOCKER_ROOT}/verif-dates-photos/data:/import/ephemeride:ro` (rendre lisible : ce dossier est à root), `CHAMBRE_NOIRE_IMMICH_PHOTOS=/synologyphotos` (ancien `IMMICH_ROOT`), droit `asset.statistics` sur la clé ; Chambre noire tourne avec le compte propriétaire de `/data` (pas root) : lot témoin avec des fichiers créés par root avant toute vraie correction. **Reste** : tranche 4 Migrer (verrou par dossier déjà prêt), essai à blanc. Jamais essayé sur la vraie installation.
>
> **1.0.0-dev.2 (17 décembre 2026, branche `fusion`)** : **tranche 2 faite**, Dater › Scans (ancien Millésime 2.18.1) dans `app/scans/` : sa propre base `/data/dater-scans/millesime.db` (choix de Julien), reprise une fois de Millésime par `app/scans/reprise.py` (`/import/millesime` en lecture seule, comptes contrôlés), adresses de l'écran sous `/api/dater-scans/`, `/api/calcul/…` (jeton `CHAMBRE_NOIRE_JETON_PC`, image PC `millesime:calcul` gardée) et `/api/etat` (carnet) inchangées, noms des non datées lus dans Numériser (`noms_pour_scans` dans `main.py`), fiches Connexion PC de calcul, carnet, Sillage. Écrans de Millésime copiés dans `frontend/src/scans/` (seules les adresses changent) ; liaison : `EcranDater.svelte`, `TuilesScans.svelte`, `ReglagesScans.svelte`, `scans.css` (couleurs de Millésime → valeurs de Chambre noire, classes sous `.scans`). Tests : `tests/scans/` et `tests/test_scans_ecran.py` ; `tools/demo.py` lance le faux Immich de Millésime. **À la bascule** (pas avant l'essai à blanc) : stack de Chambre noire + `CHAMBRE_NOIRE_JETON_PC`, montage `${DOCKER_ROOT}/millesime/state:/import/millesime:ro`, Millésime arrêté avant le premier démarrage ; `.env` du PC : `MILLESIME_URL` vers le port 8100, `MILLESIME_JETON_CALCUL` = `CHAMBRE_NOIRE_JETON_PC` ; carnet : `CARNET_MILLESIME_URL` vers `http://chambre-noire:8100`. **Tranches suivantes** : 3 Dater › Pellicule, 4 Migrer (avec l'image PC commune), essai à blanc. Jamais essayé sur la vraie installation.
>
> **1.0.0-dev.1 (17 décembre 2026, branche `fusion`)** : fusion de Chambre noire, Millésime, Éphéméride et Transhumance décidée le 17/12/2026 (coffre : « Chambre noire — dossier 1-0-0 » et « Chambre noire — conseil 1-0-0 », dont les corrections de la porte 2 priment). **Tranche 1 faite** : `app/modules.py` (registre ; seul Numériser actif), `session.modules`, rail de la maquette (À traiter à l'ouverture, Numériser, Dater/Migrer cachés tant que leur module n'est pas actif), chemin des photos en tête d'À traiter, colonne `journal.module`, image `:next` sur la branche (`docker.yml`). **Tranches suivantes** : 2 Dater › Scans (code de Millésime 2.18.1, client PC sans port, import de son état), 3 Dater › Pellicule (Éphéméride copiée à l'identique, état JSON gardé, sans Annuler sur les dates de fichiers), 4 Migrer (Transhumance, seconde clé Immich, verrou par dossier commun), puis essai à blanc (`:next`, lecture seule, `Photos` en `:ro`) et ouverture module par module. **Ne pas fusionner `fusion` dans `main` avant l'essai à blanc.** Jamais essayé sur la vraie installation.
>
> **0.12.0 (13 décembre 2026)** : contrat 4, « À traiter » lu par l'Anneau (`GET /api/maison/a-traiter` : « Sections à dater », « Envois incomplets » ; ids `a-dater`, `envoi-incomplet` dans l'écran ; `maison.py` 0.12.0). Jamais essayé sur la vraie installation.

> **0.11.2 (12 décembre 2026)** : garde du socle 0.12.5, une adresse `/api`, `/ha`, `/externe` inconnue répond 404 (audit « 20 signes »). Jamais essayé sur la vraie installation.

## Ce que c'est
- **0.9.1 (20/11/2026)** : copies communes du socle 0.11.1 (titre « Pour le relier » quand le réglage est dans l'appli).
Réécriture sur le socle de « Scan Immich » (page unique servie par nginx, en service depuis le 28/10/2026) :
numériser à l'iPhone les tirages papier d'albums familiaux et les envoyer dans Immich, datés, tagués, rangés.
Dossier complet (besoin, technique, parcours, design, données, plan, écarts, avis du conseil) : `docs/dossier.md`.

## État (13/12/2026) — 0.12.0 : contrat 4, nombres « À traiter » lus par l'Anneau (`_tuiles_a_traiter` dans `main.py`, `A_TRAITER.oublier()` après chaque geste ; `AllerALaTuile` dans `pages/ATraiter.svelte`). Jamais essayé sur la vraie installation.

## État (28/11/2026) — 0.11.1 : purge en échec journalisée (`log` dans `main.py`) ; python-multipart 0.0.32. Jamais essayé sur la vraie installation.

## État (28/11/2026) — 0.11.0 : redressement, filtre et vignette au NAS (`app/rendu.py`, `app/rendeur.py`) ; l'iPhone détecte, prend et envoie l'original avec les coins ; revue qui attend la préparation ; recadrage par les coins seuls ; une connexion SQLite par fil. Jamais essayé sur la vraie installation : rafale sur l'iPhone, temps de rendu sur le Synology (Celeron), aspect du filtre sur de vraies photos.

## État (28/11/2026) — 0.10.2 : un seul worker (`calcul.js`), détection à 4/s en pause pendant la préparation, une prise préparée à la fois, scan qui reste ouvert si l'iPhone coupe la caméra (« Reprendre »), journal de l'iPhone dans Réglages. **Décision de Julien (28/11/2026, sans conseil) : redressement, filtre et vignette passent au NAS en 0.11.0** ; l'iPhone ne fera plus que détecter, prendre et envoyer l'original avec les coins. À surveiller : `tests/test_api.py::test_noms_pour_millesime` a échoué une fois (sqlite3.InterfaceError, accès concurrent à la connexion partagée), existait avant ; repasse ensuite. Jamais essayé sur la vraie installation.

## État (28/11/2026) — 0.10.1 : la 0.10.0 perdait la première prise sur l'iPhone (« The object is in an invalid state », écran noir) : plus d'ImageBitmap de la vidéo ; prise figée par une toile, pixels copiés au worker, prise refaite dans la page si le worker échoue. Jamais essayé sur la vraie installation : une rafale sur l'iPhone ; si le message revient, il dit maintenant l'étape en cause.

## État (28/11/2026) — 0.10.0 : caméra fluide et recadrage par les 4 coins.
- Détection dans un worker (`lib/scan/detecteur.js`) et préparation des prises dans un second (`lib/scan/preparation.js`), même fichier `calcul.worker.js` ; code commun `trouver.js` (détection) et `rendu.js` (rendu, OffscreenCanvas dans le worker, `lireMat`/`ecrireMat` au lieu de `cv.imread`/`cv.imshow`). Repli dans la page si un worker ne démarre pas. `REGLAGES.maxEnPreparation` = 2.
- File d'envoi IndexedDB version 2 : `file` (fiches légères) + `images` ; migration depuis la version 1 dans `onupgradeneeded`.
- Recadrage : `lib/components/Recadrage.svelte` (source, coins, loupe), ouvert depuis `pages/Section.svelte` ; `POST /api/prises/{id}/recadrage` → `Attente.recadrer` ; colonnes `version_rendu`, `taille_recue`.
- Tests caméra : `python3 tools/fausse_camera.py /home/claude/e2e` avant `pytest` (sinon sautés).
- Jamais essayé sur la vraie installation : prises en rafale sur l'iPhone (fluidité, compteur « en préparation »), première ouverture après mise à jour avec des prises encore sur l'iPhone (migration), recadrage au doigt et loupe.

## État (28/11/2026) — 0.9.4 : caméra jamais bloquée sur « Préparation de la caméra… » (panne vue par Julien depuis l'icône d'accueil). `camera.js` : délais par étape (`delaiAutorisation`, `delaiReglage`, `delaiImage`), une seule ouverture à la fois (`gen`, `Depasse`), second essai sans ajustement, reprise sur piste coupée ; `Scanner.svelte` : étape affichée, message d'échec, arrière-plan géré. Tests `tests/test_ouverture_camera.py`. Jamais essayé sur la vraie installation : ouvrir Scanner une dizaine de fois depuis l'icône d'accueil, avec des allers-retours vers une autre appli pendant l'ouverture.

## État (23/11/2026) — 0.9.3 : listes déroulantes lisibles en sombre (`frontend/src/app.css`, bloc « Listes déroulantes (socle 0.12.2) » : `select option, select optgroup` aux couleurs `--popover`). Jamais essayé sur la vraie installation.

## État (22/11/2026) — 0.9.2 : barre d'onglets collée en bas sur iPhone (`App.svelte`, classes du socle 0.12.1 : `fixed inset-x-0 bottom-0 … pb-[calc(0.375rem+env(safe-area-inset-bottom))]`, `md:right-auto md:justify-start`). Jamais essayé sur la vraie installation.

## État (20/11/2026, version 0.9.0)
- **0.1.0** : squelette, déployé et vérifié sur le NAS (Connexion verte avec la vraie clé).
- **0.2.0** : zone d'attente (NAS : réception idempotente, SQLite, fichiers dans /data/attente ; iPhone : file
  d'envoi avec accusé de réception) et écran À traiter. 26 tests verts en local. Pas encore essayée sur le NAS.
- **0.3.0** : caméra et détection (code de Scan Immich repris tel quel), trois modes, prises envoyées au NAS.
  28 tests verts (dont caméra simulée). Essayée sur l'iPhone (HTTPS :8445 par tailscale serve) : détection OK.
- **0.3.1** : flash à l'écran à chaque prise.
- **0.4.0** : revue (rotation, retrait), date, envoi dans Immich (EXIF/XMP, album, tag, description, rangement),
  journal + Annuler. 38 tests verts. Jamais essayé contre le vrai Immich : faire un premier envoi en lecture
  seule coupée, sur 2 photos, et vérifier album, tag, date, description, rangement ; puis essayer Annuler.
- **0.4.1** : libellé et album des non datées réglés dans l'appli (Réglages), la stack ne donne que le départ.
- **0.6.0** (16/11/2026) : variables communes (module `app/maison.py`, copie du socle 0.5.0 : ne pas le modifier ici).
  `config.charger` lit `MAISON_PASSWORD` (repli `CHAMBRE_NOIRE_PASSWORD`) et `MAISON_LECTURE_SEULE` (`CHAMBRE_NOIRE_LECTURE_SEULE`
  l'emporte ; champ `origine_lecture_seule`, rendu par `/api/session` et `/api/services`) ; `/externe/noms` accepte
  `MAISON_JETON` / `MAISON_JETON_ANCIEN` en plus de `CHAMBRE_NOIRE_JETON_MILLESIME` (`jetons_millesime()` de `main.py`).
  Jamais essayé sur la vraie installation : les nouvelles variables ne sont pas encore dans la stack (tout passe par les anciens noms).
- **0.7.0** (16/11/2026) : réglages dans l'appli, sauvegarde et restauration ; anciens noms retirés.
  - `app/maison.py` : copie du module commun **contrat 2** (socle), non retouchée (test d'empreinte).
  - Réglages d'usage : `libelle` et `album_non_datees`, toujours dans la table `reglage` de `chambre-noire.db` (`Attente.reglage/regler`).
    `main.reprendre_reglages` (au démarrage) : une clé absente de la base prend la valeur de `CHAMBRE_NOIRE_LIBELLE` /
    `CHAMBRE_NOIRE_ALBUM_NON_DATEES` (ou vide) et est écrite : la variable n'est plus jamais lue ensuite ; ligne `reglage` au journal.
    `valider_reglages` (texte, libellé obligatoire sans « / », 80/120 caractères) sert à `PUT /api/reglages` (partiel) et à la restauration ; 400.
  - `GET /externe/sauvegarde` (jeton commun seul, `maison.sauvegarde`, `EXCLUS_SAUVEGARDE = ("millesime_vu",)`) ;
    `GET/POST /api/restaurer` (`_demander_anneau` : 400 date, 404 rien, 503 Anneau injoignable ou `MAISON_JETON` absent) ;
    tuile « Restaurer les réglages » dans `pages/Reglages.svelte` ; ligne `restauration` au journal. Faux Anneau : `ETAT["lire_anneau"]`
    (tests, `tools/demo.py`).
  - `config.charger` : `maison.mot_de_passe()` sans ancien nom ; plus de `jeton_millesime` ; `/externe/noms` : `maison.jetons()` seul.
  - Variables encore lues : `MAISON_PASSWORD`, `MAISON_JETON` (+ `MAISON_JETON_ANCIEN`), `MAISON_LECTURE_SEULE`, `MAISON_ANNEAU_URL` (facultative,
    défaut `http://anneau:8094`), `CHAMBRE_NOIRE_LECTURE_SEULE`, `CHAMBRE_NOIRE_IMMICH_CLE`, `CHAMBRE_NOIRE_IMMICH_URL`, `CHAMBRE_NOIRE_ML_URL`,
    `CHAMBRE_NOIRE_DATA` (défaut `/data`) ; `CHAMBRE_NOIRE_LIBELLE` / `CHAMBRE_NOIRE_ALBUM_NON_DATEES` au premier démarrage seulement.
  - À retirer de la stack (après le premier démarrage) : `CHAMBRE_NOIRE_PASSWORD`, `CHAMBRE_NOIRE_JETON_MILLESIME`, `CHAMBRE_NOIRE_LIBELLE`,
    `CHAMBRE_NOIRE_ALBUM_NON_DATEES`.
  - **Déploiement en deux temps** : d'abord la nouvelle image avec la stack actuelle (les réglages sont repris des anciennes variables au
    premier démarrage), vérifier Réglages, puis la nouvelle stack sans les anciennes lignes. `MAISON_PASSWORD` et `MAISON_JETON` doivent
    déjà être posés pour Chambre noire (sinon : refus de démarrer, porte de Millésime fermée). Millésime doit envoyer `MAISON_JETON`.
  - Jamais essayé sur la vraie installation (ni la reprise, ni la sauvegarde lue par l'Anneau, ni la restauration).
- **0.5.1** : vignettes de 480 px dans la revue (`Attente.vignette`), nouvel essai automatique ; image cassée signalée par Julien sur iPhone.
- **0.5.0** : `/externe/noms` (jeton `CHAMBRE_NOIRE_JETON_MILLESIME`) lu par Millésime 2.9.0 ; tuile Millésime dans Connexion.
- Sauvegarde : la zone d'attente est dans ${DOCKER_ROOT}/chambre-noire, hors du dossier personnel sauvegardé.
  Choix de Julien (18/11/2026) : la vider souvent plutôt que la sauvegarder. **0.7.6** : purge automatique des fichiers
  déjà envoyés après `purge_jours` jours (réglage, 30 par défaut), réception refusée (507) sous 1 Go libre ; plafond de
  64 Mpx lu dans l'en-tête. Jamais essayé sur la vraie installation.
- **0.8.0** (18/11/2026) : santé des tâches de fond (socle 0.9.0, `app/maison.py` copie signée non retouchée).
  Tâches dans `maison.TACHES` : `purge` (régulière 21 600 s, `boucle_purge`), `envoi-immich` (à la demande, `Envoyeur._envoyer`),
  `copie-des-bases` (régulière 86 400 s, `maison.planifier_copie` lancée dans `cycle`, annulée à l'arrêt). Copie de
  `chambre-noire.db` à 02:00 heure de Paris dans `/data/copies` (`chambre-noire-derniere.db`, `copie.json`).
  `/health` ajoute `version_socle`, `taches`, `copie_base` (messages seulement avec `MAISON_JETON` ou une session). Un seul worker uvicorn.
  Tests : `tests/test_sante.py`. Jamais essayé sur la vraie installation (ni la copie de nuit, ni une restauration depuis la copie).
- **0.9.0** (20/11/2026) : fiches « Connexion » communes (contrat 3, socle 0.11.0). Écran `$lib/services/Services.svelte`
  (copie signée du socle, ne pas la retoucher) ; `pages/Services.svelte` retiré. `main.py`, section « fiches Connexion » :
  `SERVICES` = `immich` (guide : version, libellé, clé, permissions manquantes, lu dans le dernier essai `ETAT["immich_dernier"]`),
  `immich-ml` (Visages d'Immich), `millesime` (genre maison ; essai sans réseau sur `millesime_vu`, `SERVICES.noter` dans `/externe/noms`).
  `maison.monter_services` après la garde. `ANNEAU_CLE` (facultative) ouvre `/api/maison/services`. Ancienne `GET /api/services`
  gardée, à retirer en 0.10.0. Tests : `tests/test_fiches_connexion.py`. Jamais essayé sur la vraie installation.

## Prochaine étape (plan revu par le conseil)
1. ~~Squelette~~ (fait, vérifié sur le NAS).
2. ~~Zone d'attente~~ (0.2.0).
3. ~~Caméra et détection~~ (0.3.0). Reste : banc d'images réelles des fonds difficiles (tests/images).
4. ~~Envoi~~ (0.4.0).
5. Orientation sur le NAS (ML d'Immich).
6. Bascule : rafales de Scan Immich envoyées, remplacement direct de l'adresse HTTPS (choix de Julien).

## Décisions
- ~~Rendu final dans l'iPhone (même code que l'aperçu)~~ → 0.11.0 (décision de Julien du 28/11/2026) : redressement, filtre et vignette au NAS depuis l'original et les coins ; le NAS écrit aussi les métadonnées, envoie, range.
- Provenance : seulement le nom de l'album dans la description.
- Les noms d'album et de tag se règlent dans l'appli (0.7.0 : plus dans la stack ; aucun nom réel dans ce dépôt public). Les photos
  non datées gardent l'album et le tag que lit Millésime.

## Pièges
- Une photo renvoyée après Annuler avec une autre date est une nouvelle photo (autre date dans le fichier) ;
  l'ancienne reste dans la corbeille d'Immich. Même date : Immich répond « duplicate », l'appli la restaure.
- `exiger_ecriture` répond 409 (pas 403) en lecture seule.
- Les tests de caméra baissent les seuils de définition (`window.__reglagesCamera`, seulement avec `?essai`) :
  les caméras simulées font 1440 px. Ne pas baisser `REGLAGES.minPx` dans le code.
- `wait_for_function` de Playwright n'attend pas une promesse : interroger le NAS en Python (`_attendre`).
- `pages/Connexion.svelte` est la page du mot de passe ; l'écran « Connexion » est l'écran commun `lib/services/Services.svelte` (0.9.0).
- La caméra exige HTTPS (tailscale serve) et refuse un cadre servi en http : la tuile de l'Anneau s'ouvre à côté.
- Un seul service par port `tailscale serve` : vérifier `tailscale serve status` avant d'attribuer un port.
- La clé Immich a besoin de `queue.update` (ou `job.create`) pour lancer le rangement (erreur 403 vécue le 31/10).
