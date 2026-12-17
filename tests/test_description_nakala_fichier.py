"""Description d'un fichier sur Nakala (`description_externe`, S7).

Jusqu'à TRA-1, cette description servait de « transcription du scan ».
Depuis le lot Texte, le texte des pages vit dans `page_fichier`
(`test_texte_web.py`) ; la description redevient ce qu'elle est : un champ
de la couche Nakala, poussé avec la donnée, modifiable dans le panneau des
fichiers de la visionneuse de catalogage
(`POST /item/<cote>/fichiers/<id>/description-nakala`), figé sur un item en
lecture seule sur Nakala. httpx via TestClient, base SQLite isolée par test.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Base, Fichier, Item


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "t.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    with creer_session_factory(engine)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="AS", titre="AS"))
        it = creer_item(s, FormulaireItem(cote="AS-001", titre="x", fonds_id=f.id))
        autre = creer_item(s, FormulaireItem(cote="AS-002", titre="y", fonds_id=f.id))
        for nom, ordre in (("p1.jpg", 1), ("p2.jpg", 2)):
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
                item_id=autre.id,
                nom_fichier="o1.jpg",
                racine="scans",
                chemin_relatif="o1.jpg",
                ordre=1,
            )
        )
        s.commit()
    engine.dispose()
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return db


def _fid(db: Path, cote: str, nom: str) -> int:
    eng = creer_engine(db)
    with creer_session_factory(eng)() as s:
        fid = s.scalar(
            select(Fichier.id)
            .join(Item)
            .where(Item.cote == cote, Fichier.nom_fichier == nom)
        )
    eng.dispose()
    return fid


def _description(db: Path, fid: int) -> str | None:
    eng = creer_engine(db)
    with creer_session_factory(eng)() as s:
        val = s.get(Fichier, fid).description_externe
    eng.dispose()
    return val


def _set_description(db: Path, fid: int, texte: str | None) -> None:
    eng = creer_engine(db)
    with creer_session_factory(eng)() as s:
        s.get(Fichier, fid).description_externe = texte
        s.commit()
    eng.dispose()


def _url(fid: int, cote: str = "AS-001") -> str:
    return f"/item/{cote}/fichiers/{fid}/description-nakala?fonds=AS"


def test_post_description_enregistre_et_redirige(base: Path) -> None:
    fid = _fid(base, "AS-001", "p1.jpg")
    r = TestClient(app).post(
        _url(fid),
        data={"texte": "Recto, page de titre.", "fichier_courant": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "/item/AS-001/visionneuse" in r.headers["location"]
    assert "fichier_courant=1" in r.headers["location"]
    assert _description(base, fid) == "Recto, page de titre."


def test_post_description_vide_donne_none(base: Path) -> None:
    fid = _fid(base, "AS-001", "p1.jpg")
    client = TestClient(app)
    client.post(
        _url(fid), data={"texte": "x", "fichier_courant": "1"}, follow_redirects=False
    )
    r2 = client.post(
        _url(fid), data={"texte": "   ", "fichier_courant": "1"}, follow_redirects=False
    )
    # 303 : le None vient bien du strip d'une requête ACCEPTÉE (pas d'un rejet).
    assert r2.status_code == 303
    assert _description(base, fid) is None


def test_post_description_cross_item_404(base: Path) -> None:
    """Anti-confused-deputy : un fichier_id d'un AUTRE item sous la cote
    AS-001 → 404, aucune écriture."""
    fid_autre = _fid(base, "AS-002", "o1.jpg")
    r = TestClient(app).post(
        _url(fid_autre),
        data={"texte": "intrus", "fichier_courant": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 404
    assert "Fichier introuvable dans cet item" in r.text
    assert _description(base, fid_autre) is None


def test_l_ancienne_route_transcription_n_existe_plus(base: Path) -> None:
    fid = _fid(base, "AS-001", "p1.jpg")
    r = TestClient(app).post(
        f"/item/AS-001/fichiers/{fid}/transcription?fonds=AS",
        data={"texte": "x"},
        follow_redirects=False,
    )
    assert r.status_code in (404, 405)
    assert _description(base, fid) is None


def test_le_panneau_des_fichiers_montre_la_description_sous_son_nom(
    base: Path,
) -> None:
    fid = _fid(base, "AS-001", "p1.jpg")
    _set_description(base, fid, "Description test ZQX")
    r = TestClient(app).get("/item/AS-001/visionneuse?fonds=AS&fichier_courant=1")
    assert r.status_code == 200
    assert "Description sur Nakala" in r.text
    assert "Description test ZQX" in r.text
    assert f"/fichiers/{fid}/description-nakala" in r.text
    # Ce n'est plus la transcription : le panneau flottant est le texte de la page.
    assert "Transcription du scan" not in r.text
    assert f"/fichiers/{fid}/pages/1/texte" in r.text


def test_post_description_bloque_en_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """En mode lecture seule (config), le middleware bloque le POST en 423
    et rien n'est écrit."""
    import yaml

    cfg = tmp_path / "config_ro.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "utilisateur": "test",
                "racines": {"scans": str(tmp_path)},
                "lecture_seule": True,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    fid = _fid(base, "AS-001", "p1.jpg")
    r = TestClient(app).post(
        _url(fid),
        data={"texte": "interdit", "fichier_courant": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 423
    assert _description(base, fid) is None


def test_la_liseuse_ne_montre_plus_la_description_comme_un_texte(base: Path) -> None:
    fid = _fid(base, "AS-001", "p1.jpg")
    _set_description(base, fid, "Description liseuse ABC")
    r = TestClient(app).get("/lire/AS/AS-001")
    assert r.status_code == 200
    assert "data-sans-texte" in r.text  # pas de texte de page (lot 4 : panneau caché)
    assert "Description liseuse ABC" not in r.text


def test_item_en_lecture_seule_sur_nakala_description_figee(base: Path) -> None:
    """ORG-1 : sur un item en lecture seule sur Nakala, la description du
    fichier est figée (affichée, pas éditable, POST refusé en 403) ; le texte
    de la page, couche ColleC, reste saisissable."""
    fid = _fid(base, "AS-001", "p1.jpg")
    _set_description(base, fid, "Description Nakala")
    eng = creer_engine(base)
    with creer_session_factory(eng)() as s:
        s.scalar(select(Item).where(Item.cote == "AS-001")).nakala_modifiable = False
        s.commit()
    eng.dispose()
    client = TestClient(app)
    r = client.get("/item/AS-001/visionneuse?fonds=AS&fichier_courant=1")
    assert "Description Nakala" in r.text
    assert 'id="description-lecture-seule-nakala"' in r.text
    assert f"/fichiers/{fid}/description-nakala" not in r.text
    assert f"/fichiers/{fid}/pages/1/texte" in r.text
    r = client.post(
        _url(fid),
        data={"texte": "locale", "fichier_courant": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 403
    assert _description(base, fid) == "Description Nakala"
