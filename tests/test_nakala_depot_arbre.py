"""Dépôt Nakala et arbre des collections (ORG-1, lot dépôt).

Un item reçoit d'un coup toutes ses collections Nakala, ancêtres compris ;
un item déjà déposé est rattaché à celles où il manque, en n'envoyant que la
différence (rattacher est tout ou rien et pas idempotent, sonde apitest du
2026-12-15).

Arbre : fonds PR (miroir déposée), Por Favor PF (déposée) › 1974 PF-74
(déposée) › T1 PF-74-T (pas déposée) ; l'item PR-1 est dans T1 seulement.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
    definir_parent,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.nakala_depot import (
    COLLECTION_A_CREER,
    collections_nakala_voulues,
    deposer_collection,
    deposer_item,
    rattacher_item,
)
from archives_tool.external.nakala.client import ErreurNakala
from archives_tool.models import Fichier

MIROIR = "10.34847/nkl.miroir"
PF = "10.34847/nkl.pf"
PF74 = "10.34847/nkl.pf74"
DEPOT = "10.34847/nkl.depot1"


class _Client:
    """Client d'écriture simulé : dépôts, collections, appartenances."""

    def __init__(self) -> None:
        self.depots: list[dict] = []
        self.collections_creees: list[dict] = []
        self.appartenances: dict[str, list[str]] = {}
        self.rattachements: list[tuple[str, list[str]]] = []
        self.lectures: list[str] = []
        self.echec_rattacher = False

    def uploader_fichier(self, chemin, nom=None):
        return {"name": nom or Path(chemin).name, "sha1": "sha"}

    def creer_depot(self, *, metas, files, status="pending", collections_ids=None):
        self.depots.append({"collectionsIds": collections_ids})
        return {"payload": {"id": DEPOT}}

    def creer_collection(self, *, metas, status="private", datas=None):
        self.collections_creees.append({"metas": metas})
        return {"payload": {"id": "10.34847/nkl.nouvelle"}}

    def supprimer_upload(self, sha1):
        pass

    def lire_collections_depot(self, depot_id):
        self.lectures.append(depot_id)
        return list(self.appartenances.get(depot_id, []))

    def rattacher_aux_collections(self, depot_id, collections_ids):
        if self.echec_rattacher:
            raise ErreurNakala("Data X is already in collection Y.")
        self.rattachements.append((depot_id, list(collections_ids)))


@pytest.fixture
def arbre(session: Session, tmp_path: Path) -> dict:
    fonds = creer_fonds(session, FormulaireFonds(cote="PR", titre="Fonds de presse"))
    miroir = fonds.collection_miroir
    miroir.doi_nakala = MIROIR

    def libre(cote, titre, parent=None, doi=None):
        col = creer_collection_libre(
            session, FormulaireCollection(cote=cote, titre=titre, fonds_id=fonds.id)
        )
        if parent is not None:
            definir_parent(session, col.id, parent.id)
        col.doi_nakala = doi
        return col

    pf = libre("PF", "Por Favor", doi=PF)
    pf74 = libre("PF-74", "1974", pf, doi=PF74)
    t1 = libre("PF-74-T", "T1", pf74)
    item = creer_item(
        session,
        FormulaireItem(
            cote="PR-1",
            titre="Por Favor n° 1",
            fonds_id=fonds.id,
            date="1974",
            langue="spa",
            type_coar="http://purl.org/coar/resource_type/c_2fe3",
            metadonnees={"createurs": ["Perich, Jaume"]},
        ),
    )
    ajouter_item_a_collection(session, item.id, t1.id)
    (tmp_path / "scans").mkdir()
    (tmp_path / "scans" / "pr1.jpg").write_bytes(b"\xff\xd8\xff img")
    session.add(
        Fichier(
            item_id=item.id,
            nom_fichier="pr1.jpg",
            racine="scans",
            chemin_relatif="pr1.jpg",
            ordre=1,
        )
    )
    session.commit()
    return {
        "item": item,
        "miroir": miroir,
        "pf": pf,
        "pf74": pf74,
        "t1": t1,
        "racines": {"scans": tmp_path / "scans"},
    }


def test_les_collections_voulues_comprennent_les_ancetres(
    session: Session, arbre: dict
) -> None:
    # T1 n'est pas déposée : pas de DOI ; ses ancêtres et la miroir le sont.
    assert collections_nakala_voulues(session, arbre["item"]) == sorted(
        [MIROIR, PF, PF74]
    )
    assert collections_nakala_voulues(
        session, arbre["item"], en_plus="10.34847/nkl.x"
    ) == sorted([MIROIR, PF, PF74, "10.34847/nkl.x"])


def test_le_depot_donne_toutes_les_collections_d_un_coup(
    session: Session, arbre: dict
) -> None:
    client = _Client()
    apercu = deposer_item(
        session, client, arbre["item"], racines=arbre["racines"], dry_run=True
    )
    assert apercu.collections == sorted([MIROIR, PF, PF74])
    assert client.depots == []

    r = deposer_item(
        session, client, arbre["item"], racines=arbre["racines"], dry_run=False
    )
    assert client.depots == [{"collectionsIds": sorted([MIROIR, PF, PF74])}]
    assert r.collections == sorted([MIROIR, PF, PF74])
    # Déposée par la clé : elle la possède, la couche Nakala reste modifiable.
    assert arbre["item"].nakala_modifiable is True


