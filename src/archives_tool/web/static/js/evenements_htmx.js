// Adaptateur des événements HTMX (refondation § 5, règle 7).
//
// SEUL fichier de static/js/ qui connaît les noms d'événements de htmx et
// la forme de `event.detail`. Les îlots s'abonnent par les fonctions de
// `window.ColleCHtmx` et reçoivent un contexte déjà démêlé :
//
//   { cible, declencheur, evenement }
//
//   - cible       : l'élément dont le contenu est remplacé (hx-target) ;
//   - declencheur : l'élément qui a émis la requête (bouton, lien, form) ;
//   - evenement   : l'événement brut, pour un besoin non prévu ici.
//
// Pourquoi : sous htmx 4, `htmx:after:swap` part du DÉCLENCHEUR et plus de
// la cible (lue dans `detail.ctx.target`) ; le panneau Colonnes a cessé de
// fonctionner sans aucune erreur. Changer de version de htmx ne doit
// toucher que ce fichier (garde-fou : tests/test_evenements_htmx.py).
//
// Chargé par base.html juste après htmx, avant tout îlot.
(function () {
  "use strict";

  function contexte(e) {
    var ctx = (e.detail && e.detail.ctx) || {};
    return {
      cible: ctx.target || null,
      declencheur: ctx.sourceElement || e.target,
      evenement: e,
    };
  }

  function ecouter(nom, rappel) {
    document.addEventListener(nom, function (e) {
      rappel(contexte(e));
    });
  }

  window.ColleCHtmx = {
    // Après l'insertion d'une réponse dans la page.
    apresEchange: function (rappel) {
      ecouter("htmx:after:swap", rappel);
    },
    // Avant l'envoi d'une requête.
    avantRequete: function (rappel) {
      ecouter("htmx:before:request", rappel);
    },
    // Fin d'une requête, qu'elle ait réussi, échoué (4xx/5xx) ou que le
    // réseau ait coupé : le bon moment pour retirer un indicateur.
    finRequete: function (rappel) {
      ecouter("htmx:finally:request", rappel);
    },
    // Émet un événement que des `hx-trigger` écoutent (ex. « enregistrer »).
    declencher: function (element, nom) {
      htmx.trigger(element, nom);
    },
  };
})();
