"""Édition en ligne : routes item, collection et fonds (contrat REF-3).

Le contrat commun (module `api/routes/inline_edit.py`) : éditeur rendu
serveur (GET …/editer), valeur en lecture (GET …/champ/<cle>), POST qui
renvoie la valeur rendue par la macro de la page, 422 avec l'éditeur, 409
avec un fragment de conflit, 403 hors whitelist, aucune écriture si la
valeur est inchangée. Le détail du cartouche item (échanges hors cible,
badge d'état) est dans `test_inline_edit_htmx.py`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base
from archives_tool.models import Collection, Fonds, Item, TypeCollection


@pytest.fixture
def base_demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return db


@pytest.fixture
def lecture_seule(
    base_demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "test", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))


def _lire(db_path: Path, requete):
    engine = creer_engine(db_path)
    with creer_session_factory(engine)() as s:
        obj = s.scalar(requete)
        s.expunge(obj)
    engine.dispose()
    return obj


def _item(db_path: Path, cote: str = "HK-001") -> Item:
    return _lire(db_path, select(Item).where(Item.cote == cote))


def _miroir(db_path: Path, cote: str = "HK") -> Collection:
    return _lire(
        db_path,
        select(Collection).where(
            Collection.cote == cote,
            Collection.type_collection == TypeCollection.MIROIR.value,
        ),
    )


def _fonds(db_path: Path, cote: str = "HK") -> Fonds:
    return _lire(db_path, select(Fonds).where(Fonds.cote == cote))


# ---------------------------------------------------------------------------
# Item (cartouche)
# ---------------------------------------------------------------------------


def test_item_succes_persiste_et_rend_la_zone(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": str(v), "valeur": "Nouveau titre inline"},
    )
    assert resp.status_code == 200
    assert "Nouveau titre inline" in resp.text
    assert 'hx-get="/item/HK-001/champ/titre/editer?fonds=HK"' in resp.text
    item = _item(base_demo)
    assert item.titre == "Nouveau titre inline"
    assert item.version == v + 1


def test_item_version_perimee_409(base_demo: Path) -> None:
    client = TestClient(app)
    v = _item(base_demo).version
    r1 = client.post(
        "/item/HK-001/champ/titre?fonds=HK", data={"version": str(v), "valeur": "A"}
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/item/HK-001/champ/titre?fonds=HK", data={"version": str(v), "valeur": "B"}
    )
    assert r2.status_code == 409
    assert "Conflit : l&#39;item" in r2.text
    assert "Recharger" in r2.text


def test_item_champ_hors_whitelist_403(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/cote?fonds=HK", data={"version": str(v), "valeur": "X"}
    )
    assert resp.status_code == 403


def test_item_etat_catalogage_libelle_humain(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/etat_catalogage?fonds=HK",
        data={"version": str(v), "valeur": "verifie"},
    )
    assert resp.status_code == 200
    assert "vérifié" in resp.text


def test_item_date_imprecise_preserve_l_annee(base_demo: Path) -> None:
    """Date imprécise : l'année existante est préservée, et la cellule
    année renvoyée hors cible montre la valeur réellement stockée."""
    client = TestClient(app)
    v = _item(base_demo).version
    client.post(
        "/item/HK-001/champ/date?fonds=HK",
        data={"version": str(v), "valeur": "1962-04"},
    )
    v = _item(base_demo).version
    resp = client.post(
        "/item/HK-001/champ/date?fonds=HK",
        data={"version": str(v), "valeur": "vers 1980"},
    )
    assert resp.status_code == 200
    hors_cible = resp.text[resp.text.index('id="valeur-annee"') :]
    assert "1962" in hors_cible
    item = _item(base_demo)
    assert item.annee == 1962
    assert item.date == "vers 1980"


def test_item_autre_champ_sans_annee_hors_cible(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/titre?fonds=HK", data={"version": str(v), "valeur": "X"}
    )
    assert resp.status_code == 200
    assert "valeur-annee" not in resp.text
    assert "hx-swap-oob" not in resp.text


@pytest.mark.parametrize(
    "url",
    ["/item/N_EXISTE_PAS/champ/titre?fonds=HK", "/item/HK-001/champ/titre?fonds=NOPE"],
)
def test_item_ou_fonds_inexistant_404(base_demo: Path, url: str) -> None:
    resp = TestClient(app).post(url, data={"version": "1", "valeur": "X"})
    assert resp.status_code == 404


def test_item_chaine_vide_efface(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/description?fonds=HK",
        data={"version": str(v), "valeur": ""},
    )
    assert resp.status_code == 200
    assert "non renseigné" in resp.text
    assert not _item(base_demo).description


def test_item_vocabulaire_libelle_puis_select_preselectionne(base_demo: Path) -> None:
    """Une langue enregistrée s'affiche par son libellé, et l'éditeur
    rouvert présélectionne le code (plus de `data-edit-raw` côté page)."""
    client = TestClient(app)
    v = _item(base_demo).version
    resp = client.post(
        "/item/HK-001/champ/langue?fonds=HK", data={"version": str(v), "valeur": "fra"}
    )
    assert resp.status_code == 200
    assert "Français" in resp.text
    assert "data-edit-raw" not in resp.text
    editeur = client.get("/item/HK-001/champ/langue/editer?fonds=HK")
    assert '<option value="fra" selected>' in editeur.text


def test_item_type_coar_editeur_select(base_demo: Path) -> None:
    resp = TestClient(app).get("/item/HK-001/champ/type_coar/editer?fonds=HK")
    assert resp.status_code == 200
    assert "<select" in resp.text


def test_whitelist_inline_aligne_sur_cartouche(base_demo: Path) -> None:
    """Garde-fou anti-drift : chaque champ rendu éditable par le cartouche
    est accepté par la route POST (sinon : zone éditable, puis 403)."""
    from archives_tool.api.services.pages.champs_editables import (
        CHAMPS_ITEM_EDITABLES_INLINE,
    )
    from archives_tool.api.services.pages.item import composer_metadonnees_par_section

    engine = creer_engine(base_demo)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        sections = composer_metadonnees_par_section(item, [])
    engine.dispose()
    editables = {c.cle for champs in sections.values() for c in champs if c.editable}
    assert editables <= CHAMPS_ITEM_EDITABLES_INLINE, (
        editables - CHAMPS_ITEM_EDITABLES_INLINE
    )


def test_annee_rendue_non_editable(base_demo: Path) -> None:
    """`annee` est dérivée de `date` : présente dans le cartouche (cible
    de l'échange hors cible) mais jamais éditable."""
    from archives_tool.api.services.pages.item import composer_metadonnees_par_section

    resp = TestClient(app).get("/item/HK-001?fonds=HK")
    assert 'data-edit-field="annee"' in resp.text
    assert "/champ/annee/editer" not in resp.text
    engine = creer_engine(base_demo)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        sections = composer_metadonnees_par_section(item, [])
    engine.dispose()
    annee = next(c for cs in sections.values() for c in cs if c.cle == "annee")
    assert annee.editable is False


@pytest.mark.parametrize(
    "url", ["/item/HK-001?fonds=HK", "/item/HK-001/visionneuse?fonds=HK"]
)
def test_pages_item_sans_contexte_js(base_demo: Path, url: str) -> None:
    """Plus de `<meta item-context>` ni d'`inline_edit.js` : seul l'îlot
    clavier/focus est chargé (avec suffixe anti-cache)."""
    resp = TestClient(app).get(url)
    assert resp.status_code == 200, url
    assert 'name="item-context"' not in resp.text
    assert "inline_edit.js" not in resp.text
    assert "inline_edit_htmx.js?v=" in resp.text
    assert 'hx-get="/item/HK-001/champ/titre/editer?fonds=HK"' in resp.text


# ---------------------------------------------------------------------------
# Collection (bandeau titre / description / phase, DOI de la synthèse)
# ---------------------------------------------------------------------------

COL = "/collection/HK/champ"


def test_collection_editeur_rendu_serveur(base_demo: Path) -> None:
    v = _miroir(base_demo).version
    resp = TestClient(app).get(f"{COL}/titre/editer?fonds=HK")
    assert resp.status_code == 200
    assert "data-inline-editeur" in resp.text
    assert f'name="version" value="{v}"' in resp.text
    assert f'hx-post="{COL}/titre?fonds=HK"' in resp.text


def test_collection_description_editeur_multiligne(base_demo: Path) -> None:
    resp = TestClient(app).get(f"{COL}/description/editer?fonds=HK")
    assert "<textarea" in resp.text


def test_collection_titre_succes(base_demo: Path) -> None:
    v = _miroir(base_demo).version
    resp = TestClient(app).post(
        f"{COL}/titre?fonds=HK",
        data={"version": str(v), "valeur": "Nouveau titre miroir HK"},
    )
    assert resp.status_code == 200
    assert "Nouveau titre miroir HK" in resp.text
    assert f'hx-get="{COL}/titre/editer?fonds=HK"' in resp.text
    col = _miroir(base_demo)
    assert col.titre == "Nouveau titre miroir HK"
    assert col.version == v + 1


def test_collection_valeur_inchangee_n_ecrit_rien(base_demo: Path) -> None:
    col = _miroir(base_demo)
    resp = TestClient(app).post(
        f"{COL}/titre?fonds=HK", data={"version": str(col.version), "valeur": col.titre}
    )
    assert resp.status_code == 200
    assert _miroir(base_demo).version == col.version


def test_collection_phase_select_et_libelle(base_demo: Path) -> None:
    client = TestClient(app)
    editeur = client.get(f"{COL}/phase/editer?fonds=HK")
    assert "<select" in editeur.text
    v = _miroir(base_demo).version
    resp = client.post(
        f"{COL}/phase?fonds=HK", data={"version": str(v), "valeur": "revision"}
    )
    assert resp.status_code == 200
    assert "révision" in resp.text  # libellé humain, via la macro de la page
    editeur = client.get(f"{COL}/phase/editer?fonds=HK")
    assert '<option value="revision" selected>' in editeur.text


def test_collection_titre_vide_422_avec_l_editeur(base_demo: Path) -> None:
    v = _miroir(base_demo).version
    resp = TestClient(app).post(
        f"{COL}/titre?fonds=HK", data={"version": str(v), "valeur": ""}
    )
    assert resp.status_code == 422
    assert "data-inline-editeur" in resp.text
    assert 'role="alert"' in resp.text
    assert _miroir(base_demo).version == v


def test_collection_conflit_409(base_demo: Path) -> None:
    v = _miroir(base_demo).version
    resp = TestClient(app).post(
        f"{COL}/titre?fonds=HK", data={"version": str(v - 99), "valeur": "X"}
    )
    assert resp.status_code == 409
    assert "Conflit : la collection" in resp.text


def test_collection_champ_hors_whitelist_403(base_demo: Path) -> None:
    client = TestClient(app)
    v = _miroir(base_demo).version
    resp = client.post(f"{COL}/cote?fonds=HK", data={"version": str(v), "valeur": "P"})
    assert resp.status_code == 403
    assert client.get(f"{COL}/cote/editer?fonds=HK").status_code == 403


def test_collection_lecture_annuler(base_demo: Path) -> None:
    resp = TestClient(app).get(f"{COL}/titre?fonds=HK")
    assert resp.status_code == 200
    assert _miroir(base_demo).titre in resp.text
    assert f'hx-get="{COL}/titre/editer?fonds=HK"' in resp.text


def test_collection_doi_nakala_succes(base_demo: Path) -> None:
    v = _miroir(base_demo).version
    doi = "10.34847/nkl.test123"
    resp = TestClient(app).post(
        f"{COL}/doi_nakala?fonds=HK", data={"version": str(v), "valeur": doi}
    )
    assert resp.status_code == 200
    assert doi in resp.text
    assert _miroir(base_demo).doi_nakala == doi


def test_collection_tous_les_champs_whitelistes_s_enregistrent(
    base_demo: Path,
) -> None:
    """Garde-fou : un champ de la whitelist doit pouvoir s'enregistrer
    (pas de 500 si le formulaire de service ne le connaît pas)."""
    from archives_tool.api.services.pages.champs_editables import (
        CHAMPS_COLLECTION_EDITABLES_INLINE,
    )

    client = TestClient(app, raise_server_exceptions=False)
    for field in sorted(CHAMPS_COLLECTION_EDITABLES_INLINE - {"phase"}):
        # "2001" : valeur acceptable pour un texte, un DOI comme une date.
        v = _miroir(base_demo).version
        resp = client.post(
            f"{COL}/{field}?fonds=HK", data={"version": str(v), "valeur": "2001"}
        )
        assert resp.status_code in (200, 422), (field, resp.status_code)


def test_page_collection_zones_editables(base_demo: Path) -> None:
    resp = TestClient(app).get("/collection/HK?fonds=HK")
    assert resp.status_code == 200
    for field in (
        "titre",
        "description",
        "phase",
        "doi_nakala",
    ):
        assert f'hx-get="{COL}/{field}/editer?fonds=HK"' in resp.text, field
    assert 'name="entity-context"' not in resp.text
    assert "inline_edit.js" not in resp.text
    assert "inline_edit_htmx.js?v=" in resp.text
    # Le DOI vit dans la synthèse, pas dans le bandeau.
    idx_synthese = resp.text.find("Synthèse")
    assert -1 < idx_synthese < resp.text.find("DOI Nakala")


def test_page_collection_lecture_seule_sans_editeur(
    base_demo: Path, lecture_seule: None
) -> None:
    client = TestClient(app)
    page = client.get("/collection/HK?fonds=HK")
    assert page.status_code == 200
    assert "/champ/titre/editer" not in page.text
    assert "zone-editable" not in page.text
    assert 'data-edit-field="titre"' in page.text  # la valeur reste affichée
    assert client.get(f"{COL}/titre/editer?fonds=HK").status_code == 423


# ---------------------------------------------------------------------------
# Fonds (bandeau titre / description, identifiants de la synthèse)
# ---------------------------------------------------------------------------

FON = "/fonds/HK/champ"


def test_fonds_titre_succes(base_demo: Path) -> None:
    v = _fonds(base_demo).version
    resp = TestClient(app).post(
        f"{FON}/titre", data={"version": str(v), "valeur": "Hara-Kiri (édité inline)"}
    )
    assert resp.status_code == 200
    assert "Hara-Kiri (édité inline)" in resp.text
    assert f'hx-get="{FON}/titre/editer"' in resp.text
    fonds = _fonds(base_demo)
    assert fonds.titre == "Hara-Kiri (édité inline)"
    assert fonds.version == v + 1


def test_fonds_date_debut_succes(base_demo: Path) -> None:
    v = _fonds(base_demo).version
    resp = TestClient(app).post(
        f"{FON}/date_debut", data={"version": str(v), "valeur": "1971-03"}
    )
    assert resp.status_code == 200
    assert "1971-03" in resp.text
    assert _fonds(base_demo).date_debut == "1971-03"


def test_fonds_identifiant_vide_rend_ajouter(base_demo: Path) -> None:
    v = _fonds(base_demo).version
    resp = TestClient(app).post(
        f"{FON}/personnalite_associee", data={"version": str(v), "valeur": ""}
    )
    assert resp.status_code == 200
    assert "+ ajouter" in resp.text


def test_fonds_responsable_avec_suggestions_datalist(base_demo: Path) -> None:
    """Champ libre récurrent : l'éditeur embarque les valeurs déjà saisies
    dans un <datalist> rendu serveur. Pas pour une date."""
    client = TestClient(app)
    resp = client.get(f"{FON}/responsable_archives/editer")
    assert resp.status_code == 200
    assert 'list="suggestions-responsable_archives"' in resp.text
    assert '<datalist id="suggestions-responsable_archives">' in resp.text
    assert '<option value="Cavanna">' in resp.text
    assert "<datalist" not in client.get(f"{FON}/date_debut/editer").text


def test_fonds_conflit_409(base_demo: Path) -> None:
    v = _fonds(base_demo).version
    resp = TestClient(app).post(
        f"{FON}/titre", data={"version": str(v - 99), "valeur": "X"}
    )
    assert resp.status_code == 409
    assert "Conflit : le fonds" in resp.text


def test_fonds_champ_hors_whitelist_403(base_demo: Path) -> None:
    v = _fonds(base_demo).version
    resp = TestClient(app).post(
        f"{FON}/cote", data={"version": str(v), "valeur": "PIRATE"}
    )
    assert resp.status_code == 403


def test_fonds_tous_les_champs_whitelistes_s_enregistrent(base_demo: Path) -> None:
    from archives_tool.api.services.pages.champs_editables import (
        CHAMPS_FONDS_EDITABLES_INLINE,
    )

    client = TestClient(app, raise_server_exceptions=False)
    for field in sorted(CHAMPS_FONDS_EDITABLES_INLINE):
        v = _fonds(base_demo).version
        resp = client.post(f"{FON}/{field}", data={"version": str(v), "valeur": "2001"})
        assert resp.status_code in (200, 422), (field, resp.status_code)


def test_page_fonds_zones_editables(base_demo: Path) -> None:
    resp = TestClient(app).get("/fonds/HK")
    assert resp.status_code == 200
    for field in (
        "titre",
        "description",
        "responsable_archives",
        "personnalite_associee",
        "date_debut",
        "date_fin",
    ):
        assert f'hx-get="{FON}/{field}/editer"' in resp.text, field
    assert 'name="entity-context"' not in resp.text
    assert "data-edit-suggest" not in resp.text
    assert "inline_edit_htmx.js?v=" in resp.text


def test_fonds_bandeau_n_a_plus_de_dl_dt_metadata(base_demo: Path) -> None:
    """Non-régression V0.9.6 : les identifiants vivent dans la synthèse."""
    resp = TestClient(app).get("/fonds/HK")
    for marqueur in (
        '<dt class="text-gray-500">Responsable Archives</dt>',
        '<dt class="text-gray-500">Éditeur</dt>',
        '<dt class="text-gray-500">ISSN</dt>',
        '<dt class="text-gray-500">Périodicité</dt>',
    ):
        assert marqueur not in resp.text, marqueur


def test_fonds_identifiants_vides_masques_en_lecture_seule(
    base_demo: Path, lecture_seule: None
) -> None:
    from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds

    engine = creer_engine(base_demo)
    with creer_session_factory(engine)() as s:
        creer_fonds(s, FormulaireFonds(cote="VIDE", titre="Fonds vide test"))
    engine.dispose()

    resp = TestClient(app).get("/fonds/VIDE")
    assert resp.status_code == 200
    assert "+ ajouter" not in resp.text
    assert 'data-edit-field="editeur"' not in resp.text
    assert "zone-editable" not in resp.text


def test_fonds_identifiants_remplis_visibles_en_lecture_seule(
    base_demo: Path, lecture_seule: None
) -> None:
    resp = TestClient(app).get("/fonds/HK")
    assert resp.status_code == 200
    for valeur in ("Cavanna", "1969", "1985"):
        assert valeur in resp.text
    assert "zone-editable" not in resp.text
    assert "/champ/date_debut/editer" not in resp.text
