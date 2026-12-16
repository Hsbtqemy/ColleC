# Texte, index et annotation — orientations

> Ouverte le 2026-12-10, à l'issue d'un point d'usage, après REF-3.
> **Statut : orientations prises ; le modèle est fixé depuis le 2026-12-16 par
> la note de cadrage de TRA-1,
> [`texte-index-annotation-cadrage.md`](texte-index-annotation-cadrage.md),
> qui prime sur celle-ci.** Elle recadre la finalité (2) de la refondation
> (`refondation.md` § 6). Pour le détail technique déjà réfléchi, elle
> s'appuie sur `ocr-module-future.md` (texte, ALTO, FTS5) et
> `annotations-image-future.md` (zones, W3C, Annotorious) ; elle prime sur
> eux quand ils divergent.

## 1. Le but

Compléter les collections et les rendre **lisibles, cherchables et
annotables textuellement**. Trois choses :

1. le **texte** des documents (océrisé, transcrit), indexé pour la recherche ;
2. un **index de personnes** (auteurs, dessinateurs, photographes…), qu'on
   peut consulter à l'échelle d'un numéro, d'une revue ou d'un fonds ;
3. des **commentaires** posés sur une zone d'image ou sur un passage de texte.

L'alignement fin texte-image reste possible, mais **ne sera jamais aussi
poussé que dans BéDéditeur** : ce n'est pas le but. Le mode transcription
(`refondation.md` § 6) sert à produire ou corriger le texte là où il manque.

Tout ce qui suit appartient à la **couche ColleC** (`structure-projet.md`
§ 6). Ça marche donc sur tout fonds rapatrié, y compris celui d'un autre
déposant, sans rien repousser vers Nakala.

## 2. Ce qui existe déjà

- Recherche plein texte **FTS5** sur les métadonnées : `item_fts` (cote,
  titre, description, notes, métadonnées), `fonds_fts`, `collection_fts`
  (`db.py`, `api/services/recherche.py`). Le texte des documents n'y est pas.
- Une **transcription par fichier** (`Fichier.description_externe`).
- Des **zones annotées** sur les images : `AnnotationRegion`, au format W3C
  Web Annotation, avec un sélecteur (fragment ou SVG) et des corps qui
  portent une fonction (`tagging`, `identifying`, `commenting`) ; édition par
  Annotorious 2.7 ; routes `api/routes/annotations.py`.

## 3. Le texte

- **Sources**, combinables : couche texte d'un PDF déjà océrisé (pdfplumber),
  fichiers texte ou ALTO déposés avec les données (Nakala en contient
  parfois), moteur de reconnaissance (option d'installation), saisie à la
  main. Le texte reconnu **pré-remplit sans jamais écraser** une saisie.
- **Granularité** : une image (un `Fichier`). C'est l'unité affichée et
  l'unité des résultats.
- **Recherche** : le texte entre dans l'index FTS5 ; un résultat donne un
  extrait et ouvre la bonne image du bon document.
- Articulation avec `description_externe` : voir `ocr-module-future.md`,
  « Articulation avec `Fichier.description_externe` » (l'OCR alimente, ne
  remplace pas).

## 4. L'index de personnes

### Le besoin

Recenser les personnes présentes dans un numéro, mais aussi dans une revue
entière et dans un fonds entier. Exemple : un dessinateur a travaillé dans
plusieurs numéros d'une revue, et dans plusieurs revues d'un fonds ; on veut
**rassembler et voir tous ses dessins**. La précision possible **dépend du
corpus** : parfois on sait seulement qu'il a collaboré à un numéro, parfois on
peut encadrer chaque dessin.

### Le modèle esquissé

On sépare **ce qu'on repère dans le document** de **qui l'a fait** :

- **Personne** : une forme retenue, des **variantes** (dont les signatures,
  monogrammes et pseudonymes), en option un lien vers une autorité (IdRef,
  BnF, VIAF).
- **Pièce** : ce qu'on repère dans un item (un dessin, un article, une
  photo, une publicité…). Un **type** (vocabulaire contrôlé), un **titre**
  facultatif, et une liste **ordonnée** de 0 à n **emplacements**.
