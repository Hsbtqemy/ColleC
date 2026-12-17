"""TRA-1, lot Index — import : index tabulaire (fixture .xls), ours JSON,
tableau de personnes ; aperçu sans écriture, rapprochement exact, rôle
inconnu montré, relance sans doublon, annulation du lot."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from _helpers import make_item
from archives_tool.api.services.index_import import (
    ProfilIndex,
    ProfilIndexInvalide,
    Source,
    Verdict,
    appliquer,
    charger_profil_index,
    images_par_nom,
    planifier,
)
from archives_tool.api.services.index_personnes import (
    ajouter_variante,
    annuler_lot,
    creer_personne,
    rapprocher,
)
from archives_tool.api.services.index_pieces import libelles
from archives_tool.api.services.texte_extraction import AccesBinaires
from archives_tool.models import (
    Fichier,
    Fonds,
    Item,
    LotIndex,
    Participation,
    Personne,
    Piece,
    VariantePersonne,
)

FIXTURE_XLS = Path(__file__).parent / "fixtures" / "tableurs" / "index_dessins.xls"
ACCES = AccesBinaires()


def _image(item_id: int, nom: str, ordre: int) -> Fichier:
    return Fichier(
        item_id=item_id,
        nom_fichier=nom,
        iiif_url_nakala=f"https://api.nakala.fr/iiif/10.34847/nkl.x/{ordre:040d}/info.json",
        ordre=ordre,
    )


def _compte(session: Session, modele: type) -> int:
    return session.scalar(select(func.count()).select_from(modele))


@pytest.fixture
def item(session: Session, fonds_hk: Fonds) -> Item:
    """Un numéro : douze images `num-2_01.jpg` à `num-2_12.jpg`."""
    it = make_item(fonds_hk, "HK-N2")
    session.add(it)
    session.flush()
    for i in range(1, 13):
        session.add(_image(it.id, f"num-2_{i:02d}.jpg", i))
    session.commit()
    session.refresh(it)
    return it


def _profil_dessins(**extra: object) -> ProfilIndex:
    return ProfilIndex(
        forme="tableau",
        colonne_image="Código",
        colonne_personne="Gráficos",
        colonne_page_imprimee="Página",
        separateur_personnes="|",
        role="Dessin",
        **extra,
    )


def _source_xls(tmp_path: Path, item: Item | None) -> Source:
    chemin = tmp_path / "num-2.xls"
    shutil.copy(FIXTURE_XLS, chemin)
    return Source(nom="num-2.xls", item=item, chemin=chemin)


# --- tableau -------------------------------------------------------------------


def test_l_apercu_d_un_tableau_n_ecrit_rien(
    session: Session, item: Item, tmp_path: Path
) -> None:
    creer_personne(session, "Perich")
    session.commit()
    plan = planifier(session, _profil_dessins(), [_source_xls(tmp_path, item)], ACCES)
    assert plan.erreurs == []
    verdicts = [(lg.numero, lg.verdict, lg.raison) for lg in plan.lignes]
    assert verdicts == [
        (2, Verdict.NOUVELLE, None),
        (3, Verdict.NOUVELLE, None),
        (4, Verdict.NON_COMPRISE, "nom vide"),
        (5, Verdict.NOUVELLE, None),
    ]
    assert plan.rapprochees == 1  # Perich ; Máximo, Cesc et Forges sont nouveaux
    assert sorted(plan.nouvelles.values()) == ["Cesc", "Forges", "Máximo"]
    assert plan.lignes[0].image.nom_fichier == "num-2_06.jpg"
    assert _compte(session, Piece) == 0 and _compte(session, Personne) == 1


def test_un_tableau_s_importe_se_relance_et_s_annule(
    session: Session, item: Item, tmp_path: Path
) -> None:
    perich = creer_personne(session, "Perich")
    session.commit()
    source = _source_xls(tmp_path, item)
    plan = planifier(session, _profil_dessins(), [source], ACCES)
    bilan = appliquer(session, plan, source="essai", utilisateur="test")
    session.commit()
    assert (bilan.pieces, bilan.participations, bilan.personnes) == (3, 4, 3)
    cesc = rapprocher(session, "Cesc").personne
    piece = session.scalar(select(Piece).where(Piece.origine == "num-2.xls#5"))
    assert {p.personne.forme_retenue for p in piece.participations} == {
        "Cesc",
        "Forges",
    }
    assert piece.emplacements[0].page_imprimee == "12"
    assert {p.certitude for p in piece.participations} == {"attribuee"}
    assert libelles(session, "role_participation") == {"dessin": "Dessin"}

    relance = planifier(session, _profil_dessins(), [source], ACCES)
    assert relance.nombre(Verdict.NOUVELLE) == 0 and relance.nombre(Verdict.DEJA) == 3
    assert appliquer(session, relance, source="essai").lot is None

    # Une saisie à la main sur Cesc après l'import : Cesc est gardé.
    session.add(Participation(piece_id=piece.id, personne_id=cesc.id, role="couleur"))
    session.commit()
    lot = session.get(LotIndex, bilan.lot.id)
    retrait = annuler_lot(session, lot, utilisateur="test")
    session.commit()
    assert retrait.retires["pièces"] == 3
    # Comptées avant de partir avec leur pièce (la saisie à la main n'est
    # pas du lot).
    assert retrait.retires["participations"] == 4
    assert retrait.gardees == []  # la participation à la main est partie avec la pièce
    assert _compte(session, Piece) == 0
    assert [p.forme_retenue for p in session.scalars(select(Personne))] == ["Perich"]
    assert session.get(Personne, perich.id) is not None


def test_une_image_introuvable_est_montree(
    session: Session, fonds_hk: Fonds, tmp_path: Path
) -> None:
    it = make_item(fonds_hk, "HK-N3")
    session.add(it)
    session.flush()
    session.add(_image(it.id, "num-2_06.jpg", 1))
    session.commit()
    session.refresh(it)
    plan = planifier(session, _profil_dessins(), [_source_xls(tmp_path, it)], ACCES)
    assert plan.lignes[1].raison == "image introuvable : « num-2_07 »"


def test_un_index_de_tout_un_fonds_trouve_les_images_de_chaque_item(
    session: Session, fonds_hk: Fonds, item: Item, tmp_path: Path
) -> None:
    autre = make_item(fonds_hk, "HK-N9")
    session.add(autre)
    session.commit()
    plan = planifier(
        session,
        _profil_dessins(),
        [_source_xls(tmp_path, None)],
        ACCES,
        images_du_perimetre=images_par_nom([item, autre]),
    )
    assert {lg.item.cote for lg in plan.lignes if lg.item} == {"HK-N2"}
    appliquer(session, plan, source="essai")
    session.commit()
    assert _compte(session, Piece) == 3


def test_un_nom_ambigu_n_est_pas_importe(
    session: Session, item: Item, tmp_path: Path
) -> None:
    a, b = creer_personne(session, "Perich A"), creer_personne(session, "Perich B")
    ajouter_variante(session, a, "Perich")
    session.add(VariantePersonne(personne_id=b.id, forme="Perich", cle="perich"))
    session.commit()
    plan = planifier(session, _profil_dessins(), [_source_xls(tmp_path, item)], ACCES)
    assert plan.lignes[0].verdict == Verdict.NON_COMPRISE
    assert plan.lignes[0].raison == "nom ambigu : « Perich »"


# --- ours ------------------------------------------------------------------------

OURS = {
    "Titre": ["Por Favor-11marzo"],
    "Créateur": ["Director : Eduardo Arce"],
    "Contributeur": [
        "Consejo de dirección : Forges",
        "Colaboradores : Cesc",
        "Colaboradores : Cesc",
        "Fotografía : Colita",
        "sans séparateur",
    ],
}
ROLES_OURS = {
    "Director": "Direction",
    "Consejo de dirección": "Conseil de direction",
    "Colaboradores": "Collaboration",
}


def _source_ours(tmp_path: Path, item: Item) -> Source:
    chemin = tmp_path / "num-2.json"
    chemin.write_text(json.dumps(OURS, ensure_ascii=False), encoding="utf-8")
    return Source(nom="num-2.json", item=item, chemin=chemin)


def test_un_ours_donne_des_participations_sans_emplacement(
    session: Session, item: Item, tmp_path: Path
) -> None:
    profil = ProfilIndex(forme="ours", roles=ROLES_OURS)
    source = _source_ours(tmp_path, item)
    plan = planifier(session, profil, [source], ACCES)
    assert [(lg.intitule, lg.verdict) for lg in plan.lignes] == [
        ("Director", Verdict.NOUVELLE),
        ("Consejo de dirección", Verdict.NOUVELLE),
        ("Colaboradores", Verdict.NOUVELLE),
        ("Colaboradores", Verdict.NOUVELLE),
        ("Fotografía", Verdict.NON_COMPRISE),
        (None, Verdict.NON_COMPRISE),
    ]
    # Un rôle inconnu de la table est montré, pas inventé.
    assert dict(plan.roles_inconnus) == {"Fotografía": 1}
    bilan = appliquer(session, plan, source="essai")
    session.commit()
    assert (bilan.pieces, bilan.participations, bilan.personnes) == (1, 3, 3)
    (piece,) = session.scalars(select(Piece)).all()
    assert piece.emplacements == [] and piece.type == "ours"
    assert "fotografia" not in libelles(session, "role_participation")
    relance = planifier(session, profil, [source], ACCES)
    assert relance.nombre(Verdict.NOUVELLE) == 0


# --- tableau de personnes ---------------------------------------------------------

PERSONNES_CSV = (
    "Nom ou pseudo publié;Nom;Prenom;Année naissance;Année mort;Normalisé AFNOR;Liens\n"
    "Cesc*;Vila i Rufas;Francesc;1927;2006;Cesc (1927-2006);http://humoristan.org/cesc/\n"
    "Martín Morales / Martinmorales*;Martín Morales;José;1943;;;\n"
    "A. Casas;Casas;Àngel;1946;;;https://es.wikipedia.org/wiki/Casas\n"
    ";;;;;;\n"
)


def _profil_personnes() -> ProfilIndex:
    return charger_profil_index_texte(
        """
