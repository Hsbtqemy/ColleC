# Texte, index et annotation — note de cadrage (TRA-1)

> Ouverte le 2026-12-16 avec Hugo, à la clôture d'ORG-1.
> **Statut : lot 1 (Texte) livré le 2026-12-16, lots 2 (Index de personnes)
> à 5 ter (Évaluation de Tesseract) le 2026-12-17** (§ 10, § 12) : **TRA-1
> livré le 2026-12-17**.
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
| Annotorious | **Passage à la version 3**, ouvert par une page de test sous la CSP de ColleC ; si elle échoue, on garde la 2.7. *Essayée le 2026-12-17 : la 3.10 échoue (pixi.js exige `unsafe-eval`) ; on garde la 2.7.19* (§ 9) |
| Ordre des lots | Texte, puis index de personnes (avec ses lots 2 bis et 2 ter), puis zones (lot 3) et pages de PDF (lot 3 bis), puis dispositions (lot 4) et commentaires sur un passage (lot 4 bis), puis mode transcription (lot 5), moteurs (lot 5 bis) et évaluation de Tesseract (lot 5 ter) (revu après l'exploration de Por Favor, § 10) |
| Pages en double | Un PDF et des images des mêmes pages s'apparient (par le numéro du nom des images, sinon dans l'ordre) ; texte, zones et index vont sur l'image (§ 3) |
| Rôle d'un fichier | `Fichier.role` : `page`, `document` ou `annexe` (§ 3) |
| Index importé | Depuis un index tabulaire et depuis un ours, avec aperçu, lot annulable, sans doublon à la relance (§ 6) |
| Moteurs | **EasyOCR** au départ (éprouvé dans BéDéditeur), **Tesseract** à évaluer. *Revu le 2026-12-17 : **RapidOCR** (modèle multilingue PP-OCRv6 small, inclus dans le paquet) retenu après une sonde face à EasyOCR sur Por Favor (§ 12) ; Tesseract mesuré au lot 5 ter : entre les deux sur l'imprimé, le plus faible sur les lettrages ; RapidOCR reste seul (§ 12)* |
| Autorités | **Lien manuel** (IdRef, BnF, VIAF, Wikidata) dès l'index ; la recherche assistée (API IdRef) plus tard, en lot à part |
| Extracteur de la couche texte | **pypdfium2**, déjà une dépendance (§ 4) ; pdfplumber écarté après essai (décidé à l'ouverture du lot 1) |
| Binaire Nakala d'un PDF | **Temporaire** au lot 1 : téléchargé, lu, effacé ; **gardé dans le cache de l'instance** depuis le lot 3 bis (`binaires/`), pour l'extraction comme pour le rendu des pages : un PDF ne se télécharge qu'une fois |
| Panneau « Transcription du scan » | Il devient le **texte de la page** (`page_fichier`) ; la description Nakala d'un fichier se modifie sous son nom dans le panneau des fichiers |
| Tableurs `.xls` et `.ods` | **xlrd** (licence BSD, sans dépendance) lit le `.xls` ; l'`.ods` se lit avec la bibliothèque standard (zip + XML). Les deux servent aussi à l'import d'items (décidé à l'ouverture du lot 2, 2026-12-17) |
| Tableau de personnes | **Troisième forme d'import** de l'index, à côté de l'index tabulaire et de l'ours : formes publiées, pseudonyme marqué, nom civil, dates, forme retenue, liens (§ 6) |
| Profil d'import de l'index | Un **YAML** pour la CLI, un **formulaire** (colonnes proposées d'après leur nom) sur la page d'un item |
| Doublons | **Fusion** annulable et **suggestions** (doublons probables) dans l'aperçu d'un import et sur la page d'une personne ; jamais de rapprochement approché sans validation (§ 6) |
| Export W3C `identifying` | Reporté au **lot 3**, avec les zones : sans zone, il n'y a rien à identifier. Le lot 2 sort l'index en tableur |
| Pièce composée | Une **pièce parente** (`piece.partie_de_id`, dans le même item) : le dessin, pièce à part avec son type, son titre et ses images, fait partie de l'article ; chaque participation reste sur sa pièce (décidé le 2026-12-17 au lot 2 bis, après un essai sur quatre pages de Por Favor, §§ 11 et 12) |
| Supprimer une personne | **Avec ses participations**, après une confirmation qui dit ce qui part ; la suppression forme un lot annulable ; elle est refusée tant que la personne est liée à un pseudonyme ou à un membre (lot 2 bis) |
| Mur d'une personne | **Une carte par pièce** (sa première image), par date de l'item puis par cote ; les pièces sans image (l'ours) en liste, sans vignette (lot 2 bis) |
| Lot 3 coupé en deux | **Lot 3** : zones sur les emplacements et export `identifying`, sur les images ; **lot 3 bis** : pages de PDF rendues à 300 dpi, `AnnotationRegion.page`, cache du binaire purgeable (2026-12-17) |
| Tracer la zone d'un emplacement | **Les deux** : depuis l'index de l'item (« Tracer la zone » sur un emplacement) et dans la visionneuse (une annotation rattachée à une pièce de l'image par le widget « Pièce de l'index ») ; une zone revient à un emplacement au plus (lot 3) |
| Affichage d'une page de PDF | **Page rendue en image** par le serveur, montrée dans OpenSeadragon (zoom, zones, pièces de l'index), avec une navigation entre pages, dans la visionneuse comme dans la liseuse, pour un PDF qui tient lieu des pages de l'item ; PDF.js reste pour le document entier (« Document entier », `vue=pdf`) (lot 3 bis, 2026-12-17) |
| Résolution du rendu | **Deux niveaux** : la page se rend une fois, à 300 dpi sans dépasser la résolution du scan embarqué (plancher 150), en JPEG qualité 85 ; la moitié s'affiche d'abord, la pleine résolution au zoom. Les zones restent en pixels de référence à 300 dpi (lot 3 bis, après la sonde du § 12) |
| Cache de l'instance | **À côté de la base** (`<base>.cache/`), déplaçable par la clé `cache` de la configuration ; `archives-tool cache etat` et `cache vider` (simulation par défaut) (lot 3 bis) |
| Index sur une page de PDF | **Page par page** : les images proposées à l'index comprennent un PDF qui tient lieu des pages, avec sa page (« num.pdf — p. 3 ») ; une pièce s'y place et sa zone s'y trace (lot 3 bis) |
| Corps `identifying` | **Calculés à la lecture** depuis les participations de la pièce : la zone ne garde que sa géométrie (et son corps propre, pour une annotation de la visionneuse) ; une correction de l'index s'y reporte sans réécrire la zone (lot 3) |
| Tolérances du rapprochement | **Partout, marquées** : les suggestions du texte et les imports rapprochent aussi un nom sans espaces ni ponctuation (« O S K I »), puis sans l'ordre des mots (« Jaime Perich »), quand une seule personne répond ; l'aperçu marque chaque rapprochement toléré et l'écriture ajoute la forme lue en variante (graphie) (lot 2 ter, 2026-12-17, § 11) |
| Pièces d'une ligne de crédit | **Article et parties** : un crédit principal (texte, scénario, entretien) donne une pièce « Article » ; les autres crédits de la ligne (dessin, photo) en sont des parties ; une ligne sans crédit principal donne des pièces à part (lot 2 ter) |
| Suggestions depuis le texte | Une **page par fonds ou par collection**, la même pour un item, et la CLI (`index suggerer`) ; un nom inconnu se crée ou se **rattache** à une personne, dont il devient une variante (signature) (lot 2 ter) |
| Lot 4 coupé en deux | **Lot 4, « Dispositions »** : les trois dispositions d'un écran de lecture ; **lot 4 bis, « Commentaires sur un passage »** : sélection, réancrage, « à revoir » (2026-12-17, après un prototype sur une page de Por Favor) |
| Dispositions d'un écran de lecture | **Trois, gardées toutes**, selon l'usage : « Image » (consulter : l'image d'abord, le texte en panneau flottant), « Image et texte » (vérifier, corriger : côte à côte), « Texte » (lire : le texte en grand, sur toute la largeur de la page ; la notice et les fichiers repliés, l'image cachée, chacun rouvert par un bouton, à droite pour l'image, choix retenus par écran — revu le 2026-12-17 après essai : la bande étroite à gauche et les panneaux latéraux laissaient le texte à l'étroit). Un seul rendu, trois mises en page ; un sélecteur par écran, choix retenu dans un cookie que le serveur relit (lot 4) |
| Disposition par défaut | **« Image » pour la liseuse, « Image et texte » pour la visionneuse de catalogage** (lot 4) |
| Réancrage d'un passage | **Citation exacte, espaces et sauts de ligne tolérés** : une ligne recollée ne perd pas le passage ; plusieurs occurrences : le contexte, puis la plus proche de l'ancienne position ; sinon « à revoir », rien n'est réécrit, et le retour du texte (Ctrl+Z) le rend normal (lot 4 bis, § 7) |
| Commentaire « à revoir » | **Réancrer, détacher ou supprimer** : réancré en sélectionnant le passage dans le texte actuel, détaché (il reste sur la page sans passage), ou supprimé ; l'ancienne citation reste visible (lot 4 bis) |
| Contenu d'un commentaire | **Note libre** (W3C `commenting`), avec la marque **« à vérifier »** (un doute de lecture) et un **lien** (W3C `linking` : IdRef, Wikidata, un autre item) ; une signature ou un crédit relève de l'index, pas d'un commentaire. Les personnes citées attendent une décision à part (§ 11) (lot 4 bis) |
| « À revoir » : constaté, pas stocké | **Pas de colonne `a_revoir`** (§ 7 l'envisageait) : un commentaire est « à revoir » quand sa citation n'est plus à sa place dans le texte actuel. Le réancrage ne réécrit que les passages retrouvés ; le retour du texte rend ainsi le commentaire normal sans rien réécrire, ce qu'une marque stockée empêchait (l'écart qu'a connu BéDéditeur, `releves.py`) (lot 4 bis, à l'écriture du code) |
| « À vérifier » | **Motivation W3C `questioning`**, pas une étiquette : la fiche de l'item agrège les étiquettes (`tagging`) de ses annotations, un doute de lecture n'y a pas sa place (lot 4 bis) |
| Saisie du texte au catalogage | **Le texte lu d'abord, « Modifier le texte » ouvre la saisie** (comme dans le prototype) : on sélectionne un passage dans le texte lu, pas dans la zone de saisie ; ouverte, la saisie le reste d'une page à l'autre (lot 4 bis) |
| Lot 5 coupé en trois | **Lot 5, « Mode transcription »** : la page dédiée, les zones de transcription, leur ordre, la loupe, l'enregistrement automatique, les conflits, le pré-remplissage depuis la couche texte d'un PDF ; **lot 5 bis, « Moteurs »** : l'extra `[ocr]`, EasyOCR, 503 sans l'extra, un seul calcul à la fois, déchargement des modèles ; **lot 5 ter, « Évaluation de Tesseract »** : face à EasyOCR, la couche texte de Por Favor pour référence (taux d'erreur par caractère) (2026-12-17) |
| Reconnaître (lot 5 bis) | Dans la **page de transcription** : « Reconnaître » (la zone en cours) et « Reconnaître les zones vides » (la page), **synchrones** avec un indicateur ; ni tâche de fond ni commande. Jamais une zone retouchée à la main (2026-12-17) |
| Langue de la reconnaissance | D'abord **choisie à chaque passe** ; puis **sans menu**, une fois mesuré que le modèle multilingue de RapidOCR lit à lui seul une cinquantaine de langues à écriture latine. Le choix d'une écriture (cyrillique, grec, arabe…) viendra avec un fonds qui en a besoin (2026-12-17) |
| Moteur et modèle | **RapidOCR** (Apache-2.0) sur onnxruntime (MIT), modèle **small inclus** (aucun téléchargement, hors ligne), plutôt que le *tiny* (quatre fois plus rapide, un peu moins juste, téléchargé) ou EasyOCR ; décidé sur mesure (§ 12) (2026-12-17) |
| Zones de transcription et texte de la page | **Recomposé, automatiquement** : dès qu'une page a des zones de transcription, son texte est fait de leurs textes, dans l'ordre, séparés par une ligne vide (source `zones`) ; la saisie d'un bloc se ferme, on corrige zone par zone, et les commentaires se réancrent à chaque recomposition. Sur une page déjà écrite, la première zone demande confirmation avant de remplacer le texte ; sur une page dont le texte vient d'un PDF, chaque zone se pré-remplit du texte de la couche qu'elle couvre. La dernière zone supprimée, le texte reste, saisi à la main (§ 8) (lot 5, confirmé avant le code) |
| Ordre des zones | **Calculé puis corrigeable** : une nouvelle zone prend sa place d'après sa position (de haut en bas, puis de gauche à droite), l'ordre se corrige à la main (monter, descendre) ; colonne `annotation_region.ordre` (lot 5) |
| Où se tracent les zones de transcription | **Dans la page de transcription** : la page entière à gauche (OpenSeadragon, Annotorious 2.7, zones numérotées), la zone en cours agrandie et sa saisie à droite ; on y entre par « Transcrire » dans la visionneuse de catalogage. Les zones de transcription restent hors de la visionneuse et de l'API des annotations (lot 5) |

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
zones existantes. *Livré au lot 3 bis (migration `tra1_page_annotation`) :
l'API des annotations lit et écrit une page (`?page=N`, ou le fragment
`#page=N` de la source W3C), et la cible W3C d'une zone sur un PDF dit sa
page par ce fragment. Le rendu d'une page peut être plus petit que la
référence (un scan à 200 dpi se rend à 200) : la visionneuse ramène la zone
à la référence, comme pour l'aperçu d'une image.*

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
4. **`ocr:<moteur>`** : un moteur de l'extra `[ocr]` ; au lot 5 bis,
   `ocr:rapidocr`, dans le `generator` du texte d'une zone de transcription
   (§ 8).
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

**`personne`** : `forme_retenue` et sa `cle` de rapprochement ; `genre`
(`personne` ou `collectif`) ; `naissance`, `mort` (texte libre : « 1927 »,
« vers 1930 ») ; `notes` ; liens manuels `uri_idref`, `uri_bnf`, `uri_viaf`,
`uri_wikidata`, et d'autres `liens` (une liste d'URL).

**`variante_personne`** : `personne_id`, `forme`, `cle`, `genre` (`graphie`,
`signature`, `monogramme`, `pseudonyme`, `nom_civil`) ; unique par personne et
clé.

**`lien_personne`** : `personne_id`, `liee_id`, `type` (`pseudonyme_de`).
Un pseudonyme collectif est une personne de genre `collectif` liée à
chacun de ses membres.

**`piece`** : ce qu'on repère dans un item. `item_id`, `type` (vocabulaire
contrôlé : dessin, article, photo, publicité…), `titre` facultatif, `notes` ;
`origine` (`fichier#ligne`) pour une pièce importée ; `partie_de_id`
facultatif, la pièce dont elle fait partie (lot 2 bis).

