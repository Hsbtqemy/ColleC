# CLAUDE.md

Guide de travail pour Claude Code (et tout contributeur) dans ce dépôt. Il dit
comment travailler ici ; le pourquoi et le détail vivent dans `docs/`.

L'ancienne version (3 160 lignes : historique des versions, détails d'implémentation,
décisions) reste lisible au tag `avant-refondation` (commit `c3c54e1`) :
`git show c3c54e1:CLAUDE.md`. Ses décisions d'architecture ont été déplacées dans
[`docs/developpeurs/decisions.md`](docs/developpeurs/decisions.md).

## Langue

Tout le projet est en **français** : commentaires, docstrings, noms métier (cote, item,
racine), UI, messages d'erreur, commits, docs. Anglais toléré pour la technique bas
niveau (session, hash, path).

## ColleC en bref

Outil pour **créer, organiser, décrire et consulter** des fonds numérisés (modèle
Fonds / Collection / Item / Fichier), **à côté de Nakala, dans les deux sens** : créer
puis déposer, rapatrier puis corriger et repousser, ou rapatrier n'importe quel fonds
public pour le consulter. Ensuite : texte, index de personnes et annotation, puis un
site en HTML simple. Usagers : quelques personnes, ouverture progressive. Local d'abord,
compatible avec un hébergement derrière un proxy d'authentification (modèle
BéDéditeur). Concepts : [`docs/guide/concepts.md`](docs/guide/concepts.md).

**Une refondation est en cours** :
[`docs/developpeurs/refondation.md`](docs/developpeurs/refondation.md) (cadrage,
critères de pérennité, séquence des chantiers REF-1 à REF-6, ORG-1, TRA-1, SITE-1). La lire
avant tout chantier structurant ; elle prime sur les notes `*-future.md` plus
anciennes quand elles se contredisent.

BéDéditeur (`C:\Dev\BD_ditor`) est un outil **séparé** : on y reprend des patterns et
de l'infrastructure éprouvés, par copie, jamais par dépendance.

## Pilotage

Le suivi chantier par chantier vit dans `pilotage/`, lu par
[`pilote`](https://github.com/Hsbtqemy/pilote) (`npm run journal` →
`localhost:4125` ; 4123 et 4124 servent d'autres dépôts). Un chantier à venir,
interrompu ou différé a un fichier `pilotage/<CODE>.md` ; une QA visuelle est une passe
rejouable dans `pilotage/qa/<nom>.md`. Contrat des fiches : `pilotage/_TEMPLATE.md`.
`docs/developpeurs/roadmap.md` reste la vue stratégique d'avant la refondation.

IMPORTANT — respecter exactement `## Reste` et les H3 de zone : l'outil ne lit que ces
sections. Une case ailleurs est invisible.

- **Codes `PREFIXE-N`** (`REF-1`, `TRA-1`, `SITE-1`…). L'outil date un chantier en
  cherchant son code dans les sujets de commit.
- **Le commit de code doit CITER le code du chantier**, dans son sujet ou son corps.
  Sans citation : `0 commit`, aucune date, quel que soit le travail fait.
- **Le commit de code d'abord, le commit de fiche ensuite, séparément** : une fiche ne
  peut pas citer le commit qui la met à jour, et les commits qui ne touchent que
  `pilotage/` ou `docs/` sont exclus du datage.
- Fin de session : mettre à jour le `## Reste` du chantier travaillé et son
  `**Arrêté sur**`.
- `statut:` se prend dans `à venir` · `interrompu` · `différé` · `clos` · `livré` ·
  `abandonné`, et rien d'autre. `livré` est démenti par l'écran tant que le dernier
  commit du chantier n'est sur aucune ref d'intégration (`origin/main`, `origin/dev`).
- Une case = **une affirmation vérifiable, avec son attendu**.
- QA visuelle : une passe dans `pilotage/qa/`, jamais dans le fil de conversation.
  **Ne jamais cocher soi-même une case d'une passe de QA.** Ne pas écrire `derniere:`.
- Pas de fiche pour un finding traité en un seul commit.
- Avant de clore une session : `npm run verifier` (code de retour non nul = l'outil
  lira mal le dossier). L'avertissement « `audit:` manquant » est attendu sur toutes
  les fiches actuelles : aucune ne vient d'un audit. `audit:` ne se met que sur une
  fiche qui en vient réellement.
- Avant un chantier structurant (mode transcription, site) : une **note de cadrage**
  dans `docs/developpeurs/`, avant tout code.

## Garde-fous

- **Nakala** : le `config_local.yaml` du poste peut pointer sur la **production**
  (`api.nakala.fr`) — dépôts et publications y sont réels et irréversibles. Les
  commandes d'écriture sont en dry-run par défaut ; ne jamais lever le dry-run sans
  intention explicite de l'utilisateur. Les tests et sondes visent `apitest.nakala.fr`.
- **Identifiants** (Nakala, ShareDocs) : jamais sur disque, jamais en config, jamais
  dans les logs ni renvoyés au client.
- **Licence MIT.** Pas de dépendance dont la licence s'imposerait au projet (GPL,
  AGPL) ; PyMuPDF (AGPL) a été retiré pour cette raison (REF-2). Pas de code copié
  depuis une source à licence incompatible (ex. scripts MSHB en CC BY-NC-SA) :
  réimplémenter à partir des faits.