def test_rattacher_n_envoie_que_la_difference(session: Session, arbre: dict) -> None:
    item = arbre["item"]
    item.doi_nakala = DEPOT
    session.commit()
    client = _Client()
    client.appartenances = {DEPOT: [MIROIR, "10.34847/nkl.autre"]}

    apercu = rattacher_item(session, client, item, dry_run=True)
    assert apercu.manquantes == sorted([PF, PF74])
    assert client.rattachements == []

    r = rattacher_item(session, client, item, dry_run=False)
    assert client.rattachements == [(DEPOT, sorted([PF, PF74]))]
    assert r.applique
    # Rien de plus à faire une fois rattaché.
    client.appartenances[DEPOT] += [PF, PF74]
    assert rattacher_item(session, client, item, dry_run=False).manquantes == []
    assert len(client.rattachements) == 1


def test_un_item_deja_depose_est_rattache_au_lieu_d_etre_saute(
    session: Session, arbre: dict
) -> None:
    item = arbre["item"]
    item.doi_nakala = DEPOT
    session.commit()
    client = _Client()
    client.appartenances = {DEPOT: [MIROIR]}

    rapport = deposer_collection(
        session, client, arbre["pf74"], racines=arbre["racines"], dry_run=False
    )
    assert rapport.sautes == ["PR-1"]
    assert [(r.cote, r.manquantes, r.applique) for r in rapport.rattaches] == [
        ("PR-1", sorted([PF, PF74]), True)
    ]
    assert client.depots == []


def test_en_apercu_la_collection_a_creer_figure_dans_le_plan(
    session: Session, arbre: dict
) -> None:
    """T1 n'a pas de DOI : l'aperçu de son dépôt annonce le rattachement à
    la collection qu'il va créer, sans rien écrire."""
    item = arbre["item"]
    item.doi_nakala = DEPOT
    session.commit()
    client = _Client()
    client.appartenances = {DEPOT: [MIROIR, PF, PF74]}

    rapport = deposer_collection(
        session, client, arbre["t1"], racines=arbre["racines"], dry_run=True
    )
    assert [r.manquantes for r in rapport.rattaches] == [[COLLECTION_A_CREER]]
    assert client.collections_creees == [] and client.rattachements == []


def test_le_depot_d_une_serie_couvre_ses_sous_collections(
    session: Session, arbre: dict
) -> None:
    """L'item n'est que dans T1 : déposer Por Favor le dépose quand même
    (périmètre calculé), avec toutes ses collections."""
    client = _Client()
    rapport = deposer_collection(
        session, client, arbre["pf"], racines=arbre["racines"], dry_run=False
    )
    assert [r.cote for r in rapport.deposes] == ["PR-1"]
    assert client.depots == [{"collectionsIds": sorted([MIROIR, PF, PF74])}]


def test_une_erreur_de_rattachement_n_arrete_pas_le_lot(
    session: Session, arbre: dict
) -> None:
    item = arbre["item"]
    item.doi_nakala = DEPOT
    session.commit()
    client = _Client()
    client.echec_rattacher = True

    rapport = deposer_collection(
        session, client, arbre["pf74"], racines=arbre["racines"], dry_run=False
    )
    assert rapport.erreurs == [("PR-1", "Data X is already in collection Y.")]
    assert rapport.rattaches == []


def test_pousser_et_publier_une_collection_couvrent_ses_sous_collections(
    session: Session,
) -> None:
    """Vérification d'ORG-1 : comme le dépôt, le push et la publication
    d'une collection parcourent aussi les items de ses sous-collections."""
    from archives_tool.api.services.nakala_depot import (
        pousser_collection,
        publier_collection,
    )

    fonds = creer_fonds(session, FormulaireFonds(cote="SR", titre="Séries"))
    parent = creer_collection_libre(
        session, FormulaireCollection(cote="SR-P", titre="Parent", fonds_id=fonds.id)
    )
    enfant = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="SR-E", titre="Enfant", fonds_id=fonds.id, parent_id=parent.id
        ),
    )
    sans_doi = creer_item(
        session, FormulaireItem(cote="SR-1", titre="Sans DOI", fonds_id=fonds.id)
    )
    tiers = creer_item(
        session, FormulaireItem(cote="SR-2", titre="Tiers", fonds_id=fonds.id)
    )
    tiers.doi_nakala = "10.34847/nkl.tiers001"
    tiers.nakala_modifiable = False
    session.commit()
    for item in (sans_doi, tiers):
        ajouter_item_a_collection(session, item.id, enfant.id)

    push = pousser_collection(session, None, None, parent)
    assert (push.non_lies, push.lecture_seule) == (["SR-1"], ["SR-2"])
    publication = publier_collection(session, None, None, parent)
    assert (publication.non_lies, publication.lecture_seule) == (["SR-1"], ["SR-2"])
