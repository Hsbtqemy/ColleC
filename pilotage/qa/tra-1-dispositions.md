---
passe: Dispositions de la liseuse et de la visionneuse
chantier: TRA-1
duree: 20 min
---

# QA — dispositions (TRA-1, lot 4)

Ce que la passe couvre : le sélecteur « Image · Image et texte · Texte » de la liseuse
et de la visionneuse de catalogage, le choix retenu par écran, le texte en colonne,
une image et un PDF dans chaque disposition. Ce qu'elle ne couvre pas : les
commentaires sur un passage (lot 4 bis), les pages de PDF rendues (passe
`tra-1-pages-pdf.md`).

Préparation : une **copie** de la base d'exploration (Por Favor rapatrié sans clé), par
exemple `data/essai-dispositions.db`, et une config sans clé qui vise
`https://api.nakala.fr`. Remplir le texte d'un numéro :
`uv run archives-tool texte extraire --fonds PF --item <cote du n° 116> --no-dry-run
--db-path data/essai-dispositions.db --config <config>` (réseau requis : le PDF vient
de Nakala). Lancer `ARCHIVES_DB=data/essai-dispositions.db ARCHIVES_CONFIG=<config> uv
run uvicorn archives_tool.api.main:app --port 8001`. Partir d'un navigateur sans
cookie de ColleC (fenêtre privée).

### Liseuse

- [ ] `/lire/PF/<cote du n° 116>?fichier=13` : le bandeau porte le sélecteur « Image ·
  Image et texte · Texte », « Image » enfoncé ; l'image prend la place, le texte est
  dans le panneau flottant en bas à gauche
- [ ] « Image et texte » : sans rechargement, le texte passe en colonne à droite de
  l'image, toujours ouvert ; cliquer sur son titre ne le replie pas ; l'image se
  recale sur sa nouvelle largeur
- [ ] « Page › » du bandeau : la page suivante garde la disposition et le sélecteur ;
  sur une page sans texte (un dessin pleine page), la colonne dit « Pas de texte pour
  cette page »
- [ ] Recharger la page (F5) : elle revient d'emblée en « Image et texte », sans
  passer par « Image »
- [ ] « Texte » : le texte seul, sur toute la largeur de la page, en grand corps ; la
  notice (à gauche) et la liste des fichiers (à droite) sont repliées, l'image
  n'apparaît pas ; un bouton « Montrer l'image » en haut à droite du texte, un bouton
  « Notice et fichiers » à côté du sélecteur
- [ ] « Notice et fichiers » : la notice et les fichiers reviennent de part et d'autre
  du texte, le bouton reste enfoncé ; un second clic les replie ; « Page › » les garde
  dans leur état
- [ ] « Montrer l'image » : l'image s'ouvre à droite du texte, zoomable à la molette ;
  le bouton devient « Cacher l'image » ; recharger (F5) la garde ouverte ; « Cacher
  l'image » la referme
- [ ] Revenir à « Image » : l'image reprend toute la place ; sur une page sans texte,
  pas de panneau
- [ ] La console du navigateur ne montre aucune erreur ni violation de CSP

### Visionneuse de catalogage

- [ ] `/item/<cote du n° 116>/visionneuse?fonds=PF&fichier_courant=13`, même navigateur :
  elle s'ouvre en « Image et texte » (son propre défaut, indépendant du choix de la
  liseuse), le texte lu en colonne, « Modifier le texte » au-dessus
- [ ] Le bouton « Annoter » et le panneau des annotations restent sur l'image, pas sur
  la colonne de texte ; tracer une annotation marche comme avant
- [ ] « Modifier le texte », changer le texte, « Enregistrer » : la page revient dans
  la même disposition, le texte enregistré
- [ ] « Texte » : le texte en grand, sur toute la largeur, sans la notice ni
  l'image ; « Notice » rouvre la notice ; « Montrer l'image » ouvre l'image à droite,
  sans la barre « Annoter » ; ces choix sont indépendants de ceux de la liseuse
- [ ] Ouvrir le PDF du numéro (panneau des fichiers) : en « Image et texte », PDF.js à
  gauche, le texte de la page à droite ; le choix de la page du texte marche

### Écran étroit

- [ ] Réduire la fenêtre sous 1100 px de large, en « Image et texte » : le texte passe
  sous l'image, les deux restent lisibles
- [ ] Toujours sous 1100 px, en « Texte » avec l'image montrée : le texte en haut,
  l'image en dessous
- [ ] Sous 1100 px, en « Texte », « Notice et fichiers » : le texte garde toute la
  largeur, la notice et les fichiers passent dessous, côte à côte (ou l'un sous
  l'autre si la fenêtre est très étroite) ; même chose pour « Notice » au catalogage