**`emplacement`** : `piece_id`, `ordre` (ordre de lecture), `fichier_id` et
`page`, zone facultative (`annotation_id` vers `AnnotationRegion`, mêmes
pixels de référence), `page_imprimee` facultative (une étiquette). De 0 à n
par pièce : 0 pour « X a collaboré au n° 12 ».

**`participation`** : `piece_id`, `personne_id`, `variante_id` facultative (la
forme lue sur la pièce), `role` (vocabulaire contrôlé : dessin, texte,
photographie, traduction…), `certitude` (`signee`, `attribuee`, `douteuse`).

**`lot_index`** : un import, une fusion ou une suppression (`forme` :
`tableau`, `ours`, `personnes`, `texte`, `fusion`, `suppression`), sa source, son
bilan, qui et quand ; `annule_le`. Les pièces, participations, personnes et
variantes créées portent son `lot_id`. Une fusion ou une suppression y garde
l'état d'avant (`donnees`) pour se défaire.

Les deux vocabulaires (`role_participation`, `type_piece`) sont globaux ; une
valeur s'y crée au premier usage (saisie, ou table de rôles d'un import).

Règles :

- **Les échelles se calculent** en remontant l'item, ses collections et leurs
  ancêtres, le fonds (même calcul que l'appartenance, `structure-projet.md`
  § 3). Rien ne se saisit deux fois.
