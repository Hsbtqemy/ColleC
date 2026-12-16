"""Chercher des collections publiques sur Nakala, pour les rapatrier (ORG-1,
structure-projet § 5).

Pour un fonds d'un autre déposant, on trouve ses collections par un mot de
leur titre (les déposants encodent souvent l'arbre dans les titres :
« Archivo Armonía Somers / Obras… – Novelas »), puis on coche celles à
rapatrier. Coller des DOI reste possible. Décision du 2026-12-16.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from archives_tool.api.services.nakala import (
    _index_collections_par_doi,
    titre_collection_nakala,
)
from archives_tool.external.nakala.client import (
    ClientLectureNakala,
    normaliser_identifiant_nakala,
)

#: Au-delà, on demande d'affiner : la liste est triée par titre, il faut
#: tout lire pour la trier.
RESULTATS_MAX = 250
_TAILLE_PAGE = 50


@dataclass(frozen=True)
class CollectionTrouvee:
    doi: str
    titre: str
    nb_donnees: int
    statut: str | None
    #: Cote de la collection ColleC qui porte déjà ce DOI, ou None.
    deja_rapatriee: str | None = None


@dataclass
class ResultatRecherche:
    texte: str
    collections: list[CollectionTrouvee] = field(default_factory=list)
    total: int = 0  # annoncé par Nakala

    @property
    def tronque(self) -> bool:
        return self.total > len(self.collections)

    @property
    def titre_commun(self) -> str | None:
        """Début de titre le plus fréquent avant « / » : un titre proposé
        pour le fonds qui recevra ces collections."""
        racines = Counter(
            c.titre.split(" / ")[0].strip() for c in self.collections if c.titre
        )
        return racines.most_common(1)[0][0] if racines else None


def chercher_collections(
    db: Session, client: ClientLectureNakala, texte: str
) -> ResultatRecherche:
    """Collections publiques dont le texte correspond, triées par titre (les
    titres « Fonds / Série – Sous-série » se suivent alors dans l'ordre de
    l'arbre). Signale celles déjà rapatriées. Ne fait que lire."""
    resultat = ResultatRecherche(texte=texte.strip())
    if not resultat.texte:
        return resultat
    index = _index_collections_par_doi(db)
    page = 1
    while len(resultat.collections) < RESULTATS_MAX:
        corps = client.chercher_collections(
            resultat.texte, page=page, taille=_TAILLE_PAGE
        )
        resultat.total = int(corps.get("totalResults") or 0)
        donnees = corps.get("datas") or []
        for c in donnees:
            doi = c.get("identifier")
            if not doi:
                continue
            existante = index.get(normaliser_identifiant_nakala(doi))
            resultat.collections.append(
                CollectionTrouvee(
                    doi=doi,
                    titre=titre_collection_nakala(c) or doi,
                    nb_donnees=len(c.get("datasIds") or []),
                    statut=c.get("status"),
                    deja_rapatriee=existante.cote if existante else None,
                )
            )
        if len(donnees) < _TAILLE_PAGE or len(resultat.collections) >= resultat.total:
            break
        page += 1
    del resultat.collections[RESULTATS_MAX:]
    resultat.collections.sort(key=lambda c: c.titre.casefold())
    return resultat
