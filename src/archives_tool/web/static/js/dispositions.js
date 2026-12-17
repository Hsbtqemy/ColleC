// Dispositions d'un écran de lecture (TRA-1, lot 4).
//
// Trois dispositions de la même page : « Image » (l'image d'abord, le texte
// en panneau flottant), « Image et texte » (côte à côte), « Texte » (le
// texte en grand, l'image en bande étroite). Un seul rendu ; la mise en page
// suit l'attribut `data-disposition` de la zone de l'écran (collec.css).
//
// Le choix vaut par écran (`data-ecran` : liseuse, catalogage) et se retient
// dans un cookie `collec_disposition_<écran>`, que le serveur relit pour
// rendre d'emblée la bonne disposition (pages comme échanges HTMX). Sans
// JavaScript, le sélecteur reste caché et l'écran garde son défaut.

(function () {
  "use strict";

  const VALEURS = ["image", "cote", "texte"];
  const UN_AN = 365 * 24 * 3600;

  function zone(ecran) {
    return document.querySelector('[data-disposition][data-ecran="' + ecran + '"]');
  }

  /** Hors de « Image », le panneau du texte est une colonne : toujours ouvert. */
  function ouvrirTexte(z) {
    if (z.dataset.disposition === "image") return;
    z.querySelectorAll("details.transcription-flottante").forEach(function (d) {
      d.open = true;
    });
  }

  function appliquer(ecran, valeur) {
    const z = zone(ecran);
    if (!z || VALEURS.indexOf(valeur) < 0) return;
    z.dataset.disposition = valeur;
    ouvrirTexte(z);
    document
      .querySelectorAll('[data-disposition-choix][data-ecran="' + ecran + '"]')
      .forEach(function (b) {
        b.setAttribute("aria-pressed", String(b.dataset.dispositionChoix === valeur));
      });
    document.cookie =
      "collec_disposition_" + ecran + "=" + valeur +
      "; path=/; max-age=" + UN_AN + "; SameSite=Lax";
    // OpenSeadragon et PDF.js se recalent sur la nouvelle taille.
    window.dispatchEvent(new Event("resize"));
  }

  function montrer() {
    document.querySelectorAll("[data-dispositions]").forEach(function (c) {
      c.hidden = false;
    });
    document.querySelectorAll("[data-disposition][data-ecran]").forEach(ouvrirTexte);
  }

  document.addEventListener("click", function (e) {
    const bouton = e.target.closest("[data-disposition-choix]");
    if (bouton) {
      appliquer(bouton.dataset.ecran, bouton.dataset.dispositionChoix);
      return;
    }
    // En colonne, le titre du panneau ne le replie pas.
    const titre = e.target.closest("details.transcription-flottante > summary");
    const z = titre && titre.closest("[data-disposition]");
    if (z && z.dataset.disposition !== "image") e.preventDefault();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", montrer);
  } else {
    montrer();
  }
  // Le bandeau de la liseuse et la zone de la visionneuse sont remplacés à
  // chaque changement de page.
  if (window.ColleCHtmx) window.ColleCHtmx.apresEchange(montrer);
})();
