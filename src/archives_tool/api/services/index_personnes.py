"""Personnes de l'index (TRA-1, lot Index ; note de cadrage § 6).

Rapprochement exact d'un nom (accents, casse et espaces ignorés) avec une
forme retenue ou une variante ; jamais de rapprochement approché sans
validation. Deux tolérances, marquées comme telles dans les aperçus (lot
2 ter) : sans espaces ni ponctuation (« O S K I », lettres espacées de
l'OCR) et sans ordre des mots (« Jaime Perich » pour « Perich, Jaime ») ;
elles ne désignent une personne que si elles n'en désignent qu'une. Les doublons se relient par une **fusion** (journalisée,
annulable), que des **suggestions** aident à repérer (même nom de famille et
initiale compatible, même nom sans espaces, nom d'un seul mot à une lettre
près). Une personne se **supprime** avec ses participations (lot 2 bis),
journalisé et annulable aussi.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services._erreurs import (
    EntiteIntrouvable,
    FormulaireInvalide,
    OperationInterdite,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.models import (
    AnnotationRegion,
    Emplacement,
    Fichier,
    FormeLot,
    GenrePersonne,
    GenreVariante,
    LienPersonne,
    LotIndex,
    Participation,
    Personne,
    Piece,
    TypeLienPersonne,
    VariantePersonne,
)
from archives_tool.models.index import LONGUEUR_CLE


class PersonneIntrouvable(EntiteIntrouvable):
    pass


class PersonneInvalide(FormulaireInvalide):
    """Une personne refusée (nom vide…), avec son message (montré tel quel)."""

    def __init__(self, message: str) -> None:
        super().__init__({"nom": message})
        self.args = (message,)


class OperationIndexInterdite(OperationInterdite):
    pass


# ---------------------------------------------------------------------------
# Clé de rapprochement
# ---------------------------------------------------------------------------


def nettoyer_nom(nom: str) -> str:
    """Forme d'affichage : NFC, espaces resserrés."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", nom)).strip()


def cle_nom(nom: str) -> str:
    """Clé de rapprochement : sans accents ni casse, espaces resserrés."""
    decompose = unicodedata.normalize("NFKD", nom)
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents.casefold()).strip()[:LONGUEUR_CLE]


@dataclass
class Rapprochement:
    """Ce qu'un nom désigne : une personne (et la variante lue), aucune, ou
    plusieurs (`ambigus` : le nom est une forme de plusieurs personnes).
    `tolerance` dit comment un rapprochement toléré a été obtenu."""

    personne: Personne | None = None
    variante: VariantePersonne | None = None
    ambigus: list[Personne] = field(default_factory=list)
    tolerance: str | None = None


def rapprocher(db: Session, nom: str) -> Rapprochement:
    cle = cle_nom(nom)
    if not cle:
        return Rapprochement()
    par_forme = list(db.scalars(select(Personne).where(Personne.cle == cle)))
    variantes = list(
        db.scalars(
            select(VariantePersonne)
            .where(VariantePersonne.cle == cle)
            .options(selectinload(VariantePersonne.personne))
        )
    )
    personnes = {p.id: p for p in par_forme} | {
        v.personne_id: v.personne for v in variantes
    }
    if len(personnes) > 1:
        return Rapprochement(ambigus=sorted(personnes.values(), key=lambda p: p.cle))
    if not personnes:
        return Rapprochement()
    (personne,) = personnes.values()
    variante = next((v for v in variantes if v.personne_id == personne.id), None)
    return Rapprochement(personne=personne, variante=None if par_forme else variante)


# ---------------------------------------------------------------------------
# Création, variantes, fiche
# ---------------------------------------------------------------------------


#: Les tolérances du rapprochement, dans l'ordre où on les essaie.
TOLERANCE_ESPACES = "espaces"
TOLERANCE_ORDRE = "ordre des mots"


def _plier(nom: str) -> str:
    decompose = unicodedata.normalize("NFKD", nom)
    return "".join(c for c in decompose if not unicodedata.combining(c)).casefold()


def cle_serree(nom: str) -> str:
    """Clé sans espaces ni ponctuation : « O S K I » comme « Oski »."""
    return re.sub(r"[\W_]+", "", _plier(nom))


def cle_ordre(nom: str) -> str:
    """Clé aux mots triés : « Jaime Perich » comme « Perich, Jaime ». Les
    initiales comptent (« F. Bellmunt » n'est pas « Bellmunt »)."""
    return " ".join(sorted(re.findall(r"\w+", _plier(nom))))


