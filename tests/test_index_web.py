"""TRA-1, lot Index — interface et CLI : index d'un item (saisie, créateurs
Nakala proposés), import d'une annexe (aperçu puis lot annulable), page
d'une personne (fiche, variantes, liens, fusion, suggestions), index d'un
fonds et son export, lecture seule, `archives-tool index`.

Item « à la Por Favor » : trois images locales, l'index des dessins (.xls) et
l'ours (JSON) en annexes, deux créateurs déclarés sur Nakala.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from typer.testing import CliRunner

from archives_tool.api.main import app
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_personnes import creer_personne
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.cli import app as cli
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import (
    Base,
    Fichier,
    LotIndex,
    Participation,
    Personne,
    Piece,
    VariantePersonne,
)

FIXTURE_XLS = Path(__file__).parent / "fixtures" / "tableurs" / "index_dessins.xls"
OURS = {
    "Créateur": ["Director : Eduardo Arce"],
    "Contributeur": ["Colaboradores : Cesc", "Fotografía : Colita"],
}
runner = CliRunner()


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    scans.mkdir()
    shutil.copy(FIXTURE_XLS, scans / "num-2.xls")
    (scans / "num-2.json").write_text(json.dumps(OURS), encoding="utf-8")
    db = tmp_path / "t.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="AS", titre="AS"))
        it = creer_item(
            s, FormulaireItem(cote="AS-001", titre="Número 2", fonds_id=f.id)
        )
        it.metadonnees = {"createurs": ["Perich", "Desconocido, Juan"]}
        noms = ["num-2.xls", "num-2_06.jpg", "num-2_07.jpg", "num-2_12.jpg"]
        noms.append("num-2.json")
        for ordre, nom in enumerate(noms, 1):
            (scans / nom).touch(exist_ok=True)
            s.add(
                Fichier(
                    item_id=it.id,
                    nom_fichier=nom,
                    racine="scans",
                    chemin_relatif=nom,
                    ordre=ordre,
                )
            )
        creer_personne(s, "Perich")
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "testeur", "racines": {"scans": str(scans)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _session(db: Path):
    return creer_session_factory(creer_engine(db))()


def _compte(db: Path, modele: type) -> int:
    with _session(db) as s:
        return s.scalar(select(func.count()).select_from(modele))


def _fid(db: Path, nom: str) -> int:
    with _session(db) as s:
        return s.scalar(select(Fichier.id).where(Fichier.nom_fichier == nom))


def _pid(db: Path, forme: str) -> int:
    with _session(db) as s:
        return s.scalar(select(Personne.id).where(Personne.forme_retenue == forme))


# --- index d'un item ---------------------------------------------------------


def test_l_index_d_un_item_propose_les_createurs_et_les_annexes(base: Path) -> None:
    r = TestClient(app).get("/item/AS-001/index?fonds=AS")
    assert r.status_code == 200
    assert 'data-createur="Perich"' in r.text
    assert 'data-createur="Desconocido, Juan"' in r.text
    assert "nouvelle personne" in r.text  # Desconocido, inconnu de l'index
    assert f"annexe={_fid(base, 'num-2.xls')}" in r.text
    assert f"annexe={_fid(base, 'num-2.json')}" in r.text
    assert _compte(base, Piece) == 0  # rien n'est écrit d'office


def test_saisir_une_participation_puis_la_retirer(base: Path) -> None:
    client = TestClient(app)
    fid = _fid(base, "num-2_07.jpg")
    r = client.post(
        "/item/AS-001/index/participations?fonds=AS",
        data={
            "nom": "Máximo",
            "role": "Dessin",
            "type_piece": "Dessin",
            "fichier_id": str(fid),
            "page_imprimee": "7",
            "certitude": "signee",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    with _session(base) as s:
        (p,) = s.scalars(select(Participation)).all()
        assert p.personne.forme_retenue == "Máximo"
        assert p.certitude == "signee"
        assert p.piece.emplacements[0].fichier_id == fid
        pid = p.id
    page = client.get("/item/AS-001/index?fonds=AS")
    assert "Máximo" in page.text and "num-2_07.jpg" in page.text
    r = client.post(
        f"/item/AS-001/index/participations/{pid}/supprimer?fonds=AS",
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert _compte(base, Participation) == 0 and _compte(base, Piece) == 0


def test_un_createur_nakala_s_ajoute_sur_l_item_entier(base: Path) -> None:
    client = TestClient(app)
    client.post(
        "/item/AS-001/index/participations?fonds=AS",
        data={"nom": "Perich", "role": "Création", "type_piece": "Item entier"},
    )
    with _session(base) as s:
        (piece,) = s.scalars(select(Piece)).all()
        assert piece.emplacements == []
        assert piece.participations[0].personne.forme_retenue == "Perich"
    r = client.get("/item/AS-001/index?fonds=AS")
    assert "déjà dans l'index de l'item" in r.text
    assert _compte(base, Personne) == 1  # Perich rapproché, pas recréé


def test_une_certitude_inconnue_est_refusee(base: Path) -> None:
    r = TestClient(app).post(
        "/item/AS-001/index/participations?fonds=AS",
        data={"nom": "X", "role": "Dessin", "certitude": "peut-etre"},
    )
    assert r.status_code == 400


# --- import d'une annexe -----------------------------------------------------


def _import(client: TestClient, base: Path, nom: str, **params: str):
    fid = _fid(base, nom)
    params = {"fonds": "AS", "annexe": str(fid), **params}
    return client.get("/item/AS-001/index/import", params=params)


def test_l_import_propose_les_colonnes_sans_rien_calculer(base: Path) -> None:
    r = _import(TestClient(app), base, "num-2.xls")
    assert r.status_code == 200
    assert '<option value="Código" selected>' in r.text
    assert '<option value="Gráficos" selected>' in r.text
    assert 'id="lignes-index"' not in r.text  # pas d'aperçu au premier passage


PROFIL_DESSINS = {
    "forme": "tableau",
    "colonne_image": "Código",
    "colonne_personne": "Gráficos",
    "colonne_page_imprimee": "Página",
    "separateur_personnes": "|",
    "role": "Dessin",
    "roles": "",
}


def test_l_apercu_d_un_tableau_puis_l_ecriture_et_l_annulation(base: Path) -> None:
    client = TestClient(app)
    r = _import(client, base, "num-2.xls", **PROFIL_DESSINS)
    assert r.status_code == 200
    assert r.text.count('data-verdict="nouvelle"') == 3  # 06, 07 et 12
    assert "image introuvable" in r.text  # num-2_09 (nom vide) absent de l'item
    assert _compte(base, Piece) == 0
    fid = _fid(base, "num-2.xls")
    r = client.post(
        f"/item/AS-001/index/import?fonds=AS&annexe={fid}", data=PROFIL_DESSINS
    )
    assert r.status_code == 200
    assert 'id="bilan-index"' in r.text
    with _session(base) as s:
        (lot,) = s.scalars(select(LotIndex)).all()
        assert s.scalar(select(func.count()).select_from(Piece)) == 3
        lot_id = lot.id
    assert f"/index/lots/{lot_id}/annuler" in r.text
    # Relancé : tout est déjà là, le bouton d'écriture est désactivé.
    r = _import(client, base, "num-2.xls", **PROFIL_DESSINS)
    assert r.text.count('data-verdict="deja"') == 3
    assert "disabled" in r.text.split('id="ecrire-index"')[1]
    r = client.post(f"/index/lots/{lot_id}/annuler", follow_redirects=False)
    assert r.status_code == 303
    assert _compte(base, Piece) == 0
    page = client.get(r.headers["location"])
    assert 'id="lot-annule"' in page.text


def test_un_ours_montre_ses_intitules_et_le_role_inconnu(base: Path) -> None:
    client = TestClient(app)
    r = _import(client, base, "num-2.json")
    assert "Director = \nColaboradores = \nFotografía = " in r.text
    r = _import(
        client,
        base,
        "num-2.json",
        forme="ours",
        cles="Créateur, Contributeur",
        roles="Director = Direction\nColaboradores = Collaboration",
    )
    assert 'id="roles-inconnus"' in r.text and "Fotografía" in r.text
    assert r.text.count('data-verdict="nouvelle"') == 2


def test_un_profil_incomplet_est_dit(base: Path) -> None:
    r = _import(
        TestClient(app),
        base,
        "num-2.xls",
        **{**PROFIL_DESSINS, "colonne_personne": ""},
    )
    assert 'id="erreur-profil"' in r.text


def test_une_annexe_d_un_autre_item_est_introuvable(base: Path) -> None:
    r = TestClient(app).get(
        f"/item/AS-001/index/import?fonds=AS&annexe={_fid(base, 'num-2_06.jpg')}"
    )
    assert r.status_code == 404


# --- page d'une personne -----------------------------------------------------


def test_la_fiche_d_une_personne_se_modifie_et_garde_l_ancienne_forme(
    base: Path,
) -> None:
    client = TestClient(app)
    pid = _pid(base, "Perich")
    r = client.post(
        f"/personnes/{pid}",
        data={
            "forme_retenue": "Perich, Jaume",
            "naissance": "1941",
            "uri_wikidata": "https://www.wikidata.org/wiki/Q1",
            "version": "1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303 and "erreur" not in r.headers["location"]
    with _session(base) as s:
        p = s.get(Personne, pid)
        assert p.forme_retenue == "Perich, Jaume" and p.naissance == "1941"
        assert [v.forme for v in p.variantes] == ["Perich"]
    # Version périmée : 409.
    r = client.post(
        f"/personnes/{pid}", data={"forme_retenue": "Autre", "version": "1"}
    )
    assert r.status_code == 409
    # URI non http : renvoyée avec l'erreur.
    r = client.post(
        f"/personnes/{pid}",
        data={"forme_retenue": "Perich, Jaume", "uri_bnf": "ftp://x", "version": "2"},
        follow_redirects=False,
    )
    assert "erreur=" in r.headers["location"]


def test_variantes_liens_et_refus_d_une_forme_d_autrui(base: Path) -> None:
    client = TestClient(app)
    with _session(base) as s:
        creer_personne(s, "Forges")
        s.commit()
    pid, forges = _pid(base, "Perich"), _pid(base, "Forges")
    client.post(
        f"/personnes/{pid}/variantes", data={"forme": "J. Perich", "genre": "signature"}
    )
    r = client.post(
        f"/personnes/{pid}/variantes", data={"forme": "forges"}, follow_redirects=False
    )
    assert "erreur=" in r.headers["location"]  # forme d'une autre personne
    r = client.post(
        f"/personnes/{pid}/liens", data={"membre": "Forges"}, follow_redirects=False
    )
    assert r.status_code == 303
    page = client.get(f"/personnes/{pid}")
    assert "J. Perich" in page.text
    assert f'href="/personnes/{forges}"' in page.text.split('id="liens-personnes"')[1]


def test_une_suggestion_se_fusionne_et_la_fusion_s_annule(base: Path) -> None:
    client = TestClient(app)
    with _session(base) as s:
        creer_personne(s, "Perch")  # une lettre de différence
        s.commit()
    pid, autre = _pid(base, "Perich"), _pid(base, "Perch")
    page = client.get(f"/personnes/{pid}")
    assert f'href="/personnes/{autre}"' in page.text.split('id="suggestions"')[1]
    r = client.post(
        f"/personnes/{pid}/fusionner",
        data={"autre_id": str(autre)},
        follow_redirects=False,
    )
    assert r.status_code == 303 and "fusion=" in r.headers["location"]
    with _session(base) as s:
        assert s.get(Personne, autre) is None
        assert s.scalar(select(VariantePersonne.forme)) == "Perch"
        lot_id = s.scalar(select(LotIndex.id).where(LotIndex.forme == "fusion"))
    page = client.get(r.headers["location"])
    assert 'id="fusion-faite"' in page.text
    client.post(f"/index/lots/{lot_id}/annuler")
    assert _pid(base, "Perch") is not None
    assert _compte(base, VariantePersonne) == 0


# --- index d'un fonds et export ----------------------------------------------


def test_l_index_du_fonds_et_son_export(base: Path) -> None:
    client = TestClient(app)
    client.post(
        "/item/AS-001/index/participations?fonds=AS",
        data={"nom": "Perich", "role": "Création"},
    )
    r = client.get("/personnes?fonds=AS")
    assert r.status_code == 200
    assert "Perich" in r.text and "data-nb-pieces" in r.text
    assert "Perich" in client.get("/personnes?q=peri").text
    r = client.get("/personnes/export.csv?fonds=AS")
    assert r.status_code == 200
    assert 'filename="index-personnes-AS.csv"' in r.headers["content-disposition"]
    lignes = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert len(lignes) == 2 and "Perich" in lignes[1]
    r = client.get("/personnes/export.xlsx?fonds=AS")
    assert r.content[:2] == b"PK"
    assert client.get("/personnes/export.pdf").status_code == 404
    assert client.get("/personnes?fonds=NON").status_code == 404


def test_les_pages_de_l_index_portent_les_liens(base: Path) -> None:
    client = TestClient(app)
    assert 'href="/personnes"' in client.get("/").text
    fiche = client.get("/item/AS-001?fonds=AS").text
    assert "/item/AS-001/index?fonds=AS" in fiche
    assert "/personnes?fonds=AS" in client.get("/fonds/AS").text


# --- lecture seule -----------------------------------------------------------


def test_les_ecritures_de_l_index_sont_bloquees_en_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "ro.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "t", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    client = TestClient(app)
    pid = _pid(base, "Perich")
    page = client.get("/item/AS-001/index?fonds=AS")
    assert page.status_code == 200 and 'id="saisie-participation"' not in page.text
    r = client.post(
        "/item/AS-001/index/participations?fonds=AS",
        data={"nom": "X", "role": "Dessin"},
    )
    assert r.status_code == 423
    assert (
        client.post(f"/personnes/{pid}/fusionner", data={"autre": "x"}).status_code
        == 423
    )
    assert _compte(base, Piece) == 0


# --- CLI ---------------------------------------------------------------------


def _cli(base: Path, *args: str):
    config = Path(base).parent / "config.yaml"
    return runner.invoke(cli, [*args, "--db-path", str(base), "--config", str(config)])


def _profil(base: Path) -> Path:
    chemin = Path(base).parent / "dessins.yaml"
    donnees = {k: v for k, v in PROFIL_DESSINS.items() if v}
    donnees["annexe"] = "*.xls"
    chemin.write_text(yaml.safe_dump(donnees, allow_unicode=True), encoding="utf-8")
    return chemin


def test_la_cli_simule_par_defaut_puis_ecrit_et_annule(base: Path) -> None:
    profil = _profil(base)
    r = _cli(
        base,
        "index",
        "importer",
        "-p",
        str(profil),
        "--item",
        "AS-001",
        "--fonds",
        "AS",
    )
    assert r.exit_code == 0, r.output
    assert "Simulation" in r.output and "image introuvable" in r.output
    assert _compte(base, Piece) == 0
    r = _cli(
        base, "index", "importer", "-p", str(profil), "--fonds", "AS", "--no-dry-run"
    )
    assert r.exit_code == 0, r.output
    assert "Écrit : 3 pièce(s)" in r.output
    with _session(base) as s:
        lot_id = s.scalar(select(LotIndex.id))
    r = runner.invoke(cli, ["index", "lots", "--db-path", str(base)])
    assert lot_id in r.output and "actif" in r.output
    r = _cli(base, "index", "annuler", lot_id)
    assert "Simulation" in r.output and _compte(base, Piece) == 3
    r = _cli(base, "index", "annuler", lot_id, "--no-dry-run")
    assert r.exit_code == 0, r.output
    assert _compte(base, Piece) == 0


def test_la_cli_exporte_l_index(base: Path, tmp_path: Path) -> None:
    sortie = tmp_path / "index.xlsx"
    r = runner.invoke(
        cli,
        [
            "index",
            "exporter",
            "-o",
            str(sortie),
            "--fonds",
            "AS",
            "--db-path",
            str(base),
        ],
    )
    assert r.exit_code == 0, r.output
    assert sortie.read_bytes()[:2] == b"PK"


def test_la_cli_refuse_un_profil_invalide(base: Path, tmp_path: Path) -> None:
    profil = tmp_path / "p.yaml"
    profil.write_text("forme: tableau\n", encoding="utf-8")
    r = _cli(base, "index", "importer", "-p", str(profil), "--fonds", "AS")
    assert r.exit_code == 2
