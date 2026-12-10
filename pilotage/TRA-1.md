---
chantier: TRA-1
statut: à venir
---

# TRA-1 — texte, index et annotation

**Point de départ** — `docs/developpeurs/texte-index-annotation.md` (orientations du
2026-12-10) et refondation § 6. But : rendre les collections lisibles, cherchables et
annotables. Texte océrisé indexé, index de personnes à plusieurs échelles, commentaires
sur des zones et des passages. Le mode transcription (modèle BéDéditeur) en est une
partie.

## Reste

### Cadrage
- [ ] Une note de cadrage dans `docs/developpeurs/` fixe le modèle de données avant tout
  code : texte par image et sa source, personne, variante, pièce, emplacement,
  participation, ancrage des commentaires sur un passage
- [ ] Les pseudonymes sont tranchés (variante, ou personne liée ; cas du pseudonyme
  collectif)
- [ ] Annotorious 2.7 ou 3 est tranché avant d'étendre les zones
- [ ] Les moteurs génériques à évaluer en plus d'EasyOCR sont choisis, avec leur
  licence

### Texte
- [ ] Le texte d'une image entre dans la recherche ; un résultat donne un extrait et
  ouvre la bonne image (test)
- [ ] Le texte reconnu pré-remplit sans jamais écraser une saisie humaine (test)

### Index de personnes
- [ ] Une pièce sur quatre images apparaît une seule fois sur la page de la personne
  (test)
- [ ] L'index d'une revue et celui d'un fonds se calculent en remontant les collections,
  sans saisie supplémentaire (test)
- [ ] Les créateurs Nakala d'un item rapatrié sont proposés, jamais écrits d'office

### Règles reprises de BéDéditeur
- [ ] Les zones sont stockées en pixels du master
- [ ] Sans l'extra `[ocr]`, l'application tourne et les routes de reconnaissance
  répondent 503
- [ ] Deux inférences ne tournent jamais en même temps (verrou, test)

## Contexte

Recadré le 2026-12-10 (était « mode transcription »). Dépend d'ORG-1 : les échelles de
l'index remontent l'arbre des collections. Tout appartient à la couche ColleC
(`structure-projet.md` § 6), donc marche aussi sur les fonds d'autres déposants. Le mode
transcription est un îlot JavaScript : une page dédiée qui échange du JSON, pas des
fragments HTMX. Gestion mémoire des modèles : voir `BD_ditor/pipeline/modeles.py` (deux
plantages par manque de mémoire en production avant d'y arriver).
