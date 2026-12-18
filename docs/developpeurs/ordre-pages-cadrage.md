# Ordre des pages d'un item — note de cadrage (ORD-1)

**Statut** : cadrage et mise en œuvre, 2026-12-17. Décisions prises avec
l'utilisateur le même jour ; sonde du § 5 faite le 2026-12-18.
Fiche : `pilotage/ORD-1.md`.

## 1. Le constat

Le rapatriement reprend l'ordre de `files[]`, que Nakala conserve tel qu'il a été
envoyé (H5, `nakala-savoir-api.md` § 8) : `Fichier.ordre` est le rang du fichier
dans la donnée. Quand le déposant a téléversé ses images dans le désordre, la
liseuse les montre dans le désordre.

Mesure sur Por Favor (base d'essai, 2026-12-17) : sur 178 items, 173 ont au moins
deux pages ; **121** ne sont pas rangés dans l'ordre des numéros de leurs images
(les 110 numérotés de 1 à n relevés par la fiche, plus 10 numéros à trous et 1 qui
commence à 3) ; 52 le sont. Les désordres vus : la couverture en dernier ; les
deux ou sept premières pages en fin ; une rotation avec trous. La règle du § 2
s'applique aux 121 sans exception.

## 2. L'ordre proposé

Pour un item, on ne regarde que ses **pages** actives (`role = page`,
`etat = actif`). L'ordre proposé existe si, pour chacune :

- le nom sans extension finit par un nombre (`…_01.jpg` → 1) ;
- ce qui précède ce nombre est le même pour toutes (une seule série) ;
- aucun nombre ne revient deux fois.

L'ordre proposé est alors celui des nombres. Trier n'invente rien : un numéro
manquant (images à trous) ou un premier numéro autre que 1 est **signalé**
(« manquent 25, 26 »), et l'ordre est proposé quand même. Faute d'une de ces
conditions, l'item ne reçoit pas de proposition et l'aperçu dit pourquoi
(« page sans numéro final », « deux séries de noms », « numéro en double »).

Ce qui bouge : seulement les pages, **entre les places qu'elles occupent déjà**.
Le document (PDF complet), les annexes (tableur, JSON) et les fichiers inactifs
gardent leur place. Sur Por Favor, l'ordre `tableur, PDF, pages, JSON` reste
tel quel.

Le tri à la main (glisser une page) n'est pas dans ce chantier. Il revient à ORD-2
(`pilotage/ORD-2.md`), avec l'ordre des items d'un corpus et son usage pour renommer
et attribuer des cotes.

## 3. Où vit l'ordre

Une seule colonne, `Fichier.ordre`, reste l'ordre affiché : 39 modules la lisent,
et le dépôt comme le push de fichiers trient déjà par elle.

Réordonner un item pose sur lui une marque, `Item.ordre_local_le` (date) :
**l'ordre est tenu dans ColleC**. Conséquences :

- **mise à jour depuis Nakala** : sur un item marqué, elle n'impose plus l'ordre
  de Nakala (aujourd'hui elle le fait, case cochée d'office sur un item en lecture
  seule, ce qui déferait la correction). Ajouts, remplacements et retraits
  continuent ; un fichier ajouté sur Nakala va en fin, où une nouvelle remise en
  ordre le place. L'aperçu de la mise à jour dit « ordre tenu dans ColleC » ;
- **item modifiable** (`nakala_modifiable` vrai ou vide) : la comparaison des
  fichiers relève l'ordre comme une divergence, et le push de fichiers l'envoie
  (`PUT files[]` trié par `Fichier.ordre`, chemin existant). Juste après, une mise
  à jour ne trouve plus de différence ;
- **item en lecture seule** : l'ordre reste dans ColleC ; rien n'est poussé
  (le push est déjà refusé, `LectureSeuleNakala`).

L'ordre est donc de la couche Nakala tant que ColleC n'y a pas touché, et de la
couche ColleC ensuite (`structure-projet.md` § 6).

## 4. Aperçu, confirmation, annulation

La remise en ordre s'applique à un **item**, à une **collection** (avec ses
sous-collections) ou à un **fonds**. Elle passe toujours par un aperçu
(principe 3) :

- les items à réordonner, chacun avec sa case (cochée), ce qui bouge (« la page 1
  passe de la 36ᵉ à la 1ʳᵉ place ») et les numéros manquants ;
