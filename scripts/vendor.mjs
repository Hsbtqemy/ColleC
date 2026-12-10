// Copie les bundles vendor depuis node_modules vers
// src/archives_tool/web/static/js/vendor/, avec la licence de chacun,
// et écrit vendor/VERSIONS.md (paquet, version, licence).
//
// Le dossier `vendor/` est VERSIONNÉ (REF-2) : une copie fraîche du
// dépôt sert l'interface sans `npm install`, et chaque branche porte
// les vendors écrits pour ses gabarits. Ce script ne sert qu'à mettre
// à jour un vendor : `npm install <paquet>@<version>`, `npm run vendor`,
// puis committer `vendor/` avec le changement.
//
// Seuls les fichiers que les gabarits chargent sont copiés (pas de
// source non minifiée ni de .map).
//
// Multi-plateforme (utilise `fs` natif Node.js, pas `cp`/`mkdir`).
//
// Usage : `npm run vendor`

import {
  cpSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";

const RACINE_VENDOR = "src/archives_tool/web/static/js/vendor";

/** Copie des fichiers ou dossiers de `node_modules/<paquet>/` vers `dest`. */
function copier(paquet, dest, elements) {
  const destDir = join(RACINE_VENDOR, dest);
  mkdirSync(destDir, { recursive: true });
  for (const [source, cible] of elements) {
    const chemin = join("node_modules", paquet, source);
    if (!existsSync(chemin)) {
      throw new Error(`Source introuvable : ${chemin}`);
    }
    cpSync(chemin, join(destDir, cible), { recursive: true });
    console.log(`  ${chemin}\n  → ${join(destDir, cible)}\n`);
  }
}

const VENDORS = [
  {
    // HTMX : interactions partielles (toutes les pages, inclus dans base.html).
    paquet: "htmx.org",
    dest: "htmx",
    elements: [
      ["dist/htmx.min.js", "htmx.min.js"],
      ["LICENSE", "LICENSE"],
    ],
  },
  {
    // OpenSeadragon : visionneuse de la page item (avec ses images de boutons).
    paquet: "openseadragon",
    dest: "openseadragon",
    elements: [
      ["build/openseadragon/openseadragon.min.js", "openseadragon.min.js"],
      ["build/openseadragon/images", "images"],
      ["LICENSE.txt", "LICENSE.txt"],
    ],
  },
  {
    // Sortable.js : drag-drop du panneau colonnes (page collection).
    paquet: "sortablejs",
    dest: "sortable",
    elements: [
      ["Sortable.min.js", "Sortable.min.js"],
      ["LICENSE", "LICENSE"],
    ],
  },
  {
    // PDF.js : visionneuse PDF de la liseuse. Build LEGACY : le build
    // courant de pdfjs-dist v5.6 utilise des features ES2024 (notamment
    // Map.prototype.getOrInsertComputed) que les navigateurs récents
    // mais pas bleeding-edge ne supportent pas encore.
    // Le dossier wasm (OpenJPEG pour JPEG 2000, JBIG2, qcms) décode les
    // images embarquées des fac-similés Nakala (JP2 notamment) : sans
    // lui, le PDF se charge mais seules les couches texte s'affichent.
    paquet: "pdfjs-dist",
    dest: "pdfjs",
    elements: [
      ["legacy/build/pdf.min.mjs", "pdf.min.mjs"],
      ["legacy/build/pdf.worker.min.mjs", "pdf.worker.min.mjs"],
      ["wasm", "wasm"],
      ["LICENSE", "LICENSE"],
    ],
  },
  {
    // Annotorious (plugin OpenSeadragon) : annotations W3C sur l'image.
    // Voir `docs/developpeurs/annotations-image-future.md`.
    paquet: "@recogito/annotorious-openseadragon",
    dest: "annotorious",
    elements: [
      ["dist/openseadragon-annotorious.min.js", "openseadragon-annotorious.min.js"],
      ["dist/annotorious.min.css", "annotorious.min.css"],
      ["LICENSE", "LICENSE"],
    ],
  },
];

console.log("Synchronisation des vendors…\n");
// Repartir d'un dossier vide : un fichier qu'une version précédente
// copiait et que celle-ci ne copie plus ne doit pas rester versionné.
rmSync(RACINE_VENDOR, { recursive: true, force: true });

const lignes = [
  "# Vendors JavaScript",
  "",
  "Généré par `npm run vendor` (`scripts/vendor.mjs`) : ne pas éditer.",
  "Chaque dossier contient la licence de sa bibliothèque.",
  "",
  "| Dossier | Paquet npm | Version | Licence |",
  "|---|---|---|---|",
];
for (const { paquet, dest, elements } of VENDORS) {
  copier(paquet, dest, elements);
  const meta = JSON.parse(
    readFileSync(join("node_modules", paquet, "package.json"), "utf8"),
  );
  lignes.push(`| \`${dest}/\` | \`${paquet}\` | ${meta.version} | ${meta.license} |`);
}
writeFileSync(join(RACINE_VENDOR, "VERSIONS.md"), lignes.join("\n") + "\n");

console.log("✓ Vendors synchronisés.");
