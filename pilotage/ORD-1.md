---
chantier: ORD-1
statut: livré
---

# ORD-1 — ordre des pages d'un item

**Point de départ** — constat de la simulation `texte extraire` sur tout Por Favor
(2026-12-16, base d'exploration, lecture seule) : dans 110 numéros sur 173, les images
sont numérotées 1 à n dans leur nom, mais rangées autrement dans le dépôt Nakala ; dans
102 d'entre eux, la couverture (`…_001.jpg`) est le dernier fichier. Le rapatriement
reprend l'ordre de `files[]` (que Nakala conserve), donc la liseuse montre la couverture
en dernière page. L'appariement PDF ↔ images de TRA-1 ne dépend plus de ce rang ; la
lecture, si. Décidé le 2026-12-16 : chantier à part, cadré avant tout code.

**Arrêté sur** — cadrage (`docs/developpeurs/ordre-pages-cadrage.md`) et mise en œuvre
du 2026-12-17, commit `9f25bb1` : aperçu, remise en ordre par lot annulable, ordre tenu dans ColleC
face à la mise à jour, ordre poussé avec les fichiers. Sonde apitest du 2026-12-18
(`scripts/explorer_ordre_fichiers_nakala.py`, donnée publiée `nkl.111biasj`) : réordonner
`files[]` est accepté et se fait en place, sans nouvelle version. Audit de l'interface
du 2026-12-18 : ses deux constats sur l'aperçu (phrase de garantie en gris 400, « Annuler »
sans envoi unique) corrigés, commit `71e6db8`. Retours de la passe de QA en cours
(2026-12-18) : liens « Revenir à la fiche » et « Ouvrir la liseuse » après une remise en
ordre, « Voir ou annuler » sur la fiche d'un item remis en ordre, commit `11caafe` ;
liens « voir : fiche · liseuse » sur chaque item de l'aperçu, commit `a0ed8f2` ;
titres et tri naturel par titre dans l'aperçu, commit `f863e4c` ; bouton « Ordre des
pages » sur toute fiche d'item, commit `2441b2e` ; ligne d'item lisible à 400 px,
commit `f85bb16` ; items de l'aperçu séparés, commit `bedb87a` ; et
le surlignage de la recherche rendu discret et retirable (`5ebd87a`, hors ORD-1).
Passe de QA `pilotage/qa/ord-1-ordre-pages.md` jouée le 2026-12-18 : 12/12 (commit
`871969e`) ; les cases ajoutées ensuite sur ces retours attendent la prochaine partie.
**Livré le 2026-12-18.**

## Reste

### Cadrage
- [x] La règle est écrite avant tout code (note ou `structure-projet.md`) : d'où vient
  l'ordre proposé (numéro final des noms d'images, quand il range toutes les pages sans
  doublon), ce qui est réordonné (les pages ; documents et annexes à part), où vit
  l'ordre (couche ColleC ou `Fichier.ordre` repoussé vers Nakala)
- [x] Une sonde sur apitest relève si l'ordre de `files[]` se change sur une donnée
  existante, et si cela crée une nouvelle version

### Ordre proposé
- [x] Un item dont les images sont rangées autrement que leurs numéros est signalé, avec
  l'ordre proposé en aperçu ; rien ne change sans confirmation (test sur un item à la
  Por Favor, couverture en dernier)
- [x] Le réordonnancement s'applique à un item, à une collection ou à un fonds, et
  s'annule (test)

### Nakala
- [x] Sur une donnée qu'on peut modifier, le nouvel ordre se repousse et une mise à jour
  juste après ne trouve aucune différence ; sur une donnée en lecture seule, l'ordre
  reste dans ColleC (tests)

## Contexte

Ordre au rapatriement : `api/services/nakala.py` (`ordre` = rang parmi les fichiers
créés) ; au dépôt et au push, `Fichier.ordre` fixe l'ordre de `files[]`
(`nakala_fichiers.py`, hypothèse H5 : ordre envoyé = ordre restitué). Sur une donnée
tierce (Por Favor), ColleC ne peut pas repousser : l'ordre corrigé n'y vivrait que
localement, ce qui pose la question des deux couches (`structure-projet.md` § 6).

Les 11 autres numéros : 9 ont moins d'images que de pages de PDF (images manquantes,
numéros à trous), 2 ont des numéros qui ne commencent pas à 1 ou sautent sans que le
nombre change (n° 82 et 210). L'ordre proposé devra les traiter sans rien inventer.

Décisions du 2026-12-17 (note de cadrage) : une seule colonne `Fichier.ordre` et une
marque `Item.ordre_local_le` (l'ordre est tenu dans ColleC, la mise à jour ne le défait
plus) ; seules les pages permutent, document et annexes gardent leur place ; un journal
par lot (`lot_ordre`) ; un item à trous est trié et ses numéros absents signalés.
Mesure sur la base d'essai : 121 items à remettre en ordre (les 110 plus les 11), 52 en
ordre, aucun sans proposition.
