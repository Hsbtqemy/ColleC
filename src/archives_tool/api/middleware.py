"""Middleware FastAPI partagés.

`middleware_garde_csrf` refuse une écriture qui ne prouve pas venir de
l'application (REF-3, refondation § 5, règle 5 ; règle reprise de
BéDéditeur, SEC-2).

`middleware_lecture_seule` rejette les mutations (POST/PUT/PATCH/DELETE)
avec un code 423 (« Locked ») quand `config_local.yaml` active
`lecture_seule: true`. Pensé pour exposer ColleC à un consultant
occasionnel sans risque d'édition accidentelle ; pas un mécanisme
d'authentification.

Le format de la réponse est négocié via l'en-tête `Accept` : HTML
(petite page avec lien retour) pour les requêtes navigateur, JSON
sinon. Évite que l'utilisateur qui clique « Enregistrer » sur un
form HTML voie du JSON brut dans son navigateur — bannière en haut
de page + page d'erreur HTML lisible.

`middleware_csp` pose la politique de sécurité du contenu sur les pages
HTML (refondation § 5, règle 5 ; REF-5) : aucun script ni style en ligne.
Les gabarits n'en portent plus ; les valeurs calculées passent par des
attributs de présentation SVG ou par le CSSOM des scripts, que `style-src`
ne bloque pas (cf. docs/developpeurs/composants-ui.md).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from html import escape
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from archives_tool.api.deps import est_lecture_seule
from archives_tool.api.erreurs_htmx import est_requete_htmx, fragment_erreur

METHODES_MUTATION: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_MESSAGE_LECTURE_SEULE = (
    "Mode lecture seule actif : modifications désactivées. "
    "Désactivez `lecture_seule` dans `config_local.yaml` "
    "pour réautoriser les écritures."
)

#: Page autonome (hors base.html) : ni style ni script en ligne, la feuille
#: de l'application suffit (CSP stricte).
_PAGE_HTML_LECTURE_SEULE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>Mode lecture seule — archives-tool</title>
  <link rel="stylesheet" href="/static/css/collec.css">
</head>
<body class="page-erreur">
  <h1 class="titre-etape">Mode lecture seule</h1>
  <p class="message message-avert">{message}</p>
  <a class="bouton" href="{retour}">← Retour</a>
</body>
</html>
"""


def _lien_retour(request: Request) -> str:
    """Chemin de la page d'où vient la requête, si elle est de la même
    origine ; sinon l'accueil. Seuls le chemin et la requête sont repris :
    jamais un autre hôte ni un autre schéma (`javascript:`…)."""
    referer = urlsplit(request.headers.get("referer", ""))
    if referer.scheme in ("http", "https") and referer.netloc == request.url.netloc:
        chemin = referer.path or "/"
        return chemin + (f"?{referer.query}" if referer.query else "")
    return "/"


#: En-tête qui prouve qu'une écriture vient de l'application. Posé sur toute
#: requête HTMX par `hx-headers:inherited` sur le `<body>` (base.html) et par
#: les `fetch` d'écriture des îlots (annotations_osd.js).
EN_TETE_REQUETE = "X-ColleC-Requete"

_MESSAGE_CSRF = (
    f"Requête refusée : une écriture doit porter l'en-tête {EN_TETE_REQUETE}, "
    "ou venir de l'application elle-même. C'est la protection contre les "
    "requêtes forgées depuis un autre site."
)


def _prefere_html(request: Request) -> bool:
    """Vrai si le client préfère une réponse HTML (navigateur web).

    Heuristique : `Accept: text/html` présent. Les clients API (httpx,
    requests, curl par défaut) envoient `*/*` ou `application/json` —
    qui tombent en JSON.
    """
    accept = request.headers.get("accept", "")
    return "text/html" in accept


async def middleware_lecture_seule(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    if request.method in METHODES_MUTATION and est_lecture_seule():
        if est_requete_htmx(request):
            # htmx 4 insère les 4xx : un fragment, pas une page entière.
            return fragment_erreur(_MESSAGE_LECTURE_SEULE, 423)
        if _prefere_html(request):
            return HTMLResponse(
                status_code=423,
                content=_PAGE_HTML_LECTURE_SEULE.format(
                    message=_MESSAGE_LECTURE_SEULE,
                    retour=escape(_lien_retour(request)),
                ),
            )
        return JSONResponse(
            status_code=423,
            content={"detail": _MESSAGE_LECTURE_SEULE},
        )
    return await call_next(request)


def ecriture_prouvee(request: Request) -> bool:
    """Vrai si une écriture prouve venir de l'application.

    Deux preuves, qui couvrent chacune le trou de l'autre :

    - l'en-tête `X-ColleC-Requete` : aucune balise HTML ne peut le poser, et
      un `fetch` venu d'une autre origine qui le pose devient une requête
      « non simple », préflightée, donc refusée faute de CORS. Il vaut sur
      tout navigateur, même ancien ;
    - `Sec-Fetch-Site: same-origin` : posé par le navigateur seul (nom
      d'en-tête interdit aux scripts). C'est lui qui laisse passer les
      formulaires POST classiques de l'application, qui ne peuvent pas
      poser d'en-tête.

    Coût, assumé : un client hors navigateur (curl, script) doit poser
    l'en-tête ; le 403 le nomme. La suite de tests le pose par défaut
    (`tests/conftest.py`).
    """
    return bool(request.headers.get(EN_TETE_REQUETE)) or (
        request.headers.get("sec-fetch-site") == "same-origin"
    )


async def middleware_garde_csrf(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    if request.method in METHODES_MUTATION and not ecriture_prouvee(request):
        if _prefere_html(request):
            return HTMLResponse(
                status_code=403,
                content=f'<!DOCTYPE html><html lang="fr"><meta charset="UTF-8">'
                f"<title>Requête refusée</title><p>{_MESSAGE_CSRF}</p></html>",
            )
        return JSONResponse(status_code=403, content={"detail": _MESSAGE_CSRF})
    return await call_next(request)


#: Politique de sécurité du contenu des pages HTML. Rien en ligne : ni
#: script, ni gestionnaire `on…=`, ni attribut `style`, ni bloc `<style>`.
#: `wasm-unsafe-eval` : PDF.js décode le JPEG 2000 en WebAssembly. `https:`
#: en image et en connexion : tuiles IIIF et fichiers servis par Nakala ;
#: `blob:` : le worker de PDF.js. Rejouée dans Chromium par
#: tests/e2e/test_e2e_regles.py.
POLITIQUE_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self'; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https:; "
    "worker-src 'self' blob:; "
    "font-src 'self' data:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'"
)

#: Pages de documentation de FastAPI (Swagger UI, ReDoc) : servies avec un
#: script en ligne et des ressources d'un CDN, elles ne tiendraient pas sous
#: la politique. Hors interface, réservées au développement.
_CHEMINS_SANS_CSP: frozenset[str] = frozenset(
    {"/docs", "/docs/oauth2-redirect", "/redoc"}
)


async def middleware_csp(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    reponse = await call_next(request)
    est_html = reponse.headers.get("content-type", "").startswith("text/html")
    if est_html and request.url.path not in _CHEMINS_SANS_CSP:
        reponse.headers.setdefault("content-security-policy", POLITIQUE_CSP)
    return reponse
