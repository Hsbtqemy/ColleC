# Texte, index et annotation — note de cadrage (TRA-1)

> Ouverte le 2026-12-16 avec Hugo, à la clôture d'ORG-1.
> **Statut : décisions prises, rien de codé.** Fixe le modèle avant tout code,
> comme le demande la fiche `pilotage/TRA-1.md`. Part des orientations de
> [`texte-index-annotation.md`](texte-index-annotation.md) (2026-12-10) et
> prime sur elles, comme sur `ocr-module-future.md` et
> `annotations-image-future.md`, là où elles divergent.

## 1. Décisions du 2026-12-16

| Question | Décision |
|---|---|
| Où vit le texte | Une **table à part**, couche ColleC, pour tous les fonds. `Fichier.description_externe` reste la description du fichier sur Nakala (couche Nakala, `structure-projet.md` § 6) |
| Unité | La **page d'un fichier** : `(fichier, page)`, page 1 pour une image. Une page de PDF se rend en image pour être vue et annotée comme une image |
| Pseudonymes | Une **variante** de la personne par défaut ; un pseudonyme collectif, ou qui a sa propre carrière, devient une **personne à part, liée** à chacune des vraies |
| Annotorious | **Passage à la version 3**, ouvert par une page de test sous la CSP de ColleC ; si elle échoue, on garde la 2.7 |
| Ordre des lots | Texte, puis Annotorious 3 et index de personnes, puis commentaires sur un passage, puis mode transcription et moteurs |
| Moteurs | **EasyOCR** au départ (éprouvé dans BéDéditeur), **Tesseract** à évaluer |
| Autorités | **Lien manuel** (IdRef, BnF, VIAF, Wikidata) dès l'index ; la recherche assistée (API IdRef) plus tard, en lot à part |

## 2. Ce qui existe, ce qui change

- **`Fichier.description_externe`** : la description d'un fichier sur Nakala,
  poussée et tirée avec la donnée, figée quand la donnée est en lecture seule
  (ORG-1). Elle n'est plus « la transcription du scan » : elle devient une
  **source** possible du texte d'une page (§ 4), jamais sa maison.
- **`AnnotationRegion`** : zones W3C sur un fichier, éditées par Annotorious
  2.7 sur OpenSeadragon 4.1. Elle ne connaît pas la page : une zone sur un PDF
  est impossible aujourd'hui. Elle gagne une page (§ 3) et un second ancrage,
  le passage (§ 7).
- **Recherche FTS5** : métadonnées seulement (`item_fts`, `fonds_fts`,
  `collection_fts`). Le texte des pages entre dans un index à part (§ 5).
- **Dérivés** : `pypdfium2` rend déjà la première page d'un PDF ; il rendra
  chaque page.
- **Binaire Nakala** : ColleC ne télécharge pas encore le binaire d'un fichier
  (`GET /data/{doi}/{sha1}`, sans clé pour une donnée publique). Il le faut
  pour lire la couche texte et rendre les pages d'un PDF rapatrié.

## 3. La page

Une ligne par page de fichier qui a du texte, une zone ou un emplacement : on
ne crée pas les pages d'avance.

**`page_fichier`**

| Colonne | Rôle |
|---|---|
| `fichier_id`, `numero` | la page (1 pour une image) ; unique ensemble ; suppression en cascade avec le fichier |
| `largeur_px`, `hauteur_px` | l'**espace de référence** des coordonnées (ci-dessous) |
| `texte` | le texte de la page, en ordre de lecture |
| `texte_source` | qui l'a écrit en dernier : `pdf`, `nakala`, `fichier`, `ocr:easyocr`, `ocr:tesseract`, `manuel` |
| `texte_moteur` | version du moteur ou de l'extracteur, pour une passe automatique |
| `texte_touche` | vrai dès qu'une personne l'a saisi ou retouché |
| `verrouillee_le`, `verrouillee_par` | verrou contre les passes automatiques (la saisie à la main reste permise) |
| `version`, traçabilité | verrou optimiste, comme les autres entités |

**Espace de référence des coordonnées.** Pour une image, ses pixels
(`Fichier.largeur_px`, `hauteur_px`). Pour une page de PDF, la page rendue à
**300 dpi** (points × 300 / 72), comme le prévoit BéDéditeur. Toute zone se
stocke dans cet espace, quelle que soit la taille du rendu affiché ou
recadré : on la ramène par un facteur d'échelle (BéDéditeur
`pipeline/ocr.py`, `_open_image`).

**`AnnotationRegion.page`** : entier, 1 par défaut ; la migration met 1 aux
zones existantes.

**Rendu.** Une page de PDF se rend à la demande (pypdfium2) et se met en
cache comme un dérivé ; OpenSeadragon l'affiche comme une image, Annotorious y
trace des zones. Le binaire vient du fichier local, sinon de Nakala, téléchargé
dans un **cache de l'instance**, purgeable : un intrant régénérable, jamais un
fichier de l'utilisateur, jamais la vérité (principe 1).

