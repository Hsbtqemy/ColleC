"""TRA-1, lot 3 « Zones » : la zone d'un emplacement de l'index, tracée depuis
l'index de l'item ou rattachée dans la visionneuse, ses corps `identifying`
calculés à la lecture et l'export W3C d'une participation sur une zone.

Un item PF-1 : deux images (2000 px de large) et un PDF. Sur l'image 1, un
article de Marsé (texte) et, partie de l'article, un dessin de Perich ; sur
l'image 2, une caricature d'Oski.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from _helpers import make_item
from archives_tool.api.main import app
from archives_tool.api.services.annotations import (
    AnnotationInvalide,
    FormulaireAnnotation,
    creer_annotation,
    modifier_annotation,
    serialiser_w3c,
    supprimer_annotation,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_personnes import creer_personne
from archives_tool.api.services.index_pieces import (
    SaisieParticipation,
    SaisiePiece,
    ajouter_emplacement,
    ajouter_participation,
    ajouter_participation_a_piece,
    lignes_export,
    modifier_piece,
    retirer_emplacement,
)
from archives_tool.api.services.index_zones import (
    ZoneInvalide,
    annotations_identifying,
    emplacements_du_fichier,
    lier_zone,
    normaliser_selecteur,
    retirer_zone,
    tracer_zone,
)
from archives_tool.cli import app as cli_app
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import (
    AnnotationRegion,
    Base,
    Emplacement,
    Fichier,
    Item,
    Piece,
)

RECT = "xywh=pixel:100,200,300,400"
IDREF = "https://www.idref.fr/027000000"


def _remplir(s: Session) -> None:
    fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
    it = make_item(fonds, "PF-1")
    s.add(it)
    s.flush()
    for ordre, nom in enumerate(("PF-1_01.jpg", "PF-1_02.jpg", "PF-1.pdf"), 1):
        s.add(
            Fichier(
                item_id=it.id,
                nom_fichier=nom,
                racine="scans",
                chemin_relatif=nom,
                iiif_url_nakala=f"https://api.nakala.fr/iiif/10.34847/nkl.pf/{ordre:040d}/info.json",
                ordre=ordre,
                largeur_px=2000,
                hauteur_px=2800,
                role="document" if nom.endswith(".pdf") else "page",
            )
        )
    s.flush()
    s.refresh(it)
    image1, image2 = (_fichier(s, n) for n in ("PF-1_01.jpg", "PF-1_02.jpg"))
    marse = creer_personne(s, "Marsé, Juan")
    marse.uri_idref = IDREF
    article = ajouter_participation(
        s,
        it,
        SaisieParticipation(
            nom="Marsé, Juan", role="Texte", type_piece="Article", fichier_id=image1.id
        ),
    ).piece
    dessin = ajouter_participation(
        s,
        it,
        SaisieParticipation(
            nom="Perich", role="Dessin", type_piece="Dessin", fichier_id=image1.id
        ),
    ).piece
    modifier_piece(
        s,
        dessin,
        SaisiePiece(type_piece="Dessin", partie_de_id=article.id),
        version_attendue=dessin.version,
    )
    ajouter_participation(
        s,
        it,
        SaisieParticipation(
            nom="Oski", role="Dessin", type_piece="Caricature", fichier_id=image2.id
        ),
    )
    s.commit()


def _fichier(s: Session, nom: str) -> Fichier:
    return s.scalar(select(Fichier).where(Fichier.nom_fichier == nom))


def _emplacement(s: Session, type_piece: str) -> Emplacement:
    return s.scalar(
        select(Emplacement).join(Piece).where(Piece.type == type_piece.casefold())
    )


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "zones.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        _remplir(s)
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "testeur", "racines": {"scans": str(tmp_path)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _session(db: Path) -> Session:
    return creer_session_factory(creer_engine(db))()


def _ids(corps: list[dict]) -> list[tuple[str, str]]:
    return [
        (b["purpose"], b["source"]["id"] if isinstance(b.get("source"), dict) else "")
        for b in corps
    ]


# --- sélecteurs --------------------------------------------------------------


@pytest.mark.parametrize(
    ("selecteur", "forme", "attendu"),
    [
        ("xywh=pixel:100,200,300,400", "fragment", RECT),
        ("xywh=100.4,199.6,300,400", "fragment", RECT),
        (
            '<svg><polygon points="1,2 30.6,4 5,60"></polygon></svg>',
            "svg",
            '<svg><polygon points="1,2 31,4 5,60"></polygon></svg>',
        ),
    ],
)
def test_un_selecteur_se_normalise(selecteur: str, forme: str, attendu: str) -> None:
    assert normaliser_selecteur(selecteur, forme) == attendu


@pytest.mark.parametrize(
    ("selecteur", "forme"),
    [
        ("", "fragment"),
        ("xywh=pixel:10,10,0,40", "fragment"),
        ("xywh=percent:1,2,3,4", "fragment"),
        ('<svg><polygon points="1,2 3,4"></polygon></svg>', "svg"),
        ("<svg><script>alert(1)</script></svg>", "svg"),
        ('<svg onload="x()"><polygon points="1,2 3,4 5,6"></polygon></svg>', "svg"),
        (RECT, "ellipse"),
    ],
)
def test_un_selecteur_illisible_est_refuse(selecteur: str, forme: str) -> None:
    with pytest.raises(ZoneInvalide):
        normaliser_selecteur(selecteur, forme)


# --- tracer depuis l'index ---------------------------------------------------------


def test_tracer_retracer_puis_retirer_la_zone_d_un_emplacement(base: Path) -> None:
    with _session(base) as s:
        e = _emplacement(s, "Dessin")
        zone = tracer_zone(s, e, RECT, "fragment", utilisateur="t")
        s.commit()
        assert e.annotation_id == zone.id and zone.fichier_id == e.fichier_id
        assert (zone.corps, zone.motivation) == ([], "identifying")
        version = zone.version

        poly = '<svg><polygon points="0,0 50,0 50,50"></polygon></svg>'
        assert tracer_zone(s, e, poly, "svg").id == zone.id  # retracée, pas doublée
        s.commit()
        assert (zone.selecteur_type, zone.version) == ("svg", version + 1)

        retirer_zone(s, e)
        s.commit()
        assert e.annotation_id is None
        assert s.scalar(select(AnnotationRegion)) is None  # sans corps propre, partie


def test_une_zone_se_trace_sur_une_page_de_pdf_avec_sa_page(base: Path) -> None:
    """Lot 3 bis : la page de PDF rendue en image reçoit sa zone, qui garde
    la page ; la cible W3C la dit par `#page=n`."""
    with _session(base) as s:
        piece = _emplacement(s, "Article").piece
        pdf = _fichier(s, "PF-1.pdf")
        sur_pdf = ajouter_emplacement(s, piece, pdf.id, page=3)
        zone = tracer_zone(s, sur_pdf, RECT, "fragment")
        s.commit()
        assert (zone.fichier_id, zone.page) == (pdf.id, 3)
        w3c = serialiser_w3c(zone, base_url="http://x")
        assert w3c["target"]["source"] == f"http://x/api/fichiers/{pdf.id}#page=3"
        assert [e["id"] for e in emplacements_du_fichier(s, pdf.id, 3)] == [sur_pdf.id]
        assert emplacements_du_fichier(s, pdf.id, 2) == []


def test_une_zone_ne_se_trace_pas_hors_d_une_image_ou_d_une_page(base: Path) -> None:
    with _session(base) as s:
        piece = _emplacement(s, "Article").piece
        image2 = _fichier(s, "PF-1_02.jpg")
        page_fantome = ajouter_emplacement(s, piece, image2.id, page=2)
        with pytest.raises(ZoneInvalide):
            tracer_zone(s, page_fantome, RECT, "fragment")


def test_une_zone_ne_se_lie_pas_a_une_autre_page_du_pdf(base: Path) -> None:
    with _session(base) as s:
        piece = _emplacement(s, "Article").piece
        pdf = _fichier(s, "PF-1.pdf")
        page3 = ajouter_emplacement(s, piece, pdf.id, page=3)
        page4 = ajouter_emplacement(s, piece, pdf.id, page=4)
        zone = tracer_zone(s, page3, RECT, "fragment")
        with pytest.raises(ZoneInvalide):
            lier_zone(s, zone, page4)


def test_les_personnes_d_une_zone_se_calculent_a_la_lecture(base: Path) -> None:
    with _session(base) as s:
        e = _emplacement(s, "Article")
        zone = tracer_zone(s, e, RECT, "fragment")
        s.commit()
        w3c = serialiser_w3c(zone, base_url="http://x")
        assert w3c["motivation"] == "identifying"
        assert _ids(w3c["body"]) == [
            ("identifying", IDREF),  # l'autorité quand elle existe
            ("linking", f"http://x/api/emplacements/{e.id}"),
        ]
        assert w3c["body"][0]["source"]["label"] == "Marsé, Juan"
        assert w3c["body"][1]["source"]["label"] == "Article — Marsé, Juan"

        # Une personne de plus dans l'index : la zone la dit sans être réécrite.
        ajouter_participation_a_piece(
            s, e.piece, SaisieParticipation(nom="Kim", role="Texte")
        )
        s.commit()
        s.expire_all()
        kim = s.scalar(select(Emplacement)).piece  # noqa: F841 (charge la session)
        corps = serialiser_w3c(s.get(AnnotationRegion, zone.id), base_url="http://x")[
            "body"
        ]
        assert [
            b["source"]["label"] for b in corps if b["purpose"] == "identifying"
        ] == [
            "Marsé, Juan",
            "Kim",
        ]
        assert corps[1]["source"]["id"].startswith("http://x/personnes/")
        assert s.get(AnnotationRegion, zone.id).corps == []


# --- rattacher dans la visionneuse --------------------------------------------------


def _lien(e: Emplacement) -> dict:
    return {
        "type": "SpecificResource",
        "purpose": "linking",
        "source": {"id": f"/api/emplacements/{e.id}", "label": "…"},
    }


TAG = {"type": "TextualBody", "purpose": "tagging", "value": "signé en bas"}


def test_une_annotation_de_la_visionneuse_se_rattache_a_une_piece(base: Path) -> None:
    with _session(base) as s:
        e = _emplacement(s, "Dessin")
        annotation = creer_annotation(
            s,
            e.fichier_id,
            FormulaireAnnotation(selecteur=RECT, corps=[TAG, _lien(e)]),
        )
        s.refresh(e)
        assert e.annotation_id == annotation.id
        assert annotation.corps == [TAG]  # le lien va sur l'emplacement

        # Annotorious renvoie tout ce qu'il a reçu : rien ne se double.
        renvoye = serialiser_w3c(annotation)["body"]
        assert [b["purpose"] for b in renvoye] == ["tagging", "identifying", "linking"]
        modifier_annotation(
            s, annotation.id, FormulaireAnnotation(selecteur=RECT, corps=renvoye)
        )
        assert s.get(AnnotationRegion, annotation.id).corps == [TAG]

        # Sans le lien, la zone se délie ; elle reste, avec son propre corps.
        modifier_annotation(
            s, annotation.id, FormulaireAnnotation(selecteur=RECT, corps=[TAG])
        )
        s.refresh(e)
        assert e.annotation_id is None
        assert serialiser_w3c(s.get(AnnotationRegion, annotation.id))["body"] == [TAG]


def test_une_zone_revient_a_un_seul_emplacement(base: Path) -> None:
    with _session(base) as s:
        dessin, article = _emplacement(s, "Dessin"), _emplacement(s, "Article")
        ancienne = tracer_zone(s, article, RECT, "fragment")
        s.commit()
        annotation = creer_annotation(
            s,
            dessin.fichier_id,
            FormulaireAnnotation(selecteur=RECT, corps=[_lien(dessin)]),
        )
        modifier_annotation(
            s,
            annotation.id,
            FormulaireAnnotation(selecteur=RECT, corps=[_lien(article)]),
        )
        s.expire_all()
        assert dessin.annotation_id is None
        assert article.annotation_id == annotation.id
        # La zone tracée depuis l'index, sans corps propre, est remplacée.
        assert s.get(AnnotationRegion, ancienne.id) is None


def test_un_rattachement_hors_de_l_image_est_refuse(base: Path) -> None:
    with _session(base) as s:
        caricature = _emplacement(s, "Caricature")  # image 2
        image1 = _fichier(s, "PF-1_01.jpg")
        with pytest.raises(AnnotationInvalide):
            creer_annotation(
                s,
                image1.id,
                FormulaireAnnotation(selecteur=RECT, corps=[_lien(caricature)]),
            )
        assert s.scalar(select(AnnotationRegion)) is None


def test_retirer_l_image_d_une_piece_retire_sa_zone_de_l_index(base: Path) -> None:
    with _session(base) as s:
        dessin, article = _emplacement(s, "Dessin"), _emplacement(s, "Article")
        tracer_zone(s, dessin, RECT, "fragment")
        libre = creer_annotation(
            s,
            article.fichier_id,
            FormulaireAnnotation(selecteur=RECT, corps=[TAG, _lien(article)]),
        )
        s.commit()
        retirer_emplacement(s, dessin.piece, dessin.id)
        retirer_emplacement(s, article.piece, article.id)
        s.commit()
        # La zone de l'index part ; l'annotation de la visionneuse reste.
        assert [a.id for a in s.scalars(select(AnnotationRegion))] == [libre.id]


def test_supprimer_l_annotation_rend_l_image_entiere(base: Path) -> None:
    with _session(base) as s:
        e = _emplacement(s, "Dessin")
        zone = tracer_zone(s, e, RECT, "fragment")
        s.commit()
        supprimer_annotation(s, zone.id)
        s.expire_all()
        assert e.annotation_id is None


def test_les_pieces_d_une_image(base: Path) -> None:
    with _session(base) as s:
        e = _emplacement(s, "Dessin")
        tracer_zone(s, e, RECT, "fragment")
        s.commit()
        pieces = emplacements_du_fichier(s, e.fichier_id)
        assert [p["libelle"] for p in pieces] == [
            "Article — Marsé, Juan",
            "Dessin — Perich",
        ]
        assert [bool(p["zone"]) for p in pieces] == [False, True]


# --- export ------------------------------------------------------------------------


def test_l_export_dit_quelle_zone_revient_a_qui(base: Path) -> None:
    """Le texte d'une personne et le dessin d'une autre sur la même page :
    chaque participation sort sur sa zone (le dessin, partie de l'article,
    a son propre emplacement)."""
    with _session(base) as s:
        article, dessin = _emplacement(s, "Article"), _emplacement(s, "Dessin")
        z_article = tracer_zone(s, article, "xywh=pixel:0,0,2000,1400", "fragment")
        z_dessin = tracer_zone(s, dessin, RECT, "fragment")
        s.commit()
        sortie = annotations_identifying(s, base_url="http://x")
        resume = [
            (
                a["target"]["selector"]["value"],
                a["body"][0]["source"]["label"],
                a["body"][1]["value"],
                a["motivation"],
            )
            for a in sortie
        ]
        assert resume == [
            ("xywh=pixel:0,0,2000,1400", "Marsé, Juan", "Texte", "identifying"),
            (RECT, "Perich", "Dessin", "identifying"),
        ]
        assert sortie[0]["id"].startswith(f"http://x/api/annotations/{z_article.id}#")
        assert (
            sortie[1]["target"]["source"]
            == f"http://x/api/fichiers/{z_dessin.fichier_id}"
        )

        lignes = {lg["personne"]: lg["zone"] for lg in lignes_export(s)}
        assert lignes == {
            "Marsé, Juan": "xywh=pixel:0,0,2000,1400",
            "Perich": RECT,
            "Oski": "",
        }


# --- web -----------------------------------------------------------------------


def _url_zone(db: Path, type_piece: str) -> str:
    with _session(db) as s:
        e = _emplacement(s, type_piece)
        return f"/item/PF-1/index/pieces/{e.piece_id}/emplacements/{e.id}/zone"


def test_web_tracer_une_zone_depuis_l_index(base: Path) -> None:
    client = TestClient(app)
    url = _url_zone(base, "Dessin")
    index = client.get("/item/PF-1/index?fonds=PF").text
    assert index.count("Tracer la zone") == 3
    page = client.get(f"{url}?fonds=PF")
    assert page.status_code == 200
    assert 'data-zone-emplacement="1"' in page.text and "data-zone=" not in page.text
    assert '"largeur_px": 2000' in page.text

    r = client.post(
        f"{url}?fonds=PF",
        data={"selecteur": "xywh=pixel:10,20,30,40", "selecteur_type": "fragment"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith(
        "/item/PF-1/index?"
    )
    index = client.get("/item/PF-1/index?fonds=PF").text
    assert "Retracer la zone" in index and 'data-zones="1"' in index
    page = client.get(f"{url}?fonds=PF").text
    assert "data-zone=" in page and "Retirer la zone" in page

    r = client.post(f"{url}/supprimer?fonds=PF", follow_redirects=False)
    assert r.status_code == 303
    with _session(base) as s:
        assert s.scalar(select(AnnotationRegion)) is None


def test_web_une_zone_illisible_revient_avec_son_message(base: Path) -> None:
    client = TestClient(app)
    url = _url_zone(base, "Dessin")
    r = client.post(
        f"{url}?fonds=PF", data={"selecteur": "", "selecteur_type": "fragment"}
    )
    assert r.status_code == 200 and 'id="erreur-zone"' in r.text
    assert "Zone illisible" in r.text


def test_web_la_zone_d_une_page_de_pdf_se_trace_sur_la_page_rendue(base: Path) -> None:
    """Lot 3 bis : la page « Tracer la zone » d'un emplacement sur la page 2
    d'un PDF montre cette page rendue (pyramide de la page 2)."""
    with _session(base) as s:
        piece = _emplacement(s, "Article").piece
        e = ajouter_emplacement(s, piece, _fichier(s, "PF-1.pdf").id, page=2)
        page_fantome = ajouter_emplacement(
            s, piece, _fichier(s, "PF-1_02.jpg").id, page=2
        )
        s.commit()
        url = f"/item/PF-1/index/pieces/{piece.id}/emplacements/{e.id}/zone"
        fantome = url.replace(str(e.id), str(page_fantome.id))
    r = TestClient(app).get(f"{url}?fonds=PF")
    assert r.status_code == 200
    assert "/pages/2.json?fonds=PF" in r.text and "page 2 du PDF" in r.text
    assert TestClient(app).get(f"{fantome}?fonds=PF").status_code == 400
    assert (
        TestClient(app).get(f"{url.replace(str(e.id), '999')}?fonds=PF").status_code
        == 404
    )


