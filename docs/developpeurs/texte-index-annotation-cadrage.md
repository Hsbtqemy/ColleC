# Texte, index et annotation — note de cadrage (TRA-1)

> Ouverte le 2026-12-16 avec Hugo, à la clôture d'ORG-1.
> **Statut : lot 1 (Texte) livré le 2026-12-16** (§ 10) ; lots 2 à 5 à venir.
> Fixe le modèle avant tout code,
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
| Ordre des lots | Texte, puis index de personnes, puis Annotorious 3 et zones, puis commentaires sur un passage, puis mode transcription et moteurs (revu après l'exploration de Por Favor, § 10) |
| Pages en double | Un PDF et des images des mêmes pages s'apparient (par le numéro du nom des images, sinon dans l'ordre) ; texte, zones et index vont sur l'image (§ 3) |
| Rôle d'un fichier | `Fichier.role` : `page`, `document` ou `annexe` (§ 3) |
| Index importé | Depuis un index tabulaire et depuis un ours, avec aperçu, lot annulable, sans doublon à la relance (§ 6) |
| Moteurs | **EasyOCR** au départ (éprouvé dans BéDéditeur), **Tesseract** à évaluer |
| Autorités | **Lien manuel** (IdRef, BnF, VIAF, Wikidata) dès l'index ; la recherche assistée (API IdRef) plus tard, en lot à part |
| Extracteur de la couche texte | **pypdfium2**, déjà une dépendance (§ 4) ; pdfplumber écarté après essai (décidé à l'ouverture du lot 1) |
| Binaire Nakala d'un PDF | **Temporaire** au lot 1 : téléchargé, lu, effacé ; le cache de l'instance vient avec le rendu des pages (lot 3, § 3) |
| Panneau « Transcription du scan » | Il devient le **texte de la page** (`page_fichier`) ; la description Nakala d'un fichier se modifie sous son nom dans le panneau des fichiers |

**Corpus d'essai.** ColleC n'est pas encore en service : il mûrit d'abord
(précisé par Hugo le 2026-12-16). Por Favor (`10.34847/nkl.716dhx95`, PDF à
couche texte) est un **corpus d'exemple** qu'on explore avec ColleC pour
éprouver chaque lot, dans une base à part, pas un fonds qu'on met en
exploitation. La base de travail (`archives.db`) reste vide. Ce que sa
première exploration a appris est au § 12 ; les §§ 3, 6 et 10 en tiennent
compte (validé le même jour).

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

### Plusieurs représentations d'une même page

Un item peut porter **les mêmes pages deux fois** : Por Favor dépose chaque
numéro en un PDF complet et en une image par page (§ 12). Le texte se lit dans
le PDF, mais on regarde, annote et indexe les images (servies en IIIF, nettes).

- **Appariement** : quand tous les noms d'images finissent par un numéro
  (`…_num-2_06.jpg`), distincts, c'est lui qui compte, pas l'ordre des
  fichiers dans l'item (Por Favor range souvent la couverture en dernier,
  § 12). À nombre égal, la *k*-ième image dans l'ordre des numéros va à la
  page *k* du PDF ; avec moins d'images que de pages, l'image numérotée *k*
  va à la page *k* et les pages sans image gardent leur texte sur le PDF.
  Sans numéro, page *n* = image *n*, à nombre égal seulement. Refusé (et
  signalé) : deux images au même numéro, plus d'images que de pages, ou des
  numéros qui dépassent les pages du PDF quand il manque des images. Ce qui
  est à vérifier (rangement différent, numéros à trous, pages sans image, nom
  différent de celui du PDF) se signale sans bloquer. L'appariement se montre
  en aperçu avant d'écrire (principe 3). Règle révisée le 2026-12-16 après la
  simulation sur tout Por Favor (§ 12) : la première, qui exigeait les
  numéros 1 à n dans l'ordre des fichiers, n'appariait que 52 numéros sur 173.
- **Où va le texte** : sur la page de l'**image** (`page_fichier` de l'image,
  numéro 1), source `pdf`, avec la provenance (fichier PDF et page) dans
  `texte_moteur`. Les zones, les emplacements et les commentaires vont aussi
  sur l'image. Une page de PDF ne se rend pour être vue que si elle n'a pas
  d'image.
- **Coordonnées** : les boîtes de mots du PDF (en points) se ramènent aux
  pixels de l'image, page par page (largeur de l'image / largeur de la page ;
  les pages d'un même numéro ne font pas toutes la même taille).
- **Dimensions** des images rapatriées : absentes de la base ; elles se lisent
  dans le `info.json` IIIF de l'image, à l'appariement ou au premier affichage.