@dataclass
class IndexNoms:
    """Les formes de toutes les personnes sous leurs clés tolérées, calculées
    une fois pour un aperçu."""

    par_cle: dict[tuple[str, str], set[int]]
    personnes: dict[int, Personne]

    @classmethod
    def construire(cls, db: Session) -> IndexNoms:
        par_cle: dict[tuple[str, str], set[int]] = {}
        personnes: dict[int, Personne] = {}
        for p in db.scalars(select(Personne).options(selectinload(Personne.variantes))):
            personnes[p.id] = p
            for forme in [p.forme_retenue] + [v.forme for v in p.variantes]:
                for tolerance, cle in (
                    (TOLERANCE_ESPACES, cle_serree(forme)),
                    (TOLERANCE_ORDRE, cle_ordre(forme)),
                ):
                    if cle:
                        par_cle.setdefault((tolerance, cle), set()).add(p.id)
        return cls(par_cle=par_cle, personnes=personnes)


def rapprocher_tolerant(db: Session, nom: str, index: IndexNoms) -> Rapprochement:
    """Le rapprochement exact, sinon l'une des deux tolérances, si elle ne
    désigne qu'une personne."""
    r = rapprocher(db, nom)
    if r.personne is not None or r.ambigus:
        return r
    for tolerance, cle in (
        (TOLERANCE_ESPACES, cle_serree(nom)),
        (TOLERANCE_ORDRE, cle_ordre(nom)),
    ):
        ids = index.par_cle.get((tolerance, cle), set())
        if len(ids) == 1:
            return Rapprochement(
                personne=index.personnes[next(iter(ids))], tolerance=tolerance
            )
    return r


def creer_personne(
    db: Session,
    forme: str,
    *,
    genre: str = GenrePersonne.PERSONNE.value,
    naissance: str | None = None,
    mort: str | None = None,
    liens: list[str] | None = None,
    lot_id: str | None = None,
    utilisateur: str | None = None,
) -> Personne:
    forme = nettoyer_nom(forme)
    if not cle_nom(forme):
        raise PersonneInvalide("Le nom d'une personne ne peut pas être vide.")
    personne = Personne(
        forme_retenue=forme,
        cle=cle_nom(forme),
        genre=genre,
        naissance=naissance or None,
        mort=mort or None,
        liens=list(liens or []),
        lot_id=lot_id,
        cree_par=utilisateur,
    )
    db.add(personne)
    db.flush()
    return personne


def ajouter_variante(
    db: Session,
    personne: Personne,
    forme: str,
    *,
    genre: str = GenreVariante.GRAPHIE.value,
    lot_id: str | None = None,
) -> VariantePersonne | None:
    """Ajoute une variante ; rien si la forme est déjà celle de la personne.
    Refuse une forme qui désigne déjà une autre personne (une fusion s'impose)."""
    forme = nettoyer_nom(forme)
    cle = cle_nom(forme)
    if not cle or cle == personne.cle or any(v.cle == cle for v in personne.variantes):
        return None
    autre = rapprocher(db, forme)
    if (
        autre.personne is not None and autre.personne.id != personne.id
    ) or autre.ambigus:
        nom = autre.personne.forme_retenue if autre.personne else "plusieurs personnes"
        raise OperationIndexInterdite(
            f"« {forme} » désigne déjà {nom} : fusionner les deux personnes."
        )
    variante = VariantePersonne(forme=forme, cle=cle, genre=genre, lot_id=lot_id)
    personne.variantes.append(variante)
    db.flush()
    return variante


def variante_lue(
    db: Session,
    personne: Personne,
    forme: str,
    *,
    genre: str = GenreVariante.GRAPHIE.value,
    lot_id: str | None = None,
) -> tuple[VariantePersonne | None, bool]:
    """La variante de cette forme lue chez la personne, ajoutée si elle manque
    (vrai en second) ; aucune si c'est sa forme retenue. Sert un nom rapproché
    par tolérance ou rattaché à la main : la fois suivante, il l'est
    exactement."""
    cle = cle_nom(nettoyer_nom(forme))
    if not cle or cle == personne.cle:
        return None, False
    existante = next((v for v in personne.variantes if v.cle == cle), None)
    if existante is not None:
        return existante, False
    return ajouter_variante(db, personne, forme, genre=genre, lot_id=lot_id), True


def supprimer_variante(db: Session, personne: Personne, variante_id: int) -> None:
    variante = db.get(VariantePersonne, variante_id)
    if variante is None or variante.personne_id != personne.id:
        raise PersonneIntrouvable(f"Variante {variante_id} introuvable.")
    db.delete(variante)
    db.flush()


