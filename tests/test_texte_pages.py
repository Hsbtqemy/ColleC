"""TRA-1, lot Texte — texte des pages : normalisation, règle de remplissage,
saisie à la main, verrou, index `page_fts`, rôle des fichiers."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from _helpers import make_item
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.texte_pages import (
    Ecriture,
    ecrire_texte_automatique,
    lire_page,
    normaliser_texte,
    poser_verrou,
    saisir_texte,
)
from archives_tool.models import (
    Fichier,
    Fonds,
    Item,
    PageFichier,
    deduire_role,
    fichiers_pour_liseuse,
)


@pytest.fixture
def fichier(session: Session, fonds_hk: Fonds) -> Fichier:
    item = make_item(fonds_hk, "HK-T1")
    session.add(item)
    session.flush()
    f = Fichier(
        item_id=item.id,
        nom_fichier="p01.jpg",
        iiif_url_nakala="https://api.nakala.fr/iiif/10.34847/nkl.a/abc/info.json",
        ordre=1,
        description_externe="Description sur Nakala",
    )
    session.add(f)
    session.commit()
    return f


def _auto(session: Session, f: Fichier, texte: str, **kw) -> Ecriture:
    return ecrire_texte_automatique(
        session, f, 1, texte, source="pdf", moteur="pypdfium2 test", **kw
    )


# --- normalisation -----------------------------------------------------------


def test_normaliser_recolle_les_cesures_et_met_en_nfc() -> None:
    brut = "el riguroso sen￾tido\r\nno por­\nque\r\nCafé  \n\n\n\nfin\x0c"
    assert normaliser_texte(brut) == "el riguroso sentido\nno porque\nCafé\n\nfin"


@pytest.mark.parametrize("brut", [None, "", "  \n\t\n "])
def test_normaliser_un_texte_vide_donne_none(brut: str | None) -> None:
    assert normaliser_texte(brut) is None


# --- règle de remplissage ----------------------------------------------------


def test_une_passe_remplit_une_page_vide_et_cree_la_page(
    session: Session, fichier: Fichier
) -> None:
    assert _auto(session, fichier, "Texte machine") is Ecriture.ECRIT
    page = lire_page(session, fichier.id, 1)
    assert page.texte == "Texte machine"
    assert page.texte_source == "pdf"
    assert page.texte_moteur == "pypdfium2 test"
    assert page.texte_touche is False


def test_une_passe_ne_remplace_un_texte_machine_que_sur_demande(
    session: Session, fichier: Fichier
) -> None:
    _auto(session, fichier, "Premier")
    assert _auto(session, fichier, "Second") is Ecriture.DEJA_REMPLIE
    assert lire_page(session, fichier.id, 1).texte == "Premier"
    assert _auto(session, fichier, "Second", remplacer_machine=True) is Ecriture.ECRIT
    assert lire_page(session, fichier.id, 1).texte == "Second"


def test_relancer_la_meme_passe_ne_change_rien(
    session: Session, fichier: Fichier
) -> None:
    _auto(session, fichier, "Même texte")
    version = lire_page(session, fichier.id, 1).version
    assert _auto(session, fichier, "Même texte") is Ecriture.INCHANGE
    assert lire_page(session, fichier.id, 1).version == version


def test_une_passe_n_ecrase_jamais_une_saisie_humaine(
    session: Session, fichier: Fichier
) -> None:
    _auto(session, fichier, "Machine")
    saisir_texte(
        session, fichier, 1, "Corrigé à la main", version_attendue=None, utilisateur="H"
    )
    verdict = _auto(session, fichier, "Machine bis", remplacer_machine=True)
    assert verdict is Ecriture.RETOUCHEE
    page = lire_page(session, fichier.id, 1)
    assert page.texte == "Corrigé à la main"
    assert page.texte_source == "manuel"
    assert page.texte_touche is True


def test_une_page_verrouillee_est_ecartee_des_passes(
    session: Session, fichier: Fichier
) -> None:
    poser_verrou(session, fichier, 1, True, version_attendue=None, utilisateur="H")
    assert _auto(session, fichier, "Machine") is Ecriture.VERROUILLEE
    page = lire_page(session, fichier.id, 1)
    assert page.texte is None
    assert page.verrouillee_par == "H"
    # La saisie à la main reste permise sur une page verrouillée.
    saisir_texte(
        session, fichier, 1, "À la main", version_attendue=None, utilisateur="H"
    )
    assert lire_page(session, fichier.id, 1).texte == "À la main"
    poser_verrou(session, fichier, 1, False, version_attendue=None, utilisateur="H")
    assert lire_page(session, fichier.id, 1).verrouillee is False


def test_la_description_nakala_n_est_jamais_ecrite_par_une_passe(
    session: Session, fichier: Fichier
) -> None:
    _auto(session, fichier, "Texte de la page")
    saisir_texte(session, fichier, 1, "Saisie", version_attendue=None, utilisateur="H")
    session.commit()
    session.refresh(fichier)
    assert fichier.description_externe == "Description sur Nakala"


def test_une_saisie_sur_une_version_perimee_est_refusee(
    session: Session, fichier: Fichier
) -> None:
    page = saisir_texte(
        session, fichier, 1, "v1", version_attendue=None, utilisateur="A"
    )
    version_lue = page.version
    saisir_texte(
        session, fichier, 1, "v2", version_attendue=version_lue, utilisateur="B"
    )
    with pytest.raises(ConflitVersion):
        saisir_texte(
            session, fichier, 1, "v3", version_attendue=version_lue, utilisateur="A"
        )
    assert lire_page(session, fichier.id, 1).texte == "v2"


def test_une_saisie_vide_sur_une_page_absente_ne_cree_rien(
    session: Session, fichier: Fichier
) -> None:
    assert (
        saisir_texte(session, fichier, 1, "  ", version_attendue=None, utilisateur="H")
        is None
    )
    assert session.query(PageFichier).count() == 0


# --- index page_fts ----------------------------------------------------------


def _fts(session: Session, mot: str) -> list[int]:
    return list(
        session.execute(
            text("SELECT rowid FROM page_fts WHERE page_fts MATCH :q"), {"q": mot}
        ).scalars()
    )


def test_page_fts_suit_le_texte_et_la_suppression_du_fichier(
    session: Session, fichier: Fichier
) -> None:
    _auto(session, fichier, "Franco y la censura")
    session.commit()
    page_id = lire_page(session, fichier.id, 1).id
    assert _fts(session, "censura") == [page_id]
    assert _fts(session, "franco") == [page_id]  # casse ignorée
    _auto(session, fichier, "Otra cosa", remplacer_machine=True)
    session.commit()
    assert _fts(session, "censura") == []
    assert _fts(session, "cosa") == [page_id]
    session.delete(session.get(Item, fichier.item_id))
    session.commit()
    assert _fts(session, "cosa") == []


# --- rôle des fichiers -------------------------------------------------------


@pytest.mark.parametrize(
    "nom,role",
    [
        ("p_01.jpg", "page"),
        ("P_01.TIF", "page"),
        ("Por Favor_1974_ano-1_num-2.pdf", "document"),
        ("index.xls", "annexe"),
        ("ours.json", "annexe"),
        ("sans_extension", "page"),
    ],
)
def test_le_role_se_deduit_du_nom(nom: str, role: str) -> None:
    assert deduire_role(nom) == role


def test_le_role_se_pose_a_la_creation_et_la_liseuse_ne_garde_que_les_pages(
    session: Session, fonds_hk: Fonds
) -> None:
    item = make_item(fonds_hk, "HK-PF")
    session.add(item)
    session.flush()
    noms = ["num-2.xls", "num-2_01.jpg", "num-2_02.jpg", "num-2.pdf", "num-2.json"]
    for ordre, nom in enumerate(noms, 1):
        session.add(
            Fichier(
                item_id=item.id,
                nom_fichier=nom,
                iiif_url_nakala=f"https://api.nakala.fr/data/10.1/x/{ordre:040d}",
                ordre=ordre,
            )
        )
    session.commit()
    session.refresh(item)
    roles = {f.nom_fichier: f.role for f in item.fichiers}
    assert roles == {
        "num-2.xls": "annexe",
        "num-2_01.jpg": "page",
        "num-2_02.jpg": "page",
        "num-2.pdf": "document",
        "num-2.json": "annexe",
    }
    assert [f.nom_fichier for f in fichiers_pour_liseuse(item.fichiers)] == [
        "num-2_01.jpg",
        "num-2_02.jpg",
    ]


def test_un_item_fait_d_un_seul_pdf_le_montre_dans_la_liseuse(
    session: Session, fonds_hk: Fonds
) -> None:
    item = make_item(fonds_hk, "HK-DOC")
    session.add(item)
    session.flush()
    session.add(
        Fichier(
            item_id=item.id,
            nom_fichier="seul.pdf",
            iiif_url_nakala="https://api.nakala.fr/data/10.1/x/" + "a" * 40,
            ordre=1,
        )
    )
    session.commit()
    session.refresh(item)
    assert [f.nom_fichier for f in fichiers_pour_liseuse(item.fichiers)] == ["seul.pdf"]


def test_le_role_se_deduit_au_rapatriement(session: Session, fonds_hk: Fonds) -> None:
    """Un numéro à la Por Favor rapatrié de Nakala : chaque fichier reçoit
    son rôle à la création."""
    from archives_tool.api.services.nakala import materialiser_fichiers_nakala

    item = make_item(fonds_hk, "HK-RAP")
    session.add(item)
    session.flush()
    brut = {
        "identifier": "10.34847/nkl.rap",
        "files": [
            {"name": "num-2.xls", "sha1": "a" * 40},
            {"name": "num-2_01.jpg", "sha1": "b" * 40},
            {"name": "num-2.pdf", "sha1": "c" * 40},
            {"name": "num-2.json", "sha1": "d" * 40},
        ],
    }
    materialiser_fichiers_nakala(
        session, item, brut, base_url="https://apitest.nakala.fr"
    )
    session.commit()
    session.expire_all()
    roles = [f.role for f in session.get(Item, item.id).fichiers]
    assert roles == ["annexe", "page", "document", "annexe"]