## 4. Le texte

**Sources**, toutes combinables, dans l'ordre où elles arrivent :

1. **`pdf`** : la couche texte d'un PDF déjà océrisé, mots et boîtes par
   **pdfplumber** (MIT ; entre dans les dépendances avec le premier lot) ;
   c'est le cas de Por Favor, sans aucun moteur.
2. **`nakala`** : la description d'un fichier **image** sur Nakala, qui sert
   souvent de transcription chez les déposants. Jamais pour un PDF de plusieurs
   pages (une description pour N pages).
3. **`fichier`** : un texte ou un ALTO déposé avec la donnée.
4. **`ocr:<moteur>`** : un moteur de l'extra `[ocr]` (lot 4).
5. **`manuel`** : la saisie.

**Règle de remplissage** (reprise de BéDéditeur, durcie) : une passe
automatique n'écrit que sur une page **non verrouillée** dont le texte est
**vide** ; sur demande explicite, elle peut aussi remplacer un texte machine
**non retouché**. Elle n'écrit **jamais** sur un texte retouché
(`texte_touche`). BéDéditeur laisse un `only_empty=false` écraser aussi la
saisie : pas ici.

**Pas de table de mots** au départ (1,4 million de lignes estimées pour Por
Favor, `ocr-module-future.md`). Les boîtes des mots servent à remplir les
zones (lot 4) et, plus tard peut-être, au surlignage ; on les relit dans la
source quand il le faut.

## 5. La recherche

- **`page_fts`** : un index FTS5 à part, une ligne par page (`texte` indexé ;
  `page_fichier.id` non indexé), mis à jour par des triggers sur
  `page_fichier`. On ne concatène **pas** le texte des pages dans `item_fts` :
  chaque modification d'un item rebalaierait toutes ses pages, et le texte
  noierait le titre dans le classement.
- Un résultat donne un **extrait** (`snippet`) et ouvre **la bonne page du bon
  item** dans la liseuse. La page de recherche montre ces résultats à part,
  avec la même portée (fonds, collection et ses sous-collections, ORG-1).
- Ingestion en masse : contourner les triggers puis reconstruire l'index
  (pattern `reindexer_fts`).

## 6. L'index de personnes

Le modèle esquissé le 2026-12-10 (`texte-index-annotation.md` § 4) est retenu.
Les tables :

**`personne`** : `forme_retenue` ; `genre` (`personne` ou `collectif`) ;
`notes` ; liens manuels `uri_idref`, `uri_bnf`, `uri_viaf`, `uri_wikidata`.

**`variante_personne`** : `personne_id`, `forme`, `genre` (`graphie`,
`signature`, `monogramme`, `pseudonyme`) ; unique par personne et forme.

**`lien_personne`** : `personne_id`, `liee_id`, `type` (`pseudonyme_de`).
Un pseudonyme collectif est une personne de genre `collectif` liée à
chacun de ses membres.

**`piece`** : ce qu'on repère dans un item. `item_id`, `type` (vocabulaire
contrôlé : dessin, article, photo, publicité…), `titre` facultatif, `notes`.

**`emplacement`** : `piece_id`, `ordre` (ordre de lecture), `fichier_id` et
`page`, zone facultative (`annotation_id` vers `AnnotationRegion`, mêmes
pixels de référence), `page_imprimee` facultative (une étiquette). De 0 à n
par pièce : 0 pour « X a collaboré au n° 12 ».

**`participation`** : `piece_id`, `personne_id`, `variante_id` facultative (la
forme lue sur la pièce), `role` (vocabulaire contrôlé : dessin, texte,
photographie, traduction…), `certitude` (`signee`, `attribuee`, `douteuse`).

Règles :

- **Les échelles se calculent** en remontant l'item, ses collections et leurs
  ancêtres, le fonds (même calcul que l'appartenance, `structure-projet.md`
  § 3). Rien ne se saisit deux fois.
- La **page d'une personne** montre chaque pièce **une fois**, groupée par
  fonds, revue, numéro, avec une vignette (la première zone, sinon la première
  page).
- **Créateurs Nakala** : proposés à la volée depuis les métadonnées de l'item
  (une participation au niveau de l'item, à rapprocher d'une personne). Rien
  n'est écrit tant qu'on ne valide pas.
- **Export** : une participation sur une zone sort en annotation W3C
  `identifying` ; l'index entier sort aussi en tableur (principe 2).
- Les zones `identifying` existantes ne sont pas converties : ColleC n'a pas
  encore servi sur des données réelles, elles restent des annotations.

## 7. Les commentaires

Un seul modèle, `AnnotationRegion`, deux ancrages sur une même page :