def personne_par_id(db: Session, personne_id: int) -> Personne:
    personne = db.get(Personne, personne_id)
    if personne is None:
        raise PersonneIntrouvable(f"Personne {personne_id} introuvable.")
    return personne


class FormulairePersonne(BaseModel):
    """Fiche d'une personne (la forme retenue et ce qui l'accompagne)."""

    forme_retenue: str
    genre: GenrePersonne = GenrePersonne.PERSONNE
    naissance: str | None = None
    mort: str | None = None
    notes: str | None = None
    uri_idref: str | None = None
    uri_bnf: str | None = None
    uri_viaf: str | None = None
    uri_wikidata: str | None = None
    liens: list[str] = []

    @field_validator(
        "naissance", "mort", "notes", "uri_idref", "uri_bnf", "uri_viaf", "uri_wikidata"
    )
    @classmethod
    def _vide_en_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None

    @field_validator("uri_idref", "uri_bnf", "uri_viaf", "uri_wikidata")
    @classmethod
    def _uri(cls, v: str | None) -> str | None:
        if v and not re.match(r"^https?://", v):
            raise ValueError("une adresse commence par http:// ou https://")
        return v

    @field_validator("liens", mode="before")
    @classmethod
    def _liens(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            v = v.split()
        liens = [x.strip() for x in v or [] if x and x.strip()]
        for lien in liens:
            if not re.match(r"^https?://", lien):
                raise ValueError(f"« {lien} » n'est pas une adresse web")
        return liens


def modifier_personne(
    db: Session,
    personne: Personne,
    formulaire: FormulairePersonne,
    *,
    version_attendue: int,
    utilisateur: str | None = None,
) -> Personne:
    if personne.version != version_attendue:
        raise ConflitVersion(
            version_attendue=version_attendue, version_actuelle=personne.version
        )
    forme = nettoyer_nom(formulaire.forme_retenue)
    cle = cle_nom(forme)
    if not cle:
        raise PersonneInvalide("La forme retenue ne peut pas être vide.")
    if cle != personne.cle:
        autre = rapprocher(db, forme)
        if (autre.personne and autre.personne.id != personne.id) or autre.ambigus:
            raise OperationIndexInterdite(
                f"« {forme} » désigne déjà une autre personne : les fusionner."
            )
        ancienne = personne.forme_retenue
        personne.forme_retenue, personne.cle = forme, cle
        # L'ancienne forme reste une variante ; la nouvelle n'en est plus une.
        for v in list(personne.variantes):
            if v.cle == cle:
                personne.variantes.remove(v)
        db.flush()
        ajouter_variante(db, personne, ancienne)
    for nom in (
        "genre",
        "naissance",
        "mort",
        "notes",
        "uri_idref",
        "uri_bnf",
        "uri_viaf",
        "uri_wikidata",
        "liens",
    ):
        valeur = getattr(formulaire, nom)
        setattr(personne, nom, valeur.value if nom == "genre" else valeur)
    personne.modifie_le = datetime.now()
    personne.modifie_par = utilisateur
    personne.version += 1
    db.flush()
    return personne


# ---------------------------------------------------------------------------
# Pseudonymes collectifs
# ---------------------------------------------------------------------------


def lier(db: Session, pseudonyme: Personne, membre: Personne) -> LienPersonne:
    """`pseudonyme` (un collectif, ou un pseudonyme à part) est celui de
    `membre`. Un collectif se lie à chacun de ses membres."""
    if pseudonyme.id == membre.id:
        raise OperationIndexInterdite("Une personne ne se lie pas à elle-même.")
    existant = db.scalar(
        select(LienPersonne).where(
            LienPersonne.personne_id == pseudonyme.id,
            LienPersonne.liee_id == membre.id,
        )
    )
    if existant is not None:
        return existant
    lien = LienPersonne(
        personne_id=pseudonyme.id,
        liee_id=membre.id,
        type=TypeLienPersonne.PSEUDONYME_DE.value,
    )
    db.add(lien)
    db.flush()
    return lien


def delier(db: Session, personne: Personne, lien_id: int) -> None:
    lien = db.get(LienPersonne, lien_id)
    if lien is None or personne.id not in (lien.personne_id, lien.liee_id):
        raise PersonneIntrouvable(f"Lien {lien_id} introuvable.")
    db.delete(lien)
    db.flush()


@dataclass
class LiensDePersonne:
    #: Les personnes dont elle est le pseudonyme (ses membres, pour un collectif).
    membres: list[tuple[LienPersonne, Personne]]
    #: Les pseudonymes (collectifs ou non) dont elle fait partie.
    pseudonymes: list[tuple[LienPersonne, Personne]]


def liens_de(db: Session, personne: Personne) -> LiensDePersonne:
    sortants = db.scalars(
        select(LienPersonne)
        .where(LienPersonne.personne_id == personne.id)
        .options(selectinload(LienPersonne.liee))
    )
    entrants = db.scalars(
        select(LienPersonne)
        .where(LienPersonne.liee_id == personne.id)
        .options(selectinload(LienPersonne.personne))
    )
    return LiensDePersonne(
        membres=sorted(((li, li.liee) for li in sortants), key=lambda c: c[1].cle),
        pseudonymes=sorted(
            ((li, li.personne) for li in entrants), key=lambda c: c[1].cle
        ),
    )


# ---------------------------------------------------------------------------
# Suggestions de doublons
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Suggestion:
    personne: Personne
    raison: str


def _decouper(forme: str) -> tuple[str, str | None]:
    """(nom de famille, initiale du prénom) d'une forme, en clés.

    « Ramoneda, Josep » → (« ramoneda », « j ») ; « J. Ramoneda » →
    (« ramoneda », « j ») ; « Cesc » → (« cesc », None). Le nom de famille
    est le dernier mot (avant la virgule s'il y en a une)."""
    cle = cle_nom(forme)
    if "," in cle:
        famille, _, prenoms = cle.partition(",")
    else:
        mots = cle.replace(".", ". ").split()
        famille, prenoms = (mots[-1], " ".join(mots[:-1])) if mots else ("", "")
    mots_famille = re.findall(r"\w+", famille)
    initiale = next(iter(re.findall(r"\w", prenoms)), None)
    return (mots_famille[-1] if mots_famille else "", initiale)


def _compacte(forme: str) -> str:
    return re.sub(r"\W+", "", cle_nom(forme))


def _a_une_lettre_pres(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    court, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1 :] == court for i in range(len(long_)))


