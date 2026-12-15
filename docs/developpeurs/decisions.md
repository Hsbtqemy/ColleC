# Décisions d'architecture

Note interne, exclue du site. Ces sections ont été déplacées **telles quelles** de
`CLAUDE.md` lors de REF-1 (2026-12-10), quand `CLAUDE.md` est redevenu un guide. Elles
reflètent l'état du dépôt au tag `avant-refondation`.

!!! warning "Sections périmées"
    - **Hiérarchie archivistique** : révisée (structure-projet.md) ; la section
      renvoie aux règles actuelles.
    - **Identité simplifiée** : complétée depuis par la table `Utilisateur` (phase 1,
      juin 2026) ; la refondation prévoit une identité fournie par un proxy (REF-6).
    - Les mentions du login HMAC et de la V1.0 sont remplacées par la note
      [`refondation.md`](refondation.md).

    On ne réécrit pas ces sections : ce sont des traces datées. Une décision qui change
    s'écrit dans une nouvelle section ou dans la note du chantier qui la prend.

## Positionnement de l'outil

Cet outil est un **espace de travail** pour des chantiers de
constitution et d'enrichissement de collections numériques. Il n'est
pas un catalogue bibliothéconomique figé qui attendrait des données
déjà propres.

Conséquences structurantes :

- La création, la restructuration et le nettoyage sont des
  opérations de premier ordre, pas des cas marginaux.
- Les structures de métadonnées (champs personnalisés, vocabulaires)
  évoluent en cours de route. Ajouter, renommer, scinder, fusionner
  un champ doit être possible nativement depuis l'interface.
- Plusieurs personnes peuvent se passer le relais sur la vie longue
  d'une collection. L'outil doit capitaliser la connaissance tacite
  (descriptions internes sur les entités, traçabilité des
  opérations, journal auto-généré consultable).
- L'export vers des formats canoniques (Dublin Core, COAR, Nakala)
  est un aboutissement vérifiable : il permet de sortir le travail
  pour relecture externe, archivage, publication.
- L'import depuis des tableurs existants est un point d'entrée
  utile (amorçage, rapatriement de travail fait ailleurs), mais pas
  la voie royale.

---


## Séparation ColleC interne / portail public

**Décision stratégique** (mai 2026, suite à plusieurs sessions de
discussion sur le positionnement) : ColleC reste un **espace de
travail interne** (équipe + invités à identité nommée), et le
**public général ne consulte pas ColleC** mais des artefacts
produits par lui (sites statiques figés via
[`sites-statiques-future.md`](docs/developpeurs/sites-statiques-future.md),
portail dynamique séparé via
[`portail-public-future.md`](docs/developpeurs/portail-public-future.md)).

Trois raisons décisives :

1. **L'auth V1.0 est explicitement « attribution, pas sécurité
   forte »** (cf. `deploiement-future.md`). Suffisant pour une
   équipe en confiance derrière une URL semi-privée, inadéquat
   pour exposer publiquement. Passer à de la vraie auth
   (passwords, sessions, rate limiting, audit, RGPD) = chantier
   majeur non planifié, pollue le focus catalographique.
2. **Les UX divergent fondamentalement.** Catalogueur =
   tableau dense, raccourcis, édition inline silencieuse,
   filtres complexes. Visiteur = grande image, texte aéré,
   navigation thématique, dossiers éditoriaux. Faire les deux
   dans la même UI finit toujours en compromis (Omeka S l'a
   fait et c'est sa principale faiblesse).
3. **Cohérence avec le principe directeur n°1**
   (« la base locale est la source de vérité pendant le
   travail »). Les exports / sites statiques / portail sont des
   sorties, pas la vérité courante.

**Trois catégories d'identité, pas deux** (raffinement issu des
scénarios « consultation externe » et « contribution
spécialiste ») :

- **Anonyme public** → portail / site statique (lecture seule,
  sans identité).
