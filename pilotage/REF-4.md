---
chantier: REF-4
statut: interrompu
---

# REF-4 — migration de départ, élagage, découpage

**Arrêté sur** — lot 1, schéma (`30acd23`, 11 décembre) : une seule migration de
départ, `Collection.parent_id` et ses règles, colonnes de périodique retirées de la
collection et du fonds, base d'avant refusée avec un message. Suite 2221, e2e 30.
Restent l'élagage (une décision par candidat) et le découpage.

## Reste

### Migrations
- [x] Une seule migration de départ crée le schéma complet (FTS5 et triggers compris)
  et remplace les 29 existantes
- [x] Une base neuve créée par la migration et une base créée par
  `Base.metadata.create_all` ont le même schéma (test)
- [x] `Collection.parent_id` existe : parent facultatif, du même fonds, sans cycle
  (test), selon `docs/developpeurs/structure-projet.md`
- [x] Les colonnes de collection retirées par `structure-projet.md` § 3 n'existent
  plus dans le schéma, ni `doi_collection_nakala_parent`
- [x] Les colonnes de périodique du fonds (`editeur`, `lieu_edition`, `periodicite`,
  `issn`) n'existent plus
- [x] Une base d'avant la refondation est refusée par l'application et la CLI, avec
  un message qui dit quoi faire (test)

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

Lot 1 (11 décembre). Décisions prises avec Hugo, écrites dans
`structure-projet.md` § 3 et § 7 : colonnes de périodique du fonds retirées ;
suppression d'un parent refusée tant qu'il a des enfants ; la miroir n'est ni parent
ni enfant ; bases d'avant non migrées. `data/archives.db` (un rapatriement de
716dhx95, 178 items, sans saisie locale) est mise de côté en
`data/archives_avant_refondation.db` ; une `archives.db` neuve et vide a été créée
par la migration ; 716dhx95 est à re-rapatrier. `demo.db` régénérée.

Le choix du parent dans l'interface, les comptes par arbre et l'appartenance calculée
aux ancêtres relèvent d'ORG-1 : REF-4 ne pose que le schéma et
`collections.definir_parent`. La migration de départ est figée (copie du SQL FTS) ;
`tests/test_migration.py` garde la parité.
