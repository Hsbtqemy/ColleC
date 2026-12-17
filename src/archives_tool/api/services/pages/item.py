"""Page item (`composer_page_item`) : fichiers, collections d'appartenance,
métadonnées par section, navigation entre items.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.commentaires import PageCommentee
from archives_tool.api.services.items import (
    ItemIntrouvable,
)
from archives_tool.api.services.vocabulaires import (
    resoudre_vocabulaire,
)
from archives_tool.api.services.sources_image import (
    SourceImage,
    resoudre_source_image,
)
from archives_tool.models import (
    ChampPersonnalise,
    Collection,
    Fichier,
    Fonds,
    Item,
    ItemCollection,
    PageFichier,
    RoleFichier,
    SourceTexte,
    TypeCollection,
    fichiers_pour_liseuse,
)
from archives_tool.api.services.pages._commun import (
    _extension,
    _libelle_depuis_cle,
    _valeur_metadonnee_str,
)
from archives_tool.api.services.couche_nakala import est_champ_nakala
from archives_tool.api.services.pages.champs_editables import (
    CHAMPS_ITEM_EDITABLES_INLINE,
)


# ---------------------------------------------------------------------------
# Page item (lecture)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FichierResume:
    """Vue figée d'un fichier pour la page item — détache du modèle ORM.

    Inclut la `SourceImage` pré-résolue : la visionneuse n'a plus
    qu'à passer `source_image.primary` à OpenSeadragon, et le panneau
    fichiers utilise `vignette_url`.
    """

    id: int
    nom_fichier: str
    extension: str  # minuscules, sans le point
    type_page: str
    ordre: int
    taille_octets: int | None
    largeur_px: int | None
    hauteur_px: int | None
    format: str | None
    source_image: SourceImage
    #: URL externe de téléchargement si le Fichier n'a pas de chemin
    #: local (cas typique : Fichier Nakala-only). `None` si on doit
    #: passer par la route locale `/item/<cote>/fichiers/<id>` — c.-à-d.
    #: dès qu'on a un fichier disque (la route locale sert le binaire
    #: depuis la racine configurée).
    url_telechargement_externe: str | None = None
    #: Description du fichier sur Nakala (couche Nakala, S7). N'est plus la
    #: transcription : le texte des pages vit dans `page_fichier` (TRA-1).
    description_externe: str | None = None
    #: Rôle dans l'item (`RoleFichier`).
    role: str = "page"
    #: Un PDF qui tient lieu des pages de l'item (aucune image de page) : la
    #: visionneuse le montre page par page, rendu en image (TRA-1, lot 3 bis).
    pages_rendues: bool = False

    @property
    def dimensions(self) -> str | None:
        if self.largeur_px and self.hauteur_px:
            return f"{self.largeur_px}×{self.hauteur_px}"
        return None

    @property
    def vignette_url(self) -> str | None:
        return self.source_image.vignette_url


@dataclass(frozen=True)
class CollectionAppartenance:
    cote: str
    titre: str
    type_collection: str  # miroir / libre
    fonds_id: int | None  # None si transversale
    fonds_cote: str | None  # cote du fonds parent (None si transversale)

    @property
    def est_miroir(self) -> bool:
        return self.type_collection == TypeCollection.MIROIR.value

    @property
    def est_transversale(self) -> bool:
        return self.fonds_id is None


TypeChampMetadonnee = Literal[
    "texte", "date", "etat", "uri", "multiligne", "entier", "liste", "calcule"
]


@dataclass(frozen=True)
class ChampMetadonnee:
    """Une cellule du cartouche : libellé + valeur + description d'édition.

    `editable` : la ligne s'ouvre en édition en ligne (si la page fournit
    `url_champ`) ; False pour les champs dérivés ou structurants. Le
    `type_donnee` pilote le rendu (par ex. `uri` → lien cliquable via la
    macro `lien_doi`) et le type de saisie de l'éditeur.

    `options` (optionnel) : si renseigné, l'édition inline propose un
    `<select>` strict au lieu d'un `<input>` libre. Chaque entrée est
    une paire `(valeur, libelle)` — la valeur est stockée, le libellé
    est ce que voit l'utilisateur dans le dropdown.

    `valeur_affichee` : ce que rend le cartouche en lecture. Identique
    à `valeur` par défaut ; pour les vocabulaires (cf. `options`), le
    composer y stocke le libellé humain associé à la valeur (par ex.
    URI COAR → « Texte »).
    """

    cle: str  # identifiant technique (ex. "cote", "titre", "Auteur")
    libelle: str  # affiché à gauche du cartouche
    valeur: str | None
    type_donnee: TypeChampMetadonnee = "texte"
    editable: bool = True
    options: tuple[tuple[str, str], ...] | None = None
    valeur_affichee: str | None = None
    # V0.9.4 lot 2 : True pour les lignes de la section « Champs
    # personnalisés » issues du fallback Bug C (clés libres dans
    # `Item.metadonnees` sans `ChampPersonnalise` formel). La
    # cartouche affiche alors un mini-bouton « Formaliser » qui crée
    # un `ChampPersonnalise` sur la miroir du fonds avec le libellé
    # synthétisé. La promouvabilité exige que la `cle` soit un slug
    # valide (PATTERN_CLE) — autrement le bouton n'est pas rendu et
    # l'utilisateur devra nettoyer la clé en amont.
    est_libre_promouvable: bool = False


@dataclass(frozen=True)
class ItemAdjacent:
    cote: str
    titre: str | None
    fonds_cote: str


@dataclass(frozen=True)
class NavigationItem:
    """Précédent / suivant dans la miroir du fonds parent.

    Les filtres éventuels appliqués sur la page Collection d'origine
    ne sont pas préservés.
    """

    precedent: ItemAdjacent | None
    suivant: ItemAdjacent | None


@dataclass(frozen=True)
class TexteDePage:
    """Texte d'une page du fichier courant (TRA-1), pour la liseuse et le
    panneau de saisie."""

    numero: int
    texte: str | None
    source: str
    touche: bool
    verrouillee: bool
    version: int
    #: Le texte découpé aux passages commentés, et ses commentaires
    #: (lot 4 bis).
    commentee: PageCommentee | None = None
    #: Le texte se compose des zones de transcription de la page (lot 5) :
    #: la saisie d'un bloc est fermée.
    en_zones: bool = False


@dataclass(frozen=True)
class ItemDetail:
    item: Item  # ORM (le template lit ses champs métadonnées)
    fonds: Fonds
    fichiers: tuple[FichierResume, ...]
    fichier_courant: FichierResume | None
    position_courante: int  # 1-indexed ; 0 = fichier hors séquence (liseuse)
    nb_fichiers: int
    collections: tuple[CollectionAppartenance, ...]
    metadonnees_par_section: dict[str, list[ChampMetadonnee]]
    navigation: NavigationItem
    #: Liseuse : les fichiers qu'elle ne montre pas (documents, annexes),
    #: offerts au téléchargement.
    autres_fichiers: tuple[FichierResume, ...] = ()
    #: Texte des pages du fichier courant, par numéro de page.
    textes: tuple[TexteDePage, ...] = ()
    #: Page à ouvrir dans un PDF (résultat de recherche), sinon 1.
    page_courante: int = 1


def pdf_en_pages(f: Fichier, fichiers_item: list[Fichier]) -> bool:
    """Un PDF avec une source (disque ou Nakala), dans un item sans image de
    page : ses pages s'affichent rendues en image (TRA-1, lot 3 bis)."""
    if not f.nom_fichier.lower().endswith(".pdf"):
        return False
    if not (f.chemin_relatif or f.iiif_url_nakala):
        return False
    return not any(x.role == RoleFichier.PAGE.value for x in fichiers_item)


