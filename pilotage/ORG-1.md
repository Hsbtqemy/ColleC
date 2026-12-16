---
chantier: ORG-1
statut: interrompu
---

# ORG-1 — organisation et Nakala

**Point de départ** — `docs/developpeurs/structure-projet.md` (décisions du 2026-12-10) :
collections imbriquées, projection à plat vers Nakala, rapatriement de n'importe quel
fonds, deux couches. Le schéma (`parent_id`, colonnes retirées) se fait dans REF-4.

**Arrêté sur** — lot « Fichiers mis à jour depuis Nakala » (`93d40e4`, 16 décembre) : la mise à
jour tire aussi les fichiers de chaque item, avec sa case : ajoutés, remplacés en place
(folio, notes, annotations gardés), nom, description, embargo et ordre de Nakala ; un
fichier retiré (son lien marche encore, sonde du 16 décembre) ou dont le binaire local
diffère est signalé, jamais changé. La transcription d'un scan, description du fichier
sur Nakala, est figée sur un item en lecture seule. Vérifié en lecture sur apitest.
Suite 2373.
Avant : lot « Mise à jour depuis Nakala » (`76a4cb2`, 16 décembre) : un bouton sur la
page du fonds et sur celle d'une collection, et `nakala mettre-a-jour`, tirent ce qui a
changé sur Nakala, en aperçu d'abord : items à réécrire (une case chacun, cochée pour
la lecture seule), nouvelles données (cochées, cote au préfixe des voisines), droits
et collections d'un autre déposant (d'office), données retirées (signalées). La couche
ColleC et les fichiers ne sont pas touchés. Avant : lot « Droits par donnée »
(`d4f3663`, 15 décembre), sa
correction (`6ae6abf`) et la publication réservée (`ca69191`, 16 décembre) : chaque item rapatrié est modifiable ou en
lecture seule selon la portée `editable` de la clé ; sa couche Nakala est alors figée
(formulaire, édition en ligne, service) et ni poussée ni publiée. Ranger une donnée
dépend des droits sur la collection : celles des autres se rangent dans les
collections de la clé ; une collection d'un autre déposant ne reçoit rien. Vérifié
de bout en bout sur apitest (collection perso, une donnée à soi et une d'un autre
compte). Publier demande d'être propriétaire ou administrateur de la donnée (un
partage en édition modifie mais ne publie pas, sonde à deux comptes). Suite 2364. Lots précédents : Rapatriement, cibles (`7219d0f`),
Synchronisation (`fb5fafc`), Dépôt (`50496bc`), Organisation (`fc7df4e`). Suite : le
rapatriement d'un fonds public d'un autre déposant de bout en bout, l'import vers une
collection, les titres multilingues.

## Reste

### Organisation
- [x] Les services donnent les ancêtres et descendants d'une collection et ses comptes
  directs et totaux (test sur un arbre à trois niveaux)
- [x] La page du fonds montre l'arbre des collections ; on choisit le parent d'une
  collection, un cycle est refusé
- [x] À la création d'une collection, le titre Nakala proposé est « Fonds / Série –
  Sous-série », modifiable
- [x] Le contenu d'une collection inclut ses sous-collections (page, comptes, exports,
  contrôles, recherche) ; ajouter et retirer restent directs (tests)

### Dépôt et synchronisation
- [x] Au dépôt, un item reçoit toutes ses collections Nakala d'un coup, ancêtres
  compris (`collectionsIds`)
- [x] Un item déjà déposé est rattaché à ses collections au lieu d'être sauté
- [x] La synchronisation montre un aperçu : collections créées (chacune décochable),
  titres corrigés, rattachements ; chaque détachement est à cocher ; une collection
  vidée est signalée, jamais supprimée
- [x] Rattacher et détacher une donnée publiée est vérifié sur apitest avant le code

### Rapatriement
- [x] On rapatrie vers une collection d'un fonds existant (Por Favor dans le fonds de
  presse)
- [ ] On rapatrie le fonds public d'un autre déposant ; ses collections arrivent à plat
  et on peut l'organiser localement sans que rien ne soit poussé
- [x] La lecture seule s'applique par donnée et par couche : sans droits sur la donnée,
  sa couche Nakala est figée (formulaire, édition en ligne, service), l'état, les
  notes et l'organisation restent modifiables ; la page du fonds le signale
- [x] La mise à jour d'un fonds tiers ne fait que tirer, avec un aperçu, et ne touche
  pas la couche ColleC (tests service, web et CLI : état, notes et clés ColleC intacts
  après application ; une relance n'a plus rien à faire)
- [x] La mise à jour depuis Nakala tire aussi les fichiers ajoutés, retirés ou
  remplacés, avec un aperçu (tests : un remplacé garde folio et notes, un retiré et un
  binaire local différent ne sont que signalés, une relance n'a plus rien à écrire)
- [x] Sur un item en lecture seule, la transcription d'un scan (description du fichier
  sur Nakala) s'affiche sans s'éditer ; la route la refuse en 403 (test)
- [ ] L'import (assistant et profils) vise une collection, pas seulement le fonds
- [x] Une collection créée par rapatriement reçoit le titre Nakala lu dans
  `titre_nakala` : un push suivant ne le recalcule pas
- [x] Un rapatriement reçoit une ou plusieurs collections Nakala choisies dans un même
  fonds ; leurs items ont pour cote un préfixe choisi suivi de l'identifiant du DOI
  (`PF-abcdef12`)
- [x] Le drapeau de droits qui vaut « peut modifier » est vérifié sur apitest ; chaque
  item est modifiable ou en lecture seule selon les droits sur sa donnée
- [x] Une donnée partagée en édition se modifie mais ne se publie pas : la publication
  la refuse avant d'écrire, la publication de collection la met de côté (tests ;
  sonde à deux comptes sur apitest le 16 décembre)
