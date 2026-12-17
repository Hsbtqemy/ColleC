# Liseuse de consultation

Mode de lecture distinct du mode édition, conçu pour parcourir un
item page par page sans interface de catalogage. Utile pour
relire une collection, vérifier un fac-similé, ou montrer un item
à quelqu'un sans risque de modification accidentelle.

## Accéder à la liseuse

Trois entrées possibles :

- **Bouton « Mode consultation »** dans le header de chaque page
  qui supporte la liseuse (item, fonds, collection). Sur la page
  item, le bouton ouvre l'item courant. Sur les pages fonds ou
  collection, il ouvre le premier item (cote ASC).
- **URL directe** : `/lire/<fonds>/<cote>` (ex. `/lire/PF/PF-001`).
- Depuis la **page item** en édition, basculer via le bouton
  header (l'URL préserve le fichier courant via `?fichier=N`).

Sur la liseuse, un bouton **« Cataloguer »** dans le bandeau
ramène à `/item/<cote>?fonds=<f>` (mode édition).

## Layout

Trois colonnes fixes :

| Zone | Contenu | Largeur |
| --- | --- | --- |
| Gauche | Cartouche métadonnées (lecture seule) | 280px |
| Centre | Visionneuse (image / PDF / fallback) | flex |
| Droite | Panneau de vignettes (toujours visible) | 200px |

Le bandeau en haut affiche le chip **« Consultation »** (couleur
distinctive bleue), la cote, le titre, et deux jeux de boutons :

- **Page ←/→** : navigue entre les fichiers de l'item courant.
- **Item ←/→** : navigue entre les items adjacents du fonds
  (cote ASC).

Avoir les deux jeux séparés résout une friction historique : avant,
« Suivant » changeait d'item et perdait la page de lecture
courante. Maintenant les rôles sont explicites.

## Visionneuse

Le composant `visionneuse_consultation.html` dispatche selon
l'extension du fichier courant :

- **Image** (JPG, PNG, TIFF, WebP, JP2…) → viewer **OpenSeadragon**
  avec zoom natif, pan, niveaux de détail. Source IIIF Nakala
  préférée (streaming progressif sans téléchargement complet) ;
  fallback aperçu local si dérivé généré ; sinon `<img>` direct.
- **PDF qui tient lieu des pages** (un item fait d'un seul PDF, sans
  image de page) → **page par page**, chaque page rendue en image par le
  serveur et montrée dans OpenSeadragon, comme une image : zoom, zones,
  pièces de l'index (TRA-1, lot 3 bis). Une barre « ‹ page / N › » mène
  d'une page à l'autre (`?page=N`) ; **« Document entier »** (`&vue=pdf`)
  ouvre le PDF dans PDF.js, « ← Page par page » y revient. La page arrive
  d'abord à mi-résolution, la pleine résolution (300 dpi au plus, jamais
  au-delà du scan embarqué) se charge au zoom. Le premier affichage d'un PDF
  de Nakala le télécharge dans le cache de l'instance
  ([`cache`](cli/cache.md)) ; chaque page se rend une fois (moins d'une
  seconde pour une page de Por Favor).
- **Autre PDF** (le PDF complet d'un item qui a aussi les images de ses
  pages) → viewer **PDF.js** embedded (build legacy + WASM
  OpenJPEG pour décoder les images JP2 typiques des fac-similés
  Nakala). Mode scroll continu : toutes les pages affichées d'un
  bloc, lazy render via IntersectionObserver. Couche texte OCR
  sélectionnable quand le PDF en contient.
- **Autres** (xlsx, audio, vidéo, archives…) → fallback HTML avec
  bouton **« Télécharger ... »** qui pointe :
  - vers la route locale `/item/<cote>/fichiers/<id>?fonds=<f>` si
    le fichier est sur disque,
  - vers `/data/<doi>/<sha>` sur Nakala si le fichier est
    Nakala-only (cas standard pour les exports Nakala).

## Navigation au fil du PDF

Le viewer PDF a sa **propre barre de contrôles** distincte des
boutons Page ←/→ du bandeau :

| Action | Bandeau (entre fichiers) | Barre PDF (entre pages du PDF) |
| --- | --- | --- |
| ← / → | change de **Fichier** | non |
| ‹ N/M › | non | scroll vers la **page** du PDF |
| ⤢ | non | recalcule le zoom largeur |
| − / + | non | zoom in/out |
| Télécharger | non | lien direct vers le PDF original |

