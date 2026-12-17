"""Application FastAPI : montage des routes et des fichiers statiques.

Routers enregistrés :
- `accueil`, `fonds`, `collections`, `items` : tableau de bord,
  recherche, et les pages de chaque ressource (lecture, modification,
  suppression ; collaborateurs côté fonds). Montés dans cet ordre.
- `preferences` : panneau de configuration des colonnes du tableau d'items.
- `derives` : sert les vignettes / aperçus locaux sous `/derives/<racine>/<chemin>`
  pour la visionneuse OpenSeadragon de la page item.
- `import_assistant` : assistant d'import web (`/import`) — cycle de
  vie des `SessionImport` ; le wizard est livré par sous-étapes.

Les collaborateurs sont gérés exclusivement au niveau fonds (V0.9.0+) —
l'ancienne route `routes/collaborateurs.py` (V0.8 CollaborateurCollection)
a été supprimée en lot de purge dead code.

Startup : `assurer_tables_fts` est appelé au démarrage pour créer les
tables FTS5 si elles sont absentes (cas d'une base ancienne pré-V0.9.3
ou restaurée depuis une sauvegarde sans index). Idempotent — n'a pas
d'effet sur une base déjà à jour.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version_paquet
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

try:
    # Source unique de vérité : la version déclarée dans pyproject.toml,
    # lue depuis les métadonnées du paquet installé. Évite la dérive d'une
    # constante recopiée à la main (ancien bug : `0.9.7` figé ici alors que
    # le projet était en 0.10.0).
    _VERSION = _version_paquet("archives-tool")
except PackageNotFoundError:  # pragma: no cover - paquet non installé (rare)
    _VERSION = "0.0.0+inconnu"

from archives_tool.api.deps import chemin_base_courant
from archives_tool.api.erreurs_htmx import (
    gerer_erreur_interne,
    gerer_http_exception,
    gerer_validation,
)
from archives_tool.api.middleware import (
    middleware_csp,
    middleware_garde_csrf,
    middleware_lecture_seule,
)
from archives_tool.api.routes import (
    accueil,
    annotations,
    champs,
    collections,
    commentaires,
    controle_web,
    derives,
    etat_rapide,
    etiquettes,
    fonds,
    import_assistant,
    index_personnes,
    index_texte,
    inline_edit,
    item_historique,
    items,
    journal_web,
    nakala_web,
    ordre_pages,
    pages_pdf,
    preferences,
    sharedocs_web,
    texte,
    transcription,
    vocabulaires,
)
from archives_tool.db import (
    SchemaIncompatible,
    assurer_tables_fts,
    creer_engine,
)

RACINE_STATIC = Path(__file__).resolve().parent.parent / "web" / "static"


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Hook startup/shutdown FastAPI. Au démarrage : s'assure que les
    tables FTS existent sur la base courante. Au shutdown : rien (les
    engines SQLAlchemy sont créés par requête via `get_db` et disposed
    automatiquement).

    Lit la base via `chemin_base_courant` (respecte `ARCHIVES_DB`).
    Si la base n'existe pas encore (premier démarrage avant
    `demo init`), on skip silencieusement — le check sera refait au
    prochain démarrage une fois la base présente.
    """
    try:
        chemin = chemin_base_courant()
        if chemin.is_file():
            engine = creer_engine(chemin)
            assurer_tables_fts(engine)
            engine.dispose()
    except SchemaIncompatible:
        # Base d'avant REF-4 ou pas à jour : on refuse de démarrer, le
        # message dit quoi faire (archives_tool.db.verifier_schema).
        raise
    except Exception:
        # Pas d'exception au startup — on dégrade gracieusement.
        # Si FTS pose vraiment problème, le user le verra à la
        # première recherche (résultats vides) et pourra appeler
        # `archives-tool reindexer` manuellement.
        pass
    yield


app = FastAPI(
    title="archives-tool",
    description="Outil de gestion de collections numérisées",
    version=_VERSION,
    lifespan=_lifespan,
)

app.add_middleware(BaseHTTPMiddleware, dispatch=middleware_lecture_seule)
# Déclaré après : le plus externe, donc vérifié en premier (Starlette applique
# les middlewares dans l'ordre inverse de leur ajout). Une écriture forgée est
# refusée avant même de savoir si l'instance est en lecture seule.
app.add_middleware(BaseHTTPMiddleware, dispatch=middleware_garde_csrf)
# Le plus externe : la politique couvre aussi les pages 403 et 423 rendues
# par les deux gardes ci-dessus.
app.add_middleware(BaseHTTPMiddleware, dispatch=middleware_csp)
app.add_exception_handler(StarletteHTTPException, gerer_http_exception)
app.add_exception_handler(RequestValidationError, gerer_validation)
app.add_exception_handler(Exception, gerer_erreur_interne)

app.mount("/static", StaticFiles(directory=RACINE_STATIC), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Stub silencieux : les navigateurs reclament systematiquement
    /favicon.ico, on repond 204 pour eviter le bruit 404 dans les logs."""
    return Response(status_code=204)


app.include_router(accueil.router)
app.include_router(fonds.router)
app.include_router(collections.router)
app.include_router(items.router)
app.include_router(texte.router)
app.include_router(commentaires.router)
app.include_router(transcription.router)
app.include_router(pages_pdf.router)
app.include_router(index_personnes.router)
app.include_router(index_texte.router)
app.include_router(champs.router)
app.include_router(vocabulaires.router)
app.include_router(preferences.router)
app.include_router(inline_edit.router)
app.include_router(etat_rapide.router)
app.include_router(item_historique.router)
app.include_router(etiquettes.router)
app.include_router(derives.router, prefix="/derives")
app.include_router(import_assistant.router)
app.include_router(annotations.router)
app.include_router(ordre_pages.router)
app.include_router(nakala_web.router)
app.include_router(sharedocs_web.router)
app.include_router(journal_web.router)
app.include_router(controle_web.router)
