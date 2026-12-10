---
chantier: REF-2
statut: à venir
---

# REF-2 — dépendances : sortir PyMuPDF et pandas, versionner les vendors

**Point de départ** — refondation § 4 « Remplacer ». Préalable à toute ouverture sous
MIT : tant que PyMuPDF (AGPL) est là, distribuer ou héberger ColleC reste soumis à
l'AGPL.

## Reste

### PDF
- [ ] `PyMuPDF` n'apparaît plus dans `pyproject.toml` ni `uv.lock`, et
  `grep -rn "fitz\|pymupdf" src` ne renvoie rien
- [ ] Le dérivé d'un PDF (1re page à 200 dpi) est rendu par pypdfium2, et les tests de
  `derivatives` passent
- [ ] `docs/developpeurs/ocr-module-future.md` ne s'appuie plus sur PyMuPDF
  (pdfplumber pour les mots et boîtes)

### Tableurs
- [ ] `pandas` et `numpy` ne sont plus dans les dépendances ;
  `importers/lecteur_tableur.py` lit CSV et xlsx avec `csv` et openpyxl
- [ ] Les tests d'import passent sans changement de résultat sur les tableurs
  d'exemple (valeurs en texte, sentinelles nulles, NFC)

### Vendors
- [ ] `static/js/vendor/` et `static/css/output.css` sont versionnés ; une copie
  fraîche du dépôt sert l'interface sans `npm install`
- [ ] Changer de branche ne laisse plus une version de htmx sous des gabarits écrits
  pour une autre

### Licences
- [ ] L'inventaire des licences des dépendances ne contient plus aucune licence qui
  s'imposerait au projet (GPL, AGPL)
- [ ] La licence de `plugins-madbot`, d'où viennent les vocabulaires de
  `reference/vocabulaires_nakala/`, est vérifiée et notée dans `PROVENANCE.md`

## Contexte

Choix des remplaçants déjà faits et éprouvés par BéDéditeur
(`BD_ditor/docs/import-pdf-et-ocr.md`). Mesures du 2026-12-10 : PyMuPDF 51 Mo,
pandas + numpy ~70 Mo pour un seul fichier.
