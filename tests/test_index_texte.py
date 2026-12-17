"""TRA-1, lot 2 ter « Suggestions depuis le texte » : lecture des lignes de
crédit (lettres espacées, plusieurs crédits et plusieurs noms par ligne),
rapprochement exact ou toléré et marqué, noms inconnus ignorés, créés ou
rattachés (variante), article et parties, signatures « por X » de noms
connus, lot annulable, relance sans doublon ; tolérances dans les imports ;
la page web, la lecture seule et la CLI.

Deux numéros de Por Favor fictifs : PF-1 (trois images) et PF-2 (deux images
et un PDF dont la page 3 n'a pas d'image), avec le texte de leurs pages.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from archives_tool.api.main import app
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_import import (
    ProfilIndex,
    Source,
    Verdict,
    appliquer,
    planifier,
)
from archives_tool.api.services.index_personnes import (
    TOLERANCE_ESPACES,
    TOLERANCE_ORDRE,
    IndexNoms,
    annuler_lot,
    cle_nom,
    creer_personne,
    rapprocher_tolerant,
)
from archives_tool.api.services.index_pieces import (
    SaisieParticipation,
    ajouter_participation,
)
from archives_tool.api.services.index_texte import (
    AMBIGU,
    DEJA,
    INCONNU,
    NOUVELLE,
    Decision,
    LecteurCredits,
    ProfilTexte,
    appliquer_texte,
    decisions_depuis_formulaire,
    planifier_texte,
)
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.texte_extraction import AccesBinaires
from archives_tool.cli import app as cli
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import (
    Base,
    Emplacement,
    Fichier,
    Item,
    LotIndex,
    Participation,
    Personne,
    Piece,
    VariantePersonne,
)
from archives_tool.models.page_fichier import PageFichier

runner = CliRunner()

TEXTES = {
    ("PF-1", "PF-1_01.jpg", 1): (
        "Textos: Manolo V el Empecinado. DIBUJOS: Jaime Perich.\n"
        "Un texto corriente, sin créditos: nada que leer"
    ),
    ("PF-1", "PF-1_02.jpg", 1): (
        "Y EL PODER (Dibujos: O S K I)\n"
        "Fotos: fue grabada en el interior de un portal\n"
        "por Juan Marsé."
    ),
    ("PF-1", "PF-1_03.jpg", 1): "T E X TO S : Simplemente Arias. D IB U JO S : CESC",
    ("PF-2", "PF-2_01.jpg", 1): "Texto y dibujo: F. Bellmunt\npor Desconocido Total",
    ("PF-2", "PF-2_02.jpg", 1): "Fotos: Jordi Socías",
    ("PF-2", "PF-2.pdf", 3): "Ilustración: KIM",
}


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "t.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        fichiers: dict[str, Fichier] = {}
        for cote, date, noms in (
            ("PF-1", "1975-01-01", ["PF-1_01.jpg", "PF-1_02.jpg", "PF-1_03.jpg"]),
            ("PF-2", "1976-01-01", ["PF-2_01.jpg", "PF-2_02.jpg", "PF-2.pdf"]),
        ):
            it = creer_item(
                s, FormulaireItem(cote=cote, titre=f"N° {cote}", fonds_id=f.id)
            )
            it.date = date
            for ordre, nom in enumerate(noms, 1):
                fichier = Fichier(
                    item_id=it.id,
                    nom_fichier=nom,
                    racine="scans",
                    chemin_relatif=nom,
                    ordre=ordre,
                    role="document" if nom.endswith(".pdf") else "page",
                )
                s.add(fichier)
                fichiers[nom] = fichier
            s.flush()
        for (_cote, nom, page), texte in TEXTES.items():
            s.add(PageFichier(fichier_id=fichiers[nom].id, numero=page, texte=texte))
        for forme in ("Perich, Jaime", "Oski", "Marsé, Juan", "Bellmunt", "Kim"):
            creer_personne(s, forme)
        pf1 = s.scalar(select(Item).where(Item.cote == "PF-1"))
        ajouter_participation(
            s,
            pf1,
            SaisieParticipation(
                nom="Cesc",
                role="Dessin",
                type_piece="Dessin",
                fichier_id=fichiers["PF-1_03.jpg"].id,
            ),
        )
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"utilisateur": "testeur"}), encoding="utf-8")
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _session(db: Path) -> Session:
    return creer_session_factory(creer_engine(db))()


def _items(s: Session) -> list[Item]:
    return list(s.scalars(select(Item).order_by(Item.cote)))


def _compte(s: Session, modele: type) -> int:
    return s.scalar(select(func.count()).select_from(modele))


def _noms(plan) -> dict[str, tuple[str, str | None]]:  # noqa: ANN001
    return {
        n.forme: (n.statut, n.tolerance)
        for lg in plan.lignes
        for c in lg.credits
        for n in c.noms
    }


# --- lecture des crédits ---------------------------------------------------------


@pytest.mark.parametrize(
    ("ligne", "attendu"),
    [
        (
            "Textos: Manolo V el Empecinado. DIBUJOS: Jaime Perich.",
            [
                (("Texte",), ("Manolo V el Empecinado",)),
                (("Dessin",), ("Jaime Perich",)),
            ],
        ),
        (
            "T E X TO S : Enrique Arias Vega. D IB U J O S : Ja im e Perich",
            [(("Texte",), ("Enrique Arias Vega",)), (("Dessin",), ("Ja im e Perich",))],
        ),
        ("Y EL PODER (Dibujos: EL PERICH)", [(("Dessin",), ("EL PERICH",))]),
        (
            "Textos: V . Montalbán y J. Ram oneda Dibujos: Jaime Perich",
            [
                (("Texte",), ("V . Montalbán", "J. Ram oneda")),
                (("Dessin",), ("Jaime Perich",)),
            ],
        ),
        ("Texto y dibujo: F. BELLMUNT", [(("Texte", "Dessin"), ("F. BELLMUNT",))]),
        ("(DIBUJOS: TOM) 29", [(("Dessin",), ("TOM",))]),
        ("Ilustraciones: CESC/TEX", [(("Dessin",), ("CESC", "TEX"))]),
        ("Un texto corriente: nada que leer", []),
    ],
)
def test_les_credits_d_une_ligne(ligne: str, attendu: list) -> None:
    lus = LecteurCredits(ProfilTexte()).credits(ligne)
    assert [(c.roles, c.noms) for c in lus] == attendu


def test_un_morceau_de_phrase_est_ecarte_et_dit_pourquoi() -> None:
    (credit,) = LecteurCredits(ProfilTexte()).credits(
        "Fotos: fue grabada en el interior de un portal"
    )
    assert credit.noms == ()
    assert credit.rejets == (
        ("fue grabada en el interior de un portal", "commence par une minuscule"),
    )


def test_les_signatures() -> None:
    lecteur = LecteurCredits(ProfilTexte())
    assert lecteur.signature("por Juan Marsé.") == "Juan Marsé"
    assert lecteur.signature("Por Antonio A L V A R E Z -S O L IS") == (
        "Antonio A L V A R E Z -S O L IS"
    )
    assert lecteur.signature("por eso se ha enfadado el señor Fraga") is None
    assert lecteur.signature("Antonio Álvarez Solís") is None


def test_un_profil_lit_ses_propres_motifs() -> None:
    profil = ProfilTexte(motifs={"Letra y santos": "Texte"})
    (credit,) = LecteurCredits(profil).credits("Letra y santos: Tom")
    assert credit.roles == ("Texte",) and credit.noms == ("Tom",)
    assert LecteurCredits(profil).credits("Dibujos: Cesc") == []


# --- rapprochement toléré ----------------------------------------------------------


def test_le_rapprochement_tolere_est_marque_et_jamais_ambigu(session: Session) -> None:
    perich = creer_personne(session, "Perich, Jaime")
    oski = creer_personne(session, "Oski")
    creer_personne(session, "Bellmunt")
    index = IndexNoms.construire(session)
    r = rapprocher_tolerant(session, "Jaime Perich", index)
    assert (r.personne, r.tolerance) == (perich, TOLERANCE_ORDRE)
    r = rapprocher_tolerant(session, "O S K I", index)
    assert (r.personne, r.tolerance) == (oski, TOLERANCE_ESPACES)
    exact = rapprocher_tolerant(session, "perich, jaime", index)
    assert exact.personne == perich and exact.tolerance is None
    # Les initiales comptent : « F. Bellmunt » n'est pas « Bellmunt ».
    assert rapprocher_tolerant(session, "F. Bellmunt", index).personne is None
    # « Ana, Torres » désigne bien « Ana Torres » (ponctuation ignorée)…
    creer_personne(session, "Ana Torres")
    r = rapprocher_tolerant(session, "Ana, Torres", IndexNoms.construire(session))
    assert r.personne.forme_retenue == "Ana Torres"
    # … mais deux personnes sous la même clé tolérée : aucune n'est désignée.
    creer_personne(session, "Anat Orres")
    deux = rapprocher_tolerant(
        session, "A N A T O R R E S", IndexNoms.construire(session)
    )
    assert deux.personne is None


# --- aperçu et écriture ---------------------------------------------------------------


def test_l_apercu_dit_ce_qui_serait_ecrit(base: Path) -> None:
    with _session(base) as s:
        plan = planifier_texte(s, ProfilTexte(), _items(s))
        assert _noms(plan) == {
            "Manolo V el Empecinado": (INCONNU, None),
            "Jaime Perich": (NOUVELLE, TOLERANCE_ORDRE),
            "O S K I": (NOUVELLE, TOLERANCE_ESPACES),
            "Juan Marsé": (NOUVELLE, TOLERANCE_ORDRE),
            "Simplemente Arias": (INCONNU, None),
            "CESC": (DEJA, None),
            "F. Bellmunt": (INCONNU, None),
            "Jordi Socías": (INCONNU, None),
            "KIM": (NOUVELLE, None),
        }
        assert (plan.nombre(NOUVELLE), plan.nombre(DEJA), plan.nombre(INCONNU)) == (
            4,
            1,
            4,
        )
        assert plan.nombre(AMBIGU) == 0 and plan.rejets == 1
        # « por Desconocido Total » : signature d'un nom inconnu, ignorée.
        assert plan.signatures_ignorees == 1
        assert [lg.signature for lg in plan.lignes].count(True) == 1
        assert set(plan.inconnus) == {
            cle_nom(n)
            for n in (
                "Manolo V el Empecinado",
                "Simplemente Arias",
                "F. Bellmunt",
                "Jordi Socías",
            )
        }
        principal = next(lg for lg in plan.lignes if "Manolo" in lg.texte)
        assert [c.principal for c in principal.credits] == [True, False]
        # Rien n'est écrit.
        assert _compte(s, LotIndex) == 0 and _compte(s, Piece) == 1


def test_ecrire_puis_relancer_puis_annuler(base: Path) -> None:
    with _session(base) as s:
        avant = [
            _compte(s, m) for m in (Piece, Participation, Personne, VariantePersonne)
        ]
        decisions = {
            cle_nom("Manolo V el Empecinado"): Decision("creer"),
            cle_nom("F. Bellmunt"): Decision("rattacher", "Bellmunt"),
        }
        plan = planifier_texte(s, ProfilTexte(), _items(s), decisions)
        assert plan.nombre(NOUVELLE) == 6
        bilan = appliquer_texte(s, plan, source="essai", utilisateur="t")
        s.commit()
        assert (
            bilan.pieces,
            bilan.participations,
            bilan.personnes,
            bilan.variantes,
        ) == (
            6,
            7,
            1,
            4,  # Jaime Perich, O S K I, Juan Marsé (tolérés), F. Bellmunt (rattaché)
        )
        dessin = s.scalar(
            select(Piece)
            .join(Participation)
            .join(Personne)
            .where(Personne.forme_retenue == "Perich, Jaime")
        )
        article = dessin.partie_de
        assert article is not None and article.type == "article"
        assert [p.personne.forme_retenue for p in article.participations] == [
            "Manolo V el Empecinado"
        ]
        bellmunt = s.scalar(
            select(Personne).where(Personne.forme_retenue == "Bellmunt")
        )
        assert {(v.forme, v.genre) for v in bellmunt.variantes} == {
            ("F. Bellmunt", "signature")
        }
        assert sorted(p.role for p in bellmunt.participations) == ["dessin", "texte"]
        perich = s.scalar(
            select(Personne).where(Personne.forme_retenue == "Perich, Jaime")
        )
        assert {(v.forme, v.genre) for v in perich.variantes} == {
            ("Jaime Perich", "graphie")
        }
        # La page 3 du PDF, sans image : l'emplacement est sur le PDF, page 3.
        kim = s.scalar(
            select(Emplacement)
            .join(Participation, Participation.piece_id == Emplacement.piece_id)
            .join(Personne)
            .where(Personne.forme_retenue == "Kim")
        )
        assert (kim.fichier.nom_fichier, kim.page) == ("PF-2.pdf", 3)

        relance = planifier_texte(s, ProfilTexte(), _items(s))
        assert not relance.a_ecrire and relance.nombre(DEJA) == 7
        assert relance.nombre(INCONNU) == 2

        retrait = annuler_lot(s, s.get(LotIndex, bilan.lot.id), utilisateur="t")
        s.commit()
        assert retrait.retires == {
            "pièces": 6,
            "participations": 7,
            "variantes": 4,
            "personnes": 1,
        }
        apres = [
            _compte(s, m) for m in (Piece, Participation, Personne, VariantePersonne)
        ]
        assert apres == avant


def test_un_rattachement_a_une_personne_inconnue_est_refuse(base: Path) -> None:
    with _session(base) as s:
        plan = planifier_texte(
            s,
            ProfilTexte(),
            _items(s),
            {cle_nom("Jordi Socías"): Decision("rattacher", "Personne Absente")},
        )
        inconnu = plan.inconnus[cle_nom("Jordi Socías")]
        assert "aucune personne" in inconnu.erreur
        assert _noms(plan)["Jordi Socías"] == (INCONNU, None)


def test_sans_signatures_les_por_ne_sont_pas_lus(base: Path) -> None:
    with _session(base) as s:
        plan = planifier_texte(s, ProfilTexte(signatures=False), _items(s))
        assert "Juan Marsé" not in _noms(plan)


def test_les_decisions_du_formulaire() -> None:
    valeurs = {
        "nom-1": "manolo",
        "decision-1": "creer",
        "nom-2": "el perich",
        "decision-2": "rattacher",
        "cible-2": " Perich, Jaime ",
        "nom-3": "x",
        "decision-3": "pirater",
    }
    assert decisions_depuis_formulaire(valeurs) == {
        "manolo": Decision("creer", ""),
        "el perich": Decision("rattacher", "Perich, Jaime"),
    }


# --- tolérances dans les imports ------------------------------------------------------


def test_un_import_rapproche_par_tolerance_et_garde_la_forme_lue(
    base: Path, tmp_path: Path
) -> None:
    chemin = tmp_path / "ours.json"
    chemin.write_text(
        json.dumps(
            {"Contributeur": ["Colaboradores : Jaime Perich"]}, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    with _session(base) as s:
        item = _items(s)[0]
        profil = ProfilIndex(forme="ours", roles={"Colaboradores": "Collaboration"})
        source = Source(nom="ours.json", item=item, chemin=chemin)
        plan = planifier(s, profil, [source], AccesBinaires())
        (ligne,) = plan.lignes
        (nom,) = ligne.noms
        assert nom.personne.forme_retenue == "Perich, Jaime"
        assert nom.tolerance == TOLERANCE_ORDRE and plan.tolerees == 1
        bilan = appliquer(s, plan, source="essai")
        s.commit()
        assert (bilan.personnes, bilan.variantes) == (0, 1)
        relance = planifier(s, profil, [source], AccesBinaires())
        assert relance.nombre(Verdict.NOUVELLE) == 0
        assert relance.lignes[0].noms[0].tolerance is None  # désormais exact


# --- web ------------------------------------------------------------------------------


def test_web_apercu_decisions_puis_ecriture(base: Path) -> None:
    client = TestClient(app)
    r = client.get("/index/texte?fonds=PF")
    assert r.status_code == 200
    assert 'id="noms-inconnus"' in r.text and "Manolo V el Empecinado" in r.text
    assert 'data-tolerance="ordre des mots"' in r.text
    assert "Écrire 4 participation(s)" in r.text
    assert 'href="/lire/PF/PF-1?fichier=1' in r.text
    with _session(base) as s:
        assert _compte(s, LotIndex) == 0
        cle = cle_nom("Manolo V el Empecinado")
    donnees = {
        "motifs": "Textos = Texte\nDibujos = Dessin",
        "signatures": "1",
        "certitude": "attribuee",
        "nom-1": cle,
        "decision-1": "creer",
    }
    apercu = client.post("/index/texte?fonds=PF", data={**donnees, "action": "apercu"})
    assert apercu.status_code == 200 and "personne à créer" in apercu.text
    with _session(base) as s:
        assert _compte(s, LotIndex) == 0
    ecrit = client.post("/index/texte?fonds=PF", data={**donnees, "action": "ecrire"})
    assert ecrit.status_code == 200 and 'id="bilan-texte"' in ecrit.text
    with _session(base) as s:
        lot = s.scalar(select(LotIndex))
        assert (
            lot.forme == "texte"
            and lot.source == "Texte des pages : le fonds Por Favor"
        )
        assert s.scalar(
            select(Personne).where(Personne.forme_retenue == "Manolo V el Empecinado")
        )
    assert "/index/lots/" in ecrit.text


def test_web_un_item_et_les_liens(base: Path) -> None:
    client = TestClient(app)
    r = client.get("/index/texte?fonds=PF&item=PF-2")
    assert r.status_code == 200 and "Jordi Socías" in r.text and "Manolo" not in r.text
    assert "← Index de l" in r.text
    assert (
        'href="/index/texte?fonds=PF&amp;item=PF-1"'
        in client.get("/item/PF-1/index?fonds=PF").text
    )
    assert 'id="lien-suggestions-texte"' in client.get("/personnes?fonds=PF").text
    assert 'id="lien-suggestions-texte"' not in client.get("/personnes").text
    assert client.get("/index/texte").status_code == 400
    assert client.get("/index/texte?fonds=ZZ").status_code == 404


def test_web_lecture_seule(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "ro.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "t", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))
    client = TestClient(app)
    r = client.get("/index/texte?fonds=PF")
    assert r.status_code == 200 and 'value="ecrire"' not in r.text
    assert 'name="decision-1"' not in r.text
    assert (
        client.post("/index/texte?fonds=PF", data={"action": "ecrire"}).status_code
        == 423
    )
    with _session(base) as s:
        assert _compte(s, LotIndex) == 0


# --- CLI ------------------------------------------------------------------------------


def _cli(base: Path, *args: str):  # noqa: ANN202
    config = Path(base).parent / "config.yaml"
    return runner.invoke(cli, [*args, "--db-path", str(base), "--config", str(config)])


def test_la_cli_simule_puis_ecrit(base: Path) -> None:
    r = _cli(base, "index", "suggerer", "--fonds", "PF")
    assert r.exit_code == 0, r.output
    assert "4 à écrire, 1 déjà dans l'index, 4 nom(s) inconnu(s)" in r.output
    assert "inconnu : « Manolo V el Empecinado » × 1" in r.output
    assert "Simulation" in r.output
    with _session(base) as s:
        assert _compte(s, LotIndex) == 0
    r = _cli(base, "index", "suggerer", "--fonds", "PF", "--no-dry-run")
    assert r.exit_code == 0, r.output
    assert "Écrit : 4 pièce(s), 4 participation(s), 3 variante(s)." in r.output
    assert _cli(base, "index", "suggerer").exit_code == 2


def test_la_cli_lit_un_profil(base: Path, tmp_path: Path) -> None:
    profil = tmp_path / "texte.yaml"
    profil.write_text(
        "forme: texte\nmotifs:\n  Fotos: Photographie\n", encoding="utf-8"
    )
    r = _cli(base, "index", "suggerer", "--fonds", "PF", "-p", str(profil))
    assert r.exit_code == 0, r.output
    assert "« Jordi Socías »" in r.output and "Manolo" not in r.output
    mauvais = tmp_path / "faux.yaml"
    mauvais.write_text("forme: texte\nmotif: {}\n", encoding="utf-8")
    assert (
        _cli(base, "index", "suggerer", "--fonds", "PF", "-p", str(mauvais)).exit_code
        == 2
    )
