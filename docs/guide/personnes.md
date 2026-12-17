# Index de personnes

L'index dit **qui a fait quoi, où** : une personne, sur une pièce d'un item
(un dessin, un article, l'ours d'un numéro), dans un rôle. Il appartient à
la couche ColleC : il marche sur tous les fonds, y compris ceux d'autres
déposants rapatriés de Nakala, et n'est jamais poussé vers Nakala.

- Une **personne** a une forme retenue et des **variantes** (graphies,
  signatures, monogrammes, pseudonymes, nom civil). Un pseudonyme collectif
  (ou qui a sa propre carrière) est une personne à part, **liée** à chacun de
  ses membres.
- Une **pièce** est ce qu'on repère dans un item ; elle est sur une ou
  plusieurs images, ou sur l'item entier (« X a collaboré au n° 12 »).
- Une **participation** relie une personne à une pièce, avec un rôle et une
  certitude (signée, attribuée, douteuse).

Le CLI : [`archives-tool index`](cli/index-personnes.md).

## L'index d'un item

Sur la notice d'un item, **« Index »** ouvre ses pièces et leurs personnes.

- **Ajouter une participation** : un nom (une forme connue désigne la
  personne, un nom nouveau la crée), un rôle, un type de pièce, une image
  (ou l'item entier), une page imprimée, une certitude. Rôles et types se
  choisissent dans leurs vocabulaires, ou s'y ajoutent.
- **Créateurs déclarés sur Nakala** : proposés, rapprochés de l'index, jamais
  écrits d'office ; « Ajouter » en fait une participation sur l'item entier.
- **Retirer** une participation ; la pièce part avec sa dernière
  participation.

## Importer un index

Un index existe souvent déjà, joint à l'item : un tableur des dessins page
par page, un ours en JSON, une table des personnes. Dans « Index », la
section **« Importer depuis une annexe »** liste les tableurs et JSON de
l'item.

1. **« Importer… »** ouvre un formulaire de profil : la forme (index
   tabulaire, ours, tableau de personnes) et les colonnes, proposées d'après
   leur nom. Pour un ours, les intitulés de rôle lus sont listés : les ranger
   dans la **table des rôles** (« Colaboradores = Collaboration »).
2. **« Voir l'aperçu »** : ligne par ligne, ce qui serait écrit, ce qui est
   déjà là, ce qui n'est pas compris (image introuvable, nom vide, nom
   ambigu, rôle inconnu), les noms rapprochés et les personnes nouvelles.
   Celles qui ressemblent à une personne de l'index sont signalées.
3. **« Écrire »** : l'import forme un **lot**, annulable tout de suite
   (« Annuler ce lot ») ou plus tard depuis la page des lots
   (`/index/lots`).

Pour tout un fonds en une fois (chaque item et son annexe), ou pour un index
unique de tout le fonds, passer par la [CLI](cli/index-personnes.md), avec un
[profil d'index](../reference/profils.md#profil-dindex-de-personnes-tra-1)
en YAML.

## La page d'une personne

Le bouton **« Personnes »** de l'en-tête ouvre l'index de toute la base (y
compris les personnes encore sans pièce) ; la
page d'un fonds ou d'une collection a le sien (sous-collections comprises).
On y cherche par une forme ou une variante, et on l'**exporte** en CSV ou en
Excel.

La page d'une personne montre :

- sa **fiche** : forme retenue (changer de forme garde l'ancienne en
  variante), genre, dates, notes, liens d'autorité (IdRef, BnF, VIAF,
  Wikidata) et autres liens ;
- ses **variantes** : une forme qui désigne déjà une autre personne est
  refusée (c'est un doublon : on fusionne) ;
- ses **liens** : les membres d'un pseudonyme collectif, ou les pseudonymes
  auxquels elle appartient ;
- ses **pièces**, une fois chacune même sur plusieurs images, groupées par
  fonds et item, avec une vignette qui ouvre la liseuse à la bonne page ;
- les **doublons probables**, sous « Peut-être la même personne » (même forme sans espaces ni ponctuation, un mot
  à une lettre près, même nom et initiale compatible) ;
- **Fusionner** : l'autre personne devient une variante de celle-ci, et ses
  pièces, variantes et liens passent ici. Une fusion est un lot : elle
  s'annule depuis le bandeau qui la confirme, ou depuis la page des lots.

En lecture seule de l'instance, tout se consulte ; les formulaires sont
masqués et les écritures refusées.