def _est_simple(forme: str) -> bool:
    return len(re.findall(r"\w+", cle_nom(forme))) == 1


def _raison(formes_a: list[str], formes_b: list[str]) -> str | None:
    """Pourquoi deux jeux de formes pourraient désigner la même personne."""
    for a in formes_a:
        for b in formes_b:
            if cle_nom(a) == cle_nom(b):
                return f"même forme « {a} »"
            if _compacte(a) == _compacte(b):
                return f"« {a} » et « {b} » ne diffèrent que par les espaces ou la ponctuation"
            simple_a, simple_b = _est_simple(a), _est_simple(b)
            if simple_a and simple_b:
                ca, cb = cle_nom(a), cle_nom(b)
                if min(len(ca), len(cb)) >= 4 and _a_une_lettre_pres(ca, cb):
                    return f"« {a} » et « {b} » à une lettre près"
            elif not simple_a and not simple_b:
                fa, ia = _decouper(a)
                fb, ib = _decouper(b)
                if len(fa) >= 3 and fa == fb and (ia is None or ib is None or ia == ib):
                    return (
                        f"même nom de famille, initiale compatible (« {a} », « {b} »)"
                    )
    return None


def _formes(personne: Personne) -> list[str]:
    return [personne.forme_retenue] + [v.forme for v in personne.variantes]


def suggerer_pour_formes(
    db: Session, formes: list[str], *, exclure: set[int] | None = None, limite: int = 5
) -> list[Suggestion]:
    """Personnes qui pourraient être celle que désignent ces formes."""
    exclure = exclure or set()
    suggestions: list[Suggestion] = []
    personnes = db.scalars(select(Personne).options(selectinload(Personne.variantes)))
    for autre in personnes:
        if autre.id in exclure:
            continue
        raison = _raison(formes, _formes(autre))
        if raison:
            suggestions.append(Suggestion(autre, raison))
    suggestions.sort(key=lambda s: s.personne.cle)
    return suggestions[:limite]


def suggestions(db: Session, personne: Personne, limite: int = 5) -> list[Suggestion]:
    """Doublons probables d'une personne (hors celles qui lui sont liées)."""
    liens = liens_de(db, personne)
    exclure = {personne.id} | {p.id for _, p in liens.membres + liens.pseudonymes}
    return suggerer_pour_formes(db, _formes(personne), exclure=exclure, limite=limite)


# ---------------------------------------------------------------------------
# Fusion et lots
# ---------------------------------------------------------------------------

_CHAMPS_FICHE = (
    "naissance",
    "mort",
    "notes",
    "uri_idref",
    "uri_bnf",
    "uri_viaf",
    "uri_wikidata",
)


