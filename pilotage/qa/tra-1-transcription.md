---
passe: Mode transcription
chantier: TRA-1
duree: 25 min
---

# QA — mode transcription (TRA-1, lot 5)

Ce que la passe couvre : la page de transcription (tracer, choisir, retracer,
ordonner, supprimer des zones), la saisie zone par zone et son enregistrement
automatique, le pré-remplissage depuis la couche texte du PDF, le texte de la page
recomposé, vu depuis la visionneuse et la liseuse. Ce qu'elle ne couvre pas : la
reconnaissance automatique (lot 5 bis), les zones de l'index (passe `tra-1-zones.md`),
les commentaires eux-mêmes (passe `tra-1-commentaires.md`).

Préparation : comme pour `tra-1-commentaires.md`, une **copie** de la base
d'exploration (Por Favor rapatrié sans clé), le texte du n° 116 rempli par
`archives-tool texte extraire --no-dry-run` sur cette copie, la copie migrée
(`uv run alembic -x db=<copie> upgrade head`), le serveur lancé sur elle. Prendre
une page du n° 116 qui n'a encore ni zone ni commentaire.

### Tracer et saisir

- [ ] Dans la visionneuse de catalogage, sur une image du n° 116, le texte de la page
  propose « Transcrire par zones » ; le cliquer ouvre la page de transcription : la
  page à gauche, « Aucune zone », la loupe grisée, la saisie fermée
- [ ] Glisser sur une colonne d'article : une confirmation dit que la page a déjà un
  texte ; l'accepter crée « Zone 1 / 1 », la loupe montre la colonne agrandie et nette,
  la saisie contient le texte de la colonne, marqué « couche PDF » dans la liste
- [ ] Tracer une seconde zone au-dessus de la première : elle prend le rang 1 ;
  « Descendre » la remet au rang 2 ; la liste et « Texte de la page » suivent l'ordre
- [ ] Corriger un mot dans la saisie : « Enregistrement… » puis « Enregistré » sans
  rien cliquer ; la marque « couche PDF » de la zone disparaît
- [ ] `Tab` passe à la zone suivante, `Maj+Tab` revient ; à la dernière, `Tab` dit
  « Dernière zone de la page »
- [ ] Cliquer une zone sur l'image la rend courante (encadrée plus fort, loupe sur
  elle) ; « Retracer », puis un glissé : la zone prend le nouveau cadre et, si elle
  n'était pas retouchée, le texte qu'il couvre ; « Retracer » puis `Échap` annule
- [ ] « Supprimer la zone » demande confirmation, puis la zone part de l'image, de la
  liste et du texte de la page

### Le texte de la page

- [ ] `Échap` revient à la visionneuse, même page : « Source : zones de
  transcription », le message « Ce texte se compose des zones… », « Transcrire » ; pas
  de « Modifier le texte » ; le texte lu est celui des zones, séparées par une ligne
  vide
- [ ] Cocher « Verrouiller contre les passes automatiques », « Enregistrer » : la page
  est verrouillée, son texte inchangé
- [ ] Commenter un passage du texte lu, revenir à la transcription, monter une zone :
  dans la visionneuse, le commentaire est toujours sur son passage (pas « à revoir »)
- [ ] La liseuse montre le même texte, dans les trois dispositions
- [ ] Supprimer toutes les zones : la visionneuse rouvre « Modifier le texte », avec le
  dernier texte recomposé, « Source : saisi à la main »

### Conflit

- [ ] Ouvrir la même page de transcription dans deux onglets ; écrire dans une zone
  depuis le premier, puis dans la même zone depuis le second : un bandeau dit que la
  zone a été modifiée ailleurs, l'enregistrement attend ; « Prendre la version
  enregistrée » montre le texte du premier onglet ; recommencer avec « Garder la
  mienne » : c'est le texte du second qui reste
