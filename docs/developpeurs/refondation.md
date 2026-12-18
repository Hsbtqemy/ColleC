# Refondation de ColleC — note de cadrage

> Ouverte le 2026-12-10 avec Hugo, après cinq mois et demi sans toucher au
> projet (dernier commit le 2026-06-27). **Statut : décisions de cadrage
> prises, chantiers non commencés.** Cette note dit ce qu'on garde, ce qu'on
> retire, ce qu'on remplace, et dans quel ordre. Elle ne remplace pas
> `roadmap.md` (vue stratégique par chantiers) : elle recadre la suite et
> prime sur elle là où elles divergent.

## 1. Pourquoi refonder

**L'état réel, mesuré le 2026-12-10 :**

- ColleC compte ~40 000 lignes de Python, 2 151 tests, 29 migrations,
  87 gabarits. Sa seule base réelle (`data/archives.db`) contient **un fonds
  de test** (Por Favor, 178 items rapatriés de Nakala), aucune annotation,
  aucun utilisateur. Il n'a jamais été déployé. Il a été construit en largeur
  avant d'avoir un usage.
- `CLAUDE.md` pèse 168 Ko (~3 100 lignes, environ 40 000 tokens chargés à
  chaque session) : c'est devenu l'historique des livraisons plutôt qu'un
  guide de travail.
- Pendant ce temps, **BéDéditeur** (`C:\Dev\BD_ditor`, 1 907 commits depuis
  juin) est passé en production avec de vrais utilisateurs. Il a résolu ce
  qui reste devant ColleC : déploiement (Docker, Caddy), authentification
  déléguée à un proxy (Authelia), droits par collection et par projet,
  cycle de vie des moteurs ML, import PDF, exports pour les entrepôts
  (Dublin Core, DataCite, IIIF, PROV-O), pilotage par
  [Pilote](https://github.com/Hsbtqemy/pilote).

On refonde **dans le dépôt actuel**, pas dans un nouveau : le cœur de la
priorité n° 1 (modèle, import, exports, chaîne Nakala validée contre la
production) existe et il est testé ; les tests sont le filet qui permet
d'élaguer et de remplacer sans casser. Un tag `avant-refondation` marque le
point de retour.

## 2. Décisions de cadrage (2026-12-10)

| Question | Décision |
|---|---|
| **Usagers** | Hugo et quelques personnes d'abord ; ouverture progressive si l'outil est opérant et pratique. |
| **Finalités, dans l'ordre** | (1) Créer une collection numérique et ses métadonnées — le cœur. (2) Rendre les collections **lisibles, cherchables et annotables** : texte océrisé, index de personnes, commentaires (voir § 6). (3) Un site dédié à une collection, en HTML simple. |
| **Usages autour de Nakala** (précisé le 2026-12-10) | ColleC travaille **à côté de Nakala, dans les deux sens**. Trois usages de même rang : **créer** en amont puis déposer ; **rapatrier** des données déjà déposées, les modifier, les repousser ; rapatrier **n'importe quel fonds public** (Nakala est un entrepôt public, l'accès se règle donnée par donnée : accessible ou sous embargo) **pour le consulter**, mieux organisé et plus agréable à lire. La consultation est un usage à part entière : les pages de lecture comptent autant que l'édition. Détail : `structure-projet.md` § 6 (deux couches). |
| **NakalUP** (précisé le 2026-12-10) | Outil séparé (`C:\Dev\NakalUP`, application de bureau, site Quarto), pas à jour, **mis de côté** ; Quarto abandonné. Le site de la finalité (3) est du HTML simple produit par ColleC (`sites-statiques-future.md`, révision du 2026-12-10). |
| **Documents** | Génériques : périodiques imprimés, PDF déjà océrisés, photos et iconographie, parfois manuscrits — la diversité de Nakala. Certains arrivent déjà travaillés en amont. **Pas de moteur spécialisé par type de document.** |
| **Hébergement** | Local d'abord, pour le POC. Mais rien qui contredise la structure comptes / service en ligne / hébergement déjà éprouvée par BéDéditeur. |
| **Relation avec BéDéditeur** | **Outils séparés**, usages différents (BéDéditeur : annotation texte-image de BD ; ColleC : collections et métadonnées). ColleC reprend des patterns et de l'infrastructure éprouvés, sans dépendance ni fusion. |