def nouveau_lot(
    db: Session, forme: FormeLot, source: str, utilisateur: str | None
) -> LotIndex:
    lot = LotIndex(
        id=str(uuid.uuid4()), forme=forme.value, source=source, cree_par=utilisateur
    )
    db.add(lot)
    db.flush()
    return lot


def fusionner(
    db: Session, garder: Personne, absorber: Personne, *, utilisateur: str | None = None
) -> LotIndex:
    """`absorber` devient une variante de `garder` : ses variantes, ses
    participations et ses liens la suivent, ses champs vides de `garder` la
    complètent. Journalisé et annulable (`annuler_lot`)."""
    if garder.id == absorber.id:
        raise OperationIndexInterdite("Une personne ne fusionne pas avec elle-même.")
    lot = nouveau_lot(
        db,
        FormeLot.FUSION,
        f"Fusion de « {absorber.forme_retenue} » dans « {garder.forme_retenue} »",
        utilisateur,
    )
    donnees: dict[str, Any] = {
        "garder_id": garder.id,
        "absorbee": {
            "id": absorber.id,
            "forme_retenue": absorber.forme_retenue,
            "genre": absorber.genre,
            "liens": list(absorber.liens or []),
            "lot_id": absorber.lot_id,
            "cree_par": absorber.cree_par,
            **{c: getattr(absorber, c) for c in _CHAMPS_FICHE},
        },
        "variantes_deplacees": [],
        "variantes_retirees": [],
        "participations_deplacees": [],
        "participations_retirees": [],
        "liens_deplaces": [],
        "liens_retires": [],
        "champs_completes": {},
        "liens_web_ajoutes": [],
    }
    variante_forme = _fusionner_variantes(db, garder, absorber, lot, donnees)
    _fusionner_participations(db, garder, absorber, variante_forme, donnees)
    _fusionner_liens(db, garder, absorber, donnees)
    for champ in _CHAMPS_FICHE:
        if not getattr(garder, champ) and getattr(absorber, champ):
            setattr(garder, champ, getattr(absorber, champ))
            donnees["champs_completes"][champ] = getattr(absorber, champ)
    nouveaux = [
        lien for lien in absorber.liens or [] if lien not in (garder.liens or [])
    ]
    if nouveaux:
        garder.liens = list(garder.liens or []) + nouveaux
        donnees["liens_web_ajoutes"] = nouveaux
    garder.version += 1
    garder.modifie_le, garder.modifie_par = datetime.now(), utilisateur
    db.delete(absorber)
    lot.donnees = donnees
    lot.bilan = {
        "variantes": len(donnees["variantes_deplacees"]) + (1 if variante_forme else 0),
        "participations": len(donnees["participations_deplacees"]),
    }
    db.flush()
    return lot


def _fusionner_variantes(
    db: Session,
    garder: Personne,
    absorber: Personne,
    lot: LotIndex,
    donnees: dict[str, Any],
) -> VariantePersonne | None:
    cles = {garder.cle} | {v.cle for v in garder.variantes}
    for v in list(absorber.variantes):
        if v.cle in cles:
            donnees["variantes_retirees"].append(
                {"forme": v.forme, "genre": v.genre, "lot_id": v.lot_id}
            )
            absorber.variantes.remove(v)
        else:
            donnees["variantes_deplacees"].append(v.id)
            cles.add(v.cle)
            db.execute(
                update(VariantePersonne)
                .where(VariantePersonne.id == v.id)
                .values(personne_id=garder.id)
            )
    db.flush()
    db.expire(absorber, ["variantes"])
    db.expire(garder, ["variantes"])
    variante_forme = None
    if absorber.cle not in cles:
        variante_forme = VariantePersonne(
            personne_id=garder.id,
            forme=absorber.forme_retenue,
            cle=absorber.cle,
            genre=GenreVariante.GRAPHIE.value,
            lot_id=lot.id,
        )
        db.add(variante_forme)
        db.flush()
    donnees["variante_creee"] = variante_forme.id if variante_forme else None
    return variante_forme


def _fusionner_participations(
    db: Session,
    garder: Personne,
    absorber: Personne,
    variante_forme: VariantePersonne | None,
    donnees: dict[str, Any],
) -> None:
    deja = {
        (p.piece_id, p.role)
        for p in db.scalars(
            select(Participation).where(Participation.personne_id == garder.id)
        )
    }
    for p in list(
        db.scalars(
            select(Participation).where(Participation.personne_id == absorber.id)
        )
    ):
        if (p.piece_id, p.role) in deja:
            donnees["participations_retirees"].append(
                {
                    "piece_id": p.piece_id,
                    "role": p.role,
                    "certitude": p.certitude,
                    "variante_id": p.variante_id,
                    "lot_id": p.lot_id,
                }
            )
            db.delete(p)
            continue
        donnees["participations_deplacees"].append(
            {"id": p.id, "variante_id": p.variante_id}
        )
        valeurs: dict[str, Any] = {"personne_id": garder.id}
        if p.variante_id is None and variante_forme is not None:
            valeurs["variante_id"] = variante_forme.id
        db.execute(
            update(Participation).where(Participation.id == p.id).values(**valeurs)
        )
        deja.add((p.piece_id, p.role))
    db.flush()
    db.expire(absorber, ["participations"])
    db.expire(garder, ["participations"])


