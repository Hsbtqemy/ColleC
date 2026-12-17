// Dispositions d'un écran de lecture (TRA-1, lot 4).
//
// Trois dispositions de la même page : « Image » (l'image d'abord, le texte
// en panneau flottant), « Image et texte » (côte à côte), « Texte » (le
// texte en grand, l'image cachée). Un seul rendu ; la mise en page suit
// l'attribut `data-disposition` de la zone de l'écran (collec.css).
//
// En « Texte », le bouton `[data-bascule-image]` montre l'image à droite du
// texte, ou la cache : attribut `data-image-montree` sur la zone, retenu par
// écran dans le cookie `collec_image_<écran>` (`1` : montrée), relu lui
// aussi par le serveur. De même, les panneaux à côté du texte (la notice,
// les fichiers de la liseuse) s'y replient ; le bouton
// `[data-bascule-panneaux]` du sélecteur, montré dans cette seule
// disposition, les rouvre (`data-panneaux-montres`, cookie
// `collec_panneaux_<écran>`).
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

  function retenir(nom, valeur) {
    document.cookie =
      nom + "=" + valeur + "; path=/; max-age=" + UN_AN + "; SameSite=Lax";
  }

  /** Le libellé du bouton suit l'état de l'image. */
  function libellerBascule(z) {
    const montree = z.hasAttribute("data-image-montree");
    z.querySelectorAll("[data-bascule-image]").forEach(function (b) {
      b.hidden = false;
      b.textContent = montree ? "Cacher l'image" : "Montrer l'image";
    });
  }

  /** Le bouton des panneaux n'a de sens qu'en « Texte ». */
  function etatPanneaux(z) {
    const ecran = z.dataset.ecran;
    document
      .querySelectorAll('[data-bascule-panneaux][data-ecran="' + ecran + '"]')
      .forEach(function (b) {
        b.hidden = z.dataset.disposition !== "texte";
        b.setAttribute("aria-pressed", String(z.hasAttribute("data-panneaux-montres")));
      });
  }

  function basculerPanneaux(ecran) {
    const z = zone(ecran);
    if (!z) return;
    const montres = !z.hasAttribute("data-panneaux-montres");
    z.toggleAttribute("data-panneaux-montres", montres);
    etatPanneaux(z);
    retenir("collec_panneaux_" + ecran, montres ? "1" : "0");
    window.dispatchEvent(new Event("resize"));
  }

  function basculerImage(z) {
    const montree = !z.hasAttribute("data-image-montree");
    z.toggleAttribute("data-image-montree", montree);
    libellerBascule(z);
    retenir("collec_image_" + z.dataset.ecran, montree ? "1" : "0");
    window.dispatchEvent(new Event("resize"));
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
    retenir("collec_disposition_" + ecran, valeur);
    etatPanneaux(z);
    // OpenSeadragon et PDF.js se recalent sur la nouvelle taille.
    window.dispatchEvent(new Event("resize"));
  }

  function montrer() {
    document.querySelectorAll("[data-dispositions]").forEach(function (c) {
      c.hidden = false;
    });
    document.querySelectorAll("[data-disposition][data-ecran]").forEach(function (z) {
      ouvrirTexte(z);
      libellerBascule(z);
      etatPanneaux(z);
    });
  }

  document.addEventListener("click", function (e) {
    const bouton = e.target.closest("[data-disposition-choix]");
    if (bouton) {
      appliquer(bouton.dataset.ecran, bouton.dataset.dispositionChoix);
      return;
    }
    const panneaux = e.target.closest("[data-bascule-panneaux]");
    if (panneaux) {
      basculerPanneaux(panneaux.dataset.ecran);
      return;
    }
    const bascule = e.target.closest("[data-bascule-image]");
    const zb = bascule && bascule.closest("[data-disposition][data-ecran]");
    if (zb) {
      basculerImage(zb);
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
