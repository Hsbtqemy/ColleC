# Accessibilité et tenue de l'interface — note de cadrage (IHM-1)

**Statut** : cadrage, 2026-12-18. Décisions prises avec l'utilisateur le même jour.
Fiche : `pilotage/IHM-1.md`. Constats : `docs/developpeurs/audit-interface-2026-12-18.md`
(codes `UI-01` à `UI-12`).

## 1. Le constat

L'audit du 2026-12-18 note l'interface 13/20 : aucun défaut bloquant, mais des
manques répétés d'une page à l'autre. Les principaux : texte secondaire trop pâle, champs
sans nom pour un lecteur d'écran, en-tête qui force toutes les pages à environ 1 000 px
de large.

Une correction à l'audit : il présentait les classes `text-gray-*` comme un second
système de couleurs à côté des variables `--gris-*`. Ce n'est pas le cas. Depuis REF-5,
`collec.css` est écrite à la main, et ces classes renvoient aux variables
(`.text-gray-400 { color: var(--gris-400) }`). Il n'y a qu'une source de couleurs ;
les classes en sont des raccourcis.

## 2. Couleur du texte secondaire (UI-01, UI-05)

- **Le texte secondaire prend le gris 500** (#6b7280, 4,8:1 sur blanc), qui sert
  déjà dans 252 emplois. Là où `text-gray-400` porte du texte, il devient
  `text-gray-500`. Les règles CSS qui donnent `--gris-400` à du texte (surtitres, phase
  de chantier, texte indicatif de la recherche…) passent à `--gris-500`.
- **Le gris 400 reste pour ce qui n'est pas du texte** : bordures, filets, décor.
- **Les couleurs d'état** (`--state-*`) restent réservées aux points et aux pastilles.
  Un texte coloré prend la variable de texte correspondante (`--info-texte`,
  `--succes-texte`, `--avert-texte`, `--erreur-texte`).

Écarté : redéfinir `.text-gray-400` sur le gris 500 (une ligne, mais la classe
mentirait, et le décor qui s'en sert foncerait aussi) ; créer une variable sémantique
`--texte-discret` (plus de travail, pour un gain qui ne se voit pas tant qu'il n'y a pas
de thème sombre).

## 3. En-tête en écran étroit (UI-04)

Sous 1 280 px, l'en-tête ne garde que :
- le logo ;
- la recherche ;
- un bouton « Menu ».

Le bouton déplie le reste :
- les liens Nakala, ShareDocs, Journal, Contrôler, Étiquettes et Personnes ;
- les entrées du menu « Importer » ;
- « Mode consultation » ;
- le nom de la base et l'utilisateur.

Le dépliage suit le patron du menu « Importer » (`menu_importer.js`) :
- clic pour ouvrir ;
- Échap ou clic ailleurs pour fermer ;
- `aria-expanded` tenu à jour.

C'est un script de fichier, conforme à la CSP stricte. Au-dessus de la largeur de
bascule, l'en-tête ne change pas.

Mesuré le 2026-12-18 sur la base de démo : sur une fiche, avec « Mode consultation »,
l'en-tête complet réduit la recherche à 26 px à 1 100 px, puis déborde. À 1 280 px, la
recherche garde 207 px (166 px dans la liseuse, dont le bouton est plus long). Le
nom de la base est borné à 16 caractères, le nom complet restant dans l'infobulle : un
nom long ne repousse plus l'en-tête. Dans le menu, Échap ferme d'abord le sous-menu
« Importer » s'il est ouvert, et rend le focus au bouton « Menu ».

Écarté :
- replier aussi la recherche derrière une loupe : un clic de plus pour une fonction
  très utilisée ;
- un `<details>` natif sans script : il ne se ferme ni au clic ailleurs ni à Échap, et
  il se comporterait autrement que le menu « Importer ».

## 4. Le balayage devient un test (case 2 de la fiche)

Les contrôles de l'audit qui se mesurent deviennent un test e2e (`pytest -m e2e`). Il
parcourt les pages de la base de démo et échoue sur :
- un champ visible sans nom accessible ;
- un `id` en double ;
- un niveau de titre sauté ;
- un débordement horizontal à 400 px.

Il protège ainsi contre les régressions. Le détecteur impeccable (contraste, taille du
texte) reste un outil d'audit à lancer à la main : il dépend d'un binaire hors du
dépôt.

Le test arrive avec le lot qui rend ses contrôles verts. Il n'échoue jamais sur un
défaut qu'on a choisi de laisser pour un lot suivant : chaque contrôle s'active avec le
lot qui le corrige.

## 5. Ordre : par lots, l'en-tête puis le mécanique

| Lot | Constats | Contenu |
|---|---|---|
| 1 | UI-04, UI-06 | menu « burger » de l'en-tête ; tableaux à défilement, barres qui passent à la ligne |
| 2 | UI-01, UI-02, UI-03, UI-05 | gris 500 pour le texte ; champs nommés ; `id` uniques ; couleurs d'état hors du texte |
| 3 | UI-07, UI-08, UI-10 | messages de l'import en français ; pages d'erreur HTML pour les formulaires ; niveaux de titre |
| 4 | UI-11, UI-12 | index du texte plus rapide ; plus de texte sous 12 px, longueur de ligne |

Chaque lot suit le même chemin :
1. ses tests ;
2. son commit de code, qui cite IHM-1 ;
3. la mise à jour de la fiche et de l'audit (✅ sur les constats clos) ;
4. une passe de QA.

Le test e2e du balayage grandit d'un lot à l'autre.

## 6. Questions laissées aux lots

- **Lot 3, erreurs** : une page d'erreur HTML pour une requête de navigateur, et le JSON
  conservé pour l'API (`/api/…`) et HTMX. Le critère exact (en-tête `Accept`, chemin,
  `HX-Request`) se tranche dans le lot, dans le respect des règles d'écriture de
  l'interface (`refondation.md` § 5).
- **Lot 4, index du texte** : mesurer d'abord où partent les 3,2 s (requêtes ou rendu)
  avant de choisir entre pagination, regroupement et requêtes plus serrées.
