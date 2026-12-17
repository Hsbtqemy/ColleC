"""Routes web — items : fiche, visionneuse, liseuse, transcription, service
des fichiers, modification, suppression.

`/item/{cote}` : `?fonds=COTE` est obligatoire (les cotes d'items ne sont
uniques que par fonds).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_db,
    get_nom_base,
    get_racines,
    get_utilisateur_courant,
)
from archives_tool.api.routes._helpers import (
    charger_fonds_ou_404 as _charger_fonds_ou_404,
    contexte_base as _contexte_base,
    disposition_ecran,
    image_montree,
    panneaux_montres,
    resoudre_item_ou_404 as _resoudre_item_ou_404,
)
from archives_tool.api.services.pages.fiche_item import composer_fiche_item
from archives_tool.api.services.pages.item import composer_page_item
from archives_tool.api.services.index_parcours import (
    index_de_image,
    navigation_personne,
)
from archives_tool.api.services.index_pieces import FiltreIndex
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.couche_nakala import champs_figes
from archives_tool.api.services.etiquettes import (
    etiquettes_courantes_et_disponibles,
)
from archives_tool.api.services.items import (
    FormulaireItem,
    ItemIntrouvable,
    ItemInvalide,
    OperationItemInterdite,
    formulaire_depuis_item,
    lire_item_par_cote,
    modifier_item,
    supprimer_item,
)
from archives_tool.api.services.champs_personnalises import (
    lister_champs_actifs_pour_item,
)
from archives_tool.api.services.vocabulaires import (
    LANGUES_OPTIONS,
    TYPES_COAR_OPTIONS,
)
from archives_tool.api.services.vocabulaires_db import (
    options_depuis_vocabulaire,
)
from archives_tool.api.services.ordre_pages import proposer as proposer_ordre
from archives_tool.api.templating import templates
from archives_tool.models import (
    EtatCatalogage,
    Fichier,
    Personne,
    fichiers_pour_liseuse,
    normaliser_transcription,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Item : lecture, modification, service de fichier
# ---------------------------------------------------------------------------


@router.get("/item/{cote}", response_class=HTMLResponse)
def page_item_fiche(
    cote: str,
    request: Request,
    fonds: str = Query(
        ...,
        description=(
            "Cote du fonds (obligatoire : les cotes d'items ne sont "
            "uniques que par fonds)."
        ),
    ),
    q: str = Query(
        "",
        description=(
            "Termes à surligner dans la page — propagé depuis la page "
            "de résultats de recherche pour aider à localiser les matches."
        ),
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Fiche item (V0.9.5) : notice complète sans visionneuse —
    landing par défaut pour comprendre un item. Layout 3 colonnes :
    métadonnées item, agrégats fichier + liste compacte, grille de
    vignettes scrollable.

    Pour l'ancien layout (cartouche + visionneuse), passer par
    ``/item/<cote>/visionneuse?fonds=X``.
    """
    fonds_obj = _charger_fonds_ou_404(db, fonds)
    try:
        fiche = composer_fiche_item(db, cote, fonds_obj)
    except ItemIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Item {cote!r} introuvable."
        ) from e
    # Étiquettes de chantier (Lot 4b) : rendu serveur pour être glanceable
    # (modifié ensuite en HTMX). Hors `composer_fiche_item` pour ne pas
    # alourdir son budget SQL documenté.
    etiquettes_courantes, etiquettes_disponibles = etiquettes_courantes_et_disponibles(
        db, fiche.item.id
    )
    return templates.TemplateResponse(
        request,
        "pages/item_fiche.html",
        _contexte_base(
            nom_base,
            utilisateur,
            fiche=fiche,
            fonds_cote=fonds_obj.cote,
            visionneuse_url=f"/item/{cote}/visionneuse?fonds={fonds_obj.cote}",
            consultation_url=f"/lire/{fonds_obj.cote}/{cote}",
            q_surligne=q,
            etiquettes=etiquettes_courantes,
            etiquettes_disponibles=etiquettes_disponibles,
            ordre_pages=proposer_ordre(fiche.item),
        ),
    )


