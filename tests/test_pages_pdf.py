"""TRA-1, lot 3 bis « Pages de PDF et cache » : une page de PDF sans image
rendue en image (deux niveaux, 300 dpi plafonné à la résolution du scan),
gardée dans le cache de l'instance avec le PDF téléchargé de Nakala ; les
annotations et les emplacements de l'index par page ; la visionneuse page par
page ; `archives-tool cache etat|vider`. Aucun réseau (doublure HTTP).

Deux items : PF-2, fait d'un seul PDF local de trois pages ; PF-3, une image
de page et un PDF de Nakala.
"""

from __future__ import annotations

import io
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from _helpers import make_item
from _pdf_factice import ecrire_pdf, octets_pdf
from archives_tool.api.main import app
from archives_tool.api.routes import pages_pdf as routes_pages
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.pages_pdf import (
    PageHorsDocument,
    dossier_cache,
    etat_cache,
    image_page,
    infos_page,
    lire_infos,
    vider_cache,
)
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    ecrire_atomique,
    ouvrir_binaire,
)
from archives_tool.cli import app as cli_app
from archives_tool.config import ConfigLocale
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Emplacement, Fichier

PAGES = ["Primera página", None, "Tercera"]
SHA = "c" * 40
RECT = "xywh=pixel:10,20,30,40"


def _pdf_scanne(chemin: Path, dpi: int) -> Path:
    """Un PDF d'une page faite d'un scan à `dpi` (Pillow pose l'image sur
    toute la page)."""
    Image.new("RGB", (dpi * 2, dpi * 3), "white").save(chemin, "PDF", resolution=dpi)
    return chemin


# --- infos et rendu ----------------------------------------------------------------


def test_une_page_sans_scan_se_rend_a_300_dpi(tmp_path: Path) -> None:
    infos = lire_infos(ecrire_pdf(tmp_path / "a.pdf", PAGES), 2)
    assert (infos.nb_pages, infos.dpi) == (3, 300)
    assert (infos.largeur_px, infos.hauteur_px) == (2550, 3300)  # 612 × 792 pt
    assert (infos.largeur_rendu, infos.hauteur_rendu) == (2550, 3300)
    assert infos.taille("moitie") == (1275, 1650)


@pytest.mark.parametrize(("scan", "rendu"), [(200, 200), (100, 150), (400, 300)])
def test_une_page_scannee_ne_se_rend_pas_au_dela_de_son_scan(
    tmp_path: Path, scan: int, rendu: int
) -> None:
    infos = lire_infos(_pdf_scanne(tmp_path / "s.pdf", scan), 1)
    assert infos.dpi == rendu
    # La référence reste à 300 dpi : la page fait 2 × 3 pouces.
    assert (infos.largeur_px, infos.hauteur_px) == (600, 900)
    assert infos.largeur_rendu == 2 * rendu


def test_une_page_absente_est_signalee(tmp_path: Path) -> None:
    with pytest.raises(PageHorsDocument, match="3 page"):
        lire_infos(ecrire_pdf(tmp_path / "a.pdf", PAGES), 4)


@pytest.fixture
def racine(tmp_path: Path) -> Path:
    dossier = tmp_path / "scans"
    dossier.mkdir()
    return dossier


def _pdf_local(nom: str = "num.pdf") -> Fichier:
    return Fichier(
        id=7, item_id=1, nom_fichier=nom, racine="scans", chemin_relatif=nom, ordre=1
    )


