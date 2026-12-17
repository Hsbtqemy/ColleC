"""Suggestions de l'index depuis la couche texte (TRA-1, lot 2 ter ; cadrage
§§ 10 et 12).

Les lignes de crédit du texte d'une page (« Textos: X. Dibujos: Y »,
« (Dibujos: FORGES) », « Fotos: … ») proposent des participations sur cette
page. Un **profil** dit quels intitulés lire et le rôle de chacun ; une
signature « por X » n'est proposée que si le nom est déjà connu.

Comme un import (principe 3) : un **aperçu** d'abord, par fonds, collection
ou item, qui montre ce qui serait écrit, ce qui est déjà dans l'index, les
noms inconnus et ce qui n'est pas compris ; rien n'est écrit sans
validation. Un nom inconnu s'ignore, se crée ou se **rattache** à une personne
de l'index (sa forme lue devient alors une variante) ; jamais d'office. Le
rapprochement est exact, sinon toléré et marqué (`rapprocher_tolerant`).

Une ligne qui porte un crédit principal (texte, scénario, entretien) donne une
pièce « Article » ; ses autres crédits (dessins, photos) sont des pièces qui
en font partie (cadrage § 11). L'écriture forme un lot annulable ; relancer
ne recrée rien (chaque pièce garde sa ligne d'origine).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.index_import import (
    BilanImport,
    lire_table_roles,
)
from archives_tool.api.services.index_personnes import (
    IndexNoms,
    Suggestion,
    cle_nom,
    cle_serree,
    creer_personne,
    nettoyer_nom,
    nouveau_lot,
    rapprocher,
    rapprocher_tolerant,
    suggerer_pour_formes,
    variante_lue,
)
from archives_tool.api.services.index_pieces import (
    VOCAB_ROLES,
    VOCAB_TYPES,
    libelles,
    valeur_index,
)
from archives_tool.models import (
    Certitude,
    Emplacement,
    Fichier,
    FormeLot,
    GenreVariante,
    Item,
    Participation,
    Personne,
    Piece,
    VariantePersonne,
)
from archives_tool.models.page_fichier import PageFichier
from archives_tool.profils.generateur import _slugifier

#: Intitulés lus par défaut (espagnol, catalan, français, anglais), et leur
#: rôle ; « Texte + Dessin » : un crédit à deux rôles. La casse, les accents
#: et les lettres espacées de l'OCR (« D IB U JO S ») ne comptent pas.
MOTIFS_PAR_DEFAUT: dict[str, str] = {
    "Texto": "Texte",
    "Textos": "Texte",
    "Text": "Texte",
    "Texte": "Texte",
    "Textes": "Texte",
    "Letra": "Texte",
    "Dibujo": "Dessin",
    "Dibujos": "Dessin",
    "Dibuix": "Dessin",
    "Dibuixos": "Dessin",
    "Ilustración": "Dessin",
    "Ilustraciones": "Dessin",
    "Il·lustració": "Dessin",
    "Il·lustracions": "Dessin",
    "Dessin": "Dessin",
    "Dessins": "Dessin",
    "Illustration": "Dessin",
    "Illustrations": "Dessin",
    "Foto": "Photographie",
    "Fotos": "Photographie",
    "Fotografía": "Photographie",
    "Fotografías": "Photographie",
    "Fotografia": "Photographie",
    "Fotografies": "Photographie",
    "Photo": "Photographie",
    "Photos": "Photographie",
    "Photographie": "Photographie",
    "Photographies": "Photographie",
    "Guion": "Scénario",
    "Guió": "Scénario",
    "Scénario": "Scénario",
    "Entrevista": "Entretien",
    "Entretien": "Entretien",
    "Texto y dibujo": "Texte + Dessin",
    "Texto y dibujos": "Texte + Dessin",
    "Text i dibuix": "Texte + Dessin",
    "Texte et dessin": "Texte + Dessin",
    "Texte et dessins": "Texte + Dessin",
}

NOUVELLE = "nouvelle"
DEJA = "deja"
INCONNU = "inconnu"
AMBIGU = "ambigu"
LIBELLES_STATUT = {
    NOUVELLE: "à écrire",
    DEJA: "déjà dans l'index",
    INCONNU: "nom inconnu",
    AMBIGU: "ambigu",
}


class ProfilTexteInvalide(ValueError):
    pass


# ---------------------------------------------------------------------------
# Profil
# ---------------------------------------------------------------------------


class ProfilTexte(BaseModel):
    """Comment lire les crédits. Rôles et types sont des libellés de
    vocabulaire, créés au premier usage."""

    model_config = ConfigDict(extra="forbid")

    forme: Literal["texte"] = "texte"
    #: Intitulé lu → rôle (« Texte + Dessin » pour deux rôles).
    motifs: dict[str, str] = Field(default_factory=lambda: dict(MOTIFS_PAR_DEFAUT))
    #: Proposer les signatures « por X » (« par X », « by X ») de noms connus.
    signatures: bool = True
    role_signature: str = "Texte"
    #: Rôles qui font de la ligne un article ; les autres crédits en font
    #: partie.
    roles_principaux: list[str] = ["Texte", "Scénario", "Entretien"]
    type_principal: str = "Article"
    #: Type de la pièce d'un crédit qui n'est pas principal, par rôle (à
    #: défaut, le rôle lui-même).
    types: dict[str, str] = {"Dessin": "Dessin", "Photographie": "Photographie"}
    certitude: Certitude = Certitude.ATTRIBUEE

    @model_validator(mode="after")
    def _coherence(self) -> ProfilTexte:
        if not self.motifs:
            raise ValueError("un profil de texte demande au moins un motif")
        for intitule, roles in self.motifs.items():
            if not intitule.strip() or not _roles(roles):
                raise ValueError(f"motif sans intitulé ou sans rôle : « {intitule} »")
        return self

    def est_principal(self, roles: list[str]) -> bool:
        principaux = {r.casefold() for r in self.roles_principaux}
        return any(r.casefold() in principaux for r in roles)

    def type_partie(self, role: str) -> str:
        return self.types.get(role, role)


def _roles(valeur: str) -> list[str]:
    return [r.strip() for r in valeur.split("+") if r.strip()]


def charger_profil_texte(chemin: Path) -> ProfilTexte:
    try:
        brut = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ProfilTexteInvalide(f"profil illisible : {e}") from e
    if not isinstance(brut, dict):
        raise ProfilTexteInvalide("le profil doit être un dictionnaire YAML")
    try:
        return ProfilTexte.model_validate(brut)
    except ValidationError as e:
        raise ProfilTexteInvalide(str(e)) from e


def profil_texte_depuis_formulaire(valeurs: dict[str, str]) -> ProfilTexte:
    """Le profil du formulaire : la table des motifs (« intitulé = rôle »),
    les signatures, la certitude ; le reste par défaut."""
    try:
        return ProfilTexte(
            motifs=lire_table_roles(valeurs.get("motifs", "")),
            signatures=bool(valeurs.get("signatures")),
            certitude=valeurs.get("certitude") or Certitude.ATTRIBUEE.value,
        )
    except ValidationError as e:
        messages = "; ".join(err["msg"] for err in e.errors())
        raise ProfilTexteInvalide(messages) from e


# ---------------------------------------------------------------------------
# Lecture des crédits
# ---------------------------------------------------------------------------


@lru_cache(maxsize=4096)
def _plier_caractere(c: str) -> str:
    base = "".join(
        x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)
    )
    plie = (base or c).casefold()
    return plie[0] if plie else c


def _plier(texte: str) -> str:
    """Sans accents ni casse, caractère pour caractère (même longueur : les
    positions trouvées valent dans le texte d'origine)."""
    return "".join(map(_plier_caractere, texte))


def peut_porter_un_credit(ligne: str) -> bool:
    """Filtre rapide : un crédit a ses deux-points, une signature commence
    par « por », « par » ou « by »."""
    debut = ligne.lstrip()[:4].casefold()
    return ":" in ligne or debut.startswith(("por ", "par ", "by "))


def _motif_regex(intitule: str) -> str:
    """L'intitulé plié, une espace possible entre deux lettres (« D IB U JO
    S » : lettres espacées de l'OCR)."""
    morceaux = []
    for c in _plier(intitule.strip()):
        if c.isspace():
            morceaux.append(r"\s+")
        elif c.isalnum():
            morceaux.append(re.escape(c) + r"\s?")
        else:
            morceaux.append(re.escape(c))
    motif = "".join(morceaux)
    return motif[: -len(r"\s?")] if motif.endswith(r"\s?") else motif


_SEPARATEURS = re.compile(r"\s+(?:y|et|and)\s+|\s*[,/&;]\s*", re.IGNORECASE)
_SIGNATURE = re.compile(r"^\s*(?:por|par|by)\s+(\S.{1,58}?)\s*\.?\s*$")


def raison_rejet(nom: str) -> str | None:
    """Pourquoi un morceau lu n'est pas pris pour un nom (une phrase, un
    numéro de page…), ou None."""
    if not nom[:1].isalpha():
        return "ne commence pas par une lettre"
    if nom[:1].islower():
        return "commence par une minuscule"
    if re.search(r"\d", nom):
        return "contient des chiffres"
    if len([m for m in nom.split() if len(m) > 2]) > 5:
        return "trop de mots pour un nom"
    return None


def noms_du_credit(segment: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Les noms d'un crédit (« V. Montalbán y J. Ramoneda »), et les
    morceaux écartés avec leur raison."""
    seg = re.split(r"[)\]|]|\s{3,}", segment)[0]
    seg = seg.strip(" \t.;:-–—(«»\"'")
    noms: list[str] = []
    rejets: list[tuple[str, str]] = []
    for brut in _SEPARATEURS.split(seg):
        nom = re.sub(r"[\s.\d]+$", "", brut).strip(" .(«»\"'")
        if len(nom) < 2:
            continue
        raison = raison_rejet(nom)
        if raison:
            rejets.append((nom, raison))
        else:
            noms.append(nettoyer_nom(nom))
    return noms, rejets


@dataclass(frozen=True)
class CreditLu:
    intitule: str
    roles: tuple[str, ...]
    noms: tuple[str, ...]
    rejets: tuple[tuple[str, str], ...]


class LecteurCredits:
    """Les crédits d'une ligne selon les motifs d'un profil."""

    def __init__(self, profil: ProfilTexte) -> None:
        intitules = sorted(profil.motifs, key=len, reverse=True)
        self._motifs = [
            (i, tuple(_roles(profil.motifs[i])), re.compile(_motif_regex(i)))
            for i in intitules
        ]
        alternance = "|".join(f"(?:{m.pattern})" for _, _, m in self._motifs)
        self._tous = re.compile(rf"(?<!\w)(?:{alternance})\s*:\s*")

    def credits(self, ligne: str, plie: str | None = None) -> list[CreditLu]:
        plie = plie if plie is not None else _plier(ligne)
        if ":" not in ligne:
            return []
        trouves = list(self._tous.finditer(plie))
        credits = []
        for k, m in enumerate(trouves):
            fin = trouves[k + 1].start() if k + 1 < len(trouves) else len(ligne)
            lu = re.sub(r"\s*:\s*$", "", plie[m.start() : m.end()])
            intitule, roles = next(
                ((i, r) for i, r, rx in self._motifs if rx.fullmatch(lu)),
                (lu, ()),
            )
            noms, rejets = noms_du_credit(ligne[m.end() : fin])
            if roles and (noms or rejets):
                credits.append(CreditLu(intitule, roles, tuple(noms), tuple(rejets)))
        return credits

    @staticmethod
    def signature(ligne: str, plie: str | None = None) -> str | None:
        m = _SIGNATURE.match(plie if plie is not None else _plier(ligne))
        if not m:
            return None
        nom = ligne[m.start(1) : m.end(1)].strip(" .")
        if raison_rejet(nom) or len([x for x in nom.split() if len(x) > 2]) > 4:
            return None
        return nettoyer_nom(nom)


# ---------------------------------------------------------------------------
# Aperçu
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    """Ce qu'on fait d'un nom inconnu : l'ignorer, créer la personne, ou le
    rattacher à une personne de l'index (`cible` : une de ses formes)."""

    action: Literal["ignorer", "creer", "rattacher"] = "ignorer"
    cible: str = ""


@dataclass
class NomTexte:
    """Un nom lu dans un crédit et ce qu'il désigne."""

    forme: str
    cle: str
    personne: Personne | None = None
    variante: VariantePersonne | None = None
    ambigus: list[Personne] = field(default_factory=list)
    tolerance: str | None = None
    #: `creer` ou `rattacher`, pour un nom inconnu décidé dans l'aperçu.
    decision: str | None = None
    statut: str = INCONNU


@dataclass
class CreditTexte:
    intitule: str
    roles: list[str]
    noms: list[NomTexte]
    rejets: list[tuple[str, str]]
    principal: bool


@dataclass
class LigneTexte:
    """Une ligne de crédit (ou une signature) d'une page."""

    item: Item
    fichier: Fichier
    page: int
    texte: str
    credits: list[CreditTexte]
    origine: str
    signature: bool = False

    @property
    def a_ecrire(self) -> bool:
        return any(n.statut == NOUVELLE for c in self.credits for n in c.noms)


@dataclass
class NomInconnu:
    forme: str
    cle: str
    occurrences: int = 0
    exemple: str = ""
    item_cote: str = ""
    suggestions: list[Suggestion] = field(default_factory=list)
    decision: Decision = field(default_factory=Decision)
    erreur: str | None = None


@dataclass
class PlanTexte:
    profil: ProfilTexte
    items: list[Item] = field(default_factory=list)
    lignes: list[LigneTexte] = field(default_factory=list)
    inconnus: dict[str, NomInconnu] = field(default_factory=dict)
    pages_lues: int = 0
    items_sans_texte: int = 0
    signatures_ignorees: int = 0

    def _noms(self) -> list[NomTexte]:
        return [n for lg in self.lignes for c in lg.credits for n in c.noms]

    def nombre(self, statut: str) -> int:
        return sum(1 for n in self._noms() if n.statut == statut)

    @property
    def tolerees(self) -> int:
        return sum(1 for n in self._noms() if n.tolerance and n.statut == NOUVELLE)

    @property
    def rejets(self) -> int:
        return sum(len(c.rejets) for lg in self.lignes for c in lg.credits)

    @property
    def a_ecrire(self) -> bool:
        return any(lg.a_ecrire for lg in self.lignes)

    def lignes_par_item(self) -> list[tuple[Item, list[LigneTexte]]]:
        groupes: dict[int, tuple[Item, list[LigneTexte]]] = {}
        for lg in self.lignes:
            groupes.setdefault(lg.item.id, (lg.item, []))[1].append(lg)
        return list(groupes.values())


def _codes_roles(db: Session) -> dict[str, str]:
    """Libellé (plié) → code des rôles existants."""
    return {lib.casefold(): code for code, lib in libelles(db, VOCAB_ROLES).items()}


def _code(codes: dict[str, str], libelle: str) -> str:
    return codes.get(libelle.casefold()) or _slugifier(libelle)


def _deja_dans_index(
    db: Session, item_ids: list[int]
) -> set[tuple[int, int, int, str]]:
    """(fichier, page, personne, rôle) des participations qui ont un
    emplacement dans ces items."""
    if not item_ids:
        return set()
    lignes = db.execute(
        select(
            Emplacement.fichier_id,
            Emplacement.page,
            Participation.personne_id,
            Participation.role,
        )
        .join(Participation, Participation.piece_id == Emplacement.piece_id)
        .join(Piece, Piece.id == Emplacement.piece_id)
        .where(Piece.item_id.in_(item_ids))
    )
    return {tuple(x) for x in lignes}  # type: ignore[misc]


def _pages(db: Session, item: Item) -> list[tuple[PageFichier, Fichier]]:
    return list(
        db.execute(
            select(PageFichier, Fichier)
            .join(Fichier, Fichier.id == PageFichier.fichier_id)
            .where(Fichier.item_id == item.id, PageFichier.texte.is_not(None))
            .order_by(Fichier.ordre, Fichier.id, PageFichier.numero)
        ).tuples()
    )


def origine_ligne(fichier: Fichier, page: int, texte: str) -> str:
    """L'origine d'une pièce suggérée : l'image, la page et la ligne lue."""
    return f"texte#{fichier.nom_fichier}#{page}#{cle_serree(texte)[:80]}"


class _Planificateur:
    def __init__(
        self,
        db: Session,
        profil: ProfilTexte,
        items: list[Item],
        decisions: dict[str, Decision],
    ) -> None:
        self.db = db
        self.plan = PlanTexte(profil=profil, items=items)
        self.decisions = decisions
        self.index = IndexNoms.construire(db)
        self.codes = _codes_roles(db)
        self.deja = _deja_dans_index(db, [i.id for i in items])
        self.lecteur = LecteurCredits(profil)
        self.cibles: dict[str, Personne] = {}
        self.erreurs_cibles: dict[str, str] = {}
        for cle, d in decisions.items():
            if d.action != "rattacher":
                continue
            r = rapprocher(db, d.cible)
            if r.personne is not None:
                self.cibles[cle] = r.personne
            else:
                self.erreurs_cibles[cle] = (
                    f"« {d.cible} » ne désigne aucune personne de l'index"
                    if not r.ambigus
                    else f"« {d.cible} » désigne plusieurs personnes"
                )

    def planifier(self) -> PlanTexte:
        vues: set[tuple[int, str]] = set()
        for item in self.plan.items:
            pages = _pages(self.db, item)
            if not pages:
                self.plan.items_sans_texte += 1
                continue
            for page_fichier, fichier in pages:
                self.plan.pages_lues += 1
                for texte in (page_fichier.texte or "").splitlines():
                    ligne = self._ligne(item, fichier, page_fichier.numero, texte)
                    if ligne is None or (item.id, ligne.origine) in vues:
                        continue
                    vues.add((item.id, ligne.origine))
                    self.plan.lignes.append(ligne)
        self._suggerer()
        return self.plan

    def _ligne(
        self, item: Item, fichier: Fichier, page: int, texte: str
    ) -> LigneTexte | None:
        profil = self.plan.profil
        if not peut_porter_un_credit(texte):
            return None
        plie = _plier(texte)
        lus = self.lecteur.credits(texte, plie)
        signature = False
        if not lus and profil.signatures:
            nom = self.lecteur.signature(texte, plie)
            if nom is None:
                return None
            r = rapprocher_tolerant(self.db, nom, self.index)
            if r.personne is None:
                self.plan.signatures_ignorees += 1
                return None
            lus = [CreditLu("por", (profil.role_signature,), (nom,), ())]
            signature = True
        if not lus:
            return None
        texte = texte.strip()
        credits = []
        for lu in lus:
            noms = [self._nom(forme, item, texte) for forme in lu.noms]
            credit = CreditTexte(
                intitule=lu.intitule,
                roles=list(lu.roles),
                noms=noms,
                rejets=list(lu.rejets),
                principal=profil.est_principal(list(lu.roles)),
            )
            for n in noms:
                n.statut = self._statut(n, credit, fichier.id, page)
            credits.append(credit)
        return LigneTexte(
            item=item,
            fichier=fichier,
            page=page,
            texte=texte,
            credits=credits,
            origine=origine_ligne(fichier, page, texte),
            signature=signature,
        )

    def _nom(self, forme: str, item: Item, texte: str) -> NomTexte:
        r = rapprocher_tolerant(self.db, forme, self.index)
        n = NomTexte(
            forme=forme,
            cle=cle_nom(forme),
            personne=r.personne,
            variante=r.variante,
            ambigus=r.ambigus,
            tolerance=r.tolerance,
        )
        if n.personne is not None or n.ambigus:
            return n
        inconnu = self.plan.inconnus.setdefault(
            n.cle,
            NomInconnu(forme=forme, cle=n.cle, exemple=texte, item_cote=item.cote),
        )
        inconnu.occurrences += 1
        decision = self.decisions.get(n.cle)
        if decision is not None:
            inconnu.decision = decision
            inconnu.erreur = self.erreurs_cibles.get(n.cle)
            if decision.action == "creer":
                n.decision = "creer"
            elif decision.action == "rattacher" and n.cle in self.cibles:
                n.personne, n.decision = self.cibles[n.cle], "rattacher"
        return n

    def _statut(
        self, n: NomTexte, credit: CreditTexte, fichier_id: int, page: int
    ) -> str:
        if n.ambigus:
            return AMBIGU
        if n.personne is None:
            return NOUVELLE if n.decision == "creer" else INCONNU
        if all(
            (fichier_id, page, n.personne.id, _code(self.codes, role)) in self.deja
            for role in credit.roles
        ):
            return DEJA
        return NOUVELLE

    def _suggerer(self) -> None:
        for inconnu in self.plan.inconnus.values():
            inconnu.suggestions = suggerer_pour_formes(
                self.db, [inconnu.forme], limite=3
            )


def planifier_texte(
    db: Session,
    profil: ProfilTexte,
    items: list[Item],
    decisions: dict[str, Decision] | None = None,
) -> PlanTexte:
    """Ce que les crédits du texte de ces items proposeraient, sans rien
    écrire. `decisions` : ce qu'on fait des noms inconnus (par clé)."""
    return _Planificateur(db, profil, items, decisions or {}).planifier()


def decisions_depuis_formulaire(valeurs: dict[str, str]) -> dict[str, Decision]:
    """`nom-N` (la clé du nom), `decision-N`, `cible-N` → décisions."""
    decisions: dict[str, Decision] = {}
    for champ, cle in valeurs.items():
        if not champ.startswith("nom-"):
            continue
        n = champ.removeprefix("nom-")
        action = valeurs.get(f"decision-{n}", "ignorer")
        if action not in ("ignorer", "creer", "rattacher"):
            continue
        decisions[cle] = Decision(action, valeurs.get(f"cible-{n}", "").strip())  # type: ignore[arg-type]
    return decisions


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


class _Ecrivain:
    def __init__(
        self, db: Session, plan: PlanTexte, bilan: BilanImport, utilisateur: str | None
    ) -> None:
        self.db = db
        self.plan = plan
        self.bilan = bilan
        self.utilisateur = utilisateur
        self.lot_id = bilan.lot.id  # type: ignore[union-attr]
        self.creees: dict[str, Personne] = {}
        self.deja = _deja_dans_index(db, [i.id for i in plan.items])
        self.existantes = {
            (i, o): pid
            for pid, i, o in db.execute(
                select(Piece.id, Piece.item_id, Piece.origine).where(
                    Piece.item_id.in_([i.id for i in plan.items]),
                    Piece.origine.is_not(None),
                )
            )
        }

    def ecrire(self) -> None:
        for ligne in self.plan.lignes:
            if ligne.a_ecrire:
                self._ligne(ligne)

    def _ligne(self, ligne: LigneTexte) -> None:
        profil = self.plan.profil
        principaux = [c for c in ligne.credits if c.principal]
        parent = None
        if principaux and (
            any(n.statut == NOUVELLE for c in principaux for n in c.noms)
            or (ligne.item.id, ligne.origine) in self.existantes
        ):
            parent = self._piece(ligne, profil.type_principal, ligne.origine, None)
            for credit in principaux:
                self._participations(ligne, credit, parent)
        for k, credit in enumerate(ligne.credits):
            if credit.principal or not any(n.statut == NOUVELLE for n in credit.noms):
                continue
            role = credit.roles[0]
            origine = f"{ligne.origine}#{_slugifier(role)}#{k}"
            piece = self._piece(ligne, profil.type_partie(role), origine, parent)
            self._participations(ligne, credit, piece)

    def _piece(
        self, ligne: LigneTexte, type_libelle: str, origine: str, parent: Piece | None
    ) -> Piece:
        existante = self.existantes.get((ligne.item.id, origine))
        if existante is not None:
            return self.db.get(Piece, existante)  # type: ignore[return-value]
        piece = Piece(
            item_id=ligne.item.id,
            type=valeur_index(self.db, VOCAB_TYPES, type_libelle).code,
            origine=origine,
            partie_de_id=parent.id if parent is not None else None,
            lot_id=self.lot_id,
            cree_par=self.utilisateur,
        )
        self.db.add(piece)
        self.db.flush()
        self.db.add(
            Emplacement(piece_id=piece.id, fichier_id=ligne.fichier.id, page=ligne.page)
        )
        self.existantes[(ligne.item.id, origine)] = piece.id
        self.bilan.pieces += 1
        return piece

    def _personne(self, n: NomTexte) -> tuple[Personne, VariantePersonne | None]:
        if n.decision == "creer":
            if n.cle not in self.creees:
                self.creees[n.cle] = creer_personne(
                    self.db, n.forme, lot_id=self.lot_id, utilisateur=self.utilisateur
                )
                self.bilan.personnes += 1
            return self.creees[n.cle], None
        assert n.personne is not None
        if n.decision == "rattacher" or n.tolerance:
            genre = (
                GenreVariante.SIGNATURE.value
                if n.decision == "rattacher"
                else GenreVariante.GRAPHIE.value
            )
            variante, ajoutee = variante_lue(
                self.db, n.personne, n.forme, genre=genre, lot_id=self.lot_id
            )
            self.bilan.variantes += ajoutee
            return n.personne, variante
        return n.personne, n.variante

    def _participations(
        self, ligne: LigneTexte, credit: CreditTexte, piece: Piece
    ) -> None:
        certitude = Certitude(self.plan.profil.certitude).value
        for n in credit.noms:
            if n.statut != NOUVELLE:
                continue
            personne, variante = self._personne(n)
            for role in credit.roles:
                code = valeur_index(self.db, VOCAB_ROLES, role).code
                cle = (ligne.fichier.id, ligne.page, personne.id, code)
                if cle in self.deja:
                    continue
                self.deja.add(cle)
                self.db.add(
                    Participation(
                        piece_id=piece.id,
                        personne_id=personne.id,
                        variante_id=variante.id if variante else None,
                        role=code,
                        certitude=certitude,
                        lot_id=self.lot_id,
                        cree_par=self.utilisateur,
                    )
                )
                self.db.flush()
                self.bilan.participations += 1


def appliquer_texte(
    db: Session, plan: PlanTexte, *, source: str, utilisateur: str | None = None
) -> BilanImport:
    """Écrit les suggestions « à écrire » dans un lot. Ne committe pas ; pas
    de lot si rien n'est à écrire."""
    if not plan.a_ecrire:
        return BilanImport(lot=None)
    lot = nouveau_lot(db, FormeLot.TEXTE, source, utilisateur)
    bilan = BilanImport(lot=lot)
    _Ecrivain(db, plan, bilan, utilisateur).ecrire()
    lot.bilan = {
        "pièces": bilan.pieces,
        "participations": bilan.participations,
        "personnes": bilan.personnes,
        "variantes": bilan.variantes,
    }
    db.flush()
    return bilan
