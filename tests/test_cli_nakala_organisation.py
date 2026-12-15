"""CLI `nakala synchroniser-organisation` (ORG-1) : dry-run par défaut,
créations écartables, détachements désignés par leur clé."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import archives_tool.cli._clients as clients_cli
from _faux_nakala import AX, D1, PF, amorcer_fonds_organise, client_simule
from archives_tool.cli import app

runner = CliRunner()


@pytest.fixture
def contexte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db, nakala = amorcer_fonds_organise(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "utilisateur": "T",
                "nakala": {"base_url": "https://apitest.nakala.fr", "api_key": "k"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(clients_cli, "ClientLectureNakala", client_simule(nakala))
    monkeypatch.setattr(clients_cli, "NakalaEcritureClient", client_simule(nakala))
    return nakala, ["--config", str(cfg), "--db-path", str(db)]


def _lancer(options: list[str], *args: str):
    return runner.invoke(
        app, ["nakala", "synchroniser-organisation", "PR", *args, *options]
    )


def test_le_dry_run_affiche_le_plan_et_les_cles(contexte) -> None:
    nakala, options = contexte
    r = _lancer(options)
    assert r.exit_code == 0, r.output
    assert "[DRY-RUN]" in r.output
    assert "+ créer PF-T" in r.output
    assert "↳ PR-1 → PF, PF-T (à créer)" in r.output
    assert "· détacher PR-1 de AX [--detacher " in r.output
    assert "Relancer avec --no-dry-run" in r.output
    assert nakala.ecritures == []


def test_appliquer_sans_creer_ni_detacher(contexte) -> None:
    nakala, options = contexte
    r = _lancer(options, "--no-dry-run", "--sans-creer", "PF-T")
    assert r.exit_code == 0, r.output
    assert "0 collection(s) créée(s)" in r.output
    assert "1 rattachement(s), 0 détachement(s)" in r.output
    assert PF in nakala.lire_collections_depot(D1)
    assert AX in nakala.lire_collections_depot(D1)


def test_detacher_tout_et_sortie_json(contexte) -> None:
    nakala, options = contexte
    r = _lancer(options, "--no-dry-run", "--detacher-tout", "--format", "json")
    assert r.exit_code == 0, r.output
    donnees = json.loads(r.output)
    assert donnees["dry_run"] is False
    assert donnees["nb_detachements"] == 1
    assert [c["cote"] for c in donnees["creees"]] == ["PF-T"]
    assert AX not in nakala.lire_collections_depot(D1)


def test_une_cle_inconnue_est_refusee(contexte) -> None:
    nakala, options = contexte
    r = _lancer(options, "--no-dry-run", "--detacher", "999:999")
    assert r.exit_code == 1
    assert "absent(s) du plan" in r.output
    assert nakala.ecritures == []
