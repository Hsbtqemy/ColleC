---
passe: Reconnaissance de texte
chantier: TRA-1
duree: 15 min
---

# QA — reconnaissance de texte (TRA-1, lot 5 bis)

Ce que la passe couvre : « Reconnaître » et « Reconnaître les zones vides » dans la
page de transcription, le refus d'une zone retouchée et d'une page verrouillée, la
marque « reconnu », la page sans le moteur. Ce qu'elle ne couvre pas : le tracé et la
saisie des zones (passe `tra-1-transcription.md`), la qualité comparée des moteurs
(mesurée dans la note de cadrage, § 12).

Préparation : l'extra installé (`uv sync --extra ocr`, ou `--all-extras`) ; comme pour
`tra-1-transcription.md`, une **copie** de la base d'exploration (Por Favor rapatrié
sans clé), le texte du n° 116 rempli, la copie migrée
(`uv run alembic -x db=<copie> upgrade head`), le serveur lancé sur elle. Prendre la
page 4 du n° 116 (l'éditorial et deux bulles dessinées en capitales).

### Une zone

- [ ] Sous la saisie, « Reconnaître » et « Reconnaître les zones vides » sont là ;
  sans zone, ils sont inactifs
- [ ] Tracer une zone sur la première bulle : la saisie montre le texte de la couche
  PDF, illisible, marqué « couche PDF » ; « Reconnaître » affiche « Lecture de la
  zone… », la saisie grisée, puis « Zone lue » : le texte de la bulle, une ligne par
  ligne dessinée (« GRAN ESPECTACION EN EL PAIS… »), marqué « reconnu » dans la liste
- [ ] La première lecture après le lancement du serveur prend quelques secondes de
  plus ; les suivantes, moins d'une seconde pour une bulle
- [ ] La saisie s'ouvre sur la première ligne du texte, pas sur la dernière
- [ ] Corriger un mot : la marque « reconnu » disparaît ; « Reconnaître » dit alors
  que la zone a été retouchée à la main, sans rien changer
- [ ] Vider la saisie, puis « Reconnaître » : la zone se relit

### Les zones vides d'une page

- [ ] Tracer deux zones sur des colonnes, en effacer les textes : « Reconnaître les
  zones vides » affiche « Lecture des zones vides… », puis « 2 zones lues » ; les
  autres zones n'ont pas changé ; « Texte de la page » suit
- [ ] Le relancer aussitôt : « Aucune zone vide sur cette page »

### Page verrouillée, moteur absent

- [ ] Verrouiller la page (texte de la page, dans la visionneuse), revenir à la page
  de transcription : les deux boutons sont inactifs, « Page verrouillée : pas de
  reconnaissance » à côté ; la saisie à la main marche toujours
- [ ] Dans un environnement sans l'extra (`uv sync --all-extras --no-extra ocr`), les
  boutons n'apparaissent pas et la page de transcription marche comme avant
- [ ] Aucune erreur dans la console du navigateur pendant la passe
