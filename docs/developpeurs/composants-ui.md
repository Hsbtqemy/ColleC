# Composants UI

Les pages web de ColleC sont composées de macros Jinja2
réutilisables dans
[`web/templates/components/`]({{ repo_tree }}/src/archives_tool/web/templates/components).
Cette page liste les composants disponibles et leur rôle, pour
faciliter la création d'une nouvelle page cohérente avec
l'existant.

## Conventions de design

- **Feuille de style** : une seule, écrite à la main,
  `static/css/collec.css`, servie telle quelle (pas de build). Voir
  [Feuille de style](#feuille-de-style) (REF-5).
- **HTMX** pour les interactions dynamiques (tri, filtres,
  drag-drop, swap partiel).
- **Pas de framework JS** au-delà : Sortable.js pour le drag-drop,
  OpenSeadragon pour la visionneuse riche (V2+, V0.9.0 utilise
  un `<img>` direct).
- **Variables** (`:root` de `collec.css`) : l'échelle (texte, traits,
  messages, arrondis, espacements, voir [Feuille de style](#feuille-de-style)) ;
  `--state-info`, `--state-warn`, `--state-ok`, `--state-err`,
  `--state-neutral` pour les points des pastilles ; `--gris-50` à
  `--gris-900` et quelques bleus, rouges, verts pour la palette.
- **Densités** : *aérée* (16 px de padding vertical) pour le
  dashboard et les bandeaux ; *dense* (12 px) pour les tableaux
  et cartouches.

## Feuille de style

Note de cadrage de REF-5 (2026-12-14), écrite avant le code.

**Constat** (mesure du 2026-12-14). Les gabarits utilisent environ 200
classes Tailwind (3 000 occurrences : `items-center`, `text-sm`,
`text-gray-500`, `flex`… et une trentaine de variantes `hover:`, `focus:`,
`md:`, `lg:`). Ils portent surtout **1 489 attributs `style=`** dans 79
gabarits sur 90, dont 122 seulement contiennent du Jinja (valeur calculée
ou conditionnelle) ; les autres répètent 546 déclarations différentes
(trois tailles de texte voisines, 11, 12 et 13 px ; cinq gris codés en
dur…). Seuls `base.html`, `package.json`, `tailwind.config.js`, le README
et CLAUDE.md dépendent de l'étape de build ; aucun test.

**Décisions** (avec Hugo, 2026-12-14) :

1. **Sortir d'abord, convertir ensuite.** Le premier lot remplace
   `output.css` par une feuille écrite à la main, `static/css/collec.css`,
   qui reproduit les classes utilisées, avec des variables CSS, sans rien
   changer au rendu. Tailwind, `tailwind.config.js` et l'étape de build
   Node partent avec lui. Les styles en ligne se convertissent ensuite,
   page par page, en classes nommées ; les classes utilitaires héritées de
   Tailwind disparaissent au fil de cette conversion.
2. **Harmoniser.** Pendant la conversion, les valeurs voisines se ramènent
   à une petite échelle : quelques tailles de texte, quelques gris nommés,
   des arrondis et des espacements en peu de crans. De petits écarts
   visuels sont acceptés : c'est ce qui rend la feuille courte. L'échelle
   se fixe à partir des fréquences mesurées et se présente avant d'être
   appliquée.

**Une seule feuille**, servie telle quelle (pas d'`@import`, pas de build),
en sections dans cet ordre : variables, remise à zéro, base, composants,
utilitaires hérités (appelés à disparaître), composants applicatifs,
états (survol, focus), points de rupture. L'ordre est celui de la
feuille Tailwind d'origine et il compte : à spécificité égale, la
dernière règle l'emporte (un utilitaire sur un composant, `.tri-colonne`
sur un utilitaire de couleur, un état sur tout le reste). Les sections
de pages s'ajouteront au fil de la conversion.

**Règles** :

- Aucun `style=` dans un gabarit ni dans le HTML produit en Python : les
  pages tiennent sous la CSP de l'application (`style-src 'self'`). Une
  valeur calculée (largeur d'une barre) est l'attribut `width` ou `height`
  d'un `<svg>`, attribut de présentation que la CSP ne bloque pas ; une
  couleur prise dans une liste fermée (palette des étiquettes) est une
  règle de la feuille choisie par un attribut `data-*`. Un test refuse tout
  `style=`, bloc `<style>` ou lien `javascript:`.
- Un script ne pose en `.style.` qu'une valeur calculée (taille d'une page
  PDF) ; le reste passe par une classe, un attribut `data-*` ou `hidden`.
  Le même test plafonne ces écritures et refuse `cssText` et l'attribut
  `style`.
- Une couleur, une taille, un espacement passent par une variable de
  `:root`, jamais par une valeur en dur dans une règle de composant.
- Une classe nomme un composant ou un rôle (`.cartouche`, `.etiquette`),
  pas une apparence.

**Vérification du lot 1.** Le rendu doit être identique, et la preuve ne
repose pas sur l'œil : sur la base de démo, les styles calculés de chaque
élément de chaque page servie sont comparés avant et après, à deux
largeurs d'écran (pour les variantes `md:` et `lg:`), puis avec les états
`:hover` et `:focus` forcés sur les éléments qui en portent.

Fait le 2026-12-14. La démo a été parcourue sur 85 pages ; une page
synthétique porte en plus un élément pour chacune des 252 classes de
l'ancienne feuille (fragments HTMX, messages d'erreur, éditeur en ligne :
ce que le parcours n'atteint pas). Un seul écart sur une classe employée,
voulu : `hover:ring-2` n'a plus les deux ombres de largeur nulle que
Tailwind ajoutait autour de l'anneau, sans effet à l'écran. Les autres
classes de l'ancienne feuille (`truncate`, `table`, `h-4`, `container`…)
n'étaient employées nulle part : Tailwind les avait produites en lisant le
texte des gabarits, elles ne sont pas reprises.

**Ordre des lots suivants** : les pages de lecture d'abord (item, fonds,
collection, synthèses, recherche), parce qu'elles servent l'usage
« consulter » et seront celles du site (SITE-1) ; puis la fiche et les
pages de modification ; puis les pages d'administration (Nakala, import,
vocabulaires, contrôle).

