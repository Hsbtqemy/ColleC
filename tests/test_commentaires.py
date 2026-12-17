"""TRA-1, lot 4 bis « Commentaires sur un passage » : la règle de réancrage
(citation exacte, espaces tolérés ; contexte, puis la plus proche ; sinon « à
revoir », rien n'est réécrit, et le retour du texte le rend normal), le
contenu (note, « à vérifier », lien), les écritures, la sortie W3C et les
écrans (saisie au catalogage, lecture dans la liseuse).

Un item PF-1 d'une image dont la page a du texte.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from _helpers import make_item
from archives_tool.api.main import app
from archives_tool.api.services.annotations import serialiser_w3c
from archives_tool.api.services.commentaires import (
    CommentaireInvalide,
    FormulaireCommentaire,
    Passage,
    creer_commentaire,
    detacher_commentaire,
    localiser,
    modifier_commentaire,
    page_commentee,
    reancrer_commentaire,
    segmenter,
    CommentaireVue,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.texte_pages import (
    ecrire_texte_automatique,
    saisir_texte,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Fichier, PageFichier

TEXTE = (
    "LAS COMISIONES OBRERAS\n"
    "Cuando el señor De la Mata\n"
    "Gorostizaga se dispuso a ir al\n"
    "encuentro de Comisiones Obreras recibió una orden."
)
CATALOGAGE = "/item/PF-1/visionneuse?fonds=PF"
LISEUSE = "/lire/PF/PF-1?fichier=1"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "commentaires.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        f = Fichier(
            item_id=it.id,
            nom_fichier="PF-1_01.jpg",
            racine="scans",
            chemin_relatif="PF-1_01.jpg",
            ordre=1,
        )
        s.add(f)
        s.flush()
        s.add(PageFichier(fichier_id=f.id, numero=1, texte=TEXTE, texte_source="pdf"))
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


@pytest.fixture
def s(base: Path):
    with creer_session_factory(creer_engine(base))() as session:
        yield session


def _fichier(s: Session) -> Fichier:
    return s.scalar(select(Fichier))


def _version(s: Session) -> int:
    return s.scalar(select(PageFichier.version))


def _commenter(
    s: Session, citation: str, note: str = "une note", **contenu
) -> AnnotationRegion:
    debut = TEXTE.index(citation)
    return creer_commentaire(
        s,
        _fichier(s),
        1,
        debut,
        debut + len(citation),
        FormulaireCommentaire(note=note, **contenu),
        version_texte=_version(s),
        utilisateur="testeur",
    )


def _saisir(s: Session, texte: str) -> None:
    saisir_texte(s, _fichier(s), 1, texte, version_attendue=None, utilisateur="testeur")
    s.commit()


def _etat(s: Session, annotation_id: int) -> str:
    pc = page_commentee(s, _fichier(s).id, 1)
    return next(c.etat for c in pc.commentaires if c.id == annotation_id)


# --- la règle de localisation ------------------------------------------------------


def _passage(texte: str, citation: str, occurrence: int = 0) -> Passage:
    debut = -1
    for _ in range(occurrence + 1):
        debut = texte.index(citation, debut + 1)
    return Passage.du_texte(texte, debut, debut + len(citation))


def test_une_ligne_recollee_ne_perd_pas_le_passage() -> None:
    p = _passage(TEXTE, "De la Mata\nGorostizaga")
    neuf = TEXTE.replace("Mata\nGoro", "Mata Goro")
    debut, fin = localiser(p, neuf)
    assert neuf[debut:fin] == "De la Mata Gorostizaga"


def test_un_texte_decale_deplace_le_passage() -> None:
    p = _passage(TEXTE, "recibió una orden")
    neuf = "1ENEN\n" + TEXTE
    debut, fin = localiser(p, neuf)
    assert (debut, fin) == (p.start + 6, p.end + 6)


def test_plusieurs_occurrences_le_contexte_departage() -> None:
    """« Comisiones Obreras » deux fois : la seconde, par son contexte, même
    quand la première est plus proche de l'ancienne position."""
    texte = "Comisiones Obreras ; encuentro de Comisiones Obreras recibió"
    p = _passage(texte, "Comisiones Obreras", occurrence=1)
    neuf = "Comisiones Obreras. " + texte.replace("encuentro de ", "")
    debut, _ = localiser(p, neuf)
    # Celle qu'un « recibió » suit.
    assert neuf[debut:].startswith("Comisiones Obreras recibió")