- La **page d'une personne** montre chaque pièce **une fois** : un mur, une
  carte par pièce avec sa première image (sa première zone au lot 3), par date
  de l'item puis par cote ; les pièces sans image (l'ours) en liste, sans
  vignette, plutôt que la couverture du numéro (lot 2 bis).
- **Pièces composées** : une pièce peut faire partie d'une autre du même item
  (`partie_de_id`) : les dessins d'une rubrique, les photos d'un entretien.
  Chaque contribution est une pièce, avec son type, son titre, ses images et
  ses participations. Pas de boucle ; une pièce qui a des parties reste quand
  on retire sa dernière participation, et si elle disparaît ses parties restent
  sans parent.
- **Créateurs Nakala** : proposés à la volée depuis les métadonnées de l'item
  (une participation au niveau de l'item, à rapprocher d'une personne). Rien
  n'est écrit tant qu'on ne valide pas.
- **Export** : l'index entier sort en tableur (CSV ou Excel, principe 2),
  pour la base, un fonds ou une collection, avec la zone de chaque
  emplacement ; une participation sur une zone sort en annotation W3C
  `identifying` (`.json`, une AnnotationCollection : la zone pour cible, la
  personne et le rôle pour corps ; lot 3).
- Les zones `identifying` existantes ne sont pas converties : ColleC n'a pas
  encore servi sur des données réelles, elles restent des annotations.

### Importer un index

L'index le plus riche n'est pas toujours dans les métadonnées : chez Por
Favor, Nakala ne déclare qu'un créateur par numéro (le directeur), alors que
chaque numéro joint **un tableur des dessins page par page** et **son ours**
en JSON (§ 12). Saisir à la main ce qui existe déjà n'a pas de sens : l'index
s'importe.

Trois formes, généralisées au-delà de Por Favor :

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
3. **Un tableau de personnes** (ajouté le 2026-12-17, d'après la table jointe
   à Por Favor) : une ligne par personne, sans pièce. La forme publiée (« Cesc* »
   ; « Martín Morales / Martinmorales* » pour deux formes), le nom et le
   prénom (qui donnent le nom civil, `Nom, Prénom`), les dates, une forme
   retenue (une forme normalisée, sinon la première forme lue), des liens. Une
   marque du profil (`*`) désigne un pseudonyme. Une personne déjà dans
   l'index reçoit seulement les variantes qui lui manquent.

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
- **Lancement** : `archives-tool index importer` avec un profil YAML (un item,
  un fonds, une collection, ou un tableur donné), en simulation par défaut ;
  ou la page « Index » d'un item, qui importe une de ses annexes avec un
  profil saisi dans un formulaire. Référence des profils :
  `docs/reference/profils.md`.

### Doublons : suggestions et fusion

Le rapprochement reste exact. Ce qui ressemble est seulement **suggéré** :
même clé, même forme sans espaces ni ponctuation (« Martín Morales » et
« Martinmorales »), un seul mot à une lettre près (« Osky », « Oski » ;
quatre lettres au moins), ou le même nom de famille avec une initiale
compatible (« J. Ilario » et « Ilario, José »). Les suggestions paraissent
dans l'aperçu d'un import (pour une personne nouvelle) et sur la page d'une
personne.

La **fusion** fait d'une personne une variante d'une autre : ses variantes,
participations et liens passent à celle qu'on garde, qui reçoit aussi ce
qu'elle n'avait pas (dates, liens d'autorité, notes). C'est un lot : l'annuler
recrée la personne absorbée (sous un nouvel identifiant) et lui rend ce qui
existe encore.

## 7. Les commentaires

Un seul modèle, `AnnotationRegion`, deux ancrages sur une même page :

- **zone** : `selecteur_type` `fragment` ou `svg` (existe) ;
- **passage** : `selecteur_type` `texte`, sélecteur W3C `TextQuoteSelector`
  (`exact`, `prefix`, `suffix`) avec `TextPositionSelector` (`start`, `end`)
  en secours, sur le texte de la page.

Quand le texte change, le passage se **réancre** : on cherche la citation
avec son contexte ; trouvée, la position suit ; sinon rien n'est réécrit et
l'annotation passe **à revoir**. C'est la règle de BéDéditeur (`releves.py`,
`reancrer_releves`). « À revoir » se constate (la citation n'est plus à sa
place), il ne se stocke pas : la colonne `a_revoir` d'abord envisagée n'a pas
été créée (§ 1, lot 4 bis). Un commentaire **détaché** vise la page entière
(`selecteur_type` `page`) et garde son ancien sélecteur. Le sélecteur d'un
passage est stocké à plat, en JSON (`exact`, `prefix`, `suffix`, `start`,
`end`), et sérialisé en W3C à la lecture, sur le texte de la page
(`/api/fichiers/<id>/pages/<n>/texte`).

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
  dans l'ordre ; sinon il se saisit d'un bloc. *Confirmé le 2026-12-17,
  avant le code du lot 5* (§ 1).
- Les zones se tracent à la main ; un détecteur reste optionnel et ne fait pas
  partie de TRA-1.

**Livré au lot 5 (2026-12-17).** `services/transcription.py`,
`routes/transcription.py`, `transcription.js` :

- **Zone** : un rectangle `xywh=pixel:` en pixels de référence de la page
  (§ 3), son texte en corps `TextualBody` de `purpose` `supplementing` ; un
  texte écrit par une machine garde son origine dans le `generator` du corps
  (`pdf`), qu'une retouche efface. Rang dans `annotation_region.ordre`
  (migration `tra1_ordre_zone`).
- **Recomposition** : à chaque écriture d'une zone, le texte de la page est
  réécrit (leurs textes non vides, séparés par une ligne vide), source
  `zones`, `texte_touche` vrai dès qu'une zone est saisie à la main ;
  `texte_moteur` garde la provenance d'un texte venu d'un PDF. Source `zones`
  : les passes rendent « composée de zones, gardée » (`Ecriture.ZONES`), la
  saisie d'un bloc lève `TexteEnZones` (409). La dernière zone supprimée, la
  source passe à `manuel`, retouchée.
- **Pré-remplissage** : la page d'un PDF, ou une image dont `texte_moteur`
  nomme sa page de PDF (`… · num.pdf p. 3`), donne à une zone neuve le texte
  de la couche sous son cadre (pypdfium2 `get_text_bounded`, le cadre ramené
  en points par la largeur de l'image ; la taille d'une image rapatriée,
  absente de la base, vient de la page de transcription et se garde sur
  `page_fichier`). Le texte est celui des caractères dans le cadre : une
  zone qui coupe une colonne coupe ses lignes.
- **Tracé** : Annotorious 2.7 sans éditeur. Sans corps, il abandonne une
  forme au lieu de l'enregistrer : la zone se crée dès `createSelection`,
  comme sur la page « Tracer la zone ». Tracé permis, il ne choisit pas une
  forme au clic et ses poignées échouent (`dragTo` sur une forme nulle) :
  un appui relâché sur une forme la choisit (écouté à la capture), et
  « Retracer » fait du prochain rectangle le nouveau cadre de la zone.
- **Loupe** : une seconde visionneuse OpenSeadragon sur la même source,
  cadrée sur la zone (au plus ×3), plutôt qu'un crop servi par le serveur :
  nette pour une image locale, Nakala (IIIF) ou une page de PDF rendue, sans
  route de plus.
- Les zones de transcription restent hors de la visionneuse et de l'API des
  annotations (lecture, modification et suppression refusées).

**Moteurs (extra `[ocr]`).** EasyOCR (Apache-2.0) au départ ; Tesseract
(Apache-2.0, via pytesseract, Apache-2.0) à évaluer sur les imprimés denses.
docTR et PaddleOCR (Apache-2.0) notés, non retenus. Écartés pour leur licence :
ultralytics (AGPL-3.0), Surya (GPL-3.0). Licences à revérifier à
l'intégration, version par version. *Mesuré avant le lot 5 bis : RapidOCR,
qui sert les modèles de PaddleOCR par onnxruntime, l'emporte sur EasyOCR sur
tous les critères (§ 12) ; c'est lui qui est livré.*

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

**Livré au lot 5 bis (2026-12-17).** `services/moteur_ocr.py`,
`services/reconnaissance.py`, deux routes de `routes/transcription.py`, deux
boutons de la page de transcription :

- **Extra `ocr`** : `rapidocr` (Apache-2.0) et `onnxruntime` (MIT), environ
  270 Mo installés (opencv-python-headless, Apache-2.0, qui embarque FFmpeg
  sous LGPL en bibliothèque dynamique, sans effet sur la licence du projet ;
  onnxruntime ; numpy). Le modèle PP-OCRv6 *small* multilingue (Apache-2.0,
  30 Mo) est dans le paquet : rien ne se télécharge, la reconnaissance marche
  hors ligne et derrière un hébergement sans accès sortant.
- **Moteur** derrière une interface (`Moteur` : un nom, `lire(image)`), chargé
  à la première passe sous `VERROU_INFERENCE`, déchargé après dix minutes sans
  passe (`TTL_MOTEUR`), puis `gc.collect()` et `malloc_trim(0)` sous glibc.
  Réglages tirés de la sonde : sans classifieur d'orientation, détection
  plafonnée à 1536 pixels de côté. Le texte garde une ligne par ligne de
  l'image, césures comprises, comme la couche d'un PDF.
- **« Reconnaître »** lit la zone en cours : vide, ou d'un texte machine
  (couche PDF, passe précédente) ; une zone retouchée est refusée (409
  `retouchee`, et le client le dit sans requête) : la vider pour la relancer.
  **« Reconnaître les zones vides »** ne lit que les zones sans texte. Le
  texte lu porte `generator` `ocr:rapidocr` (marqué « reconnu » dans la liste)
  jusqu'à une retouche ; la page se recompose.
- **Image** : celle du binaire de la page (fichier local, sinon copie de
  Nakala gardée dans le cache) ; une page de PDF se rend à 300 dpi, cadre par
  cadre (`crop` de pypdfium2) ; une image se découpe à l'échelle de son espace
  de référence.
- **Concurrence** : la lecture se fait hors transaction ; une zone écrite
  pendant ce temps l'emporte (409 de version pour une zone, zone laissée pour
  la page). Une page verrouillée est écartée des deux passes (409
  `verrouillee`, boutons inactifs). Synchrone : la saisie reste en lecture
  seule le temps de la lecture (moins d'une seconde à quelques secondes par
  zone sur un poste ordinaire).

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
- **Résultat (2026-12-17)** : la page de test (OpenSeadragon 4.1 du vendor,
  `@annotorious/openseadragon` 3.10.0, la `POLITIQUE_CSP` de ColleC, dans
  Chromium) ne démarre pas : pixi.js, compilé dans le bundle, vérifie au
  démarrage que `unsafe-eval` est permis et lève « Current environment does
  not allow unsafe-eval, please use @pixi/unsafe-eval module » ; la CSP
  bloque l'évaluation. La version OpenSeadragon de la 3 n'a pas d'autre
  rendu que pixi, et le correctif `@pixi/unsafe-eval` n'a pas de prise sur un
  pixi compilé dans le bundle. Restaient un build maison d'Annotorious ou
  `unsafe-eval` dans la CSP : écartés. **On garde la 2.7.19** (la dernière de
  sa branche) ; rien à convertir. À revoir si une version de la 3 rend sans
  évaluation de code.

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
   Éprouvé sur tout Por Favor le 2026-12-16 (§ 12).
