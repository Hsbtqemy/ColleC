"""Commentaires sur un passage du texte d'une page (TRA-1, lot 4 bis).

Un commentaire est une `AnnotationRegion` de la page (`fichier_id`, `page`)
qui vise un **passage** de son texte (`selecteur_type="texte"`) : le
sélecteur est un JSON `{exact, prefix, suffix, start, end}`, la forme plate
des sélecteurs W3C `TextQuoteSelector` et `TextPositionSelector` (note de
cadrage § 7). Un commentaire **détaché** (`selecteur_type="page"`) vise la
page entière ; il garde son ancien sélecteur, pour qu'on voie ce qu'il
citait.

**Réancrage** (§ 1). Quand le texte d'une page change, chaque passage se
cherche dans le nouveau texte, citation exacte, espaces et sauts de ligne
tolérés ; s'il y a plusieurs occurrences, celle dont le contexte (avant,
après) concorde le mieux, puis la plus proche de l'ancienne position.
Trouvé, le passage suit. Introuvable, **rien n'est réécrit** : le passage
reste ancré sur l'ancien texte, ce qui le rend « à revoir » (la citation
n'est plus à sa place). « À revoir » n'est donc pas une marque stockée mais
un constat : le retour du texte (Ctrl+Z, une saisie qui le rétablit) rend le
commentaire normal sans rien réécrire. C'est la règle de BéDéditeur
(`releves.reancrer_releves`), reprise des faits ; elle remplace la colonne
`a_revoir` qu'envisageait le § 7.

Contenu (§ 1) : une **note libre** (corps W3C `commenting`), la marque **« à
vérifier »** (motivation W3C `questioning` : un doute de lecture) et un
**lien** (corps W3C `linking`). La marque n'est pas une étiquette : la fiche
de l'item agrège les étiquettes (`tagging`) des annotations.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services._erreurs import EntiteIntrouvable, FormulaireInvalide
from archives_tool.api.services.conflits import (
    ConflitVersion,
    convertir_stale_data,
    verifier_et_incrementer_version,
)
from archives_tool.models import AnnotationRegion, Fichier, PageFichier

#: `selecteur_type` d'un commentaire ancré sur un passage, puis d'un
#: commentaire détaché (sur la page, sans passage).
TYPE_PASSAGE = "texte"
TYPE_PAGE = "page"
TYPES_COMMENTAIRE: frozenset[str] = frozenset({TYPE_PASSAGE, TYPE_PAGE})

#: Contexte gardé de part et d'autre de la citation (caractères).
LONGUEUR_CONTEXTE = 32
NOTE_MAX = 5000
LIEN_MAX = 500
#: Un lien : une adresse web, ou un chemin de ColleC (un autre item).
_LIEN = re.compile(r"^(https?://\S+|/\S*)$")
_ESPACES = re.compile(r"\s+")


class CommentaireIntrouvable(EntiteIntrouvable):
    """Pas de commentaire sous cet identifiant."""


class CommentaireInvalide(FormulaireInvalide):
    """Passage ou contenu refusé."""


# --- Le passage --------------------------------------------------------------


@dataclass(frozen=True)
class Passage:
    """Un passage du texte d'une page : la citation, son contexte, sa place."""

    exact: str
    prefix: str
    suffix: str
    start: int
    end: int

    @classmethod
    def du_texte(cls, texte: str, start: int, end: int) -> Passage:
        return cls(
            exact=texte[start:end],
            prefix=texte[max(0, start - LONGUEUR_CONTEXTE) : start],
            suffix=texte[end : end + LONGUEUR_CONTEXTE],
            start=start,
            end=end,
        )

    @classmethod
    def lire(cls, selecteur: str) -> Passage | None:
        try:
            d = json.loads(selecteur)
            return cls(
                exact=str(d["exact"]),
                prefix=str(d.get("prefix", "")),
                suffix=str(d.get("suffix", "")),
                start=int(d["start"]),
                end=int(d["end"]),
            )
        except (ValueError, KeyError, TypeError):
            return None

    def en_json(self) -> str:
        return json.dumps(
            {
                "exact": self.exact,
                "prefix": self.prefix,
                "suffix": self.suffix,
                "start": self.start,
                "end": self.end,
            },
            ensure_ascii=False,
        )

    def en_place(self, texte: str | None) -> bool:
        """La citation est-elle à sa place dans ce texte ?"""
        return texte is not None and texte[self.start : self.end] == self.exact


def _compact(s: str) -> str:
    return _ESPACES.sub("", s)


def _fin_commune(a: str, b: str) -> int:
    n = 0
    while n < min(len(a), len(b)) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _debut_commun(a: str, b: str) -> int:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n