- **Nouvelle dépendance** : la justifier dans le message de commit et la documenter.

## Principes directeurs

Ces principes doivent guider toutes les décisions de conception et de
code. Si une demande les contredit, signaler avant d'exécuter.

1. **La base locale est la source de vérité pendant le travail.** Les
   tableurs Excel et les arborescences de fichiers sont des
   formats d'entrée (import) et de sortie (export), pas la vérité
   courante.

2. **Les données doivent pouvoir sortir de l'outil à tout moment.**
   Exports CSV/Excel et JSON/XML (Dublin Core) sont des fonctions de
   premier ordre. L'utilisateur ne doit jamais se sentir prisonnier.

3. **Ne jamais modifier un fichier utilisateur sans aperçu préalable.**
   Tout renommage, déplacement, écrasement passe par un mode
   « simulation » affichant le diff avant exécution.

4. **Journaliser toutes les opérations destructives.** Renommage,
   déplacement, suppression : table `OperationFichier` avec batch_id
   permettant l'annulation d'un lot.

5. **Portabilité Windows + macOS.** Jamais de chemin absolu stocké en
   base. Jamais de concaténation de chemin par chaîne. Toujours
   `pathlib.Path`. Normalisation Unicode NFC systématique pour les noms
   de fichiers.

6. **La complexité s'ajoute, ne se présume pas.** V1 minimale et
   utilisable avant toute extension. Pas de sur-ingénierie.

7. **Tests d'abord sur les zones à risque.** Importers, renamer,
   rapprochement fichiers / base : tests écrits avant implémentation.

8. **Autonomie des items.** Chaque item stocke ses métadonnées de
   manière complète et autonome. Même si certains champs (responsable
   scientifique, éditeur, auteur de la notice) ont la même valeur pour
   tous les items d'une collection, cette valeur est stockée sur chaque
   item, sans factorisation ni résolution dynamique.

   Justifications :
   - Traçabilité : chaque notice est auto-suffisante, lisible et
     exportable sans contexte.
   - Évolution : un item peut diverger d'un défaut collection sans
     casser la structure.
   - Export propre : les exports Dublin Core et Nakala reflètent ce
     qui est en base.

   Conséquence sur les profils d'import : une clé
   `valeurs_par_defaut` sera prévue pour la commodité de saisie, mais
   elle écrit les valeurs sur chaque item individuellement.

9. **La structure s'adapte au chantier.** Les champs personnalisés
   et les vocabulaires contrôlés ne sont pas figés dans le code. Ils
   se créent, se renomment, se déprécient au fil du travail, via
   l'interface et via des opérations tracées.

---


## Commandes

