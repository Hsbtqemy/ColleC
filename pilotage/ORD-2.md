---
chantier: ORD-2
statut: à venir
---

# ORD-2 — ordre et nommage

**Point de départ** — retour de la passe de QA d'ORD-1, le 2026-12-18. ORD-1 ne range
les pages que lorsque sa règle trouve un écart (numéros à la fin des noms d'images) ; il
n'y a pas de tri à la main. Or l'ordre sert aussi à renommer les fichiers et à attribuer
des cotes sur tout un corpus, et cet ordre doit pouvoir se choisir. Rien n'est encore
cadré.

## Reste

### Cadrage
- [ ] Une note de cadrage dans `docs/developpeurs/` tranche, avant tout code, trois
  questions : peut-on changer la cote d'un item existant (aujourd'hui « identifiant
  stable »), et que devient alors un item déposé sur Nakala ; l'ordre des items d'un
  corpus est-il gardé en base ou calculé selon un critère ; le renommage passe-t-il dans
  l'interface web
- [ ] La note dit, pour chaque usage (lecture, renommage, attribution de cotes, push
  Nakala), quel ordre il lit et d'où vient cet ordre

### Pages d'un item
- [ ] Les pages d'un item se rangent à la main (glisser une page) depuis son aperçu
  d'ordre, en un lot annulable comme ceux d'ORD-1 (test)
- [ ] Le modèle de nom du renommeur a une variable de rang parmi les pages : sur le
  n° 57 de Por Favor remis en ordre, la couverture reçoit 1, et non 3, son `{ordre}`
  (test)

### Items d'un corpus
- [ ] On choisit l'ordre des items d'un fonds ou d'une collection (par critère ou à la
  main) et on le voit en aperçu avant de s'en servir
- [ ] Le renommeur parcourt les items dans l'ordre choisi, et non plus par cote (test)
- [ ] Si la note de cadrage l'autorise : les cotes d'items existants s'attribuent en
  série selon cet ordre (par exemple `PF-1975-057`), avec aperçu, journal et
  annulation par lot (test)

## Contexte

Ce qui existe au 2026-12-18 :

- **Renommeur** (`src/archives_tool/renamer/`, commande `archives-tool renommer`,
  sans interface web) : modèle de nom au format `str.format`, aperçu, exécution,
  annulation par lot, historique. Les items sont parcourus par cote
  (`renamer/plan.py`, `order_by(Item.cote, Fichier.ordre, Fichier.id)`).
- **`{ordre}` compte tous les fichiers**, pas seulement les pages
  (`renamer/template.py`, `_construire_variables`). Sur le n° 57 : 1 tableur, 2 PDF,
  3 à 38 pages, 39 JSON. ORD-1 range les pages parmi les places qu'elles occupent, donc
  après remise en ordre, la couverture est en 3 : un renommage en `…_{ordre:03d}` la
  nommerait `_003`.
- **Cotes** : seule la création en série fabrique des cotes à la chaîne, pour des items
  neufs (`api/services/items.py`, `creer_items_en_serie`, motif `PF-{n:03d}` de n à m).
  La cote d'un item existant n'est pas modifiable (`item_modifier.html` : « La cote ne
  peut pas être modifiée — identifiant stable »). Les cotes de Por Favor, tirées des DOI
  (`PF-d993wy90`), sont l'exemple de corpus qu'on voudrait recoter selon un ordre
  (année, numéro).
- **Ordre des items** : aucun. La table `item_collection` ne garde pas de rang ; les
  listes trient par colonne.

Le lien « Ordre des pages » permanent sur la fiche d'item, d'abord prévu ici, est venu
avec ORD-1 (commit `2441b2e`).

Ce qu'ORD-1 fournit et qui se réutilise : le journal par lot (`lot_ordre`), la marque
`Item.ordre_local_le` (ordre tenu dans ColleC, que la mise à jour depuis Nakala ne défait
pas), l'écriture d'un nouvel ordre (`api/services/ordre_pages.py`, `_ecrire`), le renvoi
de l'ordre au push (`_reordonner_files`). SortableJS (MIT) est déjà dans le dépôt pour le
choix des colonnes : pas de dépendance nouvelle pour glisser des pages.

Principes en jeu : aperçu avant toute écriture et journal des opérations destructives
(principes 3 et 4, que le renommeur respecte déjà) ; la base locale source de vérité
(principe 1) face à une cote qui peut figurer dans un dépôt Nakala.
