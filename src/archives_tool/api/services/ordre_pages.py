"""Ordre des pages d'un item (ORD-1, `docs/developpeurs/ordre-pages-cadrage.md`).

L'ordre proposé est celui du numéro final des noms des pages actives, quand
toutes en portent un, d'une seule série et sans doublon (§ 2). Seules les
pages bougent, entre les places qu'elles occupent ; document, annexes et
fichiers inactifs gardent la leur. Rien ne change sans confirmation : une
remise en ordre confirmée est un `LotOrdre`, annulable en bloc (§ 4), et pose
sur chaque item réordonné la marque `Item.ordre_local_le` (§ 3).
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.arbre_collections import filtre_perimetre
from archives_tool.models import Fichier, Item, LotOrdre
from archives_tool.models.enums import EtatFichier, RoleFichier

RAISON_SANS_NUMERO = "page sans numéro final"
RAISON_SERIES = "deux séries de noms"
RAISON_DOUBLON = "numéro en double"
RAISON_SUPPRIME = "item supprimé depuis"
RAISON_CHANGE = "ordre changé depuis"

#: Décalage des `ordre` pendant une réécriture : la contrainte
#: (item_id, ordre) est unique, on passe par des valeurs libres.
_DECALAGE = 1_000_000

_NUMERO_FINAL = re.compile(r"(.*\D)?(\d+)")


class OrdreImpossible(Exception):
    """Remise en ordre ou annulation refusée (lot déjà annulé…)."""


def _cle(nom: str) -> tuple[str, int] | None:
    """(série, numéro) d'un nom de page : `…_01.jpg` → (`…_`, 1)."""
    m = _NUMERO_FINAL.fullmatch(PurePosixPath(nom).stem)
    return (m.group(1) or "", int(m.group(2))) if m else None


def plages(nombres: Sequence[int]) -> str:
    """`[2, 3, 4, 1]` → « 2–4, 1 » : la suite telle qu'elle est rangée."""
    morceaux: list[str] = []
    i = 0
    while i < len(nombres):
        j = i
        while j + 1 < len(nombres) and nombres[j + 1] == nombres[j] + 1:
            j += 1
        a, b = nombres[i], nombres[j]
        morceaux.append(str(a) if a == b else f"{a}–{b}")
        i = j + 1
    return ", ".join(morceaux)


def _par_ordre(item: Item) -> list[Fichier]:
    return sorted(item.fichiers, key=lambda f: f.ordre)


def _est_page(f: Fichier) -> bool:
    return f.role == RoleFichier.PAGE.value and f.etat == EtatFichier.ACTIF.value


@dataclass
class Proposition:
    """Ce que la règle propose pour un item."""

    item: Item
    #: Numéros des pages actives, dans l'ordre où elles sont rangées.
    numeros: list[int] = field(default_factory=list)
    #: Tous les fichiers de l'item, dans l'ordre proposé.
    nouvel_ordre: list[Fichier] = field(default_factory=list)
    #: Pas de proposition : pourquoi.
    raison: str | None = None

    @property
    def a_reordonner(self) -> bool:
        return self.raison is None and self.numeros != sorted(self.numeros)

    @property
    def actuel(self) -> str:
        return plages(self.numeros)

    @property
    def propose(self) -> str:
        return plages(sorted(self.numeros))

    @property
    def manquants(self) -> list[int]:
        if not self.numeros:
            return []
        presents = set(self.numeros)
        return [n for n in range(1, max(presents)) if n not in presents]


def proposer(item: Item) -> Proposition:
    """L'ordre proposé pour les pages d'un item (cadrage § 2) ; ne fait que
    lire."""
    fichiers = _par_ordre(item)
    pages = [f for f in fichiers if _est_page(f)]
    prop = Proposition(item=item, nouvel_ordre=fichiers)
    if len(pages) < 2:
        return prop
    cles = [_cle(f.nom_fichier) for f in pages]
    if any(c is None for c in cles):
        prop.raison = RAISON_SANS_NUMERO
        return prop
    if len({c[0] for c in cles if c}) > 1:
        prop.raison = RAISON_SERIES
        return prop
    prop.numeros = [c[1] for c in cles if c]
    if len(set(prop.numeros)) < len(prop.numeros):
        prop.raison = RAISON_DOUBLON
        return prop
    numero = {id(f): n for f, n in zip(pages, prop.numeros, strict=True)}
    triees = iter(sorted(pages, key=lambda f: numero[id(f)]))
    prop.nouvel_ordre = [next(triees) if _est_page(f) else f for f in fichiers]
    return prop


@dataclass
class Apercu:
    a_reordonner: list[Proposition] = field(default_factory=list)
    sans_proposition: list[Proposition] = field(default_factory=list)
    nb_en_ordre: int = 0


def _cle_titre(item: Item) -> tuple[tuple[int, int | str], ...]:
    """Tri naturel par titre (la cote à défaut), sans casse : « Num.2 »
    avant « Num.10 ». Une cote opaque (`PF-d993wy90`) ne dit rien du rang
    d'un numéro ; le titre, si."""
    texte = unicodedata.normalize("NFC", item.titre or item.cote).casefold()
    return tuple(
        (0, int(bout)) if bout.isdigit() else (1, bout)
        for bout in re.split(r"(\d+)", texte)
        if bout
    )


