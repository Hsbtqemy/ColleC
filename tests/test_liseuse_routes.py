"""Tests de la liseuse consultation (Lot 1 V0.9.x).

Couvre :
- Route `/lire/<fonds>/<cote>` : rendu HTML 200 + layout 3 colonnes
- Partial visionneuse `/lire/<fonds>/<cote>/visionneuse/<id>` : 200
- Bouton « Mode consultation » du header sur item/collection/fonds
- Sur la liseuse : chip « Mode consultation actif »
- Navigation pages (← Page / Page →) via boutons HTMX
- Navigation items (← Item / Item →) via liens reload
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base
from archives_tool.models import Fichier, Item

#: Le comportement de la visionneuse PDF vit dans ce module (REF-3 : plus de
#: script en ligne) ; les tests de la page vérifient qu'il est chargé, ceux
#: du comportement lisent le module.
MODULE_PDF = (
    Path(__file__).resolve().parents[1]
    / "src/archives_tool/web/static/js/visionneuse_pdf.js"
).read_text(encoding="utf-8")


@pytest.fixture
def base_demo_path(tmp_path: Path) -> Path:
    chemin = tmp_path / "demo.db"
    peupler_base(chemin)
    return chemin


@pytest.fixture
def client_demo(base_demo_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ARCHIVES_DB", str(base_demo_path))
    return TestClient(app)


@pytest.fixture
def db_demo_factory(base_demo_path: Path):
    engine = creer_engine(base_demo_path)
    try:
        yield creer_session_factory(engine)
    finally:
        engine.dispose()


def test_liseuse_route_rend_200(client_demo: TestClient) -> None:
    """GET /lire/<fonds>/<cote> renvoie 200 et le template liseuse
    avec les 3 zones reconnaissables."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Bandeau liseuse : chip Consultation distinctive
    assert "Consultation" in response.text
    # Layout 3 colonnes : meta gauche, visionneuse au centre, vignettes
    assert "zone-meta-liseuse" in response.text
    assert "zone-visionneuse" in response.text
    assert "zone-vignettes-liseuse" in response.text
    # Le bouton « Cataloguer » du bandeau (retour édition)
    assert "Cataloguer" in response.text


def test_liseuse_route_chip_mode_actif_dans_header(
    client_demo: TestClient,
) -> None:
    """Sur la liseuse, le header affiche le chip distinctif
    « Mode consultation actif » au lieu du bouton bascule classique."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    assert "Mode consultation actif" in response.text


def test_liseuse_route_404_si_cote_inconnue(client_demo: TestClient) -> None:
    response = client_demo.get("/lire/HK/HK-NOPE")
    assert response.status_code == 404


def test_liseuse_route_404_si_fonds_inconnu(client_demo: TestClient) -> None:
    response = client_demo.get("/lire/NOPE/HK-001")
    assert response.status_code == 404


def test_liseuse_route_position_clampee(client_demo: TestClient) -> None:
    """`?fichier=N` trop grand est clampé sur le dernier fichier (idem
    page item édition). Pas de crash."""
    response = client_demo.get("/lire/HK/HK-001?fichier=999")
    assert response.status_code == 200


def test_partial_visionneuse_rend_200(client_demo: TestClient, db_demo_factory) -> None:
    """GET /lire/<fonds>/<cote>/visionneuse/<id> renvoie le HTML d'une
    visionneuse pour swap HTMX (sans le chrome page complet)."""
    with db_demo_factory() as db:
        f = db.scalar(
            select(Fichier)
            .join(Item, Item.id == Fichier.item_id)
            .where(Item.cote == "HK-001")
            .limit(1)
        )
        fid = f.id

    response = client_demo.get(f"/lire/HK/HK-001/visionneuse/{fid}")
    assert response.status_code == 200
    # Pas de chrome complet : pas de <html>, juste le composant
    assert "<html" not in response.text.lower()
    # Le composant visionneuse_osd produit un .visionneuse-osd ou un
    # fallback message — l'un ou l'autre doit être présent.
    assert (
        "visionneuse-osd" in response.text or "Aucun aperçu disponible" in response.text
    )


def test_partial_visionneuse_contient_les_3_fragments_oob(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Le partial renvoie 3 fragments simultanés (Lot 1 fix bug
    navigation après 1er clic) :
    - cible principale (visionneuse, sans wrapper OOB)
    - out-of-band #bandeau-liseuse (boutons Page rafraîchis)
    - out-of-band #liste-vignettes-liseuse (highlight déplacé)

    Sans ces 3 swaps, les boutons Page restent figés après le 1er
    clic et la navigation ne fonctionne plus."""
    with db_demo_factory() as db:
        f = db.scalar(
            select(Fichier)
            .join(Item, Item.id == Fichier.item_id)
            .where(Item.cote == "HK-001")
            .limit(1)
        )
        fid = f.id

    response = client_demo.get(f"/lire/HK/HK-001/visionneuse/{fid}")
    assert response.status_code == 200
    # OOB swap pour le bandeau (boutons Page à jour pour le nouveau fichier).
    assert 'hx-swap-oob="outerHTML:#bandeau-liseuse"' in response.text
    # OOB swap pour la liste vignettes (highlight `est_courant` à jour).
    assert 'id="liste-vignettes-liseuse"' in response.text
    assert 'hx-swap-oob="true"' in response.text
    # Cible principale : visionneuse OU fallback "Aucun aperçu" (HK demo).
    assert (
        "visionneuse-osd" in response.text or "Aucun aperçu disponible" in response.text
    )