- **zone** : `selecteur_type` `fragment` ou `svg` (existe) ;
- **passage** : `selecteur_type` `texte`, sélecteur W3C `TextQuoteSelector`
  (`exact`, `prefix`, `suffix`) avec `TextPositionSelector` (`start`, `end`)
  en secours, sur le texte de la page.

Quand le texte change, le passage se **réancre** : on cherche la citation
avec son contexte ; trouvée, la position suit ; sinon rien n'est réécrit et
l'annotation passe **à revoir** (nouvelle colonne `a_revoir`). C'est la règle
de BéDéditeur (`releves.py`, `reancrer_releves`).

## 8. Le mode transcription

Une page dédiée, îlot JavaScript qui échange du JSON (pas des fragments HTMX),
sur le modèle de BéDéditeur : crop net de la zone à la résolution de
référence, éditeur, `Tab` / `Maj+Tab` d'une zone à l'autre, `Échap` pour
sortir, enregistrement automatique (anti-rebond d'une demi-seconde, envoi
forcé avant de changer de zone), concurrence optimiste avec bandeau de conflit
(409).

- Une zone de texte est une `AnnotationRegion` de motivation `supplementing`
  (celle des transcriptions dans IIIF Presentation 3) qui porte son texte.
  Quand une page a de telles zones, son texte se **recompose** depuis elles,
  dans l'ordre ; sinon il se saisit d'un bloc. À confirmer au lot 4, avant
  son code.
- Les zones se tracent à la main ; un détecteur reste optionnel et ne fait pas
  partie de TRA-1.

**Moteurs (extra `[ocr]`).** EasyOCR (Apache-2.0) au départ ; Tesseract
(Apache-2.0, via pytesseract, Apache-2.0) à évaluer sur les imprimés denses.
docTR et PaddleOCR (Apache-2.0) notés, non retenus. Écartés pour leur licence :
ultralytics (AGPL-3.0), Surya (GPL-3.0). Licences à revérifier à
l'intégration, version par version.

Règles reprises de BéDéditeur :

- sans l'extra, l'application tourne et les routes de reconnaissance
  répondent **503** (présence testée par `importlib.util.find_spec`) ;
- **un seul verrou d'inférence** pour toutes les passes, routes et lots
  (BéDéditeur `pipeline/jobs.py`, `ML_LOCK`) ; les lots passent un par un en
  tâche de fond ;
- les modèles se chargent à la première passe et se **déchargent après un
  délai d'inactivité** (minuterie réarmée à chaque passe, déchargement sous
  le verrou sans bloquer, puis `gc.collect()` et `malloc_trim` sous glibc) :
  BéDéditeur a planté deux fois par manque de mémoire avant d'y arriver
  (`pipeline/modeles.py`) ;
- une page verrouillée est écartée d'une passe, et c'est signalé.

## 9. Annotorious 3

- **Pourquoi** : la 2.7 est la branche ancienne (2.7.19, janvier 2026) ; la 3
  évolue (3.10.0, novembre 2026). BSD-3-Clause, dépendances MIT (pixi.js 7,
  uuid). Accepte OpenSeadragon 4 à 6 : rien à changer à OpenSeadragon 4.1
  pour l'instant.
- **Risque** : la 3 dessine avec pixi.js en WebGL, qui pourrait vouloir du
  code généré à l'exécution, interdit par la CSP stricte de ColleC (non
  vérifié).
- **Donc** : le lot s'ouvre par une page de test servie avec la vraie CSP
  (tracer, modifier, supprimer une zone ; console sans violation). Si elle
  échoue, on garde la 2.7 et la note le dit.
- Le lot réécrit `annotations_osd.js` et vérifie la sérialisation W3C
  (aller-retour sans perte des zones existantes) ; il ajoute la page (§ 3).

## 10. Les lots

1. **Texte** : `page_fichier`, téléchargement du binaire Nakala en cache,
   couche texte des PDF (pdfplumber), description Nakala d'une image comme
   source, `page_fts`, résultats de recherche avec extrait et lien vers la
   page. Por Favor devient cherchable.
2. **Annotorious 3 et index de personnes** : la page de test, la migration
   d'Annotorious, les pages de PDF rendues et annotables, puis les tables de
   l'index, la saisie des pièces et la page d'une personne.
3. **Commentaires sur un passage** : ancrage par citation et réancrage.
4. **Mode transcription et moteurs** : la page dédiée, l'extra `[ocr]`,
   EasyOCR puis l'évaluation de Tesseract.

## 11. Laissé ouvert

- **Public ou privé** : ce qui passe dans le site se tranche dans SITE-1 ;
  d'ici là, tout est interne.
- **Effort de saisie** de l'index (créer une pièce en traçant sa zone, garder
  rôle et personne d'une pièce à la suivante) : à régler au lot 2, à l'usage.
- **Recherche IdRef assistée** : un lot à part, après une sonde de l'API.
- **Surlignage** des mots trouvés dans l'image : après le lot 1, si l'usage le
  demande (il faudrait garder les boîtes des mots).
