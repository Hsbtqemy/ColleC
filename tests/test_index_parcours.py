"""TRA-1, lot 2 bis « Parcourir et compléter l'index » : filtres par rôle et
par type, mur d'une personne (une carte par pièce, ordre de parution),
navigation par personne et pièces de l'image dans la liseuse, suppression
d'une personne annulable, complément d'une pièce et pièce parente.

Deux items datés à rebours de leurs cotes : HK-A (1976) et HK-B (1975), trois
images chacun.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from _helpers import make_item
from archives_tool.api.main import app
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_parcours import (
    index_de_image,
    mur_de_personne,
    navigation_personne,
)
from archives_tool.api.services.index_personnes import (
    OperationIndexInterdite,
    PersonneInvalide,
    ajouter_variante,
    annuler_lot,
    creer_personne,
    effet_suppression,
    lier,
    rapprocher,
    supprimer_personne,
)
from archives_tool.api.services.index_pieces import (
    FiltreIndex,
    ParticipationInvalide,
    SaisieParticipation,
    SaisiePiece,
    ajouter_emplacement,
    ajouter_participation,
    ajouter_participation_a_piece,
    index_de_item,
    index_perimetre,
    lignes_export,
    modifier_piece,
    retirer_emplacement,
    roles_et_types,
    supprimer_participation,
)
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import (
    Base,
    Emplacement,
    Fichier,
    Fonds,
    Item,
    LotIndex,
    Participation,
    Personne,
    Piece,
)

DESSIN = FiltreIndex(role="dessin")


def _item(session: Session, fonds: Fonds, cote: str, date: str) -> Item:
    it = make_item(fonds, cote)
    it.date = date
    session.add(it)
    session.flush()
    for i in range(1, 4):
        session.add(
            Fichier(
                item_id=it.id,
                nom_fichier=f"{cote}_{i:02d}.jpg",
                iiif_url_nakala=f"https://api.nakala.fr/iiif/10.34847/nkl.{cote}/{i:040d}/info.json",
                ordre=i,
            )
        )
    session.commit()
    session.refresh(it)
    return it


@pytest.fixture
def items(session: Session, fonds_hk: Fonds) -> tuple[Item, Item]:
    return (
        _item(session, fonds_hk, "HK-A", "1976-03-08"),
        _item(session, fonds_hk, "HK-B", "1975-01-20"),
    )


def _f(item: Item, n: int) -> Fichier:
    return next(f for f in item.fichiers if f.ordre == n)


def _p(
    session: Session,
    item: Item,
    nom: str,
    role: str,
    type_piece: str = "Dessin",
    n: int | None = None,
    **autres,
) -> Participation:
    return ajouter_participation(
        session,
        item,
        SaisieParticipation(
            nom=nom,
            role=role,
            type_piece=type_piece,
            fichier_id=_f(item, n).id if n else None,
            **autres,
        ),
    )


# --- filtres -------------------------------------------------------------------


def test_l_index_se_filtre_par_role_et_par_type(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    creer_personne(session, "Seul, sans pièce")
    _p(session, a, "Cesc", "Dessin", n=1)
    _p(session, b, "Cesc", "Collaboration", type_piece="Ours")
    _p(session, a, "Marsé", "Texte", type_piece="Article", n=2)
    session.commit()

    def noms(filtre: FiltreIndex | None = None) -> dict[str, int]:
        return {
            e.personne.forme_retenue: e.nb_pieces
            for e in index_perimetre(session, filtre=filtre)
        }

    assert noms() == {"Cesc": 2, "Marsé": 1, "Seul, sans pièce": 0}
    assert noms(DESSIN) == {"Cesc": 1}  # filtré : plus de personne sans pièce
    assert noms(FiltreIndex(type_piece="article")) == {"Marsé": 1}
    assert noms(FiltreIndex(role="dessin", type_piece="article")) == {}
    roles, types = roles_et_types(session)
    assert roles == {
        "collaboration": "Collaboration",
        "dessin": "Dessin",
        "texte": "Texte",
    }
    assert set(types) == {"article", "dessin", "ours"}
    lignes = lignes_export(session, filtre=DESSIN)
    assert [(lg["personne"], lg["rôle"], lg["partie de"]) for lg in lignes] == [
        ("Cesc", "Dessin", "")
    ]


# --- mur d'une personne --------------------------------------------------------


def test_le_mur_d_une_personne_suit_l_ordre_de_parution(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    _p(session, a, "Cesc", "Dessin", n=2)
    _p(session, b, "Cesc", "Dessin", n=3)
    _p(session, a, "Cesc", "Dessin", n=1)
    _p(session, b, "Cesc", "Collaboration", type_piece="Ours")
    session.commit()
    cesc = rapprocher(session, "Cesc").personne
    mur = mur_de_personne(session, cesc)
    # HK-B (1975) avant HK-A (1976), malgré les cotes ; puis l'ordre des pages.
    assert [(c.item.cote, c.emplacements[0].fichier.ordre) for c in mur.cartes] == [
        ("HK-B", 3),
        ("HK-A", 1),
        ("HK-A", 2),
    ]
    assert all(c.vignette_url and f"personne={cesc.id}" in c.lien for c in mur.cartes)
    (ours,) = mur.sans_image
    assert ours.vignette_url is None  # pas la couverture de l'item
    assert ours.lien == "/item/HK-B/index?fonds=HK"
    assert mur.nb_pieces == 4
    filtre = mur_de_personne(session, cesc, FiltreIndex(role="collaboration"))
    assert (filtre.cartes, len(filtre.sans_image)) == ([], 1)


def test_une_carte_nomme_les_autres_et_la_piece_parente(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, _ = items
    article = _p(
        session, a, "Marsé", "Texte", type_piece="Article", n=1, titre="Muere el TOP"
    )
    dessin = _p(session, a, "Perich", "Dessin", n=1, partie_de_id=article.piece_id)
    for nom in ("Ana", "Bea", "Cesc", "Dora"):
        ajouter_participation_a_piece(
            session, dessin.piece, SaisieParticipation(nom=nom, role="Couleur")
        )
    session.commit()
    (carte,) = mur_de_personne(session, dessin.personne).cartes
    assert carte.partie_de == "Article : Muere el TOP"
    assert [p.forme_retenue for p in carte.avec_nommes] == ["Ana", "Bea", "Cesc"]
    assert carte.nb_autres == 1
    (export,) = [lg for lg in lignes_export(session) if lg["personne"] == "Perich"]
    assert export["partie de"] == "Article : Muere el TOP"


# --- liseuse -------------------------------------------------------------------


def test_la_liseuse_donne_la_piece_precedente_et_suivante(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    _p(session, b, "Cesc", "Dessin", n=3)
    _p(session, a, "Cesc", "Dessin", n=1)
    _p(session, a, "Cesc", "Texte", type_piece="Article", n=2)
    _p(session, b, "Cesc", "Collaboration", type_piece="Ours")
    session.commit()
    cesc = rapprocher(session, "Cesc").personne
    nav = navigation_personne(session, cesc, a, _f(a, 1).id)
    assert (nav.rang, nav.total) == (2, 3)  # l'ours, sans image, n'y est pas
    assert nav.precedente.startswith("/lire/HK/HK-B?fichier=3&")
    assert nav.suivante.startswith("/lire/HK/HK-A?fichier=2&")
    assert f"personne={cesc.id}" in nav.suivante
    dessins = navigation_personne(session, cesc, a, _f(a, 1).id, DESSIN)
    assert (dessins.rang, dessins.total, dessins.suivante) == (2, 2, None)
    assert "role=dessin" in dessins.precedente and dessins.filtre_libelle == "Dessin"
    ailleurs = navigation_personne(session, cesc, b, _f(b, 1).id)
    assert (ailleurs.rang, ailleurs.precedente, ailleurs.suivante) == (None, None, None)


def test_deux_pieces_sur_une_image_ne_bloquent_pas_la_navigation(
    session: Session, items: tuple[Item, Item]
) -> None:
    """Deux dessins de la même personne sur une page (Por Favor n°95 p. 7) :
    l'image est une seule étape ; « suivante » ne ramène pas sur elle."""
    a, b = items
    _p(session, b, "Cesc", "Dessin", n=3)
    _p(session, a, "Cesc", "Dessin", n=1, titre="Un")
    _p(session, a, "Cesc", "Dessin", n=1, titre="Deux")
    article = _p(session, a, "Cesc", "Texte", type_piece="Article", n=2).piece
    session.commit()
    cesc = rapprocher(session, "Cesc").personne
    nav = navigation_personne(session, cesc, a, _f(a, 1).id)
    assert (nav.rang, nav.rang_fin, nav.total) == (2, 3, 4)
    assert nav.precedente.startswith("/lire/HK/HK-B?fichier=3&")
    assert nav.suivante.startswith("/lire/HK/HK-A?fichier=2&")
    retour = navigation_personne(session, cesc, a, _f(a, 2).id)
    assert retour.precedente.startswith("/lire/HK/HK-A?fichier=1&")
    # L'article court sur deux pages : vu de la seconde, c'est son étape.
    session.add(Emplacement(piece_id=article.id, fichier_id=_f(a, 3).id, ordre=2))
    session.commit()
    session.expire_all()
    suite = navigation_personne(session, cesc, a, _f(a, 3).id)
    assert (suite.rang, suite.rang_fin, suite.suivante) == (4, 4, None)
    assert suite.precedente.startswith("/lire/HK/HK-A?fichier=1&")


