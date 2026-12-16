# Backlog Nakala API — actions issues du sondage live

> Document interne, exclu du build MkDocs. **Backlog exécutable** : tickets
> actionnables issus de l'approfondissement de l'API Nakala (sondes live
> `apitest.nakala.fr`, 2026-06-15) consigné dans
> [`nakala-savoir-api.md`](nakala-savoir-api.md). Chaque ticket est
> auto-suffisant : constat → changement → critères d'acceptation → pièges.
> Aucun n'est encore commencé.
>
> Convention statut : `☐ à faire` · `▷ en cours` · `✓ fait`. Priorité
> P1 (valeur/risque élevés) → P3. Effort en sessions approximatives.

---

## T1 — Clarifier l'obligation créateur/date (ColleC ≠ Nakala) `✓` · P2 · risque faible

> **✓ LIVRÉ (option A — règle conservée, clarifiée).** Décision actée :
> garder la règle stricte (alignée sur *autonomie des items* / qualité
> catalographique), et corriger ce qui était trompeur. Sans changement de
> comportement. Réalisé : docstring + les **3 messages `MetaInvalide`** de
> `preflight.py` disent désormais « Règle ColleC : Nakala accepterait le
> dépôt sans, ColleC l'exige pour la qualité catalographique » ; commentaires
> « obligatoires niveau dépôt » corrigés dans `depot_mapper.py` (×2) et
> `mapper.py`. Tests `test_nakala_preflight.py` : les 2 cas « lève »
> asserent maintenant que le message mentionne « ColleC » + « Nakala » (6/6
> verts). Le callout `nakala-savoir-api.md` (title+type seulement) était déjà
> posé. **`forcer=` non ajouté** (YAGNI / principe n°6 — aucun appelant ;
> à introduire seulement si un besoin réel d'échappatoire émerge).

**Constat (live 2026-06-15).** Nakala n'exige au dépôt que **`nkl:title` +
`nkl:type`** ; omettre `creator`, `created` ou `license` → `201` accepté
(422 sinon, avec `payload.validationErrors:["The metadata <uri> is
required."]`). Or `external/nakala/preflight.py` impose un créateur
(`_cascade_createur` lève `MetaInvalide` sans `dcterms:creator`/`contributor`)
**et** une date (`_cascade_created` lève sans `dcterms:date` W3CDTF). Ces
règles sont **propres à ColleC**, pas des exigences de l'API — mais les
messages d'erreur et les docstrings les présentaient comme « obligatoires
niveau dépôt », ce qui est trompeur.

**Décision à prendre** (la seule vraie question de ce ticket) :

- **(A) Garder la règle stricte** — recommandé. Elle sert les principes du
  projet (autonomie des items, notice auto-suffisante, qualité
  catalographique avant export). Action = **documentation seulement** :
  reformuler docstrings + messages d'erreur de `preflight.py` pour dire
  « exigé par ColleC, Nakala l'accepterait sans » (le callout §3 de
  `nakala-savoir-api.md` est déjà posé).
- **(B) Assouplir** — `preflight_appliquer` n'émet plus que des
  avertissements (pas de `MetaInvalide`) quand créateur/date manquent ;
  laisser Nakala arbitrer (il acceptera). À ne faire que si un cas d'usage
  réel réclame de déposer des items sans créateur.

**Changement proposé (option A).**
- `preflight.py` : docstring module + messages des deux `raise MetaInvalide`
  → préciser « règle ColleC (traçabilité), non requise par Nakala ».
- Éventuel `forcer: bool=False` sur `preflight_appliquer` pour
  court-circuiter la cascade (échappatoire sans changer le défaut).

**Critères d'acceptation.**
- Les messages `MetaInvalide` mentionnent explicitement « ColleC » / « non
  exigé par Nakala ».
- Test existant de la cascade inchangé (option A ne change pas le
  comportement) ; si `forcer` ajouté, un test couvre le court-circuit.

**Pièges.** Option B ouvre la porte à des dépôts sous-documentés — contraire
à la posture qualité du projet. Ne pas l'appliquer par défaut.

---

## T2 — Push fichiers granulaire (`POST/DELETE …/files`) au lieu du `PUT files[]` `✓` · P1 · risque élevé

> **✓ LIVRÉ.** `pousser_fichiers_item` réécrit en opérations granulaires :
> upload → `POST /datas/{id}/files` (additif, avant suppression) → `DELETE
> /datas/{id}/files/{sha1}` (modifies-anciens + orphelins + non_actifs) →
> **`PUT files[]` de réordonnancement construit depuis l'état distant relu**
> (`_reordonner_files`, tri par `Fichier.ordre`, gère les doublons sha1 via
> une file par sha1). Le PUT réémet exactement les sha1 présents → **aucun
> drop silencieux**. Client : `NakalaEcritureClient.ajouter_fichier` /
> `supprimer_fichier_donnee`. Tous les garde-fous conservés (fantôme,
> backfill, publié, orphelins, plan vide). **Atomicité partielle assumée**
> (N appels) : ajout-avant-suppression + reprise idempotente ; cleanup
> `supprimer_upload` des seuls uploads non encore attachés. Validé : 1752
> tests unitaires + 3 d'intégration live (apitest). Reste **futur** :
> versioning fichiers (#4 SHA-1), embargo/description par fichier (le corps
> `File` les accepte, cf. §2 savoir-api).
>
> **Passe de revue 2026-06-15** (revue multi-angles) : confirmé que le risque
> #1 « DELETE collatéral sur sha1 dupliqués » est **moot** (Nakala refuse les
> doublons de sha1, sonde → 422). Ajouté un **garde-fou pré-vol
> `ContenuDuplique`** (refus propre avant toute mutation si le set final
> contient deux sha1 identiques — sinon échec partiel au 2ᵉ POST ; handler
> CLI dédié). **Doc d'atomicité tempérée** : la reprise après échec partiel
> n'est pas « transparente » (orphelins distants possibles à confirmer).
> Cleanup mineurs non retenus (3ᵉ `lire_depot` du cache, `plan.sort`).

