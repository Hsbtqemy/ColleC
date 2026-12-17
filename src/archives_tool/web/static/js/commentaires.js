// Commentaires sur un passage du texte d'une page (TRA-1, lot 4 bis).
//
// Dans la visionneuse de catalogage (`[data-commentaires-page][data-edition]`),
// sélectionner un passage du texte lu (`[data-texte-lu]`) montre la bulle
// « Commenter ce passage » : elle ouvre le formulaire de création, avec la
// position du passage dans le texte de la page (debut, fin). Le contenu
// textuel du bloc est exactement le texte de la page (rendu sans espace
// ajouté) : la position se lit en comptant les caractères depuis son début.
//
// « Réancrer » (un commentaire « à revoir » ou détaché) : la bulle devient
// « Réancrer ici » et envoie le passage sélectionné à son formulaire. Échap
// annule.
//
// Partout, liseuse comprise : cliquer un passage surligné désigne ses
// commentaires dans la liste ; survoler un commentaire désigne son passage.

(function () {
  "use strict";

  let bulle = null;
  let selection = null;
  // Le commentaire à réancrer : { id, page } ou null.
  let reancrage = null;

  function element(noeud) {
    return noeud && noeud.nodeType === 1 ? noeud : noeud && noeud.parentElement;
  }

  /** Nombre de caractères du début du bloc jusqu'à ce point. */
  function position(bloc, noeud, decalage) {
    const r = document.createRange();
    r.setStart(bloc, 0);
    r.setEnd(noeud, decalage);
    return r.toString().length;
  }

  /** La sélection, si elle tient dans le texte d'une page qu'on peut
   *  commenter. */
  function lireSelection() {
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
    const r = sel.getRangeAt(0);
    const ancetre = element(r.commonAncestorContainer);
    const bloc = ancetre && ancetre.closest("[data-texte-lu]");
    const page = bloc && bloc.closest("[data-commentaires-page][data-edition]");
    if (!page || !r.toString().trim()) return null;
    const debut = position(bloc, r.startContainer, r.startOffset);
    const fin = position(bloc, r.endContainer, r.endOffset);
    if (fin <= debut) return null;
    return { page: page, debut: debut, fin: fin, citation: r.toString(), rect: r.getBoundingClientRect() };
  }

  function laBulle() {
    if (bulle) return bulle;
    bulle = document.createElement("button");
    bulle.type = "button";
    bulle.className = "bulle-commentaire";
    bulle.hidden = true;
    // Garder la sélection au clic.
    bulle.addEventListener("mousedown", function (e) { e.preventDefault(); });
    bulle.addEventListener("click", function () {
      if (selection) agir(selection);
      cacherBulle();
    });
    document.body.appendChild(bulle);
    return bulle;
  }

  function cacherBulle() {
    if (bulle) bulle.hidden = true;
  }

  function montrerBulle(s) {
    const b = laBulle();
    b.textContent = reancrage && reancrage.page === s.page ? "Réancrer ici" : "Commenter ce passage";
    b.hidden = false;
    // Position calculée : CSSOM, permis par la CSP (pas d'attribut style).
    b.style.top = Math.max(4, s.rect.top - b.offsetHeight - 6) + "px";
    b.style.left = Math.max(4, Math.min(window.innerWidth - b.offsetWidth - 4, s.rect.left)) + "px";
  }

  function remplir(form, s) {
    form.querySelector("[name=debut]").value = String(s.debut);
    form.querySelector("[name=fin]").value = String(s.fin);
  }

  function agir(s) {
    if (reancrage && reancrage.page === s.page) {
      const form = s.page.querySelector('[data-reancrer-form="' + reancrage.id + '"]');
      finirReancrage();
      if (!form) return;
      remplir(form, s);
      form.requestSubmit();
      return;
    }
    const form = s.page.querySelector("[data-commentaire-creer]");
    if (!form) return;
    remplir(form, s);
    form.querySelector("[data-citation]").textContent = "« " + s.citation.trim() + " »";
    form.hidden = false;
    const note = form.querySelector("[name=note]");
    if (note) note.focus();
  }

  function finirReancrage() {
    document.querySelectorAll(".commentaire-en-reancrage").forEach(function (li) {
      li.classList.remove("commentaire-en-reancrage");
    });
    reancrage = null;
  }

  function suivreSelection() {
    // Après que le navigateur a fini la sélection.
    setTimeout(function () {
      selection = lireSelection();
      if (selection) montrerBulle(selection);
      else cacherBulle();
    }, 0);
  }

  document.addEventListener("mouseup", function (e) {
    if (bulle && e.target === bulle) return;
    suivreSelection();
  });
  document.addEventListener("keyup", function (e) {
    if (e.key === "Escape") {
      finirReancrage();
      cacherBulle();
      return;
    }
    if (e.shiftKey) suivreSelection();
  });
  document.addEventListener("scroll", cacherBulle, true);

  /** Les marques du passage d'un commentaire. */
  function marquesDe(page, id) {
    return Array.prototype.filter.call(
      page.querySelectorAll("mark[data-commentaires]"),
      function (m) { return m.dataset.commentaires.split(" ").indexOf(id) >= 0; }
    );
  }

  document.addEventListener("click", function (e) {
    const annuler = e.target.closest("[data-commentaire-annuler]");
    if (annuler) {
      const form = annuler.closest("[data-commentaire-creer]");
      if (form) form.hidden = true;
      return;
    }
    const bouton = e.target.closest("[data-reancrer]");
    if (bouton) {
      finirReancrage();
      const li = bouton.closest("[data-commentaire]");
      reancrage = { id: bouton.dataset.reancrer, page: bouton.closest("[data-commentaires-page]") };
      if (li) li.classList.add("commentaire-en-reancrage");
      return;
    }
    const marque = e.target.closest("mark[data-commentaires]");
    if (marque && window.getSelection().isCollapsed) {
      const page = marque.closest("[data-commentaires-page]");
      const ids = marque.dataset.commentaires.split(" ");
      page.querySelectorAll(".commentaire-designe").forEach(function (li) {
        li.classList.remove("commentaire-designe");
      });
      ids.forEach(function (id, i) {
        const li = page.querySelector('[data-commentaire="' + id + '"]');
        if (!li) return;
        li.classList.add("commentaire-designe");
        if (i === 0) li.scrollIntoView({ block: "nearest" });
      });
    }
  });

  function designer(e, actif) {
    const li = e.target.closest && e.target.closest("[data-commentaire]");
    if (!li || (e.relatedTarget && li.contains(e.relatedTarget))) return;
    const page = li.closest("[data-commentaires-page]");
    marquesDe(page, li.dataset.commentaire).forEach(function (m) {
      m.classList.toggle("passage-designe", actif);
    });
  }
  document.addEventListener("mouseover", function (e) { designer(e, true); });
  document.addEventListener("mouseout", function (e) { designer(e, false); });

  function montrer() {
    document.querySelectorAll("[data-reancrer]").forEach(function (b) {
      b.hidden = false;
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", montrer);
  } else {
    montrer();
  }
  if (window.ColleCHtmx) {
    window.ColleCHtmx.apresEchange(function () {
      cacherBulle();
      finirReancrage();
      montrer();
    });
  }
})();