def test_plusieurs_occurrences_sans_contexte_la_plus_proche() -> None:
    texte = "abc X abc Y abc"
    p = Passage(exact="abc", prefix="", suffix="", start=6, end=9)
    assert localiser(p, texte) == (6, 9)


def test_une_citation_changee_est_introuvable() -> None:
    p = _passage(TEXTE, "Comisiones Obreras recibió")
    assert localiser(p, TEXTE.replace("Obreras recibió", "Obreras recibe")) is None
    assert localiser(p, None) is None


def test_les_passages_se_chevauchent_dans_le_texte_lu() -> None:
    texte = "uno dos tres cuatro"
    a = CommentaireVue(1, 1, "uno dos", "", False, "", "ancre", None, None)
    b = CommentaireVue(2, 1, "dos tres", "", True, "", "ancre", None, None)
    segments = segmenter(
        texte, [(a, Passage.du_texte(texte, 0, 7)), (b, Passage.du_texte(texte, 4, 12))]
    )
    assert [(g.texte, g.commentaires, g.a_verifier) for g in segments] == [
        ("uno ", (1,), False),
        ("dos", (1, 2), True),
        (" tres", (2,), True),
        (" cuatro", (), False),
    ]
    assert "".join(g.texte for g in segments) == texte


# --- réancrage à l'enregistrement du texte ------------------------------------------


def test_saisir_le_texte_reancre_les_passages(s: Session) -> None:
    a = _commenter(s, "De la Mata\nGorostizaga")
    _saisir(s, "1ENEN\n" + TEXTE.replace("Mata\nGoro", "Mata Goro"))
    s.refresh(a)
    p = Passage.lire(a.selecteur)
    assert p.exact == "De la Mata Gorostizaga"
    assert _etat(s, a.id) == "ancre"


def test_un_passage_introuvable_est_a_revoir_sans_rien_reecrire(s: Session) -> None:
    a = _commenter(s, "Comisiones Obreras recibió")
    avant = a.selecteur
    _saisir(s, TEXTE.replace("Obreras recibió", "Obreras recibe"))
    s.refresh(a)
    assert a.selecteur == avant
    assert _etat(s, a.id) == "a_revoir"
    # Le retour du texte (Ctrl+Z) le rend normal, sans rien réécrire.
    _saisir(s, TEXTE)
    s.refresh(a)
    assert a.selecteur == avant
    assert _etat(s, a.id) == "ancre"


def test_une_passe_automatique_reancre_aussi(s: Session) -> None:
    a = _commenter(s, "recibió una orden")
    ecrire_texte_automatique(
        s,
        _fichier(s),
        1,
        "Página 13\n" + TEXTE,
        source="pdf",
        moteur=None,
        remplacer_machine=True,
    )
    s.commit()
    s.refresh(a)
    assert Passage.lire(a.selecteur).start == TEXTE.index("recibió") + len(
        "Página 13\n"
    )


# --- écritures ----------------------------------------------------------------------


def test_le_passage_perd_les_espaces_de_ses_bords(s: Session) -> None:
    debut = TEXTE.index("Cuando") - 1  # le saut de ligne d'avant
    a = creer_commentaire(
        s,
        _fichier(s),
        1,
        debut,
        debut + 12,
        FormulaireCommentaire(note="n"),
        version_texte=None,
        utilisateur="t",
    )
    assert Passage.lire(a.selecteur).exact == "Cuando el s"


