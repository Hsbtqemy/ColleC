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
  participation, sauf si d'autres pièces en font partie.
- **Compléter** une pièce (sous son nom) : son type, son titre et la pièce
  dont elle fait partie ; une personne de plus (ou la même dans un autre
  rôle) ; une image de plus, ou une image en moins.

Un item fait d'un **seul PDF** (sans image de page) se décrit **page par
page** : le PDF figure parmi les images, avec « (préciser la page) », et un
champ **« Page du PDF »** dit où est la pièce (1 par défaut ; refusée si le
PDF n'a pas cette page). L'index affiche « num.pdf — p. 3 » et mène à cette
page dans la liseuse.

Une pièce peut **faire partie** d'une autre : les dessins d'une rubrique,
les photos d'un entretien. Chaque contribution est sa propre pièce, avec ses
personnes et ses images ; l'index de l'item les montre en arbre, chaque pièce
suivie de ses parties (« ↳ »). Une pièce ne peut pas faire partie d'elle-même
ni de l'une de ses parties.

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
   Celles qui ressemblent à une personne de l'index sont signalées. Un nom
   rapproché **par tolérance** (sans les espaces : « O S K I » ; sans l'ordre
   des mots : « Jaime Perich » pour « Perich, Jaime ») est marqué ; à
   l'écriture, la forme lue s'ajoute à la personne en variante.
3. **« Écrire »** : l'import forme un **lot**, annulable tout de suite
   (« Annuler ce lot ») ou plus tard depuis la page des lots
   (`/index/lots`).

Pour tout un fonds en une fois (chaque item et son annexe), ou pour un index
unique de tout le fonds, passer par la [CLI](cli/index-personnes.md), avec un
[profil d'index](../reference/profils.md#profil-dindex-de-personnes-tra-1)
en YAML.

## Suggestions depuis le texte

Quand les pages ont un texte (couche texte d'un PDF, OCR, saisie), ses
lignes de crédit proposent des participations : « Textos: Manolo V »,
« Dibujos: Perich », « Texto y dibujos: Kim ». Une signature « por X »
n'est proposée que si le nom est déjà dans l'index.

- **Où** : depuis l'index filtré sur un fonds ou une collection, le lien
  « Suggestions depuis le texte » ; depuis l'index d'un item, « Voir les
  suggestions ».
- **Ce que montre la page** : les comptes (à écrire, déjà dans l'index,
  inconnus), puis les **noms inconnus**, puis chaque ligne de crédit, item
  par item, avec un lien vers sa page dans la liseuse. Un nom rapproché par
  tolérance est marqué.
- **Un nom inconnu** : « ignorer » (défaut), « créer » la personne, ou
  « rattacher » à une personne de l'index (la forme lue devient sa variante,
  signature). « Revoir l'aperçu » montre l'effet avant d'écrire.
- **Les pièces** : une ligne qui crédite un texte (ou un scénario, un
  entretien) donne un article, et ses dessins ou photos en sont des parties ;
  sinon, une pièce par crédit. Chaque pièce est sur l'image de sa page.
- **« Écrire »** forme un lot (« texte »), annulable comme un import ; les
  participations sont « attribuées ». Relancer ne crée pas de doublon.

Les intitulés reconnus (espagnol, catalan, français, anglais) se règlent
dans « Profil » ; pour tout un fonds en une commande :
[`archives-tool index suggerer`](cli/index-personnes.md#index-suggerer).

## La page d'une personne

Le bouton **« Personnes »** de l'en-tête ouvre l'index de toute la base (y
compris les personnes encore sans pièce) ; la
page d'un fonds ou d'une collection a le sien (sous-collections comprises).
On y cherche par une forme ou une variante, on le **filtre** par rôle et
par type de pièce (« Dessin » ne garde que les dessinateurs), et on
l'**exporte** en CSV ou en Excel, filtré ou non.

La page d'une personne montre :

- sa **fiche** : forme retenue (changer de forme garde l'ancienne en
  variante), genre, dates, notes, liens d'autorité (IdRef, BnF, VIAF,
  Wikidata) et autres liens ;
- ses **variantes** : une forme qui désigne déjà une autre personne est
  refusée (c'est un doublon : on fusionne) ;
- ses **liens** : les membres d'un pseudonyme collectif, ou les pseudonymes
  auxquels elle appartient ;
- ses **pièces**, une fois chacune même sur plusieurs images : un mur de
  vignettes (la première image de la pièce), par date de l'item puis par cote,
  filtrable par rôle et par type ; chaque carte nomme les autres personnes de
  la pièce (« avec … ») et la pièce dont elle fait partie, et ouvre la liseuse
  à la bonne image. Les pièces sans image (l'ours d'un numéro) suivent, en
  liste ;
- les **doublons probables**, sous « Peut-être la même personne » (même forme sans espaces ni ponctuation, un mot
  à une lettre près, même nom et initiale compatible) ;
- **Fusionner** : l'autre personne devient une variante de celle-ci, et ses
  pièces, variantes et liens passent ici. Une fusion est un lot : elle
  s'annule depuis le bandeau qui la confirme, ou depuis la page des lots.
- **Supprimer** : la confirmation dit ce qui part avec elle (ses
  participations, les items concernés, les pièces qui resteraient sans
  personne). La suppression est un lot, annulable depuis le bandeau de
  l'index ou la page des lots. Elle est refusée tant que la personne est liée
  à un pseudonyme ou à un membre : retirer le lien d'abord.

## Zones

Sans zone, un emplacement désigne l'image entière. Une **zone** désigne la
région de la pièce : le dessin dans la page, l'article à côté.

- **Depuis l'index de l'item** : sous « Compléter », chaque image d'une pièce
  a **« Tracer la zone »**. La page montre l'image : choisir « Rectangle »
  (glisser) ou « Polygone » (un clic par point, double-clic pour fermer),
  tracer, puis **« Enregistrer la zone »**. Une nouvelle forme remplace la
  précédente ; « Retracer la zone » la reprend, « Retirer la zone » rend
  l'image entière. La colonne « Où » signale les pièces qui ont une zone.
- **Dans la visionneuse** (catalogage, « Annoter ») : après le tracé, le
  popup a un choix **« Pièce de l'index »** parmi les pièces de l'image ; la
  zone revient à la pièce choisie, en gardant ses tags et son commentaire.
  « — aucune — » la détache.

Une zone revient à une seule pièce. Ce qu'elle dit des personnes vient de
l'index : une personne ajoutée à la pièce apparaît sur la zone sans la
retracer. Les zones de l'index s'affichent en ambre dans la visionneuse et
la liseuse, nommées par leurs personnes. Retirer l'image d'une pièce retire
sa zone ; une zone dont la pièce disparaît autrement reste dans la
visionneuse, sans nom, à rattacher ou supprimer.

L'export « zones en W3C » de l'index donne une annotation `identifying` par
participation sur une zone (la zone, la personne, le rôle) ; le tableur a une
colonne « zone ». Une page de PDF se zone comme une image : la page
« Tracer la zone » la montre rendue en image ; la zone garde sa page, en
pixels de la page à 300 dpi, et sa cible W3C la dit par `#page=N`.

## Dans la liseuse

Sous la notice, **« Sur cette image »** nomme les pièces de l'image affichée
et leurs personnes, et compte celles qui portent sur l'item entier (l'ours) ;
« Index de l'item » ouvre la page « Index ».

Ouverte depuis le mur d'une personne, la liseuse garde cette personne (et son
filtre) : **« Pièce précédente »** et **« Pièce suivante »** passent d'une de
ses pièces à l'autre, d'un item à l'autre, dans l'ordre du mur. Plusieurs de
ses pièces sur une même image forment une seule étape.

En lecture seule de l'instance, tout se consulte ; les formulaires sont
masqués et les écritures refusées.
