# Structure d'un projet : fonds, collections imbriquées, Nakala — note de cadrage

> Ouverte le 2026-12-10 avec Hugo, pendant REF-3, à partir d'une question
> d'apparence locale (huit colonnes de collection éditables nulle part).
> **Statut : décisions prises ; schéma fait dans REF-4** (migration de
> départ, 2026-12-11) ; la synchronisation avec Nakala dans ORG-1, après
> REF-4. Prime sur la section « Hiérarchie archivistique » de
> `decisions.md`, qui décrivait un `parent_id` retiré à la refonte V0.9.0.
> Complétée le même jour (point d'usage) : fonds d'autres déposants et deux
> couches (§ 5 et 6).

## 1. Le besoin

Le prochain usage réel est un **fonds de presse** : des journaux, des
magazines et des revues, dont Por Favor, encore à numériser et à déposer.
L'organisation de ce fonds (un titre, puis des années ou des contenants) se
construit **dans ColleC**, puis se pousse vers Nakala. Les contenants physiques
(caisses, chemises) sont des collections, comme les séries.

Plus largement, ColleC travaille à côté de Nakala dans les deux sens, avec
trois usages de même rang (`refondation.md` § 2) : créer puis déposer ;
rapatrier ce qui est déjà déposé, le modifier, le repousser ; rapatrier
**n'importe quel fonds public** seulement pour le consulter, mieux organisé.

ColleC ne connaît aujourd'hui qu'un niveau : un fonds, sa miroir, des
collections libres à plat. Et il suppose « un fonds = une revue » : éditeur,
périodicité et ISSN sont des colonnes du fonds (et, sans usage, de la
collection).

## 2. Ce que font les déposants sur Nakala

Nakala est **plat** : une collection ne contient pas d'autre collection, mais
une donnée peut appartenir à plusieurs collections. Toute hiérarchie y est une
convention. Deux fonds publics d'autres déposants, mesurés le 2026-12-10
(listes complètes des données, comparées) :

- **Un arbre** (Archivo Armonía Somers, `10.34847/nkl.d8der2w4`) : fonds ›
  série › sous-série, encodé dans les titres (« Archivo Armonía Somers / Obras,
  Creaciones, Producciones – Entrevistas »), chaque donnée rattachée à toutes
  ses collections ancêtres. Les séries sont entièrement incluses dans le fonds,
  les sous-séries dans leur série — **sauf une** : la seule donnée d'une
  sous-série manque dans sa série. C'est le risque d'une cohérence tenue à la
  main.
- **Des axes qui se croisent** (Archivo Julio Cortázar, `10.34847/nkl.dcfeojtz`) :
  une donation et une caisse se recouvrent partiellement (32 données communes
  sur 113 et 56) ; une chemise et une œuvre ont exactement le même contenu.
  Ni arbre ni erreur : deux découpages du même fonds.

Ces deux fonds ont servi d'exemples : ils disent quelles organisations le
modèle doit permettre. Comme tout fonds public, ils pourront être rapatriés
pour consultation (§ 5).

## 3. Décisions

| Question | Décision |
|---|---|
| Rôles | Le **fonds** dit la provenance. Une **collection** est un sous-ensemble : série, sous-série, titre de périodique, contenant, ensemble thématique. L'**item** est l'unité décrite (un numéro, une lettre, une photo). |
| Imbrication | Une collection a **au plus un parent, facultatif**. Sans parent, elle est directement sous son fonds. Le parent appartient au même fonds (les transversales ne s'imbriquent qu'entre elles). Pas de cycle (contrôle applicatif) ; profondeur libre. |
| Axes parallèles | Pas de mécanisme dédié : deux collections sœurs, et un item dans les deux. Un item appartient à autant de collections que nécessaire, dans plusieurs branches. |
| Appartenance | **Seule l'appartenance directe est enregistrée.** L'appartenance aux ancêtres se **calcule** — à l'affichage, dans les comptes, aux exports, au push. Elle ne peut donc pas dériver. Conséquence assumée : un item ne peut pas être dans une sous-collection sans être dans son parent ; si c'est voulu, les deux sont sœurs. La miroir garde son invariant actuel (tout item de son fonds), cohérent avec ce calcul. |
| Métadonnées | Pas d'héritage parent → enfant (principe 8, autonomie des items). L'identité d'une publication (titre de la revue, éditeur, périodicité, ISSN, lieu) vit **sur chaque item** — c'est ce que Nakala lit, et c'est la pratique observée. Une collection peut proposer des valeurs à la saisie ; elles s'écrivent sur l'item. |
| Colonnes de périodique de la collection | **Retirées** dans la migration de départ : `titre_secondaire`, `editeur`, `lieu_edition`, `periodicite`, `issn`, `date_debut`, `date_fin`, `notes_internes` (aucune valeur dans les bases, aucun équivalent sur une collection Nakala, `description_interne` couvre les notes). Aussi `metadonnees` (vide) et `doi_collection_nakala_parent`, remplacé par le parent ColleC. |
| Colonnes de périodique du fonds | **Retirées** aussi (décidé le 2026-12-11) : `editeur`, `lieu_edition`, `periodicite`, `issn`. Un fonds de presse contient plusieurs titres ; l'identité d'une publication vit sur l'item. `date_debut` / `date_fin` restent : c'est la période du fonds. |
| Suppression d'un parent | **Refusée** tant que la collection a des sous-collections (décidé le 2026-12-11), avec un message qui les nomme : on les déplace ou les supprime d'abord. Rien ne se réorganise sans qu'on le voie. |
| La miroir | **Ni parent ni enfant.** Elle correspond à la collection Nakala du fonds (§ 4) : une collection sans parent est déjà « sous le fonds », c'est-à-dire sous elle. |
| Titres Nakala | **Libres.** À la création d'une collection, ColleC propose « Fonds / Série – Sous-série » calculé depuis l'arbre ; modifiable. **Précisé le 2026-12-15** : colonne `titre_nakala` facultative ; vide, le titre est recalculé à chaque dépôt (il suit renommages et déplacements) ; rempli, il est envoyé tel quel. Une collection rapatriée devra recevoir le titre Nakala lu, pour qu'un push ne le recalcule pas. |

## 4. Pousser l'organisation vers Nakala

La base locale est la référence (principe 1) ; Nakala en reçoit une
projection à plat :

- chaque collection ColleC déposée ↔ une collection Nakala (`doi_nakala`) ;
  la miroir ↔ la collection Nakala du fonds ;
- un item déposé appartient, sur Nakala, à ses collections directes **et à
  tous leurs ancêtres**, plus la miroir.

**Synchroniser** = comparer cet état voulu à l'état réel lu sur Nakala, puis
montrer l'aperçu (principe 3) avant d'appliquer :

- collections Nakala manquantes : créées ; titres changés : corrigés ;
- rattachements manquants (dont ceux aux ancêtres) : appliqués, visibles dans
  l'aperçu ;
- **détachements** (un item déplacé dans ColleC) : **listés un par un, à
  cocher** ;
- collection Nakala vidée : **signalée, jamais supprimée**.

Mise en œuvre (ORG-1, 2026-12-15) : `api/services/nakala_organisation.py`,
page « Synchroniser l'organisation » du fonds et commande
`nakala synchroniser-organisation`. Elle exige une miroir déposée et couvre la
miroir et les collections libres du fonds, pas les transversales. Les
collections à créer sont toutes proposées, cochées, chacune décochable ; une
collection écartée ne reçoit aucun rattachement. Ce que ColleC ne connaît pas
n'est jamais touché : collection Nakala sans pendant local, dépôt d'une
collection connue qu'aucun item ne porte. Le plan est refait à l'application,
et les collections de chaque dépôt sont relues juste avant l'écriture. Elle
s'exécute en synchrone, comme le push d'une collection ; pour un gros fonds,
la CLI est préférable.

Dry-run par défaut (le poste vise la production). Au dépôt d'un item, ses
collections Nakala sont toutes données d'un coup (`collectionsIds`). Contraintes
connues (`nakala-savoir-api.md`) : rattacher = `POST /datas/{id}/collections`,
détacher = `DELETE /datas/{id}/collections` ; une collection ne passe pas en
`public` tant qu'elle contient une donnée `pending`.

**Vérifié sur apitest** (2026-12-15, `scripts/explorer_rattachement_collections_nakala.py`) :
une donnée **publiée** (les 178 numéros de Por Favor le sont) se rattache et
se détache sans changer de statut ni de version ; les deux routes sont tout ou
rien (une collection du lot déjà rattachée, ou pas rattachée, donne un 500 et
rien n'est fait), d'où l'envoi de la seule différence.

## 5. Rapatrier

### Por Favor, dans le fonds de presse

Côté fonds de l'utilisateur, seul Por Favor est à reprendre pour l'instant : une collection Nakala plate et
publique (`10.34847/nkl.716dhx95`, titre « Por Favor » en espagnol,
description en français), 178 données qui n'appartiennent à rien d'autre.
Dans le nouveau modèle, Por Favor devient **une collection du fonds de
presse**, pas un fonds. La base actuelle se re-rapatrie (refondation, § 4) :
créer le fonds de presse et la collection Por Favor (DOI `nkl.716dhx95`), puis
rapatrier **vers cette collection**. Aujourd'hui, le rapatriement fait d'une
collection Nakala un fonds et pose son DOI sur la miroir : il faut une cible
« collection d'un fonds existant ». Le push suivant rattachera les numéros à la
collection Nakala du fonds de presse.

### Les fonds d'autres déposants

**Décidé le 2026-12-10** : on peut rapatrier **n'importe quel fonds public**
pour le consulter, l'indexer, l'annoter, et le **réorganiser localement**.

- Le fonds rapatrié devient un fonds ColleC ; ses collections Nakala
  deviennent des collections **à plat**, comme sur Nakala. ColleC ne
  reconstruit pas l'organisation des autres automatiquement.
- L'utilisateur peut ensuite construire **sa propre organisation** par-dessus
  (collections imbriquées, axes croisés), comme pour un fonds à lui. Cette
  organisation ne part vers Nakala **que sur action explicite** (déposer,
  synchroniser, avec aperçu) : ranger les données des autres dans ses propres
  collections Nakala ne les modifie pas (§ 6). Décision du 2026-12-16, qui
  remplace « jamais poussée » du 10 décembre.
- Aide possible, plus tard et sur demande : l'inclusion des appartenances
  (toutes les données de B sont dans A) suffit à **proposer** un arbre, même
  quand les titres ne l'encodent pas.
- Données sous embargo : métadonnées visibles, fichiers absents ; la fiche
  dit « sous embargo jusqu'au… ».

**Mise en œuvre (ORG-1, 2026-12-16)** : on trouve les collections d'un fonds
tiers par un mot de leur titre (page Nakala « Chercher des collections »,
commande `nakala chercher-collections`, `api/services/nakala_recherche.py`) :
la recherche publique de Nakala (`/search`, `scope=collection`) les rend avec
leur nombre de données, triées par titre (les titres « Fonds / Série » se
suivent alors), à cocher ; coller des DOI reste possible. Plusieurs
collections sans fonds désigné vont dans un **nouveau fonds** dont on donne
la cote et le titre (titre proposé : le début commun des titres) ; elles y
deviennent des collections libres à plat, de cote dérivée du DOI, et la
miroir ne prend aucun DOI. Le préfixe des cotes d'items est alors, par
défaut, la cote du fonds (`SOM-abcdef12`). Une seule collection garde le
comportement d'avant : elle devient la miroir du fonds créé.

Vérifié en lecture sur la production le 2026-12-16 (sans clé, base jetable) :
le fonds Armonía Somers se trouve en 32 collections ; leur rapatriement crée
438 items et 5 392 fichiers sans erreur, toutes les collections à plat et en
lecture seule ; une collection se place sous une autre en local ; la mise à
jour lancée juste après ne trouve aucune différence. Reste à voir, sur
demande : proposer comme miroir la collection qui contient toutes les autres
(celle du fonds, 438 données sur Nakala), plutôt qu'une miroir locale en
double.

## 6. Deux couches

Ce que ColleC tient sur un fonds se range en deux couches, qui n'ont pas la
même source de vérité :

| Couche | Contenu | Source de vérité | Modifiable |
|---|---|---|---|
| **Nakala** | métadonnées des données et des collections, fichiers | Nakala, tant qu'on n'a pas les droits ; la base locale, si on les a (principe 1) | seulement **si l'utilisateur a les droits sur Nakala** ; sinon lecture seule, et une mise à jour depuis Nakala qui ne fait que tirer |
| **ColleC** | organisation locale, texte océrisé, index de personnes, annotations | la base locale | toujours, sur tout fonds ; rien n'est poussé vers Nakala sans les droits |

Conséquences :

- la lecture seule, aujourd'hui un réglage **global** (`est_lecture_seule`),
  devient aussi une propriété **par fonds et par couche** ;
- au rapatriement, ColleC doit savoir si l'utilisateur a les droits
  d'écriture sur les données (vérifié sur apitest le 2026-12-15, voir plus
  bas) ;
- pour un fonds tiers, la synchronisation est **à sens unique** (tirer) ; un
  changement sur Nakala est montré en aperçu avant d'écraser la copie locale,
  et ne touche jamais la couche ColleC ;
- pour un fonds à soi, l'organisation suit le § 4 (projection poussée) ; pour
  un fonds tiers, elle reste locale.

**Mise en œuvre (ORG-1, 2026-12-15)** : les droits se tiennent **par
item**, dans `Item.nakala_modifiable` (vrai, faux, ou vide pour un item non
lié ou jamais lu, traité comme modifiable). Le rapatriement le pose depuis la
portée `editable` de la clé (`external/nakala/droits.py`, une lecture paginée
par rapatriement) ; un dépôt par ColleC le met à vrai. La couche Nakala d'un
item (`api/services/couche_nakala.py`) : titre, description, date, langue,
type COAR, DOI, et les clés de `metadonnees` remplies depuis Nakala
(créateurs, auteurs, sujets, licence, langues, `dcterms_*`), et pour chaque
fichier son nom, son contenu, son embargo et sa description
(`Fichier.description_externe`). Sur un item en lecture seule, le formulaire
la montre figée, la description d'un fichier ne s'édite plus (403,
formulaire masqué), l'édition en ligne la refuse
(403), le service ignore ce qu'un formulaire y change ; seule une mise à jour
tirée de Nakala l'écrit. Pousser, publier et pousser des fichiers la refusent
(`LectureSeuleNakala`). Publier demande plus que modifier : le propriétaire
ou un administrateur de la donnée ; une donnée partagée en édition se
modifie mais ne se publie pas (`PublicationReservee`, sonde à deux comptes du
2026-12-16) ; les lots de collection laissent ces items de côté et
les listent dans leur aperçu. La page du fonds le signale, et retire pousser
et publier quand aucun item n'est modifiable. La couche ColleC (état, numéro,
notes, organisation, rôle des fichiers, texte des pages de TRA-1) reste
modifiable.

