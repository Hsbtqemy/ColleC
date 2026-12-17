"""Fichiers d'un item, mis à jour depuis Nakala (ORG-1, structure-projet § 6).

Volet fichiers de `nakala_mise_a_jour` : confronte les `Fichier` d'un item
aux `files[]` de sa donnée et dit ce qui a changé sur Nakala. Décisions du
2026-12-16 :

- **ajouté** sur Nakala : un `Fichier` est créé (référence Nakala, pas de
  binaire téléchargé) ;
- **remplacé** (même nom, nouveau sha1) : mis à jour **en place** ; folio,
  type de page, notes et annotations restent, les aperçus locaux sont
  effacés pour être refaits ;
- **modifié** (même sha1) : nom, description, embargo repris de Nakala ;
- **ordre** : celui de Nakala, pour les fichiers qui y sont, sauf sur un
  item dont ColleC a remis les pages en ordre (`Item.ordre_local_le`, ORD-1) :
  son ordre est gardé, un fichier ajouté va en fin ;
- **retiré** de Nakala : signalé, jamais supprimé (il reste servi par son
  sha1 sur une donnée publiée, sonde `scripts/explorer_fichier_retire_nakala.py`) ;
- **contenu différent** d'un fichier qui a un binaire local : signalé
  seulement. ColleC ne télécharge pas de binaire, et prendre le sha1 de
  Nakala ferait renvoyer l'ancien binaire au prochain push, sans garde-fou ;
  sans rien changer, le push voit le fichier de Nakala comme orphelin et
  refuse par défaut.

Ce qui est écrit suit la case de l'item (`nakala_mise_a_jour`). Les fichiers
purement locaux (sans `sha1_nakala`) ne sont jamais touchés.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from archives_tool.api.services.nakala import appliquer_fichier_distant
from archives_tool.models import Fichier, Item, normaliser_transcription
from archives_tool.models.enums import EtatFichier

#: Décalage des `ordre` pendant une renumérotation : la contrainte
#: (item_id, ordre) est unique, on passe par des valeurs libres.
_DECALAGE_ORDRE = 1_000_000

AJOUTE = "ajouté"
REMPLACE = "remplacé"
MODIFIE = "modifié"
RETIRE = "retiré"
CONTENU_LOCAL = "contenu différent"


@dataclass
class ChangementFichier:
    """Un fichier qui change (à écrire) ou à signaler (rien n'est écrit)."""

    genre: str  # AJOUTE, REMPLACE, MODIFIE, RETIRE, CONTENU_LOCAL
    nom: str
    champs: list[str] = field(
        default_factory=list
    )  # MODIFIE : nom, description, embargo
    ancien_nom: str | None = None  # MODIFIE avec changement de nom

    @property
    def a_ecrire(self) -> bool:
        return self.genre in (AJOUTE, REMPLACE, MODIFIE)


@dataclass
class ComparaisonFichiers:
    changements: list[ChangementFichier] = field(default_factory=list)
    ordre_change: bool = False
    #: L'ordre diffère de Nakala, mais il est tenu dans ColleC (ORD-1) : rien
    #: à écrire, seulement à dire.
    ordre_tenu_local: bool = False

    @property
    def a_ecrire(self) -> list[ChangementFichier]:
        return [c for c in self.changements if c.a_ecrire]

    @property
    def signales(self) -> list[ChangementFichier]:
        return [c for c in self.changements if not c.a_ecrire]

    @property
    def a_faire(self) -> bool:
        return bool(self.a_ecrire) or self.ordre_change


@dataclass
class _Appariement:
    """Résultat brut de l'appariement local ↔ Nakala."""

    #: Nakala, dans son ordre : (entrée distante, Fichier local ou None).
    sequence: list[tuple[dict, Fichier | None]] = field(default_factory=list)
    retires: list[Fichier] = field(default_factory=list)
    contenus_locaux: set[int] = field(default_factory=set)  # ids de Fichier


def _sha1(valeur: str | None) -> str:
    return (valeur or "").strip().lower()


def _a_un_binaire_local(f: Fichier) -> bool:
    return bool(f.racine and f.chemin_relatif)


def _fichiers_de(item: Item) -> list[Fichier]:
    """Les fichiers de l'item relus en base (la relation `item.fichiers`
    peut être restée chargée d'avant un ajout par `item_id`), par ordre."""
    db = object_session(item)
    if db is None or item.id is None:
        return sorted(item.fichiers, key=lambda x: x.ordre)
    db.flush()
    return list(
        db.scalars(
            select(Fichier).where(Fichier.item_id == item.id).order_by(Fichier.ordre)
        ).all()
    )


def _apparier(fichiers: list[Fichier], distants: list[dict]) -> _Appariement:
    """Apparie par sha1, puis, pour les restes, par nom (remplacement).
    Seuls les fichiers actifs liés à Nakala (`sha1_nakala`) participent."""
    lies = [f for f in fichiers if f.etat == EtatFichier.ACTIF.value and f.sha1_nakala]
    par_sha1: dict[str, deque[Fichier]] = defaultdict(deque)
    for f in lies:
        par_sha1[_sha1(f.sha1_nakala)].append(f)
    distants = [d for d in distants if isinstance(d, dict) and _sha1(d.get("sha1"))]
    sequence: list[tuple[dict, Fichier | None]] = []
    for d in distants:
        file = par_sha1.get(_sha1(d.get("sha1")))
        sequence.append((d, file.popleft() if file else None))
    pris = {id(f) for _, f in sequence if f is not None}
    restes = [f for f in lies if id(f) not in pris]
    par_nom: dict[str, deque[Fichier]] = defaultdict(deque)
    for f in restes:
        par_nom[f.nom_fichier].append(f)
    resultat = _Appariement()
    for d, f in sequence:
        if f is None:
            file = par_nom.get(str(d.get("name") or ""))
            f = file.popleft() if file else None
            if f is not None:
                pris.add(id(f))
                if _a_un_binaire_local(f):
                    resultat.contenus_locaux.add(f.id)
        resultat.sequence.append((d, f))
    resultat.retires = [f for f in lies if id(f) not in pris]
    return resultat


def _champs_modifies(f: Fichier, d: dict) -> list[str]:
    champs = []
    if f.nom_fichier != str(d.get("name") or f.nom_fichier):
        champs.append("nom")
    if normaliser_transcription(f.description_externe) != normaliser_transcription(
        d.get("description")
    ):
        champs.append("description")
    if ((f.metadonnees or {}).get("embargoed") or None) != (d.get("embargoed") or None):
        champs.append("embargo")
    return champs


def comparer_fichiers(item: Item, distants: list[dict]) -> ComparaisonFichiers:
    """Ce qui a changé sur Nakala dans les fichiers de l'item ; ne fait que
    lire."""
    app = _apparier(_fichiers_de(item), distants)
    resultat = ComparaisonFichiers()
    for d, f in app.sequence:
        nom = str(d.get("name") or d.get("sha1"))
        if f is None:
            resultat.changements.append(ChangementFichier(AJOUTE, nom))
        elif f.id in app.contenus_locaux:
            resultat.changements.append(ChangementFichier(CONTENU_LOCAL, f.nom_fichier))
        elif _sha1(f.sha1_nakala) != _sha1(d.get("sha1")):
            resultat.changements.append(ChangementFichier(REMPLACE, nom))
        elif champs := _champs_modifies(f, d):
            ancien = f.nom_fichier if "nom" in champs else None
            resultat.changements.append(ChangementFichier(MODIFIE, nom, champs, ancien))
    resultat.changements += [
        ChangementFichier(RETIRE, f.nom_fichier) for f in app.retires
    ]
    apparies = [f for _, f in app.sequence if f is not None]
    differe = [f.id for f in apparies] != [
        f.id for f in sorted(apparies, key=lambda x: x.ordre)
    ]
    if item.ordre_local_le is not None:
        resultat.ordre_tenu_local = differe
    else:
        resultat.ordre_change = differe
    return resultat


def _effacer_derives(f: Fichier) -> None:
    """Le contenu a changé : aperçus et dimensions sont à refaire."""
    f.apercu_chemin = None
    f.vignette_chemin = None
    f.derive_genere = False
    f.largeur_px = None
    f.hauteur_px = None


def appliquer_fichiers(
    db: Session,
    item: Item,
    distants: list[dict],
    *,
    base_url: str,
    doi: str,
    ajoute_par: str | None = None,
) -> None:
    """Écrit ce que `comparer_fichiers` montre : ajouts, remplacements en
    place, champs modifiés, ordre de Nakala (sauf ordre tenu dans ColleC :
    l'ordre local est gardé, les ajouts vont en fin). Retirés et contenus
    différents d'un binaire local restent tels quels. Ne committe pas."""
    existants = _fichiers_de(item)
    app = _apparier(existants, distants)
    ordonnes: list[Fichier] = []
    for rang, (d, f) in enumerate(app.sequence):
        if f is None:
            # Ordre provisoire libre (contrainte unique), renuméroté ensuite.
            ordre = 2 * _DECALAGE_ORDRE + rang
            f = Fichier(item_id=item.id, ordre=ordre, ajoute_par=ajoute_par)
            appliquer_fichier_distant(f, d, base_url=base_url, doi=doi)
            db.add(f)
        elif f.id in app.contenus_locaux:
            pass  # signalé seulement
        elif _sha1(f.sha1_nakala) != _sha1(d.get("sha1")):
            appliquer_fichier_distant(f, d, base_url=base_url, doi=doi)
            _effacer_derives(f)
        else:
            f.nom_fichier = str(d.get("name") or f.nom_fichier)
            f.description_externe = normaliser_transcription(d.get("description"))
            meta = dict(f.metadonnees or {})
            if d.get("embargoed"):
                meta["embargoed"] = d["embargoed"]
            else:
                meta.pop("embargoed", None)
            f.metadonnees = meta or None
        ordonnes.append(f)
    if item.ordre_local_le is not None:
        vus = {id(f) for f in existants}
        ordonnes = existants + [f for f in ordonnes if id(f) not in vus]
    _renumeroter(db, existants, ordonnes)
    db.expire(item, ["fichiers"])


def _renumeroter(
    db: Session, existants: list[Fichier], ordonnes: list[Fichier]
) -> None:
    """Ordre final : les fichiers de Nakala dans son ordre, puis les autres
    (retirés, purement locaux, inactifs) dans leur ordre d'avant."""
    vus = {id(f) for f in ordonnes}
    final = ordonnes + [f for f in existants if id(f) not in vus]
    if [f.ordre for f in final] == list(range(1, len(final) + 1)):
        return
    for f in existants:
        f.ordre += _DECALAGE_ORDRE
    db.flush()
    for rang, f in enumerate(final, start=1):
        f.ordre = rang