- le nombre d'items déjà en ordre ;
- les items sans proposition, avec la raison.

Rien ne change sans confirmation. La page d'un item dont les pages ne suivent
pas leurs numéros le signale et mène à son aperçu.

Chaque remise en ordre confirmée est un **lot**, journalisé (principe 4) dans une
table `operation_ordre` : par item, l'ordre d'avant et d'après (les `id` des
fichiers, dans l'ordre) et la marque d'avant. Un lot s'annule d'un coup, même
plus tard. Un item dont l'ordre a changé depuis (autre remise en ordre, fichier
ajouté par une mise à jour) n'est pas touché par l'annulation, et il est
signalé. Annuler rend aussi la marque d'avant : un item qui n'était pas marqué
retrouve un ordre qui suit Nakala.

## 5. Nakala : ce qui est sondé, ce qui reste supposé

- **Établi** (H5, juin 2026, données non publiées) : `files[]` est restitué dans
  l'ordre envoyé, au dépôt comme au `PUT`.
- **Établi** (§ 7) : ajouter ou retirer un fichier d'une donnée publiée crée une
  version `.vN` ; les métadonnées s'éditent en place.
- **Sondé** (live apitest 2026-12-18, `scripts/explorer_ordre_fichiers_nakala.py`,
  donnée publiée `nkl.111biasj` du compte unakala1, trois fichiers) :
  - un `PUT files[]` qui ne change que l'ordre est accepté (204) et l'ordre
    relu est celui envoyé ;
  - il ne crée **aucune version** : la donnée reste en `.v5`, seule `modDate`
    change. Réordonner se fait **en place**, comme les métadonnées ;
  - un `PUT` identique (même ordre) ne crée pas de version non plus ;
  - donc l'ancien ordre n'est gardé dans aucune version : le DOI versionné
    courant montre le nouvel ordre. Annuler un lot puis repousser remet
    l'ancien ordre de la même façon, sans version.
- **Reste supposé** : que la règle vaille pour de nombreux fichiers sur une
  donnée publiée (la sonde en avait trois ; H5 en avait vingt, non publiés), et
  qu'elle vaille en production comme sur apitest.

Le push d'une donnée publiée reste derrière son garde-fou (`DepotPublie`,
confirmation explicite) : il ne coûte pas de version quand seul l'ordre change,
mais il modifie en place ce que montre la version citée.

## 6. Mise en œuvre (2026-12-17)

- **Service** `api/services/ordre_pages.py` : `proposer` (la règle du § 2),
  `apercu`, `items_de_portee` (item, collection et sous-collections, fonds),
  `appliquer` (recalcule la règle, réécrit les fichiers sur les **mêmes
  valeurs** d'`ordre`, pose la marque, crée le lot), `annuler`, `lots_touchant`.
- **Modèle** : `Item.ordre_local_le` ; table `lot_ordre` (`LotOrdre`, ids des
  fichiers avant et après par item, marque d'avant) ; migration
  `ord1_ordre_pages`.
- **Interface** (`api/routes/ordre_pages.py`, `pages/ordre_pages_apercu.html`) :
  `GET|POST /item/{cote}/ordre`, `/collection/{cote}/ordre`, `/fonds/{cote}/ordre`
  (aperçu, puis items cochés) ; `POST /ordre-pages/lots/{id}/annuler`. Signal sur la
  fiche de l'item ; bouton « Ordre des pages » sur la collection et le fonds.
- **Mise à jour depuis Nakala** (`nakala_mise_a_jour_fichiers.py`) : sur un item
  marqué, `ordre_change` reste faux et `ordre_tenu_local` le dit ; l'application
  garde l'ordre local, les ajouts en fin.
- **Push de fichiers** (`nakala_fichiers.py`) : `ordre_divergent` dans la
  comparaison (rangs distants des fichiers appariés, relevés dans l'ordre local) ;
  il compte comme un changement, le PUT existant envoie l'ordre local. La
  synchronisation de la fiche et `nakala comparer-fichiers` l'annoncent.

Tests : `test_ordre_pages.py`, `test_ordre_pages_web.py`, et dans
`test_nakala_fichiers.py`, `test_nakala_mise_a_jour_fichiers.py`,
`test_migration.py`.
