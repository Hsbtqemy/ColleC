---
chantier: REF-4
statut: interrompu
---

# REF-4 — migration de départ, élagage, découpage

**Arrêté sur** — lot 2, élagage (`f091b52`, 14 décembre) : décisions écrites
dans `refondation.md` § 4 ; tout est gardé sauf `profil_import` et
`fichier.dzi_chemin` (migration de départ amendée, bases recréées) ; test des
gabarits atteignables ; fichiers périmés de la racine retirés. Suite 2222, e2e 30.
Reste le découpage. Lot 1, schéma : `30acd23`.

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
- [x] Le renommage transactionnel est gardé ou retiré, décision écrite avec son usage
  réel
- [x] Les dérivés locaux sont gardés ou retirés, décision écrite
- [x] Le générateur de base de démo est gardé ou retiré, décision écrite
- [x] Les profils d'import YAML sont gardés ou retirés face à l'assistant web,
  décision écrite
- [x] Les contrôles QA sont gardés, réduits ou retirés, décision écrite
- [x] Aucun gabarit n'est sans route qui le rend (test)

### Découpage
- [ ] La CLI est un paquet, un module par sous-commande ; aucun module ne dépasse
  1 000 lignes
- [ ] Les routes et `api/services/dashboard.py` sont regroupés par domaine
- [ ] La suite entière passe après chaque étape du découpage

## Contexte

Critère d'élagage, corrigé avec Hugo le 11 décembre : sort du code ce qu'aucun usage
visé n'appelle, ce qui fait doublon, et le code qu'aucun chemin n'atteint (il reste
dans git, au tag `avant-refondation`). L'usage passé ne départage rien : ColleC n'a
pas encore servi en vrai. Décisions par candidat : `refondation.md` § 4. Le
renommage est gardé parce qu'on doit pouvoir choisir de renommer ou non ; pour la
même raison, la voie YAML (`profil init/analyser`, `importer`) reste à côté de
l'assistant web. La veille du journal surveille `cli.py` jusqu'au découpage.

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