2. **Index de personnes** — *livré le 2026-12-17* : les tables (§ 6), la
   saisie à la main sans zone et les créateurs Nakala proposés (page « Index »
   d'un item), l'import d'un index tabulaire, d'un ours et d'un tableau de
   personnes (`archives-tool index importer`, ou une annexe depuis la page
   d'un item), en lot annulable ; la page d'une personne (fiche, variantes,
   liens, pièces une fois chacune, suggestions, fusion), l'index de la base,
   d'un fonds ou d'une collection et son export en tableur. Lecture des
   `.xls` et `.ods`. Éprouvé sur Por Favor (§ 12).
2 bis. **Parcourir et compléter l'index** — *livré le 2026-12-17* (ajouté le
   même jour, après l'application à Por Favor, § 12) : l'index d'un périmètre,
   son export et la page d'une personne se filtrent par rôle et par type de
   pièce ; la page d'une personne montre un mur, une carte par pièce (sa
   première image, qui ouvre la liseuse), ses co-participants (« avec … ») et
   la pièce dont elle fait partie, puis la liste des pièces sans image ; la
   liseuse nomme les pièces de l'image affichée et, ouverte depuis une
   personne, mène à sa pièce précédente ou suivante (les pièces d'une même
   image forment une étape) ; une personne se supprime avec ses
   participations, en lot annulable ; sur la page « Index » d'un item, une
   pièce existante reçoit une personne ou un rôle de plus et une image de
   plus, et son type, son titre et sa pièce parente se corrigent ; une pièce
   fait partie d'une autre (`piece.partie_de_id`, migration `tra1_partie_de`)
   et l'index de l'item les montre en arbre. Sans zone : un emplacement
   désigne encore une image entière.
2 ter. **Suggestions depuis le texte** — *livré le 2026-12-17* (ajouté le
   même jour, après la sonde du § 12) : les lignes de crédit de la couche
   texte (« Textos: … », « Dibujos: … », « Fotos: … ») proposent des
   participations sur l'image de leur page. Les motifs (intitulé lu → rôle,
   en espagnol, catalan, français et anglais par défaut) vont dans un profil
   `forme: texte`, propre à chaque revue au besoin. La page « Suggestions
   depuis le texte » (`/index/texte`, pour un fonds, une collection ou un
   item ; liens depuis l'index filtré et depuis l'index d'un item) et
   `archives-tool index suggerer` montrent ce qui serait écrit, ce qui est
   déjà dans l'index, les rapprochements tolérés et les noms inconnus ; sur
   la page, un nom inconnu se crée ou se rattache à une personne (il en
   devient une variante, signature), jamais d'office ; la CLI n'écrit que les
   noms connus. Une ligne à crédit principal donne un article et ses parties
   (§ 1). L'écriture forme un lot `texte` annulable, certitude « attribuée »,
   chaque pièce gardant sa ligne d'origine (fichier, page, texte) : relancer
   ne crée pas de doublon. Une signature « por X » n'est proposée que si le
   nom est déjà connu. Les tolérances du rapprochement valent aussi pour les
   imports. Sans zone, comme le lot 2 bis. Éprouvé sur Por Favor (§ 12).
3. **Zones** — *livré le 2026-12-17* : la page de test d'Annotorious 3 (échec
   sous la CSP, on garde la 2.7, § 9) ; la zone d'un emplacement, tracée
   depuis l'index de l'item (rectangle ou polygone, page « Tracer la zone »)
   ou rattachée dans la visionneuse (widget « Pièce de l'index » : un corps
   `linking` vers l'emplacement, écrit sur `Emplacement.annotation_id`) ;
   ses corps `identifying` calculés à la lecture ; les zones de l'index
   distinguées dans la visionneuse et la liseuse ; zones stockées en pixels
   de référence (la visionneuse ramène l'aperçu affiché à
   `Fichier.largeur_px`, § 3) ; l'export d'une participation sur une zone
   en annotation W3C `identifying` (`index exporter -o x.json`, lien
   « zones en W3C ») et la colonne « zone » du tableur. Sans migration.
3 bis. **Pages de PDF et cache** — *livré le 2026-12-17* (coupé du lot 3 le
   même jour) : un PDF qui tient lieu des pages de l'item (aucune image de
   page) s'affiche page par page dans la visionneuse et la liseuse, chaque
   page rendue en image par pypdfium2 et montrée dans OpenSeadragon, avec la
   barre « ‹ page / N › » et « Document entier » (PDF.js) ; deux niveaux
   (moitié, puis pleine au zoom), à 300 dpi plafonné au scan embarqué ;
   `AnnotationRegion.page` (migration `tra1_page_annotation`) : annotations,
   zones de l'index et widget « Pièce de l'index » par page ; l'index d'un
   item place une pièce sur une page du PDF (vérifiée contre le nombre de
   pages) ; le cache de l'instance à côté de la base (binaires de Nakala,
   pages rendues), qui sert aussi l'extraction du texte et l'import d'une
   annexe, mesuré et vidé par `archives-tool cache etat|vider`. Aucune
   dépendance nouvelle (pypdfium2 et Pillow l'étaient déjà).
4. **Dispositions** — *livré le 2026-12-17* (coupé du lot des commentaires
   le même jour, après un prototype sur la page 13 du n° 116 de Por Favor) :
   la liseuse et la visionneuse de catalogage s'affichent en « Image »,
   « Image et texte » ou « Texte », au choix d'un sélecteur (bandeau de la
   liseuse, barre de la visionneuse) ; défaut « Image » pour la liseuse,
   « Image et texte » pour le catalogage. Un seul rendu : la zone de la
   visionneuse porte `data-disposition`, la feuille de style fait le reste
   (grille, le texte en colonne toujours ouverte, une page sans texte dit
   « Pas de texte »). Le choix vaut par écran, retenu dans un cookie
   (`collec_disposition_<écran>`) que le serveur relit : la bonne mise en
   page dès le rendu, échanges HTMX compris. Sans migration ni dépendance.
