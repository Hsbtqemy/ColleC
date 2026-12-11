"""Garde anti-CSRF (REF-3, refondation § 5, règle 5).

Une écriture (POST, PUT, PATCH, DELETE) passe si elle porte l'en-tête
`X-ColleC-Requete`, ou si le navigateur déclare `Sec-Fetch-Site:
same-origin` ; sinon 403, avec un message qui nomme l'en-tête. Règle reprise
de BéDéditeur (SEC-2). Le TestClient pose l'en-tête par défaut
(`conftest.py`) : ces tests le retirent pour éprouver le garde.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from archives_tool.api.main import app
from archives_tool.api.middleware import EN_TETE_REQUETE
from archives_tool.demo import peupler_base

STATIC_JS = Path(__file__).resolve().parents[1] / "src/archives_tool/web/static/js"

#: Une écriture quelconque : la valeur inchangée d'un fonds inconnu. Le
#: garde passe avant le routage ; au-delà, la route répond 404.
ECRITURE = "/fonds/INCONNU/champ/titre"
FORMULAIRE = {"valeur": "x", "version": "1"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    c = TestClient(app)
    c.headers.pop(EN_TETE_REQUETE)
    return c


def test_ecriture_sans_preuve_refusee_et_nomme_l_en_tete(client: TestClient) -> None:
    r = client.post(ECRITURE, data=FORMULAIRE)
    assert r.status_code == 403
    assert EN_TETE_REQUETE in r.json()["detail"]


def test_refus_lisible_pour_un_navigateur(client: TestClient) -> None:
    r = client.post(ECRITURE, data={"valeur": "x"}, headers={"Accept": "text/html"})
    assert r.status_code == 403
    assert r.headers["content-type"].startswith("text/html")
    assert EN_TETE_REQUETE in r.text


@pytest.mark.parametrize("methode", ["put", "patch", "delete"])
def test_toutes_les_methodes_d_ecriture_sont_gardees(
    client: TestClient, methode: str
) -> None:
    assert getattr(client, methode)(ECRITURE).status_code == 403


def test_l_en_tete_suffit(client: TestClient) -> None:
    r = client.post(ECRITURE, data=FORMULAIRE, headers={EN_TETE_REQUETE: "1"})
    assert r.status_code == 404


def test_un_formulaire_de_l_application_passe_sans_en_tete(client: TestClient) -> None:
    """Un <form method=post> ne peut pas poser d'en-tête : c'est
    `Sec-Fetch-Site: same-origin`, posé par le navigateur, qui le laisse passer."""
    r = client.post(
        ECRITURE, data=FORMULAIRE, headers={"Sec-Fetch-Site": "same-origin"}
    )
    assert r.status_code == 404


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none"])
def test_une_requete_venue_d_ailleurs_est_refusee(
    client: TestClient, site: str
) -> None:
    r = client.post(ECRITURE, data={"valeur": "x"}, headers={"Sec-Fetch-Site": site})
    assert r.status_code == 403


def test_une_lecture_n_a_pas_besoin_de_preuve(client: TestClient) -> None:
    assert client.get("/").status_code == 200


def test_le_body_pose_l_en_tete_sur_toute_requete_htmx(client: TestClient) -> None:
    r = client.get("/")
    corps = re.search(r"<body\b[^>]*>", r.text, re.S)
    assert corps, "balise <body> introuvable"
    assert "hx-headers:inherited=" in corps.group(0)
    assert f'"{EN_TETE_REQUETE}": "1"' in corps.group(0)


def test_les_fetch_d_ecriture_des_ilots_posent_l_en_tete() -> None:
    """Un îlot qui écrit par `fetch` doit poser l'en-tête lui-même (les
    navigateurs sans `Sec-Fetch-Site` seraient sinon refusés)."""
    ecriture = re.compile(r"""method:\s*["'](POST|PUT|PATCH|DELETE)["']""")
    fautifs = [
        p.name
        for p in sorted(STATIC_JS.glob("*.js"))
        if ecriture.search(p.read_text(encoding="utf-8"))
        and f'"{EN_TETE_REQUETE}"' not in p.read_text(encoding="utf-8")
    ]
    assert not fautifs, f"fetch d'écriture sans {EN_TETE_REQUETE} : {fautifs}"