def _fusionner_liens(
    db: Session, garder: Personne, absorber: Personne, donnees: dict[str, Any]
) -> None:
    liens = db.scalars(
        select(LienPersonne).where(
            (LienPersonne.personne_id == absorber.id)
            | (LienPersonne.liee_id == absorber.id)
        )
    )
    existants = {
        (li.personne_id, li.liee_id, li.type)
        for li in db.scalars(
            select(LienPersonne).where(
                (LienPersonne.personne_id == garder.id)
                | (LienPersonne.liee_id == garder.id)
            )
        )
    }
    for li in list(liens):
        source = garder.id if li.personne_id == absorber.id else li.personne_id
        cible = garder.id if li.liee_id == absorber.id else li.liee_id
        original = {
            "personne_id": li.personne_id,
            "liee_id": li.liee_id,
            "type": li.type,
        }
        if source == cible or (source, cible, li.type) in existants:
            donnees["liens_retires"].append(original)
            db.delete(li)
            continue
        donnees["liens_deplaces"].append({"id": li.id, **original})
        li.personne_id, li.liee_id = source, cible
        existants.add((source, cible, li.type))
    db.flush()


@dataclass
class BilanAnnulation:
    retires: dict[str, int] = field(default_factory=dict)
    gardees: list[str] = field(default_factory=list)


def lot_par_id(db: Session, lot_id: str) -> LotIndex:
    lot = db.get(LotIndex, lot_id)
    if lot is None:
        raise EntiteIntrouvable(f"Lot {lot_id} introuvable.")
    return lot


def annuler_lot(
    db: Session, lot: LotIndex, *, utilisateur: str | None = None
) -> BilanAnnulation:
    """Défait un lot : un import retire ce qu'il a créé (pièces,
    participations, variantes, personnes restées sans participation) ; une
    fusion recrée la personne absorbée et lui rend ce qui l'avait suivie ;
    une suppression recrée la personne, ses variantes, ses participations et
    les pièces parties avec elle."""
    if lot.annule:
        raise OperationIndexInterdite("Ce lot est déjà annulé.")
    if lot.forme == FormeLot.FUSION.value:
        bilan = _defaire_fusion(db, lot)
    elif lot.forme == FormeLot.SUPPRESSION.value:
        bilan = _defaire_suppression(db, lot)
    else:
        from archives_tool.api.services.index_pieces import retirer_lot_import

        bilan = retirer_lot_import(db, lot)
    lot.annule_le, lot.annule_par = datetime.now(), utilisateur
    db.flush()
    return bilan


def _defaire_fusion(db: Session, lot: LotIndex) -> BilanAnnulation:
    d = lot.donnees or {}
    garder = db.get(Personne, d.get("garder_id"))
    if garder is None:
        raise OperationIndexInterdite(
            "La personne gardée par cette fusion n'existe plus : rien à défaire."
        )
    a = d["absorbee"]
    rendue = Personne(
        forme_retenue=a["forme_retenue"],
        cle=cle_nom(a["forme_retenue"]),
        genre=a["genre"],
        liens=a["liens"],
        lot_id=a["lot_id"],
        cree_par=a["cree_par"],
        **{c: a.get(c) for c in _CHAMPS_FICHE},
    )
    db.add(rendue)
    db.flush()
    if d.get("variante_creee"):
        variante = db.get(VariantePersonne, d["variante_creee"])
        if variante is not None:
            db.delete(variante)
            db.flush()
    for vid in d["variantes_deplacees"]:
        db.execute(
            update(VariantePersonne)
            .where(
                VariantePersonne.id == vid, VariantePersonne.personne_id == garder.id
            )
            .values(personne_id=rendue.id)
        )
    for v in d["variantes_retirees"]:
        db.add(
            VariantePersonne(
                personne_id=rendue.id,
                forme=v["forme"],
                cle=cle_nom(v["forme"]),
                genre=v["genre"],
                lot_id=v["lot_id"],
            )
        )
    for p in d["participations_deplacees"]:
        db.execute(
            update(Participation)
            .where(Participation.id == p["id"], Participation.personne_id == garder.id)
            .values(
                personne_id=rendue.id,
                variante_id=_variante_ou_none(db, p["variante_id"]),
            )
        )
    for p in d["participations_retirees"]:
        if db.get(Piece, p["piece_id"]) is None:
            continue  # la pièce a été retirée depuis
        db.add(
            Participation(
                personne_id=rendue.id,
                **{**p, "variante_id": _variante_ou_none(db, p["variante_id"])},
            )
        )
    for li in d["liens_deplaces"]:
        db.execute(
            update(LienPersonne)
            .where(LienPersonne.id == li["id"])
            .values(
                personne_id=_rendre(li["personne_id"], a, rendue),
                liee_id=_rendre(li["liee_id"], a, rendue),
            )
        )
    for li in d["liens_retires"]:
        db.add(LienPersonne(**li))
    for champ, valeur in d["champs_completes"].items():
        if getattr(garder, champ) == valeur:
            setattr(garder, champ, None)
    if d["liens_web_ajoutes"]:
        garder.liens = [
            x for x in garder.liens or [] if x not in d["liens_web_ajoutes"]
        ]
    garder.version += 1
    db.flush()
    db.expire_all()
    return BilanAnnulation(
        retires={
            "personne rendue": 1,
            "participations rendues": len(d["participations_deplacees"]),
        }
    )


