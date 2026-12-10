---
chantier: TRA-1
statut: à venir
---

# TRA-1 — mode transcription

**Point de départ** — refondation § 6. Modèle : le mode transcription de BéDéditeur.
Trois sources de texte : couche texte d'un PDF déjà océrisé, moteur générique, saisie
à la main.

## Reste

### Cadrage
- [ ] Une note de cadrage dans `docs/developpeurs/` fixe le modèle de données (zones,
  texte, source, verrou, lien avec `AnnotationRegion` et la recherche plein texte)
  avant tout code
- [ ] Les moteurs génériques à évaluer en plus d'EasyOCR sont choisis, avec leur
  licence

### Règles reprises de BéDéditeur
- [ ] Le texte reconnu pré-remplit sans jamais écraser une saisie humaine (test)
- [ ] Les zones sont stockées en pixels du master
- [ ] Sans l'extra `[ocr]`, l'application tourne et les routes de reconnaissance
  répondent 503
- [ ] Deux inférences ne tournent jamais en même temps (verrou, test)

## Contexte

Dépend de REF-4. Le mode transcription est un îlot JavaScript : une page dédiée qui
échange du JSON, pas des fragments HTMX. Gestion mémoire des modèles : voir
`BD_ditor/pipeline/modeles.py` (deux plantages par manque de mémoire en production
avant d'y arriver).