Cette séparation surprend parfois (sur un PDF de 40 pages, `←/→`
clavier ne fait pas défiler les pages du PDF mais change le
fichier de l'item) — c'est volontaire : le scope « liseuse =
entre fichiers » reste cohérent quel que soit le format.

## Raccourcis clavier

| Touche | Effet |
| --- | --- |
| **`←`** | Fichier précédent (clic « Page précédente ») |
| **`→`** | Fichier suivant (clic « Page suivante ») |
| **`Esc`** | Retour catalogage (clic « Cataloguer ») |

Skip si le focus est dans un `<input>` / `<textarea>` /
`contenteditable` — vous pouvez sélectionner du texte dans la
couche OCR du PDF sans déclencher la navigation parasite.

## Panneau de vignettes

Toujours visible à droite (contrairement au panneau fichiers de
la page item qui est escamotable). Affiche jusqu'à 100 vignettes
36×48 par item, avec :

- **Numéro de page** sous chaque vignette.
- **Highlight bleu** sur la vignette du fichier courant.
- **Indicateur de saut d'ordre** (`⋯ manque entre 5 et 8`) si la
  séquence `Fichier.ordre` n'est pas continue.

Clic sur une vignette → swap HTMX simultané de trois fragments :
la visionneuse, le bandeau (boutons Page ←/→ rafraîchis), et le
panneau lui-même (highlight déplacé). Pas de reload, l'URL est
mise à jour côté client via `hx-push-url="true"` pour permettre
le bookmark d'une page précise.

## Pages, documents et annexes

Un item peut mêler des pages et d'autres fichiers : chez Por Favor, les
images des pages, le PDF complet du numéro, un tableur et un JSON. Chaque
fichier a un **rôle** (déduit du nom, modifiable dans le panneau des fichiers
de la visionneuse de catalogage) :

- **page** : une image, montrée dans la liseuse ;
- **document** : une autre représentation des pages, le PDF complet ;
- **annexe** : des données jointes (tableur, JSON, texte).

La liseuse ne parcourt que les **pages** (à défaut, pour un item fait d'un
seul PDF, les documents). Les autres fichiers sont listés sous les vignettes,
**« Autres fichiers »** : un PDF s'**ouvre** dans la visionneuse hors de la
séquence (`/lire/<fonds>/<cote>?autre=<id>`), tous se **téléchargent**.

## Texte de la page

Quand la page courante a du texte (`page_fichier`), un panneau
**« Texte de la page »** l'affiche en lecture seule. Pour un PDF, le panneau
suit la page visible. `?page=N` ouvre un PDF à la page *N* (lien d'un
résultat de recherche).

## Dispositions : image, image et texte, texte

Un sélecteur du bandeau (**Image · Image et texte · Texte**) choisit la
disposition de l'écran, selon l'usage (TRA-1, lot 4) :

| Disposition | Pour | Ce qu'on voit |
| --- | --- | --- |
| **Image** (défaut de la liseuse) | consulter | l'image ; le texte dans un panneau flottant en bas à gauche, ouvert pour une image, replié pour un PDF ; pas de panneau sur une page sans texte |
| **Image et texte** (défaut de la visionneuse de catalogage) | vérifier, corriger | l'image et le texte côte à côte |
| **Texte** | lire | le texte d'abord, sur toute la largeur de la page, en grand corps ; la notice et la liste des fichiers repliées, que le bouton **« Notice et fichiers »** du bandeau rouvre ; l'image cachée, que le bouton **« Montrer l'image »** ouvre à droite du texte (et « Cacher l'image » referme) |

Hors de « Image », le texte est une colonne toujours ouverte ; une page sans
texte y dit « Pas de texte pour cette page ». Le choix vaut pour un écran
(la liseuse d'un côté, la visionneuse de catalogage de l'autre), se retient
dans le navigateur (cookie `collec_disposition_liseuse`,
`collec_disposition_catalogage`) et survit au changement de page comme au
rechargement. En « Texte », montrer l'image ou rouvrir les panneaux se retient
de même, par écran (cookies `collec_image_<écran>`, `collec_panneaux_<écran>`) ;
dans la visionneuse de catalogage, le bouton s'appelle « Notice ». Les pièces de
l'index sur l'image, rangées sous la notice, se replient avec elle. Un PDF lu en
entier (PDF.js) dont l'image est cachée montre son texte à la suite, page par
page, au lieu de suivre la page visible. Sans JavaScript, le sélecteur
n'apparaît pas et l'écran garde sa disposition par défaut. Sur un écran
étroit (moins de 1100 px), le texte passe sous l'image en « Image et
texte » ; en « Texte », l'image demandée passe sous le texte, et les panneaux
rouverts aussi.

Le texte se saisit dans la visionneuse de catalogage
(`/item/<cote>/visionneuse`), dans le même panneau, qui y suit les mêmes
dispositions (« Image et texte » par défaut) : la saisie est marquée
« retouchée » et aucune passe automatique ne l'écrasera ; la case
« Verrouiller » écarte la page des passes. Le texte est de la couche ColleC :
il se saisit aussi sur un item en lecture seule sur Nakala. La **description
du fichier sur Nakala** n'est pas ce texte : elle se modifie sous son nom
dans le panneau des fichiers.

## Limites V0.9.3

- **Pas de bascule auto vers l'item suivant** en fin de séquence
  de fichiers. Si vous arrivez à la dernière page d'un item,
  cliquer une fois de plus sur « Page suivante » ne fait rien —
  utilisez « Item → » pour passer à l'item suivant. Choix
  d'utilisation : boutons explicites séparés préférés à un
  enchaînement implicite (l'utilisateur saurait perdu sur quel
  item il est).
- **PDF.js text layer cancellation** : si vous swappez très
  rapidement entre fichiers PDF, la couche texte d'un ancien
  rendu peut brièvement persister au-dessus du nouveau canvas.
  Mineur (200-300 ms), corrigeable V2 si gênant.
- **Cache des assets vendor PDF.js** : après une mise à jour de
  pdfjs (`npm install pdfjs-dist@<version>`, `npm run vendor`, commit
  de `vendor/`), Ctrl+F5 pour purger le cache navigateur sur
  `pdf.min.mjs`.
