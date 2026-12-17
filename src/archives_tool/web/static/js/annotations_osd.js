// Plugin Annotorious sur l'instance OpenSeadragon de la visionneuse.
// V0.9.7 beta — intègre l'édition d'annotations W3C / IIIF dans la
// page item.
//
// Couplage avec visionneuse_osd.js via l'événement `visionneuse:pret`
// qui porte `{osd, fichier_id}`. On démarre toujours en mode lecture
// (readOnly=true) ; un bouton externe (data-annoter-toggle) bascule.
//
// Routes REST utilisées :
//   GET    /api/fichiers/{id}/annotations  → AnnotationPage W3C
//   POST   /api/fichiers/{id}/annotations  → création (201 + W3C)
//   PUT    /api/annotations/{id}           → modification
//   DELETE /api/annotations/{id}           → suppression
//
// L'API serveur accepte la forme W3C native (target/body) qu'envoie
// directement Annotorious. Deux ajouts (TRA-1, lot 3) :
//   - les coordonnées passent par `zones_echelle.js` : stockées en pixels de
//     référence du fichier, affichées dans l'image que montre OpenSeadragon ;
//   - le widget « Pièce de l'index » rattache une zone à une pièce de l'image
//     (un corps `linking` vers /api/emplacements/{id}, que le serveur écrit
//     sur l'emplacement) ; le serveur renvoie alors les personnes de la pièce
//     en corps `identifying`, calculés depuis l'index.
//   GET    /api/fichiers/{id}/emplacements → les pièces de l'image
//
// Lot 3 bis : une page de PDF rendue en image porte ses zones, et ses pièces,
// sous `?page=n` (la page vient de l'événement `visionneuse:pret`).

