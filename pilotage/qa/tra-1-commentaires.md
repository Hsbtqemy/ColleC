---
passe: Commentaires sur un passage du texte
chantier: TRA-1
duree: 25 min
---

# QA — commentaires sur un passage (TRA-1, lot 4 bis)

Ce que la passe couvre : commenter un passage dans la visionneuse de catalogage,
la note, la marque « à vérifier » et le lien ; le réancrage quand le texte change,
« à revoir », réancrer, détacher, supprimer ; la lecture dans la liseuse, dans les
trois dispositions. Ce qu'elle ne couvre pas : les dispositions elles-mêmes (passe
`tra-1-dispositions.md`), les zones de l'image (passe `tra-1-zones.md`).

Préparation : comme pour `tra-1-dispositions.md`, une **copie** de la base
d'exploration (Por Favor rapatrié sans clé), le texte du n° 116 rempli par
`archives-tool texte extraire --no-dry-run` sur cette copie, le serveur lancé sur
elle. Partir d'un navigateur sans cookie de ColleC (fenêtre privée).

### Commenter

- [ ] `/item/<cote du n° 116>/visionneuse?fonds=PF&fichier_courant=13` : le panneau
  montre le texte lu de la page (« LAS COMISIONES OBRERAS… »), « Modifier le texte »
  au-dessus, « Commentaires 0 » et l'aide « Sélectionnez un passage » dessous
- [ ] Sélectionner « LOS OJOS PARDOS » à la souris : la bulle « Commenter ce passage »
  apparaît au-dessus de la sélection ; la cliquer ouvre le formulaire avec la
  citation « LOS OJOS PARDOS »
- [ ] Écrire une note, cocher « À vérifier », « Enregistrer » : le passage est
  surligné et souligné en pointillé ; le commentaire est dans la liste, avec la
  pastille « à vérifier », votre nom et la date
- [ ] Commenter « De la Mata » avec seulement un lien `https://www.wikidata.org/…` :
  le lien s'ouvre dans un nouvel onglet ; un lien `www.idref.fr` (sans `https://`)
  est refusé avec un message, le formulaire reste ouvert avec ce qu'on avait écrit
- [ ] Ni note, ni lien, ni marque : « Enregistrer » est refusé avec un message
- [ ] Cliquer un passage surligné : son commentaire est encadré dans la liste ;
  survoler un commentaire encadre son passage
- [ ] « Modifier » un commentaire, changer la note, « Enregistrer » : la liste montre
  la nouvelle note ; « Supprimer » demande confirmation, puis le commentaire et son
  surlignage disparaissent

### Quand le texte change

- [ ] « Modifier le texte » : la saisie s'ouvre à la place du texte lu (les
  commentaires restent dessous) ; recoller deux lignes autour de « De la Mata »
  (« Mata Gorostizaga » sur une ligne), « Enregistrer » : le commentaire suit, toujours
  surligné
- [ ] Changer « PARDOS » en « VERDES », « Enregistrer » : le commentaire passe en tête,
  « À revoir », son ancienne citation barrée, plus de surlignage ; le titre de la liste
  dit « 1 à revoir »
- [ ] Remettre « PARDOS », « Enregistrer » : le commentaire redevient normal, surligné,
  sans qu'on l'ait touché
- [ ] Changer de nouveau en « VERDES » ; replier « Modifier le texte » ; « Réancrer »
  sur le commentaire à revoir, sélectionner « LOS OJOS VERDES » : la bulle dit
  « Réancrer ici » ; la cliquer : le commentaire est surligné sur le nouveau passage.
  Échap, avant de cliquer, annule le réancrage
- [ ] Rendre un commentaire « à revoir », « Détacher » : il reste dans la liste, « Sur
  la page, sans passage », son ancienne citation affichée
- [ ] La saisie laissée ouverte, page suivante (« › ») : elle est encore ouverte ;
  repliée, elle reste repliée

### Liseuse

- [ ] Ouvrir la même page dans la liseuse (« Mode consultation » ; elle y porte un
  autre numéro, les fichiers qui ne sont pas des pages n'y comptent pas) : les passages
  sont surlignés, la liste des commentaires se lit, sans bouton ni formulaire
- [ ] « Image », « Image et texte », « Texte » : le surlignage et la liste sont là dans
  les trois ; en « Texte », sur un écran large, la liste est à droite du texte
- [ ] Sélectionner du texte dans la liseuse : aucune bulle
- [ ] La console du navigateur ne montre aucune erreur ni violation de CSP, sur les
  deux écrans
