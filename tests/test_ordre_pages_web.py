"""Ordre des pages, côté web (ORD-1) : signal sur la fiche, aperçu par item,
collection et fonds, confirmation, annulation."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Item, LotOrdre
from test_ordre_pages import DESORDRE, _item, _pages


def _base(tmp_path: Path) -> Path:
    """PF-1 à remettre en ordre (dans la collection PF-1974), PF-2 en ordre,
    PF-3 sans proposition."""
    chemin = tmp_path / "test.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        un = _item(s, fonds, "PF-1", _pages(DESORDRE))
        un.titre = "Por Favor (1975) Num.1"
        _item(s, fonds, "PF-2", _pages([1, 2, 3]))
        _item(s, fonds, "PF-3", [*_pages([2, 1]), "couverture.jpg"])
        col = creer_collection_libre(
            s, FormulaireCollection(cote="PF-1974", titre="1974", fonds_id=fonds.id)
        )
        ajouter_item_a_collection(s, un.id, col.id)
        s.commit()
    engine.dispose()
    return chemin


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({"utilisateur": "Marie"}), encoding="utf-8")
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    chemin = _base(tmp_path)
    monkeypatch.setenv("ARCHIVES_DB", str(chemin))
    return chemin


@pytest.fixture
def client(base: Path) -> TestClient:
    return TestClient(app)


def _noms(base: Path, cote: str) -> list[str]:
    with creer_session_factory(creer_engine(base))() as s:
        item = s.scalar(select(Item).where(Item.cote == cote))
        return [f.nom_fichier for f in sorted(item.fichiers, key=lambda f: f.ordre)]


def _id(base: Path, cote: str) -> int:
    with creer_session_factory(creer_engine(base))() as s:
        return s.scalar(select(Item.id).where(Item.cote == cote))


def test_la_fiche_signale_des_pages_hors_ordre(client: TestClient) -> None:
    r = client.get("/item/PF-1?fonds=PF")
    assert r.status_code == 200
    assert "data-ordre-pages" in r.text and "rangées 2–6, 1" in r.text
    assert "/item/PF-1/ordre?fonds=PF" in r.text
    en_ordre = client.get("/item/PF-2?fonds=PF").text
    assert "data-ordre-pages" not in en_ordre
    # Le bouton « Ordre des pages » est là même quand tout est en ordre.
    assert 'href="/item/PF-2/ordre?fonds=PF"' in en_ordre
    assert "Ordre des pages" in en_ordre


def test_l_apercu_du_fonds_montre_sans_ecrire(client: TestClient, base: Path) -> None:
    avant = _noms(base, "PF-1")
    r = client.get("/fonds/PF/ordre")
    assert r.status_code == 200
    assert (
        '<code class="cellule-insecable">PF-1</code>' in r.text
        and "2–6, 1" in r.text
        and "1–6" in r.text
    )
    assert "PF-3</code> PF-3 — page sans numéro final" in r.text
    # Le titre aide à se repérer quand la cote est opaque (PF-d993wy90…).
    assert "<span>Por Favor (1975) Num.1</span>" in r.text
    assert '<code class="cellule-insecable">PF-1</code>' in r.text
    # Chaque item se vérifie avant de cocher, dans un nouvel onglet.
    for cote in ("PF-1", "PF-3"):
        assert f'href="/item/{cote}?fonds=PF" target="_blank"' in r.text
        assert f'href="/lire/PF/{cote}" target="_blank"' in r.text
    assert _noms(base, "PF-1") == avant
    assert "/fonds/PF/ordre" in client.get("/fonds/PF").text


def test_confirmer_puis_annuler_depuis_l_item(client: TestClient, base: Path) -> None:
    avant = _noms(base, "PF-1")
    r = client.post(
        "/item/PF-1/ordre?fonds=PF",
        data={"items": [str(_id(base, "PF-1"))]},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "lot=" in r.headers["location"]
    page = client.get(r.headers["location"])
    assert "data-ordre-fait" in page.text and "1 item(s) remis en ordre" in page.text
    # Revenir à ce qu'on consultait, sans détour (retour de QA du 2026-12-18).
    assert "← Item PF-1" in page.text
    assert 'href="/item/PF-1?fonds=PF" class="bouton">Revenir à la fiche' in page.text
    assert 'href="/lire/PF/PF-1" class="bouton">Ouvrir la liseuse' in page.text
    assert _noms(base, "PF-1")[2:8] == _pages([1, 2, 3, 4, 5, 6])
    fiche = client.get("/item/PF-1?fonds=PF").text
    assert "data-ordre-pages" not in fiche
    # Remis en ordre : la fiche garde un chemin vers l'aperçu, pour annuler.
    assert "data-ordre-tenu" in fiche
    assert 'href="/item/PF-1/ordre?fonds=PF">Voir ou annuler' in fiche
    assert 'id="ordre-lots" open' in client.get("/item/PF-1/ordre?fonds=PF").text

    with creer_session_factory(creer_engine(base))() as s:
        lot = s.scalar(select(LotOrdre))
        assert lot.portee == "item PF-1" and lot.cree_par == "Marie"
    r = client.post(
        f"/ordre-pages/lots/{lot.id}/annuler",
        data={"retour": "/item/PF-1/ordre?fonds=PF"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/item/PF-1/ordre?fonds=PF&annule=")
    annulee = client.get(r.headers["location"]).text
    assert "data-ordre-annule" in annulee and "Ouvrir la liseuse" in annulee
    assert "data-ordre-tenu" not in client.get("/item/PF-1?fonds=PF").text
    assert _noms(base, "PF-1") == avant
    again = client.post(f"/ordre-pages/lots/{lot.id}/annuler", data={"retour": "/"})
    assert again.status_code == 409


def test_une_case_decochee_rien_ne_change(client: TestClient, base: Path) -> None:
    avant = _noms(base, "PF-1")
    r = client.post("/fonds/PF/ordre", data={}, follow_redirects=False)
    assert r.headers["location"] == "/fonds/PF/ordre?lot="
    assert "aucun item coché" in client.get(r.headers["location"]).text
    assert _noms(base, "PF-1") == avant


def test_la_collection_et_ses_lots_annulables(client: TestClient, base: Path) -> None:
    r = client.get("/collection/PF-1974/ordre?fonds=PF")
    assert (
        r.status_code == 200 and '<code class="cellule-insecable">PF-1</code>' in r.text
    )
    assert "PF-2" not in r.text  # hors de la collection
    client.post(
        "/collection/PF-1974/ordre?fonds=PF",
        data={"items": [str(_id(base, "PF-1"))]},
    )
    fait = client.get("/collection/PF-1974/ordre?fonds=PF&lot=x").text
    assert "← Collection PF-1974" in fait
    # Le lot de la collection se retrouve, annulable, depuis le fonds.
    assert "remise(s) en ordre précédente(s)" in client.get("/fonds/PF/ordre").text
    assert (
        "/collection/PF-1974/ordre?fonds=PF"
        in client.get("/collection/PF-1974?fonds=PF").text
    )


def test_un_retour_hors_application_est_refuse(client: TestClient, base: Path) -> None:
    client.post("/fonds/PF/ordre", data={"items": [str(_id(base, "PF-1"))]})
    with creer_session_factory(creer_engine(base))() as s:
        lot_id = s.scalar(select(LotOrdre.id))
    r = client.post(
        f"/ordre-pages/lots/{lot_id}/annuler",
        data={"retour": "//ailleurs.example"},
        follow_redirects=False,
    )
    assert r.headers["location"].startswith("/?annule=")


def test_annuler_part_une_fois_et_la_garantie_se_lit(
    client: TestClient, base: Path
) -> None:
    """Audit IHM-1 : UI-09 (double clic sur « Annuler ») et UI-01 (phrase de
    garantie en gris 400, 2,5:1)."""
    r = client.post(
        "/fonds/PF/ordre",
        data={"items": [str(_id(base, "PF-1"))]},
        follow_redirects=False,
    )
    page = client.get(r.headers["location"]).text
    # Le bandeau du lot et la liste des remises précédentes : deux « Annuler ».
    formulaires = re.findall(r'<form[^>]*action="/ordre-pages/lots/[^"]+"[^>]*>', page)
    assert len(formulaires) == 2
    assert all("data-envoi-unique" in f for f in formulaires)
    assert "Rien n'est écrit tant que vous n'avez pas confirmé." in page
    assert "text-gray-400" not in page.split("<main", 1)[1]


def test_inconnus_en_404(client: TestClient) -> None:
    assert client.get("/item/X/ordre?fonds=PF").status_code == 404
    assert client.get("/fonds/X/ordre").status_code == 404
    assert client.post("/ordre-pages/lots/x/annuler").status_code == 404