def _resume_fichier(f: Fichier, *, pages_rendues: bool = False) -> FichierResume:
    return FichierResume(
        id=f.id,
        nom_fichier=f.nom_fichier,
        extension=_extension(f.nom_fichier),
        type_page=f.type_page,
        ordre=f.ordre,
        taille_octets=f.taille_octets,
        largeur_px=f.largeur_px,
        hauteur_px=f.hauteur_px,
        format=f.format,
        source_image=resoudre_source_image(f),
        url_telechargement_externe=_url_telechargement_externe(f),
        description_externe=f.description_externe,
        role=f.role,
        pages_rendues=pages_rendues,
    )


def textes_du_fichier(db: Session, fichier_id: int) -> tuple[TexteDePage, ...]:
    """Pages du fichier qui ont une ligne `page_fichier`, par numéro, avec
    leurs commentaires."""
    from archives_tool.api.services.commentaires import pages_commentees
    from archives_tool.api.services.texte_pages import libelle_source

    pages = db.scalars(
        select(PageFichier)
        .where(PageFichier.fichier_id == fichier_id)
        .order_by(PageFichier.numero)
    ).all()
    commentees = pages_commentees(db, fichier_id, list(pages))
    return tuple(
        TexteDePage(
            numero=p.numero,
            texte=p.texte,
            source=libelle_source(p) if p.texte else "",
            touche=p.texte_touche,
            verrouillee=p.verrouillee,
            version=p.version,
            commentee=commentees.get(p.numero),
            en_zones=p.texte_source == SourceTexte.ZONES.value,
        )
        for p in pages
    )