def localiser(passage: Passage, texte: str | None) -> tuple[int, int] | None:
    """Où est ce passage dans `texte` : la citation exacte, espaces et sauts
    de ligne tolérés ; parmi plusieurs occurrences, le meilleur contexte,
    puis la plus proche de l'ancienne position. `None` si introuvable."""
    mots = passage.exact.split()
    if texte is None or not mots:
        return None
    motif = re.compile(r"\s+".join(re.escape(m) for m in mots))
    occurrences = [(m.start(), m.end()) for m in motif.finditer(texte)]
    if len(occurrences) <= 1:
        return occurrences[0] if occurrences else None
    avant, apres = _compact(passage.prefix), _compact(passage.suffix)

    def contexte(o: tuple[int, int]) -> int:
        debut, fin = o
        marge = LONGUEUR_CONTEXTE * 2
        return _fin_commune(
            _compact(texte[max(0, debut - marge) : debut]), avant
        ) + _debut_commun(_compact(texte[fin : fin + marge]), apres)

    meilleur = max(contexte(o) for o in occurrences)
    return min(
        (o for o in occurrences if contexte(o) == meilleur),
        key=lambda o: abs(o[0] - passage.start),
    )


def reancrer_passages(
    db: Session, fichier_id: int, numero: int, texte: str | None
) -> tuple[int, int]:
    """Après un changement du texte d'une page : chaque passage retrouvé
    suit ; un passage introuvable reste tel quel, « à revoir ». Appelé par
    les deux chemins qui écrivent un texte (`texte_pages`). Rend (retrouvés,
    à revoir). Ne committe pas."""
    retrouves = a_revoir = 0
    for annotation in _passages_de_page(db, fichier_id, numero):
        passage = Passage.lire(annotation.selecteur)
        if passage is None:
            continue
        place = localiser(passage, texte)
        if place is None:
            a_revoir += 1
            continue
        retrouves += 1
        neuf = Passage.du_texte(texte or "", *place)
        if neuf != passage:
            annotation.selecteur = neuf.en_json()
    return retrouves, a_revoir


def _passages_de_page(
    db: Session, fichier_id: int, numero: int
) -> list[AnnotationRegion]:
    return list(
        db.scalars(
            select(AnnotationRegion).where(
                AnnotationRegion.fichier_id == fichier_id,
                AnnotationRegion.page == numero,
                AnnotationRegion.selecteur_type == TYPE_PASSAGE,
            )
        )
    )


# --- Le contenu ---------------------------------------------------------------


class FormulaireCommentaire(BaseModel):
    """Le contenu d'un commentaire. `version` : celle du commentaire lu, à la
    modification (verrou optimiste)."""

    note: str = ""
    a_verifier: bool = False
    lien: str = ""
    version: int | None = Field(default=None)


def _valider_contenu(f: FormulaireCommentaire) -> dict[str, str]:
    erreurs: dict[str, str] = {}
    note, lien = f.note.strip(), f.lien.strip()
    if len(note) > NOTE_MAX:
        erreurs["note"] = f"La note dépasse {NOTE_MAX} caractères."
    if lien and (len(lien) > LIEN_MAX or not _LIEN.match(lien)):
        erreurs["lien"] = (
            "Le lien doit être une adresse web (https://…) ou un chemin de "
            "ColleC (/item/…)."
        )
    if not (note or lien or f.a_verifier):
        erreurs["note"] = "Écrivez une note, un lien ou marquez « à vérifier »."
    return erreurs


def corps_commentaire(f: FormulaireCommentaire) -> tuple[list[dict[str, Any]], str]:
    """Les corps W3C et la motivation d'un commentaire."""
    corps: list[dict[str, Any]] = []
    if f.note.strip():
        corps.append(
            {
                "type": "TextualBody",
                "purpose": "commenting",
                "value": f.note.strip(),
                "format": "text/plain",
            }
        )
    if f.lien.strip():
        corps.append(
            {"type": "SpecificResource", "purpose": "linking", "source": f.lien.strip()}
        )
    return corps, ("questioning" if f.a_verifier else "commenting")


def lire_contenu(annotation: AnnotationRegion) -> FormulaireCommentaire:
    note = next(
        (
            b.get("value", "")
            for b in annotation.corps
            if b.get("purpose") == "commenting"
        ),
        "",
    )
    lien = next(
        (
            b.get("source", "")
            for b in annotation.corps
            if b.get("purpose") == "linking"
        ),
        "",
    )
    return FormulaireCommentaire(
        note=str(note),
        a_verifier=annotation.motivation == "questioning",
        lien=str(lien),
        version=annotation.version,
    )


# --- Écritures ----------------------------------------------------------------


