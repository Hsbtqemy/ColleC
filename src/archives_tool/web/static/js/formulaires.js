// Comportements de formulaires déclarés par des attributs `data-…`
// (refondation § 5, règle 5 : aucun `<script>` ni `on…=` dans les gabarits).
//
// Délégué sur `document` : survit aux échanges HTMX, inerte sans attribut.
//
//   <form data-confirmer="Supprimer ?">      demande confirmation à l'envoi
//   <form data-envoi-unique="Import en cours…">
//                                            désactive le bouton après l'envoi
//                                            (contre le double-clic) ; le texte,
//                                            facultatif, remplace son libellé ;
//                                            révèle [data-envoi-indicateur]
//   <select data-soumettre-au-changement>    envoie son formulaire au changement
//   <input data-slug-depuis="id-du-libelle"  se remplit du libellé « slugifié »
//          data-slug-sans-chiffre-initial>   tant qu'on ne l'a pas touché
//   <input type="checkbox" data-memoriser="clé">
//                                            état gardé dans localStorage
//   <details data-memoriser="clé">           ouvert : retenu, rouvert au
//                                            chargement (jamais refermé)
//   <body data-lecture-seule>                bloque l'envoi des formulaires POST
(function () {
  "use strict";

  // --- Envoi des formulaires -------------------------------------------
  // Un seul écouteur, dans l'ordre : lecture seule, confirmation, puis
  // envoi unique (on ne désactive pas un bouton dont l'envoi est annulé).
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!(form instanceof HTMLFormElement) || e.defaultPrevented) return;

    if (document.body.hasAttribute("data-lecture-seule") &&
        (form.getAttribute("method") || "").toLowerCase() === "post") {
      e.preventDefault();
      return;
    }

    var message = form.getAttribute("data-confirmer");
    if (message && !window.confirm(message)) {
      e.preventDefault();
      return;
    }

    if (form.hasAttribute("data-envoi-unique")) {
      var texte = form.getAttribute("data-envoi-unique");
      var bouton = e.submitter || form.querySelector("button[type=submit], button:not([type])");
      // Après la construction des données envoyées : un bouton désactivé
      // pendant l'événement n'y figurerait plus (son name/value).
      window.setTimeout(function () {
        if (bouton) {
          bouton.disabled = true;
          if (texte) bouton.textContent = texte;
        }
        form.querySelectorAll("[data-envoi-indicateur]").forEach(function (el) {
          el.hidden = false;
        });
      }, 0);
    }
  });

  // --- Envoi au changement ---------------------------------------------
  document.addEventListener("change", function (e) {
    var el = e.target;
    if (el && el.hasAttribute && el.hasAttribute("data-soumettre-au-changement") && el.form) {
      el.form.requestSubmit();
    }
  });

  // --- Clé dérivée d'un libellé ----------------------------------------
  function slugifier(texte, sansChiffreInitial) {
    var slug = (texte || "")
      .toLowerCase()
      // Ligatures que NFD ne décompose pas : « œuvre » → « oeuvre ».
      .replace(/\u0153/g, "oe")
      .replace(/\u00e6/g, "ae")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")  // diacritiques combinants
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    // Une clé doit commencer par une lettre : « 1er auteur » → « er_auteur »
    // (l'utilisateur voit et corrige).
    if (sansChiffreInitial) slug = slug.replace(/^[0-9]+_?/, "");
    return slug;
  }

  document.addEventListener("input", function (e) {
    var el = e.target;
    if (!el || !el.id) return;
    if (el.hasAttribute("data-slug-depuis")) {
      el.dataset.slugTouche = "1";
      return;
    }
    document.querySelectorAll('[data-slug-depuis="' + CSS.escape(el.id) + '"]').forEach(function (cle) {
      // Une clé déjà remplie au chargement (reprise après erreur) compte
      // comme touchée.
      if (cle.dataset.slugTouche === "1") return;
      if (cle.dataset.slugTouche !== "0" && (cle.value || "").trim() !== "") {
        cle.dataset.slugTouche = "1";
        return;
      }
      cle.dataset.slugTouche = "0";
      cle.value = slugifier(el.value, cle.hasAttribute("data-slug-sans-chiffre-initial"));
    });
  });

  // --- Case et volet mémorisés ------------------------------------------
  function restaurerCases(racine) {
    racine.querySelectorAll("input[type=checkbox][data-memoriser]").forEach(function (c) {
      try {
        if (localStorage.getItem(c.getAttribute("data-memoriser")) === "1") c.checked = true;
      } catch (err) { /* stockage indisponible : état par défaut */ }
    });
    racine.querySelectorAll("details[data-memoriser]").forEach(function (d) {
      try {
        if (localStorage.getItem(d.getAttribute("data-memoriser")) === "1") d.open = true;
      } catch (err) { /* stockage indisponible : état par défaut */ }
    });
  }

  // Seul le geste de l'utilisateur compte (un volet ouvert d'office, sur une
  // page sans texte par exemple, ne se retient pas) : le clic sur le titre,
  // lu une fois le volet basculé.
  document.addEventListener("click", function (e) {
    var titre = e.target.closest && e.target.closest("details[data-memoriser] > summary");
    if (!titre) return;
    var d = titre.parentElement;
    setTimeout(function () {
      try {
        if (d.open) localStorage.setItem(d.getAttribute("data-memoriser"), "1");
        else localStorage.removeItem(d.getAttribute("data-memoriser"));
      } catch (err) { /* stockage indisponible */ }
    }, 0);
  });

  document.addEventListener("change", function (e) {
    var c = e.target;
    if (!c || !c.hasAttribute || !c.hasAttribute("data-memoriser")) return;
    try {
      if (c.checked) localStorage.setItem(c.getAttribute("data-memoriser"), "1");
      else localStorage.removeItem(c.getAttribute("data-memoriser"));
    } catch (err) { /* stockage indisponible */ }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { restaurerCases(document); });
  } else {
    restaurerCases(document);
  }
  if (window.ColleCHtmx) {
    window.ColleCHtmx.apresEchange(function (c) {
      if (c.cible) restaurerCases(c.cible);
    });
  }
})();