- **Externe à identité nommée** (invité contributeur, invité
  consultation, peer-reviewer) → ColleC avec compte temporaire
  + scope limité. Cf. matrice d'identités dans
  `deploiement-future.md`.
- **Équipe interne permanente** → ColleC avec compte permanent
  + scope global.

**Réversibilité asymétrique préservée.** Si un besoin précis
émerge un jour (« on veut que telle vue soit publique pour tel
projet »), on peut **ajouter** une route publique anonyme en
lecture seule sur ColleC, sur un sous-ensemble bien défini de
routes, sans pour autant fusionner les deux applications.
L'inverse (retirer la dimension publique d'un monolithe une fois
que le monde s'est habitué à cette URL) est nettement plus
coûteux. La décision actuelle n'est donc pas un cul-de-sac.

## Une instance = une DB = un contexte

ColleC ne supporte qu'une seule base SQLite par instance. Le
**multi-fonds vit dans le modèle** (autant de lignes `Fonds`
qu'on veut dans la même DB, avec navigation, recherche
transversale, collections transversales), **pas dans le
déploiement**.

Les besoins de cloisonnement fort se résolvent **par déploiements
séparés**, pas par multi-DB intra-instance :

- **Confidentialité forte / NDA** : deux instances ColleC
  distinctes, deux URLs, deux DBs, aucun chevauchement.
- **Multi-institutionnel** (Huma-Num hébergeant pour plusieurs
  institutions) : une instance par institution, chacune cliente
  de sa propre DB.
- **Dualité local / institutionnel** : un ColleC local
  (`localhost:8000`) + un ColleC institutionnel
  (`colle-c.institution.fr`) dans le navigateur, transfert
  d'un fonds entre les deux via les exporters / import existants.

**Pourquoi cette règle.** Le multi-tenancy intra-instance
introduirait : session-management cross-DB, switching UX,
auth globale qui doit savoir parler à N DBs, multi-appartenance
impossible entre items de DBs différentes, exports cross-DB
impossibles, migrations en parallèle, sauvegardes éclatées. Pour
zéro gain par rapport à des déploiements séparés. La règle
préserve la simplicité, protège la sécurité par cloisonnement
physique pour les cas qui le réclament, et évite l'illusion
qu'une auth globale résoudrait des permissions complexes
(elles sont presque toujours mieux servies par des instances
séparées avec leurs propres comptes).

**Indication visuelle d'instance** (à prévoir si un utilisateur
alterne entre deux instances dans la journée) : bandeau coloré
en haut de chaque ColleC, nom de l'instance, type
d'environnement (« production institutionnelle » / « local
Hugo »). Extension naturelle du pattern `est_lecture_seule`
existant. Pas un sujet V1.0, juste une attention UX à avoir si
le cas se présente.

## Formats d'interchange

ColleC est un système hybride par construction — chaque format
de données est choisi pour son domaine d'interchange spécifique,
pas par préférence idéologique. **Aucun format d'interchange
n'est promu en format de stockage natif.** Le cœur reste
relationnel SQL + JSON columns ; XML et JSON-LD interviennent
uniquement aux frontières.

| Niveau | Format | Pourquoi |
|---|---|---|
| Stockage interne | SQL + JSON columns | Performance, invariants, jointures, FTS5 |
| API live (HTMX, REST) | JSON | Frontend, intégration moderne |
| Échange IIIF (images, annotations, manifestes) | JSON-LD | Standard web actuel — consommable par OSD, UV, Mirador, Annotorious |
| Échange archivistique (Dublin Core, ALTO, TEI futur) | XML | Standard documentaire long terme — Nakala, interop institutionnelle |
| Sites statiques (frontmatter + corps) | Markdown + YAML | Standard SSG (Quarto, Hugo) |
| Profils d'import | YAML | Lisibilité humaine, édition à la main |

