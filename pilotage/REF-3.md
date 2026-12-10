---
chantier: REF-3
statut: interrompu
---

# REF-3 — htmx 4 sur toute l'interface

**Arrêté sur** — essai repris sur dev et nettoyé, erreurs 422/500 couvertes en plus
(`c762f1d`), puis tests en navigateur Playwright, scénario de l'essai 10/10
(`ccdf09d`), 10 décembre. Prochain lot : regrouper les écouteurs HTMX.

## Reste

### Migration
- [x] `package.json` épingle htmx 4 ; plus aucun nom d'événement 1.x dans `static/js/`
- [ ] Les écouteurs d'événements HTMX sont regroupés dans un seul module
- [x] Les erreurs 4xx/5xx d'une requête HTMX arrivent en fragment `role="alert"`, et
  le JSON reste servi aux autres clients

### Édition en ligne
- [ ] Item, collection et fonds s'éditent par un éditeur rendu serveur ;
  `inline_edit.js` est supprimé
- [ ] Une valeur refusée revient avec la saisie et le motif en 422 ; un conflit de
  version répond 409 ; la lecture seule 423
- [ ] L'édition d'une valeur s'ouvre aussi au clavier (pas seulement au double-clic),
  sur item, collection et fonds

### Règles du § 5
- [ ] Chaque `hx-get` de navigation garde un `href` réel et `hx-push-url`
- [ ] Les en-têtes de tri reçoivent le focus clavier et s'activent à Entrée
- [ ] Aucun `<script>` en ligne ni gestionnaire `on…=` dans les gabarits
- [ ] Un en-tête anti-CSRF est posé par `hx-headers` sur le `<body>` et vérifié côté
  serveur pour toute écriture

### Tests en navigateur
- [x] Des tests Playwright (marqueur `e2e`, exclus par défaut) rejouent le scénario
  de l'essai : Entrée, Échap, clic ailleurs, Annuler, état, date, conflit, tri,
  panneau Colonnes, liseuse
- [ ] Un test charge les pages sous une CSP stricte sans violation dans la console

### Arbitrages
- [ ] Vérifier que le morph de htmx 4 conserve le focus là où on s'en sert, ou
  décider de ne pas s'en servir
- [ ] Trancher Annotorious 2.7 ou 3 avant d'investir dans l'annotation

## Contexte

Piège relevé par l'essai et raté par `upgrade-check` : `htmx:after:swap` part de
l'élément déclencheur, plus de la cible (`event.detail.ctx.target`). Seul le test en
navigateur l'a vu. Repartir de la branche de l'essai plutôt que de refaire.

Les tests en navigateur sont vérifiés par mutation : remettre `htmx:afterSwap` dans
le panneau Colonnes fait échouer son test. La case 422/409/423 reste ouverte tant que
collection et fonds passent par `inline_edit.js` (400 au lieu de 422).