def _url_telechargement_externe(fichier: Fichier) -> str | None:
    """URL de téléchargement externe pour un Fichier Nakala-only.

    Si le Fichier a un chemin local (`chemin_relatif`), on retourne
    `None` — le caller utilisera la route locale qui sert le binaire
    depuis la racine configurée.

    Sinon (Fichier Nakala-only), on cherche une URL de téléchargement
    direct :
    - `iiif_url_nakala` qui pointe sur Nakala : on reconstruit l'URL
      `/data/<doi>/<sha>` (qui sert le binaire — l'`info.json` ne
      sert qu'à OSD et ne contient pas la donnée).
    - `iiif_url_nakala` qui pointe ailleurs : on l'utilise telle quelle.
    - `metadonnees.data_url` (cas non-image où le data brut a été
      conservé tel quel) : fallback de dernière chance.
    - Sinon `None` — le viewer affichera la route locale qui retournera
      404 (cas dégradé, signalé à l'utilisateur).
    """
    from archives_tool.files.nakala import vers_data

    if fichier.chemin_relatif:
        return None
    iiif = fichier.iiif_url_nakala
    if iiif:
        data = vers_data(iiif)
        if data is not None:
            return data
        # URL externe non-Nakala — on garde tel quel (au moins
        # l'utilisateur a un lien fonctionnel).
        return iiif
    meta = fichier.metadonnees or {}
    raw = meta.get("data_url")
    if isinstance(raw, str) and raw.strip().startswith(("http://", "https://")):
        return raw.strip()
    return None


_LIBELLES_IDENTIFICATION: tuple[tuple[str, str, str], ...] = (
    # (clé, libellé, type_donnee)
    # État en tête : c'est le champ qu'on touche le plus souvent pendant
    # une vérification en série (« passer cet item de brouillon à
    # vérifié »). L'avoir au top du cartouche réduit le scroll.
    ("etat_catalogage", "État", "texte"),
    ("cote", "Cote", "texte"),
    ("titre", "Titre", "texte"),
    ("type_coar", "Type COAR", "texte"),
    ("date", "Date", "date"),
    ("annee", "Année (auto)", "texte"),
    ("langue", "Langue", "texte"),
    ("numero", "Numéro", "texte"),
)