**Implication architecturale.** ColleC ingère du XML (ALTO en
entrée, profils import YAML), produit du XML (DC en sortie, ALTO
si re-OCR ABBYY local), produit du JSON-LD (annotations W3C,
manifestes IIIF si générés), consomme du JSON-LD (manifestes
IIIF Nakala), tout en gardant son cœur relationnel SQL. **Règle
qui évite l'usine à gaz** : on parse en entrée, on sérialise en
sortie, on stocke à plat en interne. Si demain un nouveau
standard émerge (Linked Art enrichi, remplacement de DC, autre),
il s'ajoute en exporter parallèle aux autres, sans toucher au
cœur.

**Le XML n'est pas un fardeau.** `lxml` en Python est mature,
les schémas (XSD pour ALTO, DC, TEI) sont stables et bien
documentés, les validations community DH sont réutilisables.
Quand un module produit ou consomme du XML, c'est parce que le
standard du domaine l'exige — et la complexité reste contenue
dans ce module, pas dispersée dans le reste du code.

## Stockage des chemins

Les fichiers sont stockés en base sous forme **(racine_logique,
chemin_relatif)**, jamais en absolu. Chaque utilisateur configure ses
racines dans un `config_local.yaml` hors base et hors dépôt Git.

Exemple :
```yaml
# config_local.yaml (local à chaque poste, non versionné)
utilisateur: "Marie Dupont"
racines:
  scans_revues: /Users/marie/Archives/Scans
  miniatures: /Volumes/NAS/archives/miniatures
```

Avantages : portabilité entre machines, collaboration possible avec des
chemins différents par utilisateur.

**Garde anti-traversal centrale OS-agnostique** (revue sécurité
2026-06-27, finding F1). `files/paths.valider_chemin_relatif` (utilisée
par `resoudre_chemin`, le renamer, la qa, l'import et l'ingestion
ShareDocs) rejette désormais explicitement les **antislashs** et les
**lettres de lecteur Windows** (`ntpath.splitdrive`) *avant* l'analyse
POSIX. Sans cela, `PurePosixPath` voyait `..\..\x` ou `C:\x` comme des
caractères ordinaires (ni `..`, ni absolu) et `Path.joinpath` les
réinterprétait en séparateurs/racine en production Windows → **écriture
de fichier hors racine** (arbitraire, prouvée end-to-end via l'ingestion
ShareDocs). Les chemins relatifs légitimes du projet sont toujours POSIX
(`/`), donc le durcissement ne rejette aucune valeur saine. Défense en
profondeur côté ShareDocs : extraction du *vrai* basename (normalisation
`\`→`/` avant `rsplit`) + ceinture `Path.resolve().is_relative_to(racine)`
post-résolution (couvre aussi l'échappement par symlink). Deux autres
findings traités dans la même passe : **IDOR jobs** (les routes
suivi/statut/annulation des tâches de fond filtrent maintenant par
`owner` — un job d'autrui est indiscernable d'un inconnu, prérequis
multi-user) et **F2** (validation anti-SSRF de `ShareDocsConfig` mise à
parité avec Nakala : allowlist d'hôte + userinfo + IP interne, plus
seulement `https://`). Dette identité Phase 2 actée en docstrings
(`peut_editer=True` par défaut à inverser vers le moindre privilège ;
unicité `nom` sensible à la casse à trancher avant le login).

## Métadonnées étendues en JSON

Les champs Dublin Core étendus et spécifiques à chaque collection sont
stockés dans un champ `metadonnees` de type JSON sur `Item`. Les champs
structurants récurrents (titre, date, cote, type COAR) sont des colonnes
dédiées pour l'indexation et la recherche performante.

## Profils d'import YAML

Chaque collection reprise a un profil YAML qui décrit :
- Le mapping colonnes du tableur → champs de l'item
- La convention de nommage des scans (regex ou template)
- La règle de dérivation de la cote
- Le template de nommage cible (pour renommage canonique)

Les profils sont versionnés dans le dépôt Git (dossier `profiles/`).

## Renommage transactionnel

Toute opération de renommage :
1. Calcule le nom cible selon le template.
2. Détecte les conflits (deux fichiers cible identiques, cycles).
3. Présente un aperçu (mode simulation).
4. Exécute en transaction : déplacement physique + mise à jour base.
5. Journalise dans `OperationFichier` avec un batch_id.

Toute opération est annulable via le batch_id.

## SQLite en mode WAL

Activer dès l'ouverture de connexion :
```python
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
```

Note : si la base est un jour mise sur partage réseau, repasser en mode
journal DELETE classique (plus fiable sur SMB/NFS).

## Configuration locale vs partagée

- **Config locale (par poste)** : fichier YAML hors base, contenant
  racines de fichiers, identité utilisateur, préférences UI.
- **Config partagée (en base ou dans le dépôt)** : profils de
  collections, vocabulaires contrôlés, templates de nommage.

## Double granularité item / fichier

Le modèle `Item 1..n Fichier` supporte nativement deux vues qui sont
des concepts de premier ordre dans l'outil :

- **Granularité item** : unité de catalogage (un numéro, un volume,
  une loi, un document archivistique). Vue principale pour la
  consultation bibliothéconomique.
- **Granularité fichier** : unité de numérisation (une page, un scan,
  un fac-similé). Vue principale pour les opérations techniques
  (renommage, dérivés, intégrité) et pour les exports
  Nakala-compatibles.

Les profils d'import déclarent une granularité source (`item` ou
`fichier`). L'interface et la CLI exposeront les deux vues.

