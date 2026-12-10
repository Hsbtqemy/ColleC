---
chantier: REF-5
statut: à venir
---

# REF-5 — CSS simple à la place de Tailwind

**Point de départ** — 1 511 attributs `style="…"` contre 1 113 `class=` dans les
gabarits (mesure du 2026-12-10) ; `output.css` 29 Ko ; les variables CSS existent déjà
dans `input.css` (lot B-hyg-1).

## Reste

### Sortie de Tailwind
- [ ] `tailwindcss` n'est plus dans `package.json` ; la feuille servie est écrite à la
  main avec des variables CSS
- [ ] L'interface se sert sans aucune étape de build Node

### Styles en ligne
- [ ] Un test compte les attributs `style=` des gabarits et échoue si le compte
  remonte
- [ ] Les styles en ligne restants ne portent que des valeurs calculées (largeurs de
  barres, positions)

## Contexte

Se mène page par page, en parallèle de la suite une fois REF-3 fait. Le test de
comptage pose la cliquet dès la première page convertie.