# ---------------------------------------------------------------------------
# Annotations IIIF en lecture seule sur la liseuse (chantier #2 petites portees)
# ---------------------------------------------------------------------------


def test_liseuse_wrapper_visionneuse_porte_lecture_seule(
    client_demo: TestClient,
) -> None:
    """Le wrapper `visionneuse-<id>` rendu par la liseuse porte
    `data-annotations-lecture-seule="1"`. Cet attribut est lu par
    `annotations_osd.js` pour greffer Annotorious en mode lecture seule
    (pas de handlers create/update/delete attachés).

    cf. `annotations-image-future.md` *Coexistence PDF.js / OSD dans la
    liseuse* : catalogage = édition, consultation = lecture pure."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Le wrapper visionneuse OSD doit etre present (demo HK a apercu_chemin).
    assert "visionneuse-osd" in response.text
    assert 'data-annotations-lecture-seule="1"' in response.text


def test_liseuse_charge_vendors_annotations(client_demo: TestClient) -> None:
    """La liseuse charge les vendors Annotorious + le script de wiring.
    Indépendamment de `est_lecture_seule()` (instance), car la lecture
    seule des annotations est portée par l'attribut data, pas par le
    skip vendor."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    assert "openseadragon-annotorious.min.js" in response.text
    assert "annotations_osd.js" in response.text


def test_page_catalogage_wrapper_visionneuse_NE_porte_PAS_lecture_seule(
    client_demo: TestClient,
) -> None:
    """Sur la page catalogage `/item/<cote>/visionneuse`, le wrapper NE
    porte PAS l'attribut `data-annotations-lecture-seule` — Annotorious
    s'y greffe en mode édition avec bouton « Annoter » et handlers
    create/update/delete attachés. Contraste avec la liseuse."""
    response = client_demo.get("/item/HK-001/visionneuse?fonds=HK")
    assert response.status_code == 200
    assert "visionneuse-osd" in response.text
    # L'attribut est ABSENT (la macro `visionneuse_osd` est appelée sans
    # `lecture_seule=True` côté catalogage).
    assert "data-annotations-lecture-seule" not in response.text