## Hiérarchie archivistique

**Révisée le 2026-12-10** : voir [`structure-projet.md`](structure-projet.md).
Le `parent_id` d'avril 2026 a disparu à la refonte V0.9.0 ; il revient dans la
migration de départ (REF-4) avec d'autres règles : parent facultatif et unique,
dans le même fonds ; seule l'appartenance directe d'un item est enregistrée,
celle aux ancêtres se calcule ; collections sœurs pour les découpages qui se
croisent ; pas d'héritage de métadonnées (principe 8).

**Mise en œuvre (ORG-1, 2026-12-15)** : le **périmètre** d'une collection
(elle et ses sous-collections, `api/services/arbre_collections.py`, CTE
récursive) est ce que lisent la page, les comptes, les filtres, la synthèse,
les exports, les contrôles, la recherche, le renommage, les dérivés, les
annotations et le tableau de bord. Restent sur l'appartenance directe : les
écritures (ajouter, retirer : le bouton « − » n'est que sur les items
rattachés directement), les champs personnalisés, le journal. Titre Nakala :
colonne `titre_nakala` facultative ; vide, le dépôt envoie « Fonds / Série –
Sous-série » calculé depuis les titres locaux (il suit renommages et
déplacements) ; rempli, il est envoyé tel quel ; la miroir garde son titre.

En complément, certaines collections expriment aussi une hiérarchie
**interne** dans la cote elle-même (exemple : fonds avec cote type
`FA-AA-00-01` encodant fonds/sous-fonds/série/numéro). Cette
hiérarchie interne est parsée à l'import via regex du profil et
stockée dans `Item.metadonnees.hierarchie`. Les deux mécanismes
cohabitent sans se remplacer : `parent_id` exprime l'arborescence
de collections, `metadonnees.hierarchie` décompose la cote d'un
item individuel.

## Conventions de valeur nulle

Les tableurs sources utilisent des sentinelles variées pour
représenter l'absence de valeur : `"none"`, `"n/a"`, `"s.d."`, chaîne
vide, `NaN`.

Les profils d'import déclareront une liste `valeurs_nulles`
configurable. Ces valeurs sont converties en `NULL` avant toute autre
transformation.

En revanche, les **dates archivistiques incertaines** (`"s.d."`,
`"vers 1964"`, `"1923 ?"`) sont conservées telles quelles dans un
champ texte (format EDTF tolérant), sans normalisation forcée qui
perdrait l'information.

