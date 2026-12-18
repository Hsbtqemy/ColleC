// Menu « burger » de l'en-tête, en écran étroit (sous 1 280 px).
// Le bouton « Menu » déplie le bloc de droite ; clic ailleurs ou Échap
// referment. Même patron que menu_importer.js. Au-dessus de la bascule,
// le bouton est masqué par la CSS et la classe .entete-ouvert est sans effet.

(function () {
  const entete = document.querySelector("[data-entete]");
  if (!entete) return;

  const bouton = entete.querySelector("[data-entete-bouton]");
  const panneau = entete.querySelector("[data-entete-panneau]");
  if (!bouton || !panneau) return;

  function estOuvert() {
    return entete.classList.contains("entete-ouvert");
  }
  function ouvrir() {
    entete.classList.add("entete-ouvert");
    bouton.setAttribute("aria-expanded", "true");
  }
  function fermer() {
    entete.classList.remove("entete-ouvert");
    bouton.setAttribute("aria-expanded", "false");
  }

  bouton.addEventListener("click", function () {
    if (estOuvert()) fermer();
    else ouvrir();
  });

  document.addEventListener("click", function (e) {
    if (estOuvert() && !entete.contains(e.target)) fermer();
  });

  // Phase de capture : on passe avant menu_importer.js. Si le sous-menu
  // « Importer » est ouvert, Échap ne ferme que lui.
  document.addEventListener(
    "keydown",
    function (e) {
      if (e.key !== "Escape" || !estOuvert()) return;
      if (panneau.querySelector("[data-menu-panel]:not([hidden])")) return;
      const focusDedans = panneau.contains(document.activeElement);
      fermer();
      if (focusDedans) bouton.focus();
    },
    true
  );
})();