forme: personnes
colonne_forme: "Nom ou pseudo publié"
colonne_nom: Nom
colonne_prenom: Prenom
colonne_naissance: "Année naissance"
colonne_mort: "Année mort"
colonne_forme_retenue: "Normalisé AFNOR"
colonne_liens: Liens
"""
    )


def charger_profil_index_texte(texte: str, dossier: Path | None = None) -> ProfilIndex:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        chemin = Path(d) / "p.yaml"
        chemin.write_text(texte, encoding="utf-8")
        return charger_profil_index(chemin)


def test_un_tableau_de_personnes_donne_formes_variantes_dates_et_liens(
    session: Session, tmp_path: Path
) -> None:
    chemin = tmp_path / "personnes.csv"
    chemin.write_text(PERSONNES_CSV, encoding="utf-8")
    source = Source(nom="personnes.csv", chemin=chemin)
    plan = planifier(session, _profil_personnes(), [source], ACCES)
    assert [lp.forme_retenue for lp in plan.personnes] == [
        "Cesc (1927-2006)",
        "Martinmorales",
        "Casas, Àngel",
    ]
    bilan = appliquer(session, plan, source="essai")
    session.commit()
    assert bilan.personnes == 3
    cesc = rapprocher(session, "cesc").personne
    assert cesc.forme_retenue == "Cesc (1927-2006)"
    assert [(v.forme, v.genre) for v in cesc.variantes] == [
        ("Cesc", "pseudonyme"),
        ("Vila i Rufas, Francesc", "nom_civil"),
    ]
    assert (cesc.naissance, cesc.mort, cesc.liens) == (
        "1927",
        "2006",
        ["http://humoristan.org/cesc/"],
    )
    mm = rapprocher(session, "Martín Morales").personne
    assert {v.genre for v in mm.variantes} == {"graphie", "nom_civil"}
    assert rapprocher(session, "A. Casas").personne.forme_retenue == "Casas, Àngel"
    # Relancer ne recrée rien.
    relance = planifier(session, _profil_personnes(), [source], ACCES)
    assert relance.nombre(Verdict.DEJA) == 3 and not relance.a_ecrire


def test_une_personne_existante_recoit_les_variantes_manquantes(
    session: Session, tmp_path: Path
) -> None:
    creer_personne(session, "Cesc")
    session.commit()
    chemin = tmp_path / "personnes.csv"
    chemin.write_text(PERSONNES_CSV, encoding="utf-8")
    plan = planifier(
        session, _profil_personnes(), [Source(nom="p.csv", chemin=chemin)], ACCES
    )
    ligne = plan.personnes[0]
    assert ligne.existante is not None and ligne.verdict == Verdict.NOUVELLE
    bilan = appliquer(session, plan, source="essai")
    session.commit()
    cesc = rapprocher(session, "Cesc").personne
    assert cesc.forme_retenue == "Cesc"  # la fiche existante ne change pas
    assert {v.forme for v in cesc.variantes} == {
        "Cesc (1927-2006)",
        "Vila i Rufas, Francesc",
    }
    annuler_lot(session, session.get(LotIndex, bilan.lot.id))
    session.commit()
    assert rapprocher(session, "Cesc").personne.variantes == []
    assert _compte(session, Personne) == 1


# --- profil ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texte", "motif"),
    [
        ("forme: tableau\ncolonne_image: A\n", "colonne_personne"),
        ("forme: tableau\ncolonne_image: A\ncolonne_personne: B\n", "role"),
        ("forme: inconnue\n", "forme"),
        ("forme: personnes\n", "colonne_forme"),
        ("forme: personnes\ncolonne_forme: A\ncolone_nom: B\n", "colone_nom"),
    ],
)
def test_un_profil_incomplet_dit_ce_qui_manque(texte: str, motif: str) -> None:
    with pytest.raises(ProfilIndexInvalide, match=motif):
        charger_profil_index_texte(texte)


def test_une_colonne_absente_est_une_erreur_du_plan(
    session: Session, item: Item, tmp_path: Path
) -> None:
    profil = _profil_dessins(colonne_titre="Título")
    plan = planifier(session, profil, [_source_xls(tmp_path, item)], ACCES)
    assert plan.erreurs and "colonne « Título » absente" in plan.erreurs[0]
