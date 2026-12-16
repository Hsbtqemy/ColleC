"""Chercher des collections publiques et les rapatrier ensemble dans un
nouveau fonds (ORG-1, § 5, décisions du 2026-12-16) : service, web, CLI."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from typer.testing import CliRunner

import archives_tool.api.routes.nakala_web as nakala_web
import archives_tool.cli._clients as clients_cli
from archives_tool.api.main import app
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.nakala_recherche import chercher_collections
from archives_tool.cli import app as cli_app
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Collection, Fonds, Item
from test_nakala_rapatriement_cibles import SOM_A, SOM_B, _Client

_NKL = "http://nakala.fr/terms#"
SOM_C = "10.34847/nkl.somc0003"


def _trouvee(doi: str, titre: str, n: int) -> dict:
    return {
        "identifier": doi,
        "status": "public",
        "metas": [{"propertyUri": f"{_NKL}title", "value": titre}],
        "datasIds": [f"d{i}" for i in range(n)],
    }


TROUVEES = [
    _trouvee(SOM_B, "Archivo Somers / Correspondencia", 1),
    _trouvee(SOM_A, "Archivo Somers / Manuscritos", 2),
    _trouvee(SOM_C, "Archivo Somers", 3),
]


class _Recherche(_Client):
    """Le client de `test_nakala_rapatriement_cibles`, plus la recherche
    (pages de `taille`)."""

    def __init__(self, trouvees: list[dict] = TROUVEES, total: int | None = None):
        super().__init__(
            {
                SOM_A: ("Archivo Somers / Manuscritos", None, ["m1", "commun"]),
                SOM_B: ("Archivo Somers / Correspondencia", None, ["c1", "commun"]),
                SOM_C: ("Archivo Somers", None, ["m1", "c1", "commun"]),
            }
        )
        self.trouvees = trouvees
        self.total = total if total is not None else len(trouvees)
        self.pages: list[int] = []

    def chercher_collections(self, texte, *, page=1, taille=25):
        self.pages.append(page)
        tranche = self.trouvees[(page - 1) * taille : page * taille]
        return {"totalResults": self.total, "datas": tranche}

    def fermer(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass


@pytest.fixture
def base(tmp_path: Path) -> Path:
    chemin = tmp_path / "test.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    engine.dispose()
    return chemin


def _session(base: Path):
    return creer_session_factory(creer_engine(base))()


# ---- service


def test_la_recherche_trie_par_titre_et_signale_le_deja_rapatrie(base: Path) -> None:
    with _session(base) as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="X", titre="X"))
        creer_collection_libre(
            s,
            FormulaireCollection(
                cote="MAN", titre="Man", doi_nakala=SOM_A, fonds_id=fonds.id
            ),
        )
        resultat = chercher_collections(s, _Recherche(), "Somers")
    assert [c.titre for c in resultat.collections] == [
        "Archivo Somers",
        "Archivo Somers / Correspondencia",
        "Archivo Somers / Manuscritos",
    ]
    assert [c.nb_donnees for c in resultat.collections] == [3, 1, 2]
    assert [c.deja_rapatriee for c in resultat.collections] == [None, None, "MAN"]
    assert resultat.titre_commun == "Archivo Somers" and not resultat.tronque


def test_la_recherche_lit_toutes_les_pages_jusqu_au_plafond(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import archives_tool.api.services.nakala_recherche as recherche

    monkeypatch.setattr(recherche, "_TAILLE_PAGE", 2)
    monkeypatch.setattr(recherche, "RESULTATS_MAX", 3)
    trouvees = [_trouvee(f"10.34847/nkl.c{i}", f"C{i}", 1) for i in range(5)]
    client = _Recherche(trouvees)
    with _session(base) as s:
        resultat = chercher_collections(s, client, "C")
    assert client.pages == [1, 2]
    assert len(resultat.collections) == 3 and resultat.tronque


def test_un_texte_vide_ne_cherche_rien(base: Path) -> None:
    client = _Recherche()
    with _session(base) as s:
        assert chercher_collections(s, client, "  ").collections == []
    assert client.pages == []


# ---- web


@pytest.fixture
def web(base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {"utilisateur": "t", "nakala": {"base_url": "https://apitest.nakala.fr"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    monkeypatch.setenv("ARCHIVES_DB", str(base))
    client = _Recherche()
    monkeypatch.setattr(nakala_web, "ClientLectureNakala", lambda *a, **k: client)
    return TestClient(app)


def test_la_page_nakala_propose_la_recherche(web: TestClient) -> None:
    r = web.get("/nakala")
    assert 'id="chercher-collections"' in r.text
    assert 'name="nouveau_fonds_cote"' in r.text


def test_la_page_de_resultats_coche_et_propose_le_titre(web: TestClient) -> None:
    r = web.get("/nakala/collections", params={"q": "Somers"})
    assert r.status_code == 200
    assert f'name="doi" value="{SOM_A}" id="doi-3"' in r.text
    assert r.text.count("checked") == 3
    assert 'name="nouveau_fonds_titre" class="champ-texte"' in r.text
    assert 'value="Archivo Somers"' in r.text


def test_une_recherche_vide_renvoie_sur_la_page_nakala(web: TestClient) -> None:
    r = web.get("/nakala/collections", params={"q": " "}, follow_redirects=False)
    assert r.status_code == 303 and "erreur=" in r.headers["location"]


def test_rapatrier_sans_rien_cocher_renvoie_sur_la_page_nakala(
    web: TestClient,
) -> None:
    r = web.get(
        "/nakala/rapatrier",
        params={"nouveau_fonds_cote": "SOM"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "au moins une collection" in unquote(r.headers["location"])
    page = web.get(r.headers["location"])
    assert page.status_code == 200 and "au moins une collection" in page.text


def test_cocher_puis_rapatrier_dans_un_nouveau_fonds(
    web: TestClient, base: Path
) -> None:
    params = [
        ("doi", SOM_A),
        ("doi", SOM_B),
        ("nouveau_fonds_cote", "SOM"),
        ("nouveau_fonds_titre", "Archivo Armonía Somers"),
    ]
    r = web.get("/nakala/rapatrier", params=params)
    assert r.status_code == 200
    assert "Fonds <strong>SOM</strong> (nouveau : « Archivo Armonía Somers »)" in r.text
    assert "arrivent à plat" in r.text
    assert 'name="nouveau_fonds_cote" value="SOM"' in r.text
    r = web.post(
        "/nakala/rapatrier",
        data={
            "doi": f"{SOM_A} {SOM_B}",
            "nouveau_fonds_cote": "SOM",
            "nouveau_fonds_titre": "Archivo Armonía Somers",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith("/fonds/SOM?")
    with _session(base) as s:
        fonds = s.scalar(select(Fonds).where(Fonds.cote == "SOM"))
        assert fonds.titre == "Archivo Armonía Somers"
        assert len(s.scalars(select(Item)).all()) == 3
        assert {
            c.cote
            for c in s.scalars(
                select(Collection).where(Collection.fonds_id == fonds.id)
            )
        } >= {"soma0001", "somb0002"}


def test_plusieurs_collections_sans_fonds_demandent_un_nouveau_fonds(
    web: TestClient,
) -> None:
    r = web.get(
        "/nakala/rapatrier",
        params=[("doi", SOM_A), ("doi", SOM_B)],
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "cote d'un nouveau fonds" in unquote(r.headers["location"])


# ---- CLI


def _options(base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {"utilisateur": "T", "nakala": {"base_url": "https://apitest.nakala.fr"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        clients_cli, "ClientLectureNakala", lambda *a, **k: _Recherche()
    )
    return ["--config", str(cfg), "--db-path", str(base)]


def test_cli_chercher_collections(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _options(base, tmp_path, monkeypatch)
    runner = CliRunner()
    r = runner.invoke(cli_app, ["nakala", "chercher-collections", "Somers", *options])
    assert r.exit_code == 0, r.output
    assert "3 collection(s) pour « Somers »" in r.output
    assert f"{SOM_A}      2 donnée(s)  Archivo Somers / Manuscritos" in r.output
    r = runner.invoke(
        cli_app,
        ["nakala", "chercher-collections", "Somers", "--format", "json", *options],
    )
    assert json.loads(r.output)["titre_commun"] == "Archivo Somers"


def test_cli_rapatrier_dans_un_nouveau_fonds(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _options(base, tmp_path, monkeypatch)
    args = ["nakala", "rapatrier-collection", SOM_A, SOM_B, "--nouveau-fonds", "SOM"]
    r = CliRunner().invoke(cli_app, [*args, *options])
    assert r.exit_code == 0, r.output
    assert "fonds 'SOM' (à créer)" in r.output
    r = CliRunner().invoke(
        cli_app, [*args, "--titre-fonds", "Archivo Somers", "--no-dry-run", *options]
    )
    assert r.exit_code == 0, r.output
    assert "fonds 'SOM' (créé)" in r.output
    with _session(base) as s:
        assert s.scalar(select(Fonds.titre).where(Fonds.cote == "SOM")) == (
            "Archivo Somers"
        )
