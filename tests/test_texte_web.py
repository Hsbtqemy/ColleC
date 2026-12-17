"""TRA-1, lot Texte — interface et CLI : aperçu puis écriture de
l'extraction, liseuse (pages seules, autres fichiers, texte en lecture),
recherche dans le texte des pages, saisie et verrou, rôle d'un fichier,
`archives-tool texte extraire`.

Item « à la Por Favor » : un tableur, trois images, le PDF complet (local,
écrit par `_pdf_factice`), un JSON. Base SQLite isolée par test.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from typer.testing import CliRunner

from _pdf_factice import ecrire_pdf
from archives_tool.api.main import app
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.cli import app as cli
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Fichier, Item, ItemCollection, PageFichier

PAGES = ["Primera página del número", None, "Tercera página, Franco"]
runner = CliRunner()


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    ecrire_pdf(scans / "num-2.pdf", PAGES)
    ecrire_pdf(scans / "seul.pdf", ["Un documento solo", "Segunda hoja"])
    db = tmp_path / "t.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="AS", titre="AS"))
        it = creer_item(
            s, FormulaireItem(cote="AS-001", titre="Número 2", fonds_id=f.id)
        )
        doc = creer_item(
            s, FormulaireItem(cote="AS-002", titre="Documento", fonds_id=f.id)
        )
        noms = ["num-2.xls", "num-2_01.jpg", "num-2_02.jpg", "num-2_03.jpg"]
        noms += ["num-2.pdf", "num-2.json"]
        for ordre, nom in enumerate(noms, 1):
            s.add(
                Fichier(
                    item_id=it.id,
                    nom_fichier=nom,
                    racine="scans",
                    chemin_relatif=nom,
                    ordre=ordre,
                )
            )
        s.add(
            Fichier(
                item_id=doc.id,
                nom_fichier="seul.pdf",
                racine="scans",
                chemin_relatif="seul.pdf",
                ordre=1,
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


def _session(db: Path):
    return creer_session_factory(creer_engine(db))()


def _fid(db: Path, nom: str) -> int:
    with _session(db) as s:
        return s.scalar(select(Fichier.id).where(Fichier.nom_fichier == nom))


def _page(db: Path, nom: str, numero: int = 1) -> PageFichier | None:
    with _session(db) as s:
        page = s.scalar(
            select(PageFichier)
            .join(Fichier)
            .where(Fichier.nom_fichier == nom, PageFichier.numero == numero)
        )
        if page is not None:
            s.expunge(page)
        return page


def _extraire(client: TestClient, cote: str = "AS-001") -> None:
    r = client.post(f"/item/{cote}/texte?fonds=AS", data={}, follow_redirects=False)
    assert r.status_code == 200


# --- aperçu et écriture ------------------------------------------------------


def test_l_apercu_montre_l_appariement_sans_rien_ecrire(base: Path) -> None:
    r = TestClient(app).get("/item/AS-001/texte?fonds=AS")
    assert r.status_code == 200
    assert 'data-appariement="accepte"' in r.text
    assert "Écrire 2 page(s)" in r.text
    assert r.text.count('data-verdict="ecrit"') == 2
    assert _page(base, "num-2_01.jpg") is None


def test_ecrire_puis_relancer_n_ecrit_plus_rien(base: Path) -> None:
    client = TestClient(app)
    r = client.post("/item/AS-001/texte?fonds=AS", data={}, follow_redirects=False)
    assert r.status_code == 200
    assert 'id="bilan-texte"' in r.text
    assert "2 page(s) écrite(s)" in r.text
    page = _page(base, "num-2_03.jpg")
    assert page.texte == "Tercera página, Franco"
    assert page.cree_par == "testeur"
    r = client.post("/item/AS-001/texte?fonds=AS", data={}, follow_redirects=False)
    assert "0 page(s) écrite(s)" in r.text


def test_la_notice_offre_le_texte_des_pages(base: Path) -> None:
    r = TestClient(app).get("/item/AS-001?fonds=AS")
    assert "/item/AS-001/texte?fonds=AS" in r.text


# --- liseuse -----------------------------------------------------------------


def test_la_liseuse_ne_montre_que_les_pages_et_offre_les_autres(base: Path) -> None:
    r = TestClient(app).get("/lire/AS/AS-001")
    assert r.status_code == 200
    vignettes = r.text.split('id="liste-vignettes-liseuse"')[1].split("</ul>")[0]
    assert vignettes.count("vignette-lien") == 3
    assert "num-2.pdf" not in vignettes
    autres = r.text.split('id="autres-fichiers"')[1].split("</section>")[0]
    for nom in ("num-2.xls", "num-2.pdf", "num-2.json"):
        assert nom in autres
    assert f"?autre={_fid(base, 'num-2.pdf')}" in autres
    assert "Page <span" in r.text and '/ <span class="font-tabular">3</span>' in r.text


def test_la_liseuse_montre_le_texte_de_l_image_en_lecture(base: Path) -> None:
    client = TestClient(app)
    _extraire(client)
    fid = _fid(base, "num-2_01.jpg")
    r = client.get("/lire/AS/AS-001?fichier=1")
    marqueur = f'data-texte-pages="{fid}"'
    assert marqueur in r.text
    i = r.text.index(marqueur)
    assert "open" in r.text[i : r.text.index(">", i)]
    assert "Primera página del número" in r.text
    assert 'name="texte"' not in r.text  # lecture seule
    # Page de dessin (image 2) : pas de texte ; le panneau, marqué sans texte,
    # est caché dans la disposition « Image » (lot 4).
    r = client.get("/lire/AS/AS-001?fichier=2")
    assert "data-sans-texte" in r.text and "Primera página" not in r.text
    # Le swap HTMX porte le texte de la nouvelle image dans la zone principale.
    fid3 = _fid(base, "num-2_03.jpg")
    r = client.get(f"/lire/AS/AS-001/visionneuse/{fid3}")
    assert r.text.index("Tercera página, Franco") > r.text.rfind("hx-swap-oob")


def test_un_document_s_ouvre_hors_sequence_a_la_bonne_page(base: Path) -> None:
    client = TestClient(app)
    _extraire(client, "AS-002")  # PDF seul : texte sur les pages du PDF
    with _session(base) as s:
        s.add(
            Fichier(
                item_id=s.scalar(select(Item.id).where(Item.cote == "AS-002")),
                nom_fichier="couv.jpg",
                racine="scans",
                chemin_relatif="couv.jpg",
                ordre=2,
            )
        )
        s.commit()
    fid = _fid(base, "seul.pdf")
    r = client.get(f"/lire/AS/AS-002?autre={fid}&page=2")
    assert r.status_code == 200
    assert 'data-page-initiale="2"' in r.text
    assert 'id="hors-sequence"' in r.text  # pas « Page 0 / 1 »
    assert 'data-texte-page="2"' in r.text
    i = r.text.index('data-texte-page="1"')
    assert "hidden" in r.text[i : r.text.index(">", i)]
    assert "Segunda hoja" in r.text
    # Le partial HTMX d'un document hors séquence le rend aussi.
    r = client.get(f"/lire/AS/AS-002/visionneuse/{fid}")
    assert 'class="visionneuse-pdf"' in r.text


# --- recherche ---------------------------------------------------------------


def test_le_texte_d_une_image_entre_dans_la_recherche(base: Path) -> None:
    client = TestClient(app)
    _extraire(client)
    r = client.get("/recherche?q=franco")
    assert r.status_code == 200
    bloc = r.text.split('id="resultats-pages"')[1].split("</section>")[0]
    assert "<mark>Franco</mark>" in bloc
    assert 'href="/lire/AS/AS-001?fichier=3"' in bloc
    assert "num-2_03.jpg" in bloc


def test_une_page_sans_image_garde_son_texte_sur_le_pdf(base: Path) -> None:
    with _session(base) as s:
        s.delete(s.scalar(select(Fichier).where(Fichier.nom_fichier == "num-2_01.jpg")))
        s.commit()
    client = TestClient(app)
    r = client.get("/item/AS-001/texte?fonds=AS")
    assert 'data-appariement="accepte"' in r.text
    assert "1 page(s) du PDF sans image (p. 1)" in r.text
    _extraire(client)
    fid = _fid(base, "num-2.pdf")
    r = client.get("/recherche?q=primera")
    assert f'href="/lire/AS/AS-001?autre={fid}&amp;page=1"' in r.text
    assert _page(base, "num-2_03.jpg").texte == "Tercera página, Franco"


def test_le_texte_d_une_page_de_pdf_ouvre_la_bonne_page(base: Path) -> None:
    client = TestClient(app)
    _extraire(client, "AS-002")
    r = client.get("/recherche?q=segunda")
    bloc = r.text.split('id="resultats-pages"')[1].split("</section>")[0]
    # Item fait d'un seul PDF : le PDF est dans la séquence (position 1).
    assert 'href="/lire/AS/AS-002?fichier=1&amp;page=2"' in bloc


def test_un_pdf_non_apparie_s_ouvre_hors_sequence(base: Path) -> None:
    with _session(base) as s:
        # Deux images au même numéro : l'appariement est refusé.
        image = s.scalar(select(Fichier).where(Fichier.nom_fichier == "num-2_02.jpg"))
        image.nom_fichier = "num-2-bis_01.jpg"
        s.commit()
    client = TestClient(app)
    r = client.get("/item/AS-001/texte?fonds=AS")
    assert 'data-appariement="refuse"' in r.text
    _extraire(client)
    fid = _fid(base, "num-2.pdf")
    r = client.get("/recherche?q=tercera")
    assert f'href="/lire/AS/AS-001?autre={fid}&amp;page=3"' in r.text


def test_la_recherche_dans_le_texte_respecte_la_portee(base: Path) -> None:
    client = TestClient(app)
    _extraire(client)
    _extraire(client, "AS-002")
    with _session(base) as s:
        fonds_id = s.scalar(select(Item.fonds_id).where(Item.cote == "AS-001"))
        col = creer_collection_libre(
            s, FormulaireCollection(cote="SEL", titre="Sélection", fonds_id=fonds_id)
        )
        s.add(
            ItemCollection(
                item_id=s.scalar(select(Item.id).where(Item.cote == "AS-002")),
                collection_id=col.id,
            )
        )
        s.commit()
        col_id = col.id
    r = client.get(f"/recherche?q=primera&collection_id={col_id}")
    assert 'id="resultats-pages"' not in r.text
    r = client.get(f"/recherche?q=documento&collection_id={col_id}")
    assert 'id="resultats-pages"' in r.text


def test_un_extrait_echappe_le_html_du_texte(base: Path) -> None:
    client = TestClient(app)
    fid = _fid(base, "num-2_01.jpg")
    client.post(
        f"/item/AS-001/fichiers/{fid}/pages/1/texte?fonds=AS",
        data={"texte": "trampa <script>alert(1)</script>"},
        follow_redirects=False,
    )
    r = client.get("/recherche?q=trampa")
    bloc = r.text.split('id="resultats-pages"')[1].split("</section>")[0]
    assert "<script>" not in bloc
    assert "&lt;script&gt;" in bloc


# --- saisie, verrou, rôle ----------------------------------------------------


def test_saisir_le_texte_d_une_page_et_la_verrouiller(base: Path) -> None:
    fid = _fid(base, "num-2_01.jpg")
    r = TestClient(app).post(
        f"/item/AS-001/fichiers/{fid}/pages/1/texte?fonds=AS",
        data={
            "texte": "Saisi à la main",
            "verrouillee": "true",
            "fichier_courant": "2",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].endswith("fichier_courant=2&page=1")
    page = _page(base, "num-2_01.jpg")
    assert (page.texte, page.texte_source, page.texte_touche) == (
        "Saisi à la main",
        "manuel",
        True,
    )
    assert page.verrouillee_par == "testeur"
    # L'extraction l'écarte ensuite.
    r = TestClient(app).get("/item/AS-001/texte?fonds=AS")
    assert "verrouillée, écartée" in r.text


def test_une_saisie_sur_une_version_perimee_rend_409(base: Path) -> None:
    client = TestClient(app)
    fid = _fid(base, "num-2_01.jpg")
    url = f"/item/AS-001/fichiers/{fid}/pages/1/texte?fonds=AS"
    client.post(url, data={"texte": "v1"}, follow_redirects=False)
    version = _page(base, "num-2_01.jpg").version
    client.post(url, data={"texte": "v2", "version": version}, follow_redirects=False)
    r = client.post(
        url, data={"texte": "v3", "version": version}, follow_redirects=False
    )
    assert r.status_code == 409
    assert _page(base, "num-2_01.jpg").texte == "v2"


def test_le_texte_se_saisit_sur_un_item_en_lecture_seule_sur_nakala(
    base: Path,
) -> None:
    with _session(base) as s:
        s.scalar(select(Item).where(Item.cote == "AS-001")).nakala_modifiable = False
        s.commit()
    fid = _fid(base, "num-2_01.jpg")
    r = TestClient(app).post(
        f"/item/AS-001/fichiers/{fid}/pages/1/texte?fonds=AS",
        data={"texte": "Couche ColleC"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert _page(base, "num-2_01.jpg").texte == "Couche ColleC"


def test_la_visionneuse_d_un_pdf_choisit_sa_page(base: Path) -> None:
    client = TestClient(app)
    _extraire(client, "AS-002")
    r = client.get("/item/AS-002/visionneuse?fonds=AS&fichier_courant=1&page=2")
    fid = _fid(base, "seul.pdf")
    assert f"/fichiers/{fid}/pages/2/texte" in r.text
    assert "Segunda hoja" in r.text
    assert "Source : couche texte du PDF" in r.text


def test_changer_le_role_d_un_fichier(base: Path) -> None:
    client = TestClient(app)
    fid = _fid(base, "num-2.pdf")
    r = client.post(
        f"/item/AS-001/fichiers/{fid}/role?fonds=AS",
        data={"role": "page", "fichier_courant": "5"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    r = client.get("/lire/AS/AS-001")
    vignettes = r.text.split('id="liste-vignettes-liseuse"')[1].split("</ul>")[0]
    assert "num-2.pdf" in vignettes
    r = client.post(
        f"/item/AS-001/fichiers/{fid}/role?fonds=AS",
        data={"role": "inconnu"},
        follow_redirects=False,
    )
    assert r.status_code == 400
    autre = _fid(base, "seul.pdf")
    r = client.post(
        f"/item/AS-001/fichiers/{autre}/role?fonds=AS",
        data={"role": "annexe"},
        follow_redirects=False,
    )
    assert r.status_code == 404


def test_les_ecritures_du_texte_sont_bloquees_en_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "ro.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "t", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    client = TestClient(app)
    fid = _fid(base, "num-2_01.jpg")
    assert client.post("/item/AS-001/texte?fonds=AS", data={}).status_code == 423
    r = client.post(
        f"/item/AS-001/fichiers/{fid}/pages/1/texte?fonds=AS", data={"texte": "x"}
    )
    assert r.status_code == 423
    assert _page(base, "num-2_01.jpg") is None


# --- CLI ---------------------------------------------------------------------


def _cli(base: Path, *args: str):
    config = Path(base).parent / "config.yaml"
    return runner.invoke(
        cli,
        ["texte", "extraire", *args, "--db-path", str(base), "--config", str(config)],
    )


def test_la_cli_simule_par_defaut(base: Path) -> None:
    resultat = _cli(base, "--fonds", "AS")
    assert resultat.exit_code == 0, resultat.output
    assert "apparié : num-2.pdf ↔ 3 images" in resultat.output
    assert "AS-001 : 2 à écrire, 1 sans texte" in resultat.output  # rien d'écrit
    assert "2 item(s), 4 page(s) à écrire" in resultat.output
    assert "--no-dry-run" in resultat.output
    assert _page(base, "num-2_01.jpg") is None


def test_la_cli_ecrit_avec_no_dry_run_puis_ne_reecrit_rien(base: Path) -> None:
    resultat = _cli(base, "--fonds", "AS", "--item", "AS-001", "--no-dry-run")
    assert resultat.exit_code == 0, resultat.output
    assert "1 item(s), 2 page(s) écrite(s)" in resultat.output
    assert "AS-001 : 2 écrite, 1 sans texte" in resultat.output
    assert _page(base, "num-2_01.jpg").cree_par == "testeur"
    resultat = _cli(base, "--fonds", "AS", "--item", "AS-001", "--no-dry-run")
    assert "0 page(s) écrite(s)" in resultat.output
    assert "2 inchangée" in resultat.output


@pytest.mark.parametrize(
    "args,code",
    [
        (["--item", "AS-001"], 2),  # la cote d'un item est unique par fonds
        ([], 2),
        (["--fonds", "INCONNU"], 1),
    ],
)
def test_la_cli_refuse_un_perimetre_invalide(
    base: Path, args: list[str], code: int
) -> None:
    resultat = _cli(base, *args)
    assert resultat.exit_code == code, resultat.output
