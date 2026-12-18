# Audit de l'interface — 2026-12-18

Audit technique de toutes les pages web de ColleC, fait avec la skill `impeccable`
(commande `audit`). Chantier qui en découle : `pilotage/IHM-1.md`. Un constat est clos
quand sa pastille est remplacée par ✅.

**Périmètre.** 43 pages rendues (40 des 53 gabarits de `templates/pages/`, plus les
fragments de liseuse et d'historique). Rendu sur une copie de la base d'essai Por Favor,
avec une collection libre et une session d'import créées pour l'occasion. Mesures :
- détecteur impeccable sur les pages rendues (149 relevés) et sur les fichiers
  (gabarits, CSS) ;
- balayage Chromium (Playwright) : structure, libellés, focus clavier (4 tabulations
  par page), débordement à 400 px, console.

**Non rendus**, faute d'appel Nakala ou d'identifiants ShareDocs : les 9 aperçus Nakala,
les 2 pages d'import ShareDocs, `collection_champ_modifier` et `item_index_zone`. Ils
n'ont eu que l'analyse de fichiers, qui n'y relève rien.

## Note

| Dimension | Note | Constat clé |
|---|---|---|
| Accessibilité | 2/4 | gris 400 à 2,5:1 partout ; champs sans nom sur 12 pages ; en-tête sans reflow |
| Performance | 3/4 | serveur sous 0,4 s, sauf l'index du texte (3,2 s, 7 565 nœuds) |
| Thème | 3/4 | 1 607 `var(--…)` pour 18 couleurs en dur ; les classes de gris renvoient aux variables |
| Écrans étroits | 2/4 | en-tête à 968 px de large sur toutes les pages ; 6 tableaux sans défilement |
| Cohérence | 3/4 | système propre et français ; un message anglais ; erreurs de formulaire en JSON |
| **Total** | **13/20** | **Acceptable** |

Pastilles : 🟠 P1 (bloque un usage ou enfreint WCAG AA), 🟡 P2 (gêne, contournable),
🟢 P3 (finition). Aucun P0.

## Constats

| Code | Sév. | Constat | Preuve |
|---|---|---|---|
| UI-01 | 🟠 | Texte en gris 400 (#9ca3af) à 2,5:1 sur blanc, sous le seuil de 4,5:1 (WCAG 1.4.3) | 32 `text-gray-400` dans les gabarits ; `h2.surtitre`, `span.phase-chantier`, `div.tableau-sous-ligne` ; texte indicatif de la recherche globale sur 41 pages (la phrase de garantie de l'aperçu d'ordre des pages, `ordre_pages_apercu.html:28`, corrigée le 2026-12-18 avec ORD-1) |
| UI-02 | 🟠 | Champs sans nom accessible (WCAG 1.3.1, 4.1.2) | `items_picker.html:87` (une case par ligne) ; filtres d'année à simple texte indicatif (`panneau_filtres.html:62`, `recherche.html:233`) ; `select_colonne` de `import_etape_mapping_simple.html` ; fichier et feuille de l'étape tableur ; étape fichiers ; zone de texte de la visionneuse ; champs désactivés (cote, fonds, année) des formulaires de modification |
| UI-03 | 🟠 | `id` en double : les libellés du second formulaire désignent les champs du premier | `/vocabulaires/{id}` : `_champ_form.html` rendu deux fois, `champ-code`, `champ-libelle`, `champ-description_interne` |
| UI-04 | ✅ | En-tête sans reflow : défilement horizontal à 400 et 320 px sur toutes les pages (WCAG 1.4.10) | `base.html`, barre de boutons : largeur de défilement 968 px (1 114 sur les pages de fonds et d'item). Clos avec IHM-1 lot 1 : menu « Menu » sous 1 280 px, test `tests/e2e/test_e2e_entete.py` |
| UI-05 | 🟡 | Couleurs d'état prises pour du texte | `--state-info` #378ADD à 3,6:1 (liens d'aide des étiquettes), `--state-ok` #639922 à 3,4:1, #c9ccd3 à 1,6:1 ; les jetons `--info-texte`, `--succes-texte` existent |
| UI-06 | 🟡 | Tableaux et barres qui débordent à 400 px | tableaux sans conteneur à défilement : tableau de bord, lots d'index, index du texte, vocabulaires (liste et détail), texte d'un item ; barres d'actions du fonds et de la collection, filtre des personnes, frise des étapes de l'import, barre de la liseuse |
| UI-07 | 🟡 | Message de validation en anglais | étape « fonds » de l'import soumise vide : « Field required » sous la cote et le titre (`import_web.py:369` reprend `err["msg"]` de pydantic) ; les autres formulaires disent « La cote est obligatoire. » |
| UI-08 | 🟡 | Erreur d'un POST de formulaire affichée en JSON brut | annulation d'un lot d'ordre ou d'index déjà annulé (409) ou introuvable (404) : `{"detail": …}` (`ordre_pages.py`, `index_personnes.py`) |
| UI-09 | ✅ | « Annuler » d'ORD-1 sans `data-envoi-unique` : un double clic mène au JSON de UI-08 | `ordre_pages_apercu.html:37` et `:116` ; `index_lots.html:30` porte l'attribut. Corrigé le 2026-12-18 avec ORD-1 (test `test_annuler_part_une_fois_et_la_garantie_se_lit`) |
| UI-10 | 🟡 | Niveaux de titre sautés (WCAG 1.3.1) | collection (h1 → h3 « Période »), liseuse et visionneuse (h1 → h3 « Sur cette image », « Fichiers ») |
| UI-11 | 🟡 | Index du texte lent | `/index/texte?fonds=PF` : 3,2 s et 7 565 nœuds pour 178 items |
| UI-12 | 🟢 | Texte de 11 px et lignes trop longues | 11 px : surtitres de synthèse, pastille d'embargo, aides (4 pages) ; introductions de 100 à 190 caractères par ligne (9 pages) |

## Motifs d'ensemble

- **Classes de couleur et variables** : les classes `text-gray-*` (374 emplois) sont des
  raccourcis écrits à la main dans `collec.css`, qui renvoient aux variables `--gris-*`.
  Il n'y a qu'une source de couleurs. *Corrigé le 2026-12-18 : l'audit y voyait à tort
  deux vocabulaires parallèles (`interface-cadrage.md` § 1).*
- **Jetons d'état** (`--state-*`, prévus pour les points et les pastilles) repris
  comme couleur de texte (UI-05).
- **Libellés posés au-dessus d'un champ** sans `for`/`id` ni `aria-labelledby` (UI-02).

## Faux positifs écartés

- « Contenu caché au repos » sur la visionneuse : panneaux repliés (`details`).
- « Texte collé au bord » sur l'historique et la visionneuse de la liseuse : fragments
  HTMX rendus seuls, sans la page qui les accueille.
- « Abus de tirets cadratins » sur l'index d'un item : le tiret y marque une valeur
  absente.

## Ce qui marche

- `lang="fr"`, un seul `h1` et un repère `main` sur chaque page ; aucune image sans
  `alt`.
- Focus clavier visible partout où il a été testé (43 pages, aucun cas invisible) ;
  une seule suppression d'`outline` dans le CSS, compensée par un changement de fond.
- Aucune erreur de console ni violation de CSP sur les 43 pages ; tout fonctionne sans
  script propre.
- Serveur rapide : moins de 0,4 s par page, hors index du texte.
- Messages d'erreur de formulaire en français et rattachés à leur champ (hors import).
- Aperçu avant écriture et double envoi bloqué sur les actions de masse.

## Rejouer l'audit

Le serveur sur une copie de base d'essai, puis le détecteur sur les pages rendues :

```bash
~/.claude/skills/impeccable/scripts/impeccable detect --json http://127.0.0.1:<port>/<page> …
```

Le balayage Playwright (structure, libellés, focus, débordement) n'est pas versionné ;
le refaire fait partie d'IHM-1.