### Le rôle d'un fichier dans l'item

Un item mêle des pages et d'autres fichiers : chez Por Favor, le PDF du
numéro, un tableur et un JSON (§ 12). Aujourd'hui tous ont un `ordre` de page
et `type_page = page` : la liseuse les compterait parmi les pages. D'où
une colonne `Fichier.role` (couche ColleC), déduite au rapatriement et à
l'import, modifiable :

- `page` : une image affichée dans la liseuse (le défaut) ;
- `document` : une autre représentation des pages (le PDF complet), offerte au
  téléchargement et source de texte ;
- `annexe` : des données jointes (tableur, JSON, texte), offertes au
  téléchargement, sources possibles de l'index (§ 6).

`type_page` (couverture, planche…) reste la nature d'une page ; il ne
s'applique qu'au rôle `page`.

**Rendu** (lot 3). Une page de PDF se rend à la demande (pypdfium2) et se met
en cache comme un dérivé ; OpenSeadragon l'affiche comme une image, Annotorious
y trace des zones. Le binaire vient du fichier local, sinon de Nakala,
téléchargé dans un **cache de l'instance**, purgeable : un intrant régénérable,
jamais un fichier de l'utilisateur, jamais la vérité (principe 1). Au lot 1,
qui ne fait que lire la couche texte, le binaire téléchargé est **temporaire**
(effacé après lecture) : environ 22 Mo par numéro de Por Favor, près de 4 Go
pour le fonds, à ne pas garder sans usage. Jusqu'au lot 3, la liseuse affiche
un PDF avec PDF.js, lu directement sur Nakala.

## 4. Le texte

**Sources**, toutes combinables, dans l'ordre où elles arrivent :

1. **`pdf`** : la couche texte d'un PDF déjà océrisé, lue par **pypdfium2**
   (déjà une dépendance, pour les dérivés) ; c'est le cas de Por Favor, sans
   aucun moteur. Essai du 2026-12-16 sur le numéro 2 : pdfplumber en mode
   « ordre du flux » donne le même texte (accents compris), son mode par
   défaut mélange les colonnes, et il ajoute deux dépendances (pdfminer.six,
   cryptography) ; pypdfium2 lit les 36 pages en 0,24 s et rend une césure
   conditionnelle par U+FFFE, la ligne déjà recollée. Les boîtes des
   caractères (lot 5) se lisent aussi avec pypdfium2 (`get_charbox`).
2. **`nakala`** : la description d'un fichier **image** sur Nakala, qui sert
   souvent de transcription chez les déposants. Jamais pour un PDF de plusieurs
   pages (une description pour N pages).
3. **`fichier`** : un texte ou un ALTO déposé avec la donnée.

Le texte extrait se **normalise** : NFC, et les césures en fin de ligne
recollées (l'extracteur rend une césure conditionnelle par un caractère de
remplacement : « no por￾que », § 12).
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

### Importer un index

L'index le plus riche n'est pas toujours dans les métadonnées : chez Por
Favor, Nakala ne déclare qu'un créateur par numéro (le directeur), alors que
chaque numéro joint **un tableur des dessins page par page** et **son ours**
en JSON (§ 12). Saisir à la main ce qui existe déjà n'a pas de sens : l'index
s'importe.

Deux formes, généralisées au-delà de Por Favor :

1. **Un index tabulaire** : une ligne par emplacement. Un profil dit quelle
   colonne désigne l'image (nom de fichier, code, ou numéro d'ordre), laquelle
   la personne, et le rôle (une colonne, ou une valeur fixe : la colonne
   « Gráficos » de Por Favor veut dire « dessin »). Chaque ligne donne une
   pièce sur cette image, avec une participation. Des lignes consécutives de
   la même personne (Perich p. 6, 7, 8) restent des pièces distinctes : rien
   ne dit que c'est un seul dessin ; on les fusionne à la main.
2. **Un ours** : une liste « rôle : nom ». Chaque entrée donne une
   participation à une pièce **sans emplacement** de type « ours », au niveau
   de l'item (« Forges, conseil de direction, n° 2 »).

Le tableur ou l'ours vient d'un fichier `annexe` de l'item (téléchargé de
Nakala comme le reste), ou d'un tableur unique pour tout un fonds. Règles :

- **Aperçu avant d'écrire** (principe 3) : pièces créées, personnes
  rapprochées, personnes nouvelles, lignes non comprises (image introuvable,
  nom vide).
