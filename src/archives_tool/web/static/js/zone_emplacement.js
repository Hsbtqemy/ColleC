// Page « Tracer la zone » d'un emplacement de l'index (TRA-1, lot 3).
//
// Annotorious 2.7 sans éditeur sur le viewer marqué `data-zone-emplacement` :
// on trace un rectangle ou un polygone, la forme devient la zone (une seule :
// une nouvelle forme remplace la précédente), et ses coordonnées, ramenées
// aux pixels de référence du fichier (`zones_echelle.js`), remplissent le
// formulaire `#form-zone`. Rien n'est écrit avant « Enregistrer la zone »
// (POST classique, le serveur valide la forme).
//
// La zone déjà tracée arrive en W3C dans `data-zone` (#zone-trace).

(function () {
  if (typeof OpenSeadragon === "undefined") return;
  if (typeof OpenSeadragon.Annotorious !== "function") {
    console.warn("[zone] OpenSeadragon.Annotorious manquant.");
    return;
  }

  function lireZone() {
    const conteneur = document.getElementById("zone-trace");
    if (!conteneur || !conteneur.dataset.zone) return null;
    try {
      return JSON.parse(conteneur.dataset.zone);
    } catch (e) {
      return null;
    }
  }

  function retenir(cible, f) {
    const enReference = window.ColleCZones.versReference({ target: cible }, f).target;
    const sel = window.ColleCZones.selecteurDe(enReference);
    if (!sel) return;
    const champ = document.querySelector("[data-zone-selecteur]");
    const type = document.querySelector("[data-zone-type]");
    const bouton = document.querySelector("[data-zone-enregistrer]");
    const etat = document.querySelector("[data-zone-etat]");
    if (champ) champ.value = sel.valeur;
    if (type) type.value = sel.type;
    if (bouton) bouton.disabled = false;
    if (etat) etat.textContent = "Zone tracée : l'enregistrer pour la garder.";
  }

  function brancherOutils(anno) {
    document.querySelectorAll("[data-zone-outil]").forEach(function (bouton) {
      bouton.addEventListener("click", function () {
        anno.setDrawingTool(bouton.dataset.zoneOutil);
        anno.setDrawingEnabled(true);
        document.querySelectorAll("[data-zone-outil]").forEach(function (b) {
          b.dataset.actif = b === bouton ? "1" : "0";
        });
      });
    });
  }

  document.addEventListener("visionneuse:pret", function (e) {
    const viz = e.target;
    if (viz.dataset.zoneEmplacement !== "1" || viz.dataset.zonePrete === "1") return;
    viz.dataset.zonePrete = "1";
    const { osd, largeur_px } = e.detail || {};
    if (!osd) return;
    const lectureSeule = viz.dataset.annotationsLectureSeule === "1";
    const f = window.ColleCZones.facteur(osd, largeur_px);
    const anno = OpenSeadragon.Annotorious(osd, {
      disableEditor: true,
      readOnly: lectureSeule,
      drawOnSingleClick: false,
    });
    const zone = lireZone();
    if (zone) anno.setAnnotations([window.ColleCZones.versAffichage(zone, f)]);
    if (lectureSeule) return;

    // Sans `setDrawingEnabled`, un glissé déplace l'image (le tracé
    // demanderait la touche Maj).
    anno.setDrawingTool("rect");
    anno.setDrawingEnabled(true);
    brancherOutils(anno);

    // Une forme tracée devient la zone (sauvée dans Annotorious pour rester
    // affichée) et remplace la précédente. Rien n'est écrit côté serveur
    // avant « Enregistrer la zone ».
    anno.on("createSelection", function (selection) {
      retenir(selection.target, f);
      Promise.resolve(anno.saveSelected()).catch(function () {});
    });
    anno.on("createAnnotation", function (annotation) {
      (anno.getAnnotations() || []).forEach(function (autre) {
        if (autre.id !== annotation.id) anno.removeAnnotation(autre);
      });
      retenir(annotation.target, f);
      anno.setDrawingEnabled(true); // une nouvelle forme reste possible
    });
    anno.on("changeSelectionTarget", function (cible) {
      retenir(cible, f);
    });
    anno.on("updateAnnotation", function (annotation) {
      retenir(annotation.target, f);
    });
  });
})();
