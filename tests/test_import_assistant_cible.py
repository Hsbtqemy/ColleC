"""Assistant d'import : fonds existant et collection cible (ORG-1)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services import import_web
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Base, Collection, Item, ItemCollection, SessionImport

CSV_DEMO = b"Cote;Titre;Date\nHK-1;Numero 1;1960\nHK-2;Numero 2;1961\n"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    chemin = tmp_path / "base.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="AUTRE", titre="Autre fonds"))
        creer_collection_libre(
            s, FormulaireCollection(cote="AUTRE-S", titre="Séries", fonds_id=fonds.id)
        )
    engine.dispose()
    return chemin


@pytest.fixture
def client(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    monkeypatch.setenv("ARCHIVES_DB", str(db_path))
    monkeypatch.setattr(import_web, "RACINE_IMPORT_TMP", tmp_path / "import_tmp")
    return TestClient(app)


def _lire(db_path: Path, requete):
    engine = creer_engine(db_path)
    with creer_session_factory(engine)() as s:
        resultat = list(s.scalars(requete).all())
        for r in resultat:
            if not isinstance(r, str):
                s.expunge(r)
    engine.dispose()
    return resultat


def _session(db_path: Path) -> SessionImport:
    (session,) = _lire(db_path, select(SessionImport))
    return session


def _nouvelle_session(client: TestClient, **cible: str) -> int:
    cree = client.post("/import/nouveau", data=cible, follow_redirects=False)
    sid = int(cree.headers["location"].rstrip("/").split("/import/")[1])
    client.post(
        f"/import/{sid}/tableur",
        files={"fichier": ("inv.csv", CSV_DEMO, "text/csv")},
        data={"feuille": ""},
    )
    return sid


def _jusqu_a_l_apercu(client: TestClient, sid: int, cible: dict[str, str]) -> None:
    resp = client.post(f"/import/{sid}/fonds", data=cible, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    client.post(f"/import/{sid}/mapping", data={"cible": ["cote", "titre", "__meta__"]})
    client.post(
        f"/import/{sid}/fichiers",
        data={"racine": "", "motif_chemin": "", "type_motif": "template"},
    )


VERS_AUTRE_S1 = {
    "mode": "existant",
    "fonds_existant": "AUTRE",
    "collection_cote": "AUTRE-S1",
    "collection_titre": "Série 1",
    "collection_parent": "AUTRE-S",
}


# --- Étape fonds --------------------------------------------------------------


def test_etape_fonds_propose_les_fonds_existants(client: TestClient) -> None:
    sid = _nouvelle_session(client)
    resp = client.get(f"/import/{sid}/fonds")
    assert resp.status_code == 200
    assert 'name="mode" value="existant"' in resp.text
    assert '<option value="AUTRE">' in resp.text
    assert 'name="collection_cote"' in resp.text


def test_fonds_existant_et_nouvelle_collection_enregistres(
    client: TestClient, db_path: Path
) -> None:
    sid = _nouvelle_session(client)
    resp = client.post(
        f"/import/{sid}/fonds", data=VERS_AUTRE_S1, follow_redirects=False
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/import/{sid}/mapping"
    session = _session(db_path)
    assert session.fonds_data is None
    assert session.cible_data == {
        "fonds_existant": "AUTRE",
        "collection_cible": {
            "cote": "AUTRE-S1",
            "titre": "Série 1",
            "parent": "AUTRE-S",
        },
    }


@pytest.mark.parametrize(
    ("donnees", "attendu"),
    [
        ({"mode": "existant", "fonds_existant": ""}, "Choisir le fonds"),
        ({"mode": "nouveau", "cote": "AUTRE", "titre": "Doublon"}, "existe déjà"),
        (
            {
                "mode": "existant",
                "fonds_existant": "AUTRE",
                "collection_cote": "AUTRE-S9",
            },
            "un titre est requis",
        ),
        (
            {
                "mode": "existant",
                "fonds_existant": "AUTRE",
                "collection_titre": "Sans cote",
            },
            "La cote de la collection est requise",
        ),
    ],
)
def test_cible_invalide_reaffiche_l_etape(
    client: TestClient, db_path: Path, donnees: dict[str, str], attendu: str
) -> None:
    sid = _nouvelle_session(client)
    resp = client.post(f"/import/{sid}/fonds", data=donnees)
    assert resp.status_code == 400
    assert attendu in resp.text
    assert _session(db_path).etape == "fonds"


def test_fragment_des_collections_du_fonds(client: TestClient) -> None:
    sid = _nouvelle_session(client)
    resp = client.get(f"/import/{sid}/fonds/collections?fonds_existant=AUTRE")
    assert resp.status_code == 200
    assert '<datalist id="collections-cotes">' in resp.text
    assert '<option value="AUTRE-S">' in resp.text
    # La miroir est proposée comme cote, pas comme parent.
    assert 'name="collection_parent"' in resp.text
    assert resp.text.count('value="AUTRE"') == 1


# --- Bouton « Importer ici » ----------------------------------------------------


def test_importer_ici_preremplit_la_cible(client: TestClient, db_path: Path) -> None:
    sid = _nouvelle_session(client, fonds="AUTRE", collection="AUTRE-S")
    assert _session(db_path).cible_data == {
        "fonds_existant": "AUTRE",
        "collection_cible": {"cote": "AUTRE-S"},
    }
    resp = client.get(f"/import/{sid}/fonds")
    assert 'name="mode" value="existant"\n               checked' in resp.text
    assert '<option value="AUTRE" selected>' in resp.text
    assert 'value="AUTRE-S"\n               class="champ-texte"' in resp.text


def test_importer_ici_ignore_un_fonds_inconnu(
    client: TestClient, db_path: Path
) -> None:
    _nouvelle_session(client, fonds="NULLEPART")
    assert _session(db_path).cible_data is None


def test_boutons_importer_ici(client: TestClient) -> None:
    page_fonds = client.get("/fonds/AUTRE").text
    assert 'id="importer-ici"' in page_fonds
    assert '<input type="hidden" name="fonds" value="AUTRE">' in page_fonds

    page_collection = client.get("/collection/AUTRE-S?fonds=AUTRE").text
    assert 'id="importer-ici"' in page_collection
    assert '<input type="hidden" name="collection" value="AUTRE-S">' in page_collection

    page_miroir = client.get("/collection/AUTRE?fonds=AUTRE").text
    assert 'id="importer-ici"' in page_miroir
    assert 'name="collection"' not in page_miroir


# --- Aperçu et exécution --------------------------------------------------------


def test_import_vers_une_nouvelle_collection_d_un_fonds_existant(
    client: TestClient, db_path: Path
) -> None:
    sid = _nouvelle_session(client)
    _jusqu_a_l_apercu(client, sid, VERS_AUTRE_S1)

    apercu = client.get(f"/import/{sid}/apercu")
    assert apercu.status_code == 200
    assert "(existant)" in apercu.text
    assert "AUTRE-S1</strong>\n            (nouvelle)" in apercu.text

    resp = client.post(f"/import/{sid}/executer", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/collection/AUTRE-S1?fonds=AUTRE"

    (cible,) = _lire(db_path, select(Collection).where(Collection.cote == "AUTRE-S1"))
    (parent,) = _lire(db_path, select(Collection).where(Collection.cote == "AUTRE-S"))
    assert cible.parent_id == parent.id
    cotes = _lire(
        db_path,
        select(Item.cote)
        .join(ItemCollection, ItemCollection.item_id == Item.id)
        .where(ItemCollection.collection_id == cible.id),
    )
    assert sorted(cotes) == ["HK-1", "HK-2"]

    fait = client.get(f"/import/{sid}/apercu")
    assert 'la collection <span class="font-mono">AUTRE-S1</span>' in fait.text


def test_cote_deja_prise_bloque_l_import(client: TestClient, db_path: Path) -> None:
    engine = creer_engine(db_path)
    with creer_session_factory(engine)() as s:
        (fonds_id,) = s.scalars(
            select(Collection.fonds_id).where(Collection.cote == "AUTRE-S")
        ).all()
        creer_item(s, FormulaireItem(cote="HK-2", titre="Déjà là", fonds_id=fonds_id))
    engine.dispose()

    sid = _nouvelle_session(client)
    _jusqu_a_l_apercu(client, sid, VERS_AUTRE_S1)
    apercu = client.get(f"/import/{sid}/apercu")
    assert "déjà présente(s) dans le fonds AUTRE : HK-2" in apercu.text

    resp = client.post(f"/import/{sid}/executer", follow_redirects=False)
    assert resp.status_code == 400
    assert _lire(db_path, select(Item.cote)) == ["HK-2"]
    assert _lire(db_path, select(Collection).where(Collection.cote == "AUTRE-S1")) == []
