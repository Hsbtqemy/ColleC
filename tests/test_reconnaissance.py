"""TRA-1, lot 5 bis « Moteurs de reconnaissance » : « Reconnaître » (une
zone) et « Reconnaître les zones vides » (une page), depuis la page de
transcription.

Les passes ne remplacent jamais une zone retouchée à la main ; le texte lu
garde son origine (`ocr:<moteur>`) ; ce qui change pendant la lecture
l'emporte. Un moteur factice mesure les images qu'on lui donne (pour vérifier
la découpe) ; un dernier test, s'il est installé, lit pour de bon avec
RapidOCR.

Un item PF-1 : un PDF local de deux pages (texte en couche) et une image de
sa page 2 rendue à 300 dpi, dont l'espace de référence est celui d'un rendu à
150 dpi (la moitié).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pypdfium2 as pdfium
import pytest
import yaml
from fastapi.testclient import TestClient
from PIL.Image import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from _helpers import make_item
from _pdf_factice import ecrire_pdf
from archives_tool.api.main import app
from archives_tool.api.services import moteur_ocr
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.reconnaissance import (
    Bilan,
    ImageIndisponible,
    PageVerrouillee,
    ZoneRetouchee,
    reconnaitre_zone,
    reconnaitre_zones_vides,
)
from archives_tool.api.services.texte_extraction import AccesBinaires
from archives_tool.api.services.texte_pages import poser_verrou
from archives_tool.api.services.transcription import (
    Cadre,
    Reference,
    creer_zone,
    generateur_zone,
    modifier_texte_zone,
    texte_zone,
    zones_de_page,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Fichier, PageFichier

PAGE_1 = "LAS COMISIONES OBRERAS\nCuando el señor De la Mata"
PAGE_2 = "SEGUNDA PAGINA\nOtra linea mas"
# Pixels de référence d'une page de PDF : 300 dpi.
LIGNE_1 = Cadre(250, 240, 2000, 70)
LIGNE_2 = Cadre(250, 318, 2000, 55)
BLANC = Cadre(250, 1500, 800, 100)  # sous le texte : une zone vide


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    ecrire_pdf(scans / "PF-1.pdf", [PAGE_1, PAGE_2])
    # L'image de la page 2 à 300 dpi (2550 px de large).
    doc = pdfium.PdfDocument(scans / "PF-1.pdf")
    doc[1].render(scale=300 / 72).to_pil().save(scans / "PF-1_02.jpg")
    doc.close()
    db = tmp_path / "reconnaissance.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        s.add_all(
            [
                Fichier(
                    item_id=it.id,
                    nom_fichier="PF-1.pdf",
                    racine="scans",
                    chemin_relatif="PF-1.pdf",
                    ordre=1,
                    role="document",
                ),
                Fichier(
                    item_id=it.id,
                    nom_fichier="PF-1_02.jpg",
                    racine="scans",
                    chemin_relatif="PF-1_02.jpg",
                    ordre=2,
                ),
                Fichier(
                    item_id=it.id,
                    nom_fichier="PF-1_03.jpg",
                    racine="scans",
                    chemin_relatif="absent.jpg",
                    ordre=3,
                ),
            ]
        )
        s.flush()
        pdf = s.scalar(select(Fichier).where(Fichier.nom_fichier == "PF-1.pdf"))
        s.add(
            PageFichier(
                fichier_id=pdf.id,
                numero=1,
                texte=PAGE_1,
                texte_source="pdf",
                texte_moteur="pypdfium2 4.30",
            )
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
def s(base: Path) -> Iterator[Session]:
    with creer_session_factory(creer_engine(base))() as session:
        yield session


@pytest.fixture
def acces(base: Path) -> AccesBinaires:
    return AccesBinaires(racines={"scans": base.parent / "scans"})


class MoteurFactice:
    """Note la taille des images lues ; répond par `reponse(image)`."""

    nom = "factice"

    def __init__(self) -> None:
        self.tailles: list[tuple[int, int]] = []
        self.reponse: Callable[[Image], str] = lambda image: "TEXTE LU"

    def lire(self, image: Image) -> str:
        self.tailles.append(image.size)
        return self.reponse(image)


@pytest.fixture
def moteur(monkeypatch: pytest.MonkeyPatch) -> Iterator[MoteurFactice]:
    factice = MoteurFactice()
    moteur_ocr.liberer()
    monkeypatch.setattr(moteur_ocr, "fabrique", lambda: factice)
    monkeypatch.setattr(moteur_ocr, "moteur_disponible", lambda: True)
    yield factice
    moteur_ocr.annuler_echeance()
    moteur_ocr.liberer()


def _fichier(s: Session, nom: str) -> Fichier:
    return s.scalar(select(Fichier).where(Fichier.nom_fichier == nom))


def _page(s: Session, fichier: Fichier) -> PageFichier:
    s.expire_all()
    return s.scalar(select(PageFichier).where(PageFichier.fichier_id == fichier.id))


def _zones(s: Session, fichier: Fichier) -> list[tuple[str, str | None]]:
    s.expire_all()
    return [
        (texte_zone(z), generateur_zone(z)) for z in zones_de_page(s, fichier.id, 1)
    ]


# ---------------------------------------------------------------------------
# Une zone
# ---------------------------------------------------------------------------


def test_une_zone_vide_se_lit_et_compose_la_page(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    assert texte_zone(zone) == ""
    zone = reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
    assert (texte_zone(zone), generateur_zone(zone)) == ("TEXTE LU", "ocr:factice")
    page = _page(s, pdf)
    assert (page.texte, page.texte_source, page.texte_touche) == (
        "TEXTE LU",
        "zones",
        False,
    )


def test_une_zone_de_la_couche_pdf_se_relit(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)
    assert generateur_zone(zone) == "pdf"
    zone = reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
    assert (texte_zone(zone), generateur_zone(zone)) == ("TEXTE LU", "ocr:factice")


def test_une_zone_retouchee_n_est_jamais_relue(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)
    zone = modifier_texte_zone(s, zone.id, "Las Comisiones", version=zone.version)
    with pytest.raises(ZoneRetouchee):
        reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
    assert moteur.tailles == []
    assert _zones(s, pdf) == [("Las Comisiones", None)]


def test_une_version_perimee_est_refusee_avant_la_lecture(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    with pytest.raises(ConflitVersion):
        reconnaitre_zone(s, zone.id, version=zone.version + 5, acces=acces)
    assert moteur.tailles == []


def test_une_saisie_pendant_la_lecture_l_emporte(
    base: Path, s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    zone_id, version = zone.id, zone.version

    def saisir_pendant(image: Image) -> str:
        with creer_session_factory(creer_engine(base))() as autre:
            modifier_texte_zone(autre, zone_id, "Saisi à la main", version=version)
        return "TEXTE LU"

    moteur.reponse = saisir_pendant
    with pytest.raises(ConflitVersion):
        reconnaitre_zone(s, zone_id, version=version, acces=acces)
    s.rollback()
    assert _zones(s, pdf) == [("Saisi à la main", None)]


def test_une_page_verrouillee_est_ecartee_des_deux_passes(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    poser_verrou(s, pdf, 1, True, version_attendue=None, utilisateur="testeur")
    s.commit()
    with pytest.raises(PageVerrouillee):
        reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
    with pytest.raises(PageVerrouillee):
        reconnaitre_zones_vides(s, pdf, 1, acces=acces)
    assert moteur.tailles == []
    client = TestClient(app)
    r = client.post(f"/api/transcription/zones/{zone.id}/reconnaitre", json={})
    assert (r.status_code, r.json()["verrouillee"]) == (409, True)
    r = client.post(
        f"/api/fichiers/{pdf.id}/pages/1/transcription/reconnaitre", json={}
    )
    assert (r.status_code, r.json()["verrouillee"]) == (409, True)
    assert _zones(s, pdf) == [("", None)]


# ---------------------------------------------------------------------------
# Les zones vides d'une page
# ---------------------------------------------------------------------------


def test_seules_les_zones_vides_se_lisent(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)  # couche PDF
    retouchee = creer_zone(s, pdf, 1, LIGNE_2, acces=acces)
    modifier_texte_zone(s, retouchee.id, "Cuando el señor", version=retouchee.version)
    creer_zone(s, pdf, 1, BLANC, acces=acces)
    bilan = reconnaitre_zones_vides(s, pdf, 1, acces=acces)
    assert bilan == Bilan(vides=1, lues=1)
    assert moteur.tailles == [(800, 100)]
    assert _zones(s, pdf) == [
        ("LAS COMISIONES OBRERAS", "pdf"),
        ("Cuando el señor", None),
        ("TEXTE LU", "ocr:factice"),
    ]
    assert _page(s, pdf).texte == (
        "LAS COMISIONES OBRERAS\n\nCuando el señor\n\nTEXTE LU"
    )


def test_une_lecture_sans_texte_laisse_la_zone_vide(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    moteur.reponse = lambda image: "  \n "
    assert reconnaitre_zones_vides(s, pdf, 1, acces=acces) == Bilan(vides=1, lues=0)
    assert _zones(s, pdf) == [("", None)]


def test_une_page_sans_zone_vide_ne_charge_pas_le_moteur(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)
    assert reconnaitre_zones_vides(s, pdf, 1, acces=acces) == Bilan(vides=0, lues=0)
    assert not moteur_ocr.est_charge()


# ---------------------------------------------------------------------------
# Découpe
# ---------------------------------------------------------------------------


def test_une_page_de_pdf_se_rend_a_300_dpi(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)
    reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
    assert moteur.tailles == [(2000, 70)]


def test_une_image_se_decoupe_a_l_echelle_de_sa_reference(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    image = _fichier(s, "PF-1_02.jpg")
    reference = Reference(1275, 1650)  # un rendu à 150 dpi : la moitié
    zone = creer_zone(s, image, 1, Cadre(100, 100, 400, 50), reference=reference)
    reconnaitre_zone(s, zone.id, version=zone.version, reference=reference, acces=acces)
    assert moteur.tailles == [(800, 100)]


def test_une_image_absente_est_signalee(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    absente = _fichier(s, "PF-1_03.jpg")
    zone = creer_zone(s, absente, 1, Cadre(10, 10, 100, 50))
    with pytest.raises(ImageIndisponible):
        reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)


# ---------------------------------------------------------------------------
# Le moteur : chargement, verrou, déchargement
# ---------------------------------------------------------------------------


def test_le_moteur_se_charge_une_fois(monkeypatch: pytest.MonkeyPatch) -> None:
    charges: list[MoteurFactice] = []

    def fabriquer() -> MoteurFactice:
        charges.append(MoteurFactice())
        return charges[-1]

    moteur_ocr.liberer()
    monkeypatch.setattr(moteur_ocr, "fabrique", fabriquer)
    monkeypatch.setattr(moteur_ocr, "moteur_disponible", lambda: True)
    try:
        from PIL import Image as Pil

        image = Pil.new("RGB", (40, 20), "white")
        assert moteur_ocr.lire_images([image]) == ("factice", ["TEXTE LU"])
        assert moteur_ocr.lire_images([image, image])[1] == ["TEXTE LU"] * 2
        assert len(charges) == 1
    finally:
        moteur_ocr.annuler_echeance()
        moteur_ocr.liberer()


def test_l_inactivite_decharge_le_moteur_mais_pas_pendant_une_lecture(
    moteur: MoteurFactice, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image as Pil

    moteur_ocr.lire_images([Pil.new("RGB", (40, 20))])
    assert moteur_ocr.est_charge()
    monkeypatch.setattr(moteur_ocr, "_dernier_usage", 0.0)  # bien avant le délai
    with moteur_ocr.VERROU_INFERENCE:  # une lecture en cours
        moteur_ocr._echoir()
    assert moteur_ocr.est_charge()
    moteur_ocr.annuler_echeance()
    moteur_ocr._echoir()
    assert not moteur_ocr.est_charge()


def test_sans_le_moteur_rien_ne_se_charge(monkeypatch: pytest.MonkeyPatch) -> None:
    from PIL import Image as Pil

    moteur_ocr.liberer()
    monkeypatch.setattr(moteur_ocr, "moteur_disponible", lambda: False)
    with pytest.raises(moteur_ocr.MoteurIndisponible, match="extra ocr"):
        moteur_ocr.lire_images([Pil.new("RGB", (40, 20))])


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def test_les_routes_lisent_une_zone_et_la_page(
    s: Session, acces: AccesBinaires, moteur: MoteurFactice
) -> None:
    pdf = _fichier(s, "PF-1.pdf")
    vide = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    client = TestClient(app)
    r = client.get(f"/item/PF-1/transcription?fonds=PF&fichier={pdf.id}")
    assert "data-reconnaitre-page" in r.text
    api = f"/api/fichiers/{pdf.id}/pages/1/transcription"
    r = client.post(api + "/reconnaitre", json={})
    assert r.status_code == 200
    assert (r.json()["vides"], r.json()["lues"]) == (1, 1)
    assert r.json()["zones"][0]["generateur"] == "ocr:factice"
    version = r.json()["zones"][0]["version"]
    r = client.post(
        f"/api/transcription/zones/{vide.id}/reconnaitre", json={"version": version}
    )
    assert r.status_code == 200
    assert r.json()["zone_id"] == vide.id
    client.put(
        f"/api/transcription/zones/{vide.id}",
        json={"texte": "Retouché", "version": r.json()["zones"][0]["version"]},
    )
    r = client.post(f"/api/transcription/zones/{vide.id}/reconnaitre", json={})
    assert r.status_code == 409
    assert r.json()["retouchee"] is True
    r = client.post(
        f"/api/transcription/zones/{vide.id}/reconnaitre", json={"version": 1}
    )
    assert r.status_code == 409
    assert r.json()["etat"]["zones"][0]["texte"] == "Retouché"


def test_les_routes_signalent_une_image_absente(
    s: Session, moteur: MoteurFactice
) -> None:
    absente = _fichier(s, "PF-1_03.jpg")
    zone = creer_zone(s, absente, 1, Cadre(10, 10, 100, 50))
    r = TestClient(app).post(f"/api/transcription/zones/{zone.id}/reconnaitre", json={})
    assert r.status_code == 422
    assert "introuvable" in r.json()["detail"]


def test_sans_le_moteur_les_routes_repondent_503(
    s: Session, acces: AccesBinaires, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(moteur_ocr, "moteur_disponible", lambda: False)
    pdf = _fichier(s, "PF-1.pdf")
    zone = creer_zone(s, pdf, 1, BLANC, remplacer=True, acces=acces)
    client = TestClient(app)
    r = client.get(f"/item/PF-1/transcription?fonds=PF&fichier={pdf.id}")
    assert "data-reconnaitre" not in r.text
    r = client.post(f"/api/transcription/zones/{zone.id}/reconnaitre", json={})
    assert r.status_code == 503
    assert "extra ocr" in r.json()["detail"]
    api = f"/api/fichiers/{pdf.id}/pages/1/transcription/reconnaitre"
    assert client.post(api, json={}).status_code == 503
    assert _zones(s, pdf) == [("", None)]


# ---------------------------------------------------------------------------
# Le vrai moteur
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not moteur_ocr.moteur_disponible(), reason="extra `ocr` non installé"
)
def test_rapidocr_lit_une_ligne_de_la_page(s: Session, acces: AccesBinaires) -> None:
    moteur_ocr.liberer()
    try:
        pdf = _fichier(s, "PF-1.pdf")
        zone = creer_zone(s, pdf, 1, LIGNE_1, remplacer=True, acces=acces)
        zone = reconnaitre_zone(s, zone.id, version=zone.version, acces=acces)
        assert generateur_zone(zone) == "ocr:rapidocr"
        assert texte_zone(zone) == "LAS COMISIONES OBRERAS"
    finally:
        moteur_ocr.annuler_echeance()
        moteur_ocr.liberer()
