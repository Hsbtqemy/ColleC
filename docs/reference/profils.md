# Profils d'import

Un profil d'import est un fichier YAML qui décrit **comment lire un
tableur existant et une arborescence de scans** pour amorcer un
fonds (et sa [collection miroir auto-créée](../guide/concepts.md#collection-miroir))
en base, ou pour verser des items dans un fonds existant et, au choix,
dans une de ses collections.

> **Vous écrivez votre premier profil ?** Voir le guide pas-à-pas
> dans [Premier import](../premiers-pas/premier-import.md). Ce
> document-ci est la référence complète du format, à consulter une
> fois les bases acquises.

## Rôle

Les profils sont un **point d'entrée**, pas une configuration
permanente :

- Ils servent à rapatrier du travail déjà fait ailleurs (tableurs
  historiques, exports Nakala, fichiers de catalogueur·ice·s).
- Une fois l'import terminé, la base locale devient la source de
  vérité. Modifier le profil n'affecte pas les items déjà en base.
- Les profils sont versionnés dans Git sous `profiles/` (référence)
  et fournis à l'outil via la CLI ou l'interface au moment de
  l'import.

## Principes de validation

- **Stricte** : `extra="forbid"` sur tous les modèles Pydantic. Toute
  clé inconnue ou mal orthographiée lève une erreur explicite avec
  localisation dans le YAML.
- **Versionnée** : tout profil doit commencer par
  `version_profil: 2`. Les profils v1 (avec `collection:` racine) sont
  rejetés avec un message de migration manuelle (voir plus bas).
- **Erreurs utiles** : Pydantic 2 remonte le chemin YAML + la valeur
  attendue + la valeur reçue. `ProfilInvalide` les reformate en une
  liste lisible.

## Migration depuis v1 (V0.9.0-gamma.1)

Le format v2 sépare explicitement deux concepts qui étaient confondus
en v1 :

- **Fonds** : le corpus brut (revue, fonds personnel, ensemble de
  correspondance). C'est l'entité racine, créée à l'import.
- **Collection miroir** : créée automatiquement avec le fonds, regroupe
  par défaut tous ses items. Optionnellement personnalisable via la
  section `collection_miroir:`.

Pour migrer un profil v1 :

1. Renommer la section `collection:` en `fonds:`.
2. Changer `version_profil: 1` en `version_profil: 2`.
3. Retirer `parent_cote` (la hiérarchie de collections a disparu).
4. Optionnel : ajouter une section `collection_miroir:` pour
   personnaliser la miroir auto-créée (titre, description, phase,
   DOI Nakala).

Les profils v1 sont rejetés à l'import avec exit code 2 et le message
de migration ci-dessus. **Pas de migration automatique** : la situation
v1 → v2 est ambiguë (fallait-il faire de la collection un fonds ou
une collection libre rattachée ? que devient `parent_cote` ?). Mieux
vaut migrer manuellement, c'est rapide.

## Structure générale

```yaml
version_profil: 2

fonds:           # nouveau fonds (entité racine) — ou fonds_existant
  cote: "..."
  titre: "..."
  # ... autres champs de FondsProfil

# fonds_existant: "..."   # à la place de fonds: — cote d'un fonds en base

collection_miroir:   # optionnel, nouveau fonds seulement
  titre: "..."       # par défaut hérite de fonds.titre
  phase: "..."
  doi_nakala: "..."

collection_cible:    # optionnel : range aussi les items dans une collection
  cote: "..."
  titre: "..."       # requis si la collection est à créer
  parent: "..."      # optionnel, à la création

tableur:         # description du fichier source
  chemin: "..."
  # ... options de lecture

granularite_source: "item"   # ou "fichier"

mapping:         # dict champ cible → colonne(s) source
  cote: "..."
  # ...

fichiers:        # optionnel : résolution des scans
  racine: "..."
  motif_chemin: "..."

valeurs_par_defaut:          # copiées sur chaque item
  langue: "fra"

decomposition_cote:          # optionnel : regex nommée
  regex: "..."
  stockage: "hierarchie"

decomposition_type:          # optionnel : colonne à séparateur
  colonne: "Type"
  separateur: " | "
  niveaux: ["categorie", "sous_categorie"]
  stockage: "typologie"
```

## Sections — référence

### `fonds`

Métadonnées du fonds cible, écrites telles quelles sur `Fonds` en
base (principe d'autonomie). Sa cote doit être unique globalement.

Champs : `cote` (obligatoire), `titre` (obligatoire), `description`,
`description_publique`, `description_interne`, `personnalite_associee`,
`responsable_archives`, `date_debut`, `date_fin` (période du fonds).
L'éditeur, le lieu, la périodicité et l'ISSN d'une publication se
mappent sur les items, pas sur le fonds : un fonds de presse contient
plusieurs titres (retirés du fonds en REF-4).

### `fonds_existant`

Cote d'un fonds déjà en base, **à la place** de la section `fonds:` :
l'import y verse ses items (dans sa miroir) au lieu de créer un fonds.
Un profil porte `fonds:` ou `fonds_existant:`, jamais les deux ni aucun ;
`collection_miroir:` ne s'emploie qu'avec `fonds:`.

L'import crée des items, il ne les met pas à jour : si une cote du tableur
existe déjà dans le fonds, l'aperçu (dry-run) la signale et l'import réel
s'arrête **avant toute écriture**. Retirer ces lignes ou changer leur cote.

Une section `fonds:` dont la cote est déjà prise est refusée de même, avec
un renvoi vers `fonds_existant:` : rien n'est versé par mégarde dans un
fonds existant.

### `collection_cible`

Collection du fonds qui reçoit en plus les items importés (ils vont
toujours dans la miroir). Facultative, avec `fonds:` comme avec
`fonds_existant:`.

- `cote` (obligatoire) : si une collection de cette cote existe dans le
  fonds, elle est reprise **telle quelle** (`titre`, `description`,
  `parent` sont ignorés) ;
- sinon elle est créée comme collection libre : `titre` est requis,
  `description` facultative, `parent` (cote d'une collection du même
  fonds, pas la miroir) la place dans l'arbre. Avec un nouveau fonds, pas
  de parent : la collection est créée directement sous le fonds.

Le DOI de collection Nakala commun à tous les items (`doi_collection_nakala`)
se propage sur la collection cible quand l'import la crée, sinon sur la miroir
d'un fonds qu'il crée ; jamais sur une collection qui existait déjà. Si la
collection cible est une collection Nakala d'un autre déposant, l'aperçu
avertit : les items y sont rangés en local, le dépôt ne pourra pas les y
ranger sur Nakala.

```yaml
version_profil: 2
fonds_existant: "HK"
collection_cible:
  cote: "HK-S1"
  titre: "Série 1"
  parent: "HK-S"
tableur:
  chemin: "inventaire-serie-1.xlsx"
mapping:
  cote: "Cote"
  titre: "Titre"
```

### `collection_miroir`

Personnalisations optionnelles de la collection miroir auto-créée.
**Section facultative** : si absente, la miroir hérite de `cote` et
`titre` du fonds, le reste reste à `None` / valeurs par défaut.

Champs (tous optionnels) : `cote` (par défaut = fonds.cote),
`titre` (par défaut = fonds.titre), `description`,
`description_publique`, `description_interne`, `phase` (parmi
`numerisation` / `catalogage` / `revision` / `finalisation` /
`archivee` / `en_pause`), `doi_nakala`, `personnalite_associee`,
`responsable_archives`.

Cas d'usage :
- Distinguer titre du fonds vs titre de la collection publiée
  (« Hara-Kiri » → « Hara-Kiri (collection complète) »).
- Renseigner un DOI Nakala dès l'import, parce que la collection est
  déjà déposée.
- Avancer la phase de la miroir au-delà du défaut `catalogage`.

### `tableur`

Description du fichier source.

| Clé | Défaut | Rôle |
|---|---|---|
| `chemin` | obligatoire | Relatif au profil, ou absolu : `.xlsx`, `.xls`, `.ods`, `.csv` ou `.tsv`. |
| `feuille` | première feuille | Nom de feuille Excel. |
| `ligne_entete` | `1` | Numéro 1-indexé de la ligne d'en-têtes. |
| `lignes_ignorer_apres_entete` | `0` | Sauter des lignes de notes. |
| `valeurs_nulles` | `["none", "n/a", "s.d.", "NaN", ""]` | Converties en `NULL`. |
| `separateur_csv` | `";"` | Si `.csv`. |
| `encodage` | `"utf-8"` | |

### `granularite_source`

- `"item"` (défaut) : une ligne = un item.
- `"fichier"` : une ligne = un fichier. L'importer regroupera les
  lignes par `cote` pour constituer les items. Le mapping **doit**
  alors inclure une clé `cote` (vérifié à la validation).

### `mapping`

Dictionnaire `champ cible → source`. La clé désigne :

- Une colonne dédiée d'`Item` : `cote`, `titre`, `date`, `numero`,
  `annee`, `type_coar`, `langue`, `description`, `doi_nakala`,
  `doi_collection_nakala`, `etat_catalogage`.
- Un champ étendu : `metadonnees.<nom>` (ex. `metadonnees.auteurs`,
  `metadonnees.sujets`) — écrit dans la colonne JSON `Item.metadonnees`.

La valeur prend une des trois formes ci-dessous.

### Les trois formes de mapping

**Forme 1 — chaîne simple**

```yaml
cote: "Cote"
titre: "Titre"
```

Nom de la colonne source, pas de transformation. Équivalent interne à
`MappingSimple(source="Cote")`.

**Forme 2 — colonne unique avec séparateur ou transformation**

```yaml
metadonnees.collaborateurs:
  source: "Aristes et collaborateurs"
  separateur: " / "
```

Utile quand une colonne contient une liste encodée avec séparateur,
ou qu'on veut normaliser (slug, majuscules...). Équivalent interne à
`MappingTransforme`.

Transformations acceptées sur `transformation` (forme 2 et forme 3) :

| Valeur | Sémantique |
|---|---|
| `slug` | `lower` + non-alphanumériques remplacés par tirets + collapse. |
| `upper` | `str.upper()`. |
| `lower` | `str.lower()`. |
| `strip` | Suppression des espaces en bordure. |
| `strip_accents` | NFD + filtrage des diacritiques combinants + NFC. |

Toute autre valeur lève une `ProfilInvalide` à la validation, avec
la liste des valeurs acceptées dans le message.

**Forme 3 — agrégation multi-colonnes**

```yaml
metadonnees.sujets:
  sources: ["sujet 1_fr", "sujet 2_fr", "sujet 3_fr"]
  separateur_sortie: " | "
```

Plusieurs colonnes concaténées avec un séparateur. Équivalent interne
à `MappingAgrege`. Les valeurs nulles (selon `valeurs_nulles`) sont
ignorées avant concaténation.

### `fichiers`

Résolution des scans dans une arborescence.

| Clé | Défaut | Rôle |
|---|---|---|
| `racine` | obligatoire | Nom d'une racine logique (configurée en local). |
| `motif_chemin` | obligatoire | Template avec `{champ}` OU regex avec groupes nommés. |
| `type_motif` | `"template"` | `"regex"` pour une regex — validée à la validation. |
| `recursif` | `true` | Descendre dans les sous-dossiers. |
| `extensions` | `[".tif", ".tiff", ".jpg", ".jpeg", ".png", ".pdf"]` | Extensions acceptées. |
| `template_nommage_canonique` | `None` | Pour renommage ultérieur (pas utilisé à l'import). |

### `valeurs_par_defaut`

Dictionnaire de valeurs copiées sur chaque item créé. Convention
posée : ces valeurs sont **écrites** sur chaque item, pas résolues
dynamiquement (cohérent avec le principe d'autonomie).

### `decomposition_cote`

Décomposition d'une cote composée en sous-parties par regex nommée.
Résultat stocké dans `Item.metadonnees[<stockage>]` (défaut
`hierarchie`).

### `decomposition_type`

Décomposition d'une colonne « Type » multi-niveaux à séparateur.
Résultat stocké dans `Item.metadonnees[<stockage>]` (défaut
`typologie`).

## Profil d'index de personnes (TRA-1)

Un autre profil, plus court, dit comment lire un **index de personnes** pour
[`archives-tool index importer`](../guide/cli/index-personnes.md). La page
« Index » d'un item en saisit un dans un formulaire. Une clé inconnue est
refusée.

Clés communes :

| Clé | Défaut | Rôle |
|---|---|---|
| `forme` | obligatoire | `tableau`, `ours` ou `personnes` |
| `annexe` | tous les tableurs (`ours` : `*.json`) | Motif du nom de l'annexe à lire dans chaque item |
| `feuille` | première feuille | Feuille du classeur |
| `certitude` | `attribuee` | `signee`, `attribuee` ou `douteuse` |
| `roles` | `{}` | Table « intitulé lu : rôle » ; un intitulé absent est montré, pas inventé |

Tableurs lus : `.xlsx`, `.xls`, `.ods`, `.csv`, `.tsv`.

**`tableau`** : un index tabulaire, une ligne par image.

| Clé | Défaut | Rôle |
|---|---|---|
| `colonne_image` | obligatoire | Nom de l'image sans extension, ou son rang |
| `correspondance_image` | `nom` | `nom` ou `ordre` (rang dans l'item, 1, 2, 3…) |
| `colonne_personne` | obligatoire | La personne |
| `separateur_personnes` | aucun | Plusieurs personnes dans une cellule (`\|`) |
| `role` ou `colonne_role` | l'un des deux | Un rôle fixe, ou une colonne d'intitulés (traduits par `roles`) |
| `colonne_page_imprimee`, `colonne_titre` | aucune | Page imprimée, titre de la pièce |
| `type_piece` | `Dessin` | Type des pièces créées |

**`ours`** : un JSON aux entrées « rôle : nom ».

| Clé | Défaut | Rôle |
|---|---|---|
| `cles` | `[Créateur, Contributeur]` | Clés JSON qui portent les entrées |
| `type_piece_ours` | `Ours` | Type de la pièce de l'item |

**`personnes`** : un tableau de personnes, sans pièce.

| Clé | Défaut | Rôle |
|---|---|---|
| `colonne_forme` | obligatoire | Forme(s) publiée(s) |
| `separateur_formes` | `" / "` | Plusieurs formes dans une cellule |
| `marqueur_pseudonyme` | `"*"` | Marque d'un pseudonyme, ôtée de la forme |
| `colonne_nom`, `colonne_prenom` | aucune | Donnent le nom civil (`Nom, Prénom`) |
| `colonne_naissance`, `colonne_mort` | aucune | Dates, en texte |
| `colonne_forme_retenue` | aucune | Forme normalisée ; sinon la première forme lue |
| `colonne_liens` | aucune | URL séparées par des blancs |

Exemples, sur le corpus d'essai Por Favor : l'index des dessins de chaque
numéro, son ours, la table des personnes.

```yaml
forme: tableau
annexe: "*.xls"
colonne_image: Código
colonne_personne: Gráficos
colonne_page_imprimee: Página
role: Dessin
```

```yaml
forme: ours
roles:
  Director: Direction
  Consejo de dirección: Conseil de direction
  Colaboradores: Collaboration
  Diseño gráfico: Conception graphique
```

```yaml
forme: personnes
annexe: "*.ods"
colonne_forme: "Nom ou pseudo publié"
colonne_nom: Nom
colonne_prenom: Prenom
colonne_naissance: "Année naissance"
colonne_mort: "Année mort"
colonne_forme_retenue: "Normalisé AFNOR NF Z 44-061"
colonne_liens: "Liens externes"
```

### Profil de suggestions depuis le texte

[`archives-tool index suggerer`](../guide/cli/index-personnes.md#index-suggerer)
lit les lignes de crédit du texte des pages selon un profil `forme: texte`.
Sans profil, les valeurs par défaut valent ; la page « Suggestions depuis le
texte » en règle les motifs, les signatures et la certitude.

| Clé | Défaut | Rôle |
|---|---|---|
| `forme` | `texte` | Obligatoire dans un fichier |
| `motifs` | intitulés courants en espagnol, catalan, français et anglais | Table « intitulé lu : rôle » ; `Texte + Dessin` pour deux rôles |
| `signatures` | `true` | Proposer les signatures « por X » (« par », « by ») de noms connus |
| `role_signature` | `Texte` | Rôle d'une signature |
| `roles_principaux` | `[Texte, Scénario, Entretien]` | Rôles qui font de la ligne un article |
| `type_principal` | `Article` | Type de la pièce d'un crédit principal |
| `types` | `{Dessin: Dessin, Photographie: Photographie}` | Type de la pièce d'un autre crédit, par rôle (à défaut, le rôle) |
| `certitude` | `attribuee` | `signee`, `attribuee` ou `douteuse` |

```yaml
forme: texte
motifs:
  Dibujos: Dessin
  Textos: Texte
  Fotos: Photographie
  Texto y dibujos: Texte + Dessin
```

## Exemples

Quatre fixtures représentatives sous `tests/fixtures/profils/` :

- `cas_item_simple/` — granularité item, mapping simple, arborescence
  plate (inspiré de Hara-Kiri).
- `cas_fichier_groupe/` — granularité fichier, DOI Nakala par item
  et DOI collection partagé (inspiré d'un export Nakala type Por Favor).
- `cas_hierarchie_cote/` — `decomposition_cote` + `decomposition_type`,
  arborescence à deux niveaux en mode regex (inspiré d'Ainsa).
- `cas_uri_dc/` — colonnes nommées par URI Dublin Core, deux
  agrégations multi-colonnes avec séparateurs distincts.

Ces fixtures servent de contrats vivants : toute évolution du schéma
doit les garder valides ou, si rupture, les mettre à jour en même
temps.

## Erreurs fréquentes

### « Extra inputs are not permitted »

Une clé n'est pas reconnue (typo, champ renommé, ou clé déplacée).
Vérifier l'orthographe et consulter la référence ci-dessus. La
validation est volontairement stricte pour éviter les dérives
silencieuses (profil accepté mais champ ignoré).

### « decomposition_cote.regex invalide »

La regex n'a pas compilé. Erreur typique : parenthèse non fermée,
groupe nommé mal formé. Tester la regex dans un REPL
(`import re; re.compile(...)`) avant de sauver le profil.

### Chemin du tableur non résolu

Les chemins relatifs sont résolus **depuis le dossier contenant le
profil YAML**, pas depuis le cwd. Si un test ou un script se plaint
d'un tableur introuvable, vérifier que le YAML est bien à la racine
du chantier et que le chemin relatif démarre correctement.

### Version non supportée

`version_profil` absent ou différent de `2` : rejet.

- **`version_profil: 1`** ou présence de `collection:` racine sans
  `fonds:` : déclenche `ProfilObsoleteV1` avec message de migration
  (voir « Migration depuis v1 » plus haut).
- **Autre valeur** (3, 99, etc.) : rejet Pydantic standard.
