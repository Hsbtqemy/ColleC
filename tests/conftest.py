"""Fixtures partagées pour la suite de tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from archives_tool.api.middleware import EN_TETE_REQUETE
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
    lire_collection_par_cote,
)
from archives_tool.api.services.fonds import (
    FormulaireFonds,
    creer_fonds,
    lire_fonds_par_cote,
)
from archives_tool.api.services.items import (
    FormulaireItem,
    creer_item,
)
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Base, Fonds, Item, ItemCollection

# Quarantaine V0.9.0-alpha résorbée (2026-06-18, revue générale) : les 5
# fichiers mis de côté à la refonte Fonds/Collection/Item ont été traités —
# `test_contraintes.py`, `test_mapping_dc.py`, `test_rapport_export.py`
# migrés vers le modèle courant (en conservant leur couverture unique :
# contraintes SQL, branche imbriquée `extraire_valeur`, cœur
# `verifier_pre_export`) ; `test_roundtrip.py` et `test_derives_route.py`
# réactivés tels quels (déjà alignés). Plus de fichier en quarantaine.
collect_ignore: list[str] = []

# Garde anti-CSRF (REF-3, api/middleware.py) : une écriture doit porter
# `X-ColleC-Requete` ou venir d'un navigateur qui déclare `Sec-Fetch-Site:
# same-origin`. Le TestClient n'est pas un navigateur : comme l'interface
# (hx-headers sur le <body>), il pose l'en-tête par défaut. Un test qui veut
# une requête sans preuve le retire : `client.headers.pop(EN_TETE_REQUETE)`
# (voir tests/test_garde_csrf.py).
_init_test_client = TestClient.__init__


def _init_avec_preuve(self, *args, headers=None, **kwargs):  # type: ignore[no-untyped-def]
    en_tetes = {EN_TETE_REQUETE: "1"}
    if headers:
        en_tetes.update(headers)
    _init_test_client(self, *args, headers=en_tetes, **kwargs)


TestClient.__init__ = _init_avec_preuve  # type: ignore[method-assign]


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """Engine SQLite sur fichier temporaire, schéma créé via metadata.
    Inclut les tables FTS5 (item_fts/fonds_fts/collection_fts) — non
    déclarées en SQLAlchemy ORM (tables virtuelles)."""
    from archives_tool.db import assurer_tables_fts

    engine = creer_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    return engine


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    factory = creer_session_factory(engine)
    with factory() as session:
        yield session


@pytest.fixture
def fonds_hk(session: Session) -> Fonds:
    """Fonds HK + sa miroir auto, prêt à recevoir des items."""
    return creer_fonds(session, FormulaireFonds(cote="HK", titre="Hara-Kiri"))


@pytest.fixture
def session_avec_export(session: Session) -> Session:
    """Base avec 2 fonds + 5 items + 1 collection libre + 1 transversale.

    Partagée par tests/test_export_*.py pour ne pas dupliquer le seeder
    (les 3 exporters DC / xlsx / Nakala consomment le même contexte).

    HK : 3 items (HK-001, HK-002, HK-003) dans la miroir + libre
    HK-FAVORIS (HK-001, HK-002).
    FA : 2 items (FA-001, FA-002).
    TRANSV : transversale avec HK-001 + FA-001.
    """
    creer_fonds(session, FormulaireFonds(cote="HK", titre="Hara-Kiri"))
    creer_fonds(session, FormulaireFonds(cote="FA", titre="Fonds Aínsa"))
    fonds_hk_obj = lire_fonds_par_cote(session, "HK")
    fonds_fa_obj = lire_fonds_par_cote(session, "FA")

    for cote, titre in [
        ("HK-001", "Numéro 1"),
        ("HK-002", "Numéro 2"),
        ("HK-003", "Numéro 3"),
    ]:
        creer_item(
            session,
            FormulaireItem(
                cote=cote,
                titre=titre,
                fonds_id=fonds_hk_obj.id,
                etat_catalogage="valide",
            ),
        )
    for cote, titre in [("FA-001", "Manuscrit 1"), ("FA-002", "Lettre 1")]:
        creer_item(
            session,
            FormulaireItem(
                cote=cote,
                titre=titre,
                fonds_id=fonds_fa_obj.id,
                etat_catalogage="valide",
            ),
        )

    creer_collection_libre(
        session,
        FormulaireCollection(
            cote="HK-FAVORIS",
            titre="Hara-Kiri favoris",
            description_publique="Sélection éditoriale",
            fonds_id=fonds_hk_obj.id,
        ),
    )
    creer_collection_libre(
        session,
        FormulaireCollection(
            cote="TRANSV",
            titre="Transversale d'exemple",
            fonds_id=None,
        ),
    )

    favoris = lire_collection_par_cote(session, "HK-FAVORIS", fonds_id=fonds_hk_obj.id)
    transv = lire_collection_par_cote(session, "TRANSV")
    hk_001 = session.scalar(
        select(Item).where(Item.cote == "HK-001", Item.fonds_id == fonds_hk_obj.id)
    )
    hk_002 = session.scalar(
        select(Item).where(Item.cote == "HK-002", Item.fonds_id == fonds_hk_obj.id)
    )
    fa_001 = session.scalar(
        select(Item).where(Item.cote == "FA-001", Item.fonds_id == fonds_fa_obj.id)
    )
    session.add(ItemCollection(item_id=hk_001.id, collection_id=favoris.id))
    session.add(ItemCollection(item_id=hk_002.id, collection_id=favoris.id))
    session.add(ItemCollection(item_id=hk_001.id, collection_id=transv.id))
    session.add(ItemCollection(item_id=fa_001.id, collection_id=transv.id))
    session.commit()
    return session
