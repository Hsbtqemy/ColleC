"""TRA-1, lot Index — personnes : rapprochement exact, variantes, fiche,
pseudonymes collectifs, suggestions de doublons, fusion annulable ; pièces :
saisie à la main, page d'une personne, index d'un périmètre, export,
créateurs Nakala proposés."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from _helpers import make_item
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.index_personnes import (
    FormulairePersonne,
    OperationIndexInterdite,
    ajouter_variante,
    annuler_lot,
    cle_nom,
    creer_personne,
    fusionner,
    lier,
    liens_de,
    modifier_personne,
    rapprocher,
    suggestions,
)
from archives_tool.api.services.index_pieces import (
    SaisieParticipation,
    ajouter_participation,
    createurs_proposes,
    index_de_item,
    index_perimetre,
    libelles,
    lignes_export,
    supprimer_participation,
)
from archives_tool.api.services.index_parcours import mur_de_personne
from archives_tool.models import (
    Emplacement,
    Fichier,
    Fonds,
    Item,
    Participation,
    Personne,
    Piece,
)


@pytest.fixture
def item(session: Session, fonds_hk: Fonds) -> Item:
    it = make_item(fonds_hk, "HK-N1")
    session.add(it)
    session.flush()
    for i in range(1, 5):
        session.add(
            Fichier(
                item_id=it.id,
                nom_fichier=f"n1_{i:02d}.jpg",
                iiif_url_nakala=f"https://api.nakala.fr/iiif/10.34847/nkl.x/{i:040d}/info.json",
                ordre=i,
            )
        )
    session.commit()
    session.refresh(it)
    return it


def _fichier(item: Item, n: int) -> Fichier:
    return next(f for f in item.fichiers if f.ordre == n)


# --- rapprochement et variantes ----------------------------------------------


def test_la_cle_ignore_accents_casse_et_espaces() -> None:
    assert cle_nom("  Vázquez   MONTALBÁN ") == "vazquez montalban"


def test_un_nom_se_rapproche_d_une_forme_ou_d_une_variante(session: Session) -> None:
    cesc = creer_personne(session, "Cesc (1927-2006)")
    v = ajouter_variante(session, cesc, "Vila i Rufas, Francesc", genre="nom_civil")
    assert rapprocher(session, "cesc (1927-2006)").personne is cesc
    r = rapprocher(session, "VILA I RUFAS, francesc")
    assert (r.personne, r.variante) == (cesc, v)
    assert rapprocher(session, "Vila").personne is None  # jamais d'approché


def test_une_variante_qui_designe_une_autre_personne_est_refusee(
    session: Session,
) -> None:
    creer_personne(session, "Forges")
    perich = creer_personne(session, "Perich")
    with pytest.raises(OperationIndexInterdite, match="fusionner"):
        ajouter_variante(session, perich, "forges")


def test_changer_la_forme_retenue_garde_l_ancienne_en_variante(
    session: Session,
) -> None:
    p = creer_personne(session, "M. Vázquez Montalban")
    session.commit()
    formulaire = FormulairePersonne(
        forme_retenue="Vázquez Montalbán, Manuel",
        naissance="1939",
        liens="https://a.org/m",
    )
    modifier_personne(session, p, formulaire, version_attendue=1)
    assert p.forme_retenue == "Vázquez Montalbán, Manuel"
    assert [v.forme for v in p.variantes] == ["M. Vázquez Montalban"]
    assert p.liens == ["https://a.org/m"]
    with pytest.raises(ConflitVersion):
        modifier_personne(session, p, formulaire, version_attendue=1)


# --- pseudonymes collectifs ----------------------------------------------------


def test_un_collectif_est_lie_a_ses_membres_et_porte_ses_pieces(
    session: Session, item: Item
) -> None:
    collectif = creer_personne(session, "Ops", genre="collectif")
    a, b = creer_personne(session, "Ana"), creer_personne(session, "Bea")
    lier(session, collectif, a)
    lier(session, collectif, b)
    ajouter_participation(
        session,
        item,
        SaisieParticipation(nom="Ops", role="Dessin", fichier_id=_fichier(item, 2).id),
    )
    liens = liens_de(session, collectif)
    assert [p.forme_retenue for _, p in liens.membres] == ["Ana", "Bea"]
    assert [p.forme_retenue for _, p in liens_de(session, a).pseudonymes] == ["Ops"]
    assert mur_de_personne(session, collectif).nb_pieces == 1
    assert mur_de_personne(session, a).nb_pieces == 0  # ses pièces restent au collectif


# --- suggestions ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("J. Ramoneda", "Josep Ramoneda"),
        ("Osky", "Oski"),
        ("Martinmorales", "Martín Morales"),
        ("Ramoneda, Josep", "J. Ramoneda"),
    ],
)
def test_les_doublons_probables_sont_suggeres(session: Session, a: str, b: str) -> None:
    pa, pb = creer_personne(session, a), creer_personne(session, b)
    assert [s.personne for s in suggestions(session, pa)] == [pb]


@pytest.mark.parametrize(
    ("a", "b"),
    [("J. Ramoneda", "M. Ramoneda"), ("Cesc", "Tom"), ("Juan Marsé", "Forges")],
)
def test_des_noms_distincts_ne_sont_pas_suggeres(
    session: Session, a: str, b: str
) -> None:
    pa = creer_personne(session, a)
    creer_personne(session, b)
    assert suggestions(session, pa) == []


# --- fusion -------------------------------------------------------------------


def test_la_fusion_reunit_et_s_annule(session: Session, item: Item) -> None:
    josep = creer_personne(session, "Ramoneda, Josep")
    j = creer_personne(
        session, "J. Ramoneda", naissance="1949", liens=["https://x.org/r"]
    )
    ajouter_variante(session, j, "J. Ramoneda i Molins")
    p1 = ajouter_participation(
        session, item, SaisieParticipation(nom="J. Ramoneda", role="Texte")
    )
    # Les deux ont la même pièce au même rôle : un doublon à retirer.
    piece = ajouter_participation(
        session, item, SaisieParticipation(nom="Ramoneda, Josep", role="Texte")
    ).piece
    session.add(Participation(piece_id=piece.id, personne_id=j.id, role="texte"))
    session.commit()
    j_id = j.id

    lot = fusionner(session, josep, j, utilisateur="test")
    session.commit()
    assert session.get(Personne, j_id) is None
    assert sorted(v.forme for v in josep.variantes) == [
        "J. Ramoneda",
        "J. Ramoneda i Molins",
    ]
    session.refresh(p1)
    assert p1.personne_id == josep.id
    assert p1.variante.forme == "J. Ramoneda"  # la forme lue est gardée
    assert josep.naissance == "1949" and josep.liens == ["https://x.org/r"]
    assert rapprocher(session, "j. ramoneda").personne is josep

    annuler_lot(session, lot, utilisateur="test")
    session.commit()
    rendue = rapprocher(session, "J. Ramoneda").personne
    assert rendue is not None and rendue.id != josep.id
    assert [v.forme for v in rendue.variantes] == ["J. Ramoneda i Molins"]
    assert rendue.naissance == "1949" and josep.naissance is None
    assert {p.piece_id for p in rendue.participations} == {p1.piece_id, piece.id}
    assert [v.forme for v in session.get(Personne, josep.id).variantes] == []
    with pytest.raises(OperationIndexInterdite, match="déjà annulé"):
        annuler_lot(session, lot)


def test_une_personne_ne_fusionne_pas_avec_elle_meme(session: Session) -> None:
    p = creer_personne(session, "Tom")
    with pytest.raises(OperationIndexInterdite):
        fusionner(session, p, p)


# --- pièces --------------------------------------------------------------------


def test_une_saisie_cree_piece_emplacement_et_personne(
    session: Session, item: Item
) -> None:
    p = ajouter_participation(
        session,
        item,
        SaisieParticipation(
            nom="Perich",
            role="Dessin",
            type_piece="Dessin",
            fichier_id=_fichier(item, 3).id,
            page_imprimee="3",
        ),
    )
    session.commit()
    assert p.personne.forme_retenue == "Perich"
    (e,) = p.piece.emplacements
    assert (e.fichier.nom_fichier, e.page_imprimee) == ("n1_03.jpg", "3")
    assert libelles(session, "role_participation") == {"dessin": "Dessin"}
    # Le même nom désigne la même personne.
    q = ajouter_participation(
        session, item, SaisieParticipation(nom="perich", role="dessin")
    )
    assert q.personne_id == p.personne_id
    assert (
        session.scalar(select(Personne).where(Personne.cle == "perich")) is p.personne
    )


def test_une_piece_sur_quatre_images_apparait_une_fois(
    session: Session, item: Item
) -> None:
    p = ajouter_participation(
        session,
        item,
        SaisieParticipation(
            nom="Juan Marsé",
            role="Texte",
            type_piece="Article",
            fichier_id=_fichier(item, 1).id,
        ),
    )
    for n in (2, 3, 4):
        session.add(
            Emplacement(piece_id=p.piece_id, fichier_id=_fichier(item, n).id, ordre=n)
        )
    # Deux rôles sur la même pièce : elle reste une seule fois.
    session.add(
        Participation(piece_id=p.piece_id, personne_id=p.personne_id, role="traduction")
    )
    session.commit()
    mur = mur_de_personne(session, p.personne)
    (carte,) = mur.cartes  # une seule carte, pas une par image
    assert mur.sans_image == []
    assert len(carte.emplacements) == 4
    assert carte.roles == ["Texte", "traduction"]
    assert carte.vignette_url and "/full/" in carte.vignette_url


def test_l_index_d_une_revue_et_d_un_fonds_se_calcule(
    session: Session, fonds_hk: Fonds, item: Item
) -> None:
    revue = creer_collection_libre(
        session, FormulaireCollection(cote="REVUE", titre="Revue", fonds_id=fonds_hk.id)
    )
    annee = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="A1974", titre="1974", fonds_id=fonds_hk.id, parent_id=revue.id
        ),
    )
    ajouter_item_a_collection(session, item.id, annee.id)
    autre = make_item(fonds_hk, "HK-N2")
    session.add(autre)
    session.commit()
    ajouter_participation(session, item, SaisieParticipation(nom="Cesc", role="Dessin"))
    ajouter_participation(
        session, autre, SaisieParticipation(nom="Forges", role="Dessin")
    )
    session.commit()
    noms = lambda entrees: [e.personne.forme_retenue for e in entrees]  # noqa: E731
    # La revue remonte l'item de sa sous-collection, sans rien saisir à ce niveau.
    assert noms(index_perimetre(session, collection_id=revue.id)) == ["Cesc"]
    assert noms(index_perimetre(session, fonds_id=fonds_hk.id)) == ["Cesc", "Forges"]
    assert noms(index_perimetre(session, fonds_id=fonds_hk.id, recherche="FORG")) == [
        "Forges"
    ]
    # Toute la base : aussi une personne sans pièce (d'un tableau de personnes).
    creer_personne(session, "Perich")
    session.commit()
    assert noms(index_perimetre(session)) == ["Cesc", "Forges", "Perich"]
    assert "Perich" not in noms(index_perimetre(session, fonds_id=fonds_hk.id))


def test_l_index_sort_en_tableur(session: Session, item: Item) -> None:
    ajouter_participation(
        session,
        item,
        SaisieParticipation(
            nom="Cesc",
            role="Dessin",
            type_piece="Dessin",
            fichier_id=_fichier(item, 2).id,
            page_imprimee="2",
        ),
    )
    ajouter_participation(
        session, item, SaisieParticipation(nom="Arce, Eduardo", role="Direction")
    )
    session.commit()
    lignes = lignes_export(session)
    assert [
        (lg["personne"], lg["rôle"], lg["fichier"], lg["page imprimée"])
        for lg in lignes
    ] == [
        ("Arce, Eduardo", "Direction", "", ""),
        ("Cesc", "Dessin", "n1_02.jpg", "2"),
    ]
    assert lignes[1]["item"] == "HK-N1" and lignes[1]["fonds"] == "HK"


def test_retirer_la_derniere_participation_retire_la_piece(
    session: Session, item: Item
) -> None:
    p = ajouter_participation(
        session, item, SaisieParticipation(nom="Tom", role="Dessin")
    )
    session.commit()
    supprimer_participation(session, item, p.id)
    session.commit()
    assert session.scalars(select(Piece)).all() == []
    assert index_de_item(session, item) == []


def test_les_createurs_nakala_sont_proposes_sans_etre_ecrits(
    session: Session, item: Item
) -> None:
    item.metadonnees = {"createurs": ["Arce, Eduardo", "Inconnu, Untel"]}
    arce = creer_personne(session, "Arce, Eduardo")
    session.commit()
    proposes = createurs_proposes(session, item)
    assert [(c.nom, c.personne, c.deja) for c in proposes] == [
        ("Arce, Eduardo", arce, False),
        ("Inconnu, Untel", None, False),
    ]
    assert session.scalars(select(Participation)).all() == []  # rien d'écrit
    ajouter_participation(
        session, item, SaisieParticipation(nom="Arce, Eduardo", role="Création")
    )
    assert createurs_proposes(session, item)[0].deja is True