def apercu(items: Iterable[Item]) -> Apercu:
    """Classe les items : à remettre en ordre, sans proposition, en ordre.
    Les listes suivent le titre (tri naturel), pour qu'on s'y retrouve."""
    resultat = Apercu()
    for item in sorted(items, key=_cle_titre):
        prop = proposer(item)
        if prop.raison is not None:
            resultat.sans_proposition.append(prop)
        elif prop.a_reordonner:
            resultat.a_reordonner.append(prop)
        else:
            resultat.nb_en_ordre += 1
    return resultat


def items_de_portee(
    db: Session,
    *,
    item_id: int | None = None,
    collection_id: int | None = None,
    fonds_id: int | None = None,
) -> list[Item]:
    """Les items d'un item, d'une collection (sous-collections comprises) ou
    d'un fonds, avec leurs fichiers, par cote."""
    requete = (
        select(Item)
        .options(selectinload(Item.fichiers), selectinload(Item.fonds))
        .order_by(Item.cote)
    )
    if item_id is not None:
        requete = requete.where(Item.id == item_id)
    elif collection_id is not None:
        requete = requete.where(filtre_perimetre(collection_id))
    elif fonds_id is not None:
        requete = requete.where(Item.fonds_id == fonds_id)
    else:
        raise ValueError("Portée vide.")
    return list(db.scalars(requete).all())


def _ecrire(db: Session, item: Item, ordonnes: list[Fichier]) -> None:
    """Range les fichiers dans l'ordre donné, sur les mêmes valeurs d'`ordre`
    qu'avant (une annulation les retrouve à l'identique)."""
    valeurs = sorted(f.ordre for f in ordonnes)
    if [f.ordre for f in ordonnes] == valeurs:
        return
    for f in ordonnes:
        f.ordre += _DECALAGE
    db.flush()
    for f, valeur in zip(ordonnes, valeurs, strict=True):
        f.ordre = valeur
    db.flush()
    db.expire(item, ["fichiers"])


def appliquer(
    db: Session,
    items: Iterable[Item],
    *,
    portee: str,
    utilisateur: str | None = None,
) -> LotOrdre | None:
    """Remet dans l'ordre proposé les items qui en ont besoin (la règle est
    recalculée ici, pas reprise de l'aperçu) ; un lot, ou None s'il n'y avait
    rien à faire. Ne committe pas."""
    entrees: list[dict] = []
    maintenant = datetime.now()
    for item in items:
        prop = proposer(item)
        if not prop.a_reordonner:
            continue
        avant = [f.id for f in _par_ordre(item)]
        marque = item.ordre_local_le
        _ecrire(db, item, prop.nouvel_ordre)
        item.ordre_local_le = maintenant
        entrees.append(
            {
                "item_id": item.id,
                "cote": item.cote,
                "avant": avant,
                "apres": [f.id for f in prop.nouvel_ordre],
                "marque_avant": marque.isoformat() if marque else None,
            }
        )
    if not entrees:
        return None
    lot = LotOrdre(
        id=str(uuid.uuid4()),
        portee=portee,
        donnees={"items": entrees},
        cree_par=utilisateur,
    )
    db.add(lot)
    db.flush()
    return lot


@dataclass
class BilanAnnulation:
    rendus: list[str] = field(default_factory=list)
    #: (cote, raison) : items laissés tels quels.
    laisses: list[tuple[str, str]] = field(default_factory=list)


def annuler(
    db: Session, lot: LotOrdre, *, utilisateur: str | None = None
) -> BilanAnnulation:
    """Rend à chaque item du lot son ordre et sa marque d'avant, sauf s'il a
    changé depuis : il est alors laissé tel quel, et signalé. Ne committe
    pas."""
    if lot.annule:
        raise OrdreImpossible("Cette remise en ordre est déjà annulée.")
    bilan = BilanAnnulation()
    for e in lot.donnees.get("items", []):
        item = db.get(Item, e["item_id"])
        if item is None:
            bilan.laisses.append((e["cote"], RAISON_SUPPRIME))
            continue
        fichiers = _par_ordre(item)
        if [f.id for f in fichiers] != e["apres"]:
            bilan.laisses.append((item.cote, RAISON_CHANGE))
            continue
        par_id = {f.id: f for f in fichiers}
        _ecrire(db, item, [par_id[i] for i in e["avant"]])
        marque = e.get("marque_avant")
        item.ordre_local_le = datetime.fromisoformat(marque) if marque else None
        bilan.rendus.append(item.cote)
    lot.annule_le, lot.annule_par = datetime.now(), utilisateur
    db.flush()
    return bilan


def lot_par_id(db: Session, lot_id: str) -> LotOrdre | None:
    return db.get(LotOrdre, lot_id)


def lots_touchant(db: Session, item_ids: Iterable[int]) -> list[LotOrdre]:
    """Les remises en ordre non annulées qui touchent l'un de ces items, la
    plus récente d'abord : de quoi annuler plus tard."""
    voulus = set(item_ids)
    lots = db.scalars(
        select(LotOrdre)
        .where(LotOrdre.annule_le.is_(None))
        .order_by(LotOrdre.cree_le.desc())
    ).all()
    return [
        lot
        for lot in lots
        if any(e["item_id"] in voulus for e in lot.donnees.get("items", []))
    ]
