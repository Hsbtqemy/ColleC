---
chantier: TRA-1
statut: livré
---

# TRA-1 — texte, index et annotation

**Point de départ** — `docs/developpeurs/texte-index-annotation.md` (orientations du
2026-12-10) et refondation § 6. But : rendre les collections lisibles, cherchables et
annotables. Texte océrisé indexé, index de personnes à plusieurs échelles, commentaires
sur des zones et des passages. Le mode transcription (modèle BéDéditeur) en est une
partie.

**Arrêté sur** — note de cadrage
(`docs/developpeurs/texte-index-annotation-cadrage.md`, 16 décembre) : texte dans une
table à part (`page_fichier`), unité = page d'un fichier, pseudonymes en variante ou
personne liée, Annotorious 3 après une page de test sous la CSP, EasyOCR puis
Tesseract à évaluer, liens d'autorité manuels. Complétée après l'exploration de Por
Favor (base à part, lecture seule) : PDF et images des mêmes pages appariés, rôle d'un
fichier, index importé d'un tableur et d'un ours ; l'index passe avant Annotorious.
Lot 1 (Texte) livré le 16 décembre : `page_fichier` et `page_fts`, rôle des fichiers,
couche texte des PDF par pypdfium2 (pdfplumber écarté après essai), binaire Nakala en
fichier temporaire (le cache attend le lot 3), appariement PDF ↔ images, recherche dans
le texte, saisie et verrou ; `archives-tool texte extraire` et la page « Texte des
pages » d'un item. Passe de QA : `pilotage/qa/tra-1-texte.md`. Simulé sur tout Por
Favor le 16 décembre (lecture seule, sans clé) : 6415 pages de texte ; l'appariement,
révisé pour suivre le numéro du nom des images plutôt que leur rang, apparie les 173
numéros (52 avant). L'ordre des pages dans la liseuse part en chantier à part (ORD-1).
Lot 2 (Index de personnes) livré le 17 décembre : tables `personne`, `variante_personne`,
`lien_personne`, `piece`, `emplacement`, `participation`, `lot_index` (migration
`tra1_index`) ; import d'un index tabulaire, d'un ours et d'un tableau de personnes
(`archives-tool index importer`, ou une annexe depuis la page « Index » d'un item), en
lot annulable ; saisie à la main sans zone, créateurs Nakala proposés ; page d'une
personne (fiche, variantes, liens, pièces une fois chacune), suggestions de doublons et
fusion annulable ; index de la base, d'un fonds ou d'une collection, export en tableur ;
`.xls` (xlrd) et `.ods` lus partout. Essayé sur Por Favor (copie de la base
d'exploration) : 89 personnes, 453 dessins, 5993 participations d'ours (cadrage § 12).
L'export W3C `identifying` passe au lot Annotorious. Passe de QA :
`pilotage/qa/tra-1-index.md`. Appliqué à Por Favor (cadrage § 12) : les 453 dessins
pointent la bonne image, mais on ne parcourt pas encore les dessins ; d'où un lot 2 bis,
« Parcourir et compléter l'index », avant Annotorious 3 et zones. Lot 2 bis livré le
17 décembre : filtres par rôle et type (index, export, page d'une personne), mur d'une
personne (une carte par pièce, les pièces sans image en liste), pièces de l'image et
pièce précédente ou suivante d'une personne dans la liseuse, suppression d'une
personne avec ses participations en lot annulable, pièce complétée sur la page
« Index » d'un item, pièce parente (`piece.partie_de_id`, migration `tra1_partie_de` :
voie tranchée après quatre pages composées de Por Favor saisies à la main, cadrage
§§ 11 et 12). Passe de QA : `pilotage/qa/tra-1-parcourir.md`. Sonde du 17 décembre sur la
couche texte de tout Por Favor (cadrage § 12) : 353 lignes de crédit, 144 rapprochées
de l'index, 127 dessins qui manquent au `.xls` ; d'où un lot 2 ter, « Suggestions depuis
le texte », avant Annotorious 3 et zones. Lot 2 ter livré le 17 décembre : profil de
motifs `forme: texte`, page « Suggestions depuis le texte » (fonds, collection ou item)
et `archives-tool index suggerer`, noms inconnus créés ou rattachés (variante
signature) depuis la page, article et parties, lot `texte` annulable ; tolérances du
rapprochement (espaces, ordre des mots) partout, marquées, imports compris. Sur Por
Favor : 264 participations proposées dont 146 dessins (Perich 44, Oski 15, Forges 14,
Vallés 11), 231 noms inconnus (cadrage § 12). Passe de QA :
`pilotage/qa/tra-1-suggestions-texte.md`. Lot 3 (zones) livré le 17 décembre :
Annotorious 3.10 échoue sous la CSP (pixi.js exige `unsafe-eval`), on garde la
2.7.19 (cadrage § 9) ; zone d'un emplacement tracée depuis l'index ou rattachée
dans la visionneuse (widget « Pièce de l'index »), corps `identifying` calculés à
la lecture, zones en pixels de référence, export W3C `identifying` et colonne
« zone » du tableur. Pages de PDF et cache coupés en lot 3 bis. Passe de QA :
`pilotage/qa/tra-1-zones.md`. Lot 3 bis (pages de PDF et cache) livré le 17 décembre,
après une sonde du rendu sur Por Favor (cadrage § 12) : un PDF qui tient lieu des pages
d'un item s'affiche page par page, rendu en image dans OpenSeadragon (deux niveaux, 300
dpi plafonné au scan embarqué), « Document entier » garde PDF.js ;
`AnnotationRegion.page` (migration `tra1_page_annotation`), annotations, zones et pièces
de l'index par page ; cache de l'instance à côté de la base (PDF de Nakala, pages
rendues), servi aussi à l'extraction du texte, `archives-tool cache etat|vider`. Passe
de QA : `pilotage/qa/tra-1-pages-pdf.md`. Lot 4 (dispositions) livré le 17 décembre,
coupé des commentaires après un prototype sur la page 13 du n° 116 de Por Favor (trois
mises en page essayées, puis gardées toutes selon l'usage) : la liseuse et la
visionneuse de catalogage s'affichent en « Image », « Image et texte » ou « Texte »,
au choix d'un sélecteur ; défaut « Image » pour la liseuse, « Image et texte » pour le
catalogage ; choix retenu par écran dans un cookie relu par le serveur. Décidés au
même moment pour le lot 4 bis (commentaires) : réancrage à la citation exacte, espaces
tolérés ; « à revoir » réancré, détaché ou supprimé ; note libre, marque « à vérifier »
et lien, les personnes citées laissées à une décision à part (cadrage § 11). Passe de
QA : `pilotage/qa/tra-1-dispositions.md`. Lot 4 bis (commentaires sur un passage)
livré le 17 décembre : sélection dans le texte lu de la visionneuse de catalogage,
bulle « Commenter ce passage » ; réancrage à chaque écriture du texte ; « à revoir »
constaté (la citation n'est plus à sa place), pas stocké, ce qui laisse le retour du
texte le rendre normal ; marque « à vérifier » en motivation W3C `questioning` ; sortie
W3C sur le texte de la page. Passe de QA : `pilotage/qa/tra-1-commentaires.md`.
Lot 5 coupé en trois le 17 décembre : mode transcription (5), moteurs (5 bis),
évaluation de Tesseract (5 ter). Le lien entre zones et texte est confirmé avant le
code : le texte d'une page se recompose de ses zones de transcription (cadrage § 1).
Lot 5 (Mode transcription) livré le 17 décembre : page de transcription (la page
entière, où l'on trace, et la zone en cours agrandie dans une loupe, avec sa saisie),
zones `supplementing` rangées d'après leur place puis corrigeables (migration
`tra1_ordre_zone`), recomposition du texte de la page (source `zones`, saisie d'un bloc
fermée, passes écartées, commentaires réancrés), pré-remplissage depuis la couche texte
d'un PDF, enregistrement automatique, `Tab` / `Maj+Tab` / `Échap`, bandeau de conflit.
Annotorious 2.7 sans éditeur n'enregistre pas une forme sans corps et ses poignées
échouent quand le tracé est permis : la zone se crée dès le tracé, et « Retracer »
remplace le cadre (cadrage § 8). Essayé sur le n° 116 de Por Favor (copie de la base
d'exploration). Passe de QA : `pilotage/qa/tra-1-transcription.md`.
Lot 5 bis (Moteurs) livré le 17 décembre, après une sonde qui avance le 5 ter : sur 13
zones du n° 116 de Por Favor, RapidOCR (modèle multilingue PP-OCRv6 small) fait 0,9 %
d'erreurs par caractère contre 10,7 % pour EasyOCR, trois fois plus vite, cinq fois
moins de mémoire, 290 Mo installés contre 1 Go (cadrage § 12). Retenus : RapidOCR, le
modèle inclus (aucun téléchargement), sans menu de langue (le modèle lit une
cinquantaine de langues à écriture latine). Extra `ocr` ; « Reconnaître » (la zone) et
« Reconnaître les zones vides » (la page) dans la page de transcription, synchrones ;
jamais une zone retouchée, page verrouillée écartée ; 503 sans l'extra, un seul calcul
à la fois, déchargement après dix minutes sans passe. Essayé sur une bulle manuscrite
du n° 116, illisible dans la couche du PDF. Passe de QA :
`pilotage/qa/tra-1-reconnaissance.md`. Mesures complétées le même jour sur 35 bulles
de BéDéditeur (capitales, script, cursive : RapidOCR 6,0 % d'erreurs, EasyOCR 16,8 %).
Lot 5 ter (évaluation de Tesseract) fait le 17 décembre, sans code : Tesseract 5.5 fait
4,2 % sur Por Favor et 19,3 % sur les bulles, contre 0,9 % et 6,0 % pour RapidOCR, qui
reste le seul moteur (cadrage § 12). **TRA-1 livré le 17 décembre** ; les passes de QA de
ses lots restent à faire (`pilotage/qa/tra-1-*.md`).

## Reste

### Cadrage
- [x] Une note de cadrage dans `docs/developpeurs/` fixe le modèle de données avant tout
  code : texte par image et sa source, personne, variante, pièce, emplacement,
  participation, ancrage des commentaires sur un passage
- [x] Les pseudonymes sont tranchés (variante, ou personne liée ; cas du pseudonyme
  collectif)
- [x] Annotorious 2.7 ou 3 est tranché avant d'étendre les zones
- [x] Les moteurs génériques à évaluer en plus d'EasyOCR sont choisis, avec leur
  licence

### Texte
- [x] Le texte d'une page vit dans `page_fichier`, avec sa source ; la description
  Nakala d'un fichier n'est jamais écrite par une passe (test)
- [x] Chaque fichier a un rôle (`page`, `document`, `annexe`) déduit au rapatriement et
  à l'import ; la liseuse ne montre que les pages (test sur un item à la Por Favor)
- [x] La couche texte d'un PDF remplit le texte de ses pages, local ou téléchargé de
  Nakala dans un fichier temporaire effacé après lecture ; césures recollées, texte en
  NFC (test sur un PDF de plusieurs pages)
- [x] Un PDF et les images des mêmes pages s'apparient par le numéro du nom des images
  (pas leur rang dans l'item), avec un aperçu ; le texte va sur l'image, avec sa
  provenance ; une page sans image garde son texte sur le PDF (tests, y compris les
  refus : doublon, plus d'images que de pages, numéro au-delà du PDF)
- [x] Le texte d'une image entre dans la recherche ; un résultat donne un extrait et
  ouvre la bonne image (test)
- [x] Le texte d'une page de PDF sans image entre dans la recherche ; un résultat ouvre
  la bonne page (test)
- [x] Le texte reconnu pré-remplit sans jamais écraser une saisie humaine ; une page
  verrouillée est écartée des passes (test)
- [x] La simulation `texte extraire` sur tout Por Favor (base d'exploration) dit combien
  de numéros s'apparient et pourquoi les autres non ; le résultat est noté dans la note
  de cadrage (§ 12)

### Index de personnes
- [x] Une pièce sur quatre images apparaît une seule fois sur la page de la personne
  (test)
- [x] L'index d'une revue et celui d'un fonds se calculent en remontant les collections,
  sans saisie supplémentaire (test)
- [x] Un index tabulaire s'importe avec un profil (image, personne, rôle) : aperçu,
  personnes rapprochées par nom exact (accents et casse ignorés), nouvelles proposées,
  lignes non comprises montrées (test sur le tableur d'un numéro de Por Favor)
- [x] Un ours « rôle : nom » s'importe en participations sans emplacement ; un rôle
  inconnu de la table de correspondance est montré, pas inventé (test)
- [x] Un import se relance sans doublon et s'annule en lot (test)
- [x] Les créateurs Nakala d'un item rapatrié sont proposés, jamais écrits d'office
  (test)
- [x] Un pseudonyme collectif est une personne liée à chacun de ses membres ; ses
  pièces apparaissent sur sa page (test)
- [x] L'index sort en tableur (CSV, xlsx) pour la base, un fonds ou une collection
  (test)
- [x] Un tableau de personnes s'importe : formes publiées, pseudonyme marqué, nom civil,
  dates, forme retenue, liens ; une personne déjà là ne reçoit que ses variantes
  manquantes (test)
- [x] Les doublons probables sont suggérés dans l'aperçu d'un import et sur la page
  d'une personne ; la fusion réunit variantes, participations et liens et s'annule en
  lot (test)
- [x] Un `.xls` et un `.ods` se lisent comme un `.xlsx`, pour l'index comme pour
  l'import d'items (test)
- [x] Les imports de la table des personnes, de l'index des dessins et des ours de Por
  Favor, essayés sur une copie de la base d'exploration, sont notés dans la note de
  cadrage (§ 12)

### Parcourir et compléter l'index
- [x] L'index d'un périmètre, son export et la page d'une personne se filtrent par rôle
  et par type de pièce : sur Por Favor, « Dessin » ne garde que les 13 dessinateurs, et
  sur la page de Cesc ses 320 dessins (test)
- [x] La page d'une personne offre un mur, une carte par pièce (sa première image), par
  date de l'item puis par cote ; une pièce sans emplacement (un ours) n'y prend pas la
  couverture de l'item : elle va dans la liste « Sans image » (test)
- [x] La liseuse nomme, pour l'image affichée, ses pièces et leurs personnes ; ouverte
  depuis une personne, elle propose la pièce précédente et suivante de cette personne,
  et plusieurs de ses pièces sur une même image forment une seule étape (test, dont
  deux dessins sur une page comme au n° 95 de Por Favor)
- [x] Une personne se supprime depuis sa page avec ses participations, après une
  confirmation qui dit ce qui part, en lot annulable qui la rend avec ses pièces ;
  la suppression est refusée tant qu'elle est liée à un pseudonyme ou à un membre
  (test)
- [x] Sur la page « Index » d'un item, une pièce existante reçoit une participation de
  plus (une autre personne, ou la même avec un autre rôle) et une image de plus ; son
  type, son titre et sa pièce parente se corrigent ; une modification concurrente est
  refusée (409) (test : un article texte et dessins d'une même personne, une pièce à
  deux auteurs)
- [x] Sur la page d'une personne, une pièce à plusieurs participants nomme les autres
  (« avec … ») (test)
- [x] Une pièce fait partie d'une autre du même item (`piece.partie_de_id`) ; l'index de
  l'item les montre en arbre, une boucle est refusée, l'export dit la pièce parente ; la
  migration `tra1_partie_de` monte et redescend sans perdre pièces, emplacements ni
  participations (tests)
- [x] Un refus de saisie (participation, personne) répond par son message sur la page,
  pas par une erreur 500 (test)
- [x] Quatre pages composées de Por Favor, saisies à la main sur une copie de la base
  d'exploration, tranchent où se place une participation ; l'essai est noté dans la
  note de cadrage (§§ 11 et 12)

### Suggestions depuis le texte
- [x] Un profil de motifs (rôle par motif : « Textos » texte, « Dibujos » et
  « Ilustración » dessin, « Fotos » photographie, « Guión » scénario…) lit les lignes de
  crédit de la couche texte ; plusieurs crédits sur une ligne et plusieurs noms par
  crédit (« y », virgule, « / ») se séparent (test sur des lignes réelles de Por Favor)
- [x] L'aperçu, par item ou par fonds, montre pour chaque page la participation proposée
  sur son image, celles déjà dans l'index, les noms inconnus et les lignes non comprises ;
  rien n'est écrit avant validation (test)
- [x] Un nom inconnu se rattache à une personne de l'index ou se crée depuis l'aperçu ;
  jamais d'office (test)
- [x] Un rapprochement toléré (espaces, ordre des mots) est marqué comme tel dans l'aperçu,
  et la décision de l'étendre ou non aux imports est écrite dans la note de cadrage (§ 11) :
  étendue, l'aperçu d'un import le marque aussi (test)
- [x] L'écriture forme un lot annulable ; les participations sont « attribuées » et gardent
  leur page d'origine ; relancer ne crée pas de doublon (test)
- [x] Une signature « por X » n'est proposée que si le nom est déjà connu (test)
- [x] Sur Por Favor (copie de la base d'exploration), les dessins de Perich, Oski, Forges
  et Vallés que le `.xls` ne liste pas sont proposés ; le bilan est noté dans la note de
  cadrage (§ 12)

### Annotorious 3
- [x] Une page de test servie avec la CSP de ColleC trace, modifie et supprime une zone
  avec Annotorious 3, sans violation dans la console ; sinon la note dit qu'on garde
  la 2.7 : la 3.10 ne démarre pas (pixi.js exige `unsafe-eval`), on garde la 2.7.19
  (cadrage § 9)
- [x] Les zones existantes passent de 2.7 à 3 sans perte (aller-retour W3C, test) :
  sans objet, on reste en 2.7 ; les corps calculés d'une zone de l'index ne se
  doublent pas à l'aller-retour avec Annotorious (test)
- [x] Un emplacement de l'index reçoit une zone tracée sur son image, depuis l'index
  ou dans la visionneuse, en pixels de référence (tests, dont deux en navigateur)
- [x] Sur une page qui porte le texte d'une personne et le dessin d'une autre, chaque
  participation désigne sa zone : l'export dit quelle zone revient à qui (test ; chaque
  contribution est une pièce, partie de l'article, avec son propre emplacement : voie
  choisie au lot 2 bis, cadrage § 11)
- [x] Une participation sur une zone sort en annotation W3C `identifying` (test)

### Pages de PDF et cache
- [x] Une page de PDF sans image s'affiche dans la visionneuse et reçoit des zones,
  stockées avec leur page en pixels de référence (300 dpi) (tests, dont trois en
  navigateur)
- [x] Le binaire d'un PDF rapatrié se garde dans un cache de l'instance, purgeable par
  une commande, pour rendre ses pages sans le retélécharger (test)

### Dispositions
- [x] La liseuse et la visionneuse de catalogage s'affichent en « Image », « Image et
  texte » ou « Texte » ; le choix vaut par écran, survit au rechargement et au
  changement de page ; défaut « Image » pour la liseuse, « Image et texte » pour le
  catalogage (tests, dont deux en navigateur)
- [x] Hors de « Image », le texte de la page est une colonne toujours ouverte, qui dit
  « Pas de texte pour cette page » s'il n'y en a pas ; la barre « Annoter » reste sur
  l'image (tests)
- [x] En « Texte », le texte prend toute la largeur de la page : la notice et les
  fichiers sont repliés, l'image cachée ; « Notice et fichiers » (« Notice » au
  catalogage) et « Montrer l'image » les rouvrent, l'image à droite du texte, et ces
  choix se retiennent par écran au rechargement (tests, dont deux en navigateur)

### Commentaires
- [x] Un commentaire s'ancre sur un passage du texte d'une page ; après une correction
  du texte, il suit le passage (citation exacte, espaces et sauts de ligne tolérés),
  ou passe « à revoir » s'il ne le retrouve pas ; le texte rendu à son état d'avant le
  rend normal (test)
- [x] Un commentaire « à revoir » se réancre sur un passage sélectionné, se détache
  (reste sur la page sans passage) ou se supprime ; son ancienne citation reste
  visible (test)
- [x] Un commentaire porte une note libre, éventuellement marquée « à vérifier », et
  un lien ; il sort en annotation W3C avec sa citation (test)
- [x] Les commentaires s'écrivent dans la visionneuse de catalogage et se lisent dans
  la liseuse, passages surlignés, dans les trois dispositions (test en navigateur)

### Mode transcription
- [x] Le lien entre zones de transcription et texte de la page est confirmé avant le
  code du lot (note de cadrage § 8)
- [x] Les zones sont stockées en pixels du master (pixels de référence de la page ; un
  tracé qui déborde est rogné au bord) (test)
- [x] Le texte d'une page se recompose de ses zones de transcription, dans l'ordre ;
  aucune passe ne l'écrit et la saisie d'un bloc est refusée tant qu'elle en a ; la
  dernière zone supprimée, le texte reste (tests)
- [x] Une zone neuve se range d'après sa place et l'ordre se corrige à la main ; les
  commentaires sur un passage suivent la recomposition (tests)
- [x] Une zone tracée sur une page dont le texte vient d'un PDF reçoit le texte de la
  couche qu'elle couvre, image appariée comprise ; la première zone d'une page écrite
  demande confirmation (tests)
- [x] La page de transcription trace, saisit (enregistrement automatique, `Tab`,
  `Maj+Tab`, `Échap`) et ouvre un bandeau sur un conflit (test en navigateur)

### Moteurs
- [x] Sans l'extra `[ocr]`, l'application tourne, les boutons de reconnaissance
  n'apparaissent pas et les routes de reconnaissance répondent 503 (test)
- [x] Deux inférences ne tournent jamais en même temps (verrou `VERROU_INFERENCE`) et
  le moteur ne se charge qu'une fois (tests)
- [x] Le moteur se décharge après un délai d'inactivité, jamais pendant une lecture
  (test)
- [x] Une passe de reconnaissance écrit une zone vide ou non retouchée, jamais une zone
  retouchée ; « zones vides » ne touche aucune zone qui a un texte ; une saisie faite
  pendant la lecture l'emporte ; une page verrouillée est écartée (tests)
- [x] RapidOCR lit pour de bon une ligne d'une page de PDF, et la page de transcription
  reconnaît les zones vides puis refuse une zone retouchée (test, test en navigateur)

### Évaluation de Tesseract
- [x] EasyOCR et RapidOCR sont comparés sur 13 zones de Por Favor, la couche texte pour
  référence (taux d'erreur par caractère), avec temps, mémoire et taille installée ; le
  choix est écrit dans la note de cadrage (§ 12)
- [x] Tesseract est mesuré sur les mêmes zones face à RapidOCR, et le résultat est écrit
  dans la note de cadrage (§ 12)

## Contexte

Recadré le 2026-12-10 (était « mode transcription »). Dépend d'ORG-1 : les échelles de
l'index remontent l'arbre des collections. Tout appartient à la couche ColleC
(`structure-projet.md` § 6), donc marche aussi sur les fonds d'autres déposants. Le mode
transcription est un îlot JavaScript : une page dédiée qui échange du JSON, pas des
fragments HTMX. Gestion mémoire des modèles : voir `BD_ditor/pipeline/modeles.py` (deux
plantages par manque de mémoire en production avant d'y arriver).