def composer_metadonnees_par_section(
    item: Item,
    champs_personnalises: list[ChampPersonnalise],
) -> dict[str, list[ChampMetadonnee]]:
    """Organise les métadonnées de l'item en 4 sections affichables.

    - Identification : champs structurants (cote, titre, type, date, langue...)
    - Champs personnalisés : d'abord les clés couvertes par un
      `ChampPersonnalise` formel des collections d'appartenance
      (déduplication par `cle`, ordre stable), puis (Bug C V0.9.2-import)
      les clés libres restantes de `item.metadonnees` — l'import dump
      tout en JSON sans créer de `ChampPersonnalise`, sans ce fallback
      tout le travail descriptif resterait silencieusement invisible.
    - Identifiants externes : DOI Nakala (rendu en lien cliquable).
    - Description : texte libre multi-ligne.

    Une section vide est conservée (la macro Jinja affiche un placeholder
    « non renseigné » pour les valeurs absentes — la section reste un
    point d'entrée pour l'édition future).
    """
    identification: list[ChampMetadonnee] = []
    for cle, lib, td in _LIBELLES_IDENTIFICATION:
        valeur = getattr(item, cle, None)
        options, libelle = resoudre_vocabulaire(cle, valeur)
        identification.append(
            ChampMetadonnee(
                cle=cle,
                libelle=lib,
                valeur=valeur,
                type_donnee=td,
                editable=cle in CHAMPS_ITEM_EDITABLES_INLINE,
                options=options,
                valeur_affichee=libelle,
            )
        )

    metadonnees_brutes = item.metadonnees or {}
    # Pré-peupler `vus` avec les clés déjà exposées dans les autres
    # sections (Identification, Identifiants externes, Description) :
    # si une clé homonyme apparaît dans `item.metadonnees` (cas
    # pathologique d'un mapping qui pousserait p.ex. `titre` en JSON
    # libre), on évite un doublon visuel et trompeur sur la page item
    # (deux lignes « Titre » dont une vide). La valeur dédiée prime.
    vus: set[str] = {cle for cle, _, _ in _LIBELLES_IDENTIFICATION} | {
        "doi_nakala",
        "doi_collection_nakala",
        "description",
        "notes_internes",
    }
    perso: list[ChampMetadonnee] = []
    # V0.9.4 lot 3c : charger les options des vocabulaires DB associés
    # une seule fois par champ. `options_depuis_vocabulaire` exclut les
    # valeurs dépréciées — les items qui les portent garderont la valeur
    # brute dans `valeur` ; `valeur_affichee` retombera dessus si pas
    # trouvée dans les options actives.
    from archives_tool.api.services.vocabulaires_db import (
        options_depuis_vocabulaire,
    )

    for champ in sorted(champs_personnalises, key=lambda c: (c.ordre, c.cle)):
        if champ.cle in vus:
            continue
        vus.add(champ.cle)
        valeur = metadonnees_brutes.get(champ.cle)
        valeur_str = _valeur_metadonnee_str(valeur)
        options: tuple[tuple[str, str], ...] | None = None
        valeur_affichee: str | None = valeur_str
        if champ.vocabulaire is not None:
            options = options_depuis_vocabulaire(champ.vocabulaire)
            # Libellé humain : « Français » pour le code « fra ».
            # Si la valeur stockée n'est pas dans le vocabulaire
            # (legacy, déprécié), on retombe sur la valeur brute.
            for code, libelle in options:
                if code == valeur_str:
                    valeur_affichee = libelle
                    break
        # V0.9.4 inline-edit-champs-perso : editable sauf
        # liste_multiple (l'éditeur en ligne n'a pas de multi-select).
        # texte_long mappé sur `multiligne` → <textarea> dans l'éditeur.
        type_donnee_inline = "multiligne" if champ.type == "texte_long" else champ.type
        est_editable_inline = champ.type != "liste_multiple"
        perso.append(
            ChampMetadonnee(
                cle=champ.cle,
                libelle=champ.libelle,
                valeur=valeur_str,
                type_donnee=type_donnee_inline,
                editable=est_editable_inline,
                options=options,
                valeur_affichee=valeur_affichee,
            )
        )

    # Bug C V0.9.2-import : fallback pour les clés libres de
    # `item.metadonnees` sans `ChampPersonnalise` déclaré. Trié
    # alphabétiquement par clé (les ChampPersonnalise gardent leur
    # ordre déclaré en tête, les libres viennent après).
    for cle in sorted(metadonnees_brutes.keys()):
        if cle in vus:
            continue
        vus.add(cle)
        valeur_brute = metadonnees_brutes[cle]
        valeur_str = _valeur_metadonnee_str(valeur_brute)
        # Trou #4 V0.9.2-import : si la valeur est une URL HTTP, on
        # type le champ `uri` pour que la macro Jinja la rende en
        # lien cliquable via `lien_doi`. Détection conservative :
        # str unique commençant par http(s):// — pas de cliquage de
        # listes d'URLs ni de descriptions qui contiendraient un
        # lien au milieu.
        type_donnee: str | None = None
        if isinstance(valeur_brute, str) and valeur_brute.strip().startswith(
            ("http://", "https://")
        ):
            type_donnee = "uri"
        # V0.9.4 lot 2 : marquer promouvable les clés libres dont le
        # slug est valide (PATTERN_CLE de champs_personnalises). Un
        # slug non valide (Unnamed: 15, mots-clés) reste libre — la
        # promotion exige un nettoyage manuel en amont.
        from archives_tool.api.services.champs_personnalises import PATTERN_CLE

        est_promouvable = bool(PATTERN_CLE.match(cle))
        perso.append(
            ChampMetadonnee(
                cle=cle,
                libelle=_libelle_depuis_cle(cle),
                valeur=valeur_str,
                type_donnee=type_donnee,
                editable=False,
                est_libre_promouvable=est_promouvable,
            )
        )

    identifiants: list[ChampMetadonnee] = [
        ChampMetadonnee(
            cle="doi_nakala",
            libelle="DOI Nakala",
            valeur=item.doi_nakala,
            type_donnee="uri",
            editable="doi_nakala" in CHAMPS_ITEM_EDITABLES_INLINE,
        ),
        ChampMetadonnee(
            cle="doi_collection_nakala",
            libelle="DOI collection",
            valeur=item.doi_collection_nakala,
            type_donnee="uri",
            editable="doi_collection_nakala" in CHAMPS_ITEM_EDITABLES_INLINE,
        ),
    ]

    description: list[ChampMetadonnee] = [
        ChampMetadonnee(
            cle="description",
            libelle="Description",
            valeur=item.description,
            type_donnee="multiligne",
            editable="description" in CHAMPS_ITEM_EDITABLES_INLINE,
        ),
        ChampMetadonnee(
            cle="notes_internes",
            libelle="Notes internes",
            valeur=item.notes_internes,
            type_donnee="multiligne",
            editable="notes_internes" in CHAMPS_ITEM_EDITABLES_INLINE,
        ),
    ]

    sections = {
        "Identification": identification,
        "Champs personnalisés": perso,
        "Identifiants externes": identifiants,
        "Description": description,
    }
    if item.nakala_en_lecture_seule:
        # Couche Nakala d'une donnée sans droits : affichée, pas éditable.
        sections = {
            nom: [
                replace(c, editable=False) if est_champ_nakala(c.cle) else c
                for c in champs
            ]
            for nom, champs in sections.items()
        }
    return sections


