// Titre Nakala proposé d'une collection (ORG-1), recalculé à la saisie.
//
// Le champ `[data-titre-nakala]` affiche en indication (placeholder) le titre
// calculé depuis l'arbre : préfixe du parent choisi (`data-prefixe` de
// l'option de `[data-titre-nakala-parent]`) + titre de la collection
// (`#champ-titre`). Le serveur rend déjà la bonne valeur ; ce script la suit
// quand on change de parent ou de titre. Sans lui, rien ne casse.
(function () {
  "use strict";

  function mettreAJour() {
    var champ = document.querySelector("[data-titre-nakala]");
    var parent = document.querySelector("[data-titre-nakala-parent]");
    if (!champ || !parent) {
      return;
    }
    var option = parent.options[parent.selectedIndex];
    var prefixe = option ? option.getAttribute("data-prefixe") || "" : "";
    var titre = document.getElementById("champ-titre");
    champ.placeholder = prefixe + (titre ? titre.value.trim() : "");
  }

  document.addEventListener("input", function (e) {
    if (e.target && e.target.id === "champ-titre") {
      mettreAJour();
    }
  });
  document.addEventListener("change", function (e) {
    if (e.target && e.target.hasAttribute("data-titre-nakala-parent")) {
      mettreAJour();
    }
  });
})();
