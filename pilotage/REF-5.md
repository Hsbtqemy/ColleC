---
chantier: REF-5
statut: livré
---

# REF-5 — CSS simple à la place de Tailwind

**Point de départ** — 1 511 attributs `style="…"` contre 1 113 `class=` dans les
gabarits (mesure du 2026-12-10) ; `output.css` 29 Ko ; les variables CSS existent déjà
dans `input.css` (lot B-hyg-1).

**Arrêté sur** — CSP tranchée et posée (`73bcf31`, 15 décembre) : l'application
envoie elle-même une CSP sans `'unsafe-inline'` ; les 8 derniers `style=` sont
devenus des `<svg>` à attribut `width`/`height` (barres) et des règles par
`data-couleur` (étiquettes) ; le HTML produit en Python (page 423, liens des
citations) n'a plus rien en ligne. Cliquet des `style=` à 0. Décision dans
`composants-ui.md` § Feuille de style et `decisions.md`.
Styles des scripts (`9481555`) : 10
écritures `.style.` restent, toutes calculées (`visionneuse_pdf.js`), sous un
cliquet étendu aux scripts ; la règle `.btn` inemployée est retirée (`052bc8a`).
Lot 5 (`6846789`, `d60cec1`, `1bfd137`, `9366b90`, 15
décembre) : l'administration (référentiels, journal, contrôles, Nakala, assistant
d'import, ShareDocs, enrichissement) ; cliquet des `style=` à 8, toutes des largeurs
ou hauteurs calculées sauf la couleur d'une étiquette, donnée de l'utilisateur
(décision du lot 4). Le message de `1bfd137` annonce « 299 -> 118 » : le compte réel
était 126. Corrigé au passage : les champs « Créer… » de ShareDocs restaient
affichés malgré `hidden`. Lot 4 (`e5b9c0b`, `cd46b9c`, `908805f`) : fiche item,
visionneuse de catalogage, formulaires d'édition. Lot 3 (`ac564a1`, `cea8346`,
`e45f8d4`) : pages de lecture. Lot 2 (`8a3576f`) : échelle harmonisée et page de
lecture d'un item. Lot 1 (`4ed245f`) : `collec.css` remplace Tailwind.
Suite : rien dans REF-5. Une `frame-ancestors` (anti-clickjacking) n'a pas été
ajoutée à la politique : à décider avec l'hébergement (REF-6).

## Reste

### Sortie de Tailwind
- [x] `tailwindcss` n'est plus dans `package.json` ; la feuille servie est écrite à la
  main avec des variables CSS
- [x] L'interface se sert sans aucune étape de build Node

### Styles en ligne
- [x] Un test compte les attributs `style=` des gabarits et échoue si le compte
  remonte
- [x] Les styles en ligne restants des gabarits ne portent que des valeurs calculées
  (largeurs et hauteurs de barres) ou la couleur d'une étiquette choisie par
  l'utilisateur : 8 `style=`, cliquet à 8 (puis 0 avec la CSP)
- [x] Les scripts n'écrivent plus de style que pour des valeurs calculées : aucun
  `.style.` de `static/js/` ne pose une couleur, une marge ou un `display`
- [x] La question CSP est tranchée : `composants-ui.md` dit si l'on garde
  `style-src 'unsafe-inline'` ou comment les valeurs calculées s'en passent
- [x] L'application pose une CSP sans `'unsafe-inline'` : `tests/test_csp.py`, et
  `tests/e2e/test_e2e_regles.py` charge 16 pages sous la politique de l'application
  sans violation

## Contexte

Se mène page par page, en parallèle de la suite une fois REF-3 fait. Le test de
comptage pose la cliquet dès la première page convertie.

Cadrage (14 décembre) dans `docs/developpeurs/composants-ui.md` § Feuille de style.
Décisions avec Hugo : sortir de Tailwind d'abord (lot 1 : `collec.css` écrite à la
main, rendu identique vérifié par comparaison des styles calculés), puis convertir
les styles en ligne page par page en harmonisant les valeurs sur une petite échelle
(petits écarts visuels acceptés). Pages de lecture d'abord.