4 bis. **Commentaires sur un passage** — *livré le 2026-12-17* : ancrage par
   citation (§ 7), réancrage à la citation exacte, espaces tolérés, à chaque
   écriture du texte (saisie et passes automatiques) ; « à revoir » constaté,
   réancré, détaché ou supprimé ; note libre, marque « à vérifier »
   (`questioning`), lien (§ 1). Écrits dans la visionneuse de catalogage
   (sélection, bulle « Commenter ce passage »), lus dans la liseuse ; le texte
   lu et ses passages surlignés dans les trois dispositions. Sortie W3C
   (`TextQuoteSelector` et `TextPositionSelector` sur le texte de la page) ;
   tenus hors d'Annotorious et de l'API JSON de modification des zones. Sans
   migration ni dépendance.
5. **Mode transcription** — *livré le 2026-12-17* (coupé en trois le même
   jour, § 1) : la page dédiée, les zones de transcription
   (`supplementing`), leur ordre calculé puis corrigeable, la recomposition
   du texte de la page, le pré-remplissage depuis la couche texte d'un PDF,
   la loupe, l'enregistrement automatique et le bandeau de conflit (§ 8).
   Migration `tra1_ordre_zone` ; sans dépendance.
5 bis. **Moteurs** — *livré le 2026-12-17*, après une sonde EasyOCR /
   RapidOCR sur Por Favor (§ 12) : l'extra `ocr` (RapidOCR, modèle inclus),
   « Reconnaître » et « Reconnaître les zones vides » dans la page de
   transcription, 503 sans l'extra, un seul calcul à la fois, déchargement
   après inactivité, page verrouillée écartée, jamais une zone retouchée
   (§ 8). Sans migration.
5 ter. **Évaluation de Tesseract** — *faite le 2026-12-17* : Tesseract 5.5
   mesuré face à RapidOCR et EasyOCR sur les 13 zones de Por Favor et les 35
   bulles de BéDéditeur ; RapidOCR reste le seul moteur (§ 12). Sans code.

## 11. Laissé ouvert

- **Public ou privé** : ce qui passe dans le site se tranche dans SITE-1 ;
  d'ici là, tout est interne.
- **Effort de saisie** de l'index (créer une pièce en traçant sa zone, garder
  rôle et personne d'une pièce à la suivante) : à régler aux lots 2 et 3, à
  l'usage.
- **Où se place une participation** (2026-12-17) — *tranché le même jour,
  au lot 2 bis : voie 2, la pièce parente* (§ 1). Essayée sur quatre pages de
  Por Favor saisies à la main (§ 12), chaque contribution y est un objet à
  part, avec son type et souvent son titre ; en pièce, elle prend sa carte sur
  le mur de son auteur et, au lot 3, sa zone sur son propre emplacement, si
  bien que l'export `identifying` dit quelle zone revient à qui sans colonne
  de plus. La question telle qu'elle se posait : un article avec ses
  dessins, un photomontage avec son texte, plusieurs participations sur une
  seule page. Le modèle range déjà dans une pièce plusieurs personnes,
  plusieurs rôles d'une même personne et plusieurs images ; plusieurs pièces
  peuvent pointer la même image, et une pièce peut avoir deux emplacements sur
  une même image (§ 6). Mais une participation pointe la pièce, pas l'un de
  ses emplacements : dans une pièce à deux zones sur une page et deux
  participants, rien ne dit quelle zone revient à qui. Sans zone, tout pointe
  la page entière et rien ne manque ; au lot 3, l'export W3C `identifying`
  d'une participation sur une zone en a besoin. Deux voies :
  1. **un lien facultatif de la participation vers un emplacement** (une
     colonne) : une seule pièce « Article », la participation « Dessin » sur
     la zone du dessin, la participation « Texte » sur le reste ou la page
     entière. Le plus léger ; c'est la piste préférée ;
  2. **une pièce par contribution, rattachée à une pièce parente** : le
     dessin, pièce à part avec son type, son titre et sa zone, fait partie de
     l'article. Plus riche, au prix d'une hiérarchie de pièces ; reste
     possible ensuite si un dessin doit porter sa propre légende.

  Tranché au lot 2 bis sur de vraies pages de Por Favor indexées à la main,
  avant les zones (voie 2).
- **Tolérances du rapprochement** (2026-12-17) — *tranché à l'ouverture du
  lot 2 ter : partout, marquées* (§ 1). La question : la sonde du § 12 rapproche
  45 crédits de plus en ignorant les espaces (« O S K I ») et l'ordre des
  mots (« Jaime Perich » pour « Perich, Jaime »), sans faux rapprochement
  relevé. Les suggestions du texte en ont besoin ; les imports, en
  rapprochement exact, aussi ? À trancher à l'ouverture du lot 2 ter, en
  gardant chaque rapprochement toléré marqué comme tel dans l'aperçu.
- **Personnes citées** (2026-12-17) : l'index ne connaît que des
  contributeurs (qui a fait la pièce). Une personne dont parle un passage, ou
  qu'une zone caricature (Suárez sur la page 13 du n° 116), est un **sujet** :
  un autre axe, sur les passages comme sur les zones, qui apparaîtrait sur la
  page de la personne (« citée dans… »). À décider à part, pas comme un champ
  du commentaire (écarté du lot 4 bis).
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
  mêmes colonnes (vérifié le 2026-12-17 : oui pour les 172 `.xls`, ci-dessous).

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

### Annexes et index (2026-12-17)

Les 350 annexes (`.xls`, `.ods`, `.json`) téléchargées de Nakala production,
sans clé, en lecture seule (2,2 Mo) ; les imports essayés sur une copie de la
base d'exploration.

- **Les 172 `.xls`** ont les mêmes colonnes (`Código`, `Página`, `Gráficos`).
- **Les 5 `.ods`** sont dans les items de documentation du fonds (sans PDF) :
  la **table des personnes** (89 lignes ; `*` marque un pseudonyme, « / »
  sépare deux formes, une forme normalisée AFNOR sur 8 lignes, des liens sur
  45), l'index de tous les dessins (496 lignes), l'ours de toute la revue, une
  liste de noms et une fiche de la revue.
- **Les 173 ours** (`.json`) ont la même forme : 5993 entrées « rôle : nom »,
  sous `Créateur` (le directeur) et `Contributeur`, en 12 intitulés.
