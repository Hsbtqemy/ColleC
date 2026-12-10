---
chantier: REF-2
statut: livré
---

# REF-2 — dépendances : sortir PyMuPDF et pandas, versionner les vendors

**Arrêté sur** — PyMuPDF et pandas retirés (`dd387a0`), vendors et `output.css`
versionnés (`dd229bd`), licence des vocabulaires Nakala notée (`a709e2f`), puis
seconde passe de vérification (nommage `Unnamed`, cellules longues, docs vendors),
10 décembre.

## Reste

### PDF
- [x] `PyMuPDF` n'apparaît plus dans `pyproject.toml` ni `uv.lock`, et
  `grep -rn "fitz\|pymupdf" src` ne renvoie rien
- [x] Le dérivé d'un PDF (1re page à 200 dpi) est rendu par pypdfium2, et les tests de
  `derivatives` passent
- [x] `docs/developpeurs/ocr-module-future.md` ne s'appuie plus sur PyMuPDF
  (pdfplumber pour les mots et boîtes)

### Tableurs
- [x] `pandas` et `numpy` ne sont plus dans les dépendances ;
  `importers/lecteur_tableur.py` lit CSV et xlsx avec `csv` et openpyxl
- [x] Les tests d'import passent sans changement de résultat sur les tableurs
  d'exemple (valeurs en texte, sentinelles nulles, NFC)

### Vendors
- [x] `static/js/vendor/` et `static/css/output.css` sont versionnés ; une copie
  fraîche du dépôt sert l'interface sans `npm install`
- [x] Changer de branche ne laisse plus une version de htmx sous des gabarits écrits
  pour une autre

### Licences
- [x] L'inventaire des licences des dépendances ne contient plus aucune licence qui
  s'imposerait au projet (GPL, AGPL)
- [x] La licence de `plugins-madbot`, d'où viennent les vocabulaires de
  `reference/vocabulaires_nakala/`, est vérifiée et notée dans `PROVENANCE.md`

## Contexte

Choix des remplaçants déjà faits et éprouvés par BéDéditeur
(`BD_ditor/docs/import-pdf-et-ocr.md`). Mesures du 2026-12-10 : PyMuPDF 51 Mo,
pandas + numpy ~70 Mo pour un seul fichier ; vendors 7,2 → 3,6 Mo une fois
OpenSeadragon réduit à ce que les gabarits chargent.

Lecteur de tableur : un instantané de 21 cas (fixtures, CSV et xlsx limites) a été
comparé avant et après. Sorties identiques, sauf trois écarts voulus : séparateur
final en ligne de données (pandas décalait toutes les colonnes), champs en trop non
vides (erreur explicite), messages d'erreur en français. Les conventions de pandas
encore reproduites sont nommées dans le module, à revoir en connaissance de cause :
la liste NA héritée (`NA`, `NULL`, `#N/A`… lus comme nuls même hors
`valeurs_nulles`), `Unnamed: N`, suffixes `.N`.

Seconde passe, sur des fichiers réels du poste (contenu non affiché) : 10 tableurs
(dont le tableur PF d'import, 7 467 lignes) lus à l'identique par l'ancien et le
nouveau lecteur, après correction d'un écart qu'elle a révélé (colonne vide et
colonne nommée en toutes lettres `Unnamed: 15` : pandas laisse le nom à la colonne
nommée). Nommage des en-têtes confronté à pandas sur 5 000 en-têtes aléatoires et
lecture sur 1 500 CSV aléatoires : aucun écart. 7 PDF réels : mêmes dimensions
qu'avec PyMuPDF, écart moyen 0,4 à 3,6 / 255 (anticrénelage). Le module `csv`
refusait les cellules de plus de 131 072 caractères (texte intégral) : limite
relevée. `npm run vendor` et `npm run build:css` reproduisent les fichiers
versionnés à l'octet. PDFium n'est pas *thread-safe* : sans conséquence tant que
les dérivés ne se génèrent que depuis la CLI ; à garder en tête si une tâche de fond
web en génère un jour.

`.xls` retiré de l'assistant : xlrd n'a jamais été installé, le format ne se lisait
déjà pas.

Vu en passant, non traité : le rapport d'import numérote les lignes par
`index + ligne_entete + 1`, sans compter `lignes_ignorer_apres_entete` ni les
lignes vides sautées d'un CSV ; le numéro cité peut donc être décalé.

Inventaire des licences : 70 distributions installées (extras compris), aucune GPL,
AGPL ou licence inconnue. Côté npm, les vendors sont 0BSD, BSD-3, MIT et Apache-2.0
(`vendor/VERSIONS.md`).