def _variante_ou_none(db: Session, variante_id: int | None) -> int | None:
    if variante_id is None or db.get(VariantePersonne, variante_id) is None:
        return None
    return variante_id


def _rendre(ancien_id: int, absorbee: dict[str, Any], rendue: Personne) -> int:
    """L'id d'un lien déplacé : l'absorbée (recréée sous un nouvel id) ou
    l'autre personne, inchangée."""
    return ancien_id if ancien_id != absorbee.get("id") else rendue.id


# ---------------------------------------------------------------------------
# Supprimer une personne (lot 2 bis)
# ---------------------------------------------------------------------------


@dataclass
class EffetSuppression:
    """Ce que la suppression d'une personne emporterait (pour la confirmer)."""

    participations: int = 0
    items: int = 0
    #: Pièces restées sans participation ni partie : elles partent aussi.
    pieces: int = 0
    #: Personnes liées (pseudonyme ↔ membre) : la suppression est refusée.
    liees: list[Personne] = field(default_factory=list)


def _liens_de(db: Session, personne: Personne) -> list[LienPersonne]:
    return list(
        db.scalars(
            select(LienPersonne).where(
                (LienPersonne.personne_id == personne.id)
                | (LienPersonne.liee_id == personne.id)
            )
        )
    )


def _pieces_orphelines(personne: Personne) -> list[Piece]:
    """Les pièces que la personne laisserait sans participation ni partie."""
    pieces = {p.piece.id: p.piece for p in personne.participations}
    return [
        pc
        for pc in pieces.values()
        if all(q.personne_id == personne.id for q in pc.participations)
        and not pc.parties
    ]


def effet_suppression(db: Session, personne: Personne) -> EffetSuppression:
    liees = [
        li.liee if li.personne_id == personne.id else li.personne
        for li in _liens_de(db, personne)
    ]
    return EffetSuppression(
        participations=len(personne.participations),
        items=len({p.piece.item_id for p in personne.participations}),
        pieces=len(_pieces_orphelines(personne)),
        liees=sorted(liees, key=lambda x: x.cle),
    )


def supprimer_personne(
    db: Session, personne: Personne, *, utilisateur: str | None = None
) -> LotIndex:
    """Retire la personne, ses variantes, ses participations et les pièces
    restées sans participation ni partie. Refusé tant qu'elle est liée à un
    pseudonyme ou à un membre. Journalisé et annulable (`annuler_lot`)."""
    liees = effet_suppression(db, personne).liees
    if liees:
        noms = ", ".join(x.forme_retenue for x in liees)
        raise OperationIndexInterdite(
            f"« {personne.forme_retenue} » est liée à {noms} : retirer le lien d'abord."
        )
    orphelines = _pieces_orphelines(personne)
    donnees: dict[str, Any] = {
        "personne": {
            "forme_retenue": personne.forme_retenue,
            "genre": personne.genre,
            "liens": list(personne.liens or []),
            "lot_id": personne.lot_id,
            "cree_par": personne.cree_par,
            **{c: getattr(personne, c) for c in _CHAMPS_FICHE},
        },
        "variantes": [
            {"id": v.id, "forme": v.forme, "genre": v.genre, "lot_id": v.lot_id}
            for v in personne.variantes
        ],
        "participations": [
            {
                "piece_id": p.piece_id,
                "role": p.role,
                "certitude": p.certitude,
                "lot_id": p.lot_id,
                "variante_id": p.variante_id,
                "cree_par": p.cree_par,
            }
            for p in personne.participations
        ],
        "pieces": [_instantane_piece(pc) for pc in orphelines],
    }
    lot = nouveau_lot(
        db,
        FormeLot.SUPPRESSION,
        f"Suppression de « {personne.forme_retenue} »",
        utilisateur,
    )
    lot.donnees = donnees
    lot.bilan = {
        "participations": len(donnees["participations"]),
        "variantes": len(donnees["variantes"]),
        "pièces": len(orphelines),
    }
    for pc in orphelines:
        db.delete(pc)  # leurs participations, toutes de la personne, avec elles
    db.flush()
    db.expire(personne, ["participations"])
    db.delete(personne)
    db.flush()
    return lot


