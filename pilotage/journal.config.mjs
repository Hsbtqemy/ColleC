// L'inventaire de CE dépôt, pour pilote : où sont les fichiers, comment s'appellent
// les branches. Rien d'autre. Modèle : le même fichier dans BéDéditeur.

export default {
  // Refs d'intégration, `origin/main` D'ABORD : `main` est un ancêtre de `dev`, et le
  // premier match l'emporte. Une fiche dit `origin/main` quand elle est fusionnée,
  // `origin/dev` quand elle n'est que poussée, la branche courante sinon. On travaille
  // sur `dev` et on fusionne dans `main` par PR (#2, #3, #4).
  refs: ["origin/main", "origin/dev"],

  // Une aire = un préfixe de chemin ; le PREMIER qui matche l'emporte, d'où les
  // fichiers nommés avant les dossiers qui les contiennent.
  aires: [
    ["cli",         "src/archives_tool/cli/"],
    ["front",       "src/archives_tool/web/static/"],
    ["gabarits",    "src/archives_tool/web/templates/"],
    ["routes",      "src/archives_tool/api/routes/"],
    ["services",    "src/archives_tool/api/services/"],
    ["api",         "src/archives_tool/api/"],
    ["données",     "src/archives_tool/models/"],
    ["données",     "src/archives_tool/db.py"],
    ["données",     "alembic/"],
    ["connecteurs", "src/archives_tool/external/"],
    ["connecteurs", "src/archives_tool/importers/"],
    ["connecteurs", "src/archives_tool/exporters/"],
    ["noyau",       "src/archives_tool/"],
    ["tests",       "tests/"],
    ["outils",      "scripts/"],
    ["docs",        "docs/"],
    ["dossier",     "pilotage/"]
  ],

  // `cli.py` (4 300 lignes) est découpé en paquet depuis REF-4. Le plus gros fichier
  // est désormais `api/services/dashboard.py` (3 500 lignes au 2026-12-14), dont le
  // découpage est la suite de REF-4 ; la veille dit s'il grossit d'ici là.
  veille: { fichier: "src/archives_tool/api/services/dashboard.py", seuil: 3700, jours: 90, chantier: "REF-4" },

  // `dossier` distingue un commit de cadrage d'un commit de code (une note dans docs/
  // ne dément pas un `à venir`). `sources` vide, comme dans BéDéditeur : les notes de
  // docs/developpeurs/ se citent entre elles, et « la première qui cite un code
  // l'emporte » enverrait vers le mauvais document.
  documentation: {
    dossier: "docs",
    sources: []
  }
};