- **Import de la table des personnes** : 89 personnes et 97 variantes ; Cesc a
  pour forme retenue « Cesc (1927-2006) », avec pour variantes « Cesc »
  (pseudonyme) et « Vila i Rufas, Francesc » (nom civil).
- **Import de l'index des dessins** : 453 pièces ; 41 lignes sans nom ; 2
  images introuvables (n° 106 p. 13 et n° 151 p. 3, deux des images
  manquantes déjà vues).
- **Import des ours** (les 12 intitulés rangés par la table du profil) : 5993
  participations dans 173 pièces ; 95 % des noms rapprochés d'une personne
  déjà là. Suggestions justes parmi les nouvelles : « J. Ilario » → « Ilario,
  José », « Osky » → « Oski », « Angel Casas » → « Casas, Àngel ».
- **Relancés**, les trois imports ne créent rien. Cesc porte alors 493
  pièces ; l'index du fonds compte 97 personnes.

### L'index appliqué : doublons et navigation (2026-12-17)

Les trois imports appliqués avec le code livré (lot 2) sur une copie de la base
d'exploration : 100 personnes, 626 pièces (453 dessins dans 162 numéros, 173
ours), 6446 participations, toutes « attribuées ». Cesc a 320 dessins dans 159
numéros, Forges 51, Perich 37 ; treize dessinateurs en tout.

**Les personnes créées par les imports sont surtout des doublons.** Onze
personnes nouvelles (3 par l'index des dessins, 8 par les ours) :

- **six doublons d'une personne de la table**, écrits autrement : « Angel
  Casas » (la table n'a que « Casas, Àngel » et la variante « A. Casas », qui
  rapproche 19 entrées contre 58 pour « Angel Casas » ; le rapprochement exact
  ignore accents et casse, pas l'ordre des mots), « J. Ilario », « Osky »,
  « Fontanarrosa » (5 dessins et 17 ours), « Miguel Villagrasa », « C.
  Fabretti » (pour « Frabetti, Carlo ») ;
- **les suggestions en trouvent cinq** ; l'inversion Fabretti / Frabetti leur
  échappe ;
- **une coquille probable de la table** : « Villagrosa » y est à côté de
  « Villagrasa, Miguel », si bien que l'ours « Villagrasa » (74 participations)
  est suggéré vers « Villagrosa » ;
- **une fausse personne venue du dépôt** : les ours des n° 63, 64, 67, 68, 69
  et 72 (1975) portent « Consejo de dirección : y los demás » (« et les
  autres »), lu comme un nom. Il n'existe pas de suppression d'une personne :
  retirer ses six participations la laisse dans l'index de la base, à 0 pièce ;
- **trois personnes vraiment absentes de la table** : Anoro, Reiser, Antonio
  Puig.

Tant qu'on ne fusionne pas, « Fontanarrosa, Roberto », « Ilario, José » et
« Frabetti, Carlo » ont 0 pièce dans l'index.

**Les pages pointées sont justes.** Chaque dessin a été recoupé avec sa ligne
de `.xls` (image = `Código`, page imprimée = `Página`) : aucun écart sur 453.
Les 453 liens « Où » des pages personnes, suivis jusqu'à la liseuse, ouvrent
l'image de la pièce. La correspondance par nom est nécessaire : pour 235
dessins (52 %), la position de l'image dans la liseuse n'est pas le numéro du
scan. Un rang tomberait faux une fois sur deux. Au n° 88, les scans 001 à 007
viennent après le 036 dans l'ordre de Nakala, et la liseuse affiche « Page 15 /
36 » pour la page imprimée 22 (ordre des pages : ORD-1).

**Naviguer et découvrir les dessins reste pauvre.**

- La page d'une personne montre toutes ses pièces d'un bloc, groupées par
  numéro : 493 pour Cesc (267 Ko, 0,34 s). Une pièce « ours » prend pour
  vignette la couverture du numéro : 173 des 493 vignettes de Cesc sont des
  couvertures, pas ses dessins.
- L'index des personnes est alphabétique ; les rôles y sont affichés mais pas
  filtrables, ni dans la page d'une personne. Rien ne liste les dessins pour
  eux-mêmes : on les trouve par une personne, ou par la page « Index » d'un
  numéro, où l'ours (une trentaine de noms) passe avant les dessins.
- La liseuse ne dit pas qui a dessiné la page affichée ; elle n'offre ni
  retour vers la personne, ni « dessin suivant » de la même personne. Le
  retour se fait par le navigateur.

**Les pièces composées ne sont pas éprouvées par Por Favor.** Ses 496 lignes
d'index ont chacune un seul nom, aucune image ne porte deux dessins, et rien
n'attribue un texte : les annexes ne décrivent que les dessins et l'ours. Le
modèle accepte un article texte et dessins d'une même personne (deux
participations, deux rôles, sur une pièce) et une pièce à deux auteurs ; un
import les écrit quand la colonne des personnes a un séparateur. La saisie à la
main, elle, crée toujours une pièce neuve avec une personne et au plus une
image ; et la page d'une personne ne nomme pas ses co-participants.

### Pièces composées, saisies à la main (2026-12-17)

Pour trancher le § 11, quatre pages composées de Por Favor, lues dans leurs
PDF, ont été saisies à la main sur une copie de la base d'exploration ; la
première l'a été de nouveau, une fois le lot écrit, avec les formulaires de
la page « Index » de l'item :

- **n° 95, p. 7** : « Textos : Manolo V el Empecinado / Dibujos : Jaime
  Perich ». Un article (texte de Manolo V) et ses dessins (Perich), chacun
  pièce à part, partie de l'article ;
- **n° 132, p. 7** : des textes de Vázquez Montalbán et de Ramoneda, des
  dessins de Perich, sur la même page ;
- **n° 95, p. 23 à 25** : l'entretien « Ansó, los años de trauma y el oro de
  Moscú » (Ramoneda et Martí Gómez), photos de Jordi Socias : une pièce sur
  trois images, des photos parties de l'entretien, et la personne interrogée,
  un rôle que les annexes ne connaissent pas (créé au premier usage) ;
- **n° 2, p. 4** : le photomontage « Ana y Marc Philip » de Núria Pompeia, sur
  la page qui porte aussi l'ours et un dessin de Martinmorales.

Ce que l'essai a appris :

- **chaque contribution est un objet** : un dessin a son type, souvent sa
  légende ou son titre, ses images ; l'article a le sien. La pièce parente
  les range tous sans qu'une participation désigne un emplacement ;
- **l'index des dessins est incomplet** : les dessins de Perich du n° 95,
  p. 7, n'y sont pas ; les annexes ne disent rien des textes ni des photos ;
- **deux pièces d'une même personne sur une image** bloquaient la
  navigation de la liseuse : « pièce suivante » ramenait sur la même image.
  Les pièces d'une image forment désormais une étape (« pièces 38 à 39 sur
  39 ») ;
- **le mur tient la charge** : 320 cartes pour Cesc (0,6 s), 13 dessinateurs
  sous le filtre « Dessin » ; sous les 39 cartes de Perich, ses 173 ours font
  une longue liste, sans vignette.

### La couche texte comme source de l'index (2026-12-17)

Une sonde en lecture seule : le texte de tout le fonds extrait sur une copie
de la base d'exploration (`texte extraire`, sans clé, 6415 pages en 5 min 47),
puis les lignes de crédit cherchées et rapprochées de l'index importé (table
des personnes, dessins, ours). Rien n'a été écrit dans l'index.

**Les crédits « Rôle : nom ».** 353 sur 6399 pages de texte : dessin 174
(« Dibujos », « Ilustración »), texte 91 (« Textos », « Letra »),
photographie 73, scénario 7 (« Guión »), entretien 5, texte et dessin 3.

- **144 se rapprochent d'une personne** : 99 par la clé exacte de ColleC, 20
  de plus sans espaces ni ponctuation (lettres espacées de l'OCR : « O S K
  I »), 25 de plus en ignorant l'ordre des mots (« Jaime Perich »). Aucun faux
  rapprochement relevé ; deux douteux : « Corb » vers « Richard, Corben » (par
  une variante de la table) et « BOSCH » seul vers Eduardo Bosch, quand un
  Carlos Bosch signe aussi.
