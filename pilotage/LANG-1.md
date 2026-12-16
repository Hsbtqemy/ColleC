---
chantier: LANG-1
statut: à venir
---

# LANG-1 — titres et descriptions multilingues

**Point de départ** — décision du 2026-12-15 (`structure-projet.md` § 8) : toutes les
langues d'un titre et d'une description sont gardées, affichées, **modifiables** et
repoussées sans perte. Sortie d'ORG-1 le 2026-12-16 pour en faire un chantier à part :
c'est la décision la plus lourde (formulaires, recherche, exports). Aujourd'hui ColleC ne
garde qu'une langue par champ.

## Reste

### Cadrage
- [ ] Le modèle est écrit avant tout code (`structure-projet.md` ou une note dédiée) :
  où vivent les langues d'un titre et d'une description (item, collection, fonds), celle
  qui s'affiche par défaut, ce que devient un littéral sans `lang`
- [ ] Une sonde sur apitest relève la forme des metas lues et renvoyées : titre en deux
  langues, description sans `lang`, ordre des littéraux après une mise à jour

### Lecture
- [ ] Le rapatriement et la mise à jour gardent toutes les langues d'un titre et d'une
  description (test : titre espagnol et description française de Por Favor, rien perdu)

### Interface
- [ ] Les pages item, collection et fonds affichent toutes les langues, et chacune se
  modifie, s'ajoute et se retire (tests web)

### Écriture
- [ ] Le dépôt et le push renvoient toutes les langues sans perte (test aller-retour sur
  un titre en deux langues ; une mise à jour juste après ne trouve aucune différence)

### Recherche et exports
- [ ] La recherche trouve un item par un titre dans n'importe quelle langue, et les
  exports CSV, Dublin Core et Nakala portent toutes les langues (tests)

## Contexte

État au 16 décembre. Lecture : `titre_collection_nakala` et
`description_collection_nakala` (`api/services/nakala.py`) prennent la première valeur ;
`_pick_label` (`external/nakala/mapper.py`) préfère `fr`, sinon la première. Dépôt :
`nakala_depot.py` émet un seul littéral par champ, avec la langue de `Item.langue`
convertie en RFC 5646 (`langue_vers_nakala`). `metadonnees.langues` ne garde que les codes
de `dcterms:language` quand il y en a plusieurs, pas les littéraux. Forme d'écriture
Nakala : une meta par littéral `{value, lang}` (`nakala-savoir-api.md` § 11).

Cas de départ : Por Favor (titre espagnol, description française). Les autres champs
multilingues de Nakala (sujets, couverture, une quinzaine de DC qualifiés) sont à
trancher au cadrage : même traitement, ou plus tard.

Dépend d'ORG-1 (livré). Place dans l'ordre des chantiers à décider.