def test_web_l_api_rattache_une_zone_et_dit_ses_personnes(base: Path) -> None:
    client = TestClient(app)
    with _session(base) as s:
        e = _emplacement(s, "Dessin")
        fid, eid = e.fichier_id, e.id
    pieces = client.get(f"/api/fichiers/{fid}/emplacements").json()["emplacements"]
    assert [p["uri"] for p in pieces][1] == f"/api/emplacements/{eid}"
    r = client.post(
        f"/api/fichiers/{fid}/annotations",
        json={
            "target": {"selector": {"type": "FragmentSelector", "value": RECT}},
            "body": [
                {
                    "type": "SpecificResource",
                    "purpose": "linking",
                    "source": {"id": pieces[1]["uri"]},
                }
            ],
        },
    )
    assert r.status_code == 201
    corps = r.json()["body"]
    assert [b["source"]["label"] for b in corps if b["purpose"] == "identifying"] == [
        "Perich"
    ]
    page = client.get(f"/api/fichiers/{fid}/annotations").json()
    assert page["items"][0]["motivation"] == "identifying"
    assert client.get("/api/fichiers/999/emplacements").status_code == 404


def test_web_et_cli_exportent_les_zones_en_w3c(base: Path, tmp_path: Path) -> None:
    with _session(base) as s:
        tracer_zone(s, _emplacement(s, "Dessin"), RECT, "fragment")
        s.commit()
    r = TestClient(app).get("/personnes/export.json?fonds=PF")
    assert r.status_code == 200 and "ld+json" in r.headers["content-type"]
    collection = r.json()
    assert collection["type"] == "AnnotationCollection" and collection["total"] == 1
    assert collection["first"]["items"][0]["body"][0]["source"]["label"] == "Perich"
    assert "zones en W3C" in TestClient(app).get("/personnes?fonds=PF").text

    sortie = tmp_path / "zones.json"
    resultat = CliRunner().invoke(
        cli_app,
        [
            "index",
            "exporter",
            "-o",
            str(sortie),
            "--fonds",
            "PF",
            "--db-path",
            str(base),
        ],
    )
    assert resultat.exit_code == 0, resultat.output
    assert "1 annotation(s) W3C" in resultat.output
    assert json.loads(sortie.read_text(encoding="utf-8"))["total"] == 1


def test_web_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "ro.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "t", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    client = TestClient(app)
    url = _url_zone(base, "Dessin")
    page = client.get(f"{url}?fonds=PF").text
    assert 'id="form-zone"' not in page and 'data-annotations-lecture-seule="1"' in page
    assert client.post(f"{url}?fonds=PF", data={"selecteur": RECT}).status_code == 423
    assert client.post(f"{url}/supprimer?fonds=PF").status_code == 423


def test_l_item_entier_n_a_pas_de_zone(base: Path) -> None:
    with _session(base) as s:
        it = s.scalar(select(Item))
        ajouter_participation(
            s,
            it,
            SaisieParticipation(nom="Kim", role="Collaboration", type_piece="Ours"),
        )
        s.commit()
    assert (
        TestClient(app).get("/item/PF-1/index?fonds=PF").text.count("Tracer la zone")
        == 3
    )
