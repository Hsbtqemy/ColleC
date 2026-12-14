"""Champs éditables en ligne (clic dans le cartouche) de l'item, de la
collection et du fonds. Source de vérité unique, lue par les routes
d'édition en ligne et par la composition des pages.
"""

from __future__ import annotations


# Source de vérité unique des champs item éditables inline (clic dans
# le cartouche). Référencée par la route POST /item/{cote}/champ/{field}
# pour valider et par `composer_metadonnees_par_section` pour stamper
# `ChampMetadonnee.editable` — ainsi la macro ne rend une zone éditable
# que sur les lignes vraiment éditables.
#
# Cote, fonds_id, version et les champs personnalisés (JSON) restent
# exclus : la cote touche aux chemins, le fonds_id est immuable, la
# version est technique, le JSON nécessite une UI dédiée (vocabulaires,
# listes). `etat_catalogage` est inclus depuis V0.9.3 — l'exclusion
# précédente (« l'état porte un workflow ») était trop conservatrice :
# en pratique l'utilisateur fait des vérifications en série et avoir
# à passer par la page « Modifier » pour chaque changement d'état
# (~6 clics + reload) était une friction quotidienne.
CHAMPS_ITEM_EDITABLES_INLINE: frozenset[str] = frozenset(
    {
        "etat_catalogage",
        "titre",
        "type_coar",
        "date",
        # `annee` retirée V0.9.8 : dérivée auto de `date` via
        # `annee_depuis_date_edtf` dans `_appliquer_formulaire`.
        # Ne plus exposer en édition (le cartouche affiche en lecture).
        "langue",
        "numero",
        "description",
        "notes_internes",
        "doi_nakala",
        "doi_collection_nakala",
    }
)


#: Whitelist des champs Collection éditables inline depuis la page
#: lecture (bandeau + section synthèse). Comme pour les items, restent
#: hors whitelist et passent par `/collection/{cote}/modifier` :
#: - `cote` : touche aux URLs et aux exports (renommage côté chantier)
#: - `type_collection` : immuable (miroir vs libre par invariant)
#: - `fonds_id` : immuable pour les miroirs ; pour les libres, demande
#:   une UI dédiée (impact sur la junction `ItemCollection`)
#: - `version` : verrou optimiste, purement technique
#: - `personnalite_associee`, `responsable_archives` :
#:   rarement édités ; restent sur la page Modifier
#:
#: Un champ n'entre ici que si `FormulaireCollection` le porte : la route
#: écrit via ce formulaire (garde-fou dans tests/test_inline_edit.py).
#: Le parent se règle par `collections.definir_parent`, pas ici.
CHAMPS_COLLECTION_EDITABLES_INLINE: frozenset[str] = frozenset(
    {
        "titre",
        "description",
        "description_publique",
        "description_interne",
        "phase",
        "doi_nakala",
    }
)


#: Whitelist des champs Fonds éditables inline depuis la page lecture
#: (bandeau + synthèse). Symétrique de :data:`CHAMPS_COLLECTION_EDITABLES_INLINE`,
#: restent hors whitelist et passent par `/fonds/{cote}/modifier` :
#: - `cote` : touche aux URLs et aux exports
#: - `version` : verrou optimiste, technique
CHAMPS_FONDS_EDITABLES_INLINE: frozenset[str] = frozenset(
    {
        "titre",
        "description",
        "description_publique",
        "description_interne",
        "personnalite_associee",
        "responsable_archives",
        "date_debut",
        "date_fin",
    }
)
