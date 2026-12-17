// Mode transcription (TRA-1, lot 5) : îlot JavaScript de la page
// `pages/transcription.html`, qui échange du JSON avec
// `/api/fichiers/{id}/pages/{n}/transcription` (routes/transcription.py).
//
// - La page entière (OpenSeadragon de visionneuse_osd.js) porte Annotorious
//   2.7 sans éditeur : glisser trace une zone, cliquer en choisit une,
//   « Retracer » puis glisser lui donne un nouveau cadre. Les zones viennent
//   du serveur, en pixels de référence, ramenées à l'image affichée par
//   zones_echelle.js.
// - La zone en cours s'agrandit dans une seconde visionneuse (la loupe),
//   cadrée sur elle, nette à tout grossissement (au plus ×3).
// - Sa saisie s'enregistre seule (une demi-seconde après la frappe), et
//   avant de changer de zone. `Tab` / `Maj+Tab` (ou Ctrl+Entrée) passent à
//   la zone suivante ou précédente, `Échap` revient à la visionneuse.
// - Un 409 (la zone a changé ailleurs) ouvre un bandeau et suspend
//   l'enregistrement jusqu'au choix : prendre la version enregistrée, ou
//   garder la sienne.
//
// - Lot 5 bis : « Reconnaître » lit la zone en cours avec le moteur de
//   reconnaissance, « Reconnaître les zones vides » toute la page ; la saisie
//   reste en lecture seule le temps de la lecture (quelques secondes).
//
// Chaque écriture renvoie l'état de la page (zones, texte recomposé) : on
// l'applique tel quel.

