"""Routes de la synchronisation de l'organisation avec Nakala (ORG-1).

Fonds PR (miroir déposée) › Por Favor PF (déposée) › T1 PF-T (pas
déposée) ; Axe AX (déposée). PR-1, déposé, est dans T1. Sur Nakala, PR-1
est dans la miroir et dans AX, pas dans PF. Les deux clients Nakala de la
route sont remplacés par un même état simulé.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

import archives_tool.api.routes.nakala_web as nakala_web
from _faux_nakala import AX, D1, MIROIR, PF, amorcer_fonds_organise, client_simule
from _helpers import texte_visible
from archives_tool.api.main import app
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Collection


@pytest.fixture
def contexte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def _faire(*, miroir_deposee: bool = True):
        db, nakala = amorcer_fonds_organise(tmp_path, miroir_deposee=miroir_deposee)
        cfg = tmp_path / "config.yaml"
        cfg.write_text(
            yaml.safe_dump(
                {
                    "utilisateur": "test",
                    "nakala": {
                        "base_url": "https://apitest.nakala.fr",
                        "api_key": "01234567-89ab-cdef-0123-456789abcdef",
                    },
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
        monkeypatch.setenv("ARCHIVES_DB", str(db))

        monkeypatch.setattr(nakala_web, "ClientLectureNakala", client_simule(nakala))
        monkeypatch.setattr(nakala_web, "NakalaEcritureClient", client_simule(nakala))
        return TestClient(app), nakala, db

    return _faire


def _id_collection(db: Path, cote: str) -> int:
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        cid = s.scalar(select(Collection.id).where(Collection.cote == cote))
    engine.dispose()
    return cid


def test_l_apercu_propose_sans_rien_ecrire(contexte) -> None:
    client, nakala, db = contexte()
    r = client.get("/nakala/organisation?fonds=PR")
    assert r.status_code == 200
    texte = texte_visible(r.text)
    # Création cochée par défaut, détachement décoché.
    assert f'name="creer" value="{_id_collection(db, "PF-T")}" checked' in r.text
    cle = f"{_id_item(db)}:{_id_collection(db, 'AX')}"
    assert f'name="detacher" value="{cle}">' in r.text
    assert "PR-1 → PF , PF-T (à créer)" in texte
    assert "Retirer PR-1 de AX" in texte
    assert "plus aucun item de ColleC" in texte
    assert nakala.ecritures == []


def test_confirmer_applique_puis_montre_ce_qui_reste(contexte) -> None:
    client, nakala, db = contexte()
    r = client.post(
        "/nakala/organisation",
        data={"fonds": "PR", "creer": [str(_id_collection(db, "PF-T"))]},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/nakala/organisation?fonds=PR&faits=1")
    assert "creees=1" in r.headers["location"]
    nouvelle = [d for d in nakala.collections if "nouvelle" in d]
    assert len(nouvelle) == 1
    assert sorted(nakala.lire_collections_depot(D1)) == sorted(
        [MIROIR, PF, AX, nouvelle[0]]
    )

    suite = texte_visible(client.get(r.headers["location"]).text)
    assert "Synchronisation faite : 1 collection(s) créée(s)" in suite
    # Le détachement non coché reste proposé.
    assert "Retirer PR-1 de AX" in suite


def test_sans_case_cochee_rien_n_est_cree_ni_detache(contexte) -> None:
    client, nakala, _ = contexte()
    r = client.post(
        "/nakala/organisation", data={"fonds": "PR"}, follow_redirects=False
    )
    assert r.status_code == 303
    assert not any(e[0] in ("creer", "detacher") for e in nakala.ecritures)
    assert ("rattacher", D1, (PF,)) in nakala.ecritures


def test_un_detachement_coche_est_fait(contexte) -> None:
    client, nakala, db = contexte()
    cle = f"{_id_item(db)}:{_id_collection(db, 'AX')}"
    client.post(
        "/nakala/organisation",
        data={"fonds": "PR", "detacher": [cle]},
        follow_redirects=False,
    )
    assert AX not in nakala.lire_collections_depot(D1)
    assert nakala.collections[AX]["membres"] == set()


def test_sans_miroir_deposee_retour_au_fonds(contexte) -> None:
    client, _, _ = contexte(miroir_deposee=False)
    r = client.get("/nakala/organisation?fonds=PR", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/fonds/PR?nakala_erreur=")


def test_la_page_du_fonds_propose_la_synchronisation(contexte) -> None:
    client, _, _ = contexte()
    r = client.get("/fonds/PR")
    assert 'href="/nakala/organisation?fonds=PR"' in r.text


def _id_item(db: Path) -> int:
    from archives_tool.models import Item

    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        iid = s.scalar(select(Item.id).where(Item.cote == "PR-1"))
    engine.dispose()
    return iid
