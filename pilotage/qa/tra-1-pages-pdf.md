---
passe: Pages de PDF et cache
chantier: TRA-1
duree: 30 min
---

# QA — pages de PDF et cache (TRA-1, lot 3 bis)

Ce que la passe couvre : un PDF qui tient lieu des pages d'un item, montré page par
page (rendu en image) dans la liseuse et la visionneuse de catalogage, ses annotations
et zones par page, la page d'un PDF dans l'index d'un item, le cache de l'instance et
`archives-tool cache`. Ce qu'elle ne couvre pas : un PDF à côté des images de ses
pages (inchangé : PDF.js), les zones sur les images (passe `tra-1-zones.md`).

Préparation : une **copie** de la base d'exploration (Por Favor rapatrié sans clé,
après la passe `tra-1-zones.md`), par exemple `data/essai-pages.db`, et une config sans
clé qui vise `https://api.nakala.fr`. Lancer `ARCHIVES_DB=data/essai-pages.db
ARCHIVES_CONFIG=<config> uv run uvicorn archives_tool.api.main:app --port 8001`. Dans
la visionneuse de catalogage du n° 2, panneau des fichiers, passer chaque image au
rôle « annexe » : l'item n'a plus d'image de page, son PDF tient lieu des pages.
Réseau requis (le PDF vient de Nakala).

### Liseuse

- [ ] `/lire/PF/<cote du n° 2>` : la page 1 du PDF s'affiche comme une image (zoom à
  la molette, déplacement), sous une barre « ‹ 1 / 36 › » et « Document entier » ; le
  premier affichage prend quelques secondes (téléchargement), les suivants moins
  d'une seconde par page
- [ ] « › » mène à la page 2 (`page=2` dans l'adresse) ; saisir 36 dans le champ de
  page puis Entrée mène à la dernière, où « › » est grisé
- [ ] Zoomer fort sur un texte : l'image se précise (la pleine résolution arrive
  après la moitié), le texte imprimé reste net
- [ ] « Document entier » ouvre le PDF dans PDF.js, à la même page ; « ← Page par
  page » y revient
- [ ] Le panneau « Texte de la page » montre le texte de la page affichée
- [ ] La console du navigateur ne montre aucune erreur ni violation de CSP

### Visionneuse de catalogage

- [ ] `/item/<cote>/visionneuse?fonds=PF&page=3` : la page 3, avec la barre de
  navigation et le bouton « Annoter »
- [ ] « Annoter », tracer un rectangle, ajouter un tag, « Ok » : l'annotation reste
  après rechargement de la page 3 et n'apparaît pas sur la page 4

### Index sur une page du PDF

- [ ] Page « Index » du n° 2 : le choix d'image propose le PDF avec « (préciser la
  page) » et un champ « Page du PDF »
- [ ] Ajouter une participation (un dessin) sur le PDF, page 12 : l'index affiche
  « … .pdf — p. 12 » ; le lien mène à la page 12 dans la liseuse
- [ ] Même saisie avec la page 99 : refusée, le message dit que le PDF a 36 pages
- [ ] « Compléter », « Tracer la zone » sur cet emplacement : la page dit « page 12 du
  PDF » et montre la page 12 ; tracer, « Enregistrer la zone » : l'index dit « · zone »
- [ ] Visionneuse de catalogage, page 12 : la zone est en ambre, nommée par sa
  personne ; « Annoter » sur la page 12 propose cette pièce dans « Pièce de l'index »
- [ ] « zones en W3C » de l'index : la cible de cette zone finit par `#page=12`

### Cache

- [ ] Un dossier `data/essai-pages.db.cache/` est apparu, avec `binaires/` (le PDF,
  une fois) et `pages/`
- [ ] `uv run archives-tool cache etat --db-path data/essai-pages.db --config
  <config>` donne le nombre et le poids des PDF téléchargés et des pages rendues
- [ ] `cache vider` (sans option) annonce une simulation et ne touche à rien ; avec
  `--no-dry-run`, les deux dossiers disparaissent ; la liseuse réaffiche ensuite la
  page (après un nouveau téléchargement)
- [ ] `texte extraire --item <cote> --fonds PF` sur la même base ne retélécharge pas
  le PDF quand il est dans le cache (réponse immédiate)

### Lecture seule

- [ ] Instance en lecture seule : la liseuse et la visionneuse montrent les pages ;
  pas de bouton « Annoter » ; les pages se rendent quand même (le cache n'est pas une
  écriture en base)
