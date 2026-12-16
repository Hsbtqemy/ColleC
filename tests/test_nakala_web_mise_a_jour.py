"""Mise à jour depuis Nakala, côté web (ORG-1, § 6) : boutons, aperçu, cases.

Même fonds que `test_nakala_mise_a_jour.py` (SOM / MAN / AS-*), client Nakala
simulé ; aucune requête réseau.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

import archives_tool.api.routes.nakala_web as nakala_web
from archives_tool.api.main import app
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Item
from test_nakala_mise_a_jour import (
    COUCHE_COLLEC,
    amorcer_fonds_tiers,
    couche_collec,
    nakala_apres,
    poser_couche_collec,
)


def _base(tmp_path: Path) -> Path:
    chemin = tmp_path / "test.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as session:
        amorcer_fonds_tiers(session)
    engine.dispose()
    return chemin


def _client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lecture_seule: bool = False
) -> TestClient:
    cfg = tmp_path / "config.yaml"
    data = {
        "utilisateur": "testweb",
        "lecture_seule": lecture_seule,
        "nakala": {"base_url": "https://apitest.nakala.fr"},
    }
    cfg.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    monkeypatch.setenv("ARCHIVES_DB", str(_base(tmp_path)))
    nakala = nakala_apres()
    monkeypatch.setattr(nakala_web, "ClientLectureNakala", lambda *a, **k: nakala)
    return TestClient(app)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    return _client(tmp_path, monkeypatch)


def _item(tmp_path: Path, cote: str) -> Item | None:
    engine = creer_engine(tmp_path / "test.db")
    with creer_session_factory(engine)() as session:
        item = session.scalar(select(Item).where(Item.cote == cote))
        if item is not None:
            session.expunge(item)
    engine.dispose()
    return item


def test_boutons_sur_le_fonds_et_la_collection(client: TestClient) -> None:
    r = client.get("/fonds/SOM")
    assert "/nakala/mise-a-jour?fonds=SOM" in r.text
    r = client.get("/collection/MAN", params={"fonds": "SOM"})
    assert r.status_code == 200
    assert "/nakala/mise-a-jour?fonds=SOM&collection=MAN" in r.text


def test_pas_de_bouton_sur_une_collection_sans_doi(client: TestClient) -> None:
    r = client.get("/collection/SOM", params={"fonds": "SOM"})  # la miroir
    assert r.status_code == 200
    assert "Mettre à jour depuis Nakala" not in r.text


def test_l_apercu_montre_les_cases_sans_rien_ecrire(
    client: TestClient, tmp_path: Path
) -> None:
    r = client.get("/nakala/mise-a-jour", params={"fonds": "SOM"})
    assert r.status_code == 200
    texte = r.text
    assert 'id="mise-a-jour-items"' in texte
    # Lecture seule cochée, modifiable décochée.
    assert 'name="ecrire" value="AS-aaa1" checked' in texte
    assert 'name="ecrire" value="AS-bbb2" >' in texte
    assert 'name="creer" value="10.34847/nkl.ccc3" checked' in texte
    assert 'id="mise-a-jour-droits"' in texte
    assert 'id="mise-a-jour-collections"' in texte
    assert 'id="mise-a-jour-retirees"' in texte and "AS-ddd4" in texte
    assert _item(tmp_path, "AS-aaa1").titre == "Carta 1"
    assert _item(tmp_path, "AS-ccc3") is None


def test_appliquer_ecrit_seulement_les_cases_cochees(
    client: TestClient, tmp_path: Path
) -> None:
    db = tmp_path / "test.db"
    poser_couche_collec(db, "AS-bbb2")
    r = client.post(
        "/nakala/mise-a-jour",
        data={"fonds": "SOM", "ecrire": ["AS-bbb2"]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/nakala/mise-a-jour?fonds=SOM&faits=1")
    assert "items=1" in r.headers["location"] and "creees=0" in r.headers["location"]
    assert _item(tmp_path, "AS-bbb2").titre == "Carta segunda"
    assert couche_collec(db, "AS-bbb2") == {**COUCHE_COLLEC, "note_collec": "vu"}
    assert _item(tmp_path, "AS-aaa1").titre == "Carta 1"
    assert _item(tmp_path, "AS-ccc3") is None  # case « creer » absente
    # Le bilan s'affiche au-dessus de ce qui reste.
    r = client.get(r.headers["location"])
    assert "Mise à jour faite : 1 item(s) réécrit(s)" in r.text
    assert 'name="ecrire" value="AS-aaa1"' in r.text
    assert 'name="ecrire" value="AS-bbb2"' not in r.text  # plus rien à tirer


def test_appliquer_une_collection_revient_sur_son_apercu(
    client: TestClient, tmp_path: Path
) -> None:
    r = client.post(
        "/nakala/mise-a-jour",
        data={"fonds": "SOM", "collection": "MAN", "creer": ["10.34847/nkl.ccc3"]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "fonds=SOM&collection=MAN&faits=1" in r.headers["location"]
    assert _item(tmp_path, "AS-ccc3") is not None


def test_une_collection_sans_doi_renvoie_sur_sa_page_avec_l_erreur(
    client: TestClient,
) -> None:
    r = client.get(
        "/nakala/mise-a-jour",
        params={"fonds": "SOM", "collection": "SOM"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/collection/SOM?fonds=SOM&nakala_erreur=")
    r = client.get(r.headers["location"])
    assert 'role="alert"' in r.text


def test_en_lecture_seule_pas_de_bouton_d_envoi(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch, lecture_seule=True)
    r = client.get("/nakala/mise-a-jour", params={"fonds": "SOM"})
    assert r.status_code == 200
    assert "Mise à jour désactivée (mode lecture seule)" in r.text
    r = client.post("/nakala/mise-a-jour", data={"fonds": "SOM"})
    assert r.status_code == 423


def test_l_apercu_montre_les_fichiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AS-aaa1 a p1 (s1) et p2 (s2) ; sur Nakala, p1 est remplacé, p2
    retiré, p3 ajouté."""
    from archives_tool.models import Fichier
    from test_nakala_mise_a_jour import _Nakala, _donnee

    client = _client(tmp_path, monkeypatch)
    engine = creer_engine(tmp_path / "test.db")
    with creer_session_factory(engine)() as session:
        item = session.scalar(select(Item).where(Item.cote == "AS-aaa1"))
        for rang, (nom, sha1) in enumerate((("p1.jpg", "s1"), ("p2.jpg", "s2")), 1):
            session.add(
                Fichier(
                    item_id=item.id,
                    nom_fichier=nom,
                    ordre=rang,
                    sha1_nakala=sha1,
                    iiif_url_nakala=f"https://apitest.nakala.fr/iiif/x/{sha1}/info.json",
                )
            )
        session.commit()
    engine.dispose()
    brut = _donnee("aaa1", "Carta 1", ("amor", "exilio"))
    brut["files"] = [
        {"name": "p1.jpg", "sha1": "s1b"},
        {"name": "p3.jpg", "sha1": "s3"},
    ]
    nakala = _Nakala([brut], editables=[])
    monkeypatch.setattr(nakala_web, "ClientLectureNakala", lambda *a, **k: nakala)

    r = client.get("/nakala/mise-a-jour", params={"fonds": "SOM"})
    assert r.status_code == 200
    assert "fichier remplacé : <code>p1.jpg</code>" in r.text
    assert "fichier ajouté : <code>p3.jpg</code>" in r.text
    assert 'id="mise-a-jour-fichiers-signales"' in r.text
    assert "<code>p2.jpg</code> — retiré de Nakala" in r.text
