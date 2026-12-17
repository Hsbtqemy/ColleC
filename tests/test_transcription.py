"""TRA-1, lot 5 « Mode transcription » : zones de transcription d'une page
et recomposition de son texte (§ 1, confirmée avant le code), ordre calculé
puis corrigeable, pré-remplissage depuis la couche texte d'un PDF, conflits,
et la page de transcription avec son API JSON.

Un item PF-1 : un PDF local de deux pages (texte en couche) et une image
appariée à sa page 2, de la taille d'un rendu à 150 dpi.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from _helpers import make_item
from _pdf_factice import ecrire_pdf
from archives_tool.api.main import app
from archives_tool.api.services.commentaires import (
    FormulaireCommentaire,
    creer_commentaire,
    page_commentee,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.texte_extraction import AccesBinaires
from archives_tool.api.services.texte_pages import (
    Ecriture,
    TexteEnZones,
    ecrire_texte_automatique,
    saisir_texte,
)
from archives_tool.api.services.transcription import (
    Cadre,
    Reference,
    TexteARemplacer,
    ZoneInvalide,
    creer_zone,
    deplacer_zone,
    generateur_zone,
    modifier_cadre_zone,
    modifier_texte_zone,
    supprimer_zone,
    texte_zone,
    zones_de_page,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Fichier, PageFichier

# Deux lignes par page ; à 300 dpi, la première ligne d'une page se lit entre
# y = 255 et 305 px environ, la seconde entre 315 et 365 (`_pdf_factice` : 72
# pt de marge, 14 pt d'interligne).
PAGE_1 = "LAS COMISIONES OBRERAS\nCuando el señor De la Mata"
PAGE_2 = "SEGUNDA PAGINA\nOtra linea mas"
LIGNE_1 = Cadre(250, 240, 2000, 70)
LIGNE_2 = Cadre(250, 318, 2000, 55)
MOTEUR_IMAGE = "pypdfium2 4.30 · PF-1.pdf p. 2"
VISIONNEUSE = "/item/PF-1/visionneuse?fonds=PF"


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    ecrire_pdf(scans / "PF-1.pdf", [PAGE_1, PAGE_2])
    db = tmp_path / "transcription.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        pdf = Fichier(
            item_id=it.id,
            nom_fichier="PF-1.pdf",
            racine="scans",
            chemin_relatif="PF-1.pdf",
            ordre=1,
            role="document",
        )
        image = Fichier(
            item_id=it.id,
            nom_fichier="PF-1_02.jpg",
            racine="scans",
            chemin_relatif="PF-1_02.jpg",
            ordre=2,
        )
        s.add_all([pdf, image])
        s.flush()
        s.add_all(
            [
                PageFichier(
                    fichier_id=pdf.id,
                    numero=1,
                    texte=PAGE_1,
                    texte_source="pdf",
                    texte_moteur="pypdfium2 4.30",
                ),
                PageFichier(
                    fichier_id=image.id,
                    numero=1,
                    texte=PAGE_2,
                    texte_source="pdf",
                    texte_moteur=MOTEUR_IMAGE,
                ),
            ]
        )
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "testeur", "racines": {"scans": str(scans)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


@pytest.fixture
def s(base: Path):
    with creer_session_factory(creer_engine(base))() as session:
        yield session


@pytest.fixture
def acces(base: Path) -> AccesBinaires:
    return AccesBinaires(racines={"scans": base.parent / "scans"})


def _pdf(s: Session) -> Fichier:
    return s.scalar(select(Fichier).where(Fichier.nom_fichier == "PF-1.pdf"))


def _image(s: Session) -> Fichier:
    return s.scalar(select(Fichier).where(Fichier.nom_fichier == "PF-1_02.jpg"))


def _page(s: Session, fichier: Fichier) -> PageFichier:
    s.expire_all()
    return s.scalar(select(PageFichier).where(PageFichier.fichier_id == fichier.id))


def _textes(s: Session, fichier: Fichier) -> list[str]:
    return [texte_zone(z) for z in zones_de_page(s, fichier.id, 1)]


# ---------------------------------------------------------------------------
# Recomposition et pré-remplissage
# ---------------------------------------------------------------------------


def test_la_premiere_zone_d_une_page_ecrite_demande_confirmation(
    s: Session, acces: AccesBinaires
) -> None:
    with pytest.raises(TexteARemplacer):
        creer_zone(s, _pdf(s), 1, LIGNE_1, acces=acces)
    assert zones_de_page(s, _pdf(s).id, 1) == []
    assert _page(s, _pdf(s)).texte == PAGE_1


def test_une_zone_se_pre_remplit_et_compose_le_texte(
    s: Session, acces: AccesBinaires
) -> None:
    zone = creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    assert texte_zone(zone) == "LAS COMISIONES OBRERAS"
    assert generateur_zone(zone) == "pdf"
    page = _page(s, _pdf(s))
    assert (page.texte, page.texte_source, page.texte_touche) == (
        "LAS COMISIONES OBRERAS",
        "zones",
        False,
    )
    # La provenance reste, pour les zones suivantes.
    assert page.texte_moteur == "pypdfium2 4.30"


def test_une_zone_neuve_se_range_d_apres_sa_position(
    s: Session, acces: AccesBinaires
) -> None:
    creer_zone(s, _pdf(s), 1, LIGNE_2, remplacer=True, acces=acces)
    creer_zone(s, _pdf(s), 1, LIGNE_1, acces=acces)
    assert _textes(s, _pdf(s)) == [
        "LAS COMISIONES OBRERAS",
        "Cuando el señor De la Mata",
    ]
    assert [z.ordre for z in zones_de_page(s, _pdf(s).id, 1)] == [1, 2]
    assert _page(s, _pdf(s)).texte == (
        "LAS COMISIONES OBRERAS\n\nCuando el señor De la Mata"
    )


def test_l_ordre_se_corrige_a_la_main(s: Session, acces: AccesBinaires) -> None:
    creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    seconde = creer_zone(s, _pdf(s), 1, LIGNE_2, acces=acces)
    deplacer_zone(s, seconde.id, -1)
    assert _page(s, _pdf(s)).texte.startswith("Cuando")
    # Au bout de la liste : sans effet.
    deplacer_zone(s, seconde.id, -1)
    assert _textes(s, _pdf(s))[0].startswith("Cuando")
    with pytest.raises(ZoneInvalide):
        deplacer_zone(s, seconde.id, 2)


def test_une_image_appariee_lit_la_page_de_son_pdf(
    s: Session, acces: AccesBinaires
) -> None:
    # L'image fait la moitié de la référence à 300 dpi : un rendu à 150 dpi.
    demi = Cadre(LIGNE_1.x // 2, LIGNE_1.y // 2, LIGNE_1.w // 2, LIGNE_1.h // 2)
    zone = creer_zone(
        s,
        _image(s),
        1,
        demi,
        reference=Reference(1275, 1650),
        remplacer=True,
        acces=acces,
    )
    assert texte_zone(zone) == "SEGUNDA PAGINA"
    # Les dimensions de l'image, absentes, sont gardées sur la page.
    assert (_page(s, _image(s)).largeur_px, _page(s, _image(s)).hauteur_px) == (
        1275,
        1650,
    )


def test_sans_dimensions_ni_pdf_la_zone_nait_vide(s: Session) -> None:
    sans_acces = creer_zone(s, _image(s), 1, LIGNE_1, remplacer=True)
    assert texte_zone(sans_acces) == "" and generateur_zone(sans_acces) is None
    assert _page(s, _image(s)).texte is None


# ---------------------------------------------------------------------------
# Saisie, retracé, suppression
# ---------------------------------------------------------------------------


def test_saisir_une_zone_la_marque_retouchee(s: Session, acces: AccesBinaires) -> None:
    zone = creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    zone = modifier_texte_zone(
        s, zone.id, "Las Comisiones Obreras", version=zone.version
    )
    assert generateur_zone(zone) is None
    page = _page(s, _pdf(s))
    assert (page.texte, page.texte_touche) == ("Las Comisiones Obreras", True)


def test_une_version_perimee_est_un_conflit(s: Session, acces: AccesBinaires) -> None:
    zone = creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    ancienne = zone.version
    modifier_texte_zone(s, zone.id, "un", version=ancienne)
    with pytest.raises(ConflitVersion):
        modifier_texte_zone(s, zone.id, "deux", version=ancienne)
    assert _page(s, _pdf(s)).texte == "un"


def test_retracer_une_zone_reprend_la_couche_tant_qu_elle_n_est_pas_retouchee(
    s: Session, acces: AccesBinaires
) -> None:
    zone = creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    zone = modifier_cadre_zone(s, zone.id, LIGNE_2, version=zone.version, acces=acces)
    assert texte_zone(zone) == "Cuando el señor De la Mata"
    zone = modifier_texte_zone(s, zone.id, "retouchée", version=zone.version)
    zone = modifier_cadre_zone(s, zone.id, LIGNE_1, version=zone.version, acces=acces)
    assert texte_zone(zone) == "retouchée"


def test_un_cadre_refuse(s: Session) -> None:
    with pytest.raises(ZoneInvalide):
        creer_zone(s, _image(s), 1, Cadre(10, 10, 2, 50), remplacer=True)
    with pytest.raises(ZoneInvalide):
        creer_zone(s, _image(s), 2, LIGNE_1, remplacer=True)
    # Un tracé qui déborde est rogné au bord de la page.
    zone = creer_zone(
        s,
        _image(s),
        1,
        Cadre(1200, 10, 500, 50),
        reference=Reference(1275, 1650),
        remplacer=True,
    )
    assert Cadre.lire(zone.selecteur) == Cadre(1200, 10, 75, 50)


def test_la_derniere_zone_supprimee_le_texte_reste(
    s: Session, acces: AccesBinaires
) -> None:
    zone = creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    supprimer_zone(s, zone.id, version=zone.version)
    page = _page(s, _pdf(s))
    assert (page.texte, page.texte_source, page.texte_touche) == (
        "LAS COMISIONES OBRERAS",
        "manuel",
        True,
    )
    # La saisie d'un bloc rouvre.
    saisir_texte(s, _pdf(s), 1, "libre", version_attendue=None, utilisateur=None)


def test_une_page_en_zones_n_est_ecrite_ni_par_une_passe_ni_d_un_bloc(
    s: Session, acces: AccesBinaires
) -> None:
    creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    verdict = ecrire_texte_automatique(
        s, _pdf(s), 1, PAGE_1, source="pdf", moteur="x", remplacer_machine=True
    )
    assert verdict is Ecriture.ZONES
    with pytest.raises(TexteEnZones):
        saisir_texte(s, _pdf(s), 1, "bloc", version_attendue=None, utilisateur=None)


def test_les_commentaires_suivent_la_recomposition(
    s: Session, acces: AccesBinaires
) -> None:
    creer_zone(s, _pdf(s), 1, LIGNE_1, remplacer=True, acces=acces)
    seconde = creer_zone(s, _pdf(s), 1, LIGNE_2, acces=acces)
    page = _page(s, _pdf(s))
    debut = page.texte.index("señor")
    creer_commentaire(
        s,
        _pdf(s),
        1,
        debut,
        debut + len("señor"),
        FormulaireCommentaire(note="qui ?"),
        version_texte=page.version,
        utilisateur=None,
    )
    deplacer_zone(s, seconde.id, -1)
    vue = page_commentee(s, _pdf(s).id, 1).commentaires[0]
    assert (vue.etat, vue.citation) == ("ancre", "señor")


# ---------------------------------------------------------------------------
# Hors de la visionneuse et de l'API des annotations
# ---------------------------------------------------------------------------


def test_les_zones_de_transcription_restent_hors_de_l_api_des_annotations(
    base: Path,
) -> None:
    with creer_session_factory(creer_engine(base))() as s:
        zone = creer_zone(s, _image(s), 1, LIGNE_1, remplacer=True)
        fid, zid = zone.fichier_id, zone.id
    client = TestClient(app)
    assert client.get(f"/api/fichiers/{fid}/annotations").json()["items"] == []
    r = client.put(
        f"/api/annotations/{zid}",
        content=json.dumps(
            {
                "selecteur": "xywh=0,0,9,9",
                "corps": [{"type": "TextualBody", "value": "x"}],
            }
        ),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    assert client.delete(f"/api/annotations/{zid}").status_code == 400
    with creer_session_factory(creer_engine(base))() as s:
        assert s.get(AnnotationRegion, zid) is not None


# ---------------------------------------------------------------------------
# La page et son API
# ---------------------------------------------------------------------------


def _api(base: Path, nom: str = "PF-1.pdf") -> str:
    with creer_session_factory(creer_engine(base))() as s:
        f = s.scalar(select(Fichier).where(Fichier.nom_fichier == nom))
        return f"/api/fichiers/{f.id}/pages/1/transcription"


def test_l_api_trace_saisit_deplace_et_supprime(base: Path) -> None:
    client = TestClient(app)
    api = _api(base)
    cadre = {"x": 250, "y": 240, "w": 2000, "h": 70}
    r = client.post(api + "/zones", json=cadre)
    assert r.status_code == 409 and r.json()["texte_a_remplacer"] is True
    r = client.post(api + "/zones", json={**cadre, "remplacer": True})
    assert r.status_code == 201
    corps = r.json()
    assert corps["texte"] == "LAS COMISIONES OBRERAS" and corps["source"] == "zones"
    zone = corps["zones"][0]
    assert (zone["id"], zone["generateur"]) == (corps["zone_id"], "pdf")

    url = f"/api/transcription/zones/{zone['id']}"
    r = client.put(url, json={"texte": "Las Comisiones", "version": zone["version"]})
    assert r.status_code == 200 and r.json()["texte"] == "Las Comisiones"
    # La même version, de nouveau : la zone a changé entre-temps.
    r = client.put(url, json={"texte": "autre", "version": zone["version"]})
    assert r.status_code == 409
    assert r.json()["etat"]["zones"][0]["texte"] == "Las Comisiones"

    r = client.post(api + "/zones", json={"x": 250, "y": 318, "w": 2000, "h": 55})
    seconde = r.json()["zone_id"]
    r = client.post(f"/api/transcription/zones/{seconde}/deplacer", json={"sens": -1})
    assert r.json()["texte"].startswith("Cuando")
    version = r.json()["zones"][0]["version"]
    r = client.delete(f"/api/transcription/zones/{seconde}?version={version}")
    assert r.status_code == 200 and r.json()["texte"] == "Las Comisiones"
    assert client.get(api).json()["zones"][0]["texte"] == "Las Comisiones"


def test_l_api_refuse_un_corps_mal_forme(base: Path) -> None:
    client = TestClient(app)
    api = _api(base)
    assert client.post(api + "/zones", json={"x": "a"}).status_code == 400
    r = client.post(
        api + "/zones", json={"x": 1, "y": 1, "w": 1, "h": 1, "remplacer": True}
    )
    assert r.status_code == 422 and "petite" in r.json()["detail"]
    assert (
        client.put("/api/transcription/zones/999", json={"texte": ""}).status_code
        == 404
    )


def test_la_page_de_transcription(base: Path) -> None:
    client = TestClient(app)
    with creer_session_factory(creer_engine(base))() as s:
        image = _image(s)
        pdf = _pdf(s)
    r = client.get(f"/item/PF-1/transcription?fonds=PF&fichier={image.id}")
    assert r.status_code == 200
    assert f'data-api="/api/fichiers/{image.id}/pages/1/transcription"' in r.text
    assert "transcription.js" in r.text and "fichier_courant=2" in r.text
    r = client.get(f"/item/PF-1/transcription?fonds=PF&fichier={pdf.id}&page=2")
    assert r.status_code == 200 and "data-page-precedente" in r.text
    assert (
        client.get(
            f"/item/PF-1/transcription?fonds=PF&fichier={image.id}&page=2"
        ).status_code
        == 404
    )


def test_la_visionneuse_mene_a_la_transcription_et_ferme_la_saisie(base: Path) -> None:
    client = TestClient(app)
    r = client.get(VISIONNEUSE + "&fichier_courant=2")
    saisie = 'placeholder="Texte de la page (saisi à la main'
    assert "Transcrire par zones" in r.text and saisie in r.text
    with creer_session_factory(creer_engine(base))() as s:
        creer_zone(s, _image(s), 1, LIGNE_1, remplacer=True)
        fid = _image(s).id
        version = _page(s, _image(s)).version
    r = client.get(VISIONNEUSE + "&fichier_courant=2")
    assert "data-texte-en-zones" in r.text and saisie not in r.text
    # Le verrou se pose sans texte ; un texte posté est refusé.
    url = f"/item/PF-1/fichiers/{fid}/pages/1/texte?fonds=PF"
    r = client.post(
        url,
        data={"verrouillee": "true", "version": version, "fichier_courant": 2},
        follow_redirects=False,
    )
    assert r.status_code == 303
    r = client.post(
        url, data={"texte": "bloc", "fichier_courant": 2}, follow_redirects=False
    )
    assert r.status_code == 409
    with creer_session_factory(creer_engine(base))() as s:
        assert _page(s, _image(s)).verrouillee
