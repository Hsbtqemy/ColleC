---
chantier: ORD-1
statut: à venir
---

# ORD-1 — ordre des pages d'un item

**Point de départ** — constat de la simulation `texte extraire` sur tout Por Favor
(2026-12-16, base d'exploration, lecture seule) : dans 110 numéros sur 173, les images
sont numérotées 1 à n dans leur nom, mais rangées autrement dans le dépôt Nakala ; dans
102 d'entre eux, la couverture (`…_001.jpg`) est le dernier fichier. Le rapatriement
reprend l'ordre de `files[]` (que Nakala conserve), donc la liseuse montre la couverture
en dernière page. L'appariement PDF ↔ images de TRA-1 ne dépend plus de ce rang ; la
lecture, si. Décidé le 2026-12-16 : chantier à part, cadré avant tout code.

## Reste

### Cadrage
- [ ] La règle est écrite avant tout code (note ou `structure-projet.md`) : d'où vient
  l'ordre proposé (numéro final des noms d'images, quand il range toutes les pages sans
  doublon), ce qui est réordonné (les pages ; documents et annexes à part), où vit
  l'ordre (couche ColleC ou `Fichier.ordre` repoussé vers Nakala)
- [ ] Une sonde sur apitest relève si l'ordre de `files[]` se change sur une donnée
  existante, et si cela crée une nouvelle version

### Ordre proposé
- [ ] Un item dont les images sont rangées autrement que leurs numéros est signalé, avec
  l'ordre proposé en aperçu ; rien ne change sans confirmation (test sur un item à la
  Por Favor, couverture en dernier)
- [ ] Le réordonnancement s'applique à un item, à une collection ou à un fonds, et
  s'annule (test)

### Nakala
- [ ] Sur une donnée qu'on peut modifier, le nouvel ordre se repousse et une mise à jour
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
