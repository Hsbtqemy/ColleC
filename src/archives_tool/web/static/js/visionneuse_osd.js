// Instancie OpenSeadragon sur tous les `<div class="visionneuse-osd">`
// présents dans la page. Lit `data-source` (JSON) qui contient :
//   { primary: {type, url}, fallback: {type, url} | null,
//     telecharger: "...", nom: "..." }
//
// Format passé à OpenSeadragon :
// - type 'iiif'  : tileSources = url (string).
// - type 'image'        : tileSources = { type: 'image', url }.
// - type 'pdf-page'     : une page de PDF rendue par le serveur (TRA-1,
//   lot 3 bis). `url` donne sa pyramide (`legacy-image-pyramid` : la moitié,
//   puis la pleine résolution au zoom), ses pixels de référence (300 dpi)
//   et le nombre de pages, qui complète la barre de navigation.
//
// Instanciée au chargement, puis après chaque échange HTMX (la liseuse
// remplace #zone-visionneuse) ; `data-osd-ready` évite une double instance.
//
// Sur l'événement open-failed (fichier absent du disque, dérivé pas
// généré, format non supporté côté tuile…), on retombe sur la source
// secondaire si elle existe, sinon on affiche un message + lien
// télécharger.

(function () {
  if (typeof OpenSeadragon === "undefined") return;

  function tuilesPour(source) {
    if (!source) return null;
    if (source.type === "image") {
      return { type: "image", url: source.url };
    }
    // iiif : OSD accepte la chaîne directement.
    return source.url;
  }

  /** Barre « ‹ page / N › » d'un PDF rendu : le total et la fin. */
  function completerNavigation(viz, infos) {
    const barre = viz.closest("[data-pages-pdf]");
    if (!barre) return;
    const total = barre.querySelector("[data-page-pdf-total]");
    if (total) total.textContent = "/ " + infos.nb_pages;
    const saisie = barre.querySelector("[data-page-pdf-saisie]");
    if (saisie) saisie.max = infos.nb_pages;
    const suivante = barre.querySelector("[data-page-suivante]");
    if (suivante && infos.page >= infos.nb_pages) {
      const inerte = document.createElement("span");
      inerte.className = suivante.className;
      inerte.setAttribute("aria-disabled", "true");
      inerte.textContent = suivante.textContent;
      suivante.replaceWith(inerte);
    }
  }

  /** La pyramide d'une page de PDF ; le message du serveur en cas d'échec
   *  (PDF indisponible, page absente). */
  async function chargerPagePdf(url) {
    const r = await fetch(url, { headers: { Accept: "application/json" } });
    const corps = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(corps.detail || ("HTTP " + r.status));
    return corps;
  }

  function afficherFallback(viz, telecharger, nom, message) {
    // Construction DOM safe : `nom` est le nom_fichier (free text issu
    // d'imports tableur, peut contenir n'importe quel caractere HTML).
    // `telecharger` est une URL construite mais on la passe quand meme
    // via la propriete href plutot que par interpolation dans une
    // chaine HTML — anti-injection defensive (si jamais quelqu'un
    // refactor src_brut pour inclure du user data).
    viz.replaceChildren();
    // Mêmes classes que le gabarit « Aucun aperçu disponible »
    // (components/visionneuse_osd.html) : un seul aspect pour les deux cas.
    const wrap = document.createElement("div");
    wrap.className = "visionneuse-vide";

    const p = document.createElement("p");
    p.className = "visionneuse-message";
    p.appendChild(document.createTextNode("Impossible d'afficher l'aperçu de "));
    const strong = document.createElement("strong");
    strong.className = "font-mono";
    strong.textContent = nom;
    p.appendChild(strong);
    p.appendChild(document.createTextNode("."));
    wrap.appendChild(p);
    if (message) {
      const detail = document.createElement("p");
      detail.className = "visionneuse-message text-xs";
      detail.textContent = message;
      wrap.appendChild(detail);
    }

    const a = document.createElement("a");
    a.href = telecharger;
    a.className = "bouton bouton-principal mt-3";
    a.textContent = "Télécharger";
    wrap.appendChild(a);

    viz.appendChild(wrap);
  }

  function instancier(viz) {
    if (viz.dataset.osdReady === "1") return;
    viz.dataset.osdReady = "1";
    let data;
    try {
      data = JSON.parse(viz.dataset.source);
    } catch (e) {
      return;
    }
    if (data.primary && data.primary.type === "pdf-page") {
      chargerPagePdf(data.primary.url).then(
        function (infos) {
          data.largeur_px = infos.largeur_px;
          data.hauteur_px = infos.hauteur_px;
          completerNavigation(viz, infos);
          ouvrir(viz, data, { type: infos.type, levels: infos.levels });
        },
        function (erreur) {
          afficherFallback(viz, data.telecharger, data.nom, erreur.message);
        }
      );
      return;
    }
    const primary = tuilesPour(data.primary);
    if (!primary) {
      afficherFallback(viz, data.telecharger, data.nom);
      return;
    }
    ouvrir(viz, data, primary);
  }

  function ouvrir(viz, data, primary) {
    const osd = OpenSeadragon({
      element: viz,
      tileSources: primary,
      // Les icônes de contrôle (zoom, home, full page, rotation) sont
      // servies par FastAPI sous /static/. Sans ce préfixe, OSD tente
      // de les charger depuis `/images/` (chemin par défaut) et les
      // boutons restent invisibles ou cassés.
      prefixUrl: "/static/js/vendor/openseadragon/images/",
      showNavigationControl: true,
      showRotationControl: true,
      showFullPageControl: true,
      gestureSettingsMouse: { clickToZoom: false },
    });
    // Expose l'instance OSD + fichier_id pour les scripts qui se
    // greffent (Annotorious, mesures, etc.). Pattern d'événement
    // pour découpler — pas de couplage direct avec un script tiers.
    osd.addHandler("open", function () {
      viz.dispatchEvent(new CustomEvent("visionneuse:pret", {
        bubbles: true,
        detail: {
          osd: osd,
          fichier_id: data.fichier_id || null,
          // Page du fichier (une page de PDF, lot 3 bis ; 1 pour une image).
          page: data.page || 1,
          // Pixels de référence du fichier (zones, TRA-1 § 3).
          largeur_px: data.largeur_px || null,
          hauteur_px: data.hauteur_px || null,
        },
      }));
    });
    osd.addHandler("open-failed", function () {
      const fb = tuilesPour(data.fallback);
      if (fb) {
        try {
          osd.open(fb);
          return;
        } catch (e) {
          // tombe au fallback HTML
        }
      }
      osd.destroy();
      afficherFallback(viz, data.telecharger, data.nom);
    });
  }

  function instancierTout() {
    document
      .querySelectorAll(".visionneuse-osd[data-source]")
      .forEach(instancier);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", instancierTout);
  } else {
    instancierTout();
  }
  if (window.ColleCHtmx) window.ColleCHtmx.apresEchange(instancierTout);
})();
