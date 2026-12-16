"""TRA-1, lot Texte — extraction : couche texte d'un PDF (pypdfium2),
appariement PDF ↔ images, description Nakala d'une image, binaire local ou
téléchargé de Nakala en temporaire (doublure HTTP, aucun réseau)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from _helpers import make_item
from _pdf_factice import ecrire_pdf, octets_pdf
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    BinaireIndisponible,
    appliquer_plan,
    extraire_couche_pdf,
    ouvrir_binaire,
    pixels_reference,
    planifier_texte_item,
)
from archives_tool.api.services.texte_pages import Ecriture, lire_page
from archives_tool.config import NakalaConfig
from archives_tool.models import Fichier, Fonds, Item

PAGES = ["Primera página\ncon texto", None, "Tercera, sen­\ntido"]
SHA_PDF = "b" * 40


def _image(item: Item, nom: str, ordre: int, description: str | None = None) -> Fichier:
    return Fichier(
        item_id=item.id,
        nom_fichier=nom,
        iiif_url_nakala=f"https://api.nakala.fr/iiif/10.34847/nkl.x/{ordre:040d}/info.json",
        ordre=ordre,
        description_externe=description,
    )


def _pdf_local(item: Item, nom: str, ordre: int) -> Fichier:
    return Fichier(
        item_id=item.id,
        nom_fichier=nom,
        racine="scans",
        chemin_relatif=nom,
        ordre=ordre,
    )


def _pdf_nakala(
    item: Item, nom: str, ordre: int, hote: str = "api.nakala.fr"
) -> Fichier:
    return Fichier(
        item_id=item.id,
        nom_fichier=nom,
        iiif_url_nakala=f"https://{hote}/data/10.34847/nkl.x/{SHA_PDF}",
        ordre=ordre,
    )


@pytest.fixture
def racine(tmp_path: Path) -> Path:
    dossier = tmp_path / "scans"
    dossier.mkdir()
    return dossier


@pytest.fixture
def item(session: Session, fonds_hk: Fonds) -> Item:
    it = make_item(fonds_hk, "HK-N2")
    session.add(it)
    session.commit()
    return it


def _numero(session: Session, item: Item, racine: Path, images: list[str]) -> None:
    """Un numéro à la Por Favor : tableur, images, PDF complet, JSON."""
    session.add(
        Fichier(
            item_id=item.id,
            nom_fichier="num-2.xls",
            racine="scans",
            chemin_relatif="num-2.xls",
            ordre=1,
        )
    )
    for i, nom in enumerate(images, 2):
        session.add(_image(item, nom, i))
    ecrire_pdf(racine / "num-2.pdf", PAGES, largeur=681)
    session.add(_pdf_local(item, "num-2.pdf", len(images) + 2))
    session.commit()
    session.refresh(item)


# --- couche texte ------------------------------------------------------------


def test_la_couche_texte_d_un_pdf_donne_le_texte_de_chaque_page(tmp_path: Path) -> None:
    pages = extraire_couche_pdf(ecrire_pdf(tmp_path / "a.pdf", PAGES, largeur=681))
    assert [p.numero for p in pages] == [1, 2, 3]
    assert pages[0].texte == "Primera página\ncon texto"
    assert pages[1].texte is None  # page de dessin, sans couche texte
    assert pages[2].texte == "Tercera, sentido"  # césure recollée
    assert pages[0].largeur_pt == 681
    assert pixels_reference(681) == 2838  # 300 dpi


# --- appariement -------------------------------------------------------------


def test_pdf_et_images_s_apparient_et_le_texte_va_sur_l_image(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["num-2_01.jpg", "num-2_02.jpg", "num-2_03.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    assert plan.erreurs == []
    (appariement,) = plan.appariements
    assert appariement.accepte and appariement.notes == ()
    cibles = [(p.fichier.nom_fichier, p.numero, p.verdict) for p in plan.pages]
    assert cibles == [
        ("num-2_01.jpg", 1, Ecriture.ECRIT),
        ("num-2_02.jpg", 1, Ecriture.VIDE),
        ("num-2_03.jpg", 1, Ecriture.ECRIT),
    ]
    appliquer_plan(session, plan, utilisateur="test")
    session.commit()
    image3 = next(f for f in item.fichiers if f.nom_fichier == "num-2_03.jpg")
    page = lire_page(session, image3.id, 1)
    assert page.texte == "Tercera, sentido"
    assert page.texte_source == "pdf"
    assert page.texte_moteur.startswith("pypdfium2 ")
    assert page.texte_moteur.endswith("· num-2.pdf p. 3")  # provenance
    pdf = next(f for f in item.fichiers if f.nom_fichier == "num-2.pdf")
    assert pdf.pages == []  # rien sur le PDF : le texte est sur les images


def test_pas_d_appariement_quand_les_nombres_different_sans_numeros(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["couverture.jpg", "dos.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert not appariement.accepte
    assert appariement.refus == "le PDF a 3 page(s), l'item 2 image(s)"
    # Le texte va sur les pages du PDF, avec l'espace de référence à 300 dpi.
    assert {(p.fichier.nom_fichier, p.numero) for p in plan.pages} == {
        ("num-2.pdf", 1),
        ("num-2.pdf", 2),
        ("num-2.pdf", 3),
    }
    appliquer_plan(session, plan)
    session.commit()
    pdf = next(f for f in item.fichiers if f.nom_fichier == "num-2.pdf")
    page1 = lire_page(session, pdf.id, 1)
    assert page1.texte == "Primera página\ncon texto"
    assert (page1.largeur_px, page1.hauteur_px) == (2838, 3300)


def _cibles(plan) -> list[tuple[str, int, str | None]]:
    return [(p.fichier.nom_fichier, p.numero, p.provenance) for p in plan.pages]


def test_le_numero_du_nom_compte_plus_que_le_rang_dans_l_item(
    session: Session, item: Item, racine: Path
) -> None:
    """Por Favor : Nakala range la couverture (_01) en dernier."""
    _numero(session, item, racine, ["num-2_02.jpg", "num-2_03.jpg", "num-2_01.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert appariement.accepte
    assert appariement.notes == (
        "images appariées par le numéro de leur nom, rangées autrement dans l'item",
    )
    assert _cibles(plan) == [
        ("num-2_01.jpg", 1, "num-2.pdf p. 1"),
        ("num-2_02.jpg", 1, "num-2.pdf p. 2"),
        ("num-2_03.jpg", 1, "num-2.pdf p. 3"),
    ]


def test_des_images_manquantes_laissent_leur_page_sur_le_pdf(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["num-2_03.jpg", "num-2_01.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert appariement.accepte
    assert appariement.notes == (
        "1 page(s) du PDF sans image (p. 2) : leur texte va sur le PDF",
    )
    assert _cibles(plan) == [
        ("num-2_01.jpg", 1, "num-2.pdf p. 1"),
        ("num-2.pdf", 2, "p. 2"),
        ("num-2_03.jpg", 1, "num-2.pdf p. 3"),
    ]


def test_des_numeros_a_trous_s_apparient_dans_leur_ordre_a_nombre_egal(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["num-2_05.jpg", "num-2_03.jpg", "num-2_04.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert appariement.accepte
    assert appariement.notes[0].startswith("les numéros des noms vont de 3 à 5")
    assert [c[0] for c in _cibles(plan)] == [
        "num-2_03.jpg",
        "num-2_04.jpg",
        "num-2_05.jpg",
    ]


@pytest.mark.parametrize(
    ("images", "refus"),
    [
        (
            ["num-2_01.jpg", "num-2-bis_01.jpg", "num-2_02.jpg"],
            "deux noms d'images portent le même numéro",
        ),
        (
            ["num-2_01.jpg", "num-2_04.jpg"],
            "le PDF a 3 page(s), l'item 2 image(s), et les numéros des noms "
            "ne disent pas quelles pages manquent",
        ),
        (
            [f"num-2_0{n}.jpg" for n in range(1, 5)],
            "le PDF a 3 page(s), l'item 4 image(s)",
        ),
    ],
    ids=["doublon", "numero-hors-pdf", "plus-d-images"],
)
def test_appariement_refuse_quand_les_numeros_ne_tranchent_pas(
    session: Session, item: Item, racine: Path, images: list[str], refus: str
) -> None:
    _numero(session, item, racine, images)
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert appariement.refus == refus
    assert {p.fichier.nom_fichier for p in plan.pages} == {"num-2.pdf"}


def test_des_noms_sans_numero_s_apparient_au_seul_nombre(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["couverture.jpg", "dedans.jpg", "dos.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    assert plan.appariements[0].accepte


def test_un_autre_nom_que_celui_du_pdf_est_signale_sans_bloquer(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["scan_01.jpg", "scan_02.jpg", "scan_03.jpg"])
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    (appariement,) = plan.appariements
    assert appariement.accepte
    assert appariement.notes == ("les noms des images ne reprennent pas celui du PDF",)


# --- description Nakala d'une image -----------------------------------------


def test_la_description_nakala_d_une_image_est_une_source(
    session: Session, item: Item
) -> None:
    session.add(_image(item, "p1.jpg", 1, description="Leyenda del dibujo"))
    session.add(_image(item, "p2.jpg", 2))
    session.commit()
    session.refresh(item)
    plan = planifier_texte_item(session, item, AccesBinaires())
    (prevue,) = plan.pages
    assert (prevue.fichier.nom_fichier, prevue.source) == ("p1.jpg", "nakala")
    assert prevue.verdict is Ecriture.ECRIT


def test_la_couche_du_pdf_passe_avant_la_description_nakala(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["num-2_01.jpg", "num-2_02.jpg", "num-2_03.jpg"])
    for f in item.fichiers:
        if f.nom_fichier in ("num-2_01.jpg", "num-2_02.jpg"):
            f.description_externe = "Description Nakala"
    session.commit()
    plan = planifier_texte_item(session, item, AccesBinaires(racines={"scans": racine}))
    sources = {(p.fichier.nom_fichier, p.source) for p in plan.pages if p.texte}
    # Image 1 : le PDF a du texte, il passe ; image 2 : page de dessin sans
    # couche texte, la description la remplit.
    assert ("num-2_01.jpg", "pdf") in sources
    assert ("num-2_01.jpg", "nakala") not in sources
    assert ("num-2_02.jpg", "nakala") in sources


def test_relancer_l_extraction_n_ecrit_plus_rien(
    session: Session, item: Item, racine: Path
) -> None:
    _numero(session, item, racine, ["num-2_01.jpg", "num-2_02.jpg", "num-2_03.jpg"])
    acces = AccesBinaires(racines={"scans": racine})
    appliquer_plan(session, planifier_texte_item(session, item, acces))
    session.commit()
    bilan = appliquer_plan(session, planifier_texte_item(session, item, acces))
    assert bilan.ecrites == 0
    assert bilan.ecartees[Ecriture.INCHANGE] == 2


# --- binaire téléchargé de Nakala -------------------------------------------


class _FauxNakala:
    """Doublure HTTP : sert le PDF, note les en-têtes reçus."""

    def __init__(self, statut: int = 200) -> None:
        self.statut = statut
        self.requetes: list[httpx.Request] = []

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        if self.statut != 200:
            return httpx.Response(self.statut)
        return httpx.Response(200, content=octets_pdf(PAGES))

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def test_un_pdf_absent_du_disque_se_telecharge_de_nakala(
    session: Session, item: Item
) -> None:
    for i, nom in enumerate(["n_01.jpg", "n_02.jpg", "n_03.jpg"], 1):
        session.add(_image(item, nom, i))
    session.add(_pdf_nakala(item, "n.pdf", 4))
    session.commit()
    session.refresh(item)
    faux = _FauxNakala()
    plan = planifier_texte_item(session, item, AccesBinaires(transport=faux.transport))
    assert plan.erreurs == []
    assert plan.appariements[0].accepte
    (requete,) = faux.requetes
    assert str(requete.url) == f"https://api.nakala.fr/data/10.34847/nkl.x/{SHA_PDF}"
    assert "x-api-key" not in requete.headers  # donnée publique : sans clé


def test_le_binaire_telecharge_est_efface_apres_lecture(
    session: Session, item: Item
) -> None:
    pdf = _pdf_nakala(item, "n.pdf", 1)
    session.add(pdf)
    session.commit()
    with ouvrir_binaire(
        pdf, AccesBinaires(transport=_FauxNakala().transport)
    ) as chemin:
        assert chemin.read_bytes().startswith(b"%PDF")
    assert not chemin.exists()
    assert not chemin.parent.exists()


def test_la_cle_ne_part_que_vers_l_hote_de_la_config(
    session: Session, item: Item
) -> None:
    pdf_prod = _pdf_nakala(item, "a.pdf", 1, hote="api.nakala.fr")
    pdf_test = _pdf_nakala(item, "b.pdf", 2, hote="apitest.nakala.fr")
    session.add_all([pdf_prod, pdf_test])
    session.commit()
    faux = _FauxNakala()
    config = NakalaConfig(base_url="https://apitest.nakala.fr", api_key="cle-de-test")
    acces = AccesBinaires(nakala=config, transport=faux.transport)
    for pdf in (pdf_prod, pdf_test):
        with ouvrir_binaire(pdf, acces):
            pass
    sans_cle, avec_cle = faux.requetes
    assert "x-api-key" not in sans_cle.headers
    assert avec_cle.headers["x-api-key"] == "cle-de-test"


def test_un_telechargement_refuse_devient_une_erreur_du_plan(
    session: Session, item: Item
) -> None:
    session.add(_pdf_nakala(item, "n.pdf", 1))
    session.commit()
    session.refresh(item)
    plan = planifier_texte_item(
        session, item, AccesBinaires(transport=_FauxNakala(statut=404).transport)
    )
    assert plan.pages == []
    assert plan.erreurs == ["n.pdf : Nakala répond 404 au téléchargement"]


def test_un_fichier_sans_source_leve_binaire_indisponible(
    session: Session, item: Item
) -> None:
    pdf = _pdf_local(item, "absent.pdf", 1)
    session.add(pdf)
    session.commit()
    with pytest.raises(BinaireIndisponible):
        with ouvrir_binaire(pdf, AccesBinaires(racines={})):
            pass


def test_une_redirection_n_est_pas_suivie(session: Session, item: Item) -> None:
    pdf = _pdf_nakala(item, "n.pdf", 1)
    session.add(pdf)
    session.commit()

    def rediriger(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://ailleurs.example/x"})

    with pytest.raises(BinaireIndisponible, match="302"):
        with ouvrir_binaire(
            pdf, AccesBinaires(transport=httpx.MockTransport(rediriger))
        ):
            pass