## Nakala comme première classe

Les DOI Nakala sont stockés dans des colonnes dédiées sur `Item` et
`Collection`, pas dans `metadonnees` JSON. Cela permet :

- Une contrainte d'unicité pour détecter les doubles imports.
- Un index pour les requêtes rapides lors de la consultation.
- Une assise claire pour les liens externes riches (V2+ via
  `SourceExterne` / `RessourceExterne` / `LienExterneItem`).

Colonnes :

- `Collection.doi_nakala` : UNIQUE, le DOI de la collection publiée.
- `Item.doi_nakala` : UNIQUE, le DOI de l'item publié.
- `Item.doi_collection_nakala` : non-unique, rattachement à une
  collection Nakala partagée par plusieurs items.

## Identité simplifiée

L'outil ne gère pas d'utilisateurs structurés. Chaque poste est
configuré avec un nom libre dans la config locale
(`utilisateur: "Marie"`). Ce nom est copié comme chaîne de caractères
dans les champs d'audit (`cree_par`, `modifie_par`, `ajoute_par`,
`execute_par`). Aucune contrainte d'unicité, aucune FK.

Si une personne change de nom, ou si deux personnes ont le même nom,
ce n'est pas un problème technique — l'information reste uniquement
informative, pas une clé métier.

## Descriptions publiques vs internes

Les entités structurantes (`Collection`, `ChampPersonnalise`,
`Vocabulaire`, `ValeurControlee`) portent deux types de descriptions :

- `description` : public / catalographique, destinée aux exports
  et aux consultations externes.
- `description_interne` : équipe / chantier, destinée à documenter
  les choix et les conventions pour les catalogueurs qui reprennent
  le travail.

Les deux sont libres (TEXT), aucune structure imposée.

## Tâches de fond : runner mémoire + reprise idempotente

**Décision** (2026-06-13, introduite avec l'UI de dépôt collection
Nakala — backlog dépôt UI D1-D6) : la 1ʳᵉ tâche de fond du projet
est portée par un **`threading.Thread` daemon** + un **registre
mémoire** thread-safe, **pas par un broker** (Celery, RQ, dramatiq,
arq…).

Trois angles de justification :