def _instantane_piece(pc: Piece) -> dict[str, Any]:
    return {
        "id": pc.id,
        "item_id": pc.item_id,
        "type": pc.type,
        "titre": pc.titre,
        "notes": pc.notes,
        "lot_id": pc.lot_id,
        "origine": pc.origine,
        "partie_de_id": pc.partie_de_id,
        "cree_par": pc.cree_par,
        "emplacements": [
            {
                "fichier_id": e.fichier_id,
                "page": e.page,
                "ordre": e.ordre,
                "page_imprimee": e.page_imprimee,
                "annotation_id": e.annotation_id,
            }
            for e in pc.emplacements
        ],
    }


def _defaire_suppression(db: Session, lot: LotIndex) -> BilanAnnulation:
    d = lot.donnees or {}
    a = d["personne"]
    rendue = Personne(
        forme_retenue=a["forme_retenue"],
        cle=cle_nom(a["forme_retenue"]),
        genre=a["genre"],
        liens=a["liens"],
        lot_id=a["lot_id"],
        cree_par=a["cree_par"],
        **{c: a.get(c) for c in _CHAMPS_FICHE},
    )
    db.add(rendue)
    db.flush()
    variantes: dict[int, int] = {}
    for v in d["variantes"]:
        nouvelle = VariantePersonne(
            personne_id=rendue.id,
            forme=v["forme"],
            cle=cle_nom(v["forme"]),
            genre=v["genre"],
            lot_id=v["lot_id"],
        )
        db.add(nouvelle)
        db.flush()
        variantes[v["id"]] = nouvelle.id
    pieces = {pc["id"]: _rendre_piece(db, pc) for pc in d["pieces"]}
    rendues = 0
    for p in d["participations"]:
        piece_id = pieces.get(p["piece_id"], p["piece_id"])
        if piece_id is None or db.get(Piece, piece_id) is None:
            continue  # la pièce a été retirée depuis
        db.add(
            Participation(
                piece_id=piece_id,
                personne_id=rendue.id,
                variante_id=variantes.get(p["variante_id"]),
                role=p["role"],
                certitude=p["certitude"],
                lot_id=p["lot_id"],
                cree_par=p["cree_par"],
            )
        )
        rendues += 1
    db.flush()
    db.expire_all()
    return BilanAnnulation(
        retires={
            "personne rendue": 1,
            "participations rendues": rendues,
            "pièces rendues": sum(1 for v in pieces.values() if v is not None),
        }
    )


def _rendre_piece(db: Session, pc: dict[str, Any]) -> int | None:
    """Recrée une pièce partie avec la personne (sous un nouvel id), si son
    item existe encore ; ses emplacements dont le fichier existe encore."""
    from archives_tool.models import Item

    if db.get(Item, pc["item_id"]) is None:
        return None
    parent = pc["partie_de_id"]
    piece = Piece(
        item_id=pc["item_id"],
        type=pc["type"],
        titre=pc["titre"],
        notes=pc["notes"],
        lot_id=pc["lot_id"],
        origine=pc["origine"],
        partie_de_id=parent if parent and db.get(Piece, parent) else None,
        cree_par=pc["cree_par"],
    )
    db.add(piece)
    db.flush()
    for e in pc["emplacements"]:
        if db.get(Fichier, e["fichier_id"]) is None:
            continue
        annotation = e["annotation_id"]
        db.add(
            Emplacement(
                piece_id=piece.id,
                fichier_id=e["fichier_id"],
                page=e["page"],
                ordre=e["ordre"],
                page_imprimee=e["page_imprimee"],
                annotation_id=annotation
                if annotation and db.get(AnnotationRegion, annotation)
                else None,
            )
        )
    db.flush()
    return piece.id