- **Emplacement** : une image (`Fichier`), avec en option une zone sur cette
  image, et en option le numéro de page imprimée comme simple étiquette.
- **Participation** : une personne, un **rôle** (vocabulaire contrôlé :
  dessin, texte, photographie, traduction…), un **degré de certitude**
  (signée, attribuée, douteuse). Une pièce peut avoir plusieurs participations,
  ou aucune (pièce non signée, à attribuer plus tard).

On compte les emplacements en **images** plutôt qu'en pages imprimées : avec
des doubles pages numérisées d'un seul tenant, les deux ne coïncident pas.

### Les cas à couvrir

| Cas | Dans le modèle |
|---|---|
| Plusieurs dessins (ou textes) d'une même personne sur la même page | plusieurs pièces, chacune sa zone, sur la même image |
| Un article sur une double, triple ou quadruple page | une pièce, 2 à 4 emplacements |
| Une double page numérisée en une seule image | une pièce, un emplacement |
| Un dessin à cheval sur deux images | une pièce, deux emplacements avec zone |
| Un article qui reprend plus loin (« suite p. 12 ») | des emplacements non consécutifs, dans l'ordre de lecture |
| Un dessin avec le texte d'une autre personne | une pièce, deux participations |
| Une pièce non signée | aucune participation pour l'instant |
| On sait seulement « X a collaboré au n° 12 » (ours, sommaire) | une pièce sans emplacement |

### Les échelles sont calculées

Une participation est rattachée au niveau le plus fin connu. Les vues larges
**se calculent en remontant** : l'item → ses collections → leurs ancêtres →
le fonds → toute la base (même logique que l'appartenance aux ancêtres,
`structure-projet.md` § 3). On obtient sans rien saisir de plus :

- l'index d'un numéro, d'une revue (sa collection), d'une branche, d'un fonds ;
- la **page d'une personne** : ses pièces groupées par fonds, puis par revue,
  puis par numéro. Chaque pièce y figure **une fois**, avec son titre et une
  vignette (la première zone, sinon la première image) ; un clic ouvre la
  pièce entière, ses images dans l'ordre ;
- la même personne à travers plusieurs fonds.

### Pré-remplissage depuis Nakala

Au rapatriement, les créateurs déclarés dans les métadonnées Nakala peuvent
proposer des participations au niveau de l'item (pièce sans emplacement), à
rapprocher d'une personne. Une proposition, jamais un écrasement.

### Choix techniques proposés

- **Des tables dédiées** (personne, variante, pièce, emplacement,
  participation), pas une sorte d'annotation : un index, c'est compter et
  regrouper par revue, par fonds, par rôle, et une table relationnelle le fait
  en SQL simple.
- La **zone** d'un emplacement réutilise `AnnotationRegion` (même sélecteur,
  mêmes pixels du master), plutôt qu'un second stockage de rectangles.
- **Export** : une participation sur une zone se sérialise en annotation W3C
  de fonction `identifying` ; l'index entier sort aussi en tableur.

## 5. Les commentaires

Un seul modèle d'annotation, **deux ancrages** :

- sur une **zone** d'image : existe (`AnnotationRegion`) ;
- sur un **passage** du texte : à ajouter, ancré par citation (sélecteur W3C
  `TextQuoteSelector`, avec la position en secours), pour survivre à une
  correction du texte.

## 6. Questions ouvertes

- **Pseudonymes** : une variante d'une personne, ou une personne distincte
  liée à la vraie ? Un pseudonyme collectif (plusieurs personnes) impose la
  seconde forme.
- **Autorités** : lien manuel vers IdRef / BnF / VIAF, ou recherche assistée
  (API IdRef) ? Quand ?
- **Public ou privé** : quelles annotations et quelles parties de l'index
  passent dans le site (SITE-1) ? Une annotation porte-t-elle une visibilité ?
- **Annotorious** 2.7 ou 3 (`refondation.md` § 5) : à trancher avant
  d'étendre les zones.
- **Effort de saisie** : quels raccourcis pour indexer vite (créer une pièce
  en traçant sa zone, rôle et personne retenus d'une pièce à la suivante) ?