@router.get("/item/{cote}/visionneuse", response_class=HTMLResponse)
def page_item_visionneuse(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    fichier_courant: int = Query(1, ge=1),
    page: int = Query(1, ge=1, description="Page d'un PDF (texte à saisir)"),
    q: str = Query(""),
    vue: str = Query("", description="`pdf` : le PDF entier (PDF.js)"),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Ancien layout V0.9.2-gamma : 3 zones cartouche / visionneuse /
    panneau fichiers. Reste utile pour le catalogage page-par-page —
    ``/item/<cote>`` envoie sur la fiche depuis V0.9.5. Montre tous les
    fichiers de l'item, quel que soit leur rôle (TRA-1)."""
    fonds_obj = _charger_fonds_ou_404(db, fonds)
    try:
        detail = composer_page_item(
            db, cote, fonds_obj, fichier_courant_pos=fichier_courant, page_courante=page
        )
    except ItemIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Item {cote!r} introuvable."
        ) from e
    return templates.TemplateResponse(
        request,
        "pages/item_lecture.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            fonds_cote=fonds_obj.cote,
            consultation_url=f"/lire/{fonds_obj.cote}/{cote}",
            fiche_url=f"/item/{cote}?fonds={fonds_obj.cote}",
            q_surligne=q,
            disposition=disposition_ecran(request, "catalogage"),
            image_montree=image_montree(request, "catalogage"),
            panneaux_montres=panneaux_montres(request, "catalogage"),
            nav_pdf=_nav_pdf(
                f"/item/{detail.item.cote}/visionneuse",
                {"fonds": fonds_obj.cote, "fichier_courant": detail.position_courante},
                vue,
            ),
        ),
    )


def _nav_pdf(
    action: str, params: dict[str, object], vue: str = ""
) -> dict[str, object]:
    """Navigation entre les pages d'un PDF rendu en image (TRA-1, lot 3
    bis) : la page appelante, ses paramètres hors `page`, et le choix du
    document entier (`vue=pdf`, PDF.js)."""
    return {
        "action": action,
        "params": {k: v for k, v in params.items() if v not in (None, "")},
        "document_entier": vue == "pdf",
    }


