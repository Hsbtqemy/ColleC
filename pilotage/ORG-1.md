---
chantier: ORG-1
statut: interrompu
---

# ORG-1 — organisation et Nakala

**Point de départ** — `docs/developpeurs/structure-projet.md` (décisions du 2026-12-10) :
collections imbriquées, projection à plat vers Nakala, rapatriement de n'importe quel
fonds, deux couches. Le schéma (`parent_id`, colonnes retirées) se fait dans REF-4.

**Arrêté sur** — lot « Droits par donnée » (`d4f3663`, 15 décembre) : chaque item
rapatrié est modifiable ou en lecture seule selon la portée `editable` de la clé ; la
couche Nakala d'un item en lecture seule est figée (formulaire, édition en ligne,
service) et toute écriture vers Nakala la refuse ou la laisse de côté. Suite 2331.
Lots précédents : Rapatriement, cibles (`7219d0f`), Synchronisation (`fb5fafc`), Dépôt
(`50496bc`), Organisation (`fc7df4e`). Suite : la mise à jour d'un fonds tiers (tirer
seulement, avec aperçu).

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
- [ ] La mise à jour d'un fonds tiers ne fait que tirer, avec un aperçu, et ne touche
  pas la couche ColleC
- [ ] L'import (assistant et profils) vise une collection, pas seulement le fonds
- [x] Une collection créée par rapatriement reçoit le titre Nakala lu dans
  `titre_nakala` : un push suivant ne le recalcule pas
- [x] Un rapatriement reçoit une ou plusieurs collections Nakala choisies dans un même
  fonds ; leurs items ont pour cote un préfixe choisi suivi de l'identifiant du DOI
  (`PF-abcdef12`)
- [x] Le drapeau de droits qui vaut « peut modifier » est vérifié sur apitest ; chaque
  item est modifiable ou en lecture seule selon les droits sur sa donnée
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

Dépend de REF-4.