```bash
uv sync --all-extras                 # environnement complet (sans --all-extras, pytest/ruff/mkdocs sautent)
uv run pytest -q                     # ~2150 tests, ~11 min ; -m integration = apitest Nakala, opt-in
uv run pytest -m e2e                 # navigateur (Playwright) ; une fois : uv run playwright install chromium --only-shell
uv run ruff check . && uv run ruff format .
uv run mkdocs build --strict         # la doc doit construire sans avertissement
uv run alembic upgrade head

npm run build:css                    # Tailwind → output.css, versionné : à relancer et committer après un changement de classes
npm run vendor                       # mise à jour d'un vendor JS (après npm install <paquet>@<version>) ; vendor/ est versionné
npm run journal                      # journal pilote sur localhost:4125
npm run verifier                     # contrôle du dossier pilotage/

uv run archives-tool demo init       # base de démo (data/demo.db)
ARCHIVES_DB=data/demo.db uv run uvicorn archives_tool.api.main:app --reload --port 8001
uv run archives-tool --help          # CLI ; écritures en dry-run par défaut
```

Le port 8001 : 8000 est pris par un autre projet sur ce poste. Référence de la CLI :
[`docs/guide/cli/`](docs/guide/cli/index.md).

## Conventions de code

- **Typage statique** partout, `from __future__ import annotations` en tête.
- **Fonctions courtes**, une responsabilité ; au-delà de 40 lignes, se poser la question.
- **Pas de logique métier dans les routes** : elles délèguent à `api/services/`.
- **Pas de SQL brut** sauf cas justifié (FTS5) ; SQLAlchemy ORM ou Core.
- **Chemins** : `pathlib.Path`, jamais de concaténation ; NFC avant comparaison ;
  en base, toujours `(racine, chemin_relatif)` validé par
  `files/paths.valider_chemin_relatif`.
- **UTF-8 explicite** en lecture/écriture.
- **Migrations** : idempotentes, avec un `downgrade` fonctionnel ; encadrer par
  `alembic/helpers.py` (`drop_fts_triggers` / `create_fts_triggers`) toute migration
  qui reconstruit `item`, `fonds` ou `collection`.
- **Interface** : rendu serveur Jinja + HTMX ; règles d'écriture (URL = ressource,
  codes HTTP vrais, fragments d'erreur, pas de script ni de handler en ligne) dans
  [`refondation.md` § 5](docs/developpeurs/refondation.md).
- **Tests** : pytest avec fixtures ; tests d'abord sur les zones à risque (importers,
  renamer, rapprochement fichiers/base, écritures Nakala) ; portabilité des chemins
  Windows + POSIX.
- **Commits** : Conventional Commits en français, avec le code du chantier.

## Où trouver quoi

| Sujet | Document |
|---|---|
| Architecture, modèle, services, tests, composants UI | `docs/developpeurs/{architecture,modele,services,tests,composants-ui}.md` |
| Décisions d'architecture (instance = base, tâches de fond, chemins, Nakala…) | `docs/developpeurs/decisions.md` |
| Historique livré, version par version | `docs/annexes/changelog.md` |
| Comportement réel de l'API Nakala | `docs/developpeurs/nakala-savoir-api.md` |
| Dépôt et round-trip Nakala | `docs/developpeurs/nakala-depot-future.md` |
| Déploiement, identité (avant refondation) | `docs/developpeurs/deploiement-future.md` |
| Notes d'orientation (`*-future.md`) | `docs/developpeurs/` — antérieures à la refondation |
| Schéma, profils d'import, exports, contrôles | `docs/reference/` |

Les notes de `docs/developpeurs/` qui ne sont pas des pages du site sont listées dans
`exclude_docs` de `mkdocs.yml` : en ajouter une, c'est l'y ajouter aussi.

## Façon de travailler

- **Proposer les décisions structurantes avant de coder.** Si une question n'est pas
  tranchée dans `docs/`, la poser.
- Signaler toute demande qui contredit un principe directeur avant de l'exécuter.
- Une décision structurante prise s'écrit dans `docs/` (note du chantier ou
  `decisions.md`), **pas** dans ce fichier, qui reste un guide.
- En cas de doute sur la portabilité Windows / macOS : le signaler et proposer un test.