**Ce qui ne change pas** : les neuf principes directeurs de `CLAUDE.md`
(base locale = source de vérité, données toujours exportables, aperçu avant
toute modification de fichier, journalisation des opérations destructives,
portabilité Windows/macOS, complexité ajoutée et non présumée, tests d'abord
sur les zones à risque, autonomie des items, structure qui s'adapte au
chantier) ; le modèle Fonds / Collection / Item / Fichier ; la règle « une
instance = une base = un contexte » ; Nakala comme première classe.

**Une précision au principe 1** (2026-12-10) : pour un fonds rapatrié dont on
n'a pas les droits sur Nakala, la source de vérité des métadonnées et des
fichiers reste **Nakala** (on ne fait que tirer) ; la base locale est la
source de vérité de tout ce que ColleC y ajoute (organisation, texte, index,
annotations). Voir `structure-projet.md` § 6.

## 3. Critères de pérennité

Chaque choix de cette note se juge sur trois axes :

- **Dépendances** : peu nombreuses, standards, à licence compatible avec un
  service hébergé ; une bibliothèque front tient en un fichier versionné
  dans le dépôt.
- **Économie** : pas d'infrastructure annexe (SQLite, un processus) ; pas
  d'étape de build pour faire tourner l'application ; un contexte de session
  léger pour l'agent.
- **Maintien** : le facteur de bus est d'environ 1 (Hugo + Claude Code).
  Le code et la documentation doivent pouvoir être repris par quelqu'un
  d'autre ; l'état des chantiers vit dans Pilote, les décisions dans
  `docs/`, l'historique dans git et le changelog.

## 4. Garder, retirer, remplacer

### Garder

- Le **modèle de données** et ses invariants, les **services métier**, la
  **CLI** (à découper, voir plus bas).
- Toute la **chaîne Nakala** : lecture, rapatriement, dépôt, round-trip des
  métadonnées, publication, parité vérifiée contre la production.
- L'**ingestion ShareDocs**, les **exports** (Dublin Core, Nakala, xlsx,
  annotations W3C), la **recherche FTS5**, le **journal** des suppressions.
- **FastAPI, Pydantic, SQLAlchemy, Alembic, Jinja, httpx, Pillow, openpyxl,
  Typer, Rich** : standards, durables. BéDéditeur fait ses migrations SQL à la
  main ; ColleC garde un ORM standard, plus facile à reprendre.
- **Jinja + HTMX** pour l'interface (voir § 5).

### Remplacer