**Ranger n'est pas modifier (2026-12-16)** : rattacher une donnée à une
collection, ou l'en retirer, ne change pas la donnée (statut, version, date de
modification identiques ; seul `collectionsIds` suit) et Nakala le permet avec
les seuls droits sur la **collection** (sonde
`scripts/explorer_rattachement_tiers_nakala.py`). La donnée d'un autre
déposant se range donc dans ses propres collections Nakala : le dépôt de
collection et la synchronisation de l'organisation la rattachent comme les
autres. Le droit qui compte est celui sur la collection,
`Collection.nakala_modifiable`, posé au rapatriement depuis les drapeaux de
`GET /collections/{id}` (les mêmes que ceux d'une donnée) et à vrai pour une
collection créée par ColleC ; la synchronisation relit les drapeaux. Une
collection d'un autre déposant ne reçoit rien : ni dépôt, ni titre poussé ou
corrigé, ni donnée rangée ou retirée ; l'aperçu la signale.

**Mettre à jour depuis Nakala (2026-12-16)** : un bouton sur la page du
fonds (toutes ses collections qui ont un DOI) et sur celle d'une collection
(elle et ses sous-collections), et la commande `nakala mettre-a-jour`
(`api/services/nakala_mise_a_jour.py`). On tire seulement ; rien n'est envoyé
vers Nakala. L'aperçu montre, sans rien écrire :

- les items dont la couche Nakala diffère, champ par champ, chacun avec sa
  case : **cochée** pour un item en lecture seule (Nakala fait foi),
  **décochée** pour un item modifiable (la version locale peut être plus
  récente, à pousser plutôt). Une clé de `metadonnees` venue de Nakala et
  retirée de la donnée disparaît aussi en local ;
- les données apparues dans une collection : proposées, cochées, avec leur
  future cote (le préfixe le plus fréquent chez leurs voisines, sinon la cote
  de la collection), rapatriées et rangées dans cette collection ;
- les droits de la clé, relus (portée `editable`, seulement avec une clé) :
  appliqués d'office ;
- titre Nakala et description d'une collection d'un autre déposant : appliqués
  d'office, miroir comprise (son titre Nakala est gardé au rapatriement) ;
  ils ne s'éditent pas dans ColleC, pas plus que le DOI, donc rien de local
  n'est écrasé ; ceux d'une collection à soi se poussent, ils ne se tirent
  pas ;
- les données retirées d'une collection Nakala : signalées, **jamais
  supprimées** en local (notes, texte des pages et rangement restent).

Les **fichiers** d'un item suivent sa case
(`api/services/nakala_mise_a_jour_fichiers.py`), appariés par sha1 puis, pour
les restes, par nom :

- **ajouté** sur Nakala : un `Fichier` est créé (une référence Nakala ;
  ColleC ne télécharge pas de binaire) ;
- **remplacé** (même nom, nouveau sha1) : mis à jour en place ; folio, type
  de page, notes et annotations restent, les aperçus locaux sont effacés
  pour être refaits ;
- **modifié** (même sha1) : nom, description, embargo repris ; l'ordre
  devient celui de Nakala, sauf si ColleC a remis les pages de l'item en
  ordre (ORD-1, `Item.ordre_local_le`) : l'ordre local est gardé et un
  fichier ajouté va en fin (`ordre-pages-cadrage.md` § 3) ;
- **retiré** de Nakala : signalé, jamais supprimé. Son lien marche encore :
  une donnée publiée sert toujours, par son sha1, le téléchargement et
  l'image IIIF d'un fichier retiré, avec ou sans clé (sonde
  `scripts/explorer_fichier_retire_nakala.py`, 2026-12-16) ;
- **contenu différent** d'un fichier qui a un binaire local : signalé
  seulement. Prendre le sha1 de Nakala ferait renvoyer l'ancien binaire au
  prochain push, classé « modifié », sans garde-fou ; sans rien changer, le
  push voit le fichier de Nakala comme orphelin et refuse par défaut.

Un fichier purement local (sans `sha1_nakala`) n'est jamais touché ; il
passe après ceux de Nakala.

La couche ColleC n'est jamais touchée : état, numéro, notes, rangement
local, clés de `metadonnees` propres à ColleC ; d'un fichier, folio, type de
page, notes, annotations. Une donnée présente dans deux collections
relues n'est comparée qu'une fois. Ce mécanisme remplace, sur la page du
fonds, le bouton « Rafraîchir depuis Nakala », qui ne relisait que la miroir.

Le texte, l'index de personnes et les annotations sont détaillés dans
[`texte-index-annotation.md`](texte-index-annotation.md).

## 7. Ce que ça change

**REF-4 (migration de départ)** — schéma : `Collection.parent_id` (FK, même
fonds, anti-cycle, miroir exclue, suppression d'un parent refusée tant qu'il a
des enfants) ; retrait des colonnes du § 3, de la collection et du fonds. Les
bases d'avant la refondation ne se migrent pas : l'application et la CLI les
refusent avec un message ; `data/archives.db` (un rapatriement de 716dhx95,
sans saisie locale) est mise de côté et se re-rapatrie.

**ORG-1 (après REF-4)** :

- services : ancêtres et descendants d'une collection, comptes directs / totaux ;
- interface : arbre des collections sur la page du fonds, choix du parent,
  titre Nakala proposé ;
- dépôt : `collectionsIds` complets ; documents déjà déposés rattachés au lieu
  d'être sautés ;
- synchronisation de l'organisation avec aperçu (§ 4) ;
- rapatriement vers une collection d'un fonds existant (§ 5) ;
- rapatriement d'un fonds d'autres déposants, organisation locale par-dessus
  (§ 5) ;
- lecture seule par fonds et par couche, droits Nakala lus au rapatriement,
  mise à jour à sens unique avec aperçu (§ 6) ;
- import (assistant et profils) vers une collection, pas seulement le fonds.

## 8. Questions ouvertes

- ~~Les colonnes de périodique du **fonds**~~ : retirées (§ 3, 2026-12-11).
Tranchées le 2026-12-15 :

- **Unité de rapatriement d'un fonds tiers** : une ou plusieurs collections
  Nakala choisies (DOI collés, ou cochés dans une recherche par titre depuis
  le 2026-12-16) ; un seul fonds ColleC les reçoit, chacune
  devient une collection à plat. Ni « tout un déposant », ni une collection
  par fonds imposée.
- **Cote des items rapatriés** : un préfixe choisi au rapatriement (par
  défaut la cote de la collection cible, `PF`) suivi de l'identifiant du DOI :
  `PF-abcdef12`. Unique dans le fonds, stable aux mises à jour, et dit à quel
  titre l'item appartient ; c'est aussi la convention pour plusieurs titres
  dans un même fonds (un préfixe par titre).
- **Droits** : par donnée. Chaque item est modifiable ou en lecture seule
  (couche Nakala) selon les droits de la clé sur sa donnée ; le push ne vise
  que les modifiables, les autres ne font que tirer ; un fonds peut mêler les
  deux. Source : les drapeaux `isOwner` / `isEditor` / `isDepositor` /
  `isAdmin` de `GET /datas/{id}`, relatifs à la clé (`nakala-savoir-api.md`).
  Vérifié sur apitest le 2026-12-15 (`scripts/explorer_droits_nakala.py`) :
  la clé peut modifier une donnée si `isOwner`, `isAdmin` ou `isEditor` est
  vrai, ce qui revient à sa présence dans la portée `editable` de
  `POST /users/datas/{scope}` ; `isDepositor` seul ne suffit pas. Ranger
  une donnée dans une collection n'est pas la modifier : cela dépend des
  droits sur la collection (vérifié le 2026-12-16, § 6).
- **Titres et descriptions multilingues** : toutes les langues sont gardées,
  affichées et **modifiables** dans l'interface, et repoussées sans perte
  (Por Favor : titre espagnol, description française). C'est la décision la
  plus lourde (formulaires, recherche, exports) : chantier à part, LANG-1
  (décidé le 2026-12-16).

Tranchée le 2026-12-16 :

- **Import vers une collection** : un profil porte `fonds:` (nouveau fonds,
  comme avant) ou `fonds_existant:` (cote d'un fonds en base), l'un ou
  l'autre, rien d'implicite ; `collection_cible:`, facultative, range en plus
  les items dans une collection du fonds, créée si sa cote n'existe pas
  (titre requis, parent facultatif), reprise telle quelle sinon. Les items
  vont toujours dans la miroir. Dans un fonds existant, une cote d'item déjà
  prise fait refuser l'import avant toute écriture : l'import crée, il ne met
  pas à jour. L'assistant pose le même choix à l'étape fonds ; les pages fonds
  et collection ont un bouton « Importer ici ».
