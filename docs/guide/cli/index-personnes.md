# Index de personnes

`archives-tool index` importe un index de personnes, liste et annule les
lots, exporte l'index (TRA-1). Tout reste dans la couche ColleC : rien n'est
envoyé vers Nakala. Le modèle (personne, variante, pièce, emplacement,
participation) est décrit dans le [schéma](../../reference/schema.md#index-de-personnes-tra-1) ;
l'usage dans l'interface, dans [Index de personnes](../personnes.md).

## `index importer`

Lit un index selon un [profil d'index](../../reference/profils.md#profil-dindex-de-personnes-tra-1)
et l'écrit en un **lot** annulable. Trois formes :

- **`tableau`** : un index tabulaire, une ligne par image (image, personne,
  rôle) ; chaque ligne donne une pièce sur cette image ;
- **`ours`** : un JSON aux entrées « rôle : nom » ; chaque entrée donne une
  participation à une pièce « ours » de l'item, sans emplacement ;
- **`personnes`** : un tableau de personnes (formes, pseudonymes, nom civil,
  dates, liens), sans pièce.

Le **rapprochement** des noms est exact (accents, casse et espaces ignorés),
sur la forme retenue ou une variante. Un nom qui désigne plusieurs personnes
est montré comme ambigu, pas importé. Un **rôle** absent de la table du
profil est montré, pas inventé. Les personnes nouvelles qui ressemblent à
une personne de l'index sont signalées (« peut-être : … ») : à fusionner
après coup sur la page de la personne. **Relancer** ne crée pas de doublon
(une pièce garde sa ligne d'origine).

Où lire l'index :

- sans `--fichier`, dans chaque item du périmètre, ses annexes qui répondent
  au motif `annexe` du profil (téléchargées de Nakala en fichier temporaire
  si elles ne sont pas sur le disque, sans clé pour une donnée publique) ;
- avec `--fichier`, un tableur unique : un index de tout un fonds (les images
  se cherchent alors dans tous les items du périmètre, `--fonds` requis), ou
  un tableau de personnes.

```bash
# Simulation (défaut) : lignes à écrire, déjà là, non comprises, et pourquoi.
archives-tool index importer -p profils/dessins.yaml --fonds PF

# Écrire.
archives-tool index importer -p profils/dessins.yaml --fonds PF --no-dry-run

# Un tableau de personnes donné.
archives-tool index importer -p profils/personnes.yaml --fichier personnes.ods --no-dry-run
```

| Option | Effet |
|---|---|
| `--profil/-p` | Profil d'index (YAML), obligatoire |
| `--fonds/-f`, `--collection`, `--item/-i` | Périmètre (comme `texte extraire`) |
| `--fichier` | Un tableur à lire au lieu des annexes des items |
| `--dry-run/--no-dry-run` | Simulation par défaut |
| `--db-path`, `--config` | Base et config locale (racines, section `nakala`) |

La sortie finit par l'identifiant du lot et la commande pour l'annuler.

## `index lots`

Liste les lots (imports, fusions et suppressions de personnes), du plus
récent : identifiant, date, forme, actif ou annulé, source, ce qui a été créé
ou retiré.

## `index annuler LOT`

Annule un lot, en simulation par défaut (`--no-dry-run` pour annuler). Un
import retire ses pièces, participations et variantes, et les personnes qu'il
a créées restées sans participation ni lien ; une personne qui a reçu entre
temps une participation d'ailleurs est gardée, et c'est dit. Une fusion
recrée la personne absorbée et lui rend ses variantes, participations et
liens. Une suppression (faite depuis la page de la personne) recrée la
personne, ses variantes, ses participations et les pièces parties avec elle.

## `index exporter`

Écrit l'index en tableur, une ligne par participation (personne, forme lue,
dates, rôle, certitude, type et titre de la pièce, la pièce dont elle fait
partie, fonds, item et son titre, fichier, page, page imprimée) : `.csv` (UTF-8 avec BOM, `;`) ou `.xlsx`.

```bash
archives-tool index exporter -o index-pf.xlsx --fonds PF
```

`--fonds` et `--collection` (sous-collections comprises) restreignent
l'export ; sans eux, toute la base.

Codes de retour : 0 ; 1 cote, lot ou fichier introuvable ; 2 profil invalide,
périmètre invalide, lot déjà annulé ou config illisible.
