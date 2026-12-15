"""Arbre des collections dans l'interface (ORG-1) : page du fonds, choix du
parent, titre Nakala proposé.

Base : un fonds de presse PR, Por Favor (PF) et sous elle 1974 (PF-74),
elle-même mère de T1 (PF-74-T) ; un item dans T1, un directement dans PF.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
    definir_parent,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Base, Collection


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    chemin = tmp_path / "arbre.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PR", titre="Fonds de presse"))

        def libre(cote: str, titre: str, parent=None) -> Collection:
            col = creer_collection_libre(
                s, FormulaireCollection(cote=cote, titre=titre, fonds_id=fonds.id)
            )
            if parent is not None:
                definir_parent(s, col.id, parent.id)
            return col

        pf = libre("PF", "Por Favor")
        pf74 = libre("PF-74", "1974", pf)
        t1 = libre("PF-74-T", "T1", pf74)
        libre("AX", "Axe")
        for cote, col in (("PR-1", t1), ("PR-2", pf)):
            item = creer_item(
                s, FormulaireItem(cote=cote, titre=cote, fonds_id=fonds.id)
            )
            ajouter_item_a_collection(s, item.id, col.id)
    engine.dispose()
    monkeypatch.setenv("ARCHIVES_DB", str(chemin))
    return chemin


def _lire(base: Path, cote: str) -> Collection:
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        col = s.scalar(select(Collection).where(Collection.cote == cote))
        s.expunge(col)
    engine.dispose()
    return col


def _ids(base: Path) -> dict[str, int]:
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        ids = dict(s.execute(select(Collection.cote, Collection.id)).all())
    engine.dispose()
    return ids


def test_la_page_du_fonds_montre_l_arbre(base: Path) -> None:
    r = TestClient(app).get("/fonds/PR")
    assert r.status_code == 200
    tableau = r.text.split('id="collections-fonds-PR"', 1)[1]
    # Ordre d'arbre : miroir, puis racines par titre, chacune suivie de
    # ses sous-collections.
    cotes = re.findall(r'<span class="cote">([^<]+)</span>', tableau)
    assert cotes == ["PR", "AX", "PF", "PF-74", "PF-74-T"]
    # Retraits : un par niveau, sans style en ligne.
    lignes = tableau.split("<tr>")
    ligne_t1 = next(li for li in lignes if ">PF-74-T<" in li)
    assert ligne_t1.count('class="retrait-arbre"') == 2
    assert "Sous-collection de niveau 3" in ligne_t1
    # Por Favor compte tout son périmètre (2 items), dont 1 en propre.
    ligne_pf = next(li for li in lignes if ">PF<" in li)
    assert "1 sous-collection" in ligne_pf
    assert "1 item rattaché directement" in ligne_pf
    assert re.search(r'cellule-nombre">2<', ligne_pf)


def test_le_formulaire_de_creation_propose_les_parents(base: Path) -> None:
    r = TestClient(app).get("/collections/nouvelle?fonds=PR&parent=PF-74")
    assert r.status_code == 200
    ids = _ids(base)
    # La miroir n'est jamais proposée ; PF-74 est présélectionnée.
    assert f'<option value="{ids["PR"]}"' not in r.text
    assert re.search(rf'<option value="{ids["PF-74"]}"[^>]*selected', r.text)
    assert 'data-prefixe="Fonds de presse / Por Favor – 1974 – "' in r.text
    assert 'data-prefixe="Fonds de presse / "' in r.text
    assert "titre_nakala_propose.js" in r.text


def test_creer_une_sous_collection(base: Path) -> None:
    ids = _ids(base)
    r = TestClient(app).post(
        "/collections/nouvelle?fonds=PR",
        data={
            "fonds_id": str(_lire(base, "PF").fonds_id),
            "cote": "PF-75",
            "titre": "1975",
            "parent_id": str(ids["PF"]),
            "titre_nakala": "",
            "phase": "catalogage",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    nouvelle = _lire(base, "PF-75")
    assert nouvelle.parent_id == ids["PF"]
    assert nouvelle.titre_nakala is None


def test_la_page_modifier_exclut_la_collection_et_ses_descendants(
    base: Path,
) -> None:
    r = TestClient(app).get("/collection/PF/modifier?fonds=PR")
    assert r.status_code == 200
    ids = _ids(base)
    assert f'<option value="{ids["PF-74"]}"' not in r.text
    assert f'<option value="{ids["PF"]}"' not in r.text
    assert f'<option value="{ids["AX"]}"' in r.text
    # Titre proposé : celui qu'enverrait le dépôt.
    assert 'placeholder="Fonds de presse / Por Favor"' in r.text


def test_un_cycle_est_refuse_par_le_formulaire(base: Path) -> None:
    ids = _ids(base)
    pf = _lire(base, "PF")
    r = TestClient(app).post(
        "/collection/PF/modifier?fonds=PR",
        data={
            "version": str(pf.version),
            "titre": "Por Favor",
            "parent_id": str(ids["PF-74-T"]),
            "phase": "catalogage",
        },
    )
    assert r.status_code == 400
    assert "ce serait un cycle" in r.text
    assert _lire(base, "PF").parent_id is None


def test_deplacer_et_fixer_le_titre_nakala(base: Path) -> None:
    ids = _ids(base)
    pf74 = _lire(base, "PF-74")
    r = TestClient(app).post(
        "/collection/PF-74/modifier?fonds=PR",
        data={
            "version": str(pf74.version),
            "titre": "1974",
            "parent_id": "",
            "titre_nakala": "Por Favor, année 1974",
            "phase": "catalogage",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    apres = _lire(base, "PF-74")
    assert apres.parent_id is None
    assert apres.titre_nakala == "Por Favor, année 1974"
    assert ids["PF-74"] == apres.id


def test_la_page_d_une_collection_montre_son_arbre(base: Path) -> None:
    r = TestClient(app).get("/collection/PF-74?fonds=PR")
    assert r.status_code == 200
    # Fil d'Ariane : fonds, puis l'ancêtre PF.
    assert 'href="/collection/PF?fonds=PR"' in r.text
    assert "sous <a" in r.text
    # Périmètre : l'item de T1 est listé ; aucun item direct.
    assert "PR-1" in r.text
    assert "(dont 0 rattaché directement)" in r.text
    # Section des sous-collections avec T1.
    assert 'id="sous-collections-PF-74"' in r.text
    assert ">PF-74-T<" in r.text
    # L'item vient de T1 : pas de bouton « retirer » sur sa ligne.
    assert "Retirer PR-1 de la collection" not in r.text
    assert "mention-sous-collection" in r.text
    assert "/collections/nouvelle?fonds=PR&parent=PF-74" in r.text


def test_un_item_direct_se_retire_toujours(base: Path) -> None:
    r = TestClient(app).get("/collection/PF?fonds=PR")
    assert "Retirer PR-2 de la collection" in r.text
    assert "Retirer PR-1 de la collection" not in r.text