@router.get("/lire/{fonds_cote}/{cote}", response_class=HTMLResponse)
def page_lire_item(
    fonds_cote: str,
    cote: str,
    request: Request,
    fichier: int = Query(1, ge=1, description="Position 1-indexée du fichier courant"),
    autre: int | None = Query(
        None, description="Id d'un document hors de la séquence des pages"
    ),
    page: int = Query(1, ge=1, description="Page à ouvrir dans un PDF"),
    personne: int | None = Query(
        None, description="Ouverte depuis une personne : ses pièces voisines"
    ),
    role: str | None = Query(None),
    type: str | None = Query(None),
    vue: str = Query("", description="`pdf` : le PDF entier (PDF.js)"),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Liseuse consultation d'un item (Lot 1 V0.9.x).

    Layout 3 colonnes : métadonnées (gauche) | visionneuse (centre) |
    vignettes (droite). Navigation HTMX swap pour changer de fichier
    sans reload. Navigation reload classique pour changer d'item.

    TRA-1 : la séquence ne montre que les pages (`fichiers_pour_liseuse`) ;
    `autre` ouvre un document hors séquence, `page` la page d'un PDF (lien
    d'un résultat de recherche dans le texte). Lot 2 bis : les pièces de
    l'index sur l'image affichée ; `personne` (et `role`, `type`) : ses
    pièces précédente et suivante.
    """
    fonds_obj = _charger_fonds_ou_404(db, fonds_cote)
    try:
        detail = composer_page_item(
            db,
            cote,
            fonds_obj,
            fichier_courant_pos=fichier,
            pour_liseuse=True,
            autre_fichier_id=autre,
            page_courante=page,
        )
    except ItemIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Item {cote!r} introuvable."
        ) from e

    # IDs Fichier pour les boutons Page précédente/suivante du bandeau.
    # Reposent sur la même séquence que le panneau vignettes (ordre
    # `fichier.ordre` ASC). `position_courante` est 1-indexé.
    fichiers = detail.fichiers
    pos = detail.position_courante
    fichier_precedent_id = fichiers[pos - 2].id if pos > 1 else None
    fichier_suivant_id = fichiers[pos].id if pos < len(fichiers) else None
    courant = detail.fichier_courant.id if detail.fichier_courant else None
    nav = None
    personne_obj = db.get(Personne, personne) if personne else None
    if personne_obj is not None:
        nav = navigation_personne(
            db,
            personne_obj,
            detail.item,
            courant,
            FiltreIndex(role=role or None, type_piece=type or None),
        )

    return templates.TemplateResponse(
        request,
        "pages/lire_item.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            fonds_cote=fonds_obj.cote,
            fichier_precedent_id=fichier_precedent_id,
            fichier_suivant_id=fichier_suivant_id,
            mode_consultation_actif=True,
            index_image=index_de_image(db, detail.item, courant, detail.page_courante),
            nav_personne=nav,
            disposition=disposition_ecran(request, "liseuse"),
            image_montree=image_montree(request, "liseuse"),
            panneaux_montres=panneaux_montres(request, "liseuse"),
            nav_pdf=_nav_pdf(
                f"/lire/{fonds_obj.cote}/{detail.item.cote}",
                {
                    "fichier": pos or None,
                    "autre": courant if pos == 0 else None,
                    "personne": personne,
                    "role": role,
                    "type": type,
                },
                vue,
            ),
        ),
    )


@router.get(
    "/lire/{fonds_cote}/{cote}/visionneuse/{fichier_id}",
    response_class=HTMLResponse,
)
def page_lire_item_visionneuse_partial(
    fonds_cote: str,
    cote: str,
    fichier_id: int,
    request: Request,
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Partial HTMX : retourne plusieurs fragments à swap simultané :
    - cible principale : `#zone-visionneuse` (nouvelle visionneuse)
    - out-of-band `#bandeau-liseuse` (boutons Page ← →, compteur)
    - out-of-band `#zone-vignettes-liseuse` (highlight de la vignette
      active)

    Sans ces 3 swaps, les boutons Page restent figés sur leurs cibles
    initiales et le clic suivant ne fait rien (cas signalé à l'usage).

    Sécurité : vérifie l'appartenance fichier → item → fonds avant
    rendu (anti-confused-deputy).
    """
    fonds_obj = _charger_fonds_ou_404(db, fonds_cote)
    try:
        item = lire_item_par_cote(db, cote, fonds_id=fonds_obj.id)
    except ItemIntrouvable as e:
        raise HTTPException(status_code=404, detail="Item introuvable.") from e
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable dans cet item.",
        )

    # Position 1-indexée du fichier dans la séquence de la liseuse (les
    # pages, TRA-1) ; hors séquence (un document), position 0. Recompose
    # le detail item pour avoir bandeau + vignettes à jour.
    sequence = fichiers_pour_liseuse(item.fichiers)
    position = next(
        (i + 1 for i, f in enumerate(sequence) if f.id == fichier_id),
        0,
    )
    detail = composer_page_item(
        db,
        cote,
        fonds_obj,
        fichier_courant_pos=max(1, position),
        pour_liseuse=True,
        autre_fichier_id=fichier_id if position == 0 else None,
    )
    position = detail.position_courante
    fichier_precedent_id = detail.fichiers[position - 2].id if position > 1 else None
    fichier_suivant_id = (
        detail.fichiers[position].id if position < len(detail.fichiers) else None
    )
    return templates.TemplateResponse(
        request,
        "partials/_visionneuse_partial.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            cote=cote,
            fonds_cote=fonds_obj.cote,
            fichier_precedent_id=fichier_precedent_id,
            fichier_suivant_id=fichier_suivant_id,
            index_image=index_de_image(db, item, fichier_id),
            disposition=disposition_ecran(request, "liseuse"),
            nav_pdf=_nav_pdf(
                f"/lire/{fonds_obj.cote}/{item.cote}",
                {
                    "fichier": position or None,
                    "autre": fichier_id if position == 0 else None,
                },
            ),
        ),
    )


