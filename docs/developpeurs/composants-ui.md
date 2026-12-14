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
- **Variables** (`:root` de `collec.css`) : `--bordure-tertiaire`,
  `--bordure-secondaire` pour les opacités du noir ; `--state-info`,
  `--state-warn`, `--state-ok`, `--state-err`, `--state-neutral` pour les
  sémantiques ; `--gris-50` à `--gris-900` et quelques bleus, rouges,
  verts pour la palette.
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
dernière règle l'emporte (un utilitaire sur un `.btn`, `.tri-colonne`
sur un utilitaire de couleur, un état sur tout le reste). Les sections
de pages s'ajouteront au fil de la conversion.

**Règles** :

- Pas de `style=` dans un gabarit, sauf pour une valeur calculée (largeur
  d'une barre, position). Un test compte les attributs `style=` et échoue
  si le compte remonte ; chaque lot de conversion abaisse le plafond.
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

**Question ouverte** : une valeur calculée en `style=` exige encore
`style-src 'unsafe-inline'` sous CSP. La lever demandera de poser ces
valeurs autrement (crans de classes, `<meter>`, ou JavaScript) ; à
trancher en fin de chantier, quand il ne restera qu'elles.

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
