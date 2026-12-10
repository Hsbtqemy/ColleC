---
chantier: REF-4
statut: à venir
---

# REF-4 — migration de départ, élagage, découpage

**Point de départ** — refondation § 4 « Retirer » et « Découper ». `cli.py` :
4 300 lignes ; `api/` : 23 000 lignes ; 29 migrations Alembic.

## Reste

### Migrations
- [ ] Une seule migration de départ crée le schéma complet (FTS5 et triggers compris)
  et remplace les 29 existantes
- [ ] Une base neuve créée par la migration et une base créée par
  `Base.metadata.create_all` ont le même schéma (test)
- [ ] `Collection.parent_id` existe : parent facultatif, du même fonds, sans cycle
  (test), selon `docs/developpeurs/structure-projet.md`
- [ ] Les colonnes de collection retirées par `structure-projet.md` § 3 n'existent
  plus dans le schéma, ni `doi_collection_nakala_parent`

### Élagage
- [ ] Le renommage transactionnel est gardé ou retiré, décision écrite avec son usage
  réel
- [ ] Les dérivés locaux sont gardés ou retirés, décision écrite
- [ ] Le générateur de base de démo est gardé ou retiré, décision écrite
- [ ] Les profils d'import YAML sont gardés ou retirés face à l'assistant web,
  décision écrite
- [ ] Les contrôles QA sont gardés, réduits ou retirés, décision écrite
- [ ] Aucun gabarit n'est sans route qui le rend (test)

### Découpage
- [ ] La CLI est un paquet, un module par sous-commande ; aucun module ne dépasse
  1 000 lignes
- [ ] Les routes et `api/services/dashboard.py` sont regroupés par domaine
- [ ] La suite entière passe après chaque étape du découpage

## Contexte

Critère d'élagage : une fonction que ni la finalité (1) ni la (2) n'appellent, et qui
n'a pas servi sur une donnée réelle, sort du code (elle reste dans git, au tag
`avant-refondation`). Chaque candidat se discute avec son usage réel ; aucune décision
n'est prise d'avance. La veille du journal surveille `cli.py` jusque-là.
