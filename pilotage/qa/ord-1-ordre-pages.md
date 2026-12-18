---
passe: Ordre des pages
chantier: ORD-1
duree: 15 min
---

# QA — ordre des pages d'un item (ORD-1)

Ce que la passe couvre : le signal sur la fiche d'un item, l'aperçu de l'ordre proposé
(item, collection, fonds), la remise en ordre, son annulation, la liseuse après coup.
Ce qu'elle ne couvre pas : le push de l'ordre vers Nakala (Por Favor est en lecture
seule ; couvert par les tests), la mise à jour depuis Nakala qui garde l'ordre (tests).

Préparation : une **copie** de la base d'exploration (Por Favor rapatrié sans clé),
migrée (`uv run alembic -x db=<copie> upgrade head`), le serveur lancé sur elle. Jamais
`data/archives.db`.

### Signal et aperçu d'un item

- [ ] Fiche du n° 57 (`PF-d993wy90`) : un bandeau « Les pages ne suivent pas leurs
  numéros (rangées 2–36, 1) » avec le lien « Voir l'ordre proposé »
- [ ] La fiche d'un numéro déjà en ordre n'a pas ce bandeau
- [ ] L'aperçu du n° 57 : « pages rangées 2–36, 1 → 1–36 », la case cochée, la mention
  « Lecture seule sur Nakala » ; rien n'a changé tant qu'on n'a pas confirmé (la
  liseuse montre encore la couverture en dernier)
- [ ] « Remettre en ordre » : bandeau « 1 item(s) remis en ordre » avec « Annuler » ;
  la liseuse ouvre sur la couverture, les pages se suivent 1 à 36 ; le PDF, le
  tableur et le JSON restent sous « Autres fichiers »
- [ ] « Annuler » : bandeau « Remise en ordre annulée » ; la couverture revient en
  dernier

### Fonds et collection

- [ ] Page du fonds PF : un bouton « Ordre des pages » ; son aperçu compte 121 items à
  remettre en ordre, 57 déjà en ordre (dont les 5 qui ont moins de deux pages) et 0 sans
  ordre proposé
- [ ] Le n° 82 (`PF-3a99abdk`) y montre « numéros absents : 25, 26 (rien n'est
  inventé) » ; le n° 210 (`PF-7eed6w18`) des numéros absents en tête
- [ ] Décocher deux items puis « Remettre en ordre » : ces deux-là gardent leur ordre,
  les autres sont rangés ; l'aperçu du fonds ne propose plus que les deux décochés
- [ ] Page de la collection PF : le bouton « Ordre des pages » mène au même aperçu
  (portée « Collection PF (et ses sous-collections) »)
- [ ] Sous « remise(s) en ordre précédente(s) » (liste repliée, à déplier), la remise
  du fonds est listée (date, portée, nombre d'items) ; « Annuler » rend l'ordre d'avant
  à tous ses items

### Tenue de l'écran

- [ ] Aperçu du fonds en fenêtre étroite (≈ 400 px) : les compteurs passent à la
  ligne, les lignes d'items restent lisibles ; seul l'en-tête commun déborde (sa barre
  de boutons, comme sur toutes les pages)
- [ ] Aucune erreur dans la console du navigateur sur l'aperçu et la fiche