@pytest.mark.parametrize(
    ("contenu", "champ"),
    [
        ({}, "note"),
        ({"note": "n", "lien": "javascript:alert(1)"}, "lien"),
        ({"note": "n", "lien": "www.idref.fr"}, "lien"),
    ],
)
def test_un_contenu_refuse(s: Session, contenu: dict, champ: str) -> None:
    with pytest.raises(CommentaireInvalide) as e:
        creer_commentaire(
            s,
            _fichier(s),
            1,
            0,
            3,
            FormulaireCommentaire(**contenu),
            version_texte=None,
            utilisateur="t",
        )
    assert champ in e.value.erreurs


def test_un_passage_vide_ou_un_texte_change_sont_refuses(s: Session) -> None:
    with pytest.raises(CommentaireInvalide):
        creer_commentaire(
            s,
            _fichier(s),
            1,
            22,
            23,
            FormulaireCommentaire(note="n"),
            version_texte=None,
            utilisateur="t",
        )
    with pytest.raises(ConflitVersion):
        creer_commentaire(
            s,
            _fichier(s),
            1,
            0,
            3,
            FormulaireCommentaire(note="n"),
            version_texte=_version(s) + 1,
            utilisateur="t",
        )


def test_le_contenu_en_corps_w3c(s: Session) -> None:
    """Une marque « à vérifier » est la motivation `questioning`, pas une
    étiquette (la fiche de l'item agrège les étiquettes)."""
    a = _commenter(
        s,
        "Cuando",
        note="Qui ?",
        a_verifier=True,
        lien="https://www.idref.fr/027000001",
    )
    assert a.motivation == "questioning"
    assert {b["purpose"] for b in a.corps} == {"commenting", "linking"}
    w3c = serialiser_w3c(a, base_url="http://h")
    fid = _fichier(s).id
    assert w3c["target"]["source"] == f"http://h/api/fichiers/{fid}/pages/1/texte"
    quote, position = w3c["target"]["selector"]
    assert quote == {
        "type": "TextQuoteSelector",
        "exact": "Cuando",
        "prefix": TEXTE[max(0, TEXTE.index("Cuando") - 32) : TEXTE.index("Cuando")],
        "suffix": TEXTE[TEXTE.index("Cuando") + 6 : TEXTE.index("Cuando") + 38],
    }
    assert position["type"] == "TextPositionSelector"


def test_modifier_sur_une_version_perimee_est_un_conflit(s: Session) -> None:
    a = _commenter(s, "Cuando")
    modifier_commentaire(
        s, a.id, FormulaireCommentaire(note="v2", version=a.version), utilisateur="t"
    )
    with pytest.raises(ConflitVersion):
        modifier_commentaire(
            s, a.id, FormulaireCommentaire(note="v3", version=1), utilisateur="t"
        )


def test_reancrer_puis_detacher(s: Session) -> None:
    a = _commenter(s, "Comisiones Obreras recibió")
    _saisir(s, TEXTE.replace("Obreras recibió", "Obreras recibe"))
    debut = TEXTE.index("Comisiones Obreras recibió")
    reancrer_commentaire(
        s,
        a.id,
        debut,
        debut + len("Comisiones Obreras recibe"),
        version_texte=_version(s),
        utilisateur="t",
    )
    assert _etat(s, a.id) == "ancre"
    detacher_commentaire(s, a.id, utilisateur="t")
    assert _etat(s, a.id) == "detache"
    # Il garde sa citation, et sort en W3C sur la page entière.
    assert page_commentee(s, _fichier(s).id, 1).commentaires[0].citation
    assert "selector" not in serialiser_w3c(a)["target"]


# --- API et écrans -----------------------------------------------------------------------


def _creer_web(client: TestClient, base: Path, citation: str, **champs) -> object:
    with creer_session_factory(creer_engine(base))() as s:
        fid, version = _fichier(s).id, _version(s)
    debut = TEXTE.index(citation)
    data = {"debut": debut, "fin": debut + len(citation), "version_texte": version}
    data.update(champs)
    return client.post(
        f"/item/PF-1/fichiers/{fid}/pages/1/commentaires?fonds=PF",
        data=data,
        headers=HTMX,
        follow_redirects=False,
    )