**Échelle** (relevé du 2026-12-14 sur les `style=` et les classes,
validée le même jour). Les variables sont dans le `:root` de
`collec.css`. Une valeur hors échelle se range au cran le plus proche ;
à égalité, au cran supérieur (un peu plus d'air).

| Famille | Crans | Ce qui s'y range |
|---|---|---|
| Texte (`--texte-*`) | `mini` 11 · `secondaire` 12 · `courant` 13 · `lecture` 15 · `sous-titre` 18 · `titre` 24 px | 9–10,5 → 11 ; 12,5 → 12 ; 14 → 13 ; 16 → 15 ; 20 → 18 |
| Rôles du texte | un contrôle (bouton, libellé, champ) est en `courant` ; un texte d'aide en `secondaire` ; un surtitre en capitales en `mini` | — |
| Graisses | 400, 500 | 600 → 500 |
| Gris du texte | 400 discret · 500 secondaire · 700 appuyé · 900 encre | 600 → 500 ; 800 → 900 ; `#1f1f1f` → 900 |
| Fonds et bords gris | blanc, 50, 100 ; 200, 300 | `#fafafa` → 50 ; `#c4c4c4` → 300 |
| Traits (`--trait-*`) | `leger` 0,06 · `trait` 0,10 · `fort` 0,16 (opacité du noir) | 0,04–0,06 ; 0,08–0,12 ; 0,14–0,20 |
| Messages (`--erreur-*`, `--avert-*`, `--succes-*`, `--info-*`) | fond, bord, texte pour chaque ton | les 30 voisines ; une seule famille de vert (emerald) |
| Arrondis (`--arrondi*`) | 4 · 8 px · pastille | 2–5 → 4 ; 6–11 → 8 ; points ronds en `50%` |
| Espacements (`--espace-*`) | 2 · 4 · 6 · 8 · 12 · 16 · 20 · 24 · 32 · 48 px | 1 → 2 ; 3 → 4 ; 5 → 6 ; 10 → 12 ; 14 → 16 ; 18 → 16 ; 28 → 32 ; 36 → 32 |
| Divers | `--police-mono` ; interlignes 1 · 1,25 · 1,5 · 1,6 ; capitales espacées de 0,04 em, titres de −0,02 em | — |

Les gris sombres des visionneuses (`--visionneuse-*`) et le violet des
fichiers vidéo restent hors échelle.

**Lots faits.** Lot 2 (2026-12-14) : la page de lecture d'un item
(`/lire/…`) et les composants qu'elle emploie — en-tête et menu
« Importer », bandeau de la liseuse, cartouche de métadonnées, vignettes
et panneau de fichiers, visionneuses (image, PDF, sans aperçu). Les blocs
`<style>` de ces gabarits sont passés dans la feuille. Composants
nouveaux : `.surtitre`, `.bouton` (et `.bouton-icone`,
`.bouton-principal`, `.bouton-actif`), `.titre-page`, `.menu`, plus un
groupe de classes par composant. `.btn`, plus ancien, a été retiré une
fois toutes ses pages passées à `.bouton`.

Lot 3 (2026-12-14) : les autres pages de lecture — fonds, collection et
leurs synthèses (factorisées dans `_synthese.html` : macros `cadre`,
`periode`, `colonnes`), tableaux des collections et des items (`.tableau`,
variante `.tableau-dense`), pagination, tiroir de filtres, modale des
colonnes, recherche, tableau de bord et liste des fonds.
`panneau_colonnes.js` reconstruit ses lignes avec les classes des
gabarits au lieu de recopier leurs styles. Composants nouveaux :
`.message`, `.encart`, `.tableau`, `.pagination`, `.tiroir`,
`.pastille-filtre`, `.type-entite`, `.etat-vide`, `.bouton-danger`,
`.bouton-succes`. Une variante d'un composant porte une classe ou un
attribut `data-*` (`data-etat`, `data-type`), jamais une couleur en ligne.

Lot 4 (2026-12-15) : la fiche item (cartes, tableaux compacts, vignettes,
étiquettes, historique), la visionneuse de catalogage et les formulaires
d'édition (item, fonds, collection, nouvelle collection). La couleur
d'une étiquette, choisie par l'utilisateur, reste en `style=`.
`annotations_osd.js` n'écrit plus aucun style : le panneau s'affiche selon
`data-vide`, le survol passe par `:hover`. La transcription flottante
(`.transcription-flottante`) est commune à la liseuse et à la visionneuse.
Composants nouveaux : `.carte`, `.tableau-compact`, `.barre-actions`,
`.formulaire`, `.champ-groupe`, `.champ-texte`, `.champ-erreur`,
`.zone-suppression`. Un champ en erreur porte `aria-invalid="true"`, que
la feuille met en forme.

Lot 5 (2026-12-15) : l'administration — vocabulaires, étiquettes,
journal, contrôles, champs de collection, pages et aperçus Nakala,
assistant d'import, ShareDocs et aperçu d'enrichissement. Le bloc
`<style>` du suivi ShareDocs (rayures de la barre, roue d'attente,
mouvement réduit) est passé dans la feuille ; `anomalies.js` masque par
l'attribut `hidden` au lieu d'écrire un style. Composants nouveaux :
`.tableau-liste`, `.pastille` (ton en `data-ton`), `.carte-action`,
`.compteur`, `.details-liste`, `.progression` (statut en `data-statut`),
`.cadre`, `.etapes-assistant`, `.carte-etape`, `.liste-fichiers`,
`.zone-creation`. Un `display` posé par une classe l'emporte sur
l'attribut `hidden` : une zone qui se masque par `hidden` ne pose son
`display` que sous `:not([hidden])`. Il ne reste en `style=` que huit
valeurs : largeurs et hauteurs de barres calculées, couleur d'une
étiquette.

Scripts (2026-12-15) : sur vingt écritures `.style.`, dix restent, toutes
calculées (`visionneuse_pdf.js` : tailles des pages, hauteur estimée,
échelle de la couche texte). La couche texte PDF prend sa position dans
la feuille ; le repli d'OpenSeadragon (aperçu illisible) reprend les
classes du gabarit « Aucun aperçu disponible » ; le bouton de la zone de
suppression prend son aspect inactif de `:disabled` ; la zone de texte du
repli de `copier.js` est `.copie-tampon`. La règle `.btn` est retirée.

**CSP (2026-12-15).** Décision avec Hugo : lever `'unsafe-inline'` des
styles, et l'application pose elle-même l'en-tête (`middleware_csp`,
`POLITIQUE_CSP` dans `api/middleware.py`) sur ses pages HTML. Ce qui a
été établi dans Chromium avant de décider :

- sous `style-src 'self'`, seuls les huit `style=` restants des gabarits
  étaient bloqués ; PDF.js, OpenSeadragon, Annotorious et HTMX passent, de
  même que les tailles qu'écrit `visionneuse_pdf.js` par le CSSOM
  (`element.style.width = …`), que `style-src` ne bloque pas ;
- une barre dont le `style=` est bloqué ne disparaît pas : elle s'affiche
  **pleine**. Lever `'unsafe-inline'` sans convertir aurait montré de
  fausses jauges à 100 % ;
- l'attribut `width="42%"` d'un `<svg>` placé dans le HTML vaut la
  propriété CSS `width` : remplacer `<div class="…" style="width:N%">` par
  `<svg class="…" width="N%" height="100%">` garde les classes, la mise en
  page flex, les espaces entre segments et les rayures animées, sans
  JavaScript. Un tel `<svg>` compte pour 300 px dans le calcul des
  colonnes d'un tableau : `contain: inline-size` sur le conteneur de la
  barre ramène sa contribution à zéro.

Les autres voies écartées : passer les valeurs en `data-*` appliquées par
un script (barres vides sans JavaScript, saut au chargement) ; garder
`'unsafe-inline'` (perte de la défense en profondeur que vise la
refondation § 5). Les pages `/docs` et `/redoc` de FastAPI, faites d'un
script en ligne et d'un CDN, restent hors politique.

## Composants par catégorie

### États et indicateurs

| Macro                  | Fichier                                | Rôle                                                     |
| ---------------------- | -------------------------------------- | -------------------------------------------------------- |
| `badge_etat`           | `badge_etat.html`                      | Badge état item ou fichier (point coloré sur fond gris). |
| `phase_chantier`       | `phase_chantier.html`                  | Sous-titre phase de chantier d'une collection.           |
| `cellule_modifie`      | `cellule_modifie.html`                 | Cellule « *Marie* · il y a 2h » dans un tableau.         |
| `avancement` (compact / detaillé) | `avancement.html`           | Stack chart de la répartition d'états (collection).      |

### Tableaux

| Macro                  | Fichier                                | Rôle                                                     |
| ---------------------- | -------------------------------------- | -------------------------------------------------------- |
| `tableau_fonds_enrichi` | `tableau_fonds_enrichi.html`           | Fonds dépliable enrichi (avancement + traçabilité, dashboard). |
| `tableau_collections`  | `tableau_collections.html`             | Liste des collections d'un fonds.                        |
| `tableau_items`        | `tableau_items.html`                   | Liste des items (page collection).                       |
| `pagination`           | `pagination.html`                      | Contrôles de pagination (prev/next, sauter à la page).   |

### Filtres et préférences

| Macro                       | Fichier                                | Rôle                                                |
| --------------------------- | -------------------------------------- | --------------------------------------------------- |
| `panneau_filtres`           | `panneau_filtres.html`                 | Drawer latéral (filtre/recherche).                  |
| `panneau_colonnes_modale`   | `panneau_colonnes_modale.html`         | Modale config colonnes (drag-drop Sortable.js).     |
| `_ligne_colonne_active`     | `_ligne_colonne_active.html`           | Ligne d'une colonne sélectionnée (drag-drop).       |
| `_ligne_colonne_dispo`      | `_ligne_colonne_dispo.html`            | Ligne d'une colonne disponible (drag-drop).         |

### Layout et navigation

| Macro                  | Fichier                                | Rôle                                                     |
| ---------------------- | -------------------------------------- | -------------------------------------------------------- |
| `header`               | `header.html`                          | Barre de navigation supérieure.                          |
| `breadcrumb`           | `breadcrumb.html`                      | Fil d'Ariane (Accueil → Fonds → Collection).             |
| `tabs`                 | `tabs.html`                            | Onglets (utilisé sur la page Fonds).                     |
| `metric_card`          | `metric_card.html`                     | Carte de métrique (chiffre + label, dashboard).          |
| `collection_header`    | `collection_header.html`               | Bandeau d'en-tête d'une collection.                      |
| `collection_row`       | `collection_row.html`                  | Ligne d'une collection (legacy V0.6, conservé).          |
| `page_commentee`       | `commentaires_page.html`               | Texte d'une page, passages commentés surlignés (`<mark data-commentaires>`), liste des commentaires (TRA-1, lot 4 bis) ; `edition` ajoute les formulaires (créer, modifier, réancrer, détacher, supprimer), qui rendent la page commentée en entier (HTMX). Le bloc du texte (`[data-texte-lu]`) a pour contenu exactement le texte de la page : `commentaires.js` y lit la position d'une sélection. |
| `choix_disposition`    | `choix_disposition.html`               | Sélecteur « Image · Image et texte · Texte » d'un écran de lecture (TRA-1, lot 4) ; `dispositions.js` applique le choix sur la zone `[data-disposition]` et le retient dans un cookie que le serveur relit (`disposition_ecran`). Le sélecteur porte aussi le bouton des panneaux latéraux, montré en « Texte » seulement (`data-panneaux-montres`, `panneaux_montres`). Même fichier : `bascule_image`, le bouton « Montrer l'image » de la disposition « Texte » (attribut `data-image-montree` de la zone, cookie relu par `image_montree`). |

### Spécifique par entité

| Macro                       | Fichier                                | Rôle                                                |
| --------------------------- | -------------------------------------- | --------------------------------------------------- |
| `_collection_transversale`  | `_collection_transversale.html`        | Variante d'affichage pour les transversales (fonds représentés). |
| `section_collaborateurs`    | `section_collaborateurs.html`          | Section collaborateurs (groupage par rôle).         |
| `menu_importer`             | `menu_importer.html`                   | Menu déroulant « Importer » sur la page Fonds.      |

### Formulaires

| Macro                  | Fichier                                | Rôle                                                     |
| ---------------------- | -------------------------------------- | -------------------------------------------------------- |
| `_champ_form`          | `_champ_form.html`                     | Champ générique (label + input + erreurs Pydantic).      |

## Conventions d'usage

- **Une macro = un fichier** dans `components/`. Le nom du fichier
  correspond à la macro principale.
- **Préfixe `_`** sur les fichiers réservés à un usage interne
  (composition par d'autres macros, pas par les pages).
- **Paramètres** : une macro accepte typiquement un seul objet
  métier (passé depuis Python) ou un dict de contexte.
  Évitez les chaînes de paramètres positionnels.
- **Pas de logique métier dans les templates** : les calculs
  (formatage, tris, agrégations) se font dans les services
  Python, pas dans Jinja.
- **Pas de JavaScript dans les templates** (refondation § 5, règle 5) :
  aucun `<script>` en ligne, aucun `on…=`, pas de `hx-on` ni d'URL
  `javascript:`. Un
  comportement se déclare par un attribut `data-…` lu par un module de
  `static/js/` chargé dans `base.html`. Garde-fou :
  `tests/test_gabarits_sans_script.py` ; tests en navigateur sous CSP :
  `tests/e2e/test_e2e_regles.py`.

  | Attribut | Sur | Effet (`formulaires.js`) |
  | --- | --- | --- |
  | `data-confirmer="message"` | `<form>` | demande confirmation avant l'envoi |
  | `data-envoi-unique="texte"` | `<form>` | désactive le bouton après l'envoi (texte facultatif), révèle `[data-envoi-indicateur]` |
  | `data-soumettre-au-changement` | `<select>` | envoie le formulaire au changement |
  | `data-slug-depuis="id"` (+ `data-slug-sans-chiffre-initial`) | `<input>` | se remplit du libellé « slugifié » tant qu'on ne l'a pas touché ; macro `champ(..., slug_depuis=…)` |
  | `data-memoriser="clé"` | case à cocher | état gardé dans `localStorage` |
  | `data-lecture-seule` | `<body>` | bloque l'envoi des formulaires POST |

- **Écritures et anti-CSRF** : une écriture doit porter l'en-tête
  `X-ColleC-Requete` ou venir d'un navigateur qui déclare
  `Sec-Fetch-Site: same-origin` (`api/middleware.py`). HTMX le pose
  partout (`hx-headers:inherited` sur le `<body>`) ; un `fetch`
  d'écriture écrit à la main doit le poser lui-même ; un formulaire
  POST classique passe par `Sec-Fetch-Site`.
  Navigateurs pris en charge : ceux qui envoient `Sec-Fetch-Site`
  (Chrome 76, Firefox 90, Safari 16.4 et suivants) ; sur un plus ancien,
  les formulaires classiques reçoivent un 403.
- **Navigation HTMX** : un `hx-get` qui change de page ou de vue garde un
  vrai `href` (même URL) et `hx-push-url` ; un tri est un lien dans le
  `<th>`, pas un `<th hx-get>`.

## Ajouter une nouvelle page

1. **Service** : fonction de composition dans
   `api/services/pages/` (un module par page)
   qui retourne une dataclass de contexte.
2. **Route** : nouvelle route dans `api/routes/`. Le rôle de la
   route est de récupérer la session, appeler le composeur,
   rendre le template.
3. **Template** : `web/templates/pages/<nom>.html`. Hériter de
   `base.html`. Importer les composants nécessaires depuis
   `components/`.
4. **Test** : `tests/test_<domaine>_routes.py` pour la route,
   `tests/test_<domaine>_services.py` pour le composeur.

## Voir aussi

- [Architecture](architecture.md) — couches du code.
- [Services](services.md) — patterns des composeurs.
- [Interface web](../guide/interface-web.md) — vue côté
  utilisateur.
- Code source des composants :
  [`web/templates/components/`]({{ repo_tree }}/src/archives_tool/web/templates/components).
