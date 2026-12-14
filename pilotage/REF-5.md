---
chantier: REF-5
statut: à venir
---

# REF-5 — CSS simple à la place de Tailwind

**Point de départ** — 1 511 attributs `style="…"` contre 1 113 `class=` dans les
gabarits (mesure du 2026-12-10) ; `output.css` 29 Ko ; les variables CSS existent déjà
dans `input.css` (lot B-hyg-1).

**Arrêté sur** — lot 3 fait (`ac564a1`, `cea8346`, `e45f8d4`, 14 décembre) : pages
de lecture converties — fonds, collection et synthèses, tableaux, filtres, colonnes,
recherche, tableau de bord, liste des fonds ; cliquet des `style=` à 1 037. Lot 2
(`8a3576f`) : échelle harmonisée et page de lecture d'un item. Lot 1 (`4ed245f`) :
`collec.css` remplace Tailwind. Suite : la fiche item et les pages d'édition, puis
l'administration ; les styles écrits en JavaScript (visionneuse image, annotations) ;
`.btn` à fondre dans `.bouton`.

## Reste

### Sortie de Tailwind
- [x] `tailwindcss` n'est plus dans `package.json` ; la feuille servie est écrite à la
  main avec des variables CSS
- [x] L'interface se sert sans aucune étape de build Node

### Styles en ligne
- [x] Un test compte les attributs `style=` des gabarits et échoue si le compte
  remonte
- [ ] Les styles en ligne restants ne portent que des valeurs calculées (largeurs de
  barres, positions)

## Contexte

Se mène page par page, en parallèle de la suite une fois REF-3 fait. Le test de
comptage pose la cliquet dès la première page convertie.

Cadrage (14 décembre) dans `docs/developpeurs/composants-ui.md` § Feuille de style.
Décisions avec Hugo : sortir de Tailwind d'abord (lot 1 : `collec.css` écrite à la
main, rendu identique vérifié par comparaison des styles calculés), puis convertir
les styles en ligne page par page en harmonisant les valeurs sur une petite échelle
(petits écarts visuels acceptés). Pages de lecture d'abord.