| Actuel | Remplacé par | Pourquoi |
|---|---|---|
| **PyMuPDF** (51 Mo, licence **AGPL**) — sert aux seuls dérivés de PDF | **pypdfium2** (rendu) + **pdfplumber** (mots et boîtes) | La clause réseau de l'AGPL gêne dès qu'on héberge. Choix déjà fait et documenté par BéDéditeur (`docs/import-pdf-et-ocr.md`). Le plan OCR « text-first » s'appuyait sur PyMuPDF : il passe sur cette pile. |
| **pandas + numpy** (69 Mo) — utilisés dans un seul fichier (`importers/lecteur_tableur.py`) | **openpyxl** + module **`csv`** standard | ~70 Mo pour lire des tableurs en texte. |
| **htmx 1.9.10** | **htmx 4** | Voir § 5 et l'essai (branche `essai/htmx4`). |
| **Tailwind** (étape de build Node) | **CSS simple** avec variables CSS | Voir § 5. Fait (REF-5) : `static/css/collec.css`, écrite à la main, sans build ; plus aucun style en ligne, CSP stricte posée par l'application. |
| **`inline_edit.js`** (315 lignes qui réimplémentent HTMX) | Éditeur rendu serveur + îlot clavier | Fait (REF-3) pour l'item, la collection et le fonds : 231 → 57 lignes de code JS, ouverture au clavier comprise. |
| **Login maison** prévu pour la V1.0 (cookie HMAC + sélection d'un nom) | **Point d'injection** compatible avec un proxy d'authentification | Voir § 7. N'était pas encore construit. |
| **29 migrations** Alembic | **Une migration de départ** unique | Aucune donnée réelle à préserver : la base Por Favor se re-rapatrie depuis Nakala. |
| **`CLAUDE.md`** de 168 Ko | Guide de travail court ; historique → `docs/annexes/changelog.md` et notes de décision ; état des chantiers → `pilotage/` | Économie de contexte, lisibilité. |
| `vendor/` et `output.css` **exclus de git** | **Versionnés** | Une copie fraîche du dépôt doit tourner sans Node. (`output.css` a disparu avec REF-5 : la feuille n'est plus générée.) Constaté pendant l'essai : changer de branche laissait htmx 4 dans `vendor/` sous des gabarits écrits pour la 1.9. |

### Retirer

**Critère** (corrigé le 2026-12-11) : sort du code ce qu'aucun usage visé
n'appelle, ce qui fait doublon, et le code qu'aucun chemin n'atteint. Ce qui
sort reste dans git, derrière le tag. L'usage passé ne départage rien :
ColleC n'a pas encore servi en vrai, toute trace vide en base le reflète.

Inventaire fait à REF-4 (2026-12-11) :

| Candidat | Usage visé | Décision |
|---|---|---|
| Renommage transactionnel (`renommer`) | Créer puis déposer : des scans nommés par le scanner, à renommer d'après la cote avant le dépôt. Rien pour un fonds rapatrié (ses fichiers sont sur Nakala). | **Gardé.** Le renommage est un choix : on l'applique ou non, avec le gabarit de nom qu'on veut. Son accès depuis l'interface relève du parcours de création. |
| Dérivés locaux (`deriver`) | Créer puis déposer : sans aperçu local, la visionneuse n'affiche rien pour un scan pas encore sur Nakala (`sources_image`). | **Gardés.** La colonne `fichier.dzi_chemin` (tuiles locales), que rien ne remplissait, est **retirée** ; elle reviendra avec une migration si le besoin se présente. |
| Générateur de base de démo (`demo init`) | Aucun usage de l'outil ; c'est le socle des tests (36 fichiers, e2e) et de la doc de premiers pas. | **Gardé.** |
| Profils d'import YAML face à l'assistant web | Deux façons d'importer, au choix : l'assistant web, ou un profil YAML versionnable et rejouable (`importer`), que `profil init` / `profil analyser` amorcent. Le schéma `Profil` est le contrat commun ; les tests du moteur d'import reposent sur les fixtures YAML. | **Gardés tous les deux.** La table `profil_import` et `collection.profil_import_id`, qu'aucun code ne lisait ni n'écrivait, sont **retirées**. |
| Contrôles QA (`controler`, page `/controler`) | Créer puis déposer, corriger avant de repousser : cote invalide, date mal formée, fichier manquant. Lecture seule. | **Gardés.** ORG-1 y ajoutera l'arbre des collections. |
| Gabarits morts | — | **Aucun** : les 90 sont atteints depuis une route. `tests/test_gabarits_atteignables.py` le garde vrai. |

Retirés aussi, à la racine du dépôt : `audit_routers_non_mountes.md` (périmé :
tous les routeurs sont montés), `audit_ui_v0_9_0.md`, `TEST_USAGE_V0.9.1.md` (ses
frictions F1–F4 sont traitées) et `handoff/` (le bundle de composants, devenu
`docs/developpeurs/composants-ui.md`).

### Découper

`cli.py` fait 4 300 lignes en un fichier et `api/` 23 000 lignes. On découpe
par domaine, comme BéDéditeur l'a fait (ARCH-1) : un module CLI par
sous-commande, des routes regroupées par domaine.

Fait à REF-4 (2026-12-14), par déplacement pur, la suite entière passant à
chaque étape : `cli/` (un module par sous-commande, `nakala/` en trois),
`api/routes/{accueil,fonds,collections,items}.py` à la place de
`routes/dashboard.py`, et `api/services/pages/` à la place de
`services/dashboard.py`. Cinq fichiers d'un seul sujet dépassent un peu
1 000 lignes et restent tels quels (`nakala_fichiers`, `nakala_depot`,
`import_web`, `items` côté services, `nakala_web` côté routes) ; la veille
du journal suit le plus gros.

## 5. Interface : Jinja + HTMX 4, CSS simple, îlots de JavaScript

**Constat.** HTMX est peu utilisé dans ColleC : 94 attributs dans 18
gabarits sur 87, surtout de la navigation partielle (tri, filtres,
pagination, liseuse). Les gabarits portent **1 511 attributs `style="…"`
contre 1 113 `class=`** : le style est surtout écrit en ligne, Tailwind est
minoritaire (`output.css` : 29 Ko). On trouve aussi 14 blocs `<script>`
dans les gabarits et 8 gestionnaires d'événements en ligne.

**Décision.** On garde le rendu serveur Jinja + HTMX ; on ne copie pas
l'approche de BéDéditeur (JavaScript sans framework : 36 600 lignes écrites
à la main, justifiées pour un outil d'annotation sur image, pas pour des
formulaires et des tableaux). On passe **directement à htmx 4** : il insère
les réponses 4xx dans la page, intègre le morph, injecte ses styles sans
`<style>`, rend l'héritage des attributs explicite. La 2.x reste supportée
« indefinitely » et la 4 devient `latest` sur npm début 2027 : passer par la
2 voudrait dire deux migrations. On abandonne **Tailwind** pour du CSS simple
avec variables (elles existent déjà dans `input.css`, lot B-hyg-1) : sans
étape de build, Node sort de la chaîne.

**Règles d'écriture.**

1. **Amélioration progressive** : chaque `hx-get` de navigation garde un
   vrai `href` et `hx-push-url`. Une page fonctionne sans JavaScript. (Le tri
   actuel, un `<th hx-get>`, ne reçoit pas le focus clavier : à corriger.)
2. **Une URL = une ressource** : la même route rend la page entière ou un
   bloc nommé du même gabarit selon l'en-tête `HX-Request-Type`, plutôt que
   des gabarits partiels séparés qui divergent.
3. **Les codes HTTP disent la vérité** : 422 pour une validation, 409 pour
   un conflit, 423 pour la lecture seule, chacun avec un fragment HTML
   lisible (`role="alert"`). Jamais un 200 qui contient une erreur.
4. **Attributs explicites** sur chaque élément ; `:inherited` seulement là
   où c'est voulu.
5. **Prêt pour une CSP stricte**, même en local : aucun `<script>` ni
   gestionnaire d'événement dans les gabarits, styles en ligne réservés aux
   valeurs calculées (largeurs de barres), pas de `hx-on` ni de `js:`.
   Un en-tête anti-CSRF posé par `hx-headers` sur le `<body>`, à la manière
   de `X-BD-Requete` dans BéDéditeur. **Fait (REF-3)** : une écriture passe
   si elle porte `X-ColleC-Requete` ou si le navigateur déclare
   `Sec-Fetch-Site: same-origin` (les formulaires POST classiques ne
   peuvent pas poser d'en-tête) ; sinon 403, qui nomme l'en-tête. **Fait
   (REF-5)** : plus aucun style ni script en ligne, et l'application pose
   elle-même la CSP, sans `'unsafe-inline'` (`middleware_csp` ; décision
   dans `composants-ui.md` § Feuille de style).
6. **Accessibilité** : une zone `aria-live` pour les messages, le focus
   placé explicitement après les échanges qui comptent.
7. **Îlots de JavaScript** là où HTMX ne convient pas : visionneuse, PDF.js,
   annotation, mode transcription. Un îlot vit dans un module de
   `static/js/`, s'initialise via `htmx.onLoad`, et sa logique pure se teste
   avec `node --test`. Les écouteurs d'événements HTMX sont regroupés dans
   un seul module : changer de version de HTMX ne touche que lui.
8. **Tests en navigateur** (Playwright, marqueur `e2e`, hors exécution par
   défaut, comme BéDéditeur), dont un test qui charge les pages sous CSP.

**Ce que l'essai a établi** (branche `essai/htmx4`, commit `942b092`) :

- La migration 1.9 → 4.0.2 coûte peu : l'outil officiel `upgrade-check` a
  relevé 9 points (dont un faux positif). Mais il a raté un piège :
  `htmx:after:swap` part désormais de l'élément **déclencheur**, plus de la
  cible (lue dans `event.detail.ctx.target`). Le panneau Colonnes cessait de
  fonctionner sans erreur ; seul le test en navigateur l'a révélé.
- Un gestionnaire d'erreurs global (`api/erreurs_htmx.py`) rend un fragment
  HTML pour HTMX et laisse le JSON aux autres clients. Sous htmx 1.9, les
  erreurs de l'état rapide et des étiquettes étaient ignorées sans rien
  afficher.
- Le cartouche de la fiche item en HTMX : l'éditeur est rendu par le
  serveur avec la version lue en base à l'ouverture ; le badge d'état et
  l'année dérivée sont mis à jour en échanges hors cible ; une valeur
  refusée revient avec la saisie et le motif (422). **JavaScript : 231 → 35
  lignes de code.** Les 35 restantes sont l'îlot clavier/focus.
- Résultats : 2 164 tests verts ; scénario Chromium 12/12 (Entrée, Échap,
  clic ailleurs, Annuler, état, date, conflit, tri, panneau Colonnes,
  liseuse), aucune erreur JavaScript.
- **Pas vérifié** : le morph (`innerMorph`/`outerMorph`) et sa conservation
  du focus ; l'essai n'en a pas eu besoin.

**Point ouvert** : Annotorious 2.7 est l'ancienne branche, la v3 est une
réécriture. À trancher avant d'investir dans l'annotation.

## 6. Texte, index et annotation

C'est la finalité (2), **recadrée le 2026-12-10** : le but n'est pas
l'alignement texte-image poussé de BéDéditeur, mais de **compléter les
collections et les rendre lisibles, cherchables et annotables
textuellement** — texte océrisé indexé, index de personnes à plusieurs
échelles (un numéro, une revue, un fonds), commentaires sur des zones et sur
des passages. Orientations et modèle :
[`texte-index-annotation.md`](texte-index-annotation.md). Le mode
transcription ci-dessous en est une partie : l'outil pour produire ou
corriger le texte là où il manque.

### Le mode transcription

Modèle : le **mode transcription de BéDéditeur** —
une zone, un crop net à la résolution du master, un éditeur, navigation au
clavier d'une zone à l'autre, enregistrement automatique.

Pour chaque document ou chaque zone, **trois sources de texte**, au choix et
combinables :

1. la **couche texte d'un PDF déjà océrisé** (pdfplumber : mots et boîtes,
   ramenés en pixels du master) ;
2. un **moteur générique** de reconnaissance (EasyOCR est déjà éprouvé dans
   BéDéditeur ; d'autres à évaluer) ;
3. la **saisie à la main**.

Règles reprises de BéDéditeur :

- le texte reconnu **pré-remplit sans jamais écraser** une saisie humaine ;
  on peut relancer une passe ;
- les zones sont stockées en **pixels du master** ; elles se tracent à la
  main, un détecteur de zones reste optionnel ;
- une zone ou une page peut être **verrouillée** contre les passes
  automatiques ;
- les moteurs sont une **option d'installation** (extra `[ocr]`) : sans
  eux, l'application tourne et leurs routes répondent 503 ; ils tournent par
  lot en arrière-plan, un verrou empêche deux inférences simultanées, la
  mémoire des modèles est gérée (BéDéditeur `pipeline/modeles.py` : deux
  plantages par manque de mémoire en production avant d'y arriver).

Le mode transcription est un **îlot** : une page dédiée qui échange du
JSON, pas des fragments HTMX. Son modèle de données (zones, texte, source,
lien avec `AnnotationRegion` et la recherche plein texte) demande une **note
de cadrage dédiée** avant tout code.

## 7. Identité et hébergement

**En local** : rien ne change, l'identité vient de `config_local.yaml`.

**Pour l'hébergement, plus tard**, on reprend le modèle de BéDéditeur :
l'application **n'authentifie personne**. Elle fait confiance aux en-têtes
d'identité posés par un proxy d'authentification (Authelia), et seulement si
la configuration déclare ce proxy. Aucun secret en base : la table
`Utilisateur` (déjà livrée) n'est qu'un miroir d'affichage. Les trois points
d'injection de `api/deps.py` (`get_utilisateur_courant`, `get_owner_key`,
`est_lecture_seule`) sont le seul endroit à rendre sensible au mode. La
recette de déploiement (Docker, Caddy, Authelia, sauvegardes `VACUUM INTO`)
se reprend de `BD_ditor/deploy/` plutôt que de s'inventer.

Les droits par collection ou par projet de BéDéditeur
(`docs/modele-et-droits.md`) sont une référence, **pas un engagement** :
on les reprendra quand l'ouverture à d'autres personnes le demandera.

## 8. Méthode de travail

- **Pilote** : dossier `pilotage/`, une fiche par chantier, codes
  `PREFIXE-N` cités dans les sujets de commit (sans quoi le chantier n'est
  pas daté), commit de code puis commit de fiche, séparément. Mêmes règles
  que dans BéDéditeur (`CLAUDE.md` § Pilotage). Le journal tourne sur un
  port à part (4123 et 4124 sont pris).
- **`CLAUDE.md`** redevient un guide : langue, commandes, conventions,
  règles, renvois vers `docs/`.
- Une **note de cadrage** avant chaque chantier structurant (mode
  transcription, site).

## 9. Séquence

Chaque chantier a sa fiche dans `pilotage/` (créées avec REF-1, le
2026-12-10) ; l'état de chacun se lit là, pas ici.

| Code | Chantier | Dépend de |
|---|---|---|
| **REF-1** | Adopter Pilote ; réduire `CLAUDE.md` ; tag `avant-refondation` | — |
| **REF-2** | Dépendances : pypdfium2 + pdfplumber à la place de PyMuPDF, openpyxl + `csv` à la place de pandas ; versionner `vendor/` et `output.css` | REF-1 |
| **REF-3** | htmx 4 sur toute l'interface (repartir de l'essai) ; règles du § 5 ; édition en ligne collection et fonds ; tests en navigateur | REF-2 |
| **REF-4** | Migration de départ unique ; inventaire et élagage (§ 4) ; découpage de la CLI et des routes | REF-3 |
| **REF-5** | CSS simple à la place de Tailwind, page par page, avec un test qui compte les styles en ligne et refuse qu'il remonte. Pas cosmétique : les pages de lecture servent l'usage « consulter » et seront celles du site | REF-3, en parallèle de la suite |
| **REF-6** | Points d'injection de l'identité, compatibles proxy | REF-4 ; à placer quand d'autres personnes arrivent |
| **ORG-1** | Organisation et Nakala : collections imbriquées (services, interface), dépôt dans toutes les collections, synchronisation avec aperçu, rapatriement de n'importe quel fonds, deux couches (`structure-projet.md`) | REF-4 |
| **LANG-1** | Titres et descriptions multilingues : toutes les langues gardées, affichées, modifiables et repoussées (`structure-projet.md` § 8) ; sorti d'ORG-1 le 2026-12-16 | ORG-1 ; place à décider |
| **TRA-1** | Texte, index et annotation : note de cadrage (`texte-index-annotation-cadrage.md`, 2026-12-16), puis implémentation par lots (lot 1, Texte, livré le 2026-12-16 ; lots 2 à 5 ter — index de personnes, zones, pages de PDF, dispositions, commentaires, mode transcription, reconnaissance de texte — le 2026-12-17) ; **livré le 2026-12-17** | ORG-1 |
| **ORD-1** | Ordre des pages d'un item : proposer l'ordre des numéros des noms quand le dépôt range autrement (couverture en dernier dans 102 numéros de Por Favor), avec aperçu ; ouvert le 2026-12-16 après la simulation du texte. Cadrage et mise en œuvre le 2026-12-17 (`ordre-pages-cadrage.md`), sonde apitest et retours de QA le 2026-12-18 ; **livré le 2026-12-18**. Suite : ORD-2 (tri à la main, ordre des items, renommage et cotes) | TRA-1 lot 1 |
| **SITE-1** | Site d'une collection en HTML simple (`sites-statiques-future.md`, révision du 2026-12-10) | REF-5, TRA-1 |

Ordre visé (2026-12-10) : fin de REF-3 (lot 4), REF-4, REF-5, ORG-1, TRA-1,
SITE-1.

## 10. Questions ouvertes

- ~~Les 10 commits de `dev` absents de `main`~~ : relus, testés (2151
  passed) et fusionnés par la PR #4 (2026-12-10). Le tag
  `avant-refondation` peut donc être posé sur `main`.
- ~~Licence de ColleC~~ : **MIT**, décidée le 2026-12-10 (`LICENSE`,
  `pyproject.toml`, `package.json`). BéDéditeur n'a pas encore de
  licence déclarée ; il faudra lui donner la même. Inventaire des
  dépendances qui a motivé ce choix :
  - **une seule dépendance impose sa licence** : PyMuPDF (AGPL-3.0).
    Tant qu'elle reste, ColleC distribué ou hébergé doit être sous AGPL.
    Son remplacement en REF-2 lève la contrainte ;
  - certifi et pathspec sont en MPL-2.0. Cette licence ne s'applique
    qu'aux fichiers de ces paquets et ne s'étend pas au reste de ColleC ;
  - tout le reste est permissif. Côté Python : MIT, BSD, Apache-2.0, ISC
    et PSF. Côté JS : htmx (0BSD), OpenSeadragon et Annotorious 2.7
    (BSD-3), pdf.js (Apache-2.0), SortableJS (MIT), Tailwind (MIT,
    utilisé seulement au build) ;
  - les données de `reference/vocabulaires_nakala/` sont copiées de
    `plugins-madbot`, dont la licence n'est pas lisible sans compte.
    Il faut la vérifier. Le contenu lui-même relève de COAR, ISO 639
    et SPDX ;
  - la sonde de modération est écrite en clean-room. Rien n'est copié du
    script MSHB (CC BY-NC-SA), donc rien n'en est hérité. Cela suppose de
    ne pas y emprunter de code plus tard.

  **Conséquence** : tant que PyMuPDF reste dans les dépendances, toute
  distribution ou tout hébergement de ColleC reste soumis à l'AGPL.
  Retirer PyMuPDF (REF-2) est donc un **préalable à toute ouverture**
  sous MIT. La MIT figure dans la liste du décret 2017-638.
- **Moteurs de reconnaissance** génériques à évaluer en plus d'EasyOCR, et
  détecteur de zones optionnel : à cadrer dans TRA-1.
- **Annotorious** 2.7 ou 3 (§ 5).
- **Morph** de htmx 4 et focus : à vérifier dans REF-3.
- Les notes existantes qui supposent l'ancienne pile
  (`ocr-module-future.md` avec PyMuPDF, `deploiement-future.md` avec le
  login HMAC) : à réviser au fil des chantiers concernés.
  `sites-statiques-future.md` est révisée (HTML simple, 2026-12-10).