def test_une_page_se_rend_une_fois_en_deux_niveaux(
    tmp_path: Path, racine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ecrire_pdf(racine / "num.pdf", PAGES)
    acces = AccesBinaires(racines={"scans": racine}, cache=tmp_path / "cache")
    fichier = _pdf_local()
    pleine = image_page(fichier, 1, "pleine", acces)
    moitie = image_page(fichier, 1, "moitie", acces)
    assert Image.open(pleine).size == (2550, 3300)
    assert Image.open(moitie).size == (1275, 1650)
    assert pleine.parent.parent == tmp_path / "cache" / "pages"

    from archives_tool.api.services import pages_pdf

    def interdit(*args: object) -> None:
        raise AssertionError("rendue deux fois")

    monkeypatch.setattr(pages_pdf, "rendre_page", interdit)
    assert image_page(fichier, 1, "pleine", acces) == pleine


def test_un_pdf_local_modifie_se_rend_a_neuf(tmp_path: Path, racine: Path) -> None:
    chemin = ecrire_pdf(racine / "num.pdf", PAGES)
    acces = AccesBinaires(racines={"scans": racine}, cache=tmp_path / "cache")
    avant = image_page(_pdf_local(), 1, "moitie", acces)
    chemin.write_bytes(octets_pdf(["Autre"], largeur=300, hauteur=300))
    apres = image_page(_pdf_local(), 1, "moitie", acces)
    assert avant.parent != apres.parent
    assert Image.open(apres).size == (625, 625)


class _FauxNakala:
    def __init__(self, statut: int = 200) -> None:
        self.statut = statut
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        if self.statut != 200:
            return httpx.Response(self.statut)
        return httpx.Response(200, content=octets_pdf(PAGES))

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _pdf_nakala() -> Fichier:
    return Fichier(
        id=8,
        item_id=1,
        nom_fichier="n.pdf",
        iiif_url_nakala=f"https://api.nakala.fr/data/10.34847/nkl.x/{SHA}",
        ordre=1,
    )


def test_un_pdf_de_nakala_ne_se_telecharge_qu_une_fois(tmp_path: Path) -> None:
    """Le binaire reste dans `binaires/` : rendu des pages et extraction du
    texte (lot 1) le relisent sans retélécharger."""
    faux = _FauxNakala()
    acces = AccesBinaires(transport=faux.transport, cache=tmp_path / "cache")
    fichier = _pdf_nakala()
    assert infos_page(fichier, 3, acces).nb_pages == 3
    image_page(fichier, 1, "pleine", acces)
    image_page(fichier, 2, "moitie", acces)
    with ouvrir_binaire(fichier, acces) as chemin:
        assert chemin == tmp_path / "cache" / "binaires" / f"8-{SHA}.pdf"
    assert chemin.is_file()  # gardé après lecture
    assert len(faux.requetes) == 1
    assert list((tmp_path / "cache" / "binaires").iterdir()) == [chemin]  # pas de .part


def test_un_telechargement_refuse_ne_laisse_rien_dans_le_cache(tmp_path: Path) -> None:
    from archives_tool.api.services.texte_extraction import BinaireIndisponible

    acces = AccesBinaires(
        transport=_FauxNakala(statut=404).transport, cache=tmp_path / "cache"
    )
    with pytest.raises(BinaireIndisponible, match="404"):
        infos_page(_pdf_nakala(), 1, acces)
    assert list((tmp_path / "cache" / "binaires").iterdir()) == []


# --- le cache ----------------------------------------------------------------------


def test_le_cache_vit_a_cote_de_la_base_ou_la_ou_le_dit_la_config(
    tmp_path: Path,
) -> None:
    config = ConfigLocale(utilisateur="u")
    assert dossier_cache(config, tmp_path / "a.db") == tmp_path / "a.db.cache"
    ailleurs = ConfigLocale(utilisateur="u", cache=tmp_path / "ici")
    assert dossier_cache(ailleurs, tmp_path / "a.db") == tmp_path / "ici"


def test_vider_le_cache_simule_puis_ne_touche_que_ce_qu_il_a_ecrit(
    tmp_path: Path, racine: Path
) -> None:
    ecrire_pdf(racine / "num.pdf", PAGES)
    cache = tmp_path / "cache"
    image_page(
        _pdf_local(), 1, "moitie", AccesBinaires(racines={"scans": racine}, cache=cache)
    )
    (cache / "binaires").mkdir()
    (cache / "binaires" / f"7-{SHA}.pdf").write_bytes(b"%PDF")
    # La clé `cache` peut viser un dossier de l'utilisateur : ce qui n'a pas
    # un nom du cache reste, même dans `pages/` ou `binaires/`.
    (cache / "a-moi.txt").write_text("garde", encoding="utf-8")
    (cache / "binaires" / "rapport.pdf").write_bytes(b"%PDF")
    (cache / "pages" / "mes scans").mkdir()
    (cache / "pages" / "mes scans" / "p1.jpg").write_bytes(b"jpg")

    etat = etat_cache(cache)
    assert etat.parties["binaires"].fichiers == 1
    assert etat.parties["pages"].fichiers == 3  # infos + deux niveaux
    assert vider_cache(cache).total == etat.total  # simulation
    assert etat_cache(cache).total == etat.total

    vider_cache(cache, appliquer=True)
    assert etat_cache(cache).total.fichiers == 0
    assert (cache / "a-moi.txt").read_text(encoding="utf-8") == "garde"
    assert (cache / "binaires" / "rapport.pdf").is_file()
    assert (cache / "pages" / "mes scans" / "p1.jpg").is_file()


def test_une_ecriture_concurrente_garde_la_cible_deja_ecrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sous Windows, une cible ouverte par un lecteur ne se remplace pas :
    elle a été écrite entre-temps, on la garde et rien ne traîne."""
    from archives_tool.api.services import texte_extraction

    cible = tmp_path / "pages" / "1.json"
    cible.parent.mkdir()
    cible.write_text("deja", encoding="utf-8")

    def refuse(*args: object) -> None:
        raise PermissionError("ouverte ailleurs")

    monkeypatch.setattr(texte_extraction.os, "replace", refuse)
    ecrire_atomique(cible, lambda c: c.write_text("neuf", encoding="utf-8"))
    assert cible.read_text(encoding="utf-8") == "deja"
    assert list(cible.parent.iterdir()) == [cible]
    cible.unlink()
    with pytest.raises(PermissionError):
        ecrire_atomique(cible, lambda c: c.write_text("neuf", encoding="utf-8"))


# --- web --------------------------------------------------------------------------


def _remplir(s: Session) -> None:
    fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
    seul_pdf = make_item(fonds, "PF-2")
    avec_image = make_item(fonds, "PF-3")
    s.add_all([seul_pdf, avec_image])
    s.flush()
    s.add_all(
        [
            Fichier(
                item_id=seul_pdf.id,
                nom_fichier="num.pdf",
                racine="scans",
                chemin_relatif="num.pdf",
                ordre=1,
            ),
            Fichier(
                item_id=seul_pdf.id,
                nom_fichier="num.xls",
                racine="scans",
                chemin_relatif="num.xls",
                ordre=2,
            ),
            Fichier(
                item_id=avec_image.id,
                nom_fichier="p_01.jpg",
                iiif_url_nakala="https://api.nakala.fr/iiif/10.34847/nkl.y/"
                + "1" * 40
                + "/info.json",
                ordre=1,
            ),
            Fichier(
                item_id=avec_image.id,
                nom_fichier="n.pdf",
                iiif_url_nakala=f"https://api.nakala.fr/data/10.34847/nkl.y/{SHA}",
                ordre=2,
            ),
        ]
    )
    s.commit()


@pytest.fixture
def base(tmp_path: Path, racine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ecrire_pdf(racine / "num.pdf", PAGES)
    db = tmp_path / "pages.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        _remplir(s)
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "testeur", "racines": {"scans": str(racine)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _session(db: Path) -> Session:
    return creer_session_factory(creer_engine(db))()


def _id(db: Path, nom: str) -> int:
    with _session(db) as s:
        return s.scalar(select(Fichier.id).where(Fichier.nom_fichier == nom))


def test_web_la_pyramide_d_une_page_et_ses_deux_niveaux(base: Path) -> None:
    client = TestClient(app)
    fid = _id(base, "num.pdf")
    r = client.get(f"/item/PF-2/fichiers/{fid}/pages/2.json?fonds=PF")
    assert r.status_code == 200, r.text
    infos = r.json()
    assert infos["type"] == "legacy-image-pyramid"
    assert (infos["page"], infos["nb_pages"], infos["dpi"]) == (2, 3, 300)
    assert (infos["largeur_px"], infos["hauteur_px"]) == (2550, 3300)
    assert [(n["width"], n["height"]) for n in infos["levels"]] == [
        (1275, 1650),
        (2550, 3300),
    ]
    moitie = client.get(infos["levels"][0]["url"])
    assert moitie.status_code == 200
    assert moitie.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(moitie.content)).size == (1275, 1650)
    assert (base.with_name("pages.db.cache") / "pages").is_dir()  # à côté de la base


@pytest.mark.parametrize(
    ("chemin", "statut"),
    [
        ("pages/4.json", 404),  # page absente
        ("pages/1/geante.jpg", 404),  # niveau inconnu
    ],
)
def test_web_une_page_ou_un_niveau_absent_donne_404(
    base: Path, chemin: str, statut: int
) -> None:
    fid = _id(base, "num.pdf")
    assert (
        TestClient(app).get(f"/item/PF-2/fichiers/{fid}/{chemin}?fonds=PF").status_code
        == statut
    )


def test_web_seul_un_pdf_de_l_item_se_rend(base: Path) -> None:
    client = TestClient(app)
    xls = _id(base, "num.xls")
    pdf_autre_item = _id(base, "n.pdf")
    assert (
        client.get(f"/item/PF-2/fichiers/{xls}/pages/1.json?fonds=PF").status_code
        == 404
    )
    assert (
        client.get(
            f"/item/PF-2/fichiers/{pdf_autre_item}/pages/1.json?fonds=PF"
        ).status_code
        == 404
    )


def test_web_un_pdf_injoignable_donne_503(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    originale = routes_pages.acces_pages

    def sans_reseau(config: ConfigLocale) -> AccesBinaires:
        acces = originale(config)
        return AccesBinaires(
            racines=acces.racines,
            cache=acces.cache,
            transport=_FauxNakala(statut=500).transport,
        )

    monkeypatch.setattr(routes_pages, "acces_pages", sans_reseau)
    fid = _id(base, "n.pdf")
    r = TestClient(app).get(f"/item/PF-3/fichiers/{fid}/pages/1.json?fonds=PF")
    assert r.status_code == 503
    assert "500" in r.json()["detail"]


def test_web_un_rendu_impossible_donne_422(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from archives_tool.api.services import pages_pdf

    def casse(*args: object) -> None:
        raise RuntimeError("pdfium")

    monkeypatch.setattr(pages_pdf, "rendre_page", casse)
    fid = _id(base, "num.pdf")
    r = TestClient(app).get(f"/item/PF-2/fichiers/{fid}/pages/1/moitie.jpg?fonds=PF")
    assert r.status_code == 422
    assert r.json()["detail"] == "Page impossible à rendre."


# --- annotations par page ---------------------------------------------------------------


def test_web_une_annotation_vise_sa_page(base: Path) -> None:
    client = TestClient(app)
    fid = _id(base, "num.pdf")
    entete = {"X-ColleC-Requete": "1"}
    corps = [{"type": "TextualBody", "purpose": "tagging", "value": "Cesc"}]
    r = client.post(
        f"/api/fichiers/{fid}/annotations?page=2",
        json={"selecteur": RECT, "corps": corps},
        headers=entete,
    )
    assert r.status_code == 201, r.text
    assert r.json()["target"]["source"].endswith(f"/api/fichiers/{fid}#page=2")
    # La forme W3C dit sa page par le fragment de la source.
    w3c = {
        "target": {
            "source": f"http://x/api/fichiers/{fid}#page=3",
            "selector": {"type": "FragmentSelector", "value": RECT},
        },
        "body": corps,
    }
    assert (
        client.post(
            f"/api/fichiers/{fid}/annotations", json=w3c, headers=entete
        ).status_code
        == 201
    )

    def pages(n: int) -> int:
        return len(
            client.get(f"/api/fichiers/{fid}/annotations?page={n}").json()["items"]
        )

    assert (pages(1), pages(2), pages(3)) == (0, 1, 1)
    with _session(base) as s:
        assert sorted(a.page for a in s.scalars(select(AnnotationRegion))) == [2, 3]


def test_web_une_annotation_sur_une_image_reste_en_page_1(base: Path) -> None:
    client = TestClient(app)
    image = _id(base, "p_01.jpg")
    r = client.post(
        f"/api/fichiers/{image}/annotations?page=2",
        json={
            "selecteur": RECT,
            "corps": [{"type": "TextualBody", "purpose": "tagging", "value": "x"}],
        },
        headers={"X-ColleC-Requete": "1"},
    )
    assert r.status_code == 400
    assert "page" in r.json()["erreurs"]


# --- index : la page d'un PDF ----------------------------------------------------------


def test_web_une_piece_se_place_sur_une_page_du_pdf(base: Path) -> None:
    client = TestClient(app)
    fid = _id(base, "num.pdf")
    page_index = client.get("/item/PF-2/index?fonds=PF").text
    assert 'name="page"' in page_index and "(préciser la page)" in page_index

    def saisir(page: str):  # noqa: ANN202
        return client.post(
            "/item/PF-2/index/participations?fonds=PF",
            data={
                "nom": "Cesc",
                "role": "Dessin",
                "type_piece": "Dessin",
                "fichier_id": str(fid),
                "page": page,
            },
            follow_redirects=False,
        )

    refus = saisir("5")
    assert refus.status_code == 303 and "erreur=" in refus.headers["location"]
    assert saisir("2").status_code == 303
    with _session(base) as s:
        (e,) = s.scalars(select(Emplacement)).all()
        assert (e.fichier_id, e.page) == (fid, 2)
    index = client.get("/item/PF-2/index?fonds=PF").text
    assert "num.pdf — p. 2" in index and "Tracer la zone" in index
    assert 'href="/lire/PF/PF-2?fichier=1&amp;page=2"' in index  # vers la page


def test_web_la_page_ne_vaut_que_pour_un_pdf(base: Path) -> None:
    client = TestClient(app)
    image = _id(base, "p_01.jpg")
    r = client.post(
        "/item/PF-3/index/participations?fonds=PF",
        data={"nom": "Oski", "role": "Dessin", "fichier_id": str(image), "page": "4"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    with _session(base) as s:
        assert s.scalar(select(Emplacement.page)) == 1


# --- visionneuse page par page ----------------------------------------------------------


def test_web_la_liseuse_montre_un_pdf_seul_page_par_page(base: Path) -> None:
    client = TestClient(app)
    fid = _id(base, "num.pdf")
    r = client.get("/lire/PF/PF-2?page=2")
    assert r.status_code == 200
    assert f'data-pages-pdf="{fid}"' in r.text
    assert f"/item/PF-2/fichiers/{fid}/pages/2.json?fonds=PF" in r.text
    assert "page=1" in r.text and "page=3" in r.text  # précédente, suivante
    assert "vue=pdf" in r.text
    entier = client.get("/lire/PF/PF-2?page=2&vue=pdf").text
    assert "data-pdf-url" in entier and "data-page-par-page" in entier


def test_web_la_visionneuse_de_catalogage_annote_une_page_de_pdf(base: Path) -> None:
    r = TestClient(app).get("/item/PF-2/visionneuse?fonds=PF&page=3")
    assert r.status_code == 200
    assert "/pages/3.json?fonds=PF" in r.text
    assert "data-annoter-toggle" in r.text


def test_web_un_pdf_a_cote_des_images_reste_dans_pdfjs(base: Path) -> None:
    r = TestClient(app).get("/item/PF-3/visionneuse?fonds=PF&fichier_courant=2")
    assert r.status_code == 200
    assert "data-pdf-url" in r.text and "data-pages-pdf" not in r.text


# --- CLI --------------------------------------------------------------------------------


def test_cli_cache_etat_puis_vider_en_simulation_d_abord(base: Path) -> None:
    client = TestClient(app)
    fid = _id(base, "num.pdf")
    assert (
        client.get(f"/item/PF-2/fichiers/{fid}/pages/1/moitie.jpg?fonds=PF").status_code
        == 200
    )
    options = ["--db-path", str(base), "--config", str(base.with_name("config.yaml"))]
    runner = CliRunner()

    etat = runner.invoke(cli_app, ["cache", "etat", *options])
    assert etat.exit_code == 0, etat.output
    assert "pages rendues : 3 fichier(s)" in etat.output

    simule = runner.invoke(cli_app, ["cache", "vider", *options])
    assert simule.exit_code == 0 and "Simulation" in simule.output
    assert (base.with_name("pages.db.cache") / "pages").is_dir()

    vide = runner.invoke(cli_app, ["cache", "vider", "--no-dry-run", *options])
    assert vide.exit_code == 0 and "Cache vidé" in vide.output
    assert not (base.with_name("pages.db.cache") / "pages").exists()