**Constat (live 2026-06-15).** `pousser_fichiers_item`
(`api/services/nakala_fichiers.py:1021`) modifie les fichiers via
`modifier_depot(doi, files=files_cible)` → `PUT /datas/{id}` qui **remplace
intégralement** `files[]` (H1). Toute la complexité défensive du service
(catégories `orphelins_distants`, `fichiers_fantomes`, `non_actifs_a_retirer`,
exceptions `OrphelinsDetectes`/`FichierFantomeDistant`/`BackfillIncomplet`,
reconstruction d'une liste cible complète incluant les `nakala_only`) existe
**uniquement** parce qu'un PUT incomplet supprime silencieusement les
fichiers omis.

Nakala expose des endpoints **granulaires** (catalogue OpenAPI `/doc.json`),
dont **`POST /datas/{id}/files` confirmé ADDITIF** (vérifié live : un dépôt à
`[A]` + POST `B` → `[A, B]`) et `DELETE /datas/{id}/files/{fileIdentifier}`.
Les utiliser supprimerait le risque de drop silencieux à la racine.

**Sonde préalable — ✓ faite (live apitest 2026-06-15,
`scripts/explorer_files_granulaire_nakala.py`).**
- **`{fileIdentifier}` = le sha1.** `DELETE /datas/{id}/files/{sha1}` →
  **204**, retrait ciblé, les autres fichiers intacts. La donnée fichier
  n'expose **aucun id distinct du sha1** (clés : `name`, `sha1`, `size`,
  `mime_type`, `extension`, `embargoed`, `humanReadableEmbargoedDelay`,
  `description`, `puid`, `format`). → mapping direct sur le
  `Fichier.sha1_nakala` déjà stocké, **aucune colonne nouvelle**.