@router.post("/item/{cote}/fichiers/{fichier_id}/description-nakala")
def item_fichier_description_nakala(
    cote: str,
    fichier_id: int,
    fonds: str = Query(...),
    texte: str = Form(""),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Enregistre la description d'un fichier sur Nakala (S7), poussée avec
    la donnée. Ce n'est plus la transcription : le texte des pages vit dans
    `page_fichier` (TRA-1, routes `texte`).

    Surface d'édition = panneau des fichiers de la visionneuse de catalogage
    (`/item/<cote>/visionneuse`). Vérifie l'appartenance fichier→item→fonds (anti-confused-deputy) avant
    d'écrire. Texte vide → `None` (pas de transcription). Bloqué 423 en
    lecture seule par le middleware, 403 sur un item en lecture seule sur
    Nakala (ORG-1 : couche Nakala) ; le formulaire est masqué côté
    template dans les deux cas. PRG : redirige vers le viewer au même scan courant.

    Pas d'auteur enregistré : `Fichier` n'a pas de `modifie_par` (≠ Item/
    Collection/Fonds). Le bump `version` suit le pattern du module Nakala
    (`pousser_fichiers_item`) — sans verrou optimiste actif sur `Fichier`
    (dette projet documentée), c'est last-write-wins en concurrence.
    """
    fonds_obj = _charger_fonds_ou_404(db, fonds)
    try:
        item = lire_item_par_cote(db, cote, fonds_id=fonds_obj.id)
    except ItemIntrouvable as e:
        raise HTTPException(status_code=404, detail="Item introuvable.") from e
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable dans cet item.",
        )
    if item.nakala_en_lecture_seule:
        # ORG-1 : la description du fichier est de la couche Nakala ; sans
        # droit sur la donnée, elle ne change que par une mise à jour tirée
        # de Nakala.
        raise HTTPException(
            status_code=403,
            detail="Lecture seule sur Nakala : la description du fichier suit Nakala.",
        )
    nouvelle = normaliser_transcription(texte)
    if nouvelle != fichier.description_externe:
        fichier.description_externe = nouvelle
        fichier.modifie_le = datetime.now()
        fichier.version = (fichier.version or 1) + 1
        db.commit()
    # Redirige avec la cote canonique (item.cote), pas le param de chemin brut.
    return RedirectResponse(
        f"/item/{item.cote}/visionneuse?fonds={fonds_obj.cote}"
        f"&fichier_courant={max(1, fichier_courant)}",
        status_code=303,
    )


@router.get("/item/{cote}/fichiers/{fichier_id}")
def servir_fichier_item(
    cote: str,
    fichier_id: int,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    racines: dict[str, Path] = Depends(get_racines),
) -> FileResponse:
    """Sert le binaire d'un fichier rattaché à un item.

    Vérifie l'appartenance fichier→item→fonds (anti-confused-deputy)
    avant toute résolution disque. Pour la base de démo où les
    chemins sont fictifs, retourne 404 propre.

    Defense en profondeur path traversal (audit V0.9.x) : valide
    `chemin_relatif` contre `..` / chemin absolu, puis verifie apres
    resolution que la cible reste dans la racine. `racine_path /
    "/etc/passwd"` en pathlib pur reinitialise au root (documente),
    donc une valeur DB malformee (par ex. ecrite via une faille
    ailleurs ou edition manuelle) pourrait sortir de la racine sans
    ces deux gardes. Pattern identique au router `derives` qui les
    a depuis V0.6.
    """
    from archives_tool.files.paths import valider_chemin_relatif

    fonds_obj = _charger_fonds_ou_404(db, fonds)
    try:
        item = lire_item_par_cote(db, cote, fonds_id=fonds_obj.id)
    except ItemIntrouvable as e:
        raise HTTPException(status_code=404, detail="Item introuvable.") from e
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404,
            detail="Fichier introuvable dans cet item.",
        )
    if not fichier.racine or not fichier.chemin_relatif:
        raise HTTPException(
            status_code=404,
            detail="Fichier sans source locale (Nakala-only ou non résolu).",
        )
    racine_path = racines.get(fichier.racine)
    if racine_path is None:
        raise HTTPException(
            status_code=404,
            detail=f"Racine {fichier.racine!r} non configurée.",
        )

    # Garde 1 : rejette chemin absolu ou contenant `..`. Detecte les
    # `chemin_relatif` malformes en base avant qu'ils ne sortent de
    # leur racine via `pathlib.Path.__truediv__`. Detail neutre — pas
    # de leak du chemin soumis pour ne pas confirmer une tentative
    # de path traversal (l'attaquant connait deja sa propre saisie
    # mais defense-in-depth = ne pas confirmer).
    try:
        rel = str(valider_chemin_relatif(fichier.chemin_relatif))
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="Chemin relatif invalide en base.",
        ) from None

    base = racine_path.resolve()
    chemin_local = (base / rel).resolve()

    # Garde 2 : verifie apres resolution que la cible reste dans la
    # racine. Couvre les symlinks pointant hors racine et un
    # eventuel contournement de valider_chemin_relatif.
    if not chemin_local.is_relative_to(base):
        raise HTTPException(
            status_code=403,
            detail="Cible hors de la racine declaree.",
        )
    if not chemin_local.is_file():
        # 404 detail conserve le chemin — c'est un cas legitime de
        # debug (fichier supprime du disque). Pas un vecteur d'attaque
        # car le chemin a deja passe la garde 1.
        raise HTTPException(
            status_code=404,
            detail=f"Fichier absent du disque : {fichier.chemin_relatif}",
        )
    return FileResponse(chemin_local)


def _options_par_champ_perso(
    champs_perso: list,
) -> dict[str, tuple[tuple[str, str], ...]]:
    """Pour chaque ChampPersonnalise lié à un vocabulaire DB, expose
    ses (code, libellé) sous la forme attendue par la macro selecteur.
    Les champs sans vocabulaire sont absents du dict — le template
    rend alors un input libre."""
    options: dict[str, tuple[tuple[str, str], ...]] = {}
    for c in champs_perso:
        if c.vocabulaire is not None:
            options[c.cle] = options_depuis_vocabulaire(c.vocabulaire)
    return options


@router.get("/item/{cote}/modifier", response_class=HTMLResponse)
def formulaire_modifier_item(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    item, fonds_obj = _resoudre_item_ou_404(db, cote, fonds)
    formulaire = formulaire_depuis_item(item)
    champs_perso = lister_champs_actifs_pour_item(db, item.id)
    options_par_champ_perso = _options_par_champ_perso(champs_perso)
    return templates.TemplateResponse(
        request,
        "pages/item_modifier.html",
        _contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            formulaire=formulaire,
            erreurs={},
            etats=list(EtatCatalogage),
            champs_personnalises=champs_perso,
            options_par_champ_perso=options_par_champ_perso,
            langues_options=LANGUES_OPTIONS,
            types_coar_options=TYPES_COAR_OPTIONS,
            champs_figes=champs_figes(item, [c.cle for c in champs_perso]),
        ),
    )


@router.post("/item/{cote}/modifier", response_class=HTMLResponse, response_model=None)
async def soumettre_modification_item(
    cote: str,
    request: Request,
    formulaire: Annotated[FormulaireItem, Form()],
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    item, fonds_obj = _resoudre_item_ou_404(db, cote, fonds)
    # La cote et le fonds sont verrouillés : on impose les valeurs du
    # chemin / item courant. Tout override venu du POST est silencieux.
    formulaire.cote = item.cote
    formulaire.fonds_id = item.fonds_id
    # V0.9.5 : extrait les valeurs des champs personnalisés (préfixe
    # `meta_<cle>`) et les fusionne dans `formulaire.metadonnees`.
    # Pydantic Form() n'expose pas les noms dynamiques, on relit donc
    # request.form() (cache Starlette → pas de double lecture du body).
    # V0.9.6 : `liste_multiple` → getlist (checkboxes envoient N fois
    # le meme name) ; les autres types restent une seule valeur.
    # V0.9.4-fix : on part de `item.metadonnees` (etat actuel DB) et
    # NON de `formulaire.metadonnees` (qui repart a `{}` car le form
    # n'expose pas la dict en hidden input). Sans ce fix, le POST
    # d'une edition de champ formel ecrasait les cles libres
    # restantes de l'item. Bug introduit dans 14139dc, observe sur
    # PF-002 (5 cles libres -> 1 cle apres test interne).
    form_data = await request.form()
    champs_perso = lister_champs_actifs_pour_item(db, item.id)
    nouvelles_metas = dict(item.metadonnees or {})
    for c in champs_perso:
        cle_form = f"meta_{c.cle}"
        if c.type == "liste_multiple":
            valeurs = [v.strip() for v in form_data.getlist(cle_form) if v.strip()]
            if valeurs:
                nouvelles_metas[c.cle] = valeurs
            else:
                nouvelles_metas.pop(c.cle, None)
        elif cle_form in form_data:
            val = (form_data[cle_form] or "").strip()
            if val:
                nouvelles_metas[c.cle] = val
            else:
                # Saisie vide = effacer la clé (cohérent avec le rendu
                # « non renseigné » et la sémantique import).
                nouvelles_metas.pop(c.cle, None)
    formulaire.metadonnees = nouvelles_metas
    try:
        modifier_item(db, item.id, formulaire, modifie_par=utilisateur)
    except ConflitVersion as e:
        # L'item a été modifié entre le rendu du formulaire et le POST.
        # On re-rend avec un erreur visible et la version actuelle
        # injectée pour que la ressoumission n'échoue plus si l'auteur
        # accepte d'écraser. Le formulaire conserve les saisies de
        # l'utilisateur pour qu'il puisse les ressoumettre sans tout
        # retaper.
        formulaire.version = item.version
        if e.version_actuelle is None:
            detail = (
                "modification cross-process détectée — la version "
                "actuelle ne peut pas être lue depuis la transaction "
                "courante"
            )
        else:
            detail = (
                f"version {e.version_actuelle} en base, vous avez {e.version_attendue}"
            )
        return templates.TemplateResponse(
            request,
            "pages/item_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                item=item,
                fonds=fonds_obj,
                formulaire=formulaire,
                erreurs={
                    "_version": (
                        f"Cet item a été modifié entre-temps ({detail}). "
                        "Vérifiez les valeurs et resoumettez si vous "
                        "souhaitez écraser."
                    )
                },
                etats=list(EtatCatalogage),
                champs_personnalises=champs_perso,
                options_par_champ_perso=_options_par_champ_perso(champs_perso),
                langues_options=LANGUES_OPTIONS,
                types_coar_options=TYPES_COAR_OPTIONS,
                champs_figes=champs_figes(item, [c.cle for c in champs_perso]),
            ),
            status_code=409,
        )
    except ItemInvalide as e:
        return templates.TemplateResponse(
            request,
            "pages/item_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                item=item,
                fonds=fonds_obj,
                formulaire=formulaire,
                erreurs=e.erreurs,
                etats=list(EtatCatalogage),
                champs_personnalises=champs_perso,
                options_par_champ_perso=_options_par_champ_perso(champs_perso),
                langues_options=LANGUES_OPTIONS,
                types_coar_options=TYPES_COAR_OPTIONS,
                champs_figes=champs_figes(item, [c.cle for c in champs_perso]),
            ),
            status_code=400,
        )
    except OperationItemInterdite as e:
        # fonds_id immuable : ne devrait pas arriver vu l'override
        # ci-dessus, mais on rend l'erreur lisible si elle survient.
        raise HTTPException(status_code=400, detail=str(e)) from e
    return RedirectResponse(f"/item/{cote}?fonds={fonds_obj.cote}", status_code=303)


@router.post("/item/{cote}/supprimer", response_class=HTMLResponse, response_model=None)
def supprimer_item_route(
    cote: str,
    confirmer: Annotated[str, Form()],
    fonds: Annotated[str, Query()],
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    fonds_obj = _charger_fonds_ou_404(db, fonds)
    try:
        item = lire_item_par_cote(db, cote, fonds_id=fonds_obj.id)
    except ItemIntrouvable as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if confirmer != item.cote:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Confirmation invalide : saisir exactement « {item.cote} » "
                f"pour confirmer la suppression de l'item."
            ),
        )
    supprimer_item(db, item.id, execute_par=utilisateur)
    return RedirectResponse(f"/fonds/{fonds_obj.cote}", status_code=303)
