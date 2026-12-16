---
passe: Texte des pages
chantier: TRA-1
duree: 30 min
---

# QA — texte des pages (TRA-1, lot Texte)

Ce que la passe couvre : la page « Texte des pages » d'un item (aperçu, écriture), la
liseuse (pages seules, autres fichiers, panneau du texte), la recherche dans le texte,
la saisie et le verrou dans la visionneuse de catalogage, le rôle et la description
Nakala d'un fichier. Ce qu'elle ne couvre pas : la commande `archives-tool texte
extraire` sur tout un fonds (couverte par les tests ; sur Por Favor, elle télécharge
près de 4 Go).

Préparation : la base d'exploration (`data/exploration.db`, Por Favor rapatrié sans clé,
en lecture seule) mise à jour (`uv run alembic -x db=data/exploration.db upgrade head`),
une config **sans clé** qui vise `https://api.nakala.fr` (lecture d'une donnée publique
seulement), puis
`ARCHIVES_DB=data/exploration.db ARCHIVES_CONFIG=<cette config> uv run uvicorn
archives_tool.api.main:app --port 8001`. Ouvrir la notice du numéro 2 (1974). L'aperçu
télécharge son PDF (environ 22 Mo) dans un fichier temporaire.

### Extraction d'un item

- [ ] Sur la notice du numéro 2, « Texte des pages » ouvre un aperçu qui dit le PDF
  apparié aux 36 images, et un tableau page par page (image, provenance « … p. n »,
  verdict, début du texte) ; rien n'est écrit tant qu'on ne clique pas « Écrire »
- [ ] « Écrire N page(s) » montre un bilan vert ; recharger l'aperçu donne des pages
  « inchangées » et aucune à écrire
- [ ] Sur le numéro 116 (1976), l'aperçu apparie le PDF aux 36 images et dit « À
  vérifier : images appariées par le numéro de leur nom, rangées autrement dans
  l'item » ; la page 1 du PDF va sur `…_num-116_001.jpg`, la dernière de l'item
- [ ] Sur le numéro 106 (1976), l'aperçu apparie le PDF à 34 images et dit que 2 pages
  du PDF sont sans image (p. 13, 14) ; leurs lignes du tableau visent le PDF
- [ ] Cocher « Remplacer aussi le texte machine non retouché » puis « Recalculer
  l'aperçu » garde la case cochée et ne propose rien de plus sur un item déjà extrait

### Liseuse

- [ ] La liseuse du numéro 2 compte 36 fichiers (les images) ; le PDF, le tableur et le
  JSON sont listés sous les vignettes, « Autres fichiers », avec « Télécharger »
- [ ] Sur une page d'article, le panneau « Texte de la page » est ouvert en bas à gauche
  et montre un texte lisible, sans caractère de remplacement aux césures ; sur une page
  de dessin sans texte, le panneau n'apparaît pas
- [ ] « Ouvrir » sur le PDF l'affiche dans la visionneuse hors de la séquence (le bandeau
  dit « Autre fichier ») ; « Page → » revient à la première image
- [ ] Les flèches du clavier et les vignettes changent d'image ; le panneau suit la
  nouvelle image sans rechargement de la page

### Recherche

- [ ] Chercher un mot lu dans un article montre, sous les autres résultats, « Dans le
  texte des pages » avec un extrait où le mot est surligné
- [ ] Le lien d'un résultat ouvre la liseuse sur la bonne image, dont le panneau
  contient le mot cherché
- [ ] Limiter la recherche au fonds garde le bloc ; un mot absent des textes ne
  l'affiche pas

### Saisie et verrou (visionneuse de catalogage)

- [ ] Le panneau flottant s'appelle « Texte de la page », montre la source (« couche
  texte du PDF ») et un champ prérempli ; « Enregistrer » revient sur la même image
- [ ] Après une saisie, la source devient « saisi à la main » ; l'aperçu de l'item
  marque cette page « retouchée à la main, gardée »
- [ ] Cocher « Verrouiller » affiche « verrouillée » dans l'en-tête du panneau ;
  l'aperçu marque la page « verrouillée, écartée »
- [ ] Sur un item fait d'un seul PDF, le panneau propose un champ « Page » ; « Voir »
  montre le texte de la page choisie
- [ ] Dans le panneau des fichiers (survol ou épinglé), « Fichier courant » montre le
  rôle et la description sur Nakala ; Por Favor étant en lecture seule sur Nakala, la
  description y est figée (texte gris), mais le texte de la page reste saisissable
- [ ] Changer le rôle du PDF en « page » le fait apparaître parmi les vignettes de la
  liseuse ; le remettre en « document » le retire