- **Rapprochement des noms** : un nom égal (après NFC, casse et accents
  ignorés) à une forme retenue ou à une variante désigne la personne ; sinon
  une personne nouvelle est proposée, avec ce nom comme forme retenue. Jamais
  de rapprochement approché sans validation (« M. Vázquez Montalban » et
  « Manuel Vázquez Montalbán » se relient à la main, par une variante).
- **Rôles** : les intitulés lus (« Colaboradores », « Consejo de
  dirección », « Diseño gráfico »…) se rangent dans le vocabulaire des rôles
  par une table de correspondance du profil ; un intitulé inconnu est montré
  dans l'aperçu, pas inventé.
- **Certitude** : celle que déclare le profil (par défaut `attribuee` : un
  index n'est pas une signature lue).
- **Un lot annulable** : l'import a un identifiant de lot ; l'annuler retire ce
  qu'il a créé (pièces, participations, personnes restées sans pièce), sur le
  modèle de `OperationFichier` (principe 4).
- **Relancer** n'ajoute pas de doublon : une pièce importée garde la trace de
  sa ligne d'origine (fichier, ligne) et n'est pas recréée.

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

Revu le 2026-12-16 après l'exploration de Por Favor : l'index n'a pas besoin
de zones pour être éprouvé (un emplacement sans zone désigne une image
entière) et Por Favor fournit de quoi le remplir ; il passe donc avant
Annotorious, qui formait avec lui le lot 2 du premier ordre.

1. **Texte** — *livré le 2026-12-16* : `page_fichier`, rôle des fichiers,
   binaire Nakala téléchargé en temporaire, couche texte des PDF (pypdfium2)
   et appariement PDF ↔ images, description Nakala d'une image comme source,
   `page_fts`, résultats de recherche avec extrait et lien vers la page.
   Lancé par `archives-tool texte extraire` (simulation par défaut) ou, pour
   un item, par la page « Texte des pages » (aperçu, puis écriture). La
   liseuse ne montre que les pages ; les autres fichiers s'ouvrent ou se
   téléchargent à part (un PDF s'ouvre hors séquence, `?autre=`). Le texte
   d'une page se saisit et se verrouille dans la visionneuse de catalogage.
   Reste à éprouver sur tout Por Favor (§ 12) : la simulation sur la base
   d'exploration demande de télécharger les PDF depuis Nakala production.
2. **Index de personnes** : les tables, l'import d'un index tabulaire et d'un
   ours, la page d'une personne, les échelles calculées ; saisie à la main sans
   zone.
3. **Annotorious 3 et zones** : la page de test, la migration, les zones sur
   les emplacements, les pages de PDF sans image rendues et annotables.
4. **Commentaires sur un passage** : ancrage par citation et réancrage.
5. **Mode transcription et moteurs** : la page dédiée, l'extra `[ocr]`,
   EasyOCR puis l'évaluation de Tesseract.

## 11. Laissé ouvert

- **Public ou privé** : ce qui passe dans le site se tranche dans SITE-1 ;
  d'ici là, tout est interne.
- **Effort de saisie** de l'index (créer une pièce en traçant sa zone, garder
  rôle et personne d'une pièce à la suivante) : à régler aux lots 2 et 3, à
  l'usage.
- **Recherche IdRef assistée** : un lot à part, après une sonde de l'API.
- **Surlignage** des mots trouvés dans l'image : après le lot 1, si l'usage le
  demande (il faudrait garder les boîtes des mots).

## 12. Constats sur Por Favor (exploration du 2026-12-16)

Rapatrié sans clé, en lecture seule, dans une base d'exploration à part
(`data/exploration.db`) ; rien n'a été écrit sur Nakala. Fonds PF, 178 items,
7459 fichiers.

- **Fichiers par numéro** : un PDF complet (173 items), une image JPG par page
  (6936 en tout, environ 40 par numéro, servies en IIIF), un tableur `.xls`
  (172 ; 5 `.ods`), un `.json` (173). Tous rangés comme des pages, `type_page
  = page`, avec un ordre (le tableur en premier sur le numéro 2).
- **Numéro 2 (1974)** : le PDF a 36 pages et l'item 36 images ; les noms
  concordent (`Por Favor_1974_ano-1_num-2.pdf`, `…_num-2_01.jpg` à `_36`). Pages
  de 675 à 684 points de large, pas toutes égales.
- **Couche texte du PDF** (même numéro, lue avec pypdfium2) : environ 2 000
  caractères par page en moyenne ; de 2 000 à 6 600 sur les pages d'articles,
  presque rien (0 à 400) sur les pages de dessins. Texte lisible sur les
  articles, bruité sur les titres en graphisme ; césures marquées par un
  caractère de remplacement.
- **Métadonnées Nakala** d'un item : titre, date, type, langue, description,
  deux sujets, licence, **un seul créateur** (le directeur, « Arce,
  Eduardo »). Pas de contributeur.
- **Le `.xls`** (numéro 2) : colonnes `Código`, `Página`, `Gráficos` ; une
  ligne par page de dessin : code de l'image (`…_num-2_06`), numéro de page,
  dessinateur (Perich, Cesc, Forges, Máximo, Reiser, Oski). 13 lignes.
- **Le `.json`** (numéro 2) : un Dublin Core en clés françaises (`Titre`,
  `Créateur`, `Contributeur`, `Format`…), dont l'**ours** sous
  `Contributeur` : « Consejo de dirección : Forges », « Redactor jefe : Juan
  Marsé », « Colaboradores : Cesc »… 27 entrées « rôle : nom » ; `Format`
  donne « 300 x 235 mm, 36 p. ».
- **Dimensions** des images : absentes de la base (`largeur_px` vide).
- À vérifier sur l'ensemble avant de s'y fier : que tous les tableurs ont les
  mêmes colonnes.

### Simulation du texte sur tout le fonds (2026-12-16)

`archives-tool texte extraire --fonds PF` en simulation, sur la base
d'exploration, avec une config sans clé : les 173 PDF téléchargés de Nakala
production en fichier temporaire (environ 4 Go, 11 minutes), aucune erreur,
rien d'écrit.

- **Texte** : 6954 pages de PDF, dont **6415 avec du texte** et 539 sans
  (couvertures et pages de dessin, de 1 à 7 par numéro). 5 items n'ont pas de
  PDF.
- **Rangement** : dans 162 numéros, les images portent les numéros 1 à n et le
  PDF a autant de pages ; mais dans **110** d'entre eux, l'ordre des fichiers
  sur Nakala n'est pas celui des numéros (dans 102, la couverture `_001` est le
  dernier fichier). La liseuse les montre donc dans le désordre : chantier
  ORD-1.
- **Images manquantes** : 9 numéros ont 1 à 4 images de moins que de pages de
  PDF, et les numéros des noms disent lesquelles (p. ex. 13 et 14 sur 36).
- **Numéros décalés** : 2 numéros ont autant d'images que de pages, mais des
  numéros qui sautent (n° 82 : 1 à 36 sans 25 ni 26, pour 34 pages) ou ne
  commencent pas à 1 (n° 210 : 3 à 50, pour 48 pages).
- **Appariement** : la première règle (numéros 1 à n dans l'ordre des
  fichiers, à nombre égal) n'appariait que 52 numéros. Révisée (§ 3 :
  le numéro du nom compte, pas le rang), elle les apparie **tous les 173**,
  avec à vérifier : 110 rangements différents, 9 pages sans image (texte
  gardé sur le PDF), 2 numérotations à trous.
