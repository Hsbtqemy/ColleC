"""Nakala simulé pour l'organisation des collections (ORG-1) : lecture et
écriture sur un même état, partagé par les tests du service et des routes."""

from __future__ import annotations

from pathlib import Path

from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
    definir_parent,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.nakala_depot import collection_vers_metas
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.external.nakala.client import ErreurNakala
from archives_tool.models import Base

MIROIR = "10.34847/nkl.miroir"
PF = "10.34847/nkl.pf"
AX = "10.34847/nkl.ax"
D1 = "10.34847/nkl.d1"


class FauxNakala:
    """Nakala simulé, en lecture et en écriture. Rattacher et détacher y
    sont tout ou rien, comme sur l'API (sonde du 2026-12-15)."""

    def __init__(self) -> None:
        self.collections: dict[str, dict] = {}
        self.ecritures: list[tuple] = []
        self.echec_pour: set[str] = set()
        self._n = 0

    def ajouter(self, doi, metas, membres=(), drapeaux=None):
        """`drapeaux` : droits de la clé (`isOwner`…) que `GET /collections`
        renverrait ; absents par défaut (droit inconnu)."""
        self.collections[doi] = {
            "metas": list(metas),
            "membres": set(membres),
            "drapeaux": dict(drapeaux or {}),
        }

    # ---- lecture
    def lire_collection(self, doi):
        if doi not in self.collections:
            raise ErreurNakala(f"404 {doi}")
        c = self.collections[doi]
        return {"metas": list(c["metas"]), **c["drapeaux"]}

    def lister_depots_collection(self, doi, *, page=1, taille=25):
        membres = sorted(self.collections[doi]["membres"])
        tranche = membres[(page - 1) * taille : page * taille]
        return {
            "data": [{"identifier": m} for m in tranche],
            "currentPage": page,
            "lastPage": max(1, -(-len(membres) // taille)),
        }

    def lire_collections_depot(self, depot):
        return [d for d, c in self.collections.items() if depot in c["membres"]]

    # ---- écriture
    def creer_collection(self, *, metas, status="private", datas=None):
        self._n += 1
        doi = f"10.34847/nkl.nouvelle{self._n}"
        self.ajouter(doi, metas)
        self.ecritures.append(("creer", doi))
        return {"payload": {"id": doi}}

    def modifier_collection(self, doi, *, metas, status=None):
        self.collections[doi]["metas"] = list(metas)
        self.ecritures.append(("titre", doi))

    def rattacher_aux_collections(self, depot, ids):
        if not ids:
            return
        if depot in self.echec_pour:
            raise ErreurNakala(f"refus pour {depot}")
        if any(depot in self.collections[c]["membres"] for c in ids):
            raise ErreurNakala("Data is already in collection")
        for c in ids:
            self.collections[c]["membres"].add(depot)
        self.ecritures.append(("rattacher", depot, tuple(ids)))

    def detacher_des_collections(self, depot, ids):
        if not ids:
            return
        if any(depot not in self.collections[c]["membres"] for c in ids):
            raise ErreurNakala("Data is not in collection")
        for c in ids:
            self.collections[c]["membres"].discard(depot)
        self.ecritures.append(("detacher", depot, tuple(ids)))


def client_simule(nakala: FauxNakala) -> type:
    """Classe à substituer aux clients Nakala (lecture et écriture) : chaque
    instance délègue au même état simulé."""

    class _Client:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __getattr__(self, nom):
            return getattr(nakala, nom)

        def __enter__(self):
            return self

        def __exit__(self, *args) -> bool:
            return False

        def fermer(self) -> None:
            pass

    return _Client


def amorcer_fonds_organise(
    tmp_path: Path, *, miroir_deposee: bool = True
) -> tuple[Path, FauxNakala]:
    """Base de fichier : fonds PR (miroir déposée si demandé) › Por Favor PF
    (déposée) › T1 PF-T (pas déposée) ; Axe AX (déposée). PR-1, déposé, est
    dans T1. Sur Nakala : PR-1 dans la miroir et dans AX, pas dans PF."""
    db = tmp_path / "test.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    nakala = FauxNakala()
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PR", titre="Fonds de presse"))
        miroir = fonds.collection_miroir
        miroir.doi_nakala = MIROIR if miroir_deposee else None

        def libre(cote, titre, doi=None):
            col = creer_collection_libre(
                s, FormulaireCollection(cote=cote, titre=titre, fonds_id=fonds.id)
            )
            col.doi_nakala = doi
            return col

        pf = libre("PF", "Por Favor", PF)
        t1 = libre("PF-T", "T1")
        definir_parent(s, t1.id, pf.id)
        ax = libre("AX", "Axe", AX)
        item = creer_item(
            s, FormulaireItem(cote="PR-1", titre="n° 1", fonds_id=fonds.id)
        )
        item.doi_nakala = D1
        ajouter_item_a_collection(s, item.id, t1.id)
        s.commit()
        nakala.ajouter(MIROIR, collection_vers_metas(miroir), [D1])
        nakala.ajouter(PF, collection_vers_metas(pf), [])
        nakala.ajouter(AX, collection_vers_metas(ax), [D1])
    engine.dispose()
    return db, nakala