(function () {
  // Preuve qu'une écriture vient de l'application (garde anti-CSRF,
  // api/middleware.py EN_TETE_REQUETE).
  const EN_TETE_REQUETE = "X-ColleC-Requete";

  // Mise à l'échelle des zones (zones_echelle.js) ; sans lui, identité.
  const Z = window.ColleCZones || {
    facteur: function () { return 1; },
    versAffichage: function (a) { return a; },
    versReference: function (a) { return a; },
  };
  const RE_EMPLACEMENT = /\/api\/emplacements\/(\d+)$/;

  // Page affichée de chaque fichier (1 pour une image ; lot 3 bis).
  const _pageParFichier = new Map();
  function suffixePage(fichierId) {
    return "?page=" + (_pageParFichier.get(String(fichierId)) || 1);
  }

  function idSource(b) {
    if (!b || !b.source) return "";
    return typeof b.source === "string" ? b.source : (b.source.id || "");
  }

  /** Le corps qui rattache l'annotation à une pièce de l'index, ou null. */
  function corpsLien(bodies) {
    return (bodies || []).find(function (b) {
      return b.purpose === "linking" && RE_EMPLACEMENT.test(idSource(b));
    }) || null;
  }

  if (typeof OpenSeadragon === "undefined") return;
  if (typeof OpenSeadragon.Annotorious !== "function") {
    // Annotorious pas encore chargé ou bundle absent — on ne casse
    // pas la visionneuse, on ne fait juste pas les annotations.
    console.warn(
      "[annotations] OpenSeadragon.Annotorious manquant. Vendor non installé ?",
    );
    return;
  }

  /** Vocabulaire pour le widget TAG d'Annotorious 2.7.
   *  Format natif Annotorious : array d'objets `{label, uri}`.
   *  Quand `uri` est présent, Annotorious crée DIRECTEMENT un
   *  body `SpecificResource purpose=tagging source={id, label}` au
   *  save — pivot Wikidata/VIAF gratuit. Sinon TextualBody value=label.
   *  Vérifié dans le bundle openseadragon-annotorious.min.js :
   *  `onSubmit: function(e) { var n = e.uri ? { type: 'SpecificResource',
   *   purpose: 'tagging', source: { id: e.uri, label: e.label } }
   *   : { type: 'TextualBody', purpose: 'tagging', value: e.label || e } }`
   *
   *  Le vocab n'est PAS un singleton global : chaque viewer reçoit
   *  son propre array (récupéré par `chargerVocabulaires(fichierId)`).
   *  Évite toute fuite quand deux viewers de fonds différents
   *  coexistent (cas théorique aujourd'hui avec layout 3-zones, mais
   *  garde-fou contre une régression UX si l'architecture change). */

  /** Charge les valeurs vocabulaire pour l'autocomplete d'un fichier.
   *  Retourne un array FRESH (jamais partagé) — chaque viewer reçoit
   *  son propre vocab, évitant toute fuite entre fonds.
   *
   *  Quand `fichierId` est fourni, l'endpoint résout fichier → item →
   *  fonds et filtre les vocabulaires selon le rattachement vocab ↔
   *  fonds (cf. `vocabulaire-scoping-future.md` T2). Sans fichier_id,
   *  l'endpoint retourne tout (mode global).
   *
   *  Non-bloquant : si l'endpoint échoue, retourne un array vide et
   *  Annotorious démarre sans suggestions — l'utilisateur peut quand
   *  même taper librement. */
  async function chargerVocabulaires(fichierId) {
    const entrees = [];
    const url = fichierId
      ? `/api/vocabulaires/autocomplete?fichier_id=${encodeURIComponent(fichierId)}`
      : "/api/vocabulaires/autocomplete";
    try {
      const r = await fetch(url);
      if (!r.ok) {
        console.warn("[annotations] autocomplete HTTP", r.status);
        return entrees;
      }
      const data = await r.json();
      for (const v of data.valeurs || []) {
        if (!v.libelle) continue;
        // Si URI présent : Annotorious crée un SpecificResource au save.
        // Sinon : juste un libellé pour la suggestion (TextualBody).
        if (v.uri) {
          entrees.push({ label: v.libelle, uri: v.uri });
        } else {
          entrees.push(v.libelle);
        }
      }
      console.info(
        "[annotations] vocab préchargé (fichier=" + (fichierId || "global") + ") :",
        entrees.length,
        "entrées",
      );
    } catch (e) {
      console.warn("[annotations] Précharge vocabulaires échouée :", e);
    }
    return entrees;
  }

  /** Les pièces de l'index sur cette image (TRA-1, lot 3). Non bloquant. */
  async function chargerEmplacements(fichierId) {
    if (fichierId == null) return [];
    try {
      const r = await fetch(`/api/fichiers/${encodeURIComponent(fichierId)}/emplacements` + suffixePage(fichierId));
      if (!r.ok) return [];
      const data = await r.json();
      return data.emplacements || [];
    } catch (e) {
      console.warn("[annotations] pièces de l'image indisponibles :", e);
      return [];
    }
  }

  let _compteurWidget = 0;

  /** Widget Annotorious 2.7 « Pièce de l'index » : un choix parmi les pièces
   *  de l'image. Le choix ajoute, remplace ou retire le corps `linking` ; le
   *  serveur l'écrit sur l'emplacement (la zone revient à cette pièce). En
   *  lecture, il nomme la pièce. */
  function widgetPieceIndex(emplacements) {
    return function (args) {
      let actuel = corpsLien(args.annotation ? args.annotation.bodies : []);
      const conteneur = document.createElement("div");
      conteneur.className = "widget-piece-index";
      if (args.readOnly) {
        if (actuel && actuel.source && actuel.source.label) {
          conteneur.textContent = "Pièce : " + actuel.source.label;
        } else {
          conteneur.hidden = true;
        }
        return conteneur;
      }
      if (!emplacements.length) {
        conteneur.textContent = "Aucune pièce de l'index sur cette image.";
        return conteneur;
      }
      _compteurWidget += 1;
      const idChamp = "piece-index-" + _compteurWidget;
      const etiquette = document.createElement("label");
      etiquette.htmlFor = idChamp;
      etiquette.textContent = "Pièce de l'index";
      const choix = document.createElement("select");
      choix.id = idChamp;
      const aucune = document.createElement("option");
      aucune.value = "";
      aucune.textContent = "— aucune —";
      choix.appendChild(aucune);
      const m = actuel ? idSource(actuel).match(RE_EMPLACEMENT) : null;
      const courant = m ? m[1] : "";
      emplacements.forEach(function (e) {
        const option = document.createElement("option");
        option.value = String(e.id);
        option.textContent = e.libelle + (e.zone && String(e.id) !== courant ? " (a déjà une zone)" : "");
        if (String(e.id) === courant) option.selected = true;
        choix.appendChild(option);
      });
      choix.addEventListener("change", function () {
        const e = emplacements.find(function (x) { return String(x.id) === choix.value; });
        const nouveau = e
          ? { type: "SpecificResource", purpose: "linking", source: { id: e.uri, label: e.libelle } }
          : null;
        if (actuel && nouveau) args.onUpdateBody(actuel, nouveau);
        else if (actuel) args.onRemoveBody(actuel);
        else if (nouveau) args.onAppendBody(nouveau);
        actuel = nouveau;
      });
      conteneur.appendChild(etiquette);
      conteneur.appendChild(choix);
      return conteneur;
    };
  }

  /** Récupère l'ID local d'une annotation depuis son URI W3C. */
  function extraireIdAnnotation(annotation) {
    // L'API serveur émet `id: "<base_url>/api/annotations/<id>"`.
    // Annotorious préserve cet `id` lors des updates/deletes.
    const uri = annotation.id || "";
    const m = uri.match(/\/api\/annotations\/(\d+)/);
    return m ? parseInt(m[1], 10) : null;
  }

  /** Charge les annotations existantes du fichier dans Annotorious. */
  async function chargerAnnotations(anno, fichierId, f) {
    try {
      const r = await fetch(`/api/fichiers/${fichierId}/annotations` + suffixePage(fichierId));
      if (!r.ok) {
        console.warn("[annotations] GET échoué :", r.status);
        return;
      }
      const page = await r.json();
      const items = page.items || [];
      // setAnnotations remplace toutes les annotations actuelles
      // (vide ici à l'init) par celles fournies. Format W3C natif.
      anno.setAnnotations(items.map(function (a) { return Z.versAffichage(a, f); }));
      // Synchronise le panneau latéral après le chargement initial.
      // Les events Annotorious (create/update/delete) le re-syncent
      // automatiquement par la suite.
      rafraichirPanneau(anno, fichierId);
    } catch (e) {
      console.warn("[annotations] GET erreur réseau :", e);
    }
  }

  /** Extrait un texte court de l'annotation pour l'affichage panneau.
   *  Annotorious 2.7 produit deux formes de body de tag :
   *  - `{type: TextualBody, purpose: tagging, value: "Copi"}` (tag libre)
   *  - `{type: SpecificResource, purpose: tagging, source: {id, label}}`
   *    (tag avec URI Wikidata du vocabulaire). Le libellé est dans
   *    `source.label`. Ordre de priorité : tag (n'importe lequel),
   *    puis identifying, puis n'importe quel body avec un texte. */
  function libelleAnnotation(annotation) {
    const bodies = annotation.body || [];
    const labelDeBody = function (b) {
      if (b.value) return b.value;
      if (b.source) {
        if (typeof b.source === "string") return b.source;
        if (b.source.label) return b.source.label;
        if (b.source.id) return b.source.id;
      }
      return null;
    };
    // 1. Cherche un tag (TextualBody value OU SpecificResource source.label)
    for (const b of bodies) {
      if (b.purpose === "tagging") {
        const t = labelDeBody(b);
        if (t) return { texte: t, type: "tag" };
      }
    }
    // 2. Puis les identifications (les personnes d'une pièce de l'index,
    //    TRA-1 lot 3), toutes.
    const noms = bodies
      .filter(function (b) { return b.purpose === "identifying"; })
      .map(labelDeBody)
      .filter(Boolean);
    if (noms.length) return { texte: noms.join(" · "), type: "ident" };
    // 3. N'importe quel body avec texte
    for (const b of bodies) {
      const t = labelDeBody(b);
      if (t) return { texte: t, type: "commentaire" };
    }
    return { texte: "(sans tag)", type: "vide" };
  }

  /** Met à jour le panneau latéral à partir des annotations actuelles. */
  function rafraichirPanneau(anno, fichierId) {
    const panneau = document.querySelector(
      `[data-panneau-annotations="visionneuse-${fichierId}"]`,
    );
    if (!panneau) return;
    const liste = panneau.querySelector("[data-liste]");
    const compteur = panneau.querySelector("[data-compteur]");
    if (!liste || !compteur) return;

    const annotations = anno.getAnnotations() || [];
    compteur.textContent = String(annotations.length);

    if (annotations.length === 0) {
      // Masque le panneau quand vide pour ne pas occuper l'espace.
      panneau.dataset.vide = "1";
      liste.innerHTML = "";
      return;
    }
    panneau.dataset.vide = "0";

    // Tri par création (l'ordre `getAnnotations` n'est pas garanti).
    // On utilise `created` si présent, sinon l'ordre d'insertion.
    const triees = annotations.slice().sort(function (a, b) {
      if (a.created && b.created) {
        return a.created < b.created ? -1 : 1;
      }
      return 0;
    });

    liste.innerHTML = "";
    triees.forEach(function (annotation, idx) {
      const item = document.createElement("li");
      item.className = "annotation-ligne";
      item.dataset.annotationId = annotation.id || "";
      const { texte, type } = libelleAnnotation(annotation);
      const numero = document.createElement("span");
      numero.className = "annotation-numero";
      numero.textContent = String(idx + 1).padStart(2, "0");
      const lib = document.createElement("span");
      if (type === "vide") lib.className = "annotation-libelle-vide";
      lib.textContent = texte;
      item.appendChild(numero);
      item.appendChild(lib);
      item.addEventListener("click", function () {
        // Sélectionne l'annotation et zoome dessus. `selectAnnotation`
        // ouvre aussi le popup d'édition (cf. spec Annotorious 2.x).
        // `fitBounds` zoome le viewer OSD sur la région.
        try {
          anno.selectAnnotation(annotation.id);
          if (typeof anno.fitBounds === "function") {
            anno.fitBounds(annotation);
          }
        } catch (e) {
          console.warn("[annotations] selectAnnotation a échoué :", e);
        }
      });
      liste.appendChild(item);
    });
  }

  /** POST une annotation nouvelle et reçoit l'`id` neuf en retour. */
  async function creerAnnotation(annotation, fichierId, f) {
    const r = await fetch(`/api/fichiers/${fichierId}/annotations` + suffixePage(fichierId), {
      method: "POST",
      headers: { "Content-Type": "application/json", [EN_TETE_REQUETE]: "1" },
      body: JSON.stringify(Z.versReference(annotation, f)),
    });
    if (!r.ok) {
      const body = await r.text();
      throw new Error(`POST échec ${r.status} : ${body}`);
    }
    return await r.json();
  }

  /** PUT une annotation modifiée. */
  async function modifierAnnotation(annotation, f) {
    const id = extraireIdAnnotation(annotation);
    if (id == null) {
      throw new Error("Annotation sans ID local — création requise.");
    }
    const r = await fetch(`/api/annotations/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", [EN_TETE_REQUETE]: "1" },
      body: JSON.stringify(Z.versReference(annotation, f)),
    });
    if (!r.ok) {
      const body = await r.text();
      throw new Error(`PUT échec ${r.status} : ${body}`);
    }
    return await r.json();
  }

  /** DELETE une annotation. Idempotent côté serveur. */
  async function supprimerAnnotation(annotation) {
    const id = extraireIdAnnotation(annotation);
    if (id == null) return;
    await fetch(`/api/annotations/${id}`, {
      method: "DELETE",
      headers: { [EN_TETE_REQUETE]: "1" },
    });
  }

  /** Initialise Annotorious sur une instance OSD.
   *
   *  `vocabEntrees` est l'array de vocab spécifique à ce fichier
   *  (récupéré par `chargerVocabulaires(fichierId)` côté caller).
   *  On passe une COPIE (`.slice()`) au widget pour qu'Annotorious
   *  ne capture pas la référence externe — défense en profondeur
   *  contre toute mutation accidentelle ultérieure.
   *
   *  `lectureSeule` (boolean) : quand true (liseuse de consultation),
   *  on n'attache PAS les handlers create/update/delete : Annotorious
   *  reste en `readOnly=true` (pas de drag pour dessiner), affiche les
   *  annotations existantes pour la lecture, mais l'utilisateur ne peut
   *  rien créer/modifier/supprimer. Cf. spec annotations-image-future
   *  section *Coexistence PDF.js / OSD dans la liseuse* :
   *  catalogage = édition, consultation = lecture pure. */
  function initialiserAnnotorious(osd, fichierId, vocabEntrees, lectureSeule, f, emplacements) {
    if (fichierId == null) {
      console.warn(
        "[annotations] fichier_id absent — annotations désactivées.",
      );
      return;
    }
    const anno = OpenSeadragon.Annotorious(osd, {
      // Démarre en lecture seule : pas de drag pour dessiner par
      // défaut. Le bouton « Annoter » bascule via setDrawingEnabled
      // et readOnly.
      readOnly: true,
      // Largeur min de la zone dessinée — évite les clics
      // accidentels qui créent des annotations 1x1 pixel.
      drawOnSingleClick: false,
      // Widgets du popup d'édition (Annotorious 2.x) :
      //  - COMMENT : zone de texte libre
      //  - TAG     : tags structurés. `vocabulary` accepte un array
      //              d'objets `{label, uri}` (ou strings). Si l'entrée
      //              choisie a une `uri`, Annotorious crée un body
      //              `SpecificResource source={id, label}` directement
      //              (pivot Wikidata/VIAF gratuit). Sinon TextualBody.
      //              On place TAG en premier pour qu'il soit l'élément
      //              de saisie naturellement focus.
      //  - Pièce de l'index (TRA-1, lot 3) : rattache la zone à une pièce
      //              de l'image.
      widgets: [
        { widget: "TAG", vocabulary: (vocabEntrees || []).slice() },
        "COMMENT",
        widgetPieceIndex(emplacements || []),
      ],
      // Les zones de l'index se distinguent (classe `zone-index`).
      formatter: function (annotation) {
        const bodies = annotation.bodies || annotation.body || [];
        return corpsLien(bodies) ? "zone-index" : "";
      },
    });

    chargerAnnotations(anno, fichierId, f);

    // Lecture seule : on stop ici. Annotorious affichera les annotations
    // existantes (chargées ci-dessus) avec leur popup de lecture, mais
    // l'utilisateur ne pourra ni en créer (drawingEnabled implicite à
    // false via readOnly=true), ni en modifier ou supprimer (handlers
    // non attachés → toute tentative reste lettre morte côté serveur).
    if (lectureSeule) {
      return anno;
    }

    // Création : Annotorious appelle createAnnotation après le save
    // de la popup. La réponse serveur contient l'`id` neuf qu'on
    // injecte dans l'annotation pour que les updates ultérieurs
    // pointent au bon endroit.
    anno.on("createAnnotation", async function (annotation) {
      try {
        // γ.3 : si l'utilisateur a choisi un tag avec URI dans le
        // vocabulary, Annotorious crée déjà un body SpecificResource
        // natif (cf. config vocabulary={label,uri}). Pas besoin
        // d'enrichir post-save.
        const sauvee = await creerAnnotation(annotation, fichierId, f);
        // Remplace l'annotation client (id temporaire) par celle du
        // serveur (id officiel, et corps calculés d'une zone de l'index).
        anno.removeAnnotation(annotation);
        anno.addAnnotation(Z.versAffichage(sauvee, f));
        rafraichirPanneau(anno, fichierId);
      } catch (e) {
        console.error("[annotations] Création échouée :", e);
        anno.removeAnnotation(annotation);
        alert("Création d'annotation échouée. Voir console.");
      }
    });

    // Modification : géométrie ou body modifiés via le popup.
    anno.on("updateAnnotation", async function (annotation) {
      try {
        const sauvee = await modifierAnnotation(annotation, f);
        // Le serveur recalcule les personnes d'une zone de l'index.
        anno.addAnnotation(Z.versAffichage(sauvee, f));
        rafraichirPanneau(anno, fichierId);
      } catch (e) {
        console.error("[annotations] Modification échouée :", e);
        alert("Modification d'annotation échouée. Voir console.");
      }
    });

    // Suppression : poubelle dans le popup.
    anno.on("deleteAnnotation", async function (annotation) {
      try {
        await supprimerAnnotation(annotation);
        rafraichirPanneau(anno, fichierId);
      } catch (e) {
        console.error("[annotations] Suppression échouée :", e);
      }
    });

    return anno;
  }

  /** Stockage global pour exposer les instances Annotorious aux
   *  boutons de bascule (`data-annoter-toggle`). */
  const _annosParViseur = new WeakMap();

  // Écoute l'événement émis par `visionneuse_osd.js` quand OSD est
  // prêt. On greffe Annotorious dessus une fois par viewer.
  // Attend la précharge vocabulaires pour que le widget TAG ait ses
  // suggestions à l'instanciation (race fix γ.3-revue).
  document.addEventListener("visionneuse:pret", async function (e) {
    const viz = e.target;
    if (_annosParViseur.has(viz)) return; // déjà greffé (re-open)
    // La page « Tracer la zone » a son propre script (zone_emplacement.js).
    if (viz.dataset.zoneEmplacement === "1") return;
    const { osd, fichier_id, largeur_px, page } = e.detail || {};
    if (!osd) return;
    _pageParFichier.set(String(fichier_id), page || 1);
    const f = Z.facteur(osd, largeur_px);
    // Mode liseuse (lecture seule) signalé via attribut data sur le
    // wrapper. Cf. macro `visionneuse_osd(... annotations_lecture_seule=True)`.
    const lectureSeule = viz.dataset.annotationsLectureSeule === "1";
    // Charge le vocab filtré par le fichier courant — Annotorious démarre
    // avec les suggestions adaptées au fonds (cf. T2 scoping). Chaque
    // viewer reçoit son propre array (pas de singleton partagé).
    // En lecture seule, le widget TAG n'est pas exposé (pas d'édition) :
    // on évite l'appel réseau pour le vocab autocomplete, inutile.
    const vocabEntrees = lectureSeule ? [] : await chargerVocabulaires(fichier_id);
    const emplacements = lectureSeule ? [] : await chargerEmplacements(fichier_id);
    const anno = initialiserAnnotorious(
      osd, fichier_id, vocabEntrees, lectureSeule, f, emplacements,
    );
    if (anno) {
      _annosParViseur.set(viz, anno);
    }
  });

  /** Outils de dessin supportés. Annotorious 2.x accepte ces deux-là.
   *  - `rect`    : rectangle aligné. Drag pour dessiner.
   *  - `polygon` : polygone libre. Clic pour ajouter un point,
   *                double-clic pour fermer la forme. */
  const _OUTILS_VALIDES = new Set(["rect", "polygon"]);

  /** Retrouve le viewer + anno associé à un bouton du groupe (toggle
   *  Annoter ou sélecteur d'outil). Les boutons partagent un attribut
   *  `data-annoter-cible="visionneuse-<id>"` qui pointe sur le viewer. */
  function annoDepuisBouton(btn) {
    const cibleId = btn.dataset.annoterToggle || btn.dataset.annoterCible;
    if (!cibleId) return { viz: null, anno: null };
    const viz = document.getElementById(cibleId);
    if (!viz) return { viz: null, anno: null };
    return { viz, anno: _annosParViseur.get(viz) || null };
  }

  /** Met à jour l'état visuel des boutons d'outil (actif = data-actif="1"). */
  function rafraichirBoutonsOutil(cibleId, outilActif) {
    const boutons = document.querySelectorAll(
      `[data-annoter-outil][data-annoter-cible="${cibleId}"]`,
    );
    boutons.forEach(function (b) {
      b.dataset.actif = b.dataset.annoterOutil === outilActif ? "1" : "0";
    });
  }

  /** Affiche / masque le groupe d'outils selon que l'édition est active. */
  function rafraichirVisibiliteOutils(cibleId, edition) {
    const groupe = document.querySelector(
      `[data-annoter-outils][data-annoter-cible="${cibleId}"]`,
    );
    if (groupe) {
      groupe.dataset.edition = edition ? "1" : "0";
    }
  }

  // Bouton externe « Annoter » → bascule readOnly + setDrawingTool
  // sur le viewer cible. Le bouton porte `data-annoter-toggle` avec
  // la valeur = id du viewer (`visionneuse-<fichier_id>`).
  // Boutons d'outil (`data-annoter-outil="rect|polygon"`) basculent
  // l'outil actif sans toucher au mode lecture/édition.
  document.addEventListener("click", function (e) {
    // Switch d'outil pendant l'édition.
    const btnOutil = e.target.closest("[data-annoter-outil]");
    if (btnOutil) {
      e.preventDefault();
      const { anno, viz } = annoDepuisBouton(btnOutil);
      if (!anno || !viz) return;
      const outil = btnOutil.dataset.annoterOutil;
      if (!_OUTILS_VALIDES.has(outil)) return;
      // Si on est encore en lecture, le clic sur un outil active aussi
      // l'édition — geste plus naturel que de forcer deux clics.
      if (anno.readOnly) {
        anno.readOnly = false;
        const btnToggle = document.querySelector(
          `[data-annoter-toggle="${viz.id}"]`,
        );
        if (btnToggle) {
          btnToggle.dataset.annoterActif = "1";
          btnToggle.textContent = "Annoter (actif)";
        }
        rafraichirVisibiliteOutils(viz.id, true);
      }
      anno.setDrawingTool(outil);
      anno.setDrawingEnabled(true);
      rafraichirBoutonsOutil(viz.id, outil);
      return;
    }

    // Toggle édition / lecture.
    const btn = e.target.closest("[data-annoter-toggle]");
    if (!btn) return;
    e.preventDefault();
    const { anno, viz } = annoDepuisBouton(btn);
    if (!anno || !viz) {
      console.warn("[annotations] Pas d'instance Annotorious sur", btn.dataset.annoterToggle);
      return;
    }
    // Toggle readOnly. Annotorious 2.x : `setDrawingEnabled` est
    // contrôlé indirectement par readOnly + setDrawingTool.
    const enLecture = anno.readOnly;
    anno.readOnly = !enLecture;
    btn.dataset.annoterActif = enLecture ? "1" : "0";
    btn.textContent = enLecture ? "Annoter (actif)" : "Annoter";
    rafraichirVisibiliteOutils(viz.id, enLecture);
    if (!enLecture) {
      // On bascule en lecture : neutraliser tout dessin en cours.
      try { anno.cancelSelected(); } catch (_) {}
      anno.setDrawingEnabled(false);
    } else {
      // Activation : on respecte un outil déjà sélectionné si présent,
      // sinon rectangle par défaut.
      const dejaActif = document.querySelector(
        `[data-annoter-outil][data-annoter-cible="${viz.id}"][data-actif="1"]`,
      );
      const outil = dejaActif ? dejaActif.dataset.annoterOutil : "rect";
      anno.setDrawingTool(outil);
      // Sans lui, un glissé déplace l'image (le tracé demanderait Maj).
      anno.setDrawingEnabled(true);
      rafraichirBoutonsOutil(viz.id, outil);
    }
  });
})();
