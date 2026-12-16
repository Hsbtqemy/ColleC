# Nakala (CLI)

L'intégration Nakala expose **15 sous-commandes** sous
`archives-tool nakala …`, organisées en six flux complémentaires :

1. [Lecture](#1-lecture) — consulter un dépôt distant.
2. [Rapatriement](#2-rapatriement) — créer / mettre à jour des items ColleC depuis Nakala.
3. [Export tableur](#3-export-tableur) — extraire une collection en CSV / xlsx.
4. [Dépôt](#4-depot) — créer de nouveaux dépôts Nakala depuis ColleC.
5. [Push métadonnées](#5-push-metadonnees) — pousser des modifs sur un dépôt existant.
6. [Synchronisation fichiers](#6-synchronisation-fichiers) — comparer + pousser les binaires.
7. [Publication](#7-publication) — bascule `pending` → `published` (IRRÉVERSIBLE).

Chaque flux peut s'utiliser indépendamment. L'ordre ci-dessus reflète
le **cycle de vie** typique d'un dépôt : lecture / rapatriement →
catalogage local → dépôt → push → publication.

## Pré-requis

Toutes les commandes Nakala exigent une section `nakala:` dans le
`config_local.yaml` :

```yaml
utilisateur: "Marie"
nakala:
  base_url: https://api.nakala.fr      # ou https://api-test.nakala.fr pour les essais
  api_key: "votre-clé-api"             # obligatoire pour le dépôt / push
```

Sans la section : exit code `2` au démarrage. Sans `api_key` :
exit `2` uniquement pour les commandes d'écriture (lecture
reste tolérée pour `montrer` / `rapatrier` sur dépôts publics).

## Vue d'ensemble

| Commande                  | Type    | Effet                                                       |
| ------------------------- | ------- | ----------------------------------------------------------- |
| `montrer`                 | Lecture | Affiche les métadonnées + fichiers d'un dépôt distant.      |
| `citer`                   | Lecture | Affiche la citation bibliographique d'un dépôt publié.      |
| `rapatrier`               | Lecture | Crée un Item ColleC depuis un dépôt Nakala.                 |
| `rafraichir`              | Lecture | Re-pull + diff sur un item déjà rapatrié.                   |
| `chercher-collections`    | Lecture | Cherche des collections publiques par un mot du titre.      |
| `rapatrier-collection`    | Lecture | Rapatrie une ou plusieurs collections Nakala dans un fonds. |
| `rafraichir-collection`   | Lecture | Re-pull + diffs des items liés d'une collection.            |
| `mettre-a-jour`           | Lecture | Tire d'un fonds ou d'une collection ce qui a changé sur Nakala. |
| `exporter-tableur`        | Lecture | Aplatit une collection Nakala en CSV / xlsx.                |
| `deposer`                 | Dépôt   | Crée un nouveau dépôt Nakala depuis un Item ColleC.         |
| `deposer-collection`      | Dépôt   | Crée collection Nakala + dépose ses items.                  |
| `synchroniser-organisation` | Dépôt | Aligne les collections Nakala sur l'arbre du fonds.         |
| `pousser`                 | Push    | `PUT /datas/{id}` — métadonnées d'un item (titre, etc.).    |
| `pousser-collection`      | Push    | Pousse l'entité collection puis ses items liés.             |
| `comparer-fichiers`       | Push    | Diff fichiers ColleC vs Nakala (lecture seule).             |
| `pousser-fichiers`        | Push    | Upload + `POST`/`DELETE` granulaires (+ `PUT` réordon.) — synchronise les binaires. |
| `publier`                 | Pub     | `pending → published` sur un item (DOI DataCite minté).     |
| `publier-collection`      | Pub     | Publie tous les items liés d'une collection.                |

**Dry-run par défaut** sur toutes les opérations d'écriture
(`deposer`, `pousser`, `publier`, `rapatrier`, `rafraichir`,
`mettre-a-jour`). Passer
`--no-dry-run` pour appliquer effectivement.

**Format de sortie** : `--format text` (défaut, Rich coloré) ou
`--format json` (scripts d'automatisation, structure stable).
Toutes les commandes l'exposent depuis la passe 20 P3+c.2.

## 1. Lecture

### `montrer`

Affiche les métadonnées + fichiers d'un dépôt sans toucher la base
locale. Pratique pour vérifier rapidement un DOI avant rapatriement.

```bash
archives-tool nakala montrer 10.34847/nkl.abcdef12
```

Le format text liste les fichiers si ≤ 20, sinon redirige vers
`--format json`. JSON expose les 5 champs `FichierNakala` (`nom`,
`sha1`, `taille`, `mime`, `embargo_actif`). Si le dépôt est **publié**,
une ligne « Citation » est ajoutée (récupérée via l'endpoint citation).

### `citer`

Affiche la citation bibliographique prête à l'emploi d'un dépôt
(`GET /datas/{id}/citation`, lecture seule).

```bash
archives-tool nakala citer 10.34847/nkl.abcdef12
archives-tool nakala citer 10.34847/nkl.abcdef12 --format json
```

Une citation n'a de sens que pour un dépôt **publié** (DOI DataCite
minté). Un dépôt en brouillon (`pending`) renvoie un texte « non
citable ». La même citation est surfacée sur la fiche item de l'UI web
(chargée à la demande, le service Nakala étant lent).

## 2. Rapatriement

### `rapatrier`

Crée un Item ColleC depuis un dépôt Nakala. Dérive la cote du DOI
sauf si `--cote` fourni. Matérialise les fichiers Nakala en
`Fichier` avec `iiif_url_nakala` (rendu navigable dans la
visionneuse).

```bash
# Dry-run : aperçu, ne crée rien
archives-tool nakala rapatrier 10.34847/nkl.abcdef12 --fonds PF

# Réel : crée l'item + cache + matérialise les fichiers
archives-tool nakala rapatrier 10.34847/nkl.abcdef12 \
    --fonds PF --cote PF-001 --no-dry-run
```

Refuse si la cote dérivée est déjà prise (collision avec un autre
item du fonds → exit 1, message explicite, suggestion `--cote`).

Idempotent : si le DOI est déjà rapatrié, retourne `deja_existant=True`
sans recréer (utiliser `rafraichir` pour mettre à jour).

### `rafraichir`

Re-tire le dépôt distant et calcule un diff par rapport à l'item
ColleC. Dry-run (défaut) affiche le diff sans écraser ;
`--no-dry-run` applique.

```bash
archives-tool nakala rafraichir 10.34847/nkl.abcdef12
```

Champs ColleC-only (notes_internes, type_collection…) préservés.
Le sha1 des fichiers n'est PAS re-synchronisé (utiliser
`comparer-fichiers` + `pousser-fichiers` pour ça).

### `chercher-collections`

Cherche des collections publiques par un mot de leur titre (recherche
publique de Nakala, sans clé) et les liste triées par titre, avec leur
nombre de données et leur DOI ; une collection déjà rapatriée le dit. Sert à
trouver les collections du fonds d'un autre déposant, que l'on passe ensuite
à `rapatrier-collection`. Au-delà de 250 résultats, la liste est coupée :
affiner. En JSON : `collections` (`doi`, `titre`, `nb_donnees`, `statut`,
`deja_rapatriee`), `total`, `titre_commun` (le titre proposé pour le fonds).

```bash
archives-tool nakala chercher-collections Somers
```

La page Nakala propose la même recherche (« Chercher des collections ») :
les collections trouvées y sont cochées, et un nouveau fonds les reçoit.

### `rapatrier-collection`

Rapatrie une ou plusieurs collections Nakala dans un fonds ColleC. Chaque
collection Nakala est reçue par une collection du fonds :

- celle qui porte déjà son DOI (une relance retrouve donc tout seule son
  fonds et sa collection) ;
- sinon `--collection COTE` : cette collection du fonds, qui reçoit le DOI,
  ou créée si elle n'existe pas (une seule collection Nakala) ;
- sinon, sans `--fonds`, une seule collection : un fonds est créé depuis la
  collection (titre, description ; cote `--nouveau-fonds` si donnée) et sa
  miroir la reçoit ;
- sinon : une collection libre créée dans le fonds, de cote dérivée du DOI.
  Plusieurs collections sans `--fonds` vont dans un nouveau fonds,
  `--nouveau-fonds COTE` (obligatoire) et `--titre-fonds TITRE` : c'est le
  cas d'un fonds d'un autre déposant, dont les collections arrivent à plat.

Une collection reçue garde son titre Nakala dans `titre_nakala` : la
synchronisation ne le recalcule pas. Les items ont pour cote un préfixe
suivi de l'identifiant du DOI (`PF-abcdef12`) ; le préfixe est `--prefixe`,
sinon la cote du nouveau fonds s'il reçoit plusieurs collections, sinon la
cote de la collection qui reçoit. Une donnée présente dans
plusieurs collections n'est créée qu'une fois, puis rangée dans chacune.

```bash
# Aperçu
archives-tool nakala rapatrier-collection 10.34847/nkl.716dhx95

# Por Favor, dans le fonds de presse
archives-tool nakala rapatrier-collection 10.34847/nkl.716dhx95 \
    --fonds PRESSE --collection PF --no-dry-run

# Le fonds d'un autre déposant : trouver ses collections, puis les rapatrier
archives-tool nakala chercher-collections Somers
archives-tool nakala rapatrier-collection 10.34847/nkl.e6bf9ntd \
    10.34847/nkl.86d17q5r --nouveau-fonds SOM \
    --titre-fonds "Archivo Armonía Somers"

# Plusieurs collections d'un autre déposant, dans un même fonds
archives-tool nakala rapatrier-collection 10.34847/nkl.aaaa1111 \
    10.34847/nkl.bbbb2222 --fonds SOM --prefixe AS --no-dry-run
```

Plusieurs collections exigent `--fonds`. Une collection déjà rapatriée dans
un autre fonds, ou une collection cible qui porte un autre DOI, est refusée
avant toute écriture. Items en erreur (cote déjà prise, métadonnées
invalides) collectés sans arrêter la boucle.

Le rapatriement lit aussi les droits de la clé : un item dont la clé ne peut
pas modifier la donnée (celle d'un autre déposant, non partagée en édition)
est en **lecture seule sur Nakala**. Sa couche Nakala (titre, description,
date, langue, type, DOI, créateurs, sujets…) ne change plus que par une mise
à jour tirée de Nakala ; l'état, le numéro, les notes et l'organisation
restent modifiables. `pousser`, `publier`, `pousser-fichiers` le refusent ;
`pousser-collection` et `publier-collection` le laissent de côté et le
listent (ligne `⊘`, clé JSON `lecture_seule`).

Ranger une donnée dans une collection n'est pas la modifier : cela dépend des
droits sur la **collection**. La donnée d'un autre déposant se range donc dans
tes collections (`deposer-collection`, `synchroniser-organisation`). Une
collection rapatriée qui appartient à un autre déposant ne reçoit rien :
`deposer-collection` la refuse, `pousser-collection` ne pousse pas son titre,
`synchroniser-organisation` n'y corrige rien et n'y range rien (ligne `⊘`,
clé JSON `collections_lecture_seule`) ; `rapatrier-collection` la signale
(clé JSON `modifiable` de chaque cible).

### `rafraichir-collection`

Boucle `rafraichir` sur tous les items liés. Items sans pendant
local listés en `non_lies` (à rapatrier).

```bash
archives-tool nakala rafraichir-collection 10.34847/nkl.716dhx95
```

### `mettre-a-jour`

Tire de Nakala ce qui a changé dans un fonds (toutes ses collections qui ont
un DOI) ou, avec `--collection COTE`, dans une collection et ses
sous-collections. Rien n'est envoyé vers Nakala ; la couche ColleC (état,
numéro, notes, rangement local) et les fichiers ne sont pas touchés. Le plan,
affiché en dry-run :

- **`~` / `·`** : un item dont la couche Nakala diffère, avec les champs en
  cause. `~` sera réécrit, `·` non. Par défaut, seuls les items en lecture
  seule le sont (Nakala fait foi) ; un item modifiable peut avoir une version
  locale plus récente. `--ecrire COTE` (répétable) choisit les items,
  `--ecrire-tout` les prend tous ;
- **`+ nouvelle`** : une donnée apparue dans une collection, avec sa future
  cote (même préfixe que ses voisines). Toutes sont rapatriées et rangées par
  défaut ; `--sans-nouvelle DOI` (répétable) en écarte une,
  `--sans-nouvelles` les écarte toutes ;
- **`⇄`** : un droit de la clé qui a changé (relu seulement avec une clé) ;
  appliqué d'office ;
- **`~ collection`** : titre ou description d'une collection d'un autre
  déposant ; appliqué d'office ;
- **`!`** : un item dont la donnée n'est plus dans sa collection Nakala.
  ColleC ne le supprime jamais.

Les fichiers d'un item suivent sa ligne `~` / `·` : `fichier ajouté`,
`fichier remplacé` (même nom, nouveau contenu, mis à jour en place : folio,
notes et annotations restent), `fichier modifié` (nom, description,
embargo), `ordre des fichiers`. Deux cas sont seulement signalés par une
ligne `!` : un fichier retiré de Nakala (gardé, son lien marche encore) et un
fichier dont le binaire local diffère de celui de Nakala (ColleC ne télécharge
pas de binaire ; le prochain `pousser-fichiers` refusera tant que ce n'est
pas tranché).

```bash
# Le plan
archives-tool nakala mettre-a-jour SOM
# Appliquer sur une collection, en réécrivant aussi un item modifiable,
# sans rapatrier les nouvelles données
archives-tool nakala mettre-a-jour SOM --collection MAN --no-dry-run \
    --ecrire AS-bbb2 --sans-nouvelles
```

La page du fonds et celle d'une collection proposent la même opération
(« Mettre à jour depuis Nakala »), avec une case par item et par nouvelle
donnée. En JSON : `items` (avec `lecture_seule`, `coche_par_defaut`,
`champs`, `fichiers`, `ordre_fichiers`), `fichiers_signales`, `nouvelles`, `droits`, `collections_tierces`, `retirees`, puis,
une fois appliqué, `items_ecrits`, `creees`, `droits_poses`,
`collections_ecrites`, `erreurs`.

## 3. Export tableur

### `exporter-tableur`

Aplatit une collection Nakala en CSV (`;`, UTF-8 BOM) ou xlsx, deux
granularités au choix :

- `--granularite donnee` : une ligne par donnée Nakala (item).
- `--granularite fichier` : une ligne par fichier (métadonnées de la
  donnée recopiées + colonnes techniques `nom`, `sha1`, `mime`,
  `taille`, `embargo`).

```bash
archives-tool nakala exporter-tableur 10.34847/nkl.716dhx95 \
    --granularite fichier --format xlsx --sortie pf_fichiers.xlsx
```

Lecture seule (pas d'accès à la base ColleC). Utile pour audit Nakala
ou import dans un autre système.

<a id="4-depot"></a>
## 4. Dépôt

Toutes les commandes d'écriture sont **dry-run par défaut**.

### `deposer`

Crée un nouveau dépôt Nakala depuis un Item ColleC :

1. Upload des fichiers locaux (résolus via `racines:` de la config).
2. `POST /datas` avec metas + files[] + statut.
3. Pose `Item.doi_nakala` (commit DB).

```bash
# Aperçu (statut par défaut = pending)
archives-tool nakala deposer PF-001 --fonds PF

# Réel + rattachement à une collection Nakala existante
archives-tool nakala deposer PF-001 --fonds PF --no-dry-run \
    --collection 10.34847/nkl.716dhx95
```

Garde-fous :
- Item déjà déposé (`doi_nakala` posé) → `deja_depose=True`,
  rien fait. Pour modifier les metas, utiliser `pousser`.
- Aucun fichier local résolvable → `DepotImpossible` (un item
  Nakala-only n'est pas re-déposable).
- Métadonnées insuffisantes (preflight refuse, ex. pas de créateur
  ni de date) → `MetaInvalide` exit 1. *Règle ColleC (qualité
  catalographique) : Nakala accepterait le dépôt sans — il n'exige
  que titre + type.*
- Si le `POST` échoue après uploads → cleanup best-effort des
  uploads orphelins côté Nakala.

### `deposer-collection`

Crée la collection Nakala (si pas déjà existante) puis dépose ses
items en boucle. Items déjà déposés → `sautes`, items sans fichier
local → `non_deposables`, erreurs metiers → `erreurs` (n'arrête pas
le lot).

```bash
archives-tool nakala deposer-collection PF-MIROIR --fonds PF \
    --statut-collection private --statut-donnee pending \
    --no-dry-run
```

Pour les **gros lots** (> 50 items), préférer la CLI à l'UI web : la
CLI a une journalisation propre et reprend plus simplement en cas
d'incident (cf. la décision « tâches de fond » dans
[CLAUDE.md](#) — runner mémoire avec reprise idempotente).

### `synchroniser-organisation`

Aligne les collections Nakala d'un fonds sur son arbre de collections,
une fois la miroir déposée. Le plan, affiché en dry-run :

- **`+ créer`** : chaque collection du fonds sans DOI. Toutes sont créées
  par défaut ; `--sans-creer COTE` (répétable) en écarte une, qui ne
  reçoit alors aucun rattachement ;
- **`~ titre`** : titre ou description à corriger (les métadonnées Nakala
  que ColleC ne gère pas sont gardées) ;
- **`↳`** : un item déposé et les collections de son arbre où il manque ;
- **`· détacher`** : un item présent dans une collection Nakala qui n'est
  plus dans son arbre. Rien n'est détaché par défaut : `--detacher CLE`
  (la clé affichée entre crochets, répétable) ou `--detacher-tout` ;
- **`!`** : une collection où plus aucun item de ColleC n'est rangé.
  ColleC ne supprime jamais de collection Nakala : la supprimer en
  retirerait tout ce qu'elle contient.

Les collections Nakala sans pendant dans ColleC, et les dépôts inconnus de
ColleC, ne sont jamais touchés.

```bash
# Le plan
archives-tool nakala synchroniser-organisation PF
# Appliquer, sans créer PF-74-T, en faisant un détachement
archives-tool nakala synchroniser-organisation PF --no-dry-run \
    --sans-creer PF-74-T --detacher 12:7
```

La page du fonds propose la même opération (« Synchroniser
l'organisation »), avec une case par création et par détachement.

<a id="5-push-metadonnees"></a>
## 5. Push métadonnées

### `pousser`

Re-tire le dépôt distant, calcule le diff par propriété, et applique
un `PUT /datas/{id}` qui **remplace** les metas (Nakala impose
l'envoi de la liste complète, pas un patch).

```bash
# Aperçu du diff
archives-tool nakala pousser PF-001 --fonds PF

# Réel
archives-tool nakala pousser PF-001 --fonds PF --no-dry-run
```

**Garde-fou published** (passe 22) : refus par défaut si l'item est
`status=published` côté Nakala. Modifier les metas d'un item publié
change ce qu'une citation externe reflète (le DOI persiste mais
résout vers un nouveau titre / créateur). Pour confirmer :

```bash
archives-tool nakala pousser PF-001 --fonds PF \
    --no-dry-run --force-published
```

Court-circuité automatiquement si aucun changement (idempotent
silencieux : push 2x sans modif est no-op).

### `pousser-collection`

Pousse l'**entité collection** (titre + description) puis boucle
`pousser` sur les items liés.

```bash
archives-tool nakala pousser-collection PF-MIROIR --fonds PF \
    --no-dry-run
```

Comportement collection :
- Sans `doi_nakala` sur la collection → seul les items sont poussés.
- Avec : fusion des metas Nakala non gérées par ColleC (préservées)
  + valeurs locales pour titre + description (champs ColleC-only).

Items publiés sans `--force-published` → collectés en `erreurs`
(n'arrête pas le lot, à la différence de `pousser` unitaire qui
exit 1).

## 6. Synchronisation fichiers

Cycle distinct des métadonnées : un fichier modifié dans
ScanTailor / OCR retraité doit être ré-uploadé. ColleC distingue
proprement la classification (passe P3+c.1) du push effectif
(passe P3+c.2).

### `comparer-fichiers`

Diff lecture seule entre les `Fichier` ColleC et les fichiers
distants. Classe en **6 catégories** :

| Catégorie               | Sens                                                |
| ----------------------- | --------------------------------------------------- |
| `inchanges`             | sha1 local = sha1 distant, aucune action au push.   |
| `modifies`              | binaire local change, sha1_nakala connu côté distant. |
| `nouveaux`              | binaire local, sha1 absent du distant, à uploader.  |
| `nakala_only_sans_local`| Fichier ColleC sans binaire local (rapatrié seul).  |
| `non_actifs_a_retirer`  | Fichier en CORBEILLE / REMPLACE, sera retiré au PUT.|
| `fichiers_fantomes`     | sha1_nakala désynchronisé du distant (bloque push). |

Plus une catégorie distante : `orphelins_distants` (sha1 sur Nakala
sans Fichier ColleC correspondant).

```bash
archives-tool nakala comparer-fichiers PF-001 --fonds PF \
    --format json | jq .compare
```

Aucune écriture. Pratique pour auditer avant un push.

### `pousser-fichiers`

Pipeline complet : compare → garde-fous → upload nouveaux/modifies →
`POST /datas/{id}/files` (additif) pour les ajouts → `DELETE
/datas/{id}/files/{sha1}` pour les retraits (anciens modifiés,
orphelins, non-actifs) → `PUT files[]` de **réordonnancement** construit
depuis l'état distant relu (fixe l'ordre, sans drop silencieux) → mise à
jour `Fichier.sha1_nakala` + `iiif_url_nakala` + journal
`OperationPushNakala`.

```bash
# Aperçu (plan d'exécution sans toucher au distant)
archives-tool nakala pousser-fichiers PF-001 --fonds PF

# Réel avec retrait d'orphelins distants confirmé
archives-tool nakala pousser-fichiers PF-001 --fonds PF \
    --no-dry-run --retirer-orphelins

# Item publié : flag dangereux explicite
archives-tool nakala pousser-fichiers PF-001 --fonds PF \
    --no-dry-run --force-published
```

Six garde-fous (dans cet ordre d'évaluation) :

1. **`fichiers_fantomes`** (diagnostic) : un Fichier ColleC porte un
   `sha1_nakala` qui ne matche plus le distant. Refus loud →
   re-rapatrier ou nettoyer.
2. **Backfill incomplet** (diagnostic) : un Fichier
   `nakala_only_sans_local` sans `sha1_nakala`. Re-rapatrier l'item
   (le rapatriement remplit `sha1_nakala`).
3. **`DepotPublie`** (consent) : item `status=published`. Confirmer
   avec `--force-published` (DANGEREUX : casse les citations
   externes).
4. **`OrphelinsDetectes`** (consent) : sha1 distants sans pendant
   ColleC. Confirmer avec `--retirer-orphelins`.
5. **`PushImpossible`** (plan vide) : tous les fichiers seraient
   retirés. Nakala refuse un dépôt sans fichier (403 sur le dernier,
   H3) → refus en amont.
6. **`ContenuDuplique`** (pré-vol) : le set final contient deux sha1
   identiques. Nakala refuse les doublons de sha1 (422) → refus avant
   toute mutation, pour ne pas laisser un état partiel en push
   granulaire.

Sortie text liste les compteurs par catégorie + avertissements
critiques (fantôme, published). JSON expose le rapport complet
(`compare.{inchanges,modifies,…,orphelins_distants}` + `statut_distant`
+ `mod_date_distant`).

## 7. Publication

**Toutes les opérations de publication sont IRRÉVERSIBLES** : Nakala
mint un DOI DataCite définitif. Dry-run par défaut, double
confirmation requise (`--no-dry-run`).

### `publier`

Bascule un dépôt `pending → published`.

```bash
# Aperçu (recommandé avant de basculer)
archives-tool nakala publier PF-001 --fonds PF

# Réel — IRRÉVERSIBLE
archives-tool nakala publier PF-001 --fonds PF --no-dry-run
```

Le service émet un log `WARNING` `publication item IRREVERSIBLE START`
côté `nakala_depot.logger` (utile pour un agrégateur de logs en
prod).

### `publier-collection`

Boucle `publier` sur tous les items liés d'une collection. Items
sans `doi_nakala` → `non_lies` (rien fait), erreurs metiers →
`erreurs` (n'arrête pas le lot).

Publier est réservé au propriétaire de la donnée et à ses administrateurs :
une donnée qu'un collègue t'a partagée en édition se pousse mais ne se
publie pas. `publier` la refuse avant d'écrire ; `publier-collection` la met
de côté (ligne `⊘`, clé JSON `non_publiables`).

```bash
archives-tool nakala publier-collection PF-MIROIR --fonds PF \
    --no-dry-run
```

Symétrique de `pousser-collection` : la collection Nakala n'est pas
publiée explicitement (les collections n'ont pas de statut
`published` au sens DOI DataCite), seuls ses items le sont.

## Format JSON pour scripts

Toutes les commandes exposent `--format json` (passes 18-20). La
structure est stable et garde-foutée par tests de régression
systématiques. Exemple `pousser-fichiers` :

```json
{
  "cote_item": "PF-001",
  "doi": "10.34847/nkl.abc",
  "dry_run": false,
  "applique": true,
  "derive": false,
  "plan": [...],
  "sha1s_uploades": ["abc..."],
  "sha1s_retires": [],
  "compare": {
    "inchanges": [...],
    "modifies": [...],
    "nouveaux": [...],
    "nakala_only_sans_local": [...],
    "non_actifs_a_retirer": [...],
    "fichiers_fantomes": [],
    "orphelins_distants": [],
    "mod_date_distant": "2026-06-14T12:00:00",
    "statut_distant": "pending"
  }
}
```

Voir [Pour développeurs → Services]({{ repo_main }}/src/archives_tool/api/services/nakala_depot.py)
pour les dataclasses sous-jacentes.

## Codes de sortie

Conventions communes à toutes les commandes Nakala :

| Code | Sens                                                       |
| ---- | ---------------------------------------------------------- |
| `0`  | Succès (ou no-op idempotent).                              |
| `1`  | Erreur métier (item introuvable, garde-fou, erreur API).   |
| `2`  | Erreur de configuration (section `nakala:` absente, etc.). |

Pour un script bash en boucle : tester `$? -eq 0` après chaque
appel ; les autres codes signifient interruption manuelle requise.

## Observabilité

Tous les services Nakala émettent des logs structurés via
`archives_tool.api.services.nakala_depot.logger` et
`archives_tool.api.services.nakala_fichiers.logger` (passes 8 + 21) :

- `INFO` sur les events métiers : `START`, `OK`, `COMMIT`, `END`,
  compteurs.
- `WARNING` sur les conditions à risque : cleanup d'uploads orphelins,
  publications IRREVERSIBLES, dérive distant détectée.
- `DEBUG` opt-in pour le détail par fichier dans les boucles.

Pour activer en CLI :

```bash
export PYTHONLOGGING=INFO  # ou DEBUG pour tout
archives-tool nakala deposer PF-001 --fonds PF --no-dry-run
```

Aucun secret ni PII dans les logs (cote, DOI, compteurs, sha1
tronqués 12 chars). Sécuritaire pour Loki / Sentry / Datadog.

## Voir aussi

- [Concepts → Nakala comme première classe](../concepts.md) — pourquoi
  `Item.doi_nakala` et `Collection.doi_nakala` sont des colonnes
  dédiées (pas en `metadonnees`).
- [Reference → Formats d'export](../../reference/exports.md) —
  l'exporter CSV bulk de Nakala (complémentaire de `deposer`,
  workflow alternatif).
- [Pour développeurs → Backlog Nakala collection]({{ repo_main }}/docs/developpeurs/backlog-nakala-collection.md)
  — détails techniques internes (P1.5, P3+, etc.).
