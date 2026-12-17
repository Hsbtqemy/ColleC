# Texte des pages

`archives-tool texte extraire` remplit le texte des pages
(`page_fichier`, TRA-1) depuis deux sources, dans cet ordre :

1. **La couche texte d'un PDF** déjà océrisé, lue par pypdfium2. Si l'item
   porte aussi les images des mêmes pages, PDF et images **s'apparient** et
   le texte va sur l'image, avec sa provenance. Quand les noms des images
   finissent par un numéro (`…_06.jpg`), c'est ce numéro qui désigne la
   page, quel que soit le rang de l'image dans l'item ; s'il manque des
   images, les pages sans image gardent leur texte sur le PDF. Sans numéro,
   l'image *n* reçoit la page *n*, à nombre égal seulement. Un cas que les
   numéros ne tranchent pas (doublon, plus d'images que de pages, numéro
   au-delà du PDF) n'est pas apparié : le texte va sur les pages du PDF, et
   c'est signalé. Ce qui est à vérifier s'affiche sous l'appariement.
2. **La description Nakala d'une image**, qui sert souvent de transcription
   chez les déposants (jamais celle d'un PDF).

Le texte se normalise (NFC, césures recollées). Un PDF absent du disque se
télécharge de Nakala dans le **cache de l'instance** ([`cache`](cache.md)),
où il reste pour la visionneuse et les passes suivantes (sans clé pour une
donnée publique ; la clé de la config n'est envoyée qu'à son hôte). Rien
n'est envoyé vers Nakala.

**Règle de remplissage** : une passe n'écrit que sur une page vide et non
verrouillée. `--remplacer-machine` remplace aussi un texte machine non
retouché. Une page **retouchée à la main** ou **verrouillée** n'est jamais
réécrite. Relancer ne change rien (pages « inchangées »).

## Périmètre

Un de `--fonds` (seul : tout le fonds), `--collection` (sous-collections
comprises) ou `--item` ; `--fonds` avec `--collection` ou `--item`
désambiguïse la cote (obligatoire avec `--item`).

```bash
# Simulation (défaut) : appariements, refus, pages à écrire.
archives-tool texte extraire --fonds PF

# Écrire.
archives-tool texte extraire --fonds PF --no-dry-run

# Un item, en remplaçant le texte machine non retouché.
archives-tool texte extraire --fonds PF --item PF-002 --remplacer-machine --no-dry-run
```

| Option | Effet |
|---|---|
| `--dry-run/--no-dry-run` | Simulation par défaut |
| `--remplacer-machine` | Remplace aussi le texte machine non retouché |
| `--db-path`, `--config` | Base et config locale (racines, section `nakala`) |

Codes de retour : 0 ; 1 cote introuvable ; 2 périmètre invalide ou config
illisible.

## Dans l'interface

Sur la notice d'un item, **« Texte des pages »** ouvre le même calcul en
aperçu (appariement, page par page : écrite, inchangée, sans texte,
gardée), puis **« Écrire »**. Le texte d'une page se saisit et se verrouille
dans la visionneuse de catalogage ; la liseuse l'affiche, la
[recherche](../recherche.md#dans-le-texte-des-pages) le trouve.
