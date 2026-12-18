---
chantier: IHM-1
statut: interrompu
audit: docs/developpeurs/audit-interface-2026-12-18.md
---

# IHM-1 — accessibilité et tenue de l'interface

**Arrêté sur** — lot 1, moitié en-tête : menu « burger » sous 1 280 px (UI-04 clos),
commit `17e45dc`, 2026-12-18 ; 2 777 tests et 55 e2e verts. Reste du lot 1 : UI-06
(tableaux, liseuse et visionneuse en écran étroit). Passe de QA :
`pilotage/qa/ihm-1-entete.md`.

Point de départ : audit impeccable de toutes les pages web, le 2026-12-18 : 13/20
(acceptable), aucun P0, quatre P1, sept P2, un P3. Constats, preuves et méthode :
`docs/developpeurs/audit-interface-2026-12-18.md`.

Cadrage du 2026-12-18 (`docs/developpeurs/interface-cadrage.md`) : gris 500 pour le
texte secondaire ; menu « burger » (logo, recherche, « Menu ») sous 1 280 px (mesuré), au
patron du menu « Importer » ; balayage en test e2e ; quatre lots. L'en-tête passe en
premier : tant qu'il déborde, aucune page ne se juge en écran étroit.

## Reste

### Cadrage
- [x] Une note tranche, avant toute correction de couleur, la source unique des
  couleurs de texte (jetons `--gris-*` ou classes `text-gray-*`) et le gris du texte
  secondaire, en vue de UI-01 et UI-05
- [ ] Le balayage de l'audit (champs sans nom, `id` en double, titres sautés,
  débordement à 400 px) est rejouable par une commande versionnée, sur une base
  d'essai, et sort la liste des pages en faute

### Contraste
- [ ] Le détecteur impeccable ne relève plus aucun `low-contrast` de niveau warning sur
  les pages de l'audit, texte indicatif de la recherche globale compris (UI-01, UI-05)

### Libellés et structure
- [ ] Chaque champ visible a un nom accessible : le balayage n'en trouve aucun sans
  libellé sur les pages de l'audit (UI-02)
- [ ] `/vocabulaires/{id}` n'a plus d'`id` en double : un clic sur un libellé du second
  formulaire place le curseur dans son propre champ (UI-03)
- [ ] Aucun niveau de titre sauté sur la page de collection, la liseuse et la
  visionneuse (UI-10)

### Écrans étroits
- [x] À 320 px de large, l'en-tête ne fait plus défiler la page horizontalement, sur
  aucune page : sous 1 280 px, ses boutons se replient dans un menu « burger » (test
  e2e de 320 à 1 280 px sur sept pages) (UI-04)
- [ ] À 400 px, les tableaux défilent dans leur cadre et les barres d'actions passent à
  la ligne, sans défilement horizontal de la page (UI-06)

### Erreurs et messages
- [ ] L'étape « fonds » de l'import soumise vide affiche « La cote est obligatoire. » et
  « Le titre est obligatoire. », pas « Field required » (test) (UI-07)
- [ ] Un POST de formulaire qui échoue en 404 ou 409 rend une page HTML lisible avec un
  lien de retour, pas du JSON (test) (UI-08)
- [x] Les deux « Annuler » de l'aperçu d'ordre des pages portent `data-envoi-unique` :
  un double clic n'envoie qu'une requête (UI-09)

### Performance
- [ ] `/index/texte?fonds=PF` sur la base d'essai Por Favor (178 items) répond en
  moins d'une seconde (UI-11)

### Finition
- [ ] Aucun texte sous 12 px ni paragraphe d'introduction au-delà d'environ 90
  caractères par ligne sur les pages de l'audit (UI-12)

### Vérification
- [ ] L'audit rejoué sur les mêmes pages donne au moins 17/20, et chaque constat corrigé
  porte ✅ dans le document d'audit

## Contexte

L'audit a été fait avec la skill `impeccable` (commande `audit`), sur une copie de la base
d'essai Por Favor (`essai-ord1.db`) servie à part, avec une collection libre et une
session d'import créées pour l'occasion. Treize gabarits n'ont pas été rendus : les aperçus
Nakala et l'import ShareDocs demandent un appel réseau ou des identifiants. Les rendre
sur apitest ferait partie de la vérification finale.

La plupart des constats sont antérieurs à ORD-1 et touchent toute l'application. Les
deux qui venaient d'ORD-1 ont été réglés avec lui le 2026-12-18 : la phrase « Rien n'est
écrit tant que vous n'avez pas confirmé » n'est plus en gris 400 (le reste de UI-01
demeure) et UI-09 est clos.

Ce qui rend le chantier plus large que des retouches :
- **Couleurs.** Les classes `text-gray-*` renvoient déjà aux variables `--gris-*`
  (l'audit croyait à deux vocabulaires). Décidé : le texte passe au gris 500 dans les
  32 gabarits et les règles CSS concernées ; le gris 400 reste au décor.
- **Jetons d'état.** Les `--state-*` (points, pastilles) servent aussi de couleur de
  texte, alors que des jetons de texte existent (`--info-texte`, `--succes-texte`).
- **En-tête.** La barre de boutons de `base.html` est commune à toutes les pages :
  la rendre repliable touche la navigation de toute l'application (UI-04).
- **Erreurs de formulaire.** Les routes de formulaire lèvent `HTTPException`, rendue en
  JSON. Une page d'erreur HTML pour les requêtes de navigateur relève des règles
  d'écriture de l'interface (`refondation.md` § 5), à respecter dans la correction.