- [x] La donnée d'un autre déposant se range dans une collection de la clé (dépôt,
  synchronisation) sans être modifiée ; une collection d'un autre déposant ne reçoit
  ni titre, ni rangement, ni retrait (tests ; vérifié sur apitest le 16 décembre)
- [ ] Titres et descriptions multilingues : toutes les langues sont lues, affichées,
  modifiables et repoussées sans perte (test aller-retour sur un titre en deux langues)

## Contexte

Titre Nakala (décidé avec Hugo le 15 décembre) : colonne `titre_nakala` facultative ;
vide, le dépôt calcule « Fonds / Série – Sous-série » depuis les titres locaux ;
rempli, il est envoyé tel quel. Le contenu d'une collection inclut ses
sous-collections partout où on le lit (validé le 15 décembre). Synchronisation : toutes
les collections du fonds sans DOI sont proposées à la création, cochées, décochables ;
rien n'est mémorisé (choix de Hugo, 15 décembre).

Sonde apitest du 15 décembre (rattacher une donnée **publiée**) :
`POST /datas/{id}/collections` rattache à plusieurs collections d'un coup, sans
nouvelle version ; `DELETE /datas/{id}/collections` détache seulement les DOI donnés.
Les deux sont **tout ou rien et pas idempotents** : une collection déjà rattachée (ou
pas rattachée, au détachement) dans le lot → 500, rien n'est fait. Il faut donc relire
`collectionsIds` et n'envoyer que la différence. Nakala laisse supprimer une collection
qui contient des données publiées (elles sont détachées sans bruit).

Rapatriement (décidé avec Hugo le 15 décembre, § 8 de la note) : collections choisies
dans un même fonds ; cote = préfixe + identifiant du DOI ; droits par donnée ; toutes
les langues modifiables. La lecture seule « par fonds » de la note d'origine devient,
avec les droits par donnée, une lecture seule par item ; la page du fonds la résume.

Sonde apitest des droits (15 décembre, `scripts/explorer_droits_nakala.py`) : drapeaux
cumulatifs ; « peut modifier » ⇔ `isOwner`, `isAdmin` ou `isEditor` ⇔ présence dans
la portée `editable`. Le listing d'une collection ne porte pas les drapeaux.

Sonde apitest du 16 décembre (`scripts/explorer_rattachement_tiers_nakala.py`) : la
donnée publique d'un autre compte entre dans une collection de la clé et en ressort,
par `POST`/`DELETE /datas/{id}/collections` comme par `/collections/{id}/datas`, sans
changer (version, `modDate`). Ranger n'est pas modifier (confirmé avec Hugo le 16
décembre). `GET /collections/{id}` porte les mêmes drapeaux qu'une donnée.

Sonde à deux comptes du 16 décembre (`scripts/explorer_droits_partages_nakala.py`,
comptes de test unakala1 et tnakala) : partage en lecture → rien ; en édition →
modifier oui, publier non ; en administration → publier oui ; collection d'un autre
compte → ranger refusé, permis si partagée en édition. Deux données de test publiées
restent sur apitest (`nkl.111biasj`, `nkl.bdf64omm`, compte unakala1).

Mise à jour depuis Nakala (choix de Hugo, 16 décembre) : les deux portées, le fonds
entier et une collection avec ses sous-collections ; les nouvelles données proposées
et cochées ; une case par item à réécrire, cochée pour la lecture seule, décochée pour
un item modifiable (la version locale peut être plus récente) ; les fichiers dans un
lot à part. Une donnée retirée de Nakala est signalée, jamais supprimée (§ 6). Le
bouton « Rafraîchir depuis Nakala » de la page du fonds est remplacé ; la route et
les commandes `rafraichir` restent.

Fichiers (choix de Hugo, 16 décembre) : un fichier retiré de Nakala est signalé et
gardé ; un remplacé (même nom) est mis à jour en place ; ils suivent la case de
l'item ; un fichier qui a un binaire local n'est que signalé si son contenu a changé
sur Nakala (prendre le sha1 ferait renvoyer l'ancien binaire au push, sans garde-fou).
La transcription d'un scan est de la couche Nakala : figée en lecture seule ; celle d'un
fonds tiers ira dans le texte de la couche ColleC (TRA-1). Sonde du 16 décembre
(`scripts/explorer_fichier_retire_nakala.py`, donnée publiée `nkl.111biasj`, versions
1 → 3) : un fichier retiré reste servi par son sha1, téléchargement et IIIF, avec ou
sans clé.

Dépend de REF-4.
