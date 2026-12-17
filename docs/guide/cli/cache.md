# Cache de l'instance

Le cache garde ce que ColleC peut refaire, pour ne pas le refaire à chaque
fois (TRA-1, lot 3 bis) :

- `binaires/` : les **PDF téléchargés de Nakala**, pour l'extraction du
  texte (`texte extraire`), l'import de l'index depuis une annexe et le rendu
  des pages. Un PDF ne se télécharge qu'une fois ;
- `pages/` : les **pages de PDF rendues en image** pour la visionneuse, en
  deux tailles (la moitié, puis la pleine résolution au zoom), à 300 dpi au
  plus et sans dépasser la résolution du scan embarqué.

Il vit à côté de la base (`data/archives.db.cache/` pour `data/archives.db`),
ou là où le dit la clé `cache` du `config_local.yaml`
([configuration](../../premiers-pas/configuration.md#le-cache-de-linstance)).
Un fichier local n'y est jamais copié ; un PDF local modifié se rend de
nouveau (sa taille et sa date entrent dans le nom du dossier de ses pages).

## `cache etat`

```bash
archives-tool cache etat
```

Le dossier, puis le nombre de fichiers et le poids des PDF téléchargés, des
pages rendues et du total.

## `cache vider`

```bash
# Simulation (défaut) : ce qui serait effacé.
archives-tool cache vider

# Vider.
archives-tool cache vider --no-dry-run
```

N'efface que ce que le cache a écrit lui-même dans `binaires/` et `pages/`
(les noms `<n° du fichier>-<identité du binaire>`) : la clé `cache` peut viser
un dossier qui contient autre chose, qui reste, même rangé dans un `pages/`.
`cache etat` ne compte que ces mêmes fichiers. Rien n'est perdu : un PDF de
Nakala se retélécharge, une page se rend de nouveau, à la première demande.

Options communes : `--db-path` (la base, dont le cache est voisin ;
`data/archives.db` par défaut) et `--config` (`config_local.yaml`).