1. **Une instance = un processus** (cf. `Une instance = une DB = un
   contexte` plus haut). Le mono-processus exclut nativement un
   bus de messages distribué — il n'y a aucun consommateur ailleurs
   à qui parler. Un broker imposerait un Redis/PostgreSQL dédié
   alors que le déploiement V1.0 vise précisément le contraire
   (SQLite + Caddy + davfs2, pas d'infrastructure annexe). Pour le
   local mono-utilisateur (mode actuel), un broker serait
   absurde.
2. **Une tâche concurrente à la fois.** Le registre porte
   `_id_actuel` (`api/services/nakala_depot_jobs.py`) avec un
   `threading.Lock` : `reserver_job()` lève `JobConcurrent` si un
   autre dépôt tourne. Pas de queue, pas de scheduling — l'UI
   refuse simplement un 2ᵉ dépôt simultané. Suffisant tant qu'il
   n'y a pas plusieurs types de tâches de fond concurrentes ; à
   revoir si le projet en accumule (export, OCR, IIIF
   manifests…).
3. **Sûreté par reprise idempotente, pas par retry de queue.** Le
   service `deposer_collection` persiste les `Collection.doi_nakala`
   et `Item.doi_nakala` au fil de l'eau — un crash mid-run laisse
   les items déjà créés intacts. Relancer le dépôt depuis l'UI
   re-déroule la séquence : les items avec DOI sont sautés (branche
   `sautes`), le restant reprend. La reprise n'est pas un
   composant séparé (replay/dead-letter/exponential backoff) — elle
   est la conséquence directe du modèle de données déjà imposé
   par le principe « Nakala comme première classe » (DOI = colonne
   dédiée, unique). Le bouton « Reprendre » de la page de suivi
   est donc juste un relancement du POST normal.

**Conséquences observables** :

- État volatile : un restart du processus FastAPI perd le registre
  en mémoire (`_JOBS`). Conséquence acceptée : la page de suivi
  d'un job en cours pointera vers un `job_id` inconnu (404). La
  **base reste cohérente** (DOI persistés transactionnellement)
  — relancer le dépôt reprend où on s'était arrêté.
- Pas de timeline historique des tâches de fond — uniquement
  l'état courant + le dernier job terminé tant que le processus
  vit. Si l'historique devient utile (audit, debug), introduire
  une table `OperationTacheDeFond` (analogue à `OperationFichier`
  / `OperationEntite`).
- L'UI affiche un avertissement « gros fonds → CLI » à partir de
  50 items et un avertissement fort à partir de 200, avec la
  commande CLI pré-remplie. La CLI (`archives-tool nakala
  deposer-collection ... --no-dry-run`) reste l'outil de
  référence pour les opérations massives : journalisation propre,
  reprise plus simple en cas d'incident, pas de risque de
  plantage onglet navigateur.

**Conditions de remise en cause** : passage à plusieurs types de
tâches de fond simultanées (auquel cas une vraie queue
intra-processus type `asyncio` ou `concurrent.futures` avec
priorisation ferait sens) ; ou bascule vers un déploiement
multi-processus (auquel cas le registre mémoire ne suffit plus et
un store partagé devient inévitable — probablement SQLite à
nouveau, par cohérence avec le reste du projet, avant un broker
externe).

Référence opérationnelle : `api/services/nakala_depot_jobs.py`
(registre + runner), `api/routes/nakala_web.py` (4 routes apercu /
lancer / suivi / statut), pages `nakala_deposer_collection_apercu.html`
+ `nakala_deposer_suivi.html` + partial `nakala_deposer_statut.html`.


## Vocabulaires et standards

- **Dublin Core qualifié** comme socle de métadonnées.
- **COAR Resource Types** pour la typologie documentaire (stocker
  URI + label, pas juste le label).
- **EDTF (Extended Date/Time Format)** pour les dates incertaines
  (`1923`, `192X`, `1923-04?`, `1923/1924`).
- **ISO 639-3** pour les langues.
- **IIIF Presentation API 3.x** pour les manifestes de visionneuse
  (V2+).

Les valeurs contrôlées (types COAR, langues) sont stockées en table
dédiée avec URI + label, pas en dur dans le code.


## Politique de sécurité du contenu (REF-5)

**Décision** (2026-12-15, avec Hugo, fin de REF-5) : l'application pose
elle-même une CSP stricte sur ses pages HTML, en local comme hébergée :
`script-src 'self' 'wasm-unsafe-eval'`, `style-src 'self'`, sans
`'unsafe-inline'` (`middleware_csp`, `POLITIQUE_CSP` dans
`api/middleware.py`). Elle ne compte pas sur le proxy d'hébergement pour
la poser.

Conséquences pour qui écrit l'interface : aucun script, gestionnaire
`on…=`, attribut `style`, bloc `<style>` ni lien `javascript:` dans un
gabarit ou dans du HTML produit en Python. Une valeur calculée passe par
l'attribut `width`/`height` d'un `<svg>` ou, dans un script, par le CSSOM ;
une couleur d'une liste fermée, par une règle de la feuille. Le détail et
ce qui a été vérifié avant de décider : `composants-ui.md` § Feuille de
style. Les tests : `tests/test_csp.py`, `tests/test_styles_en_ligne.py`,
`tests/e2e/test_e2e_regles.py`.

**Conditions de remise en cause** : une bibliothèque indispensable qui
exige du style ou du script en ligne (on lui donnerait alors un `nonce`
plutôt que de rouvrir `'unsafe-inline'`) ; une ressource servie par un
autre hôte que Nakala, à ajouter nommément à la politique.
