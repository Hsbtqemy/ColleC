// Mise à l'échelle des zones (TRA-1, lot 3, cadrage § 3).
//
// Une zone se stocke en pixels de référence du fichier (`largeur_px`,
// `hauteur_px`) ; Annotorious travaille dans l'image que montre
// OpenSeadragon : un aperçu réduit pour un fichier local, l'image IIIF en
// pleine taille pour un fichier Nakala. Ce module ramène l'une à l'autre :
//
//   const f = ColleCZones.facteur(osd, largeurReference);
//   ColleCZones.versAffichage(annotationW3C, f)   // serveur → Annotorious
//   ColleCZones.versReference(annotationW3C, f)   // Annotorious → serveur
//
// Sans pixels de référence connus, ou à la même taille, le facteur vaut 1 et
// rien ne change. Seuls les rectangles (`xywh=`) et les polygones SVG
// (`points="…"`) sont convertis : ce sont les deux outils de dessin.

(function () {
  /** Largeur de référence / largeur affichée, ou 1. */
  function facteur(osd, largeurReference) {
    if (!largeurReference || !osd || !osd.world) return 1;
    const item = osd.world.getItemAt(0);
    if (!item) return 1;
    const affichee = item.getContentSize().x;
    if (!affichee) return 1;
    const f = largeurReference / affichee;
    return Math.abs(f - 1) < 0.001 ? 1 : f;
  }

  function arrondi(v) {
    return Math.round(v * 100) / 100;
  }

  function convertirValeur(selecteur, f) {
    if (!selecteur || !selecteur.value || f === 1) return selecteur;
    const copie = Object.assign({}, selecteur);
    if (selecteur.type === "FragmentSelector") {
      const m = selecteur.value.match(/^xywh=(pixel:)?([\d.]+),([\d.]+),([\d.]+),([\d.]+)$/);
      if (!m) return selecteur;
      const v = [m[2], m[3], m[4], m[5]].map(function (n) {
        return arrondi(parseFloat(n) * f);
      });
      copie.value = "xywh=pixel:" + v.join(",");
    } else if (selecteur.type === "SvgSelector") {
      copie.value = selecteur.value.replace(/points="([^"]*)"/, function (_, points) {
        const convertis = points.trim().split(/\s+/).map(function (couple) {
          return couple.split(",").map(function (n) {
            return arrondi(parseFloat(n) * f);
          }).join(",");
        });
        return 'points="' + convertis.join(" ") + '"';
      });
    }
    return copie;
  }

  /** Copie de l'annotation (ou de la cible seule) avec son sélecteur
   *  multiplié par `f`. */
  function convertir(annotation, f) {
    if (!annotation || f === 1) return annotation;
    const copie = Object.assign({}, annotation);
    const cible = annotation.target;
    if (cible && cible.selector) {
      copie.target = Object.assign({}, cible);
      copie.target.selector = Array.isArray(cible.selector)
        ? cible.selector.map(function (s) { return convertirValeur(s, f); })
        : convertirValeur(cible.selector, f);
    } else if (annotation.selector) {
      // Une cible seule (changeSelectionTarget).
      copie.selector = convertirValeur(annotation.selector, f);
    }
    return copie;
  }

  window.ColleCZones = {
    facteur: facteur,
    versAffichage: function (annotation, f) { return convertir(annotation, 1 / f); },
    versReference: function (annotation, f) { return convertir(annotation, f); },
    /** Le premier sélecteur d'une cible W3C, et son type court (ColleC). */
    selecteurDe: function (cible) {
      const sel = Array.isArray(cible.selector) ? cible.selector[0] : cible.selector;
      if (!sel) return null;
      return {
        valeur: sel.value,
        type: sel.type === "SvgSelector" ? "svg" : "fragment",
      };
    },
  };
})();