def navigation_items(
    db: Session,
    item: Item,
    fonds: Fonds,
) -> NavigationItem:
    """Retourne les items précédent/suivant adjacents dans la miroir
    du fonds parent (tri par cote ASC). Bornes incluses : `None` si on
    est au début ou à la fin.
    """
    base_filtre = (
        Item.fonds_id == fonds.id,
        Item.id != item.id,
    )
    precedent_row = db.execute(
        select(Item.cote, Item.titre)
        .where(*base_filtre, Item.cote < item.cote)
        .order_by(Item.cote.desc())
        .limit(1)
    ).one_or_none()
    suivant_row = db.execute(
        select(Item.cote, Item.titre)
        .where(*base_filtre, Item.cote > item.cote)
        .order_by(Item.cote.asc())
        .limit(1)
    ).one_or_none()

    return NavigationItem(
        precedent=(
            ItemAdjacent(
                cote=precedent_row.cote,
                titre=precedent_row.titre,
                fonds_cote=fonds.cote,
            )
            if precedent_row
            else None
        ),
        suivant=(
            ItemAdjacent(
                cote=suivant_row.cote, titre=suivant_row.titre, fonds_cote=fonds.cote
            )
            if suivant_row
            else None
        ),
    )


def composer_page_item(
    db: Session,
    cote: str,
    fonds: Fonds,
    *,
    fichier_courant_pos: int = 1,
    pour_liseuse: bool = False,
    autre_fichier_id: int | None = None,
    page_courante: int = 1,
) -> ItemDetail:
    """Charge un item avec ses fichiers, collections d'appartenance,
    métadonnées par section et navigation prev/next.

    Le `Fonds` doit déjà être chargé par la route (cohérent avec
    `composer_page_collection`) — évite une requête redondante.
    Eager loading sur les fichiers. Les collections d'appartenance et
    leurs ChampPersonnalise sont chargés via JOIN distincts. La
    `SourceImage` de chaque fichier est pré-résolue côté service.
    """
    item = db.scalar(
        select(Item)
        .options(selectinload(Item.fichiers))
        .where(Item.cote == cote, Item.fonds_id == fonds.id)
    )
    if item is None:
        raise ItemIntrouvable(f"cote={cote!r} dans le fonds {fonds.id}")

    sequence = fichiers_pour_liseuse(item.fichiers) if pour_liseuse else item.fichiers

    def resume(f: Fichier) -> FichierResume:
        return _resume_fichier(f, pages_rendues=pdf_en_pages(f, item.fichiers))

    fichiers = tuple(resume(f) for f in sequence)
    ids_sequence = {f.id for f in fichiers}
    autres = tuple(resume(f) for f in item.fichiers if f.id not in ids_sequence)
    nb_fichiers = len(fichiers)
    pos = max(1, min(fichier_courant_pos, nb_fichiers)) if nb_fichiers else 1
    fichier_courant = fichiers[pos - 1] if nb_fichiers else None
    autre = next((f for f in autres if f.id == autre_fichier_id), None)
    if autre is not None:
        # Liseuse : un document ouvert hors de la séquence des pages (un PDF
        # dont le texte répond à une recherche).
        fichier_courant, pos = autre, 0
    textes = textes_du_fichier(db, fichier_courant.id) if fichier_courant else ()

    rows = db.execute(
        select(
            Collection.cote,
            Collection.titre,
            Collection.type_collection,
            Collection.fonds_id,
            Fonds.cote.label("fonds_cote"),
        )
        .join(ItemCollection, ItemCollection.collection_id == Collection.id)
        .outerjoin(Fonds, Fonds.id == Collection.fonds_id)
        .where(ItemCollection.item_id == item.id)
        # Miroir d'abord, puis libres par titre.
        .order_by(
            (Collection.type_collection != TypeCollection.MIROIR.value),
            Collection.titre,
        )
    ).all()
    collections = tuple(
        CollectionAppartenance(
            cote=cote_c,
            titre=titre,
            type_collection=type_c,
            fonds_id=fonds_id_c,
            fonds_cote=fonds_cote,
        )
        for cote_c, titre, type_c, fonds_id_c, fonds_cote in rows
    )

    # Champs personnalisés mutualisés sur l'ensemble des collections
    # d'appartenance (déduplication par `cle` côté composer). Le
    # service helper filtre actif=True, eager-load vocab+valeurs.
    # V0.9.5 : appel via le helper partagé avec /item/<cote>/modifier.
    from archives_tool.api.services.champs_personnalises import (
        lister_champs_actifs_pour_item,
    )

    champs = lister_champs_actifs_pour_item(db, item.id)

    return ItemDetail(
        item=item,
        fonds=fonds,
        fichiers=fichiers,
        fichier_courant=fichier_courant,
        position_courante=pos,
        nb_fichiers=nb_fichiers,
        collections=collections,
        metadonnees_par_section=composer_metadonnees_par_section(item, champs),
        navigation=navigation_items(db, item, fonds),
        autres_fichiers=autres if pour_liseuse else (),
        textes=textes,
        page_courante=max(1, page_courante),
    )
