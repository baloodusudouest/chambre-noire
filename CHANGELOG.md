# Journal des versions


## 1.0.2 — 18 décembre 2026 (prêt pour Immich 4)
- **Prêt pour Immich 4 : recherches par curseur, envois sans identifiant d'appareil ; marche aussi avec Immich 3.4.** Toutes les recherches (`POST /api/search/metadata`) passent à la forme structurée (`filter` + `cursor`, lecture de `nextCursor`), sans aucun champ « à plat » à côté (`page`, `type`, `tagIds`, `personIds`, `albumIds`, `libraryId`) : Immich 4 les déconseille et refuse de les mêler à `filter`. Cette forme existe depuis Immich 3.2 : elle marche donc sur le serveur actuel (3.4.3) comme sur le 4.0.0.
- Traduction : Dater › Scans (étiquettes `tagIds` et albums `albumIds` : `any` ; personnes `personIds` : `all`, l'intersection d'avant), Migrer (`libraryId` : `eq`, 1000 par page), Dater › Pellicule (index complet). La corbeille est écartée explicitement (`trashedAt` : `eq` nul), comme avant ; les photos seulement (`type` : `eq` IMAGE) pour Dater › Scans, comme avant.
- **Envoi** : `deviceAssetId` et `deviceId` ne sont plus transmis (Immich 3.4 et 4 les ignorent déjà ; Chambre noire reconnaît ses envois par ce qu'Immich renvoie).
- Tests : les faux Immich parlent la forme structurée, rendent `nextCursor` et refusent en 400 le mélange avec un champ déconseillé (`tests/recherche_immich.py`) ; `tests/test_recherche_curseur.py` prouve que les trois lectures vont jusqu'à la dernière page par curseur sans champ à plat, et que l'envoi n'a plus d'identifiant d'appareil. **Jamais essayé contre le vrai Immich (3.4.3 ni 4.0.0).** Le client du PC de calcul (image `millesime:calcul`, dépôt de Millésime) a la même recherche à plat : sa copie de test est passée à la forme structurée, l'image du PC reste à reprendre.

## 1.0.1 — 18 décembre 2026 (Réglages : les journaux en fin)
- **Réglages** : le journal des écritures et le journal de l'iPhone passent **en fin d'écran**, juste avant la version et la déconnexion (choix de Julien) ; l'écran s'ouvre sur les réglages (noms dans Immich, parties Dater et Migrer, zone d'attente, restauration). Aucun autre changement.
- Test d'écran : ordre des parties de Réglages (PC et iPhone). Test de reprise de Millésime rendu stable (vu une fois dans la CI : la première appli écrivait encore dans sa base après sa fermeture ; la reprise lit maintenant une copie figée). **Jamais essayé sur la vraie installation.**

## 1.0.0 — 18 décembre 2026 (fusion : Chambre noire absorbe Millésime, Éphéméride et Transhumance)
- **Une seule appli annexe d'Immich** pour traiter les photos, en quatre modules sur le chemin d'une photo : **Numériser** (l'ancienne Chambre noire), **Dater › Pellicule** (Éphéméride 3.5.0), **Dater › Scans** (Millésime 2.18.1), **Migrer** (Transhumance 0.10.3, coupable dans Réglages). Détail des tranches : 1.0.0-dev.1 à 1.0.0-dev.5 ci-dessous.
- **Reprise au premier démarrage** des trois anciennes applis (dossiers montés en lecture seule, comptes de contrôle, ligne au journal, une seule fois).
- **Essai à blanc réussi le 18/12/2026** sur le NAS (stack à part, port 8097, lecture seule) : trois reprises passées, nombres d'À traiter identiques à la 0.12.0 et à Millésime, lecture seule tenue, Migrer coupé puis rallumé.
- Aucun changement de code depuis 1.0.0-dev.5 : seule la version change. **Bascule** : note « Bascule Chambre noire 1-0-0 » du coffre.

## 1.0.0-dev.5 — 18 décembre 2026 (branche « fusion », corrections de l'essai à blanc)
- **Essai à blanc du 18/12/2026 sur le NAS** (stack `essai-chambre-noire`, port 8097, lecture seule) : reprise de Millésime réussie (1 802 scans, 3 761 visages, 2 940 lignes de journal) ; deux reprises refusées, corrigées ici.
- **Reprise de Transhumance** : « base illisible (no such table: photos) ». La base tenait ses tables dans son journal `-wal` ; lue figée (`immutable`) depuis le montage en lecture seule, elle paraissait vide. Désormais, la base et son `-wal` sont recopiés dans un tampon inscriptible et relus normalement (comme pour Millésime) ; la copie gardée est remise sans `-wal` ; la ligne de reprise dit si un journal a été rejoué (`journal_wal`). Un `-wal` resté à côté n'est plus un motif de refus.
- **Reprise d'Éphéméride** : refusée sur `cle-session` (clé de session d'une ancienne version, à root, illisible depuis le conteneur). Ce fichier n'est plus jamais copié ; tout autre fichier illisible arrête toujours la reprise.
- Tests : base tenue entièrement dans le journal, `-wal` rejoué, fichier illisible (Migrer) ; ancienne clé de session laissée (Dater › Pellicule). **Jamais essayé sur la vraie installation** (à refaire sur l'essai).

## 1.0.0-dev.4 — 18 décembre 2026 (branche « fusion », tranche 4 : Migrer, ancienne Transhumance 0.10.3)
- **Module Migrer actif**. Code de Transhumance copié dans `app/migrer/` (`base.py`, `immich.py`, `video.py`, `passage.py` tels quels, sauf `from .. import maison`) ; `config.py` garde la classe `Config` de Transhumance et la remplit depuis Chambre noire (`depuis_chambre_noire`) ; `app/migrer/__init__.py` garde la version 0.10.3.
- **Choix de Julien (18/12/2026)** : le module garde **sa propre base** (`/data/migrer/transhumance.db`, schéma de Transhumance) ; l'encodeur du PC reste **l'image `transhumance:encodeur`** (s'il est réinstallé, seuls changent dans son `.env` `TRANSHUMANCE_URL`, port 8100, et `TRANSHUMANCE_JETON_CALCUL` = `CHAMBRE_NOIRE_JETON_PC`) ; un seul jeton pour le PC.
- **Seconde clé Immich**, réservée à Migrer (porte 2 : suppression des anciennes entrées) : `CHAMBRE_NOIRE_IMMICH_CLE_MIGRER`. Dossier des photos partagé avec Dater › Pellicule : `CHAMBRE_NOIRE_PHOTOS`, `CHAMBRE_NOIRE_IMMICH_PHOTOS` (ancien `TRANSHUMANCE_RACINE_IMMICH`) ; sas des vidéos `CHAMBRE_NOIRE_SAS` (facultatif).
- **Reprise de Transhumance** au premier démarrage (`app/migrer/reprise.py`) : copie de tout l'ancien dossier de données (base, `reglages.json`, `correspondance.csv`, MP4 de `encodes/`…) depuis `CHAMBRE_NOIRE_IMPORT_TRANSHUMANCE` (défaut `/import/transhumance`, lecture seule), sans l'ancienne session ; comptes de contrôle (photos par état, dossiers, journal, file des vidéos) égaux sinon refus, avec un message si un `-wal` traîne (Transhumance pas arrêtée proprement) ; ligne `reprise_transhumance` au journal ; jamais par-dessus une base déjà là.
- **Module coupable** (réglage `migrer_coupe`, Réglages › Migrer) : l'entrée du rail disparaît, `/api/migrer/…` et `/calcul/…` répondent 409, le passage automatique et la puce vidéo du NAS ne font plus rien ; rallumer rend tout tel quel.
- **Verrou par dossier** commun avec Dater › Pellicule (`app/verrous.py`) : pris pour un lot, une suppression, un retour arrière ; un dossier occupé est refusé (409) ou laissé au tour suivant du passage automatique.
- **Adresses** : écran sous `/api/migrer/…` (celles de Transhumance) ; porte du PC `/calcul/…` gardée (jeton `CHAMBRE_NOIRE_JETON_PC` seul, jamais la session ni le jeton commun). Retirés : session, `/health`, sauvegarde propres, `/externe/demandes` (Millésime ne demande plus depuis 2.18.0).
- **Écrans** : entrée **Migrer** du rail (écran de Transhumance tel quel, adresses changées ; « demandé par Millésime » montré seulement pour les demandes reprises) ; **À traiter** : étape 3 du chemin et section « Migrer » (tuiles `migrer-a-supprimer`, `migrer-ecarts`) ; **Réglages** : partie Migrer (couper / rallumer, dossiers jamais migrés, passage automatique des demandes), lignes de Migrer au journal commun (sans Annuler : Défaire et Remettre du sas restent dans l'écran) ; **Connexion** : fiches « Immich (clé de Migrer) », « Reconnaissance d'Immich », « Encodeur du PC ».
- Sauvegarde : `migrer_coupe`, `migrer_exclus`, `migrer_auto_demandes`. `/health` : `migrer_ecarts`, `migrer_en_cours`, `migrer_coupe`. Copie de nuit : + `transhumance.db`.
- Tests : 53 tests de Transhumance repris (`tests/migrer/`, dont l'encodeur du PC contre la porte de Chambre noire), `test_fusion_migrer.py` (reprise, arrêt pas propre, coupure, verrous, porte du PC, réglage, tuiles), `tests/test_migrer_ecran.py` (PC et iPhone). **Jamais essayé sur la vraie installation.**

## 1.0.0-dev.3 — 17 décembre 2026 (branche « fusion », tranche 3 : Dater › Pellicule, ancienne Éphéméride 3.5.0)
- **Module Dater › Pellicule actif**. Code d'Éphéméride copié dans `app/pellicule/` (`etat.py`, `dates.py`, `exif.py`, `immich.py`, `analyse.py`, `actions.py` tels quels, sauf `from .. import maison`) ; `reglages.py` adapté : variables de Chambre noire (`CHAMBRE_NOIRE_PHOTOS`, défaut `/photos` ; `CHAMBRE_NOIRE_IMMICH_URL`/`_CLE` ; `CHAMBRE_NOIRE_IMMICH_PHOTOS`, ancien `IMMICH_ROOT` ; `CHAMBRE_NOIRE_ORIGINAUX`), état dans `/data/dater-pellicule/`, `configurer()` au démarrage, lecture seule de l'appli. `app/pellicule/__init__.py` garde la version 3.5.0 (version du cache d'analyse : pas de relecture complète après la reprise).
- **Porte 2 tenue** : état JSON d'Éphéméride gardé tel quel ; **pas d'Annuler sur les dates de fichiers** (le journal commun les montre seulement) ; **verrou par dossier** commun avec Migrer (`app/verrous.py` : pris avant analyse, corrections, réalignement, renommage ; un dossier, ses parents et ses sous-dossiers ; rendu à la fin de la tâche) ; tests qui **échouent** si exiftool ou ffmpeg manque (installés dans l'image et dans la CI).
- **Reprise d'Éphéméride** au premier démarrage (`app/pellicule/reprise.py`) : copie de tout l'ancien dossier de données depuis `CHAMBRE_NOIRE_IMPORT_EPHEMERIDE` (défaut `/import/ephemeride`, lecture seule), comptes de contrôle (photos analysées, corrigées, validées, lignes du journal, copies avant date), refus clair si un fichier est illisible (dossier à root : `chmod -R a+rX`), ligne `reprise_ephemeride` au journal ; jamais par-dessus un état déjà là.
- **Adresses** sous `/api/dater-pellicule/…` (celles d'Éphéméride), plus `GET /journal` (lignes de `corrections.csv`, sans chemin complet).
- **Écrans** : Dater regroupe deux files en pastilles, « Pellicule » (À traiter, Corrigées : écrans d'Éphéméride tels quels) et « Scans » ; À traiter : étape 2a du chemin et section « Dater la Pellicule » (tuiles `pellicule-…`, chacune ouvre son filtre) ; Réglages : partie Dater › Pellicule (dossier analysé, tolérance, `corrections.csv`), lignes au journal commun sans Annuler ; Connexion : fiche « Dossier des photos ».
- Sauvegarde : `pellicule_sous_dossier`, `pellicule_tolerance_jours` (restauration vérifiée avant toute écriture). `/health` : `pellicule_a_traiter`, `pellicule_en_cours`. Clé Immich unique : + `asset.statistics`. Image : `libimage-exiftool-perl`, `ffmpeg`, `pillow-heif`.
- Tests : 37 tests d'Éphéméride repris (`tests/pellicule/`, harnais `outil.py`), `test_fusion_pellicule.py` (reprise, verrous, lecture seule, journal, sauvegarde), `tests/test_pellicule_ecran.py` (PC et iPhone). **Jamais essayé sur la vraie installation.**

## 1.0.0-dev.2 — 17 décembre 2026 (branche « fusion », tranche 2 : Dater › Scans, ancien Millésime 2.18.1)
- **Module Dater › Scans actif** (`app/modules.py`). Code de Millésime 2.18.1 copié dans `app/scans/` (`service.py`, `base.py`, `estimation.py`, `immich.py` tels quels ; seuls changements dans `service.py` : `from .. import maison` et noms des non datées lus dans Numériser).
- **Choix de Julien (17/12/2026)** : le module garde **sa propre base** (`/data/dater-scans/millesime.db`, schéma de Millésime) ; le client du PC reste **l'image `millesime:calcul`** (seuls changent dans son `.env` l'adresse, port 8100, et le jeton) ; l'image PC commune viendra avec Migrer.
- **Reprise de Millésime** au premier démarrage (`app/scans/reprise.py`) : copie cohérente de `millesime.db` (et de son `-wal`) lue dans `CHAMBRE_NOIRE_IMPORT_MILLESIME` (défaut `/import/millesime`, monté en lecture seule), comptes de contrôle égaux sinon refus, ligne `reprise_millesime` au journal commun ; une base déjà là n'est jamais écrasée.
- **Adresses** : écran sous `/api/dater-scans/…` ; gardées pour les autres : `/api/calcul/…` (client du PC, jeton `CHAMBRE_NOIRE_JETON_PC`) et `/api/etat` (carnet, `MAISON_JETON`). Retirées : `/ha/etat` (Home Assistant abandonné), session, sauvegarde et restauration propres (celles de Chambre noire).
- **Lien interne** avec Numériser : le libellé, le tag et l'album des non datées viennent des Réglages › Noms dans Immich, sans appel à `/externe/noms` (gardée pour l'ancien Millésime pendant l'essai à blanc).
- **Une seule clé Immich** : droits de Dater › Scans ajoutés à la liste vérifiée dans Connexion (`asset.view`, `albumAsset.delete`, `folder.read`, `face.read/update`, `person.read/create/update/merge`).
- **Écrans** : entrée **Dater** du rail (files en pastilles : À dater, À trancher, Par le nom, Nommer, À vérifier, Reçues ; écrans de Millésime repris tels quels, aux couleurs de Chambre noire, l'année en Bodoni) ; sur iPhone, dans À dater et À trancher, la pilule s'efface et « ‹ À traiter » la remplace. **À traiter** : étape 2b du chemin, section « Dater les scans » (bilan et tuiles `scans-…`). **Connexion** : fiche Millésime retirée ; fiches PC de calcul, carnet, Sillage ; « Relire Immich » sur la fiche Immich. **Réglages** : journal commun (lignes de Dater › Scans avec Annuler), partie Dater › Scans (précision, lecture d'Immich, ce qui est daté, libellés suivis).
- **Sauvegarde** chez l'Anneau : réglages du module préfixés `scans_` ; restauration vérifiée par le module (refus = rien n'est changé).
- `/health` : `scans_a_traiter`, `recues_invites` ; copie de nuit des deux bases (02:00). À traiter lu par l'Anneau : tuiles `scans-…`.
- Tests : 48 tests de Millésime repris (`tests/scans/test_scans_app.py`, dont le vrai client du PC contre Chambre noire), `tests/scans/test_fusion_scans.py` (lien interne, reprise, portes, Connexion, sauvegarde), `tests/test_scans_ecran.py` (PC et iPhone). **Jamais essayé sur la vraie installation.**

## 1.0.0-dev.1 — 17 décembre 2026 (branche « fusion », tranche 1 : squelette commun + Numériser)
- **Début de la fusion** (décision du 17/12/2026, dossier « Chambre noire — dossier 1-0-0 » du coffre) : Chambre noire devient l'unique appli annexe d'Immich et accueillera Millésime (Dater › Scans), Éphéméride (Dater › Pellicule) et Transhumance (Migrer), module par module.
- `app/modules.py` : les quatre modules, dans l'ordre du chemin d'une photo ; seul **Numériser** est actif dans cette tranche. `/api/session` donne `modules` (modules actifs).
- Rail de la maquette : **À traiter** (écran d'ouverture), **Numériser** (ancien « Scanner »), Dater et Migrer (affichés seulement quand leur module est actif), Connexion, Réglages ; « annexe d'Immich » sous le nom. Ancien lien `#/scanner` → Numériser ; page d'un module inactif → À traiter.
- À traiter : en tête, le **chemin des photos** (une étape par module actif, avec son nombre).
- Journal des écritures commun : colonne `module` (les lignes d'avant valent « numeriser »).
- Image : la branche `fusion` publie seulement `:next` (et la version, le commit) ; jamais `latest`, donc rien n'arrive par Watchtower.
- Tests : `test_modules.py`, `test_rail_ecran.py` (PC et iPhone) ; tests d'écran passent par À traiter puis Numériser. **Jamais essayé sur la vraie installation.**

## 0.12.0 — 13 décembre 2026 (contrat 4 : nombres « À traiter » lus par l'Anneau ; maison.py 0.12.0)
- **Contrat 4** (socle 0.14.0, `maison.py` 0.12.0) : `GET /api/maison/a-traiter` (session ou `ANNEAU_CLE`, jamais le jeton commun) publie les tuiles de l'écran « À traiter » qui attendent une décision : « Sections à dater » (`a-dater`) et « Envois incomplets » (`envoi-incomplet`), calculées depuis la même source que l'écran (`/api/sections`). Lien : `#/a-traiter`. Les prises encore sur l'iPhone ou refusées ne sont connues que de l'iPhone : pas publiées.
- **Écran** : ces deux tuiles portent leur `id` (première section de chaque genre) et l'écran contient `AllerALaTuile` : `#/a-traiter?tuile=<id>` défile jusqu'à la tuile. Le routeur ignore ce qui suit « ? ».
- Le calcul est oublié après chaque geste qui change l'« À traiter » : réception d'une prise, retrait d'une prise, lancement d'un envoi, fin d'un envoi (`Envoyeur.apres`), annulation d'un envoi.
- Tests : `tests/test_a_traiter.py` (accès, nombres égaux à l'écran, gestes), `tests/test_a_traiter_ecran.py` (écran sur `?tuile=`). **Jamais essayé sur la vraie installation.**

## 0.11.2 — 12 décembre 2026 (adresses de programme inconnues : 404)
- **Garde du socle 0.12.5** (audit « 20 signes » du 12/12/2026) : `/api/…`, `/ha/…` ou `/externe/…` inconnue répond 404 en JSON « Adresse inconnue. » au lieu de la page d'accueil en 200 (l'écran restait sur « Lecture… »). Test `tests/test_adresses_inconnues.py`. **Jamais essayé sur la vraie installation.**

## 0.11.1 — 28 novembre 2026 (purge journalisée, python-multipart)
- Purge de la zone d'attente en échec : une ligne de journal (revue du 28/11/2026) ; le tour reste suivi dans la santé des tâches.
- `python-multipart==0.0.32` (au lieu de 0.0.20), comme carnet.
- 81 tests verts. **Jamais essayé sur la vraie installation.**

## 0.11.0 — 28 novembre 2026 (redressement et filtre au NAS)

- **Décision de Julien (28/11/2026)** : après trois pannes de suite sur l'iPhone (gel, prise perdue, caméra coupée), le redressement, le filtre de restauration et la vignette se font **au NAS**. Remplace sur ce point le choix du conseil du 15/11/2026 (rendu dans l'iPhone).
- **iPhone** : détecte le tirage (petite image, worker), prend, compresse l'original en JPEG (une fois par prise, même pour une page de 4 tirages) et l'envoie avec les coins de chaque tirage. Plus d'OpenCV en pleine définition, plus d'OffscreenCanvas : `lib/scan/preparation.js` et `lib/scan/rendu.js` retirés ; `calcul.worker.js` ne fait plus que détecter. Une prise restée sur l'iPhone d'une version antérieure part encore avec son rendu, gardé tel quel.
- **NAS** : `app/rendu.py` (Pillow seul, aucune dépendance ajoutée) : redressement de perspective (même taille que l'ancien rendu, 4000 px au plus), niveaux automatiques par canal, courbe tonale, saturation, vignettage et grain, mélange selon l'intensité ; aspect très proche de l'ancien rendu, pas identique au pixel près. `app/rendeur.py` : file de rendu dans un fil à part, une photo à la fois, reprise au démarrage, tâche « rendu » dans `/health`, nombre `a_rendre`. `POST /api/prises` : rendu facultatif (original et coins obligatoires sans rendu, sinon 422).
- **Revue** : vignette « Préparation sur le NAS… » tant que le rendu n'est pas fait (relecture toutes les 2 s) ; « Dater et envoyer » attend la fin (le NAS refuse aussi un envoi tant qu'une photo est en préparation). `/api/sections` rend `a_rendre`, `/api/sections/{id}/prises` rend `rendu_pret`.
- **Recadrage** : n'envoie plus que les 4 coins ; le NAS refait le rendu depuis l'original (`POST /api/prises/{id}/recadrage`, un rendu envoyé par une interface 0.10.x reste accepté). Un rendu fait avec d'anciens coins n'écrase jamais un recadrage (numéro de version).
- **Base** : une connexion SQLite par fil (requêtes, envoi, file de rendu) au lieu d'une connexion partagée, qui levait parfois `sqlite3.InterfaceError` (échec intermittent de `test_noms_pour_millesime`).
- Tests : rendu et recadrage au NAS, envoi refusé pendant la préparation, réception sans rendu ni coins refusée, rendu périmé ignoré, accès concurrents à la base, original seul envoyé par l'iPhone. 97 tests.
- **Jamais essayé sur la vraie installation** : rafale sur l'iPhone, temps de rendu sur le Synology, aspect du filtre sur de vraies photos (à comparer avec un envoi 0.9.x).

## 0.10.2 — 28 novembre 2026 (l'iPhone fige puis sort du scan après quelques photos)

- **Panne de la 0.10.1 sur l'iPhone** (Julien, 28/11/2026) : après quelques photos l'écran fige, puis le scan se ferme (retour aux trois modes). Cause la plus probable : l'iPhone coupe la caméra (chaleur, mémoire) ; la reprise ratait et fermait le scan. La 0.10.x demandait trop : deux workers avec chacun leur OpenCV (plus un troisième dans la page en repli), détection 6 fois par seconde sans pause, 48 Mo de pixels gardés par prise.
- **Un seul worker** (`lib/scan/calcul.js`) pour la détection et la préparation : un seul OpenCV. Pixels **transférés** au worker (plus de copie gardée) ; en cas d'échec il les rend et la prise est refaite dans la page.
- **Moins d'effort** : détection 4 fois par seconde (`REGLAGES.intervalle` 250 ms), en pause pendant qu'une prise se prépare (« Préparation de la photo… »), une prise en préparation à la fois (`maxEnPreparation` 1).
- **Caméra coupée par l'iPhone** : une coupure brève (piste « muette » rétablie en moins de 1,5 s) est ignorée ; une vraie coupure relance la caméra, et si la relance rate, le scan **reste ouvert** avec « Reprendre » (plus de retour aux trois modes ; les prises en préparation continuent).
- **Journal de l'iPhone** (`lib/journal.js`, Réglages › Journal de l'iPhone, Copier / Vider) : ouvertures et définition de la caméra, coupures (muette, rétablie, terminée), mode du calcul (worker ou page), durée de préparation de chaque prise, prises perdues, erreurs de page, et rechargement de la page en plein scan. Gardé sur l'appareil (300 lignes), aucune image ni nom.
- Réglages › Journal : les recadrages s'affichaient « Réglage repris de la stack : undefined » ; affichés « Photo recadrée à la revue ».
- Tests : `test_fluidite.py` + 1 (caméra coupée et relance ratée : scan ouvert, « Reprendre », journal). 91 tests.
- **Jamais essayé sur la vraie installation (iPhone).**

## 0.10.1 — 28 novembre 2026 (prise perdue et écran noir dès la première photo sur l'iPhone)

- **Panne de la 0.10.0 sur l'iPhone** (Julien, 28/11/2026) : dès la première prise en rafale, « Prise perdue : The object is in an invalid state. Refais-la. », compteur à 0 et image de la caméra noire. Cause : l'image figée par `createImageBitmap(vidéo)` puis transférée au worker arrive inutilisable dans Safari d'iOS (et figer la vidéo ainsi peut couper son affichage).
- `lib/scan/preparation.js` (fichier refait) : la prise est figée par une toile (`drawImage` de la vidéo), copiée en pixels (`ImageData`) ; le worker en reçoit une copie, la page garde l'original jusqu'à la réponse. **Si le worker échoue, la même prise est refaite dans la page** (rien de perdu) et la suite de la séance se prépare dans la page (`window.__preparation.reprises`). Le recadrage passe par le même chemin.
- `calcul.worker.js` : reçoit des pixels (`putImageData` sur une OffscreenCanvas), plus d'ImageBitmap ; un échec dit son étape (lecture de l'image, redressement, filtre, JPEG). Banc d'essai : `?essai&panne=preparation`.
- `Scanner.svelte` : un message de prise s'efface après 8 s (le statut de la caméra redevient visible).
- Tests : `test_fluidite.py` + 2 (worker en panne : prise refaite dans la page, caméra toujours allumée ; `createImageBitmap` de la vidéo refusé comme sur l'iPhone : la prise passe). 90 tests.
- **Jamais essayé sur la vraie installation (iPhone).**

## 0.10.0 — 28 novembre 2026 (caméra fluide, recadrage par les 4 coins)

- **Plus de ralentissement au fil des prises** (constaté par Julien le 28/11/2026). Trois causes, mesurées dans Chromium :
  - **La détection occupait l'écran** : à chaque image (6 par seconde), OpenCV tournait dans la page, soit près de la moitié du temps de l'écran (30 gels de 60 à 140 ms en 5 s). Elle tourne maintenant dans un worker (`lib/scan/detecteur.js`, `calcul.worker.js`) : **0 gel** sur la même mesure. Même code de détection (`trouver.js`, `detection.js` inchangé).
  - **Chaque prise figeait l'écran** (redressement, filtre, deux JPEG en pleine définition) : l'image est maintenant figée en un instant (`createImageBitmap`), puis préparée dans un second worker (`lib/scan/preparation.js`) pendant que la détection continue. Même rendu (`rendu.js`, rendu identique, partagé page et worker). Compteur du haut : « n en préparation » ; deux prises en préparation au plus (mémoire de l'iPhone), la suivante attend ; « Terminer » et la croix attendent la fin des préparations ; 60 s au plus par prise, sinon « Prise perdue : refais-la ».
  - **La file d'envoi relisait toutes les photos en attente** pour les compter, à chaque prise et à chaque accusé : plus la file grandissait, plus c'était lent. IndexedDB passe en version 2 : fiches légères (`file`) et images à part (`images`) ; une seule prise en mémoire pendant l'envoi ; une file 0.9.x est reprise sans perte au premier lancement.
  - Repli : si un worker ne démarre pas (OffscreenCanvas absent, iOS antérieur à 16.4), détection et préparation se font dans la page comme avant ; un worker arrêté en cours de séance bascule aussi sur la page. Bancs d'essai : `?essai&detection=page`, `?essai&preparation=page`, `window.__detection` / `window.__preparation`.
- **Recadrage à la revue** (« À traiter ») : toucher une photo ouvre l'image d'origine en plein écran avec les quatre coins détectés ; on les déplace au doigt ou à la souris, une **loupe** au-dessus du doigt montre le coin grossi 3 fois avec les bords du tirage ; « Coins d'origine » remet la détection. « Valider » refait le rendu dans l'iPhone (même redressement, même filtre que la prise) et l'envoie : `POST /api/prises/{id}/recadrage` (coins + rendu, prise pas encore envoyée et avec source ; sinon 404 ; coins illisibles, hors limites ou non finis : 422). Le NAS remplace le rendu, refait la vignette, note `recadrage` au journal ; la source ne change pas ; rien dans Immich. Colonnes `version_rendu` (adresse de la vignette `?v=`) et `taille_recue` (un renvoi de l'iPhone reste reconnu après recadrage). `/api/sections/{id}/prises` rend aussi `coins`, `intensite`, `version_rendu`.
- Tests : `test_fluidite.py` (gels de l'écran avec et sans workers, fiches sans images, reprise d'une file version 1), `test_recadrage.py` (API), `test_recadrage_ecran.py` (éditeur de bout en bout, format iPhone, loupe). Caméras simulées : `tools/fausse_camera.py` (les tests caméra, sautés sans elles, tournent tous). 88 tests.
- **Jamais essayé sur la vraie installation (iPhone)** : ni les workers (Safari d'iOS), ni la reprise de la file, ni l'éditeur au doigt.

## 0.9.4 — 28 novembre 2026 (caméra jamais bloquée à l'ouverture)

- **Caméra bloquée sur « Préparation de la caméra… »** (constaté par Julien le 28/11/2026, depuis l'icône d'accueil de l'iPhone, de temps en temps) : écran noir pour de bon, voyant vert de la caméra allumé. Deux causes : aucune étape de l'ouverture n'avait de délai maximal (une lecture de la vidéo ou un ajustement de définition qui ne répond pas laissait l'écran figé), et le retour au premier plan pendant l'ouverture lançait une seconde ouverture par-dessus la première (deux caméras demandées : iOS coupe la première, l'image reste noire).
- `frontend/src/lib/scan/camera.js` : ouverture étape par étape, chacune avec un délai (`REGLAGES.delaiAutorisation` 20 s, `delaiReglage` 3 s par ajustement, abandonné sans erreur, `delaiImage` 8 s pour la première image) ; une seule ouverture à la fois (numéro `gen`, erreur `Depasse` sans message) ; caméra accordée trop tard rendue aussitôt ; image noire : second essai sans ajustement de définition ; piste coupée par iOS (`ended`, `mute`) : reprise automatique.
- `frontend/src/pages/Scanner.svelte` : l'étape en cours s'affiche (« Ouverture de la caméra… », « Démarrage de l'image… », « Chargement de la détection… ») ; en cas d'échec, message clair au lieu d'un écran figé ; arrière-plan : la caméra est rendue, puis rouverte une seule fois au retour ; `tick()` avant de créer la caméra.
- Tests : `tests/test_ouverture_camera.py` (Chromium, caméra simulée) : ouverture normale, première image jamais lue puis reprise, caméra muette (message et fermeture), va-et-vient arrière-plan (une seule caméra allumée). Trois de ces quatre essais restent bloqués avec la 0.9.3. 84 tests au total.
- **Jamais essayé sur la vraie installation (iPhone).**

## 0.9.3 — 23 novembre 2026 (listes déroulantes lisibles en sombre)

- **Listes déroulantes illisibles sur PC** (constaté par Julien dans Dîme, 23/11/2026) : la liste ouverte d'un `<select>` gardait un fond blanc tout en reprenant le texte crème de l'appli. `frontend/src/app.css` reprend le bloc du socle 0.12.2 (« Listes déroulantes (socle 0.12.2) ») : choix aux couleurs des menus, titres de groupe en gras, choix désactivés en gris.
- Jamais essayé sur la vraie installation.

## 0.9.2 — 22 novembre 2026 (barre d'onglets collée en bas)
- **iPhone : barre d'onglets collée au bord bas**, sur toute la largeur, au lieu de la pilule flottante (demande de Julien, 22/11/2026, pour toutes les applis maison ; socle 0.12.1). Le rail des PC ne change pas.
- **Jamais essayé sur la vraie installation.**

## 0.9.1 — 20 novembre 2026 (socle 0.11.1)
- Copies communes du socle 0.11.1 : sur une fiche « Connexion », le titre devient « Pour le relier » quand le réglage se fait dans Réglages de l'appli (et non dans la stack).
- **Jamais essayé sur la vraie installation.**

## 0.9.0 — 20 novembre 2026 (fiches « Connexion » communes, contrat 3)
- **Écran « Connexion » commun** (socle 0.11.0) : `frontend/src/lib/services/FicheService.svelte` et `Services.svelte`, copies signées du socle (empreinte contrôlée par les tests, ne pas les retoucher ici), remplacent `pages/Services.svelte` (retiré). Trois services, donc trois fiches dépliées : point d'état et état en mots, Ce qui est lu, Ce qui est écrit, Pour le relier (variable de la stack), Vérifier (contour, ne teste que son service, n'écrit rien).
  - **Immich** (`immich`) : lit « La version, la clé et ses permissions, les albums. » ; écrit « Les photos datées, l'album du mois, le tag, la description (nom de l'album), le lancement du rangement ; Annuler : retrait et corbeille. ». Relié par `CHAMBRE_NOIRE_IMMICH_URL` et `CHAMBRE_NOIRE_IMMICH_CLE`. Vérifier lit la version et la clé (`GET /api/server/version`, `GET /api/api-keys/me`). Ce que l'ancien écran montrait dessous passe dans le guide de la fiche : version, libellé (ou « absent : à régler dans Réglages › Noms dans Immich »), nom de la clé, et les permissions manquantes avec le chemin dans Immich (avatar › Paramètres du compte › Clés API › Modifier).
  - **Visages d'Immich** (`immich-ml`, nouvel identifiant) : le service d'apprentissage d'Immich, n'écrit rien. Relié par `CHAMBRE_NOIRE_ML_URL`. Vérifier : `GET /ping` (« Répond en … ms. »).
  - **Millésime** (`millesime`, appli maison) : c'est Millésime qui vient lire les noms ici ; Chambre noire n'écrit rien dans Millésime. Relié par `MAISON_JETON`. Vérifier n'appelle pas Millésime : il répond s'il a lu les noms depuis moins de 3 h (comme l'ancien voyant) ; chaque lecture de `/externe/noms` met la fiche à jour.
  - Aucun geste qui écrit dans cet écran : « Dater et envoyer » reste dans À traiter et Annuler dans Réglages › Journal.
- **`GET /api/maison/services`** et **`POST /api/maison/services/{id}/verifier`** (contrat 3) : session de l'appli ou `ANNEAU_CLE` (nouvelle variable, facultative : vide, l'Anneau ne lit pas les fiches) ; le GET ne lance aucun essai ; au plus un essai par service toutes les 30 s ; Vérifier reste permis en lecture seule.
- **Ancienne route `GET /api/services`** (forme propre : état d'Immich, permissions de la clé, apprentissage, Millésime) : plus lue par l'interface, gardée une version, **à retirer à la version suivante (0.10.0)**. Pas de collision avec `/api/maison/services`.
- `maison.py` du socle 0.11.0 (contrat 3).
- Tests : `tests/test_fiches_connexion.py` (forme du contrat 3, accès par session ou `ANNEAU_CLE` seulement, Vérifier d'un service pas relié, empreintes, Vérifier d'Immich sans écriture en lecture seule et permissions dans le guide, Millésime relié par le jeton commun) ; test d'écran adapté au nouvel écran.
- **Jamais essayé sur la vraie installation.**

## 0.8.0 — 18 novembre 2026 (santé des tâches de fond)
- **Tâches suivies** (module commun `maison.TACHES`, lues dans `/health` et par la veille de l'Anneau) : `purge` (régulière, toutes les 6 heures : 21 600 s), `envoi-immich` (à la demande : bouton Envoyer d'une section ; « erreur » si l'envoi s'arrête sur une erreur imprévue), `copie-des-bases` (régulière, 86 400 s). Le comportement de l'appli ne change pas (une purge ratée réessaie toujours au tour suivant, un envoi interrompu rend toujours la section relançable).
- **Copie des bases** : chaque nuit à 02:00 (heure de Paris, quel que soit le fuseau du conteneur), copie cohérente de `chambre-noire.db` (API de sauvegarde de SQLite, contrôle d'intégrité) dans `/data/copies/chambre-noire-derniere.db`, écrasée chaque nuit (Hyper Backup tient l'historique) ; résultat dans `/data/copies/copie.json`.
- **`/health`** : ajoute `version_socle`, `taches` et `copie_base` ; rien d'existant ne change. Les messages d'erreur des tâches n'apparaissent qu'avec le jeton commun (`Authorization: Bearer MAISON_JETON`) ou une session valide.
- `maison.py` du socle 0.9.1. Un seul worker uvicorn (le registre des tâches vit en mémoire).

## 0.7.6 — 18 novembre 2026 (constats moyens de l'audit)
- **M33** : les fichiers des photos déjà envoyées dans Immich sont effacés de la zone d'attente après `purge_jours` jours (nouveau réglage d'usage, 30 par défaut, de 1 à 365, dans Réglages › Zone d'attente, sauvegardé par l'Anneau) ; la purge passe au démarrage puis toutes les 6 heures. Le NAS refuse une nouvelle prise s'il resterait moins de 1 Go libre (réponse 507 : la prise attend sur l'iPhone et repart plus tard). Annuler un envoi dont les fichiers sont déjà purgés met toujours les photos à la corbeille d'Immich, mais ne les ramène plus dans « À traiter ».
- **M35** : à la réception, la taille de chaque fichier est contrôlée avant de le lire en entier (taille annoncée, lecture plafonnée à 30 Mo, requête trop lourde refusée d'emblée) et ses pixels sont lus dans l'en-tête du JPEG, sans le décoder : au-delà de 64 millions de pixels, la prise est refusée.
- `maison.py` du socle 0.8.2 (audit M3) : réglages secrets reconnus par mots, adresse avec identifiant écartée, champ `ecartes` dans la sauvegarde (noms seulement).

## 0.7.5 — 18 novembre 2026 (cookies Secure)
- **Cookies `Secure` en https** (audit du 17/11/2026, même correctif dans toutes les applis maison) : ouverte en https (directement, derrière Tailscale Serve qui le dit par `X-Forwarded-Proto`, ou d'après l'origine de la page), l'appli pose ses cookies de session avec l'attribut `Secure` : ils ne partent jamais en clair. En http (adresse locale), rien ne change.
- `entrypoint.sh` refuse de lancer l'appli en root quand `/data` appartient à root (dossier créé par Docker) et dit le remède ; dépannage seulement : `MAISON_ROOT_ACCEPTE=oui`.

## 0.7.4 — 18 novembre 2026 (révocation du cookie commun)
- **« Se déconnecter » dans l'Anneau ferme vraiment la connexion commune** (audit du 17/11/2026, même correctif dans toutes les applis maison) : le cookie commun `maison_session` porte maintenant la génération tenue par l'Anneau (« génération.expiration.signature ») ; « Se déconnecter » l'augmente, et chaque appli la lit dans l'annuaire de l'Anneau (`/externe/services`, au plus une minute de retard) : un cookie commun d'avant la déconnexion ne vaut plus nulle part. Si l'Anneau ne répond pas, le cookie reste accepté comme avant (rien ne se bloque). **Toutes les applis doivent être à jour ensemble** ; une seule reconnexion est demandée après la mise à jour.
- Module commun `maison.py` (socle 0.8.0) : `generation_commune()`, `definir_generation_commune()` ; l'annuaire lit aussi `generation_commune` (une ancienne réponse de l'Anneau, liste seule, reste lue).

## 0.7.3 — 17 novembre 2026 (corrections de l'audit, suite)
- Photo déjà connue d'Immich (renvoyée après Annuler) : sa sortie de la corbeille est maintenant contrôlée. Si Immich la refuse, la prise reste en erreur (à relancer) au lieu d'être notée envoyée alors que la photo restait dans la corbeille, purgée après 30 jours.

## 0.7.2 — 17 novembre 2026 (connexion plus sûre)
- **Connexion plus sûre** (audit du 17/11/2026, même correctif dans toutes les applis maison) :
  - un cookie portant un caractère non ASCII donnait une erreur 500 sur toute l'API ; il est maintenant simplement refusé ;
  - les clés qui signent les cookies (celui de l'appli et le cookie commun `maison_session` posé par l'Anneau) sont tirées du mot de passe par PBKDF2 : un cookie capté sur le réseau local ne permet plus de chercher le mot de passe à grande vitesse. **Toutes les applis doivent être à jour ensemble** ; une seule reconnexion est demandée après la mise à jour ;
  - des essais de mot de passe lancés en parallèle ne contournent plus le délai : au-delà de 30 essais en 5 minutes, tout est refusé sans comparer.
- Module commun `maison.py` (socle 0.7.0) : l'annuaire de l'Anneau est relu 30 s après un échec (avant : 10 min sans adresses après un redémarrage de la stack) ; un réglage `nan` ou infini est refusé ; un `reglages.json` abîmé est mis de côté (`.corrompu`) au lieu d'être écrasé.

## 0.7.1 — 17 novembre 2026 (corrections de l'audit)
- **Bug** : un redémarrage du conteneur pendant un envoi laissait la section figée « envoi en cours », sans bouton pour relancer, et l'API refusait tout nouvel envoi. Au démarrage, une telle section redevient « incomplète » (« Envoi interrompu par un redémarrage : relancer ») ; les photos déjà envoyées ne sont pas renvoyées. Une erreur imprévue pendant l'envoi fait de même au lieu de laisser la section bloquée.
- Un double appui sur « Envoyer » ne lance plus deux envois.
- Intégration continue : l'image n'est plus publiée si les tests échouent (`docker.yml` appelle `tests.yml` avant de construire).

## 0.7.0 — 16 novembre 2026
- **Les réglages vivent dans l'appli.** Le libellé des albums et des tags et l'album des non datées (Réglages › Noms dans Immich, depuis 0.4.1) ne sont plus jamais relus dans la stack : au premier démarrage de la 0.7.0, s'ils ne sont pas déjà dans la base, ils sont repris une fois de `CHAMBRE_NOIRE_LIBELLE` et `CHAMBRE_NOIRE_ALBUM_NON_DATEES` (une ligne au journal par réglage repris), puis seul l'écran Réglages fait foi. `PUT /api/reglages` ne change que les clés envoyées ; une valeur du mauvais type, ou refusée, répond 400 avec un message clair (avant : 422).
- **Sauvegarde par l'Anneau** : nouvelle porte `GET /externe/sauvegarde` (jeton commun `MAISON_JETON` ; vide : fermée). Elle rend seulement la version et les deux réglages, jamais de variable, de clé, de chemin ni de secret (contrat de sauvegarde 1).
- **Restaurer les réglages** (nouvelle tuile dans Réglages) : choisir une date de sauvegarde gardée par l'Anneau, voir ce qui changerait (avant → sauvegardé), confirmer. Ne touche que les réglages de l'appli, donc permis même en lecture seule ; une ligne au journal. Anneau injoignable, `MAISON_JETON` absent ou rien à restaurer : un message clair, pas d'erreur.
- Le journal de Réglages (« Journal ») montre aussi les réglages repris et les restaurations.
- **Anciens noms retirés** : le mot de passe est `MAISON_PASSWORD` seul (`CHAMBRE_NOIRE_PASSWORD` ne suffit plus : l'appli refuse de démarrer) ; `/externe/noms` (Millésime) n'accepte plus que le jeton commun (`MAISON_JETON`, `MAISON_JETON_ANCIEN` pendant un changement) : `CHAMBRE_NOIRE_JETON_MILLESIME` n'ouvre plus la porte. `CHAMBRE_NOIRE_LECTURE_SEULE` reste (forçage pour cette appli seule).
- Tests : mot de passe commun seul, ancien jeton refusé, reprise au premier démarrage puis variable ignorée, réglages par l'écran et mauvais types, sauvegarde (jeton, aucun secret, contrat 1), restauration (dates, différences, application, Anneau injoignable) ; écran Réglages avec la restauration sur PC et iPhone. 55 tests (2 de caméra passés sans fichiers de caméra simulée).

## 0.6.0 — 16 novembre 2026
- **Variables communes de la maison** (module `app/maison.py` du socle 0.5.0, copié tel quel) :
  - mot de passe : `MAISON_PASSWORD`, repli sur `CHAMBRE_NOIRE_PASSWORD` (toujours 12 caractères au moins) ;
  - lecture seule : `MAISON_LECTURE_SEULE` pour toute la maison ; `CHAMBRE_NOIRE_LECTURE_SEULE`, si elle dit oui ou non, l'emporte. Le bandeau et Réglages disent d'où vient la lecture seule (« toute la maison » ou « cette appli ») ;
  - jeton commun `MAISON_JETON` (et `MAISON_JETON_ANCIEN` pendant un changement) accepté sur `/externe/noms`, en plus de l'ancien `CHAMBRE_NOIRE_JETON_MILLESIME` ; aucun des deux : adresse fermée. Comparaison en temps constant ; même en-tête qu'avant (`Authorization: Bearer …`). Connexion › Millésime compte la porte ouverte avec l'un ou l'autre.
- Rien ne change tant que la stack n'a pas les nouvelles variables : chaque ancien nom reste lu. La clé Immich ne change pas. Chambre noire ne donne au navigateur l'adresse d'aucune autre appli : pas d'annuaire.
- Tests : copie du module non retouchée, mot de passe commun puis repli, lecture seule de la maison et forçage par l'appli, porte de Millésime ouverte par `MAISON_JETON`, `MAISON_JETON_ANCIEN` et toujours par l'ancien jeton. 47 tests.

## 0.5.1 — 16 novembre 2026
- **Revue : toutes les photos s'affichent.** La grille chargeait le rendu complet de chaque prise (jusqu'à 4000 px, plusieurs Mo) ; sur iPhone, une partie restait en image cassée (signalé par Julien). Elle charge maintenant une vignette de 480 px (`/api/prises/{id}/vignette.jpg`), faite une fois sur le NAS à partir du rendu et gardée à côté (retirée avec la prise). L'envoi dans Immich utilise toujours le rendu complet.
- Une vignette qui ne se charge pas est redemandée seule jusqu'à 3 fois, puis laisse un bouton « toucher pour réessayer » au lieu de l'image cassée.
- Tests : vignette ≤ 480 px et retirée avec la prise ; dans le parcours caméra, toutes les vignettes de la revue chargées. 42 tests.

## 0.5.0 — 15 novembre 2026
- **Millésime suit les noms réglés ici.** Nouvelle adresse `GET /externe/noms` (jeton `CHAMBRE_NOIRE_JETON_MILLESIME`, vide : fermée, comparaison en temps constant) : libellé, album et tag des non datées. Millésime ≥ 2.9.0 la lit à chaque relecture d'Immich : le libellé ne se règle plus qu'à un endroit, Réglages › Noms dans Immich. Rien d'autre n'est donné (ni photo, ni journal).
- **Connexion : tuile Millésime** (adresse ouverte ou fermée, dernière lecture).
- Tests : adresse fermée sans jeton, jeton refusé, noms suivis après un changement dans Réglages, libellé absent. 41 tests.

## 0.4.1 — 15 novembre 2026
- **Réglages › Noms dans Immich** : le libellé des albums et des tags, et l'album des non datées, se règlent dans l'appli (gardés dans la base, `PUT /api/reglages`), avec un exemple des noms produits. Utilisés dès le prochain envoi ; rien n'est renommé dans Immich. Demandé par Julien.
- `CHAMBRE_NOIRE_LIBELLE` et `CHAMBRE_NOIRE_ALBUM_NON_DATEES` deviennent facultatives : valeur de départ seulement.
- Le libellé refuse « / » (séparateur des niveaux du tag).
- Tests : libellé réglé puis utilisé à l'envoi, gardé après redémarrage ; écran Réglages (PC, iPhone). 40 tests.

## 0.4.0 — 15 novembre 2026
Revue, date et envoi dans Immich (étape 4 du plan).
- **Revue** d'une section dans « À traiter » : vignettes, ↺ ↻ pour tourner (quart de tour), ✕ pour retirer.
- **Date** : mois (ou « Mois inconnu ») et année, ou « Photos non datées » ; aperçu de l'album et du tag avant l'envoi.
- **Envoi** (en arrière-plan, progression affichée) : rotation écrite dans les pixels, date et tag dans le JPEG (EXIF + XMP, portage exact de Scan Immich : `app/metadonnees.py`), envoi, album « AAAA-MM <libellé> », tag « <libellé>/AAAA-MM », description = nom de l'album, lancement du rangement (`/api/jobs`, puis `/api/queues`). Non datées : 1er janvier 1900 en UTC (+00:00), album et tag que lit Millésime. Heure : celle de la séance dans la journée, +1 s par photo.
- **Incomplet** : une étape ratée (album, tag, description, rangement) ou une photo refusée laisse la section « incomplète » ; Relancer garde la date et ne renvoie jamais une photo déjà envoyée.
- **Journal des envois** (Réglages) avec **Annuler** : retire de l'album et du tag puis met à la corbeille d'Immich les seules photos de cet envoi ; les prises reviennent « à dater ».
- Nouvelle variable : `CHAMBRE_NOIRE_LIBELLE` (obligatoire pour envoyer), `CHAMBRE_NOIRE_ALBUM_NON_DATEES` (facultative). Pillow ajouté (rotation).
- Tests : 10 tests d'envoi contre un faux Immich (EXIF de mai 1987 en +02:00, non datées en +00:00, année seule, tag raté puis relance sans renvoi, ancienne adresse du rangement, Annuler limité au journal, lecture seule, libellé absent, date invalide) ; parcours complet en caméra simulée jusqu'à Annuler. 38 tests en tout. Jamais essayé contre le vrai Immich : noms des routes d'écriture et de la corbeille à confirmer.

## 0.3.1 — 15 novembre 2026
- Flash blanc à l'écran au moment exact de chaque prise, automatique ou au déclencheur (avant, seulement au déclencheur). Demandé par Julien après le premier essai sur l'iPhone, où la détection fonctionne.
- Test : la rafale simulée vérifie qu'un flash a lieu.

## 0.3.0 — 15 novembre 2026
Caméra et détection (étape 3 du plan).
- Écran **Scanner** : Rafale, 1 photo, Page d'album, puis caméra plein écran (caméra arrière, plus grande définition 4:3 ou 4K).
- Détection reprise **telle quelle** de Scan Immich v3.9 (`lib/scan/detection.js` : `findPrint`, `findPrintNested`, `quadFromHull`, `findPrintLines`, `orderPts`) et rendu (`lib/scan/rendu.js` : redressement, filtre « restauration » 70 %, grain à graine fixe). OpenCV.js 4.10 servi par l'appli (`/opencv.js`), aucun appel extérieur.
- Prise automatique quand le tirage est immobile 0,9 s et assez défini (1 800 px de grand côté ; 1 200 px par tirage en mode Page), bloquée en dessous ; déclencheur toujours disponible ; bouton de mode à côté du déclencheur ; « Terminer » mène à « À traiter ».
- Chaque prise (image rendue + image source + coins) part aussitôt dans la file d'envoi ; compteur « n prises · n sur le NAS ».
- Sections : une par rafale (jusqu'à « Terminer »), une par photo en mode 1 photo, une par page en mode Page.
- La caméra exige HTTPS : ouvrir Chambre noire par son adresse Tailscale (`tailscale serve`).
- Tests : 2 tests de caméra simulée (rafale : prise automatique jusqu'au NAS ; page : 4 tirages dans une section). 28 tests en tout. Essayée sur l'iPhone le 15/11/2026 : la détection fonctionne.
- Pas encore : rotation (étape 5 pour l'automatique ; à la main à l'étape 4), choix du filtre, date et envoi dans Immich (étape 4).

## 0.2.0 — 15 novembre 2026
Zone d'attente (étape 2 du plan).
- **NAS** : `POST /api/prises` reçoit chaque prise (image rendue + source + coins, rotation, filtre) dès qu'elle est faite. Identifiant fixé par l'iPhone : un renvoi répond « déjà reçue », jamais de doublon. Fichiers écrits en entier puis renommés ; base SQLite `chambre-noire.db` dans `/data`. Prises consultables et retirables tant qu'elles ne sont pas envoyées.
- **iPhone** : file d'envoi (`lib/fileEnvoi.js`). Chaque prise est d'abord gardée dans le stockage de l'iPhone et n'en est effacée qu'après l'accusé de réception du NAS. Réseau coupé : nouvel essai de 2 s à 30 s ; session expirée : la file attend la connexion puis repart ; prise refusée : gardée et montrée.
- Écran **À traiter** : prises encore sur l'iPhone, prises refusées, sections reçues à dater (avec leurs vignettes).
- `/health` compte les prises en attente.
- Tests : 8 tests de la zone d'attente (renvoi sans doublon, entrées refusées, redémarrage), 1 test d'écran de la file (hors ligne puis appli fermée, session perdue). Rien n'est écrit dans Immich.
- Pas encore de caméra : les prises arriveront de l'écran Scanner à l'étape 3.

## 0.1.0 — essai réel
- Déployée sur le NAS le 15/11/2026 : écran Connexion vert avec la vraie clé (Immich 3.4.1), selon Julien.

## 0.1.0 — 15 novembre 2026
Squelette (étape 1 du plan, `docs/dossier.md` § 6), parti du socle 0.4.4.
- Nom, couleur (cyan révélateur `#4fc1c9`), icône, port 8100, image `ghcr.io/baloodusudouest/chambre-noire`.
- Mot de passe commun obligatoire (`CHAMBRE_NOIRE_PASSWORD`), cookie commun de l'Anneau accepté, mode lecture seule (`CHAMBRE_NOIRE_LECTURE_SEULE`).
- `/health` publique, sans aucun nom : version, prises en attente et photos envoyées (0 pour l'instant).
- Écran **Connexion** : Immich (version, clé, permissions utiles aux étapes suivantes, lues par `GET /api/api-keys/me`) et le service d'apprentissage d'Immich (temps de réponse). Rien n'est écrit dans Immich.
- Écran **Scanner** : annonce la prise de vue (étape 3) ; Scan Immich reste l'outil de numérisation d'ici là.
- Tests : 15 tests d'API sans réseau (faux Immich 3.x), 2 tests d'écran (PC, iPhone) par le serveur de démonstration.
- Jamais essayé contre le vrai Immich : la lecture des permissions (`/api/api-keys/me`) et leurs noms sont à confirmer sur l'installation.
