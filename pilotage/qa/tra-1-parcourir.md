---
passe: Parcourir et compléter l'index
chantier: TRA-1
duree: 30 min
---

# QA — parcourir et compléter l'index (TRA-1, lot 2 bis)

Ce que la passe couvre : les filtres de l'index et de la page d'une personne, le mur de
ses pièces, la liseuse (pièces de l'image, pièce précédente et suivante d'une
personne), la suppression d'une personne et son annulation, le complément d'une pièce
et la pièce parente sur la page « Index » d'un item. Ce qu'elle ne couvre pas : les
zones (lot 3).

Préparation : la base d'exploration (`data/exploration.db`, Por Favor rapatrié sans
clé) mise à jour (`uv run alembic -x db=data/exploration.db upgrade head`), après la
passe `tra-1-index.md` (table des personnes et numéro 2 importés). Importer ensuite
l'index des dessins et les ours de tout le fonds, avec une config **sans clé** qui vise
`https://api.nakala.fr` (lecture d'une donnée publique seulement) et les profils de la
note de cadrage (§ 12, colonnes `Código`, `Gráficos`, `Página` pour les dessins ;
intitulés de l'ours rangés dans la table des rôles) :
`uv run archives-tool index importer -p <profil> --fonds PF --db-path
data/exploration.db --config <cette config> --no-dry-run`, une fois par profil. Puis
`ARCHIVES_DB=data/exploration.db ARCHIVES_CONFIG=<cette config> uv run uvicorn
archives_tool.api.main:app --port 8001`.

### Filtres

- [ ] « Personnes » de l'en-tête, rôle « Dessin », « Filtrer » : l'index ne garde que
  les dessinateurs (13 sur Por Favor) ; l'URL porte `role=` et les liens d'export
  aussi
- [ ] Un export CSV filtré par rôle « Dessin » n'a que des lignes de rôle « Dessin »
- [ ] Depuis l'index filtré, la page de Cesc garde le filtre : son mur ne montre que
  ses dessins (320), sans la liste « Sans image »

### Mur d'une personne

- [ ] Sans filtre, la page de Cesc montre un mur de vignettes (ses dessins), par date
  du numéro, puis « Sans image (173) » : ses ours, en liste, sans vignette de
  couverture
- [ ] Le compte de l'en-tête (« N pièce(s) ») est la somme des cartes et des pièces
  sans image
- [ ] Une carte ouvre la liseuse sur l'image du dessin ; une ligne « Sans image »
  ouvre la page « Index » du numéro

### Liseuse

- [ ] Ouverte depuis une carte de Cesc, la liseuse montre sous le bandeau « Cesc
  (1927-2006) — pièce X sur 320 » entre « ← Pièce précédente » et « Pièce
  suivante → »
- [ ] « Pièce suivante » passe au dessin suivant, même dans un autre numéro ; le nom de
  la personne ramène à sa page
- [ ] Sous la notice, « Sur cette image » nomme le dessin et Cesc, et compte la pièce
  sur l'item entier (l'ours)
- [ ] Changer d'image avec les flèches de la visionneuse met à jour « Sur cette image »
  sans recharger la page
- [ ] Sur une image qui n'est pas l'une de ses pièces, le bandeau dit « cette image
  n'est pas l'une de ses 320 pièces »

### Compléter une pièce, pièce parente

- [ ] Sur la page « Index » du n° 95 (1976), ajouter une participation « Manolo V el
  Empecinado », rôle « Texte », type « Article », image `…_007.jpg`, page imprimée 7,
  titre « Manolo V » : une pièce « Article » apparaît
- [ ] Ajouter deux participations « Perich, Jaime », rôle et type « Dessin », même
  image, « Fait partie de » l'article : dans le tableau, les deux dessins suivent
  l'article, en retrait, précédés de « ↳ »
- [ ] « Compléter » sous l'article, « Fait partie de » l'un de ses dessins,
  « Enregistrer » : refusé, avec « Une pièce ne peut pas faire partie d'elle-même ni
  de ses parties. »
- [ ] « Compléter » sous un dessin : « Une personne de plus » (une autre personne,
  rôle « Couleur ») l'ajoute à la pièce ; « Une image de plus » (`…_008.jpg`) ajoute un
  emplacement, que « Retirer » enlève
- [ ] Sur la page de Perich, les deux dessins ont chacun leur carte, « dans article :
  Manolo V » ; celui qui a une autre personne dit « avec … »
- [ ] Depuis l'une de ces cartes, la liseuse dit « pièces N à N+1 sur … » ; « Pièce
  suivante » mène à une autre image, pas à la même

### Supprimer une personne

- [ ] Sur la page de « y los demás » (une fausse personne venue des ours), la lier
  comme pseudonyme d'une autre personne (« Pseudonymes et membres ») : la section
  « Supprimer cette personne » dit « Liée à … : retirer le lien d'abord », sans
  bouton ; retirer le lien fait revenir le bouton
- [ ] « Supprimer « y los demás »… » dit ce qui part (« 6 participation(s) dans 6
  item(s) ») ; « Confirmer la suppression » ramène à l'index avec le bandeau
  « Suppression de « y los demás » » et un bouton « Annuler la suppression » ; elle
  n'est plus dans l'index
- [ ] « Annuler la suppression » mène à la page des lots, où la suppression est
  annulée ; « y los demás » est de retour dans l'index, et sa page montre de nouveau
  ses 6 ours

### Lecture seule

- [ ] Instance en lecture seule : filtres, mur, liseuse et navigation se consultent ;
  « Compléter » et « Supprimer » n'apparaissent pas
