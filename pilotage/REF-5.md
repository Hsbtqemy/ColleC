---
chantier: REF-5
statut: à venir
---

# REF-5 — CSS simple à la place de Tailwind

**Point de départ** — 1 511 attributs `style="…"` contre 1 113 `class=` dans les
gabarits (mesure du 2026-12-10) ; `output.css` 29 Ko ; les variables CSS existent déjà
dans `input.css` (lot B-hyg-1).

**Arrêté sur** — lot 1 fait (`4ed245f`, 14 décembre) : `collec.css` écrite à la
main remplace Tailwind, rendu identique vérifié ; cliquet des `style=` posé à 1 488
(relevé du 14 décembre, hors commentaires Jinja). Suite : présenter l'échelle
harmonisée (tailles de texte, gris, arrondis, espacements) avant de convertir les
pages de lecture.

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