def test_liseuse_item_sans_fichier_rend_sans_crash(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Edge case : un item sans aucun Fichier doit rendre la liseuse
    proprement (visionneuse vide, panneau "Aucun fichier rattaché",
    boutons Page disabled, pas de crash 500)."""
    from archives_tool.api.services.fonds import (
        FormulaireFonds,
        creer_fonds,
    )
    from archives_tool.api.services.items import (
        FormulaireItem,
        creer_item,
    )

    # Crée un fonds + item sans Fichier dans la base demo.
    with db_demo_factory() as db:
        creer_fonds(db, FormulaireFonds(cote="VIDE", titre="Vide"))
        from archives_tool.api.services.fonds import lire_fonds_par_cote

        fonds_vide = lire_fonds_par_cote(db, "VIDE")
        creer_item(
            db,
            FormulaireItem(
                cote="VIDE-001",
                titre="Item vide",
                fonds_id=fonds_vide.id,
            ),
        )

    response = client_demo.get("/lire/VIDE/VIDE-001")
    assert response.status_code == 200
    # Le panneau vignettes affiche le message "Aucun fichier rattaché".
    assert "Aucun fichier rattaché" in response.text
    # Le bandeau affiche "Page 1 / 0" — le compteur reste cohérent.
    assert "Page" in response.text


def test_partial_visionneuse_404_si_fichier_autre_item(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Anti-confused-deputy : un fichier appartenant à un autre item
    renvoie 404, même si l'ID existe."""
    with db_demo_factory() as db:
        # Récupère un fichier d'un AUTRE item que HK-001
        autre = db.scalar(
            select(Fichier)
            .join(Item, Item.id == Fichier.item_id)
            .where(Item.cote != "HK-001")
            .limit(1)
        )
        autre_id = autre.id

    response = client_demo.get(f"/lire/HK/HK-001/visionneuse/{autre_id}")
    assert response.status_code == 404


def test_page_item_affiche_bouton_mode_consultation(
    client_demo: TestClient,
) -> None:
    """Bouton « Mode consultation » du header présent sur la page
    item édition avec l'URL pointant vers la liseuse."""
    response = client_demo.get("/item/HK-001?fonds=HK")
    assert response.status_code == 200
    assert "Mode consultation" in response.text
    assert 'href="/lire/HK/HK-001"' in response.text


def test_page_fonds_affiche_bouton_mode_consultation(
    client_demo: TestClient,
) -> None:
    """Bouton « Mode consultation » du header présent sur la page
    fonds avec l'URL pointant sur le 1er item alphabétique."""
    response = client_demo.get("/fonds/HK")
    assert response.status_code == 200
    assert "Mode consultation" in response.text
    # Pointe vers /lire/HK/<premier item alphabétique>
    assert 'href="/lire/HK/HK-' in response.text


def test_page_collection_miroir_affiche_bouton_mode_consultation(
    client_demo: TestClient,
) -> None:
    """Bouton « Mode consultation » sur la page collection miroir."""
    response = client_demo.get("/collection/HK?fonds=HK")
    assert response.status_code == 200
    assert "Mode consultation" in response.text
    assert 'href="/lire/HK/HK-' in response.text


def test_liseuse_panneau_vignettes_utilise_hx_get(
    client_demo: TestClient,
) -> None:
    """Les vignettes du panneau droite utilisent `hx-get` vers le
    partial visionneuse au lieu d'un href reload (validation du
    mode_consultation=True dans `liste_vignettes`)."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Au moins une vignette pointe vers le partial visionneuse
    assert "/lire/HK/HK-001/visionneuse/" in response.text
    assert 'hx-target="#zone-visionneuse"' in response.text


def test_liseuse_vignette_placeholder_couleur_pdf(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Le placeholder de vignette du PDF est colore par categorie
    (data-categorie, couleur dans collec.css). Avant Lot 2 polish, tous
    les non-images avaient le meme placeholder gris peu lisible."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_pdf = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="thumb-test.pdf",
            ordre=95,
            # TRA-1 : un PDF est un `document`, hors des vignettes de la
            # liseuse ; rangé en page ici pour tester son placeholder.
            role="page",
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/jklm",
        )
        db.add(f_pdf)
        db.commit()
        fid = f_pdf.id

    try:
        response = client_demo.get("/lire/HK/HK-001?fichier=95")
        assert response.status_code == 200
        # Catégorie PDF dans le panneau vignettes (couleur : collec.css)
        assert 'data-categorie="pdf"' in response.text
        # Label PDF en majuscules
        assert ">PDF</div>" in response.text or "PDF\n" in response.text
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_pdf_mode_scroll_continu(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Lot 4 V0.9.x : le viewer PDF est en mode scroll continu —
    toutes les pages rendues en succession verticale via lazy
    IntersectionObserver. Pas de mode « 1 page à la fois » (qui
    était le Lot 2 initial).

    Marqueurs structurels du mode scroll : `visionneuse-pdf-scroll`
    (conteneur scrollable), `visionneuse-pdf-pages-container`
    (parent des wrappers), `IntersectionObserver` (lazy render +
    compteur actif), `recreerPages` (création N wrappers au load)."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_pdf = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="scroll-test.pdf",
            ordre=94,
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/scroll",
        )
        db.add(f_pdf)
        db.commit()
        fid = f_pdf.id

    try:
        response = client_demo.get(f"/lire/HK/HK-001?autre={fid}")
        assert response.status_code == 200
        # Conteneur scrollable + parent des wrappers
        assert "visionneuse-pdf-scroll" in response.text
        assert "visionneuse-pdf-pages-container" in response.text
        assert "js/visionneuse_pdf.js" in response.text
        # IntersectionObserver pour lazy render + compteur visible
        assert "IntersectionObserver" in MODULE_PDF
        # Resize listener avec debounce 300ms (auto-réajustement largeur)
        assert 'addEventListener("resize"' in MODULE_PDF
        # Hauteur estimée des wrappers pour éviter le scroll qui saute
        assert "hauteurEstimee" in MODULE_PDF
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_pdf_inclut_wasm_url_et_text_layer(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Lot 2 V0.9.x : le composant PDF doit servir 2 éléments
    critiques pour que les fac-similés Nakala s'affichent correctement :
    - `wasmUrl: "/static/js/vendor/pdfjs/wasm/"` (sinon JP2 = OCR seul,
      pas d'image)
    - couche text layer pour sélection + Ctrl+F
    Régression test : sans ces éléments, l'UX se dégrade silencieusement
    (pas de crash, mais lecture devient impossible)."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_pdf = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="check.pdf",
            ordre=96,
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/jp2",
        )
        db.add(f_pdf)
        db.commit()
        fid = f_pdf.id

    try:
        response = client_demo.get("/lire/HK/HK-001?fichier=96")
        assert response.status_code == 200
        # wasmUrl indispensable pour décoder JP2 (cas typique Nakala).
        assert 'wasmUrl: "/static/js/vendor/pdfjs/wasm/"' in MODULE_PDF
        # Text layer : div créé par le module, styles dans collec.css,
        # appel TextLayer API
        assert "visionneuse-pdf-textlayer" in MODULE_PDF
        feuille = client_demo.get("/static/css/collec.css").text
        assert ".visionneuse-pdf-textlayer span" in feuille
        assert "new pdfjsLib.TextLayer" in MODULE_PDF
        # Worker setup
        assert "pdf.worker.min.mjs" in MODULE_PDF
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_dispatcher_pdf_charge_pdfjs(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Lot 2 V0.9.x : un Fichier .pdf déclenche le viewer PDF.js
    embarqué (canvas + controls + script import dynamique) au lieu
    du fallback HTML « Aucun aperçu disponible »."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_pdf = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="numero.pdf",
            ordre=99,
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/abc",
        )
        db.add(f_pdf)
        db.commit()
        fid = f_pdf.id

    try:
        response = client_demo.get(f"/lire/HK/HK-001?autre={fid}")
        assert response.status_code == 200
        # Marqueurs du composant visionneuse_pdf
        assert 'class="visionneuse-pdf"' in response.text
        assert "visionneuse-pdf-controls" in response.text
        # PDF.js est importé par le module (plus de script en ligne, REF-3).
        assert "js/visionneuse_pdf.js" in response.text
        # Le href Télécharger pointe sur Nakala data (pas la route locale)
        assert "https://api.nakala.fr/data/10.1/x/abc" in response.text
        # On ne doit PAS voir le fallback "Aucun aperçu"
        assert "Aucun aperçu disponible" not in response.text
        # Contrôles enrichis V0.9.7 : zoom +/-, input page, rotation
        # (cf. demande utilisateur post-tests β). Le texte est dans
        # l'attribut title pour les boutons sans label visible.
        assert 'data-action="zoom-in"' in response.text
        assert 'data-action="zoom-out"' in response.text
        assert 'data-action="rotate"' in response.text
        assert "data-page-input" in response.text
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_dispatcher_xlsx_tombe_en_fallback(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Lot 2 V0.9.x : un Fichier .xlsx tombe en fallback HTML
    (« Aucun aperçu disponible »). Pas crash, juste pas de viewer."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_xlsx = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="tableur.xlsx",
            ordre=98,
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/def",
        )
        db.add(f_xlsx)
        db.commit()
        fid = f_xlsx.id

    try:
        response = client_demo.get(f"/lire/HK/HK-001?autre={fid}")
        assert response.status_code == 200
        # Fallback message visible (texte exact dispatcher)
        assert "Aucun aperçu disponible pour ce type" in response.text
        assert ".xlsx" in response.text
        # Pas de visionneuse PDF ni OSD
        assert "visionneuse-pdf-canvas" not in response.text
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_partial_pdf_renvoie_pdfjs(
    client_demo: TestClient, db_demo_factory
) -> None:
    """Le partial HTMX renvoie aussi du PDF.js pour un Fichier .pdf
    (cohérent avec la page complète — le dispatcher est partagé)."""
    from archives_tool.models import Fichier, Item

    with db_demo_factory() as db:
        item = db.scalar(select(Item).where(Item.cote == "HK-001").limit(1))
        f_pdf = Fichier(
            item_id=item.id,
            racine=None,
            chemin_relatif=None,
            nom_fichier="doc.pdf",
            ordre=97,
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/ghi",
        )
        db.add(f_pdf)
        db.commit()
        fid = f_pdf.id

    try:
        response = client_demo.get(f"/lire/HK/HK-001/visionneuse/{fid}")
        assert response.status_code == 200
        assert "visionneuse-pdf" in response.text
        # Le partial doit toujours contenir les 3 fragments OOB
        assert 'hx-swap-oob="outerHTML:#bandeau-liseuse"' in response.text
    finally:
        with db_demo_factory() as db:
            obj = db.get(Fichier, fid)
            if obj is not None:
                db.delete(obj)
                db.commit()


def test_liseuse_charge_script_clavier(client_demo: TestClient) -> None:
    """Lot 3 V0.9.x : la page liseuse charge `js/liseuse.js` qui pose
    le listener clavier global ← → Esc."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    assert "js/liseuse.js" in response.text


def test_liseuse_affiche_raccourcis_clavier_discoverable(
    client_demo: TestClient,
) -> None:
    """Lot 3 V0.9.x : pied de page liseuse mentionne les raccourcis
    (← → page · Esc retour catalogage) avec <kbd> stylés. Sert à
    signaler que le clavier est utilisable et lequel utiliser."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Les 3 raccourcis principaux mentionnés dans le footer
    assert "<kbd" in response.text
    assert "Esc" in response.text
    assert "retour catalogage" in response.text


def test_liseuse_loading_state_classe_en_chargement(
    client_demo: TestClient,
) -> None:
    """Lot 3 V0.9.x : la zone visionneuse est dimmée pendant les
    swaps HTMX via la classe `.en-chargement` toggleée par
    `liseuse.js` sur les events `htmx:beforeRequest`/`afterSwap`.
    Approche JS (vs hx-indicator) car le bandeau est hors de
    .layout-liseuse — l'indicator inherited ne couvrait pas les
    boutons Page."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Le JS qui toggle la classe est chargé
    assert "js/liseuse.js" in response.text
    # La règle du loading state est dans la feuille de style
    feuille = client_demo.get("/static/css/collec.css")
    assert "#zone-visionneuse.en-chargement" in feuille.text


def test_liseuse_bandeau_navigation_page_separee_de_item(
    client_demo: TestClient,
) -> None:
    """Le bandeau liseuse expose 2 zones de navigation distinctes :
    `Page` (fichiers de l'item courant) et `Item` (items du fonds).
    Résout la friction principale décrite par l'utilisateur."""
    response = client_demo.get("/lire/HK/HK-001")
    assert response.status_code == 200
    # Labels distincts dans le bandeau
    assert "Navigation pages" in response.text
    assert "Navigation items" in response.text