- **138 manquent à l'index**, dont **127 dessins** : Perich 25, Oski 15,
  Forges 14, Vallés 11, Martinmorales 9, Tex 9… ; 119 dans des numéros déjà
  indexés, sur des images que le `.xls` ne liste pas, 8 dans des numéros sans
  dessin indexé. L'index des dessins ne couvre donc qu'une partie des dessins
  (les 453 en gagneraient 28 %), surtout ceux qui illustrent un article. Les 6
  crédits déjà dans l'index sont de Cesc.
- **209 ne se rapprochent pas** : 149 noms absents de la table (« Manolo V el
  Empecinado » environ 48 fois, Jordi Socías environ 22 sous neuf graphies,
  Carles Rubio, Carlos Bosch, W. García Gausachs, J. M. Serra, Colita…) ;
  aucun photographe n'y est, d'où 0 photo rapprochée sur 73 ; 18 « EL
  PERICH » (l'article) ; 11 découpages manqués (motif aux lettres espacées
  « D IB U JO S », deux crédits collés) ; 31 morceaux de phrase.

**Les signatures « por X ».** 2530 lignes, surtout du bruit (344 « Por
Favor », des débuts de phrase) ; 106 se rapprochent d'une personne
(Álvarez Solís 67, Marsé 10…), aucune déjà dans l'index, puisque les textes
n'y sont pas. Des signatures-personnages apparaissent : « el Profesor
Perikides » (18), « el Barón d'Orcy » (5).

**Ce qu'on en tire** (lot 2 ter, § 10) : la couche texte complète ce que les
annexes ignorent, les dessins d'article et les textes ; rapprochée sur les
formes connues, elle reste fiable, mais un nom de famille seul expose aux
homonymes, donc tout passe par un aperçu ; une dizaine de personnes ajoutées
à la table couvrirait l'essentiel des inconnus, d'où la création ou le
rattachement d'un nom depuis l'aperçu. Les signatures dessinées dans l'image
lui échappent : ce n'est pas du texte (lot 5, ou la saisie).

### Les suggestions appliquées à Por Favor (2026-12-17)

Le lot 2 ter sur une copie de la base de la sonde (texte de tout le fonds,
index importé), profil par défaut, sans décision : `index suggerer --fonds
PF` lit 6415 pages de 178 numéros en moins de 4 s (5 numéros sans texte de
page) et y trouve 461 lignes de crédit ou de signature.

- **264 participations à écrire**, 6 déjà dans l'index (les dessins de Cesc
  de la sonde) : 146 dessins, 3 textes, 3 scénarios et 112 signatures « por
  X » de noms connus. 140 noms le sont par tolérance (102 par l'ordre des
  mots, 38 sans les espaces).
- **Les dessins que le `.xls` ne liste pas** sont proposés : Perich 44, Oski
  15, Forges 14, Vallés 11, Martinmorales 9, Tex 9, Tom 7…
- **231 noms inconnus**, en tête « Manolo V el Empecinado » (73), « EL
  PERICH » (16, l'article), Jordi Socías (12, et 6 en lettres espacées),
  Carlos Bosch (6). Restent inconnus les noms aux lettres espacées **et**
  inversés (« JA IM E P E R IC H ») : les deux tolérances ne se cumulent pas.
  Quelques morceaux de phrase passent le filtre (« Mns. Escrivá de
  Balaguer ») : l'aperçu les montre, rien ne s'écrit sans décision.
- **L'écriture** : 263 pièces, 264 participations, 30 variantes (les formes
  tolérées), 4 dessins rattachés à leur article ; aucune personne créée.
  L'annulation rend les comptes exacts d'avant.
- **Une relance** propose encore 27 participations : les variantes ajoutées
  rapprochent d'autres graphies et des signatures jusque-là ignorées. C'est
  voulu (chaque passe reste un aperçu) ; ce n'est pas un doublon.

Sur la page d'un numéro, créer « Manolo V » et rattacher « EL PERICH » à
Perich écrit un article et son dessin (« ↳ Dessin ») et une variante de
signature ; l'index de l'item les montre en arbre.

### Zones sur une page de Por Favor (2026-12-17)

Sur une copie de la base d'exploration (images IIIF de Nakala, sans clé), la
zone d'un dessin de Cesc (n° 116, image 13), tracée depuis l'index, se stocke
en pixels de l'image IIIF pleine taille (`xywh=pixel:789,1084,1004,1227`) ;
la visionneuse de catalogage et la liseuse la montrent en ambre, le panneau
des annotations la nomme « Cesc (1927-2006) », son popup « Pièce : Dessin —
Cesc ». Pour un fichier local, la visionneuse montre l'aperçu (1200 px) : un
test en navigateur trace sur l'aperçu d'une image de 2000 px et retrouve la
zone à l'échelle de l'original. Deux défauts d'Annotorious 2.7 relevés en
chemin : sans `setDrawingEnabled(true)`, un glissé déplace l'image au lieu de
tracer (le bouton « Annoter » ne l'appelait pas : corrigé) ; une sortie de
l'image juste après un tracé, sans mouvement du pointeur entre les deux,
lève une erreur `getAttribute` dans son code de survol (bénin, propre au
pilotage par un robot).

### Rendu des pages de Por Favor (2026-12-17)

Sonde avant le lot 3 bis, sur le n° 2 (36 pages, 21,9 Mo ; pages de
675 × 885 points, chacune faite d'un scan JPEG 2000 de 2811 × 3688 px, soit
environ 300 dpi). Par page, avec pypdfium2 :

| Rendu | Temps | Poids |
|---|---|---|
| 100 dpi | 0,18 s | 0,29 Mo |
| 150 dpi | 0,36 s | 0,65 Mo |
| 200 dpi | 0,46 s | 0,99 Mo |
| 300 dpi, JPEG qualité 85 | 0,50 s | 1,85 Mo |
| 300 dpi, JPEG qualité 75 | 0,50 s | 1,44 Mo |
| WebP qualité 80 | 1,75 s d'encodage | 1,04 Mo |
| 150 dpi tiré du rendu à 300 (Lanczos) | + 0,11 s | 0,66 Mo |

Le décodage du scan domine : rendre à 300 dpi coûte à peine plus qu'à 200.
D'où le choix de deux niveaux tirés d'un seul rendu (§ 1). Livré, le service
rend une page en 0,7 s environ (les deux niveaux écrits), pour 0,4 à 0,6 Mo
la moitié et 1,2 à 1,7 Mo la pleine.

Les items de Por Favor portent les images de leurs pages : leur PDF complet
reste dans PDF.js (c'est un document, hors séquence) et c'est sur les images
que vont zones et index. Le mode page par page sert un item fait d'un seul
PDF ; un test en navigateur l'éprouve (feuilleter, tracer une zone sur la
page 2 depuis l'index, rattacher une annotation de la visionneuse à la pièce
de la page).

### Moteurs de reconnaissance sur Por Favor (2026-12-17)

Sonde avant le lot 5 bis, le 5 ter avancé : EasyOCR 1.7.2 (`['es']`) et
RapidOCR 3.10.1 (onnxruntime 1.32, modèle multilingue PP-OCRv6), installés
chacun dans un environnement à part, lisent les mêmes **13 zones** de trois
pages du n° 116 (p. 4, 11 et 24 du PDF, rendues à 300 dpi, la résolution du
scan embarqué) : titres, éditorial serré, légendes en petit corps et en
italique, colonnes étroites, entretien sur trois colonnes, une liste de mots
sur deux colonnes, et deux **bulles en capitales manuscrites**. Référence :
la couche texte du PDF sous chaque cadre (pypdfium2 `get_text_bounded`), sauf
pour les bulles, où la couche est illisible (« G£AtJ ESPECIA Gl 0/0… ») et la
référence a été transcrite à la main. Taux d'erreur par caractère (CER,
distance d'édition / longueur de la référence, espaces repliés, césures
recollées) ; poste Windows, 8 cœurs, sans carte graphique.

