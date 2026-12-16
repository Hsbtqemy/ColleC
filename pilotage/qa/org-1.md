---
passe: Organisation et Nakala
chantier: ORG-1
duree: 40 min
---

# QA — organisation et Nakala (ORG-1)

Ce que la passe couvre : l'arbre des collections dans l'interface, les aperçus Nakala
(dépôt, synchronisation, rapatriement, recherche, mise à jour), la lecture seule par
couche, l'assistant d'import vers une collection. Ce qu'elle ne couvre pas : la
publication (définitive, même sur apitest), les titres multilingues (LANG-1), les
commandes de la CLI (couvertes par les tests).

Préparation : une base jetable (`uv run archives-tool demo init`, puis
`ARCHIVES_DB=data/demo.db uv run uvicorn archives_tool.api.main:app --port 8001`) et une
config Nakala qui vise **apitest**, jamais la production : la passe dépose des données
(statut `pending`) et crée des collections privées. Les supprimer sur apitest en fin de
passe. Pour l'autre déposant, la collection publique `10.34847/nkl.e5a2qs1i` (compte
tnakala) convient.

### Arbre des collections

- [ ] Sur la page d'un fonds, « + Sous-collection » depuis une collection crée une
  collection placée sous elle ; la page du fonds la montre en retrait sous son parent
- [ ] Le formulaire d'une nouvelle sous-collection propose un titre Nakala de la forme
  « Fonds / Série – Sous-série », que l'on peut modifier avant d'enregistrer
- [ ] Placer une collection sous l'une de ses propres sous-collections est refusé avec
  un message qui parle de cycle ; rien ne change dans l'arbre
- [ ] La page d'une collection qui a des sous-collections compte et liste aussi les items
  de ses sous-collections ; retirer un item de la collection ne le retire pas des
  sous-collections

### Dépôt et synchronisation

- [ ] « Déposer sur Nakala » sur un fonds jamais déposé montre un aperçu, puis dépose :
  la miroir reçoit un DOI, les items déposés passent en `pending`
- [ ] Après avoir créé deux sous-collections et rangé un item dans chacune,
  « Synchroniser l'organisation » montre les collections à créer (chacune décochable),
  les titres et les rattachements prévus ; appliquer crée les collections sur Nakala
- [ ] Sur Nakala, un item rangé dans une sous-collection est aussi dans ses ancêtres
  et dans la miroir
- [ ] Une seconde synchronisation n'a plus rien à proposer
- [ ] Déplacer un item d'une sous-collection à l'autre : l'aperçu propose le nouveau
  rattachement d'office et le détachement **décoché** ; la collection qui se vide est
  signalée, sans proposition de suppression
- [ ] Appliquer sans cocher le détachement laisse l'item dans l'ancienne collection sur
  Nakala ; le cocher puis appliquer l'en retire

### Rapatriement et recherche

- [ ] Sur la page Nakala, chercher un mot du titre d'une collection publique liste les
  collections trouvées avec leur nombre de données ; celles déjà rapatriées sont
  marquées
- [ ] Cocher deux collections d'un même déposant et donner une cote et un titre de
  nouveau fonds : l'aperçu montre le nouveau fonds et une collection à plat par
  collection Nakala ; les cotes d'items sont un préfixe suivi de l'identifiant du DOI
- [ ] Coller un DOI de collection au lieu de chercher donne le même aperçu
- [ ] Valider la recherche sans rien cocher ramène à la page Nakala avec le message
  « Collez ou cochez au moins une collection Nakala. », pas une page d'erreur
- [ ] Rapatrier une collection vers une collection d'un fonds existant (champ « fonds »
  rempli) range ses items dans cette collection, sans créer de fonds
- [ ] Après le rapatriement d'une seule collection dans un nouveau fonds nommé
  autrement qu'elle, « Synchroniser l'organisation » ne propose de corriger aucun titre
  (la collection Nakala garde son titre)

### Lecture seule et droits

- [ ] Après le rapatriement de la collection d'un autre déposant, la page du fonds
  annonce les items en lecture seule sur Nakala
- [ ] Sur un tel item, les champs de la couche Nakala (titre, date, description…) ne
  s'éditent ni dans le formulaire ni en ligne ; l'état, les notes et les collections
  locales restent modifiables
- [ ] Sur un tel item, la transcription d'un scan s'affiche avec la mention « lecture
  seule » et sans formulaire
- [ ] La page du fonds ne propose ni « Pousser vers Nakala » ni « Publier » quand aucune
  donnée n'est modifiable
- [ ] Sur une collection rapatriée d'un autre déposant, le formulaire « Modifier »
  annonce la lecture seule et grise le titre sur Nakala, la description courte et le
  DOI ; sur sa page, la description et le DOI ne s'ouvrent pas au double-clic, le titre
  oui

### Mise à jour depuis Nakala

- [ ] Modifier sur Nakala le titre d'une donnée rapatriée, puis « Mettre à jour depuis
  Nakala » sur le fonds : l'aperçu montre le titre changé, coché si l'item est en
  lecture seule, décoché s'il est modifiable
- [ ] Appliquer la mise à jour tire le titre ; l'état et les notes locales de l'item
  sont intacts ; relancer l'aperçu n'a plus rien à proposer
- [ ] Le bouton « Mettre à jour depuis Nakala » d'une collection limite l'aperçu à cette
  collection et à ses sous-collections

### Import vers une collection

- [ ] Sur la page d'une collection, « Importer ici » ouvre l'assistant ; après le
  tableur, l'étape fonds a « fonds existant » coché, le fonds choisi et la cote de la
  collection remplie
- [ ] À l'étape fonds, passer de « nouveau fonds » à « fonds existant » remplace les
  champs du nouveau fonds par la liste des fonds ; choisir un fonds recharge les cotes
  proposées et la liste « Placée sous »
- [ ] Une nouvelle cote de collection avec un titre et un parent : l'aperçu dit
  « (existant) » pour le fonds et « (nouvelle) » pour la collection ; après l'import,
  la page de la collection s'ouvre, placée sous le parent, avec les items importés
- [ ] Un tableur dont une cote existe déjà dans le fonds : l'aperçu la nomme, et le
  bouton d'import ne crée rien
