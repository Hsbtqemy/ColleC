"""Erreurs HTTP rendues en fragment HTML pour les requêtes HTMX.

Depuis htmx 4, toute réponse est insérée dans la page, sauf 204 et 304 :
un 4xx/5xx n'est plus ignoré en silence comme sous htmx 1/2. Une erreur
renvoyée en JSON (`{"detail": "..."}`) ou en texte brut s'afficherait donc
telle quelle dans la zone ciblée. Règle retenue (refondation § 5) : **le
code HTTP dit la vérité et le corps est un fragment lisible**. Pour une
requête HTMX (`HX-Request: true`), l'erreur devient un
`<span role="alert">` portant le message ; les autres clients (navigateur
hors HTMX, API, tests) gardent la réponse par défaut de FastAPI.

Trois sources d'erreur sont couvertes : `HTTPException` (404, 409, 423…
levées par les routes), la validation des paramètres par FastAPI (422) et
toute exception non gérée (500, dont le détail n'est jamais renvoyé).
"""

from __future__ import annotations

from html import escape

from fastapi import Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

MESSAGE_VALIDATION = "Requête invalide : un paramètre manque ou n'a pas le bon format."
MESSAGE_ERREUR_INTERNE = "Erreur interne : l'opération n'a pas abouti."


def est_requete_htmx(request: Request) -> bool:
    """Vrai si la requête est émise par HTMX (en-tête `HX-Request`)."""
    return request.headers.get("hx-request") == "true"


def fragment_erreur(message: str, status_code: int) -> HTMLResponse:
    """Fragment HTML d'erreur, échappé, annoncé aux lecteurs d'écran."""
    return HTMLResponse(
        status_code=status_code,
        content=f'<span class="erreur-htmx" role="alert">{escape(message)}</span>',
    )


async def gerer_http_exception(
    request: Request, exc: StarletteHTTPException
) -> Response:
    """`HTTPException` : fragment HTML pour HTMX, comportement FastAPI sinon."""
    if est_requete_htmx(request):
        detail = exc.detail if isinstance(exc.detail, str) else "Requête refusée."
        return fragment_erreur(detail, exc.status_code)
    return await http_exception_handler(request, exc)


async def gerer_validation(request: Request, exc: RequestValidationError) -> Response:
    """Validation FastAPI (422) : fragment pour HTMX, JSON détaillé sinon."""
    if est_requete_htmx(request):
        return fragment_erreur(MESSAGE_VALIDATION, 422)
    return await request_validation_exception_handler(request, exc)


async def gerer_erreur_interne(request: Request, exc: Exception) -> Response:
    """Exception non gérée (500) : jamais détaillée au client.

    Starlette appelle ce gestionnaire depuis `ServerErrorMiddleware`, puis
    relance l'exception, que le serveur journalise avec sa trace : la
    réponse renvoyée ici est seulement celle que reçoit le navigateur.
    """
    if est_requete_htmx(request):
        return fragment_erreur(MESSAGE_ERREUR_INTERNE, 500)
    return PlainTextResponse("Internal Server Error", status_code=500)