def _page_avec_texte(
    db: Session, fichier: Fichier, numero: int, version_texte: int | None
) -> PageFichier:
    page = db.scalar(
        select(PageFichier).where(
            PageFichier.fichier_id == fichier.id, PageFichier.numero == numero
        )
    )
    if page is None or not page.texte:
        raise CommentaireInvalide({"passage": "Cette page n'a pas de texte."})
    if version_texte is not None and page.version != version_texte:
        raise ConflitVersion(
            version_attendue=version_texte, version_actuelle=page.version
        )
    return page


def _passage_choisi(texte: str, debut: int, fin: int) -> Passage:
    """Le passage sélectionné, sans les espaces de ses bords."""
    debut, fin = max(0, debut), min(len(texte), fin)
    while debut < fin and texte[debut].isspace():
        debut += 1
    while fin > debut and texte[fin - 1].isspace():
        fin -= 1
    if debut >= fin:
        raise CommentaireInvalide({"passage": "Sélectionnez un passage du texte."})
    return Passage.du_texte(texte, debut, fin)


def creer_commentaire(
    db: Session,
    fichier: Fichier,
    numero: int,
    debut: int,
    fin: int,
    formulaire: FormulaireCommentaire,
    *,
    version_texte: int | None,
    utilisateur: str | None,
) -> AnnotationRegion:
    """Commente le passage [debut, fin) du texte de la page. Lève
    `CommentaireInvalide`, ou `ConflitVersion` si le texte a changé depuis
    que la page a été lue. Committe."""
    erreurs = _valider_contenu(formulaire)
    if erreurs:
        raise CommentaireInvalide(erreurs)
    page = _page_avec_texte(db, fichier, numero, version_texte)
    passage = _passage_choisi(page.texte or "", debut, fin)
    corps, motivation = corps_commentaire(formulaire)
    annotation = AnnotationRegion(
        fichier_id=fichier.id,
        page=numero,
        selecteur=passage.en_json(),
        selecteur_type=TYPE_PASSAGE,
        corps=corps,
        motivation=motivation,
        cree_par=utilisateur,
    )
    db.add(annotation)
    db.commit()
    db.refresh(annotation)
    return annotation


def lire_commentaire(db: Session, commentaire_id: int) -> AnnotationRegion:
    annotation = db.get(AnnotationRegion, commentaire_id)
    if annotation is None or annotation.selecteur_type not in TYPES_COMMENTAIRE:
        raise CommentaireIntrouvable(f"commentaire id={commentaire_id}")
    return annotation


def _marquer_modifie(annotation: AnnotationRegion, utilisateur: str | None) -> None:
    annotation.modifie_par = utilisateur
    annotation.modifie_le = datetime.now()


def modifier_commentaire(
    db: Session,
    commentaire_id: int,
    formulaire: FormulaireCommentaire,
    *,
    utilisateur: str | None,
) -> AnnotationRegion:
    """Change le contenu (note, marque, lien). Lève `CommentaireInvalide`,
    `ConflitVersion`. Committe."""
    erreurs = _valider_contenu(formulaire)
    if erreurs:
        raise CommentaireInvalide(erreurs)
    annotation = lire_commentaire(db, commentaire_id)
    annotation.corps, annotation.motivation = corps_commentaire(formulaire)
    _marquer_modifie(annotation, utilisateur)
    verifier_et_incrementer_version(annotation, formulaire)
    with convertir_stale_data(formulaire.version):
        db.commit()
    db.refresh(annotation)
    return annotation


def reancrer_commentaire(
    db: Session,
    commentaire_id: int,
    debut: int,
    fin: int,
    *,
    version_texte: int | None,
    utilisateur: str | None,
) -> AnnotationRegion:
    """Réancre à la main un commentaire « à revoir » (ou détaché) sur le
    passage [debut, fin) du texte actuel. Committe."""
    annotation = lire_commentaire(db, commentaire_id)
    page = _page_avec_texte(db, annotation.fichier, annotation.page, version_texte)
    annotation.selecteur = _passage_choisi(page.texte or "", debut, fin).en_json()
    annotation.selecteur_type = TYPE_PASSAGE
    _marquer_modifie(annotation, utilisateur)
    annotation.version = (annotation.version or 1) + 1
    db.commit()
    db.refresh(annotation)
    return annotation


def detacher_commentaire(
    db: Session, commentaire_id: int, *, utilisateur: str | None
) -> AnnotationRegion:
    """Le commentaire reste sur la page, sans passage ; son ancienne citation
    est gardée. Committe."""
    annotation = lire_commentaire(db, commentaire_id)
    annotation.selecteur_type = TYPE_PAGE
    _marquer_modifie(annotation, utilisateur)
    annotation.version = (annotation.version or 1) + 1
    db.commit()
    db.refresh(annotation)
    return annotation