(function () {
  const ecran = document.querySelector("[data-transcription]");
  if (!ecran || typeof OpenSeadragon === "undefined") return;

  // Preuve qu'une écriture vient de l'application (api/middleware.py).
  const EN_TETE_REQUETE = "X-ColleC-Requete";
  const DELAI_FRAPPE = 500;
  const API = ecran.dataset.api;
  const RETOUR = ecran.dataset.retour;
  const LECTURE = ecran.hasAttribute("data-lecture-seule");
  const Z = window.ColleCZones;

  function $(selecteur) { return ecran.querySelector(selecteur); }
  const champ = $("[data-texte-zone]");

  const etat = {
    page: null,
    zones: [],
    courant: 0,
    minuterie: null,
    envoi: Promise.resolve(),
    conflit: null,
    retracer: null,
    osd: null,
    anno: null,
    loupe: null,
    loupePrete: false,
    f: 1,
    reference: null,
    lecture: null,
  };

  // -------------------------------------------------------------------------
  // Échanges
  // -------------------------------------------------------------------------

  async function appeler(methode, url, corps) {
    const entetes = { Accept: "application/json" };
    if (methode !== "GET") entetes[EN_TETE_REQUETE] = "1";
    const options = { method: methode, headers: entetes };
    if (corps !== undefined) {
      entetes["Content-Type"] = "application/json";
      options.body = JSON.stringify(corps);
    }
    const r = await fetch(url, options);
    const donnees = await r.json().catch(function () { return {}; });
    return { statut: r.status, ok: r.ok, donnees: donnees };
  }

  function urlZone(id) { return "/api/transcription/zones/" + id; }

  function zoneCourante() { return etat.zones[etat.courant] || null; }

  function indexDe(id) {
    return etat.zones.findIndex(function (z) { return z.id === id; });
  }

  /** Applique l'état renvoyé par le serveur (zones, texte recomposé). */
  function appliquer(donnees, idCourant, options) {
    etat.page = donnees;
    etat.zones = donnees.zones || [];
    if (idCourant != null && indexDe(idCourant) >= 0) etat.courant = indexDe(idCourant);
    etat.courant = Math.max(0, Math.min(etat.courant, etat.zones.length - 1));
    afficherListe();
    afficherTextePage();
    // Un texte enregistré ne change pas les cadres : rien à redessiner.
    if (!(options && options.texteSeul)) redessiner();
  }

  // -------------------------------------------------------------------------
  // Affichage
  // -------------------------------------------------------------------------

  function marquer(texte) {
    const el = $("[data-enregistrement]");
    if (el) el.textContent = texte;
  }

  function erreur(message) {
    const el = $("[data-erreur]");
    if (!el) return;
    el.textContent = message || "";
    el.hidden = !message;
  }

  function afficherListe() {
    const liste = $("[data-liste-zones]");
    liste.replaceChildren();
    etat.zones.forEach(function (z, i) {
      const li = document.createElement("li");
      li.className = "transcription-zone" + (i === etat.courant ? " zone-courante" : "");
      li.dataset.zone = String(z.id);
      const bouton = document.createElement("button");
      bouton.type = "button";
      bouton.className = "transcription-zone-lien";
      const debut = (z.texte || "").replace(/\s+/g, " ").trim();
      bouton.textContent = debut ? (debut.length > 70 ? debut.slice(0, 70) + "…" : debut) : "(vide)";
      bouton.addEventListener("click", function () { aller(i); });
      li.appendChild(bouton);
      const origine = origineDe(z.generateur);
      if (origine) {
        const marque = document.createElement("span");
        marque.className = "transcription-origine";
        marque.textContent = origine.libelle;
        marque.title = origine.titre;
        li.appendChild(marque);
      }
      liste.appendChild(li);
    });
    const n = etat.zones.length;
    $("[data-progression]").textContent = n
      ? "Zone " + (etat.courant + 1) + " / " + n
      : "Aucune zone";
  }

  /** Libellé de l'origine machine d'un texte (`generator`), s'il y en a une. */
  function origineDe(generateur) {
    if (generateur === "pdf") {
      return { libelle: "couche PDF", titre: "Texte tiré de la couche texte du PDF, pas encore retouché" };
    }
    if (generateur && generateur.indexOf("ocr:") === 0) {
      return {
        libelle: "reconnu",
        titre: "Texte lu par le moteur de reconnaissance (" + generateur.slice(4) + "), pas encore retouché",
      };
    }
    return null;
  }

  function afficherTextePage() {
    const p = etat.page || {};
    const bloc = $("[data-texte-page]");
    bloc.textContent = p.texte || "— aucun texte —";
    const source = $("[data-source-page]");
    if (p.source === "zones") {
      source.textContent = "Composé des zones, dans l'ordre.";
    } else if (p.texte) {
      source.textContent = "Texte actuel de la page : la première zone le remplacera.";
    } else {
      source.textContent = "";
    }
  }

  /** La zone en cours dans la saisie et la loupe. */
  function afficherZone() {
    const z = zoneCourante();
    champ.value = z ? z.texte || "" : "";
    champ.scrollTop = 0;
    champ.disabled = !z || LECTURE;
    champ.readOnly = enLecture(z);
    ["[data-retracer]", "[data-monter]", "[data-descendre]", "[data-supprimer]", "[data-precedente]", "[data-suivante]"]
      .forEach(function (s) {
        const b = $(s);
        if (b) b.disabled = !z;
      });
    etatBoutonsLecture();
    marquer("");
    afficherListe();
    cadrerLoupe();
    if (z && !LECTURE) {
      // Curseur au début AVANT le focus : sinon le navigateur fait défiler
      // jusqu'au curseur, en fin de texte, et un texte long s'ouvre par sa fin.
      champ.setSelectionRange(0, 0);
      champ.focus({ preventScroll: true });
      champ.scrollTop = 0;
    }
  }

  // -------------------------------------------------------------------------
  // Annotorious et loupe
  // -------------------------------------------------------------------------

  function versW3C(z) {
    return Z.versAffichage({
      "@context": "http://www.w3.org/ns/anno.jsonld",
      id: "#zone-" + z.id,
      type: "Annotation",
      body: [],
      target: {
        selector: {
          type: "FragmentSelector",
          conformsTo: "http://www.w3.org/TR/media-frags/",
          value: "xywh=pixel:" + [z.x, z.y, z.w, z.h].join(","),
        },
      },
    }, etat.f);
  }

  function idDeW3C(annotation) {
    const m = /^#zone-(\d+)$/.exec((annotation && annotation.id) || "");
    return m ? Number(m[1]) : null;
  }

  /** Cadre en pixels de référence depuis une cible Annotorious. */
  function cadreDe(cible) {
    const enReference = Z.versReference({ target: cible }, etat.f).target;
    const sel = Z.selecteurDe(enReference);
    if (!sel || sel.type !== "fragment") return null;
    const m = /^xywh=(?:pixel:)?([\d.]+),([\d.]+),([\d.]+),([\d.]+)$/.exec(sel.valeur);
    if (!m) return null;
    const v = m.slice(1).map(function (n) { return Math.round(parseFloat(n)); });
    const cadre = { x: v[0], y: v[1], w: v[2], h: v[3] };
    if (etat.reference) {
      cadre.largeur = etat.reference.largeur;
      cadre.hauteur = etat.reference.hauteur;
    }
    return cadre;
  }

  /** Redessine les zones ; la zone en cours se distingue. */
  function redessiner() {
    if (!etat.anno) return;
    etat.anno.setAnnotations(etat.zones.map(versW3C));
    if (!LECTURE) etat.anno.setDrawingEnabled(true);
  }

  function cadrerLoupe() {
    const z = zoneCourante();
    const conteneur = $("[data-loupe]");
    conteneur.classList.toggle("transcription-loupe-vide", !z);
    if (!z || !etat.loupe || !etat.loupePrete) return;
    const item = etat.loupe.world.getItemAt(0);
    if (!item) return;
    const marge = Math.max(z.w, z.h) * 0.04;
    const rect = item.imageToViewportRectangle(
      (z.x - marge) / etat.f, (z.y - marge) / etat.f,
      (z.w + 2 * marge) / etat.f, (z.h + 2 * marge) / etat.f
    );
    etat.loupe.viewport.fitBounds(rect, true);
  }

  function ouvrirLoupe(osd) {
    const item = osd.world.getItemAt(0);
    if (!item) return;
    etat.loupe = OpenSeadragon({
      element: $("[data-loupe]"),
      tileSources: item.source,
      prefixUrl: "/static/js/vendor/openseadragon/images/",
      showNavigationControl: false,
      gestureSettingsMouse: { clickToZoom: false },
      visibilityRatio: 0,
      maxZoomPixelRatio: 3,
      animationTime: 0.4,
    });
    etat.loupe.addHandler("open", function () {
      etat.loupePrete = true;
      cadrerLoupe();
    });
  }

  function brancherAnnotorious(osd) {
    const anno = OpenSeadragon.Annotorious(osd, {
      disableEditor: true,
      readOnly: LECTURE,
      drawOnSingleClick: false,
      formatter: function (annotation) {
        const z = zoneCourante();
        return z && idDeW3C(annotation) === z.id
          ? "zone-transcription zone-courante"
          : "zone-transcription";
      },
    });
    etat.anno = anno;
    if (LECTURE) return;
    anno.setDrawingTool("rect");
    anno.setDrawingEnabled(true);

    // Une forme tracée se lit dès sa création : sans éditeur ni corps,
    // Annotorious 2.7 l'abandonne au lieu de l'enregistrer (comme sur la
    // page « Tracer la zone »). Elle devient une zone, ou, après
    // « Retracer », le nouveau cadre de la zone en cours. Le serveur renvoie
    // les zones, redessinées.
    anno.on("createSelection", function (selection) {
      const cadre = cadreDe(selection.target);
      try { anno.cancelSelected(); } catch (_) { /* déjà annulée */ }
      const aRetracer = etat.retracer;
      armerRetracer(null);
      if (!cadre) redessiner();
      else if (aRetracer != null) retracerZone(aRetracer, cadre);
      else creerZone(cadre, false);
    });
    // Tracé permis, Annotorious 2.7 ne choisit pas une zone au clic (son
    // outil de tracé prend la souris, OpenSeadragon avale le `click`) ; ses
    // poignées, elles, échouent. Un appui relâché sur place, sur une forme
    // (qui porte l'identifiant de sa zone), la rend courante ; écouté à la
    // capture, avant eux.
    let appui = null;
    osd.element.addEventListener("pointerdown", function (e) {
      const forme = e.target.closest && e.target.closest(".a9s-annotation[data-id]");
      appui = forme
        ? { id: idDeW3C({ id: forme.getAttribute("data-id") }), x: e.clientX, y: e.clientY }
        : null;
    }, true);
    osd.element.addEventListener("pointerup", function (e) {
      const a = appui;
      appui = null;
      if (!a || a.id == null) return;
      if (Math.abs(e.clientX - a.x) > 4 || Math.abs(e.clientY - a.y) > 4) return;
      const i = indexDe(a.id);
      if (i >= 0 && i !== etat.courant) aller(i);
    }, true);
  }

  /** « Retracer » : le prochain rectangle tracé devient le cadre de la zone
   *  `id` (null : retour au tracé d'une zone neuve). */
  function armerRetracer(id) {
    etat.retracer = id;
    const bouton = $("[data-retracer]");
    if (bouton) {
      bouton.setAttribute("aria-pressed", id != null ? "true" : "false");
      bouton.textContent = id != null ? "Tracer le nouveau cadre…" : "Retracer";
    }
    ecran.classList.toggle("transcription-retracer", id != null);
  }

  document.addEventListener("visionneuse:pret", function (e) {
    if (!ecran.contains(e.target) || etat.osd) return;
    const d = e.detail || {};
    if (!d.osd) return;
    etat.osd = d.osd;
    etat.f = Z.facteur(d.osd, d.largeur_px);
    const contenu = d.osd.world.getItemAt(0).getContentSize();
    etat.reference = {
      largeur: d.largeur_px || Math.round(contenu.x * etat.f),
      hauteur: d.hauteur_px || Math.round(contenu.y * etat.f),
    };
    brancherAnnotorious(d.osd);
    ouvrirLoupe(d.osd);
    charger();
  });

  async function charger() {
    const r = await appeler("GET", API);
    if (!r.ok) {
      erreur(r.donnees.detail || "La page n'a pu être lue.");
      return;
    }
    appliquer(r.donnees);
    afficherZone();
  }

  // -------------------------------------------------------------------------
  // Écritures
  // -------------------------------------------------------------------------

  const MESSAGE_REMPLACER =
    "Cette page a déjà un texte. Tracer une zone de transcription le " +
    "remplacera par le texte des zones : continuer ?";

  async function creerZone(cadre, remplacer) {
    await vider();
    if (etat.conflit) { redessiner(); return; }
    // Première zone d'une page écrite : on demande avant d'envoyer (le
    // serveur refuse sinon, par un 409 que la console signalerait).
    const ecrite = etat.page && etat.page.texte && !etat.zones.length;
    if (ecrite && !remplacer) {
      if (!window.confirm(MESSAGE_REMPLACER)) { redessiner(); return; }
      remplacer = true;
    }
    const corps = Object.assign({}, cadre, { remplacer: remplacer });
    const r = await appeler("POST", API + "/zones", corps);
    if (r.statut === 409 && r.donnees.texte_a_remplacer) {
      if (window.confirm(r.donnees.detail)) return creerZone(cadre, true);
      redessiner();
      return;
    }
    if (!r.ok) {
      erreur(r.donnees.detail || "La zone n'a pu être créée.");
      redessiner();
      return;
    }
    erreur("");
    appliquer(r.donnees, r.donnees.zone_id);
    afficherZone();
  }

  async function retracerZone(id, cadre) {
    const z = etat.zones[indexDe(id)];
    if (!z) return;
    const r = await appeler("PUT", urlZone(id), Object.assign({}, cadre, { version: z.version }));
    if (r.statut === 409) {
      erreur(r.donnees.detail);
      if (r.donnees.etat) appliquer(r.donnees.etat);
      return;
    }
    if (!r.ok) {
      erreur(r.donnees.detail || "La zone n'a pu être retracée.");
      redessiner();
      return;
    }
    erreur("");
    const avant = champ.value;
    appliquer(r.donnees, id);
    // Une zone pré-remplie reprend le texte qu'elle couvre désormais.
    const apres = zoneCourante();
    if (apres && apres.id === id && apres.texte !== avant) champ.value = apres.texte || "";
    cadrerLoupe();
  }

  async function supprimerZone(id, demander) {
    const z = etat.zones[indexDe(id)];
    if (!z) return;
    if (demander && !window.confirm("Supprimer cette zone et son texte ?")) return;
    clearTimeout(etat.minuterie);
    etat.minuterie = null;
    const r = await appeler("DELETE", urlZone(id) + "?version=" + z.version);
    if (!r.ok) {
      erreur(r.donnees.detail || "La zone n'a pu être supprimée.");
      if (r.donnees.etat) appliquer(r.donnees.etat);
      return;
    }
    erreur("");
    appliquer(r.donnees);
    afficherZone();
  }

  async function deplacer(sens) {
    const z = zoneCourante();
    if (!z) return;
    await vider();
    if (etat.conflit) return;
    const r = await appeler("POST", urlZone(z.id) + "/deplacer", { sens: sens });
    if (!r.ok) {
      erreur(r.donnees.detail || "L'ordre n'a pu changer.");
      return;
    }
    appliquer(r.donnees, z.id);
    afficherZone();
  }

  /** Enregistre le texte de la zone `id` s'il diffère de l'enregistré. */
  async function envoyerTexte(id) {
    const z = etat.zones[indexDe(id)];
    const courante = zoneCourante();
    if (!z || !courante || courante.id !== id || etat.conflit) return;
    const texte = champ.value;
    if (texte === (z.texte || "")) { marquer("Enregistré"); return; }
    marquer("Enregistrement…");
    const r = await appeler("PUT", urlZone(id), { texte: texte, version: z.version });
    if (r.statut === 409) {
      ouvrirConflit(id, r.donnees);
      return;
    }
    if (!r.ok) {
      marquer("");
      erreur(r.donnees.detail || "Le texte n'a pu être enregistré.");
      return;
    }
    erreur("");
    appliquer(r.donnees, null, { texteSeul: true });
    marquer(champ.value === texte ? "Enregistré" : "Enregistrement…");
  }

  function enregistrer(id) {
    etat.envoi = etat.envoi.then(function () { return envoyerTexte(id); });
    return etat.envoi;
  }

  /** Envoie tout de suite une frappe en attente ; attend l'envoi en cours. */
  function vider() {
    if (etat.minuterie) {
      clearTimeout(etat.minuterie);
      etat.minuterie = null;
      const z = zoneCourante();
      if (z) return enregistrer(z.id);
    }
    return etat.envoi;
  }

  // -------------------------------------------------------------------------
  // Reconnaissance (lot 5 bis)
  // -------------------------------------------------------------------------

  const MESSAGE_RETOUCHEE =
    "Cette zone a été retouchée à la main : la reconnaissance ne remplace " +
    "pas un texte saisi. Videz-la pour la relancer.";

  /** La zone `z` est-elle en train d'être lue ? (La page entière : toutes.) */
  function enLecture(z) {
    const l = etat.lecture;
    return !!(l && z && (l.page || l.zone === z.id));
  }

  /** Boutons de lecture : inactifs pendant une lecture, sans zone, ou sur
   *  une page verrouillée (aucune passe ne l'écrit ; dit à côté). */
  function etatBoutonsLecture() {
    const zone = $("[data-reconnaitre]");
    const page = $("[data-reconnaitre-page]");
    const verrou = !!(etat.page && etat.page.verrouillee);
    if (zone) zone.disabled = !!etat.lecture || verrou || !zoneCourante();
    if (page) page.disabled = !!etat.lecture || verrou || !etat.zones.length;
    const el = $("[data-reconnaissance]");
    if (el && verrou && !etat.lecture) el.textContent = "Page verrouillée : pas de reconnaissance";
  }

  function commencerLecture(lecture, message) {
    etat.lecture = lecture;
    champ.readOnly = enLecture(zoneCourante());
    ecran.classList.add("transcription-lecture");
    $("[data-reconnaissance]").textContent = message;
    etatBoutonsLecture();
  }

  function finirLecture(message) {
    etat.lecture = null;
    champ.readOnly = false;
    ecran.classList.remove("transcription-lecture");
    $("[data-reconnaissance]").textContent = message || "";
    etatBoutonsLecture();
  }

  function corpsReference(corps) {
    if (etat.reference) {
      corps.largeur = etat.reference.largeur;
      corps.hauteur = etat.reference.hauteur;
    }
    return corps;
  }

  /** Après une lecture : l'état du serveur, la zone en cours inchangée ; sa
   *  saisie se rafraîchit si son texte a changé. */
  function appliquerLecture(donnees) {
    const ici = zoneCourante();
    const avant = ici ? ici.texte || "" : null;
    appliquer(donnees, ici ? ici.id : null);
    const apres = zoneCourante();
    if (apres && ici && apres.id === ici.id && (apres.texte || "") !== avant) afficherZone();
  }

  async function reconnaitreZone() {
    if (etat.lecture || etat.conflit || !zoneCourante()) return;
    await vider();
    const z = zoneCourante();
    if (etat.conflit || !z) return;
    // Une zone retouchée n'est pas relue (le serveur la refuse aussi, 409).
    if (z.texte && !z.generateur) {
      erreur(MESSAGE_RETOUCHEE);
      return;
    }
    commencerLecture({ zone: z.id }, "Lecture de la zone…");
    const r = await appeler("POST", urlZone(z.id) + "/reconnaitre", corpsReference({ version: z.version }));
    if (!r.ok) {
      finirLecture("");
      erreur(r.donnees.detail || "La zone n'a pu être lue.");
      if (r.donnees.etat) appliquerLecture(r.donnees.etat);
      return;
    }
    erreur("");
    appliquerLecture(r.donnees);
    const lue = r.donnees.zones.find(function (x) { return x.id === z.id; });
    finirLecture(lue && lue.texte ? "Zone lue" : "Aucun texte reconnu dans cette zone");
  }

  async function reconnaitrePage() {
    if (etat.lecture || etat.conflit || !etat.zones.length) return;
    await vider();
    if (etat.conflit) return;
    commencerLecture({ page: true }, "Lecture des zones vides…");
    const r = await appeler("POST", API + "/reconnaitre", corpsReference({}));
    if (!r.ok) {
      finirLecture("");
      erreur(r.donnees.detail || "Les zones n'ont pu être lues.");
      return;
    }
    erreur("");
    appliquerLecture(r.donnees);
    const d = r.donnees;
    finirLecture(
      !d.vides ? "Aucune zone vide sur cette page"
        : d.lues === d.vides ? (d.lues > 1 ? d.lues + " zones lues" : "Zone lue")
          : d.lues + " sur " + d.vides + " zones vides lues"
    );
  }

  // -------------------------------------------------------------------------
  // Conflit
  // -------------------------------------------------------------------------

  function ouvrirConflit(id, donnees) {
    etat.conflit = { id: id, etat: donnees.etat };
    marquer("En attente de votre choix");
    $("[data-conflit-message]").textContent = donnees.detail || "";
    $("[data-conflit]").hidden = false;
  }

  function fermerConflit() {
    etat.conflit = null;
    $("[data-conflit]").hidden = true;
  }

  $("[data-conflit-reprendre]").addEventListener("click", function () {
    const c = etat.conflit;
    fermerConflit();
    if (c && c.etat) appliquer(c.etat, c.id);
    afficherZone();
  });

  $("[data-conflit-garder]").addEventListener("click", function () {
    const c = etat.conflit;
    if (!c) return;
    const recente = c.etat && (c.etat.zones || []).find(function (z) { return z.id === c.id; });
    fermerConflit();
    const z = etat.zones[indexDe(c.id)];
    if (!recente || !z) {
      erreur("Cette zone a été supprimée ailleurs.");
      if (c.etat) appliquer(c.etat);
      afficherZone();
      return;
    }
    z.version = recente.version;
    z.texte = recente.texte;
    enregistrer(c.id);
  });

  // -------------------------------------------------------------------------
  // Navigation
  // -------------------------------------------------------------------------

  async function aller(i) {
    if (etat.conflit || i < 0 || i >= etat.zones.length) return;
    await vider();
    if (etat.conflit) return;
    etat.courant = i;
    afficherZone();
    armerRetracer(null);
    redessiner();
  }

  function suivante() {
    if (etat.courant >= etat.zones.length - 1) {
      marquer("Dernière zone de la page");
      return;
    }
    aller(etat.courant + 1);
  }

  function precedente() { aller(etat.courant - 1); }

  champ.addEventListener("input", function () {
    if (etat.conflit) { marquer("En attente de votre choix"); return; }
    const z = zoneCourante();
    if (!z) return;
    marquer("Enregistrement…");
    clearTimeout(etat.minuterie);
    etat.minuterie = setTimeout(function () {
      etat.minuterie = null;
      enregistrer(z.id);
    }, DELAI_FRAPPE);
  });

  champ.addEventListener("keydown", function (e) {
    // Pendant un conflit, `Tab` rend au clavier son rôle : atteindre le bandeau.
    if (e.key === "Tab" && etat.conflit) return;
    if ((e.key === "Enter" && (e.ctrlKey || e.metaKey)) || (e.key === "Tab" && !e.shiftKey)) {
      e.preventDefault();
      suivante();
    } else if (e.key === "Tab" && e.shiftKey) {
      e.preventDefault();
      precedente();
    }
  });

  /** Quitter (Échap, liens de la page) après l'enregistrement. */
  async function partir(url) {
    await vider();
    if (etat.conflit) return;
    window.location.href = url;
  }

  $(".transcription-saisie").addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    e.preventDefault();
    // « Retracer » armé : Échap le désarme d'abord.
    if (etat.retracer != null) { armerRetracer(null); return; }
    partir(RETOUR);
  });

  ecran.addEventListener("click", function (e) {
    const lien = e.target.closest("a[href]");
    if (!lien || !(etat.minuterie || etat.conflit)) return;
    e.preventDefault();
    partir(lien.href);
  });

  window.addEventListener("beforeunload", function (e) {
    if (etat.minuterie || etat.conflit) e.preventDefault();
  });

  function brancher(selecteur, action) {
    const b = $(selecteur);
    if (b) b.addEventListener("click", action);
  }
  brancher("[data-suivante]", suivante);
  brancher("[data-precedente]", precedente);
  brancher("[data-retracer]", function () {
    const z = zoneCourante();
    armerRetracer(z && etat.retracer == null ? z.id : null);
  });
  brancher("[data-monter]", function () { deplacer(-1); });
  brancher("[data-descendre]", function () { deplacer(1); });
  brancher("[data-reconnaitre]", reconnaitreZone);
  brancher("[data-reconnaitre-page]", reconnaitrePage);
  brancher("[data-supprimer]", function () {
    const z = zoneCourante();
    if (z) supprimerZone(z.id, true);
  });
})();