| | EasyOCR | RapidOCR small | RapidOCR tiny |
|---|---|---|---|
| CER, 13 zones | 10,7 % | 0,9 % | 1,3 % |
| CER, colonnes de texte | 2 à 6 % | 0 à 1,2 % | 0,1 à 1,6 % |
| CER, bulles manuscrites | 42 % et 42 % | 4,9 % et 6,2 % | 8,0 % et 13,3 % |
| CER, mêmes zones à 150 dpi | 15,8 % | 1,2 % | — |
| Temps, 13 zones | 177 s (5 à 27 s par zone) | 46 s (1 à 7 s) | 15 s (0,2 à 0,8 s) |
| Mémoire résidente / en pointe | 577 Mo / 1,56 Go | 138 Mo / 340 Mo | 116 Mo / 218 Mo |
| Installé | 1 Go (torch : 576 Mo) + 94 Mo de modèles téléchargés | ~290 Mo, modèle inclus | + 6 Mo téléchargés |
| Premier chargement | 50 s d'import à froid, 32 s de modèles | 2,5 s d'import | idem |

- La couche du PDF est elle-même un OCR : un CER bas dit l'**accord** avec
  elle, pas la vérité. Relu à l'œil, RapidOCR rend les colonnes ligne à
  ligne, césures et accents compris ; ses fautes restantes sont surtout le
  « A » en triangle des bulles, lu « △ », et le bord rogné des bulles.
- Les 71 % d'EasyOCR sur la liste viennent de l'**ordre de lecture**, pas de
  la reconnaissance : il lit colonne par colonne, la référence ligne par
  ligne. Une zone de transcription couvre d'ordinaire une seule colonne.
- Réglages : le classifieur d'orientation retournait à tort une ligne de
  bulle (16 % d'erreurs au lieu de 6) : coupé. La détection plafonnée à
  1536 pixels de côté ôte 30 % du temps et 200 Mo de pic, sans perte. Le
  modèle *medium* (74 Mo, téléchargé) est sept fois plus lent sans gain ; le
  modèle *latin* de PP-OCRv5 vaut le *small* (0,8 %).
- Langues : le modèle PP-OCRv6 lit une cinquantaine de langues à écriture
  latine (es, fr, ca, it, pt, de, en…) sans qu'on choisisse ; d'où l'abandon
  du menu de langue (§ 1).
- Licences : RapidOCR Apache-2.0 ; onnxruntime MIT ; modèles PaddleOCR
  Apache-2.0 ; opencv-python-headless Apache-2.0 (FFmpeg LGPL embarqué en
  DLL). Côté EasyOCR, python-bidi (LGPL-3.0), importé mais servant au seul
  arabe, et torch.
- Tesseract n'est pas encore mesuré (lot 5 ter) : il demande un exécutable
  système, installé à part.

Essayé ensuite dans ColleC sur la p. 4 du n° 116 (image IIIF de Nakala,
copie de la base d'exploration) : une zone tracée sur la première bulle, où la
couche ne donnait rien de lisible, se lit en moins d'une seconde moteur
chargé : « GRAN ESPECTACION EN EL PAIS / ANTE EL DISCURSO TELEVISADO DEL /
SR. SUAREZ,PARA VER SI △C△BABA… ».

### Les mêmes moteurs sur des bulles de BD (BéDéditeur, 2026-12-17)

Pour savoir si un seul moteur sert à tout (imprimé, lettrage, écriture à la
main), la même sonde a lu **35 bulles** des planches locales de BéDéditeur
(base ouverte en lecture seule, bulles découpées à l'échelle de la copie de
travail), références transcrites à la main ; EasyOCR avec les réglages de
BéDéditeur (`['fr']`, un paragraphe par bulle), RapidOCR avec ceux de ColleC.

| Lettrage | RapidOCR | EasyOCR |
|---|---|---|
| Capitales régulières (*Eau-terre*, 6 bulles) | 3,4 % (1,1 % souple) | 6,5 % (0,7 % souple) |
| Script manuscrit (*L'Année du lièvre*, 2 bulles) | 10,2 % | 13,6 % |
| Cursive liée et récitatifs (3 bulles) | 4,4 % | 33,6 % |
| Script mêlé de capitales (*Esther*, 24 bulles) | 7,1 % | 15,3 % |
| **Total** | **6,0 %** (4,0 % souple) | **16,8 %** (11,5 % souple) |
| Temps, 35 bulles | 10 s | 43 s |
| Mémoire en pointe | 269 Mo | 993 Mo |

- Sur les capitales propres, les deux se valent : EasyOCR lit le I pointé du
  lettrage en minuscule (« SAis »), RapidOCR en I accentué (« SUÍS ») ;
  ailleurs, l'écart est net, au plus fort sur la cursive (« J'étais en
  équilibre / sur sa cuisse » contre « etaùs @n équi2D1 AUL JQ cuisse »).
- Faiblesses de RapidOCR : sur des lignes penchées, il peut mêler l'ordre des
  morceaux d'une bulle ; il perd parfois un accent (« passe » pour
  « passé »).
- Avec le même modèle et les mêmes réglages, RapidOCR tient donc sur
  l'imprimé (0,9 %, Por Favor), les capitales de BD (3 %), le script
  manuscrit (7 à 10 %) et la cursive (4 %) : un seul moteur pour tout. Un
  tapuscrit (machine à écrire) n'est pas encore mesuré : aucun des deux
  corpus n'en a.
- Limites : 35 bulles, quatre lettrages, une seule personne pour les
  références. Pour BéDéditeur, outil séparé, la mesure n'engage rien : torch
  y reste pour la détection des bulles, et son traitement attend un
  paragraphe par bulle, pas des lignes.

### Tesseract face aux deux autres (lot 5 ter, 2026-12-17)

Tesseract 5.5.5 (Apache-2.0), installé à part dans le dossier de travail
(conda-forge), modèles `tessdata_best` (Apache-2.0) espagnol pour Por Favor
et français pour les bulles, `--psm 6` (un bloc de texte), un processus par
zone ; mêmes zones, mêmes références, mêmes calculs que plus haut.

| | RapidOCR | Tesseract | EasyOCR |
|---|---|---|---|
| Por Favor, 13 zones à 300 dpi | 0,9 % | 4,2 % | 10,7 % |
| Por Favor, mêmes zones à 150 dpi | 1,2 % | 3,4 % | 15,8 % |
| Por Favor, les deux bulles | 4,9 et 6,2 % | 11,1 et 18,2 % | 42 et 42 % |
| BD, capitales (*Eau-terre*) | 3,4 % | 8,9 % | 6,5 % |
| BD, script (*Lièvre*, *Esther*) | 7 à 10 % | 21 à 34 % | 14 à 15 % |
| BD, cursive et récitatifs | 4,4 % | 23,5 % | 33,6 % |
| BD, 35 bulles | 6,0 % | 19,3 % | 16,8 % |
| Temps, Por Favor / BD | 46 s / 10 s | 20 s / 9 s | 177 s / 43 s |
| Mémoire en pointe | 270 à 340 Mo | 50 Mo | 1 à 1,6 Go |

- **Sur l'imprimé**, Tesseract lit bien le texte lui-même ; une bonne part de
  ses erreurs vient du **bord du cadre** : les bribes d'une colonne voisine
  ou d'une image deviennent des lettres en début de ligne (« U », « 4 »,
  « EUA »), là où le détecteur de RapidOCR les ignore. Un cadre serré l'aide.
- **Sur les lettrages**, ses fautes touchent les lettres (« nomosexuels »,
  « Pemmes ») : il est le plus faible des trois sur le script manuscrit.
- Il est **le plus léger** (50 Mo de mémoire, un exécutable sans Python), et
  demande de choisir la langue (son dictionnaire en dépend) ; il s'installe
  à part, comme un programme du système.
- Conclusion : **RapidOCR reste le seul moteur** ; Tesseract n'apporte rien
  que RapidOCR ne fasse mieux, sauf sa légèreté, qui ne compte pas ici.
  L'interface `Moteur` permettrait de l'ajouter si un besoin le justifiait
  (un poste très contraint en mémoire). Un tapuscrit à la machine à écrire
  n'est toujours pas mesuré.

