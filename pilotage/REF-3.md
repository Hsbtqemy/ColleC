---
chantier: REF-3
statut: livré
---

# REF-3 — htmx 4 sur toute l'interface

**Arrêté sur** — relecture du lot 4 (`aec292c`, 11 décembre) : ligatures dans la clé
dérivée, URL `javascript:` refusées par le garde-fou ; après les règles du § 5
(`49bcb80`). Les deux arbitrages sont tranchés : pas de morph, Annotorious renvoyé à
TRA-1. Chantier clos.

## Reste

### Migration
- [x] `package.json` épingle htmx 4 ; plus aucun nom d'événement 1.x dans `static/js/`
- [x] Les écouteurs d'événements HTMX sont regroupés dans un seul module
- [x] Les erreurs 4xx/5xx d'une requête HTMX arrivent en fragment `role="alert"`, et
  le JSON reste servi aux autres clients

### Édition en ligne
- [x] Item, collection et fonds s'éditent par un éditeur rendu serveur ;
  `inline_edit.js` est supprimé
- [x] Une valeur refusée revient avec la saisie et le motif en 422 ; un conflit de
  version répond 409 ; la lecture seule 423
- [x] L'édition d'une valeur s'ouvre aussi au clavier (pas seulement au double-clic),
  sur item, collection et fonds

### Règles du § 5
- [x] Chaque `hx-get` de navigation garde un `href` réel et `hx-push-url`
- [x] Les en-têtes de tri reçoivent le focus clavier et s'activent à Entrée
- [x] Aucun `<script>` en ligne ni gestionnaire `on…=` dans les gabarits
- [x] Un en-tête anti-CSRF est posé par `hx-headers` sur le `<body>` et vérifié côté
  serveur pour toute écriture

### Tests en navigateur
- [x] Des tests Playwright (marqueur `e2e`, exclus par défaut) rejouent le scénario
  de l'essai : Entrée, Échap, clic ailleurs, Annuler, état, date, conflit, tri,
  panneau Colonnes, liseuse ; plus clavier seul, collection, fonds, refus 422
- [x] Un test charge les pages sous une CSP stricte sans violation dans la console

### Arbitrages
- [x] Vérifier que le morph de htmx 4 conserve le focus là où on s'en sert, ou
  décider de ne pas s'en servir — décidé : pas de morph (aucun usage)
- [x] Trancher Annotorious 2.7 ou 3 avant d'investir dans l'annotation — renvoyé à
  TRA-1, qui porte la case

## Contexte

Piège relevé par l'essai et raté par `upgrade-check` : `htmx:after:swap` part de
l'élément déclencheur, plus de la cible (`event.detail.ctx.target`). Seul le test en
navigateur l'a vu. Repartir de la branche de l'essai plutôt que de refaire.

Les tests en navigateur sont vérifiés par mutation : remettre `htmx:afterSwap` dans
le panneau Colonnes fait échouer son test ; retirer l'ouverture à Entrée ou le retour
du focus fait échouer le test clavier.

Lot 4 (`49bcb80`) : la vérification « toute écriture » ne peut pas reposer sur le
seul en-tête, car un `<form method=post>` classique ne pose aucun en-tête. Règle reprise
de BéDéditeur (SEC-2) : l'en-tête OU `Sec-Fetch-Site: same-origin`. La CSP des tests
est stricte pour les scripts ; elle permet encore `style-src 'unsafe-inline'` tant que
REF-5 n'a pas retiré les styles en ligne (et le `<style>` de la visionneuse PDF).
Vérifié par mutation : un script remis en ligne fait échouer le test CSP.

Trouvé en route (corrigé dans `1ec5997`) : la whitelist d'édition des collections
listait 8 colonnes que `FormulaireCollection` ne porte pas (éditeur, ISSN, dates…) ;
un POST y répondait 500. Elles restent en base sans être éditables nulle part dans
l'interface : à trancher si l'on veut les exposer (formulaire + synthèse).

Clôture (11 décembre) : aucun gabarit ni module n'utilise le morph ; les échanges
restent des `innerHTML` / `outerHTML`, dont le focus est rendu explicitement. Le jour
où un échange voudrait garder l'état d'un formulaire, le morph se réessaie avec un
test de focus en navigateur. Annotorious 2.7 ou 3 se tranche dans TRA-1, où
l'annotation est cadrée (case « Annotorious 2.7 ou 3 est tranché avant d'étendre les
zones »).