def test_commenter_depuis_le_catalogage_rend_la_page_commentee(base: Path) -> None:
    client = TestClient(app)
    r = _creer_web(
        client, base, "Comisiones Obreras recibió", note="Una nota", a_verifier="true"
    )
    assert r.status_code == 200
    assert re.search(
        r'<mark class="passage passage-a-verifier" data-commentaires="\d+">'
        r"Comisiones Obreras recibió</mark>",
        r.text,
    )
    assert "Una nota" in r.text and "à vérifier" in r.text
    # Le contenu textuel du bloc est le texte de la page, à l'identique.
    bloc = re.search(r"<div[^>]*data-texte-lu>(.*?)</div>", r.text, re.S).group(1)
    assert re.sub(r"<[^>]+>", "", bloc).replace("&#39;", "'") == TEXTE


def test_les_refus_sont_dits(base: Path) -> None:
    client = TestClient(app)
    r = _creer_web(client, base, "Cuando")  # ni note, ni lien, ni marque
    assert r.status_code == 422
    assert "Écrivez une note" in r.text
    assert (
        "data-commentaire-creer" in r.text
        and "data-commentaire-creer hidden" not in r.text
    )
    r = _creer_web(client, base, "Cuando", note="n", version_texte=99)
    assert r.status_code == 409
    assert "Le texte de la page a changé" in r.text


def test_sans_htmx_l_ecriture_revient_a_la_visionneuse(base: Path) -> None:
    with creer_session_factory(creer_engine(base))() as s:
        fid = _fichier(s).id
    r = TestClient(app).post(
        f"/item/PF-1/fichiers/{fid}/pages/1/commentaires?fonds=PF",
        data={"debut": 0, "fin": 3, "note": "n", "fichier_courant": 1},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("/item/PF-1/visionneuse?fonds=PF")


def test_le_catalogage_commente_la_liseuse_lit(base: Path) -> None:
    client = TestClient(app)
    _creer_web(client, base, "Cuando", note="Nota de lectura")
    catalogue = client.get(CATALOGAGE).text
    assert "data-edition" in catalogue and "data-commentaire-creer" in catalogue
    assert 'class="texte-edition"' in catalogue  # « Modifier le texte »
    assert 'name="texte"' in catalogue
    liseuse = client.get(LISEUSE).text
    assert '<mark class="passage"' in liseuse and "Nota de lectura" in liseuse
    assert "data-edition" not in liseuse and "data-commentaire-creer" not in liseuse
    assert "js/commentaires.js" in liseuse


def test_un_commentaire_d_un_autre_item_est_introuvable(base: Path) -> None:
    client = TestClient(app)
    _creer_web(client, base, "Cuando", note="n")
    with creer_session_factory(creer_engine(base))() as s:
        fonds = s.scalar(select(Fichier)).item.fonds
        autre = make_item(fonds, "PF-2")
        s.add(autre)
        s.commit()
        aid = s.scalar(select(AnnotationRegion.id))
    r = client.post(
        f"/item/PF-2/commentaires/{aid}/supprimer?fonds=PF", data={}, headers=HTMX
    )
    assert r.status_code == 404


def test_les_commentaires_restent_hors_d_annotorious(base: Path) -> None:
    client = TestClient(app)
    _creer_web(client, base, "Cuando", note="n")
    with creer_session_factory(creer_engine(base))() as s:
        fid = _fichier(s).id
        aid = s.scalar(select(AnnotationRegion.id))
    assert client.get(f"/api/fichiers/{fid}/annotations").json()["items"] == []
    # L'API JSON de modification les refuse ; leur texte source se lit.
    r = client.put(
        f"/api/annotations/{aid}",
        content=json.dumps(
            {
                "selecteur": "xywh=0,0,1,1",
                "corps": [{"type": "TextualBody", "value": "x"}],
            }
        ),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    texte = client.get(f"/api/fichiers/{fid}/pages/1/texte")
    assert texte.status_code == 200 and texte.text == TEXTE
