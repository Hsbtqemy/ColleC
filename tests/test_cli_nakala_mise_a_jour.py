"""CLI `nakala mettre-a-jour` (ORG-1, § 6) : dry-run par défaut, mêmes cases
que la page (lecture seule réécrite par défaut, nouvelles données
rapatriées), lignes désignées par leur clé."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select
from typer.testing import CliRunner

import archives_tool.cli._clients as clients_cli
from archives_tool.cli import app
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Item
from test_nakala_mise_a_jour import (
    COUCHE_COLLEC,
    amorcer_fonds_tiers,
    couche_collec,
    nakala_apres,
    poser_couche_collec,
)

runner = CliRunner()


class _Contexte:
    """Le faux client Nakala, utilisable en `with`."""

    def __init__(self, nakala) -> None:
        self.nakala = nakala

    def __call__(self, *a, **k):
        return self

    def __enter__(self):
        return self.nakala

    def __exit__(self, *exc) -> None:
        pass


@pytest.fixture
def options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    db = tmp_path / "test.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as session:
        amorcer_fonds_tiers(session)
    engine.dispose()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {"utilisateur": "T", "nakala": {"base_url": "https://apitest.nakala.fr"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(clients_cli, "ClientLectureNakala", _Contexte(nakala_apres()))
    return ["--config", str(cfg), "--db-path", str(db)]


def _lancer(options: list[str], *args: str):
    return runner.invoke(app, ["nakala", "mettre-a-jour", "SOM", *args, *options])


def _titre(options: list[str], cote: str) -> str | None:
    engine = creer_engine(Path(options[-1]))
    with creer_session_factory(engine)() as session:
        item = session.scalar(select(Item).where(Item.cote == cote))
        titre = item.titre if item else None
    engine.dispose()
    return titre


def test_le_dry_run_montre_le_plan_et_les_cles(options) -> None:
    r = _lancer(options)
    assert r.exit_code == 0, r.output
    assert "[DRY-RUN]" in r.output
    assert "~ AS-aaa1 (lecture seule) : titre, sujets [--ecrire AS-aaa1]" in r.output
    assert "· AS-bbb2 (modifiable) : titre [--ecrire AS-bbb2]" in r.output
    assert "+ nouvelle AS-ccc3" in r.output
    assert "⇄ AS-aaa1 devient modifiable" in r.output
    assert "! AS-ddd4" in r.output
    assert "Relancer avec --no-dry-run" in r.output
    assert _titre(options, "AS-aaa1") == "Carta 1"
    assert _titre(options, "AS-ccc3") is None


def test_appliquer_avec_les_cases_par_defaut(options) -> None:
    db = Path(options[-1])
    poser_couche_collec(db, "AS-aaa1")
    r = _lancer(options, "--no-dry-run")
    assert r.exit_code == 0, r.output
    assert "1 item(s) réécrit(s), 1 donnée(s) ajoutée(s)" in r.output
    assert _titre(options, "AS-aaa1") == "Carta primera"
    assert _titre(options, "AS-bbb2") == "Carta 2"
    assert _titre(options, "AS-ccc3") == "Carta 3"
    # Couche ColleC intacte ; une relance ne propose plus l'item réécrit.
    assert couche_collec(db, "AS-aaa1") == {**COUCHE_COLLEC, "note_collec": "vu"}
    relance = _lancer(options)
    assert relance.exit_code == 0, relance.output
    assert "AS-aaa1 (" not in relance.output  # ni ~ ni · : plus de diff
    assert "+ nouvelle" not in relance.output


def test_appliquer_des_lignes_choisies(options) -> None:
    r = _lancer(options, "--no-dry-run", "--ecrire", "AS-bbb2", "--sans-nouvelles")
    assert r.exit_code == 0, r.output
    assert _titre(options, "AS-bbb2") == "Carta segunda"
    assert _titre(options, "AS-aaa1") == "Carta 1"
    assert _titre(options, "AS-ccc3") is None


def test_une_cle_absente_du_plan_est_refusee(options) -> None:
    r = _lancer(options, "--no-dry-run", "--ecrire", "AS-zzz9")
    assert r.exit_code == 1
    assert "AS-zzz9" in r.output


def test_une_collection_sans_doi_est_refusee(options) -> None:
    r = _lancer(options, "--collection", "SOM")
    assert r.exit_code == 1


def test_sortie_json(options) -> None:
    r = _lancer(options, "--collection", "MAN", "--format", "json")
    assert r.exit_code == 0, r.output
    payload = json.loads(r.output)
    assert payload["collection_cote"] == "MAN" and payload["dry_run"] is True
    assert [i["cote"] for i in payload["items"]] == ["AS-aaa1", "AS-bbb2"]
    assert payload["nouvelles"][0]["cote"] == "AS-ccc3"


def test_les_fichiers_dans_le_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from archives_tool.models import Fichier
    from test_nakala_mise_a_jour import _Nakala, _donnee

    db = tmp_path / "test.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as session:
        amorcer_fonds_tiers(session)
        item = session.scalar(select(Item).where(Item.cote == "AS-aaa1"))
        session.add(
            Fichier(
                item_id=item.id,
                nom_fichier="p1.jpg",
                ordre=1,
                sha1_nakala="s1",
                racine="scans",
                chemin_relatif="p1.jpg",
            )
        )
        session.commit()
    engine.dispose()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {"utilisateur": "T", "nakala": {"base_url": "https://apitest.nakala.fr"}}
        ),
        encoding="utf-8",
    )
    brut = _donnee("aaa1", "Carta 1", ("amor", "exilio"))
    brut["files"] = [
        {"name": "p1.jpg", "sha1": "s1b"},
        {"name": "p2.jpg", "sha1": "s2"},
    ]
    monkeypatch.setattr(
        clients_cli, "ClientLectureNakala", _Contexte(_Nakala([brut], editables=[]))
    )
    options = ["--config", str(cfg), "--db-path", str(db)]
    r = _lancer(options)
    assert r.exit_code == 0, r.output
    assert "~ AS-aaa1 (lecture seule) : fichier ajouté p2.jpg" in r.output
    assert "! AS-aaa1 : fichier p1.jpg contenu différent sur Nakala" in r.output
    r = _lancer(options, "--format", "json")
    payload = json.loads(r.output)
    assert payload["items"][0]["fichiers"][0]["genre"] == "ajouté"
    assert payload["fichiers_signales"][0]["genre"] == "contenu différent"