def supprimer_commentaire(db: Session, commentaire_id: int) -> None:
    db.delete(lire_commentaire(db, commentaire_id))
    db.commit()


# --- Lecture : la page commentée ---------------------------------------------------


@dataclass(frozen=True)
class CommentaireVue:
    id: int
    version: int
    citation: str
    note: str
    a_verifier: bool
    lien: str
    #: `ancre` (le passage est à sa place), `a_revoir`, `detache`.
    etat: str
    cree_par: str | None
    cree_le: datetime | None


@dataclass(frozen=True)
class Segment:
    """Un morceau du texte : les commentaires qui le couvrent (aucun : texte
    nu)."""

    texte: str
    commentaires: tuple[int, ...] = ()
    a_verifier: bool = False


@dataclass(frozen=True)
class PageCommentee:
    fichier_id: int
    numero: int
    texte: str | None
    version_texte: int
    segments: tuple[Segment, ...]
    commentaires: tuple[CommentaireVue, ...]

    @property
    def nb_a_revoir(self) -> int:
        return sum(1 for c in self.commentaires if c.etat == "a_revoir")


def _vue(
    annotation: AnnotationRegion, texte: str | None
) -> tuple[CommentaireVue, Passage | None]:
    passage = Passage.lire(annotation.selecteur)
    if annotation.selecteur_type == TYPE_PAGE:
        etat = "detache"
    elif passage is not None and passage.en_place(texte):
        etat = "ancre"
    else:
        etat = "a_revoir"
    contenu = lire_contenu(annotation)
    vue = CommentaireVue(
        id=annotation.id,
        version=annotation.version,
        citation=passage.exact if passage else "",
        note=contenu.note,
        a_verifier=contenu.a_verifier,
        lien=contenu.lien,
        etat=etat,
        cree_par=annotation.cree_par,
        cree_le=annotation.cree_le,
    )
    return vue, passage if etat == "ancre" else None


def segmenter(
    texte: str, ancres: list[tuple[CommentaireVue, Passage]]
) -> tuple[Segment, ...]:
    """Le texte découpé aux bornes des passages ; un passage peut en
    chevaucher un autre."""
    bornes = {0, len(texte)}
    for _, p in ancres:
        bornes.update((p.start, p.end))
    points = sorted(b for b in bornes if 0 <= b <= len(texte))
    segments: list[Segment] = []
    for debut, fin in zip(points, points[1:]):
        couvrants = [c for c, p in ancres if p.start <= debut and fin <= p.end]
        segments.append(
            Segment(
                texte=texte[debut:fin],
                commentaires=tuple(c.id for c in couvrants),
                a_verifier=any(c.a_verifier for c in couvrants),
            )
        )
    return tuple(segments)


def pages_commentees(
    db: Session, fichier_id: int, pages: list[PageFichier]
) -> dict[int, PageCommentee]:
    """La page commentée de chaque page de texte d'un fichier, par numéro."""
    annotations = db.scalars(
        select(AnnotationRegion)
        .where(
            AnnotationRegion.fichier_id == fichier_id,
            AnnotationRegion.selecteur_type.in_(TYPES_COMMENTAIRE),
        )
        .order_by(AnnotationRegion.cree_le, AnnotationRegion.id)
    ).all()
    out: dict[int, PageCommentee] = {}
    for page in pages:
        vues: list[CommentaireVue] = []
        ancres: list[tuple[CommentaireVue, Passage]] = []
        for a in annotations:
            if a.page != page.numero:
                continue
            vue, passage = _vue(a, page.texte)
            vues.append(vue)
            if passage is not None:
                ancres.append((vue, passage))
        ancres.sort(key=lambda cp: cp[1].start)
        vues.sort(key=lambda v: _ordre(v, ancres))
        out[page.numero] = PageCommentee(
            fichier_id=fichier_id,
            numero=page.numero,
            texte=page.texte,
            version_texte=page.version,
            segments=segmenter(page.texte, ancres) if page.texte else (),
            commentaires=tuple(vues),
        )
    return out


def _ordre(
    vue: CommentaireVue, ancres: list[tuple[CommentaireVue, Passage]]
) -> tuple[int, int]:
    """Dans la liste : d'abord les « à revoir », puis les passages dans
    l'ordre du texte, puis les détachés."""
    if vue.etat == "a_revoir":
        return (0, vue.id)
    for c, p in ancres:
        if c.id == vue.id:
            return (1, p.start)
    return (2, vue.id)


def page_commentee(db: Session, fichier_id: int, numero: int) -> PageCommentee | None:
    page = db.scalar(
        select(PageFichier).where(
            PageFichier.fichier_id == fichier_id, PageFichier.numero == numero
        )
    )
    if page is None:
        return None
    return pages_commentees(db, fichier_id, [page]).get(numero)
