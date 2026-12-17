---
passe: Suggestions depuis le texte
chantier: TRA-1
duree: 30 min
---

# QA — suggestions depuis le texte (TRA-1, lot 2 ter)

Ce que la passe couvre : la page « Suggestions depuis le texte » pour un fonds et pour
un item, les noms inconnus (ignorer, créer, rattacher), l'écriture en lot et son
annulation, les rapprochements tolérés (suggestions et import), la commande
`archives-tool index suggerer`. Ce qu'elle ne couvre pas : les zones (lot 3), les
signatures dessinées dans l'image (ce n'est pas du texte).

Préparation : la base d'exploration (`data/exploration.db`, Por Favor rapatrié sans
clé) après la passe `tra-1-parcourir.md` (table des personnes, index des dessins et
ours importés). Extraire le texte de tout le fonds, avec une config **sans clé** qui
vise `https://api.nakala.fr` (lecture d'une donnée publique seulement) :
`uv run archives-tool texte extraire --fonds PF --db-path data/exploration.db --config
<cette config> --no-dry-run` (environ 6 min). Puis `ARCHIVES_DB=data/exploration.db
ARCHIVES_CONFIG=<cette config> uv run uvicorn archives_tool.api.main:app --port 8001`.

### Accès

- [ ] « Personnes » de l'en-tête, filtré sur le fonds Por Favor : un lien
  « Suggestions depuis le texte » mène à `/index/texte?fonds=PF` ; sans filtre de
  fonds ni de collection, le lien n'apparaît pas
- [ ] La page « Index » d'un numéro a une section « Suggestions depuis le texte » ;
  « Voir les suggestions » ouvre la même page, limitée à l'item (« l'item … » dans le
  titre), avec un lien de retour vers l'index de l'item
- [ ] `/index/texte` sans fonds ni collection répond 400 ; avec une cote inconnue, 404

### Aperçu du fonds

- [ ] Sur le fonds : 178 items, 6415 pages de texte, 461 lignes ; 264 participations à
  écrire, 6 déjà dans l'index, 231 noms inconnus, en moins de 5 s
- [ ] Les noms inconnus viennent en tête, par nombre d'occurrences : « Manolo V el
  Empecinado » (73), « EL PERICH » (16), « Jordi Socías » (12)…
- [ ] Un nom rapproché par tolérance est marqué (« rapproché : ordre des mots » pour
  « Jaime Perich », « espaces » pour « O S K I ») et nomme la forme retenue
- [ ] Les lignes sont groupées par numéro ; le lien d'une ligne ouvre la liseuse sur la
  bonne page, où le crédit se lit
- [ ] Une ligne de Cesc déjà indexée par le `.xls` est « déjà dans l'index », pas « à
  écrire »

### Noms inconnus

- [ ] Sur un numéro où figurent « Manolo V el Empecinado » et « EL PERICH » : « créer »
  le premier, « rattacher » le second à « Perich, Jaime » (proposé par la liste),
  « Revoir l'aperçu » : les deux lignes passent « à écrire », rien n'est encore écrit
  (l'index de l'item n'a pas changé)
- [ ] « Rattacher » à un nom absent de l'index affiche une erreur sur la ligne, sans
  rien écrire
- [ ] « Écrire » : le bandeau dit ce qui a été écrit (pièces, participations, personne,
  variantes) ; l'index de l'item montre l'article et, dessous, « ↳ Dessin » de Perich
- [ ] La page de Perich liste « EL PERICH » parmi ses variantes, en signature ; celle
  de Manolo V existe, avec sa pièce
- [ ] Relancer l'aperçu : ces lignes sont « déjà dans l'index » ; « Écrire » est grisé
  s'il ne reste rien à écrire

### Lot et annulation

- [ ] « Annuler ce lot » dans le bandeau : l'article, le dessin, Manolo V et la
  variante disparaissent ; la page `/index/lots` montre le lot `texte`, annulé
- [ ] `uv run archives-tool index lots --db-path data/exploration.db` liste ce lot,
  forme `texte`, source « Texte des pages : l'item … »

### Import toléré

- [ ] Sur la page « Index » d'un numéro, importer son ours (profil de la passe
  `tra-1-index.md`) : si une forme n'est rapprochée que par tolérance, l'aperçu le
  marque (« rapproché : … »), et l'écriture ajoute la forme lue en variante

### CLI

- [ ] `uv run archives-tool index suggerer --fonds PF --db-path data/exploration.db`
  (simulation) donne les mêmes comptes que la page et liste les noms inconnus ; rien
  n'est écrit
- [ ] Sans `--fonds`, `--collection` ni `--item`, la commande sort en erreur (code 2)
  avec un message clair

### Lecture seule

- [ ] Instance en lecture seule : la page s'affiche sans les boutons ni les choix des
  noms inconnus ; un POST répond 423
