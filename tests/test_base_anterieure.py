"""Une base d'avant la refondation (REF-4) est refusée, avec un message.

La migration de départ remplace les 29 d'avant : une ancienne base ne se
migre pas. Signe distinctif : une table `collection` sans `parent_id`
(`archives_tool.db.verifier_schema`).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from archives_tool.db import BaseAnterieureRefondation, creer_engine


def _base_ancienne(chemin: Path) -> Path:
    # `with sqlite3.connect()` commite mais ne ferme pas : fermer à la main.
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, cote TEXT, "
        "doi_collection_nakala_parent TEXT)"
    )
    conn.commit()
    conn.close()
    return chemin


def test_une_base_ancienne_est_refusee_a_la_connexion(tmp_path: Path) -> None:
    engine = creer_engine(_base_ancienne(tmp_path / "ancienne.db"))
    with pytest.raises(BaseAnterieureRefondation, match="re-rapatrier"):
        engine.connect()
    engine.dispose()


def test_le_refus_libere_le_fichier(tmp_path: Path) -> None:
    """Sous Windows, une connexion restée ouverte empêcherait de renommer
    la base pour la mettre de côté — ce que dit justement le message."""
    chemin = _base_ancienne(tmp_path / "ancienne.db")
    engine = creer_engine(chemin)
    with pytest.raises(BaseAnterieureRefondation):
        engine.connect()
    chemin.rename(tmp_path / "ancienne_de_cote.db")
    engine.dispose()


def test_une_base_vide_ou_neuve_passe(tmp_path: Path, engine) -> None:
    vide = creer_engine(tmp_path / "vide.db")
    with vide.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1
    vide.dispose()
    with engine.connect() as conn:  # fixture : schéma courant
        assert conn.execute(text("SELECT count(*) FROM collection")).scalar() == 0


def test_la_cli_le_dit_sans_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    from archives_tool import cli

    chemin = _base_ancienne(tmp_path / "ancienne.db")
    monkeypatch.setattr(
        sys,
        "argv",
        ["archives-tool", "collections", "lister", "--db-path", str(chemin)],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "avant la refondation" in err
    assert "Traceback" not in err


def test_l_application_refuse_de_demarrer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from archives_tool.api.main import app

    monkeypatch.setenv("ARCHIVES_DB", str(_base_ancienne(tmp_path / "ancienne.db")))
    with pytest.raises(BaseAnterieureRefondation):
        with TestClient(app):
            pass


def test_une_base_sans_la_derniere_migration_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """Une base de la migration de départ, sans `titre_nakala` (ORG-1) :
    refusée avec la commande à lancer, pas avec une erreur SQL plus loin."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "depart.db"
    conn = sqlite3.connect(chemin)
    conn.execute("CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER)")
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match="upgrade head"):
        engine.connect()
    engine.dispose()


def test_une_base_sans_les_droits_nakala_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """ORG-1 : `collection` à jour mais `item` sans `nakala_modifiable`."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "titre.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "titre_nakala TEXT)"
    )
    conn.execute("CREATE TABLE item (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match=r"item\.nakala_modifiable"):
        engine.connect()
    engine.dispose()


def test_une_base_sans_les_droits_des_collections_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """ORG-1 : `item` à jour mais `collection` sans `nakala_modifiable`."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "droits.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "titre_nakala TEXT)"
    )
    conn.execute(
        "CREATE TABLE item (id INTEGER PRIMARY KEY, nakala_modifiable BOOLEAN)"
    )
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match=r"collection\.nakala_modifiable"):
        engine.connect()
    engine.dispose()


def test_une_base_sans_la_cible_d_import_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """ORG-1 : `session_import` sans `cible_data`."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "cible.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "titre_nakala TEXT, nakala_modifiable BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE item (id INTEGER PRIMARY KEY, nakala_modifiable BOOLEAN)"
    )
    conn.execute("CREATE TABLE session_import (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match=r"session_import\.cible_data"):
        engine.connect()
    engine.dispose()


def test_une_base_sans_l_index_de_personnes_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """TRA-1 : base à jour jusqu'au texte des pages, sans la table `personne`."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "index.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "titre_nakala TEXT, nakala_modifiable BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE item (id INTEGER PRIMARY KEY, nakala_modifiable BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE session_import (id INTEGER PRIMARY KEY, cible_data TEXT)"
    )
    conn.execute("CREATE TABLE fichier (id INTEGER PRIMARY KEY, role TEXT)")
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match=r"table personne absente"):
        engine.connect()
    engine.dispose()


def test_une_base_sans_la_piece_parente_dit_de_la_mettre_a_jour(
    tmp_path: Path,
) -> None:
    """TRA-1, lot 2 bis : table `piece` sans `partie_de_id`."""
    from archives_tool.db import BaseAMettreAJour

    chemin = tmp_path / "partie.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE collection (id INTEGER PRIMARY KEY, parent_id INTEGER, "
        "titre_nakala TEXT, nakala_modifiable BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE item (id INTEGER PRIMARY KEY, nakala_modifiable BOOLEAN)"
    )
    conn.execute(
        "CREATE TABLE session_import (id INTEGER PRIMARY KEY, cible_data TEXT)"
    )
    conn.execute("CREATE TABLE fichier (id INTEGER PRIMARY KEY, role TEXT)")
    conn.execute("CREATE TABLE personne (id INTEGER PRIMARY KEY)")
    conn.execute("CREATE TABLE piece (id INTEGER PRIMARY KEY, item_id INTEGER)")
    conn.commit()
    conn.close()
    engine = creer_engine(chemin)
    with pytest.raises(BaseAMettreAJour, match=r"piece\.partie_de_id"):
        engine.connect()
    engine.dispose()
