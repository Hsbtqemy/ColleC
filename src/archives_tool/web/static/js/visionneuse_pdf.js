// Visionneuse PDF en défilement continu (PDF.js), pour chaque
// `.visionneuse-pdf[data-pdf-url]` de la page (gabarit
// components/visionneuse_pdf.html). Sortie du gabarit en REF-3 (§ 5,
// règle 5 : aucun script en ligne).
//
// Instanciée au chargement, puis après chaque échange HTMX (la liseuse
// remplace #zone-visionneuse) ; `data-pdf-ready` évite une double
// instance. PDF.js (module ES) n'est importé que si une visionneuse est
// présente.
(function () {
  "use strict";

  var PDFJS = "/static/js/vendor/pdfjs/pdf.min.mjs";
  var promessePdfjs = null;

  function chargerPdfjs() {
    if (!promessePdfjs) {
      promessePdfjs = import(PDFJS).then(function (pdfjsLib) {
        pdfjsLib.GlobalWorkerOptions.workerSrc = "/static/js/vendor/pdfjs/pdf.worker.min.mjs";
        return pdfjsLib;
      });
    }
    return promessePdfjs;
  }

  function signalerEchecChargement(wrapper, err) {
    console.error("PDF.js import failed:", err);
    var erreur = wrapper.querySelector(".visionneuse-pdf-erreur");
    if (erreur) {
      erreur.textContent = "Impossible de charger PDF.js : " + (err.message || err);
      erreur.hidden = false;
    }
  }

  // TRA-1 : le panneau « Texte de la page » de la liseuse (une section par
  // page, `data-texte-pages` = id du fichier) suit la page visible.
  function montrerTextePage(fichierId, page) {
    const panneau = document.querySelector(`[data-texte-pages="${fichierId}"]`);
    if (!panneau) return;
    let trouve = false;
    panneau.querySelectorAll("[data-texte-page]").forEach(function (bloc) {
      const visible = parseInt(bloc.dataset.textePage, 10) === page;
      bloc.hidden = !visible;
      trouve = trouve || visible;
    });
    const absent = panneau.querySelector("[data-texte-absent]");
    if (absent) absent.hidden = trouve;
  }

  function initialiser(wrapper, pdfjsLib) {
    if (wrapper.dataset.pdfReady === "1") return;
    wrapper.dataset.pdfReady = "1";

    const url = wrapper.dataset.pdfUrl;
    const nom = wrapper.dataset.pdfNom;
    const scrollEl = wrapper.querySelector(".visionneuse-pdf-scroll");
    const pagesContainer = wrapper.querySelector(".visionneuse-pdf-pages-container");
    const pageInput = wrapper.querySelector("[data-page-input]");
    const pageTotal = wrapper.querySelector("[data-page-total]");
    const zoomInfo = wrapper.querySelector("[data-zoom-info]");
    const erreur = wrapper.querySelector(".visionneuse-pdf-erreur");
    const btnPrev = wrapper.querySelector("[data-action='prev']");
    const btnNext = wrapper.querySelector("[data-action='next']");
    const btnZoomOut = wrapper.querySelector("[data-action='zoom-out']");
    const btnZoomIn = wrapper.querySelector("[data-action='zoom-in']");
    const btnZoomFit = wrapper.querySelector("[data-action='zoom-fit']");
    const btnRotate = wrapper.querySelector("[data-action='rotate']");

    let pdf = null;
    let nbPages = 0;
    let pageVisible = 1;        // Page actuellement centrée dans le viewport
    let scaleCible = 1.0;       // Scale fit-to-width (recalculé sur resize / rotation)
    let zoomMult = 1.0;         // Multiplicateur utilisateur (×0.25 à ×4)
    let rotation = 0;           // Rotation 0 / 90 / 180 / 270 (PDF.js degrees)
    let renderObserver = null;  // IntersectionObserver lazy render
    let visibilityObserver = null;  // IntersectionObserver compteur actif

    const ZOOM_STEP = 1.2;
    const ZOOM_MIN = 0.25;
    const ZOOM_MAX = 4.0;

    function afficherErreur(msg) {
      erreur.textContent = msg;
      erreur.hidden = false;
    }

    function maj_compteur() {
      // L'input est en focus par l'utilisateur ? Ne pas écraser sa saisie.
      if (document.activeElement !== pageInput) {
        pageInput.value = String(pageVisible);
      }
      pageTotal.textContent = `/ ${nbPages}`;
      pageInput.max = String(nbPages);
      btnPrev.disabled = pageVisible <= 1;
      btnNext.disabled = pageVisible >= nbPages;
      zoomInfo.textContent = `${Math.round(zoomMult * 100)} %`;
      btnZoomOut.disabled = zoomMult <= ZOOM_MIN + 1e-6;
      btnZoomIn.disabled = zoomMult >= ZOOM_MAX - 1e-6;
      montrerTextePage(wrapper.dataset.fichierId, pageVisible);
    }

    let hauteurEstimee = 600;  // mise à jour par calculerScaleCible

    async function calculerScaleCible() {
      // Largeur dispo dans le scroll (moins padding)
      const largeurDispo = scrollEl.clientWidth - 32;
      // Utilise la 1ère page comme référence (les fac-similés ont
      // généralement des pages de même format). On applique la
      // rotation au viewport pour calculer la largeur visible après
      // rotation : à 90°/270°, la « largeur » est la hauteur native.
      const page1 = await pdf.getPage(1);
      const viewportRot = page1.getViewport({ scale: 1, rotation: rotation });
      scaleCible = Math.max(0.25, Math.min(3, largeurDispo / viewportRot.width));
      // Estimation de hauteur (× zoom utilisateur) pour les wrappers
      // pas encore rendus : évite le scroll qui saute quand les pages
      // se rendent progressivement (la vraie hauteur remplace
      // l'estimation au render réel).
      hauteurEstimee = Math.round(viewportRot.height * scaleCible * zoomMult);
    }

    function scaleEffectif() {
      return scaleCible * zoomMult;
    }

    async function rendrePage(pageWrapper) {
      if (pageWrapper.dataset.rendered === "1") return;
      pageWrapper.dataset.rendered = "1";
      const n = parseInt(pageWrapper.dataset.pageNum, 10);
      try {
        const page = await pdf.getPage(n);
        const viewport = page.getViewport({
          scale: scaleEffectif(),
          rotation: rotation,
        });
        const dpr = window.devicePixelRatio || 1;

        // Création canvas + text layer dans le wrapper
        const canvas = document.createElement("canvas");
        canvas.className = "visionneuse-pdf-canvas";
        canvas.width = Math.round(viewport.width * dpr);
        canvas.height = Math.round(viewport.height * dpr);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;
        pageWrapper.style.width = `${viewport.width}px`;
        pageWrapper.style.height = `${viewport.height}px`;
        pageWrapper.style.minHeight = "auto";

        const textLayerDiv = document.createElement("div");
        textLayerDiv.className = "visionneuse-pdf-textlayer";
        // Échelle calculée : seule propriété posée ici, le reste est dans
        // collec.css (.visionneuse-pdf-textlayer).
        textLayerDiv.style.setProperty("--scale-factor", viewport.scale);

        // Insère canvas + text layer (ordre : canvas dessous, text dessus)
        pageWrapper.appendChild(canvas);
        pageWrapper.appendChild(textLayerDiv);

        const ctx = canvas.getContext("2d");
        const transform = dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null;
        await page.render({ canvasContext: ctx, viewport, transform }).promise;

        // Text layer OCR (non-bloquant)
        try {
          const textLayer = new pdfjsLib.TextLayer({
            textContentSource: page.streamTextContent(),
            container: textLayerDiv,
            viewport,
          });
          await textLayer.render();
        } catch (errText) {
          console.warn(`PDF text layer page ${n}:`, errText);
        }
      } catch (err) {
        console.error(`PDF render page ${n}:`, err);
        pageWrapper.dataset.rendered = "0";  // permet retry
      }
    }

    function scrollVersPage(n) {
      const target = pagesContainer.querySelector(
        `[data-page-num="${n}"]`
      );
      if (!target) return;
      // scrollIntoView avec smooth comportement natif.
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function recreerPages() {
      pagesContainer.innerHTML = "";
      for (let i = 1; i <= nbPages; i++) {
        const pageWrapper = document.createElement("div");
        pageWrapper.className = "visionneuse-pdf-page";
        pageWrapper.dataset.pageNum = i;
        pageWrapper.dataset.rendered = "0";
        // Hauteur estimée pour que le scroll total soit ~correct
        // avant render — évite que les pages se rendant fassent
        // sauter la position scroll des suivantes.
        pageWrapper.style.minHeight = `${hauteurEstimee}px`;
        pagesContainer.appendChild(pageWrapper);
      }
    }

    function observerPages() {
      // Render lazy : déclenche le render des pages dans 800px du
      // viewport (≈ 2 pages d'avance pour scroll fluide).
      if (renderObserver) renderObserver.disconnect();
      renderObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) rendrePage(entry.target);
        });
      }, { root: scrollEl, rootMargin: "800px 0px" });

      // Compteur "Page N / M" : la page la plus haute dans le viewport
      // gagne. rootMargin négatif pour ne déclencher qu'à mi-écran.
      if (visibilityObserver) visibilityObserver.disconnect();
      visibilityObserver = new IntersectionObserver(function (entries) {
        // Trouve l'entrée intersectée la plus haute (top du viewport).
        let best = null;
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          if (!best || entry.boundingClientRect.top < best.boundingClientRect.top) {
            best = entry;
          }
        });
        if (best) {
          const n = parseInt(best.target.dataset.pageNum, 10);
          if (n !== pageVisible) {
            pageVisible = n;
            maj_compteur();
          }
        }
      }, { root: scrollEl, rootMargin: "-30% 0px -60% 0px" });

      pagesContainer.querySelectorAll(".visionneuse-pdf-page").forEach(
        function (w) {
          renderObserver.observe(w);
          visibilityObserver.observe(w);
        }
      );
    }

    async function ajusterLargeur() {
      // Recalcule scale + force re-render de toutes les pages
      // (utile au resize ou clic ⤢). Préserve la page actuellement
      // visible : on note avant, on scroll après.
      const pageAvant = pageVisible;
      await calculerScaleCible();
      pagesContainer.querySelectorAll(".visionneuse-pdf-page").forEach(
        function (pageWrapper) {
          pageWrapper.innerHTML = "";  // retire canvas + text layer
          pageWrapper.dataset.rendered = "0";
          pageWrapper.style.minHeight = `${hauteurEstimee}px`;
          pageWrapper.style.width = "";
          pageWrapper.style.height = "";
        }
      );
      // Re-observe pour lancer le render des pages visibles.
      observerPages();
      // Retour à la page qu'on regardait (sinon le clic ⤢ ramène au top).
      setTimeout(function () {
        scrollVersPage(pageAvant);
      }, 50);
    }

    // Auto-réajustement à la largeur quand la fenêtre est redimensionnée
    // (debounce 300ms pour éviter de re-render à chaque event resize).
    let resizeTimer = null;
    window.addEventListener("resize", function () {
      if (resizeTimer) clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        // Skip si le viewer n'est plus dans le DOM (HTMX swap)
        if (!document.body.contains(wrapper)) return;
        ajusterLargeur();
      }, 300);
    });

    btnPrev.addEventListener("click", function () {
      if (pageVisible > 1) scrollVersPage(pageVisible - 1);
    });
    btnNext.addEventListener("click", function () {
      if (pageVisible < nbPages) scrollVersPage(pageVisible + 1);
    });

    // Input page : Enter ou blur déclenche le scroll. Clamp 1..nbPages.
    function allerAPageInput() {
      const n = parseInt(pageInput.value, 10);
      if (Number.isNaN(n)) {
        pageInput.value = String(pageVisible);
        return;
      }
      const clamp = Math.max(1, Math.min(nbPages, n));
      pageInput.value = String(clamp);
      scrollVersPage(clamp);
    }
    pageInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        allerAPageInput();
        pageInput.blur();
      }
    });
    pageInput.addEventListener("blur", allerAPageInput);

    btnZoomOut.addEventListener("click", function () {
      const nouveau = Math.max(ZOOM_MIN, zoomMult / ZOOM_STEP);
      if (nouveau === zoomMult) return;
      zoomMult = nouveau;
      ajusterLargeur();
    });
    btnZoomIn.addEventListener("click", function () {
      const nouveau = Math.min(ZOOM_MAX, zoomMult * ZOOM_STEP);
      if (nouveau === zoomMult) return;
      zoomMult = nouveau;
      ajusterLargeur();
    });
    btnZoomFit.addEventListener("click", function () {
      // Reset au zoom 100 % (fit-to-width pur).
      zoomMult = 1.0;
      ajusterLargeur();
    });
    btnRotate.addEventListener("click", function () {
      rotation = (rotation + 90) % 360;
      // Le scale fit-to-width change avec la rotation (largeur native
      // ↔ hauteur native sur 90°/270°). ajusterLargeur recalcule.
      ajusterLargeur();
    });

    pdfjsLib.getDocument({
      url: url,
      wasmUrl: "/static/js/vendor/pdfjs/wasm/",
    }).promise.then(async function (loaded) {
      pdf = loaded;
      nbPages = pdf.numPages;
      await calculerScaleCible();
      recreerPages();
      maj_compteur();
      observerPages();
      // TRA-1 : ouvrir à la page demandée (résultat de recherche).
      const initiale = parseInt(wrapper.dataset.pageInitiale || "1", 10);
      if (initiale > 1 && initiale <= nbPages) {
        const cible = pagesContainer.querySelector(`[data-page-num="${initiale}"]`);
        if (cible) cible.scrollIntoView({ block: "start" });
      }
    }).catch(function (err) {
      console.error("PDF load error:", err);
      afficherErreur(`Impossible de charger ${nom} : ${err.message || err}`);
    });
  }

  function initialiserTout() {
    document.querySelectorAll(".visionneuse-pdf[data-pdf-url]").forEach(function (wrapper) {
      if (wrapper.dataset.pdfReady === "1") return;
      chargerPdfjs().then(function (pdfjsLib) {
        initialiser(wrapper, pdfjsLib);
      }).catch(function (err) {
        signalerEchecChargement(wrapper, err);
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialiserTout);
  } else {
    initialiserTout();
  }
  if (window.ColleCHtmx) window.ColleCHtmx.apresEchange(initialiserTout);
})();
