---
passe: Index de personnes
chantier: TRA-1
duree: 40 min
---

# QA — index de personnes (TRA-1, lot Index)

Ce que la passe couvre : la page « Index » d'un item (saisie, créateurs Nakala, import
d'une annexe avec aperçu puis lot), la page d'une personne (fiche, variantes, liens,
pièces, suggestions, fusion), l'index d'un fonds et son export, la page des lots, la
lecture seule. Ce qu'elle ne couvre pas : `archives-tool index importer` sur tout un
fonds (couvert par les tests ; essayé sur Por Favor, note de cadrage § 12).

Préparation : la base d'exploration (`data/exploration.db`, Por Favor rapatrié sans clé)
mise à jour (`uv run alembic -x db=data/exploration.db upgrade head`), une config **sans
clé** qui vise `https://api.nakala.fr` (lecture d'une donnée publique seulement), puis
`ARCHIVES_DB=data/exploration.db ARCHIVES_CONFIG=<cette config> uv run uvicorn
archives_tool.api.main:app --port 8001`. L'index de départ est vide. Les annexes se
téléchargent de Nakala dans un fichier temporaire (quelques Ko).

### Importer la table des personnes

- [ ] Dans les items de documentation du fonds, l'item `PF-3cc77060` a un bouton
  « Index » sur sa notice ; sa page liste l'`.ods` sous « Importer depuis une annexe »
- [ ] « Importer… » ouvre le formulaire en forme « index tabulaire » ; passer la forme
  à « tableau de personnes » et « Voir l'aperçu » propose les colonnes (forme publiée,
  nom, prénom, dates, forme normalisée, liens) d'après leurs noms
- [ ] Avec la colonne des formes choisie, l'aperçu montre 89 lignes « à écrire » ; la
  ligne de Cesc donne la forme retenue « Cesc (1927-2006) », les variantes « Cesc
  (pseudonyme) » et « Vila i Rufas, Francesc (nom_civil) » ; rien n'est écrit avant
  « Écrire »
- [ ] « Écrire » montre un bilan vert (89 personnes) et un bouton « Annuler ce lot » ;
  recharger l'aperçu donne 89 lignes « déjà là » et un bouton « Écrire » grisé

### Importer l'index et l'ours d'un numéro

- [ ] Sur le numéro 2 (1974), « Index » liste le `.xls` et le `.json` ; « Importer… »
  sur le `.xls` présélectionne `Código` pour l'image, `Gráficos` pour la personne et
  `Página` pour la page imprimée, avec le rôle « Dessin »
- [ ] L'aperçu du `.xls` montre une ligne par dessin, l'image (`…_num-2_06.jpg`) et la
  page imprimée ; les noms connus de la table (Perich, Cesc, Forges…) sont des liens
  vers leur page ; « Écrire » crée les pièces
- [ ] « Importer… » sur le `.json` passe en forme « ours » et remplit la table des rôles
  avec les intitulés lus (« Director = », « Colaboradores = »…) ; sans les compléter,
  l'aperçu dit « Rôles absents de la table » avec leurs nombres
- [ ] Table des rôles complétée (« Colaboradores = Collaboration »…), l'aperçu montre
  les entrées « à écrire » ; une personne nouvelle qui ressemble à une personne de la
  table est listée sous « … qui ressemblent à une personne de l'index »
- [ ] Après « Écrire », la page « Index » de l'item montre la pièce « Ours » (item
  entier) et les dessins, avec leurs personnes, rôles et certitude « attribuée »

### Saisie à la main et créateurs Nakala

- [ ] Sur le numéro 2, « Créateurs déclarés sur Nakala » propose « Arce, Eduardo » ;
  « Ajouter » avec le rôle « Direction » en fait une participation sur l'item entier,
  et la ligne dit ensuite « déjà dans l'index de l'item »
- [ ] « Ajouter une participation » avec un nom nouveau, un rôle, une image et une page
  imprimée crée la pièce ; son lien « Où » ouvre la liseuse sur cette image
- [ ] « Retirer » sur cette participation la fait disparaître, avec sa pièce

### Page d'une personne

- [ ] L'en-tête a un bouton « Personnes » ; l'index montre les personnes avec leur
  nombre de pièces ; chercher « vila » trouve Cesc (par son nom civil)
- [ ] La page de Cesc montre ses pièces, une fois chacune, groupées par fonds et item,
  avec des vignettes ; une vignette ouvre la liseuse sur la bonne image
- [ ] Modifier la forme retenue garde l'ancienne parmi les variantes ; une URI qui ne
  commence pas par http est refusée avec un message en haut de la page
- [ ] Ajouter en variante une forme qui désigne une autre personne est refusé, avec un
  message qui invite à fusionner
- [ ] Sur une personne avec des doublons probables, « Peut-être la même personne »
  les liste ; « Fusionner » avec l'un d'eux affiche un bandeau vert et ajoute sa forme
  aux variantes ; « Annuler la fusion » dans le bandeau la fait revenir, avec ses
  pièces

### Index d'un fonds, export, lots

- [ ] La page du fonds PF a un bouton « Personnes » qui ouvre l'index restreint au
  fonds ; « CSV » et « xlsx » téléchargent un tableur, une ligne par participation,
  qui s'ouvre dans un tableur avec les accents justes
- [ ] La page d'une collection a un bouton « Personnes » ; son index ne compte que les
  pièces de ses items (sous-collections comprises)
- [ ] La page des lots (`/index/lots`) liste les imports et la fusion, du plus récent ;
  « Annuler » sur l'import du `.xls` retire ses pièces et affiche « Lot annulé. »

### Lecture seule

- [ ] Avec `lecture_seule: true` dans la config, la page « Index » d'un item et la page
  d'une personne se consultent, sans formulaire ni bouton « Retirer », « Ajouter »,
  « Fusionner » ou « Écrire »
