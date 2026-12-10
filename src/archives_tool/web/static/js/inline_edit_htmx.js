// Îlot clavier/focus de l'édition inline du cartouche item.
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
//   - à l'ouverture, sélectionner le texte existant.
(function () {
  "use strict";

  function editeurDe(el) {
    return el && el.closest ? el.closest("[data-inline-editeur]") : null;
  }

  function enregistrer(form) {
    htmx.trigger(form, "enregistrer");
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
    var form = editeurDe(e.target);
    if (!form) return;
    if (e.key === "Escape") {
      e.preventDefault();
      var annuler = form.querySelector("[data-inline-annuler]");
      if (annuler) annuler.click();
    } else if (e.key === "Enter" && e.ctrlKey && e.target.tagName === "TEXTAREA") {
      e.preventDefault();
      enregistrer(form);
    }
  });

  document.addEventListener("htmx:after:swap", function () {
    var champ = document.querySelector("[data-inline-editeur] input[type=text][autofocus]");
    if (champ && document.activeElement === champ) champ.select();
  });
})();