def test_la_liseuse_montre_les_pieces_de_l_image(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    assert not index_de_image(session, a, _f(a, 1).id).a_un_index
    _p(session, a, "Cesc", "Dessin", n=1)
    _p(session, a, "Marsé", "Texte", type_piece="Article", n=1)
    _p(session, a, "Perich", "Dessin", n=2)
    _p(session, a, "Arce", "Direction", type_piece="Ours")
    session.commit()
    vue = index_de_image(session, a, _f(a, 1).id)
    assert vue.a_un_index and vue.nb_item_entier == 1
    assert sorted(
        lp.personne.forme_retenue for pi in vue.pieces for lp in pi.participations
    ) == [
        "Cesc",
        "Marsé",
    ]
    assert index_de_image(session, a, _f(a, 3).id).pieces == []


# --- suppression d'une personne -------------------------------------------------


def test_supprimer_une_personne_puis_l_annuler(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    ours = _p(session, b, "Cesc", "Collaboration", type_piece="Ours")
    y = creer_personne(session, "y los demás")
    v = ajouter_variante(session, y, "Los demás", genre="graphie")
    ajouter_participation_a_piece(
        session, ours.piece, SaisieParticipation(nom="y los demás", role="Conseil")
    )
    seule = _p(session, a, "Los demás", "Dessin", n=2, page_imprimee="12")
    session.commit()
    assert seule.variante_id == v.id
    effet = effet_suppression(session, y)
    assert (effet.participations, effet.items, effet.pieces, effet.liees) == (
        2,
        2,
        1,
        [],
    )

    lot = supprimer_personne(session, y, utilisateur="t")
    session.commit()
    session.expire_all()
    assert rapprocher(session, "y los demás").personne is None
    assert session.scalar(select(func.count(Piece.id))) == 1  # l'ours reste
    assert [
        p.personne.forme_retenue
        for p in session.get(Piece, ours.piece_id).participations
    ] == ["Cesc"]
    assert lot.forme == "suppression" and lot.bilan["pièces"] == 1

    bilan = annuler_lot(session, lot, utilisateur="t")
    session.commit()
    assert bilan.retires == {
        "personne rendue": 1,
        "participations rendues": 2,
        "pièces rendues": 1,
    }
    rendue = rapprocher(session, "y los demás").personne
    assert [x.forme for x in rendue.variantes] == ["Los demás"]
    par_type = {p.piece.type: p for p in rendue.participations}
    assert par_type["ours"].piece_id == ours.piece_id
    recree = par_type["dessin"]
    assert recree.variante.forme == "Los demás"
    (e,) = recree.piece.emplacements
    assert (e.fichier_id, e.page_imprimee) == (_f(a, 2).id, "12")
    with pytest.raises(OperationIndexInterdite):
        annuler_lot(session, lot)


def test_une_personne_liee_ne_se_supprime_pas(session: Session) -> None:
    collectif = creer_personne(session, "Ops", genre="collectif")
    ana = creer_personne(session, "Ana")
    lier(session, collectif, ana)
    session.commit()
    assert [p.forme_retenue for p in effet_suppression(session, ana).liees] == ["Ops"]
    with pytest.raises(OperationIndexInterdite, match="retirer le lien"):
        supprimer_personne(session, ana)
    assert session.scalar(select(func.count(LotIndex.id))) == 0


# --- compléter une pièce, pièce parente ------------------------------------------


def test_completer_une_piece(session: Session, items: tuple[Item, Item]) -> None:
    a, b = items
    article = _p(session, a, "Marsé", "Texte", type_piece="Article", n=1)
    piece = article.piece
    ajouter_participation_a_piece(
        session, piece, SaisieParticipation(nom="Ramoneda", role="Texte")
    )
    ajouter_participation_a_piece(
        session, piece, SaisieParticipation(nom="Marsé", role="Dessin")
    )
    with pytest.raises(ParticipationInvalide, match="déjà ce rôle"):
        ajouter_participation_a_piece(
            session, piece, SaisieParticipation(nom="marsé", role="texte")
        )
    assert len(piece.participations) == 3
    ajouter_emplacement(session, piece, _f(a, 2).id, page_imprimee="8")
    assert [(e.ordre, e.page_imprimee) for e in piece.emplacements] == [
        (1, None),
        (2, "8"),
    ]
    with pytest.raises(ParticipationInvalide, match="déjà"):
        ajouter_emplacement(session, piece, _f(a, 2).id)
    with pytest.raises(ParticipationInvalide, match="n'appartient pas"):
        ajouter_emplacement(session, piece, _f(b, 1).id)
    retirer_emplacement(session, piece, piece.emplacements[0].id)
    assert [e.fichier_id for e in piece.emplacements] == [_f(a, 2).id]
    session.commit()


def test_type_titre_et_piece_parente(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, b = items
    article = _p(session, a, "Marsé", "Texte", type_piece="Article", n=1).piece
    dessin = _p(session, a, "Perich", "Dessin", n=1).piece
    ailleurs = _p(session, b, "Cesc", "Dessin", n=1).piece
    session.commit()
    modifier_piece(
        session,
        article,
        SaisiePiece(type_piece="Entretien", titre="  Ansó  "),
        version_attendue=1,
    )
    assert (article.type, article.titre, article.version) == ("entretien", "Ansó", 2)
    with pytest.raises(ConflitVersion):
        modifier_piece(
            session, article, SaisiePiece(type_piece="X"), version_attendue=1
        )
    modifier_piece(
        session,
        dessin,
        SaisiePiece(type_piece="Dessin", partie_de_id=article.id),
        version_attendue=1,
    )
    assert dessin.partie_de is article and article.parties == [dessin]
    with pytest.raises(ParticipationInvalide, match="pas dans cet item"):
        modifier_piece(
            session,
            dessin,
            SaisiePiece("Dessin", partie_de_id=ailleurs.id),
            version_attendue=2,
        )
    with pytest.raises(ParticipationInvalide, match="elle-même"):
        modifier_piece(
            session,
            article,
            SaisiePiece("Entretien", partie_de_id=dessin.id),
            version_attendue=2,
        )
    session.commit()
    # Retirer la seule participation de l'article le garde : il a une partie.
    (marse,) = article.participations
    supprimer_participation(session, a, marse.id)
    session.commit()
    assert session.get(Piece, article.id) is not None
    # Supprimer le parent laisse la partie, sans parent (ON DELETE SET NULL).
    session.delete(session.get(Piece, article.id))
    session.commit()
    session.expire_all()
    assert session.get(Piece, dessin.id).partie_de_id is None


def test_l_index_d_un_item_est_un_arbre(
    session: Session, items: tuple[Item, Item]
) -> None:
    a, _ = items
    _p(session, a, "Arce", "Direction", type_piece="Ours")
    seul = _p(session, a, "Cesc", "Dessin", n=3).piece_id
    article = _p(session, a, "Marsé", "Texte", type_piece="Article", n=2).piece_id
    dessin = _p(session, a, "Perich", "Dessin", n=1, partie_de_id=article).piece_id
    session.commit()
    arbre = [(pi.piece.id, pi.profondeur) for pi in index_de_item(session, a)]
    ours = next(pi.piece.id for pi in index_de_item(session, a) if not pi.emplacements)
    assert arbre == [(article, 0), (dessin, 1), (seul, 0), (ours, 0)]


# --- interface -------------------------------------------------------------------


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    scans.mkdir()
    db = tmp_path / "t.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="AS", titre="AS"))
        for cote, date in (("AS-001", "1975-01-01"), ("AS-002", "1976-01-01")):
            it = creer_item(
                s, FormulaireItem(cote=cote, titre=f"N° {cote}", fonds_id=f.id)
            )
            it.date = date
            for ordre in range(1, 4):
                nom = f"{cote}_{ordre:02d}.jpg"
                (scans / nom).touch()
                s.add(
                    Fichier(
                        item_id=it.id,
                        nom_fichier=nom,
                        racine="scans",
                        chemin_relatif=nom,
                        ordre=ordre,
                    )
                )
            s.flush()
            s.refresh(it)
            _p(s, it, "Cesc", "Dessin", n=2)
            _p(s, it, "Cesc", "Collaboration", type_piece="Ours")
        lier(s, creer_personne(s, "Ops", genre="collectif"), creer_personne(s, "Ana"))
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


def _session(db: Path) -> Session:
    return creer_session_factory(creer_engine(db))()


def _pid(db: Path, forme: str) -> int:
    with _session(db) as s:
        return s.scalar(select(Personne.id).where(Personne.forme_retenue == forme))


def _piece(db: Path, cote: str, type_piece: str) -> int:
    with _session(db) as s:
        return s.scalar(
            select(Piece.id)
            .join(Item)
            .where(Item.cote == cote, Piece.type == type_piece)
        )


def test_web_l_index_se_filtre_et_s_exporte_filtre(base: Path) -> None:
    client = TestClient(app)
    tout = client.get("/personnes").text
    assert "Ana" in tout and 'name="role"' in tout
    dessins = client.get("/personnes?role=dessin").text
    tableau = dessins.split('id="index-personnes"')[1]
    assert "Cesc" in tableau and "Ana" not in tableau
    assert "export.csv?role=dessin" in dessins
    r = client.get("/personnes/export.csv?role=dessin")
    lignes = list(
        csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";")
    )
    assert {lg["rôle"] for lg in lignes} == {"Dessin"} and len(lignes) == 2
    assert "partie de" in lignes[0]


def test_web_le_mur_d_une_personne(base: Path) -> None:
    client = TestClient(app)
    pid = _pid(base, "Cesc")
    page = client.get(f"/personnes/{pid}").text
    mur = page.split('id="mur-pieces"')[1].split("</ul>")[0]
    assert mur.count("data-piece=") == 2
    assert mur.index("AS-001") < mur.index("AS-002")  # 1975 avant 1976
    assert f"personne={pid}" in mur
    assert "Sans image (2)" in page and 'id="filtres-personne"' in page
    filtre = client.get(f"/personnes/{pid}?role=collaboration").text
    assert 'id="mur-pieces"' not in filtre and "avec ce filtre" in filtre


def test_web_supprimer_une_personne_puis_annuler(base: Path) -> None:
    client = TestClient(app)
    pid = _pid(base, "Cesc")
    page = client.get(f"/personnes/{pid}").text
    assert "Partent avec elle : 4 participation(s)" in page
    assert "et 4 pièce(s) restée(s) sans personne" in page
    r = client.post(f"/personnes/{pid}/supprimer", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(
        "/personnes?suppression="
    )
    bandeau = client.get(r.headers["location"]).text
    assert 'id="suppression-faite"' in bandeau and "Suppression de « Cesc »" in bandeau
    assert _pid(base, "Cesc") is None
    lot = r.headers["location"].split("=")[1]
    client.post(f"/index/lots/{lot}/annuler")
    assert _pid(base, "Cesc") is not None
    with _session(base) as s:
        assert s.scalar(select(func.count(Participation.id))) == 4


def test_web_une_personne_liee_ne_se_supprime_pas(base: Path) -> None:
    client = TestClient(app)
    pid = _pid(base, "Ana")
    page = client.get(f"/personnes/{pid}").text
    assert 'id="suppression-refusee"' in page and "/supprimer" not in page
    r = client.post(f"/personnes/{pid}/supprimer")
    assert "retirer le lien" in r.text and _pid(base, "Ana") == pid


def test_web_completer_une_piece(base: Path) -> None:
    client = TestClient(app)
    dessin = _piece(base, "AS-002", "dessin")
    ours = _piece(base, "AS-002", "ours")
    url = f"/item/AS-002/index/pieces/{dessin}"
    client.post(
        f"{url}/participations?fonds=AS", data={"nom": "Perich", "role": "Dessin"}
    )
    r = client.post(
        f"{url}/participations?fonds=AS", data={"nom": "Perich", "role": "Dessin"}
    )
    assert "déjà ce rôle" in r.text
    with _session(base) as s:
        fid = s.scalar(select(Fichier.id).where(Fichier.nom_fichier == "AS-002_03.jpg"))
        autre = s.scalar(
            select(Fichier.id).where(Fichier.nom_fichier == "AS-001_01.jpg")
        )
        premiere = s.scalar(
            select(Fichier.id).where(Fichier.nom_fichier == "AS-002_01.jpg")
        )
    client.post(
        f"{url}/emplacements?fonds=AS",
        data={"fichier_id": str(fid), "page_imprimee": "7"},
    )
    r = client.post(f"{url}/emplacements?fonds=AS", data={"fichier_id": str(autre)})
    assert "appartient pas à l" in r.text
    article = client.post(
        "/item/AS-002/index/participations?fonds=AS",
        data={
            "nom": "Marsé",
            "role": "Texte",
            "type_piece": "Article",
            "titre": "Un article",
            "fichier_id": str(premiere),
        },
    )
    assert article.status_code == 200
    art = _piece(base, "AS-002", "article")
    client.post(
        f"{url}?fonds=AS",
        data={
            "type_piece": "Dessin",
            "titre": "Gag",
            "partie_de": str(art),
            "version": "1",
        },
    )
    conflit = client.post(
        f"{url}?fonds=AS", data={"type_piece": "Dessin", "version": "1"}
    )
    assert conflit.status_code == 409
    with _session(base) as s:
        piece = s.get(Piece, dessin)
        assert (piece.titre, piece.partie_de_id) == ("Gag", art)
        assert len(piece.participations) == 2
        assert [e.page_imprimee for e in piece.emplacements] == [None, "7"]
        e = piece.emplacements[1].id
    page = client.get("/item/AS-002/index?fonds=AS").text
    assert f'data-piece="{dessin}" data-profondeur="1"' in page
    assert (
        page.index(f'data-piece="{art}"')
        < page.index(f'data-piece="{dessin}"')
        < page.index(f'data-piece="{ours}"')
    )
    client.post(f"{url}/emplacements/{e}/supprimer?fonds=AS")
    with _session(base) as s:
        assert (
            s.scalar(
                select(func.count(Emplacement.id)).where(Emplacement.piece_id == dessin)
            )
            == 1
        )


def test_web_la_liseuse_montre_l_image_et_la_navigation(base: Path) -> None:
    client = TestClient(app)
    pid = _pid(base, "Cesc")
    page = client.get(f"/lire/AS/AS-002?fichier=2&personne={pid}").text
    section = page.split('id="index-image-liseuse"')[1].split("</section>")[0]
    assert "Sur cette image" in section and "Cesc" in section
    assert "1 pièce(s) sur l'item entier" in section
    nav = page.split('id="nav-personne"')[1].split("</nav>")[0]
    assert "pièce 2 sur 2" in nav
    assert (
        'href="/lire/AS/AS-001?fichier=2&amp;personne=' in nav and 'rel="prev"' in nav
    )
    assert 'rel="next"' not in nav
    sans = client.get("/lire/AS/AS-002?fichier=1").text
    assert 'id="nav-personne"' not in sans
    assert "Aucune pièce indexée sur cette image" in sans
    with _session(base) as s:
        fid = s.scalar(select(Fichier.id).where(Fichier.nom_fichier == "AS-002_02.jpg"))
    partiel = client.get(f"/lire/AS/AS-002/visionneuse/{fid}").text
    assert 'id="index-image-liseuse"' in partiel and 'hx-swap-oob="true"' in partiel
    assert "Cesc" in partiel.split('id="index-image-liseuse"')[1].split("</section>")[0]


def test_web_les_nouvelles_ecritures_sont_bloquees_en_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "ro.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "t", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    client = TestClient(app)
    pid = _pid(base, "Cesc")
    dessin = _piece(base, "AS-002", "dessin")
    assert 'id="suppression"' not in client.get(f"/personnes/{pid}").text
    assert "Compléter" not in client.get("/item/AS-002/index?fonds=AS").text
    url = f"/item/AS-002/index/pieces/{dessin}"
    for chemin, donnees in (
        (f"/personnes/{pid}/supprimer", {}),
        (f"{url}?fonds=AS", {"type_piece": "X", "version": "1"}),
        (f"{url}/participations?fonds=AS", {"nom": "X", "role": "Y"}),
        (f"{url}/emplacements?fonds=AS", {"fichier_id": "1"}),
    ):
        assert client.post(chemin, data=donnees).status_code == 423
    assert _pid(base, "Cesc") == pid


def test_un_refus_de_saisie_dit_son_message(
    session: Session, items: tuple[Item, Item], base: Path
) -> None:
    """Régression (lot 2) : ces refus levaient une AttributeError (erreur 500)
    au lieu de leur message."""
    a, b = items
    with pytest.raises(PersonneInvalide, match="ne peut pas être vide"):
        creer_personne(session, "   ")
    with pytest.raises(ParticipationInvalide, match="n'appartient pas à l'item"):
        ajouter_participation(
            session,
            a,
            SaisieParticipation(nom="Cesc", role="Dessin", fichier_id=_f(b, 1).id),
        )
    client = TestClient(app)
    with _session(base) as s:
        autre = s.scalar(
            select(Fichier.id).where(Fichier.nom_fichier == "AS-001_01.jpg")
        )
    r = client.post(
        "/item/AS-002/index/participations?fonds=AS",
        data={"nom": "X", "role": "Dessin", "fichier_id": str(autre)},
    )
    assert r.status_code == 200 and 'id="erreur-index"' in r.text
    r = client.post(
        "/item/AS-002/index/participations?fonds=AS", data={"nom": "X", "role": "  "}
    )
    assert "ne peut pas être vide" in r.text
