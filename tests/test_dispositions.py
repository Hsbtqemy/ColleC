"""TRA-1, lot 4 « Dispositions » : la liseuse et la visionneuse de catalogage
s'affichent en « Image » (le texte en panneau flottant), « Image et texte »
(côte à côte) ou « Texte » (le texte en grand, l'image cachée, montrée à
droite sur demande). Le choix vit dans un cookie par écran, relu par le
serveur ; défaut « Image » pour la liseuse, « Image et texte » pour le
catalogage.

Un item PF-1 de deux images : la première a du texte, la seconde non.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from starlette.requests import Request

from _helpers import make_item
from archives_tool.api.main import app
from archives_tool.api.routes._helpers import (
    disposition_ecran,
    image_montree,
    panneaux_montres,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Fichier, PageFichier

LISEUSE = "/lire/PF/PF-1"
CATALOGAGE = "/item/PF-1/visionneuse?fonds=PF"


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "dispositions.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        for n in (1, 2):
            s.add(
                Fichier(
                    item_id=it.id,
                    nom_fichier=f"PF-1_0{n}.jpg",
                    racine="scans",
                    chemin_relatif=f"PF-1_0{n}.jpg",
                    ordre=n,
                )
            )
        s.flush()
        s.refresh(it)
        s.add(
            PageFichier(
                fichier_id=it.fichiers[0].id,
                numero=1,
                texte="Primera página, Cesc",
                texte_source="manuel",
            )
        )
        s.commit()
    engine.dispose()
    scans = tmp_path / "scans"
    scans.mkdir()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "testeur", "racines": {"scans": str(scans)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _client(**cookies: str) -> TestClient:
    client = TestClient(app)
    for nom, valeur in cookies.items():
        client.cookies.set(nom, valeur)
    return client


def _zone(html: str) -> str:
    """La balise ouvrante de la zone de la visionneuse (les boutons du
    sélecteur portent aussi `data-ecran`, pas `data-disposition=`)."""
    (balise,) = re.findall(r'<div[^>]*\sdata-disposition="[^"]*"[^>]*>', html)
    return balise


def _panneau(html: str) -> str:
    """La balise ouvrante du panneau du texte."""
    i = html.index('class="transcription-flottante"')
    return html[html.rindex("<details", 0, i) : html.index(">", i)]


def _presse(html: str, valeur: str) -> bool:
    i = html.index(f'data-disposition-choix="{valeur}"')
    return 'aria-pressed="true"' in html[i : html.index(">", i)]


# --- le choix ----------------------------------------------------------------------


def _requete(cookie: str = "") -> Request:
    entetes = [(b"cookie", cookie.encode())] if cookie else []
    return Request({"type": "http", "headers": entetes})


@pytest.mark.parametrize(
    ("cookie", "ecran", "attendu"),
    [
        ("", "liseuse", "image"),
        ("", "catalogage", "cote"),
        ("collec_disposition_liseuse=texte", "liseuse", "texte"),
        # Un choix vaut pour son écran seulement.
        ("collec_disposition_liseuse=texte", "catalogage", "cote"),
        # Une valeur inconnue retombe sur le défaut.
        ("collec_disposition_catalogage=<script>", "catalogage", "cote"),
    ],
)
def test_la_disposition_vient_du_cookie_de_l_ecran_sinon_du_defaut(
    cookie: str, ecran: str, attendu: str
) -> None:
    assert disposition_ecran(_requete(cookie), ecran) == attendu


@pytest.mark.parametrize(
    ("cookie", "ecran", "attendu"),
    [
        ("", "liseuse", False),
        ("collec_image_liseuse=1", "liseuse", True),
        ("collec_image_liseuse=0", "liseuse", False),
        # Une demande vaut pour son écran seulement.
        ("collec_image_liseuse=1", "catalogage", False),
    ],
)
def test_en_texte_l_image_est_cachee_sauf_demande(
    cookie: str, ecran: str, attendu: bool
) -> None:
    assert image_montree(_requete(cookie), ecran) is attendu


@pytest.mark.parametrize(
    ("cookie", "ecran", "attendu"),
    [
        ("", "catalogage", False),
        ("collec_panneaux_catalogage=1", "catalogage", True),
        ("collec_panneaux_catalogage=1", "liseuse", False),
    ],
)
def test_en_texte_les_panneaux_sont_replies_sauf_demande(
    cookie: str, ecran: str, attendu: bool
) -> None:
    assert panneaux_montres(_requete(cookie), ecran) is attendu


# --- liseuse ----------------------------------------------------------------------


def test_la_liseuse_s_ouvre_en_image_avec_son_selecteur(base: Path) -> None:
    html = _client().get(f"{LISEUSE}?fichier=1").text
    zone = _zone(html)
    assert 'id="zone-visionneuse"' in zone
    assert 'data-disposition="image"' in zone and 'data-ecran="liseuse"' in zone
    # Le sélecteur, caché sans JavaScript, dans le bandeau.
    bandeau = html.split('id="bandeau-liseuse"')[1].split("</header>")[0]
    assert "data-dispositions hidden" in bandeau
    assert _presse(bandeau, "image") and not _presse(bandeau, "texte")
    assert "js/dispositions.js" in html


def test_en_image_une_page_sans_texte_a_un_panneau_marque_sans_texte(
    base: Path,
) -> None:
    """Le panneau est rendu pour que le passage à une autre disposition le
    montre ; en « Image », la feuille de style le cache."""
    html = _client().get(f"{LISEUSE}?fichier=2").text
    assert "data-sans-texte" in _panneau(html)
    assert "data-sans-texte" not in _panneau(_client().get(f"{LISEUSE}?fichier=1").text)


@pytest.mark.parametrize("disposition", ["cote", "texte"])
def test_hors_image_le_texte_est_une_colonne_ouverte(
    base: Path, disposition: str
) -> None:
    client = _client(collec_disposition_liseuse=disposition)
    html = client.get(f"{LISEUSE}?fichier=2").text
    assert f'data-disposition="{disposition}"' in _zone(html)
    assert " open" in _panneau(html)
    assert "Pas de texte pour cette page." in html
    assert _presse(html, disposition)


def test_en_texte_le_bouton_de_l_image_suit_la_zone(base: Path) -> None:
    """Le bouton « Montrer l'image » est rendu avec le panneau du texte,
    caché sans JavaScript ; la zone ne porte `data-image-montree` que sur
    demande."""
    client = _client(collec_disposition_liseuse="texte")
    html = client.get(f"{LISEUSE}?fichier=1").text
    assert "data-image-montree" not in _zone(html)
    assert "data-bascule-image hidden" in html
    client.cookies.set("collec_image_liseuse", "1")
    assert "data-image-montree" in _zone(client.get(f"{LISEUSE}?fichier=1").text)
    catalogue = (
        _client(collec_disposition_catalogage="texte", collec_image_catalogage="1")
        .get(CATALOGAGE)
        .text
    )
    assert "data-image-montree" in _zone(catalogue)
    assert "data-bascule-image hidden" in catalogue


def test_en_texte_le_bouton_des_panneaux_est_dans_le_selecteur(base: Path) -> None:
    """« Notice et fichiers » (liseuse), « Notice » (catalogage) : caché
    jusqu'à ce que `dispositions.js` le montre en « Texte » ; la zone ne
    porte `data-panneaux-montres` que sur demande."""
    html = _client(collec_disposition_liseuse="texte").get(f"{LISEUSE}?fichier=1").text
    bandeau = html.split('id="bandeau-liseuse"')[1].split("</header>")[0]
    i = bandeau.index("data-bascule-panneaux")
    bouton = bandeau[i : bandeau.index("</button>", i)]
    assert 'data-ecran="liseuse"' in bouton and "hidden" in bouton
    assert "Notice et fichiers" in bouton
    assert "data-panneaux-montres" not in _zone(html)
    catalogue = (
        _client(collec_disposition_catalogage="texte", collec_panneaux_catalogage="1")
        .get(CATALOGAGE)
        .text
    )
    assert "data-panneaux-montres" in _zone(catalogue)
    assert 'data-bascule-panneaux data-ecran="catalogage"' in catalogue


def test_le_changement_de_page_garde_la_disposition(base: Path) -> None:
    """L'échange HTMX remplace le bandeau (et son sélecteur) et le panneau :
    tous deux suivent le cookie."""
    client = _client(collec_disposition_liseuse="texte")
    with creer_session_factory(creer_engine(base))() as s:
        fid = s.query(Fichier.id).filter(Fichier.nom_fichier == "PF-1_02.jpg").scalar()
    partiel = client.get(f"{LISEUSE}/visionneuse/{fid}").text
    oob = partiel.split('hx-swap-oob="outerHTML:#bandeau-liseuse"')[1]
    assert _presse(oob, "texte")
    assert " open" in _panneau(partiel)


# --- visionneuse de catalogage ---------------------------------------------------


def test_le_catalogage_s_ouvre_en_image_et_texte(base: Path) -> None:
    html = _client().get(CATALOGAGE).text
    zone = _zone(html)
    assert 'data-disposition="cote"' in zone and 'data-ecran="catalogage"' in zone
    assert _presse(html, "cote")
    assert " open" in _panneau(html)
    assert 'name="texte"' in html and "js/dispositions.js" in html


def test_le_catalogage_en_image_garde_le_panneau_flottant(base: Path) -> None:
    client = _client(collec_disposition_catalogage="image")
    html = client.get(f"{CATALOGAGE}&fichier_courant=2").text
    assert 'data-disposition="image"' in _zone(html)
    assert " open" not in _panneau(html)  # pas de texte : replié, comme avant