- **`POST /datas/{id}/files` est additif et NE contrôle PAS l'ordre.** Corps
  = `{sha1}` seul (le schéma `File` n'a **pas** de `name` — le nom est repris
  de l'upload ; le corps accepte aussi `description` et `embargoed`). Réponse
  **200** `{code:200, message:"File added"}`. Ordre relu = **LIFO** (le dernier
  POSTé passe devant), confirmé sur **8 essais dont 4–7 décisifs** (où un tri
  par sha1 aurait prédit l'inverse — ordre indépendant du sha1) → **garder un
  `PUT files[]` final pour fixer l'ordre canonique** (le PUT respecte l'ordre
  envoyé, H5).
- **Cas limites (sondes E/F/G).**
  - **DELETE du dernier fichier → 403, refusé** : impossible de vider un dépôt
    de tous ses fichiers (cohérent avec `PUT files=[]` ignoré, H3). → le
    garde-fou « préserver ≥1 fichier » sur `--retirer-orphelins` est correct.
  - **POST d'un sha1 jamais uploadé / fantôme → 500** « File not found on
    server » (≠ le **404** du `PUT`, H4 — asymétrie entre endpoints). → valider
    en amont que chaque sha1 vient d'un upload réussi.
  - **Re-POST d'un fichier déjà présent → 409 OU 500** selon l'état du stockage
    temporaire (409 si l'upload temp existe encore, **500 « File not found on
    server »** si l'upload a été consommé — cas du `deposer_item`). **Aucun
    effet destructif** (le fichier reste, pas de doublon), mais **code non
    fiable** → faire la détection « déjà présent » **côté client** avant le
    POST, ne pas se reposer sur le code HTTP.
- **Dépôt publié — ✓ sondé (gaté, 2026-06-15).** Nakala **accepte**
  techniquement `POST`/`DELETE` de fichiers sur un dépôt publié (200 / 204,
  sans créer de version) → le garde-fou `DepotPublie` de ColleC est une
  **politique** (protéger les citations DataCite), pas une nécessité technique
  — **confirmé pertinent à garder**. Détail : savoir-api §13.

**Changement proposé.**
- `external/nakala/write_client.py` : `ajouter_fichier(doi, sha1)`
  → `POST /datas/{id}/files` corps `{sha1}` (nom hérité de l'upload) ;
  `supprimer_fichier_donnee(doi, sha1)` → `DELETE /datas/{id}/files/{sha1}`
  (le `{fileIdentifier}` **est** le sha1, donc `Fichier.sha1_nakala`).
- `pousser_fichiers_item` réécrit en opérations ciblées :
  `nouveaux` → `ajouter_fichier` ; `modifies` → `ajouter_fichier` puis
  `supprimer_fichier_donnee` de l'ancien ; `orphelins_distants` (si
  `retirer_orphelins`) → `supprimer_fichier_donnee` ; `nakala_only` et
  `inchanges` → **ne rien faire** (plus besoin de les renvoyer).
- Conséquence : la catégorie `fichiers_fantomes` n'est plus *bloquante*
  (un sha1 fantôme ne casse plus une liste complète) — réévaluer son rôle.

**Critères d'acceptation.**
- Smoke live opt-in (apitest) : dépôt 3 fichiers → modifier 1, ajouter 1,
  retirer 1 via endpoints granulaires → relecture conforme, **les fichiers
  non touchés intacts**.
- Tests unitaires des nouvelles méthodes client (httpx mocké).
- `Fichier.sha1_nakala` mis à jour comme avant ; cache `RessourceExterne`
  invalidé.
- Garde-fou orphelins conservé (intention explicite via `retirer_orphelins`),
  mais ré-exprimé en « je vais DELETE ces N fichiers » plutôt que « je
  reconstruis la liste sans eux ».

**Pièges.**
- **Atomicité** : N appels au lieu d'1 → un échec à mi-parcours laisse un
  état intermédiaire. Prévoir ordre sûr (ajouter avant de supprimer) +
  idempotence à la reprise.
- **Perf** sur gros items (N round-trips) — acceptable, mais à mesurer.
- **Ordre** : confirmé **LIFO** (sonde C) — l'additif ne préserve **pas**
  l'ordre voulu. Finir par un `PUT files[]` pour fixer l'ordre canonique
  (H5 garantit que le PUT respecte l'ordre envoyé).
- **Doublon sha1 / sha1 fantôme** : re-POST d'un fichier déjà présent →
  **409 ou 500** selon l'état du stockage temporaire ; sha1 jamais uploadé →
  **500**. Codes non fiables et non destructifs → **détecter « déjà présent »
  et valider les sha1 côté client** avant le POST, ne pas se reposer sur le
  code HTTP de Nakala.
- Ne pas casser le journal `OperationPushNakala` (passe 24) qui snapshot le
  `files[]` avant/après.

---

## T3 — Surfacer `payload.validationErrors` dans les erreurs client `✓` · P2 · risque faible

> **✓ LIVRÉ.** Helper partagé `client.detail_erreur_nakala(reponse)` qui annexe
> `payload.validationErrors` (le détail par champ d'un 422) au message
> générique. Branché dans les **deux** `_verifier_statut` (lecture `client.py`
> + écriture `write_client.py`) — factorisé plutôt que dupliqué. Défensif :
> payload absent / non-dict / liste vide / corps non-JSON → message générique
> seul. Tests : helper direct (cas défensifs) + 422 avec/sans validationErrors
> côté écriture ET lecture (466 tests nakala verts).

**Constat (live 2026-06-15).** Un `422` Nakala porte le détail par champ dans
**`payload.validationErrors`** (ex. `["The metadata http://nakala.fr/terms#title
is required."]`). Or `write_client._verifier_statut`
(`external/nakala/write_client.py:120-130`) ne lit que
`charge.get("message") or charge.get("error")` → l'utilisateur voit le
message générique « Data could not be submitted because of invalid data »,
sans savoir **quel champ** pose problème.

**Changement proposé.**
- Dans `_verifier_statut` (et son jumeau lecture `client.py` si pertinent),
  après extraction de `detail`, lire `charge.get("payload", {}).get(
  "validationErrors")` (liste) et l'annexer au message de
  `NakalaSoumissionInvalide` quand elle est présente.

**Critères d'acceptation.**
- Test unitaire : réponse 422 mockée avec `payload.validationErrors` → le
  message de l'exception **contient** les libellés de champ.
- Réponse 4xx sans `validationErrors` → comportement inchangé (robustesse).

**Pièges.** `payload` peut être absent ou non-dict ; rester défensif. Ne pas
logguer de PII (les libellés sont des URIs de propriété, sans donnée).

---

## T4 — Push de métadonnées granulaire (`POST/DELETE …/metadatas`) `☐` · P2 · risque élevé

> **Sonde préalable ✓ faite** (`scripts/explorer_metadatas_granulaire_nakala.py`,
> live apitest 2026-06-19). **Décision d'implémentation non prise** : la voie
> est techniquement viable, mais c'est une réécriture du cœur du push de
> métadonnées (`pousser_item`/`diff_push`) — à arbitrer vs le `PUT metas[]`
> actuel qui fonctionne.

**Constat (live 2026-06-19).** Le push de métadonnées passe aujourd'hui par
`PUT /datas/{id}` `metas[]` qui **remplace intégralement** la liste — d'où la
machinerie `diff_push` + **canonicalisation des créateurs** (Nakala enrichit
les créateurs au stockage → faux diff sinon). Les endpoints granulaires
existent et ont été sondés :

- **`POST /datas/{id}/metadatas` = ADDITIF** (corps = une meta `{propertyUri,
  value, lang?, typeUri?}` → 201) : ajoute sans toucher le reste.
- **`DELETE /datas/{id}/metadatas` granulaire À LA VALEUR** (corps = la meta
  exacte → 200 « 1 metadata deleted ») : retire la valeur ciblée, garde les
  autres valeurs du `propertyUri`. Pas d'id propre — identification par tuple ;
  `typeUri` distant relu = **null** (nullifié au stockage).
- Sur un scalaire (`nkl:title`), POST **crée un doublon** (n'écrase pas) →
  update d'un scalaire = DELETE+POST. DELETE d'un champ obligatoire (titre
  unique) → 422 « is required ». propertyUri inconnu → 500.
- Détail exhaustif : `nakala-savoir-api.md` Partie I §2 (*Métadonnées
  granulaires*).

**Changement proposé.** Réécrire `pousser_item` en opérations granulaires
(comme T2 pour les fichiers) :
- `write_client` : `ajouter_meta(doi, meta)` (`POST …/metadatas`),
  `supprimer_meta(doi, meta)` (`DELETE …/metadatas`, corps = la meta) ;
- diff par **tuple `(propertyUri, value, lang)`** (ignorer `typeUri`,
  nullifié) : metas ajoutées → POST ; retirées → DELETE ; inchangées →
  **ne pas toucher** ;
- update d'un **scalaire obligatoire** (titre/type) = **POST-new puis
  DELETE-old** (le DELETE de l'unique valeur est refusé en 422) ;
- conséquence : les **créateurs inchangés ne sont jamais renvoyés** → la
  canonicalisation de `diff_push` devient inutile sur ce chemin.

**Critères d'acceptation.**
- Smoke live opt-in (apitest) : dépôt → modifier une valeur multi-valuée
  (un sujet) + le titre → push granulaire → relecture conforme, **metas non
  touchées intactes**, **pas de doublon** de titre.
- Tests unitaires des 2 méthodes client (httpx mocké).
- Diff robuste au `typeUri` null distant ; matching `lang` correct
  (RFC5646, cf. bug #422).

**Pièges.**
- **Atomicité** : N appels (comme T2) — ordre sûr (POST-avant-DELETE pour un
  scalaire requis), reprise idempotente.
- **Codes non fiables** : propertyUri inconnu → 500 (pas 422) → valider en
  amont (déjà couvert par `SLUG_TO_NAKALA`).
- **Risque/effort élevé** : réécriture du cœur du push vs `PUT` qui marche →
  ne pas se lancer sans bénéfice concret (un round-trip créateur récalcitrant,
  un gros item où le PUT complet coûte). Garder le `PUT metas[]` en fallback.
- Ne pas casser la dérive (`modDate`) ni le re-pull de `pousser_item`.

---

## Opportunités secondaires (repérées au sondage, à arbitrer plus tard)

Plus légères, pas de ticket détaillé tant qu'un besoin concret n'émerge pas :

- **S1 — Vocabulaires comme source de vérité** (`P2`) — ✓ **sonde de parité
  faite (2026-06-15, `scripts/verifier_parite_vocabulaires_nakala.py`,
  lecture seule) : RAS.** 29/29 types COAR du snapshot ColleC acceptés au
  dépôt, toutes les projections `type_coar_pour_nakala` ⊆ `depositTypes`, et
  les 57 `propertyUri` de `SLUG_TO_NAKALA` ⊆ les 60 de `/vocabularies/
  properties` (⚠️ utiliser `/properties` — 60 URIs complètes — et **non**
  `/properties/details` dont la clé `uri` = le namespace). ✓ **Promue en test
  de non-régression** : `tests/test_nakala_vocabulaires_integration.py`
  (opt-in `-m integration`, 3 assertions ⊆ live). Rejouer après toute évolution
  de `SLUG_TO_NAKALA` / `TYPES_COAR_OPTIONS` / du snapshot COAR.
- **S2 — Liens sortants autoritatifs** — ✓ **LIVRÉ** (réinterprété). Le `uri`
  fourni par Nakala (`doi.org/{doi}` pour une **donnée**,
  `nakala.fr/collection/{doi}` pour une **collection**) est trivialement
  reconstructible — la valeur réelle était la **cohérence/justesse** des liens
  construits. Audit : `lien_doi` (donnée → `doi.org/{doi}`) correct, mais
  `synthese_fonds.html` liait une **collection** vers `nakala.fr/{doi}`
  (manque `/collection/` → route vers une donnée, lien cassé). Corrigé vers
  `nakala.fr/collection/{doi}` (forme du `uri` que `GET /collections` renvoie,
  savoir-api §3) + garde-fou test (`test_synthese_fonds_doi_visible_dans_rendu`
  qui asseyait l'ancienne forme cassée — inversé). Aucun autre lien sortant
  fautif (audit `grep` complet). **Capturer le champ `uri` est inutile**
  (redondant avec la reconstruction) — non fait à dessein.
- **S3 — Lire `collectionsIds` au pull** — ✓ **LIVRÉ.**
  `DepotNakala.collections_ids` capte le champ ; `rapatrier` réconcilie via
  `_reconcilier_collections_nakala` : pour chaque DOI, lie l'item à la
  Collection ColleC dont `doi_nakala` matche (junction `ItemCollection`,
  idempotent, sans commit propre → atomique avec le cache ; rejoue au re-pull
  d'un item déjà présent). **Ne crée aucune Collection** : un DOI sans miroir
  ColleC ressort en `collections_inconnues` (signalé, jamais auto-créé — scope
  lecture). Surfacé dans `RapportRapatriement` + CLI `nakala rapatrier`
  (texte + JSON). **Passe de revue** : matching DOI **normalisé des deux
  côtés** (`_resoudre_collections_par_doi` — tolère un `doi_nakala` stocké en
  forme URL) ; **miroir du fonds exclue** du rapport (déjà liée par
  `creer_item`, sinon bruit ×N sur un pull collection) ; **aperçu dry-run**
  (résolution lecture seule, le preview liste ce qui serait rattaché) ;
  **additif assumé** (rejoue l'appartenance Nakala, préserve les
  appartenances ColleC-only, ne retire jamais — une appartenance retirée
  manuellement mais toujours sur Nakala réapparaît au pull). Tests : mapper +
  6 tests pull (connu/inconnu, idempotence sans doublon + persistance,
  aperçu dry-run, exclusion miroir, normalisation URL↔nu).
- **S4 — `GET /datas/{id}/citation`** — ✓ **LIVRÉ.** Citation
  bibliographique prête à l'emploi surfacée des **deux** côtés :
  `ClientLectureNakala.citation(doi)` (tolère chaîne JSON / texte / vide) ;
  CLI `nakala citer <doi> [--format text|json]` + ligne « Citation » dans
  `nakala montrer` (chargée seulement si le dépôt est `published`) ; fiche
  web `/item/<cote>` = section « Citation Nakala » chargée **à la demande**
  via HTMX (route `GET /nakala/item/<cote>/citation`, partial
  `nakala_citation.html`) car Nakala est lent (~3-5 s) — pas de fetch à
  chaque rendu. Best-effort (toute erreur Nakala → message, jamais 500).
  Tests : client (4) + CLI (4) + web (4).
- **S5 — `PUT /datas/{id}/status/{status}`** — ✓ **sondé (gaté), décision :
  garder l'actuel.** L'endpoint dédié **fonctionne** : `PUT
  /datas/{id}/status/published` (sans corps) → **204**, publie et
  **préserve les metas** (`av.metas == ap.metas`, re-sondé 2026-06-15). Il
  découple publication / écriture de metas. Mais `publier_item` re-pousse
  volontairement les metas locales (`PUT /datas {metas, status}`) — aligné
  sur le **principe n°1** (la base locale fait foi → on publie ce que ColleC
  a). **Décision : ne pas basculer** (la bascule publierait l'état distant
  tel quel, possiblement périmé vs local). Bonus du run : publier ne crée
  pas de version, et muter les fichiers d'un dépôt publié est techniquement
  accepté par Nakala (→ garde-fou `DepotPublie` = politique, pas nécessité —
  à garder). Cf. savoir-api §13.
- **S6 — Contraindre le vocabulaire de licences au SPDX** — ✅ **LIVRÉ**
  (2026-06-18, offline). Sondé 2026-06-15 : `nkl:license` est validé contre
  le set SPDX (`CC-BY-4.0`, `MIT`, `CC0-1.0`, `etalab-2.0`, `GPL-3.0-only`
  OK ; code bidon/vide → 422). **Piège évité** : `licences_spdx()` est la
  liste SPDX **complète**, pas le sous-ensemble Nakala — or Nakala accepte
  `etalab-2.0` qui **n'est pas** un code SPDX. Valider « rejeter si absent de
  SPDX » aurait donc **bloqué une licence valide**. Implémentation sûre :
  `reference.loaders.licence_reconnue()` = SPDX ∪ `LICENCES_NAKALA_EXTRAS`
  (`{etalab-2.0}`, extensible) ; `verifier_pre_export(..., valider_licence=True)`
  (export Nakala uniquement, pas DC) **signale** une `metadonnees.licence` /
  `rights` non reconnue dans `valeurs_non_mappees` — **jamais bloquant** (le
  set non-SPDX peut être incomplet → faux négatif acceptable, faux positif
  exclu). Surfacé dans `_afficher_rapport_export` sous « Valeurs non
  canoniques » (gap préexistant comblé : type_coar / langue n'étaient pas non
  plus affichés). 8 tests (7 unit `test_rapport_licence.py` + 1 CLI). Doc :
  `reference/exports.md`, `guide/cli/exporter.md`.
- **S7 — Transcription par fichier (`Fichier.description_externe`)** —
  *Depuis TRA-1 (2026-12-16), ce champ n'est plus la transcription : c'est la
  description du fichier sur Nakala, modifiable dans le panneau des fichiers
  (route renommée `POST /item/<cote>/fichiers/<id>/description-nakala`) ; le
  texte des pages vit dans `page_fichier`.* Historique :
  **fondation LIVRÉE** (2026-06-16, offline) ; finition différée. Livré :
  colonne ORM `Fichier.description_externe` (TEXT) + migration `u9y0z1a2b3c4` ;
  **capture au pull** (`materialiser_fichiers_nakala` + `FichierNakala.description`
  lisent le `description` distant) ; **surfaçage lecture** `montrer fichier`
  (text + JSON). Tests mockés (modèle, pull, mapper, CLI).
  **UI d'édition LIVRÉE** (2026-06-16) — **décision UX tranchée : pattern
  annotations** (édition sur le viewer de catalogage, lecture seule dans la
  liseuse ; le code montre que la liseuse rend déjà les annotations en lecture
  seule, l'édition vit sur `/item/<cote>/visionneuse`). Livré : route
  `POST /item/<cote>/fichiers/<id>/transcription` (anti-confused-deputy, vide →
  None, garde lecture-seule 423) + `FichierResume.description_externe` + panneau
  flottant `<details>` éditable (form PRG, sans JS) sur le viewer catalogage.
  **Affichage lecture seule dans la liseuse LIVRÉ** : rendu dans le dispatcher
  `visionneuse_consultation` (param `transcription_lecture`) → voyage avec le
  swap HTMX `#zone-visionneuse` (la colonne méta gauche n'est pas swappée) ;
  panneau `<details>` lecture seule, auto-masqué si pas de transcription,
  replié pour les non-images. 8 tests (édition + liseuse + partial swap).
  ✅ **Vérifié en navigateur** (2026-06-16, base demo) : aux largeurs d'usage,
  pas de chevauchement panneau transcription (bas-gauche) ↔ Annoter / panneau
  annotations (haut-droite) ↔ contrôles OSD (haut-gauche). Dégradation cosmétique
  seulement sous ~700px (toute l'UI 3 zones l'est à cette largeur — hors scope).
  **Intégration push LIVRÉE** (2026-06-17, offline, **design probe-independent**) :
  `deposer_item` porte la `description` par fichier au `POST /datas` ;
  `_reordonner_files` la porte au `PUT /datas/{id}` ; `comparer_fichiers_item`
  détecte une **divergence description-seule** (sha1 identique, transcription
  éditée) via `descriptions_divergentes` → un push propage l'édition même sans
  changement de binaire. CLI `comparer-fichiers` / `pousser-fichiers` surfacent
  la nouvelle catégorie (text + JSON). 9 tests offline.
  **Règle anti-wipe indépendante de la sonde** : le PUT émet la transcription
  LOCALE si elle existe, **sinon préserve la valeur distante re-lue** — donc un
  push ne peut jamais effacer une description distante, que Nakala efface ou
  préserve les clés `files[i]` omises. La sonde *omit-vs-wipe* devient une
  **confirmation, pas un prérequis** (le design ne dépend pas de sa réponse).
  `embargoed` (non modélisé par ColleC) est préservé par le même mécanisme.
  **Limite assumée** : on ne peut PAS encore **effacer** une transcription
  distante depuis ColleC (vider `description_externe` localement préserve la
  distante — c'est l'anti-wipe). Ce cas n'est donc pas classé en divergence
  (sinon faux signal « à pousser » + non-convergence). L'effacement distant
  sera débloqué par la sonde omit-vs-wipe (savoir si Nakala traite `""` /
  l'omission comme un effacement).
  **Smoke live + sonde omit-vs-wipe : ✅ FAIT (2026-06-18, apitest revenu)** —
  2 tests d'intégration : `test_description_par_fichier_round_trip_live`
  (dépôt `description_externe` → re-lecture identique, unicode compris) +
  `test_anti_wipe_description_au_push_fichiers_live` (un push de fichier
  préserve la description). **Sonde omit-vs-wipe → WIPE** : un `PUT files[]`
  qui omet (ou vide `""`) la clé `description` la met à `null` côté Nakala
  (cf. `nakala-savoir-api.md` H12). Donc l'anti-wipe est confirmé
  **nécessaire**, ET l'**effacement distant devient faisable** par omission
  → futur chemin d'effacement explicite (lever la « Limite assumée »
  ci-dessus). Viabilité déjà confirmée en lecture (sonde 2026-06-15) :
  round-trip à l'identique (unicode compris), ajout **APRÈS dépôt sans
  re-upload** (`PUT {files:[{même sha1, +description}]}`). ⚠️ Limite Nakala :
  **aucune métadonnée structurée par fichier** (champs extra / `metas[]` par
  fichier droppés) — seul `description` (texte) + `embargoed` round-trippe. Cf.
  CLAUDE.md *Questions ouvertes* (H11) et savoir-api §4.
  **Articulation avec le futur module OCR** : `description_externe` est la
  couche **texte plat publiable** d'un scan (humain, → Nakala) ; le module OCR
  produira `OcrPage.texte_brut` (machine, ALTO + coords/confiance, local). Même
  granularité (un scan), provenance différente : l'OCR *alimente*
  `description_externe` (projection ordre de lecture, relue), ne le remplace pas.
  FTS à réconcilier. Détail :
  [`ocr-module-future.md`](ocr-module-future.md) § *Articulation avec
  `Fichier.description_externe`*.
- **S8 — Relations donnée↔donnée (`relations[]`)** — **caractérisé, non
  trivial** (sonde 2026-06-15). Une relation (`{type, repository, target}`,
  ex. `IsPartOf`) exige que la **source soit publiée** ET, pour une cible
  Nakala, que la **cible soit publiée et existante** (DOI inexistant → 422 ;
  cible **externe** type `hal` = non validée, libre). Unidirectionnel (pas
  d'inférence du revers). **Conséquence** : on ne peut **pas** poser de
  relations pendant un batch de dépôts `pending` — il faudrait une **3ᵉ passe
  post-publication** (déposer → publier → relier). L'appartenance
  Fonds/Collection passe déjà par `collectionsIds` (OK dès le dépôt) ; les
  relations donnée↔donnée ne seraient utiles que pour des liens sémantiques
  (numéro `IsPartOf` périodique, version, citation) — feature V2+ si besoin
  réel. Cf. savoir-api §6. ⚠️ **Point à vérifier** : le `type` est-il validé
  contre un vocabulaire strict ? (cf. § À vérifier ci-dessous).

---

## #4 Versioning fichiers — caractérisé (pas de chantier ColleC)

Le « versioning fichiers » longtemps listé comme chantier ouvert est
**résolu par l'observation** (cycle live 2026-06-15, dépôt sacrifié
`10.34847/nkl.66bc6vvi`) : **Nakala versionne automatiquement**. Sur un
dépôt **publié**, chaque mutation de fichier (`POST`/`DELETE …/files`) crée
une version `.vN` (`version` incrémenté, `/versions` enrichi) ; les éditions
de **metas** mutent en place (pas de version) ; sur **pending**, rien ne
versionne. Les versions snapshotent les **fichiers** (les metas sont
partagées sur toutes les versions). Détail : savoir-api §7.

**Conséquence** : ColleC n'a **pas** à construire de gestion de versions —
Nakala s'en charge. Le seul point d'attention est que `pousser_fichiers_item`
en mode granulaire crée **une version par opération** (POST + DELETE + PUT
réordonnancement) sur un dépôt publié → le garde-fou `DepotPublie` (défaut)
évite la prolifération de `.vN`.

**Approfondissement live (2026-06-15, confirmations) :**
- **Un seul `PUT files[]` = 1 version** (delta +1 quel que soit le nombre de
  fichiers changés) → le conseil « regrouper en un PUT pour le chemin
  `--force-published` » est **validé** (vs N versions en granulaire).
- **Retrait de fichier = logique, pas physique** : un fichier retiré reste
  téléchargeable par sha1 via le DOI de base ET versionné → un push qui
  retire des fichiers **ne perd pas la donnée** côté Nakala (atténue la dette
  « journaliser les retraits » : récupérable).
- **Citation non testable sur apitest** (403 « not citable » sur publié) →
  validation réelle de S4 reportée à la prod.

**Améliorations possibles si besoin réel** (non prioritaires) : exposer
l'historique `/versions` en lecture sur la fiche item ; basculer le chemin
`--force-published` sur un `PUT files[]` unique (1 version au lieu de N).

---

## À vérifier (sondes en attente)

- **V1 — Vocabulaire des `type` de relation (S8)** : ✅ **résolu (live apitest
  2026-06-20)** via `scripts/explorer_relations_type_nakala.py`. Le `type` est
  un **vocabulaire FERMÉ, STRICT et sensible à la casse** : un type inconnu →
  **422** « Unknown relation type. The available relations are : … » qui
  **énumère les 38 types DataCite** acceptés ; `ispartof` (minuscule) vers une
  cible neuve → **422** (la casse compte), `IsPartOf` → « 1 relation added ».
  Constats annexes : (a) **dédup par cible** qui court-circuite la validation
  du `type` (re-poster vers une cible déjà reliée → 200 « no relation added »
  sans examiner le type) ; (b) `DELETE /datas/{id}/relations` **purge toutes**
  les relations (ignore le corps). **Impact ColleC** : si les relations sont un
  jour implémentées, valider le `type` contre la liste avant envoi, **sans
  normaliser la casse**. Détail dans `nakala-savoir-api.md` § *Relations entre
  données*.
  **Rectification** : une sonde antérieure (2026-06-18) avait conclu « LAX »
  **à tort** — elle postait les 3 types vers `d5dduly8`, **cible déjà reliée**
  à la source, donc le `200 « no relation added »` de la **dédup-par-cible**
  masquait la validation du type. La re-sonde sur **cibles neuves**
  (`explorer_relations_type_nakala.py`, auto-restaurante) tranche : **STRICT**
  (422 + liste des 38 types). C'est exactement le cas T4 du script.

Aucune sonde apitest restante en attente.

---

## Audit de parité apitest ↔ production — Volet A ✅ · Volet B ✅ · P2

> **Volet A livré (lecture seule, 2026-06-20)** —
> `scripts/audit_parite_prod_nakala.py` (clé d'un vrai compte Huma-Num,
> GET only + listing `readable`, **zéro pollution**). Le script interroge
> prod ET apitest et diffe. **Résultats** :
> - **Parité confirmée (identique prod ↔ apitest)** : forme `GET /datas/{id}`
>   (21 clés, **champs de modération `lastModerator…` présents des deux côtés**),
>   vocabulaires (`licenses` 620, `datatypes` 29, `languages` 10), corps
>   d'erreur 404 (`code/message/payload`), `…/versions` (200), **IIIF
>   `info.json`** (200), **OAI `/oai2` Identify** (200 `text/xml`).
> - **Divergences (attendues, hors contrat d'API)** : (1) 🎯 **citation** —
>   prod `…/citation` publié → **200 + citation réelle** (APA + `doi.org`),
>   apitest → **403** « not citable » → S4 validé contre la prod ; (2) **rôles**
>   — compte prod `ROLE_USER`, compte de test apitest `ROLE_USER +
>   ROLE_MODERATOR`.
> - **Constats méthodo annexes** : `/search` renvoie des identifiants **non
>   GETtables** en direct (index ≠ store) → échantillonner via la liste
>   `readable` ; le bon endpoint OAI est **`/oai2`** (pas `/oai`) ;
>   `/vocabularies/countries` → 404 des deux côtés (chemin inexistant).
>
> **Volet B livré (écriture, 2026-06-20)** —
> `scripts/audit_parite_prod_volet_b.py` (via les **vrais services ColleC**
> `deposer_item`/`pousser_item`/`ajouter_fichier`/…, **UN dépôt `pending`
> jamais publié, supprimé en fin** → 404 confirmé, zéro résidu). **Tout le
> chemin d'écriture de ColleC se comporte à l'identique sur prod** :
> - dépôt `POST /datas` (pending) ; **enrichissement créateur** `{authorId,
>   fullName, givenname, orcid, surname}` (#2) ; **langue `spa`→`es`** (#422) ;
> - **round-trip `PUT /datas` IDEMPOTENT** — 0 diff juste après dépôt et après
>   une modif de titre poussée puis relue. C'était le risque n°1 (si prod
>   enrichissait les créateurs autrement, `diff_push` ferait de faux diffs à
>   l'infini) : **levé** ;
> - **fichiers granulaires** `POST/DELETE …/files` (additif, retrait ciblé par
>   sha1) ; **description par fichier** préservée (H11) ; **embargo** normalisé
>   (`…T00:00:00+01:00` + `humanReadableEmbargoedDelay {y,m,d}`) ;
> - **suppression** d'un pending → 404.
>
> **Volet B niveau collection livré** —
> `scripts/audit_parite_prod_volet_b_collection.py` (collection `private` + item
> `pending`, supprimés en fin) : `deposer_collection` OK, `GET /collections`
> (17 clés), **`pousser_metadonnees_collection` round-trip IDEMPOTENT** (0 diff
> après dépôt ; modif titre appliquée puis re-push 0 diff — la **fusion**
> préservant les metas non modélisées tient sur prod), `DELETE /collections` OK.
>
> **Parité vocabulaire émis** — `verifier_parite_vocabulaires_nakala.py` contre
> prod : 29 types COAR projetés + 57 `propertyUri` émis par ColleC **⊆** live
> (depositTypes 29 / properties 60). Aucune dérive.
>
> **Constats opérationnels prod (≠ apitest, plus stable)** : TLS timeouts épars ;
> un **500 transitoire** sur `PUT /collections` (non reproduit ; PUT validé 204
> par ailleurs) ; **cohérence éventuelle au DELETE** (un `DELETE /datas` a
> renvoyé 404 alors que la donnée persistait → re-GET + retry l'ont supprimée).
> → ColleC : prévoir retry sur 5xx transitoires + vérifier les suppressions par
> relecture pour les opérations massives sur prod.
>
> - **Non rejoué sur prod** (irréversibles) : publication, relations
>   donnée↔donnée (gated publication), versioning `.vN` — présomption de parité
>   par identité du logiciel + sondes apitest (V1 relations sur apitest, §
>   *À vérifier*).

**Objectif.** Tous les constats de `nakala-savoir-api.md` ont été validés
contre **`apitest.nakala.fr`**. Vérifier s'ils valent **à l'identique** sur
la **production** `nakala.fr`, documenter les divergences, et **documenter
fidèlement les deux** instances.

**Contrainte dure.** La prod ne se teste **pas** comme apitest : pas de
compte public jetable, DOI réels (DataCite minté à la publication =
**irréversible**), **interdiction de polluer**. « Tout retester » à
l'identique est donc impossible sur prod.

**Hypothèse de départ.** apitest et prod font tourner le **même logiciel**
Nakala → le contrat d'API (formes de réponses, endpoints, validations,
vocabulaires) est *attendu identique*. Les divergences plausibles se
concentrent sur ce qu'apitest ne peut pas montrer.

**Divergences plausibles à confirmer :**
- **Citation / DataCite** : prod mint un vrai DOI → la citation fonctionne
  (apitest = « not citable »). *La* différence connue.
- **Modération** : workflow `moderated` (champs `lastModerator`…) peut-être
  actif en prod là où apitest auto-publie.
- **Comptes & permissions** : pas de compte public en prod ; la clé de test
  `ROLE_MODERATOR` n'existe pas → comportements liés aux droits.
- **Quotas / throttling** éventuels.

**Méthodo — deux volets :**
- **A — lecture seule sur prod (sûr, zéro pollution)** : sur des DOI publics
  existants, re-vérifier formes de réponses (`GET /datas`, `/collections`,
  `/versions`), vocabulaires (`depositTypes`, `licenses`, `languages`),
  corps d'erreur (404/401/422), IIIF, OAI, `/search`, **citation réelle**,
  téléchargement. Comble les trous « production-only » de la doc actuelle.
- **B — écriture (risqué, à éviter sur prod)** : dépôt, publication,
  relations, versioning, embargo, validation licences. Options : (a) **un
  seul dépôt sacrificiel** sanctionné par l'institution (`pending` →
  supprimable ; **ne pas publier** = pas de DOI réel minté) ; (b)
  **présomption d'identité** (même code) et ne sonder que les divergences
  crédibles.

**Livrable.** Enrichir `nakala-savoir-api.md` d'une distinction
**apitest / prod** (les constats sont déjà datés « vérifié apitest » → ajouter
« confirmé prod » ou « diffère : … »). Réutiliser le pattern des scripts de
sonde existants (`scripts/explorer_*_nakala.py`) avec `NAKALA_HOST=https://
api.nakala.fr` + `NAKALA_API_KEY=<clé prod réelle>`.

**Prérequis.** ~~Clé API d'un vrai compte Huma-Num~~ obtenue → **Volets A
et B faits** (cf. encadrés ci-dessus). Volet B mené avec **un seul dépôt
`pending` jamais publié, supprimé automatiquement** (zéro résidu) — pas de
DOI DataCite minté. **Reste hors scope** (irréversible) : publication réelle,
relations donnée↔donnée, versioning `.vN` sur prod ; couverts par présomption
d'identité logicielle + sondes apitest.

---

## Rafraîchir les notices déjà importées (backfill des découvertes API) `☐` · P3

**Objectif.** Les notices (fiches d'items) rapatriées de Nakala l'ont été à
**différents moments** du chantier (P1 → P1.5 → P3+b). Le sondage live a fait
émerger, *en cours de route*, plusieurs choses que ColleC sait désormais
extraire ou corriger — mais les notices importées **avant** chaque découverte
ne les reflètent pas. À un moment (après stabilisation, idéalement après
l'audit de parité prod), il faudra repasser sur les fonds déjà importés pour
**uniformiser** leur contenu avec l'état courant de l'extraction.

**Ce qui mérite un backfill** (chaque ligne = une découverte postérieure à
certaines importations) :

- **Fichiers matérialisés** (T2.5) : items rapatriés avant T2.5 n'ont pas de
  `Fichier` avec `iiif_url_nakala` / `sha1_nakala` → non navigables dans la
  visionneuse.
- **`collectionsIds`** (S3) : rattachements de collection Nakala non
  réconciliés sur les notices antérieures à S3.
- **Description par fichier** (S7) : `Fichier.description_externe` non
  rétro-rempli depuis le `description` distant pour les fichiers matérialisés
  avant S7.
- **`sha1_nakala`** (P3+a) : la migration `s7w8x9y0z1a2` backfille depuis
  `metadonnees["sha1"]`, mais seulement pour les fichiers déjà matérialisés —
  les items jamais matérialisés restent à traiter.
- **Type COAR / langue** : si des notices ont été figées avant les
  normalisations (`c_2659` au lieu du faux `c_3e5a` — migration
  `r6v7w8x9y0z1` ; langue ISO 639-3), vérifier qu'elles sont bien à jour.

**Piège outillage.** `rafraichir` / `rafraichir-collection` re-pull les
**métadonnées de l'item** (diff documentaire, dry-run par défaut, champs
ColleC-only préservés) mais **ne re-synchronisent pas les fichiers** (note
P1.5c). Donc le backfill **niveau fichier** (matérialisation T2.5, description
S7, `sha1_nakala`) ne passe **pas** par `rafraichir` tel quel : il faut soit
un re-`rapatrier` ciblé, soit une passe dédiée qui ré-exécute
`materialiser_fichiers_nakala` sur les items déjà liés (sans recréer l'item).
À spécifier avant le chantier.

**Cas concret.** Le corpus de test **Por Favor** (173 items, 7454 fichiers
Nakala-only) est le candidat naturel pour valider la passe — il a traversé
tout le chantier P1→P3 et concentre donc le plus d'hétérogénéité d'import.

**Trigger.** Après l'audit de parité prod (ci-dessus) et une fois l'extraction
stable, lancer la passe en dry-run d'abord, fonds par fonds. Pas urgent tant
que les notices concernées ne sont pas activement consultées/exportées.

---

## Référence

- Savoir API complet (constats, endpoints, vocabulaires) :
  [`nakala-savoir-api.md`](nakala-savoir-api.md).
- Architecture / phasage : [`nakala-depot-future.md`](nakala-depot-future.md).
- Backlog niveau collection : [`backlog-nakala-collection.md`](backlog-nakala-collection.md).
- Code : `src/archives_tool/external/nakala/`,
  `src/archives_tool/api/services/nakala_depot.py`, `nakala_fichiers.py`.
