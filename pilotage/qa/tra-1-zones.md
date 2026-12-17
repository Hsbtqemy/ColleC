---
passe: Zones de l'index
chantier: TRA-1
duree: 30 min
---

# QA — zones de l'index (TRA-1, lot 3)

Ce que la passe couvre : la zone d'un emplacement tracée depuis l'index d'un item, son
rattachement dans la visionneuse de catalogage (widget « Pièce de l'index »), son
affichage dans la visionneuse et la liseuse, son retrait, l'export W3C `identifying`
et la colonne « zone » du tableur. Ce qu'elle ne couvre pas : les pages de PDF sans
image (lot 3 bis), les annotations libres hors index (inchangées).

Préparation : la base d'exploration (`data/exploration.db`, Por Favor rapatrié sans
clé) après la passe `tra-1-parcourir.md` (table des personnes, index des dessins et
ours importés). Puis `ARCHIVES_DB=data/exploration.db ARCHIVES_CONFIG=<config sans
clé qui vise https://api.nakala.fr> uv run uvicorn archives_tool.api.main:app --port
8001`. Les images viennent de l'IIIF de Nakala (réseau requis).

### Tracer depuis l'index

- [ ] Page « Index » du n° 116 (1976), « Compléter » sur un dessin de Cesc : son image
  a un lien « Tracer la zone » ; une pièce sur l'item entier (l'ours) n'en a pas
- [ ] La page « Zone de la pièce » nomme la pièce, l'image et ses personnes, et montre
  l'image en entier ; un glissé trace un rectangle (il ne déplace pas l'image), et
  « Enregistrer la zone » devient actif
- [ ] « Polygone », un clic par point, double-clic pour fermer : la forme remplace le
  rectangle ; « Enregistrer la zone » ramène à l'index, où la colonne « Où » dit
  « · zone » et le lien devient « Retracer la zone »
- [ ] « Retracer la zone » montre la zone enregistrée ; une nouvelle forme la remplace
  à l'enregistrement (toujours une seule zone)
- [ ] La console du navigateur ne montre aucune erreur ni violation de CSP sur cette
  page

### Visionneuse et liseuse

- [ ] Visionneuse de catalogage de la même image : la zone est en ambre ; le panneau
  des annotations la nomme par sa personne (« Cesc (1927-2006) ») ; un clic dessus
  ouvre un popup « Pièce : Dessin — Cesc »
- [ ] La liseuse (consultation) de la même image montre la zone en ambre, sans
  pouvoir la modifier
- [ ] « Annoter », tracer un rectangle sur une autre région : le popup a un choix
  « Pièce de l'index » qui liste les pièces de l'image (« (a déjà une zone) » pour
  celle de Cesc) ; choisir une autre pièce, ajouter un tag, « Ok » : la zone passe en
  ambre et le panneau la nomme par les personnes de la pièce
- [ ] Rouvrir son popup et choisir « — aucune — » : la zone garde son tag, perd son
  nom de personne et sa couleur ambre ; l'index de l'item ne la compte plus
- [ ] Ajouter une personne à la pièce de Cesc depuis l'index : sans retracer, la
  visionneuse nomme les deux personnes sur sa zone

### Retrait

- [ ] « Retirer la zone » (page de la zone) : l'index ne dit plus « · zone », la
  visionneuse ne montre plus la zone
- [ ] Retirer l'image d'une pièce qui a une zone tracée depuis l'index : la zone
  disparaît aussi de la visionneuse

### Exports

- [ ] « Personnes », filtré sur Por Favor, « zones en W3C » : un fichier `.json`
  (AnnotationCollection), une annotation `identifying` par participation sur une zone,
  avec la zone pour cible et la personne et le rôle pour corps
- [ ] L'export xlsx du même index a une colonne « zone » remplie pour ces
  participations (`xywh=pixel:…` ou `<svg>…`), vide pour les autres
- [ ] `uv run archives-tool index exporter -o zones.json --fonds PF --db-path
  data/exploration.db` écrit le même contenu et le dit (« N annotation(s) W3C »)

### Lecture seule

- [ ] Instance en lecture seule : la page de la zone montre l'image et la zone sans
  outils ni formulaire ; un POST répond 423