- **Vérifié par l'image** (24 numéros : les 11 à images manquantes ou à
  numéros décalés, 10 tirés parmi les 110 mélangés, 3 rangés) : chaque
  vignette IIIF comparée à toutes les pages du PDF rendues en petit. Sur 922
  images appariées, 921 ressemblent le plus à la page que la règle leur donne
  (score de 0,82 à 0,99) ; la dernière est une égalité entre deux pages de
  mise en page voisine (0,939 contre 0,940). Les pages laissées sans image ne
  ressemblent à aucune (0,3 à 0,7, deux pages presque vides à part) : il en
  manque bien une. Les n° 82 et 210 sont justes dans l'ordre des numéros (le
  PDF du n° 82 n'a pas non plus les pages 25 et 26 ; celui du n° 210 commence à
  l'image `_003`).
- **Les PDF sont des scans** : chaque page est une seule image, avec une
  couche de texte invisible (un OCR fait au dépôt). Une OCR à nous partirait
  donc de la même image.
- **Qualité du texte** (940 pages des mêmes numéros) : 136 pages presque vides
  (moins de 20 caractères : couvertures, dessins), 174 courtes, 630 pleines.
  Sur les pages d'**articles**, texte bon : 96 % de lettres, environ un tiers
  de mots courants de l'espagnol, 6 césures restées en tout, aucun caractère
  de remplacement. Deux défauts : des **mots espacés** dans une partie des
  articles (« La palab ra », « m atadores »), que la recherche ne trouvera
  pas ; et le **lettrage à la main** (bulles, titres dessinés, environ une
  page pleine sur seize) rendu en bruit, inutilisable. C'est là qu'une autre
  reconnaissance, ou la saisie, servira (lots 3 et 5).
