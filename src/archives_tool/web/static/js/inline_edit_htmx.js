// Îlot clavier/focus de l'édition en ligne (cartouche item, bandeaux et
// synthèses de collection et de fonds).
//
// Tout le reste est porté par HTMX et le serveur : ouverture de l'éditeur
// (GET rendu serveur, version fraîche), enregistrement (POST), retours
// (valeur rendue par la macro du cartouche + échanges hors cible du badge
// d'état et de l'année), erreurs (422 / 409 insérés par htmx 4).
//
// Ce fichier ne garde que ce qu'un attribut ne sait pas dire sans évaluer
// du code (incompatible avec une CSP stricte) :
//   - perte de focus HORS de l'éditeur → enregistrer (un clic sur
//     « Annuler » ne doit pas enregistrer : on regarde relatedTarget) ;
//   - choix dans un <select> → enregistrer (pas de blur : la liste
//     déroulante native vole le focus sous Windows) ;
//   - Ctrl+Entrée dans un textarea → enregistrer ; Échap → annuler ;
//   - à l'ouverture, sélectionner le texte existant ;
//   - Entrée sur une zone éditable (atteinte par Tab) → l'ouvrir
//     (événement `ouvrir` de son `hx-trigger`) ;
//   - éditeur refermé au clavier → rendre le focus à la zone, pour que
//     la navigation au clavier reprenne là où elle était.
(function () {
  "use strict";

  function editeurDe(el) {
    return el && el.closest ? el.closest("[data-inline-editeur]") : null;
  }

  function enregistrer(form) {
    ColleCHtmx.declencher(form, "enregistrer");
  }

  // Ligne (`[data-value]`) dont l'éditeur vient d'être refermé au
  // clavier : le focus y reviendra après l'échange.
  var retourFocus = null;

  function noterRetour(form) {
    retourFocus = form.closest("[data-value]");
  }

  document.addEventListener("focusout", function (e) {
    var form = editeurDe(e.target);
    if (!form || e.target.tagName === "SELECT") return;
    if (e.relatedTarget && form.contains(e.relatedTarget)) return;
    enregistrer(form);
  });

  document.addEventListener("change", function (e) {
    var form = editeurDe(e.target);
    if (form && e.target.tagName === "SELECT") enregistrer(form);
  });

  document.addEventListener("keydown", function (e) {
    var cible = e.target;
    if (e.key === "Enter" && cible.classList && cible.classList.contains("zone-editable")) {
      e.preventDefault();
      ColleCHtmx.declencher(cible, "ouvrir");
      return;
    }
    var form = editeurDe(cible);
    if (!form) return;
    if (e.key === "Escape") {
      e.preventDefault();
      noterRetour(form);
      var annuler = form.querySelector("[data-inline-annuler]");
      if (annuler) annuler.click();
    } else if (e.key === "Enter" && e.ctrlKey && cible.tagName === "TEXTAREA") {
      e.preventDefault();
      noterRetour(form);
      enregistrer(form);
    } else if (e.key === "Enter" && cible.tagName === "INPUT") {
      // Le submit natif suit : on note seulement où revenir.
      noterRetour(form);
    }
  });

  ColleCHtmx.apresEchange(function (info) {
    var champ = document.querySelector("[data-inline-editeur] input[type=text][autofocus]");
    if (champ && document.activeElement === champ) {
      champ.select();
      return;
    }
    if (retourFocus && info.cible === retourFocus) {
      var zone = retourFocus.querySelector(".zone-editable");
      retourFocus = null;
      if (zone) zone.focus();
    }
  });
})();
