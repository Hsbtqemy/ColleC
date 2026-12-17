"""Tests du lecteur de tableur."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from archives_tool.importers.lecteur_tableur import (
    LectureTableurErreur,
    analyser_colonnes_tableur,
    lire_entetes_tableur,
    lire_tableur,
)
from archives_tool.profils import charger_profil

FIXTURES = Path(__file__).parent / "fixtures" / "profils"


def _charger(cas: str):
    chemin = FIXTURES / cas / "profil.yaml"
    return charger_profil(chemin), chemin


def test_lecture_cas_item_simple() -> None:
    profil, chemin = _charger("cas_item_simple")
    lignes = lire_tableur(profil, chemin)
    assert len(lignes) == 5
    assert lignes[0]["Cote"] == "HK-1960-01"
    assert lignes[0]["Numero"] == "1"
    # Valeur "none" de la liste valeurs_nulles → None.
    assert lignes[1]["Notes"] is None
    # Valeur "n/a" aussi.
    assert lignes[2]["Notes"] is None
    # Cellule vide (CSV sans valeur) → None.
    assert lignes[0]["Notes"] is None


def test_lecture_cas_fichier_groupe() -> None:
    profil, chemin = _charger("cas_fichier_groupe")
    lignes = lire_tableur(profil, chemin)
    assert len(lignes) == 3
    assert lignes[0]["cote_item"] == "PF-001"
    assert lignes[0]["doi_item"].startswith("10.34847/nkl")


def test_lecture_cas_hierarchie_cote() -> None:
    profil, chemin = _charger("cas_hierarchie_cote")
    lignes = lire_tableur(profil, chemin)
    assert len(lignes) == 4
    # Date incertaine préservée en l'état (pas d'inférence).
    assert lignes[2]["Date"] == "vers 1924"


def test_lecture_cas_uri_dc() -> None:
    profil, chemin = _charger("cas_uri_dc")
    lignes = lire_tableur(profil, chemin)
    assert len(lignes) == 2
    # Colonnes nommées par URI, accessibles tels quels.
    assert lignes[0]["http://purl.org/dc/terms/title"] == "Étude café"
    # Cellule vide ("" est dans valeurs_nulles) → None.
    assert lignes[1]["sujet 2_fr"] is None
    assert lignes[1]["creator_2"] is None


def test_accents_nfc(tmp_path: Path) -> None:
    # On écrit un CSV avec un titre en NFD et on vérifie que la
    # lecture renvoie du NFC.
    nfd = unicodedata.normalize("NFD", "café")
    csv = tmp_path / "t.csv"
    csv.write_text(f"Cote;Titre\nX1;{nfd}\n", encoding="utf-8")
    yml = tmp_path / "p.yaml"
    yml.write_text(
        """
version_profil: 2
fonds:
  cote: "X"
  titre: "Test NFC"
tableur:
  chemin: "t.csv"
  separateur_csv: ";"
mapping:
  cote: "Cote"
""",
        encoding="utf-8",
    )
    profil = charger_profil(yml)
    lignes = lire_tableur(profil, yml)
    assert lignes[0]["Titre"] == "café"
    assert unicodedata.is_normalized("NFC", lignes[0]["Titre"])


def test_fichier_inexistant(tmp_path: Path) -> None:
    yml = tmp_path / "p.yaml"
    yml.write_text(
        """
version_profil: 2
fonds:
  cote: "X"
  titre: "Fichier absent"
tableur:
  chemin: "n_existe_pas.csv"
mapping:
  cote: "Cote"
""",
        encoding="utf-8",
    )
    profil = charger_profil(yml)
    with pytest.raises(LectureTableurErreur, match="introuvable"):
        lire_tableur(profil, yml)


def test_extension_non_supportee(tmp_path: Path) -> None:
    txt = tmp_path / "t.txt"
    txt.write_text("x", encoding="utf-8")
    yml = tmp_path / "p.yaml"
    yml.write_text(
        """
version_profil: 2
fonds:
  cote: "X"
  titre: "Mauvais format"
tableur:
  chemin: "t.txt"
mapping:
  cote: "Cote"
""",
        encoding="utf-8",
    )
    profil = charger_profil(yml)
    with pytest.raises(LectureTableurErreur, match="Extension"):
        lire_tableur(profil, yml)


# ---------------------------------------------------------------------------
# lire_entetes_tableur — lecture des seules colonnes (assistant import web)
# ---------------------------------------------------------------------------


def test_entetes_csv(tmp_path: Path) -> None:
    csv = tmp_path / "inv.csv"
    csv.write_text("Cote;Titre;Date\nHK-1;Numero 1;1960\n", encoding="utf-8")
    assert lire_entetes_tableur(csv) == ["Cote", "Titre", "Date"]


def test_entetes_strip_les_espaces(tmp_path: Path) -> None:
    """Les espaces parasites en bordure d'en-tête sont retirés."""
    csv = tmp_path / "inv.csv"
    csv.write_text(" Cote ;  Titre\nx;y\n", encoding="utf-8")
    assert lire_entetes_tableur(csv) == ["Cote", "Titre"]


def test_entetes_csv_cp1252_fallback(tmp_path: Path) -> None:
    """Un CSV encodé CP1252 (tableur ancien) est lu malgré l'échec UTF-8."""
    csv = tmp_path / "vieux.csv"
    csv.write_bytes("Côte;Éditeur\nx;y\n".encode("cp1252"))
    assert lire_entetes_tableur(csv) == ["Côte", "Éditeur"]


def test_entetes_extension_inconnue(tmp_path: Path) -> None:
    fichier = tmp_path / "notes.txt"
    fichier.write_text("rien", encoding="utf-8")
    with pytest.raises(LectureTableurErreur, match="Extension"):
        lire_entetes_tableur(fichier)


def test_entetes_fichier_absent(tmp_path: Path) -> None:
    with pytest.raises(LectureTableurErreur, match="introuvable"):
        lire_entetes_tableur(tmp_path / "n_existe_pas.csv")


# ---------------------------------------------------------------------------
# analyser_colonnes_tableur — statistiques d'échantillonnage (V0.9.2-import #2)
# ---------------------------------------------------------------------------


def test_analyse_colonnes_stats_de_base(tmp_path: Path) -> None:
    csv = tmp_path / "t.csv"
    csv.write_text(
        "Cote;Numero;Titre\n"
        "HK-1;1;Premier\n"
        "HK-2;2;Deuxieme\n"
        "HK-3;3;Troisieme\n"
        "HK-4;1;Quatrieme\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    assert set(stats.keys()) == {"Cote", "Numero", "Titre"}
    assert stats["Cote"]["total"] == 4
    assert stats["Cote"]["remplies"] == 4
    assert stats["Cote"]["uniques"] == 4
    assert stats["Cote"]["exemples"] == ["HK-1", "HK-2", "HK-3"]
    # Numero : "1" apparaît 2 fois, c'est la valeur la plus fréquente.
    assert stats["Numero"]["valeur_frequente"] == "1"
    assert stats["Numero"]["uniques"] == 3


def test_analyse_colonnes_sentinelles_nulles_ignorees(tmp_path: Path) -> None:
    csv = tmp_path / "t.csv"
    csv.write_text(
        "Cote;Notes\nHK-1;none\nHK-2;n/a\nHK-3;\nHK-4;NaN\nHK-5;reel\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    # "none", "n/a", cellule vide, "NaN" → tous nulls, seule "reel" reste.
    assert stats["Notes"]["remplies"] == 1
    assert stats["Notes"]["exemples"] == ["reel"]
    assert stats["Notes"]["valeur_frequente"] == "reel"


def test_analyse_colonnes_exemples_distincts_premiers(tmp_path: Path) -> None:
    """Les exemples sont les 3 premières valeurs distinctes — pas les
    3 premières lignes (les doublons consécutifs sont sautés)."""
    csv = tmp_path / "t.csv"
    csv.write_text(
        "Cote;Type\n"
        "HK-1;article\n"
        "HK-2;article\n"
        "HK-3;dessin\n"
        "HK-4;article\n"
        "HK-5;photo\n"
        "HK-6;couv\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    assert stats["Type"]["exemples"] == ["article", "dessin", "photo"]


def test_analyse_colonnes_colonne_vide_filtree(tmp_path: Path) -> None:
    """#2 V0.9.2-import : une colonne 100 % vide (0 cellules remplies)
    est filtrée du résultat. Sans ce filtre, mode simple la promouvait
    en `metadonnees.<slug>` libre et la page item affichait
    « Unnamed 15: non renseigné » — bruit visuel pour 0 valeur utile.

    La colonne `Cote` reste, et seules les colonnes ayant au moins
    une valeur non-nulle apparaissent."""
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;Vide;Une\nHK-1;;X\nHK-2;;\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert "Vide" not in stats
    assert "Cote" in stats
    assert "Une" in stats
    assert stats["Une"]["remplies"] == 1


def test_analyse_colonnes_normalisation_nfc(tmp_path: Path) -> None:
    """Les valeurs sont normalisées NFC avant calcul des stats : un même
    mot écrit en NFD et NFC doit compter pour une seule valeur unique."""
    nfd = unicodedata.normalize("NFD", "café")
    nfc = unicodedata.normalize("NFC", "café")
    csv = tmp_path / "t.csv"
    csv.write_text(f"Cote;Titre\nHK-1;{nfd}\nHK-2;{nfc}\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Titre"]["uniques"] == 1


def test_analyse_colonnes_extension_inconnue(tmp_path: Path) -> None:
    fichier = tmp_path / "x.txt"
    fichier.write_text("rien", encoding="utf-8")
    with pytest.raises(LectureTableurErreur, match="Extension"):
        analyser_colonnes_tableur(fichier)


def test_analyse_colonnes_fichier_absent(tmp_path: Path) -> None:
    with pytest.raises(LectureTableurErreur, match="introuvable"):
        analyser_colonnes_tableur(tmp_path / "n_existe_pas.csv")


# ---------------------------------------------------------------------------
# Classification par-item / par-fichier (V0.9.2-import #1)
# ---------------------------------------------------------------------------


def test_classif_cote_identifiee_par_nom(tmp_path: Path) -> None:
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;Titre\nHK-1;A\nHK-2;B\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Cote"]["classif"] == "cote"


def test_classif_cote_fallback_unicite(tmp_path: Path) -> None:
    """Aucune colonne nommée 'cote' — fallback : la première colonne
    100% unique est désignée cote."""
    csv = tmp_path / "t.csv"
    csv.write_text(
        "identifiant;titre\nHK-1;A\nHK-2;B\nHK-3;C\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    assert stats["identifiant"]["classif"] == "cote"
    # `titre` non unique au global mais 1 valeur par cote → par-item.
    assert stats["titre"]["classif"] == "par-item"


def test_classif_par_item_majorite_stable(tmp_path: Path) -> None:
    """≥90% des cotes ont une seule valeur dans la colonne → par-item.
    Ici : 5 cotes × 3 fichiers ; titre identique par cote."""
    lignes = ["Cote;Titre"]
    for i in range(1, 6):
        for _ in range(3):
            lignes.append(f"HK-{i};Numero {i}")
    csv = tmp_path / "t.csv"
    csv.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Titre"]["classif"] == "par-item"


def test_classif_par_fichier_majorite_varie(tmp_path: Path) -> None:
    """>50% des cotes ont plusieurs valeurs distinctes → par-fichier.
    Ici : numéro de page varie au sein de chaque cote."""
    lignes = ["Cote;Page"]
    for i in range(1, 6):
        for p in range(1, 4):
            lignes.append(f"HK-{i};{p}")
    csv = tmp_path / "t.csv"
    csv.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Page"]["classif"] == "par-fichier"


def test_classif_indetermine_si_pas_de_cote(tmp_path: Path) -> None:
    """Aucune colonne nommée cote ET aucune colonne 100% unique —
    impossible de classer les autres colonnes."""
    csv = tmp_path / "t.csv"
    csv.write_text("a;b\nx;1\nx;1\nx;2\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    # `a` n'est pas 100% unique (x,x,x), `b` non plus (1,1,2). Pas de cote.
    assert stats["a"]["classif"] == "indetermine"
    assert stats["b"]["classif"] == "indetermine"


def test_classif_indetermine_si_colonne_vide(tmp_path: Path) -> None:
    """Une colonne entièrement vide est filtrée du résultat
    (#2 V0.9.2-import) — pas besoin de la classifier. La colonne
    Cote reste."""
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;Vide\nHK-1;\nHK-2;\nHK-3;\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Cote"]["classif"] == "cote"
    assert "Vide" not in stats


def test_classif_melange_si_partage(tmp_path: Path) -> None:
    """Mélange : la moitié des cotes a 1 valeur, l'autre moitié a 2
    valeurs — ni au-dessus du seuil par-item ni au-dessus du
    par-fichier."""
    # 4 cotes : 2 à valeur unique, 2 à valeurs multiples → 50% / 50%.
    lignes = [
        "Cote;X",
        "HK-1;a",
        "HK-1;a",
        "HK-2;b",
        "HK-2;b",
        "HK-3;c",
        "HK-3;d",
        "HK-4;e",
        "HK-4;f",
    ]
    csv = tmp_path / "t.csv"
    csv.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    # 50% à 1 valeur, 50% à plusieurs : ni >=90% par-item, ni >50% par-fichier.
    assert stats["X"]["classif"] == "melange"


def test_classif_seuil_par_item_strict(tmp_path: Path) -> None:
    """Le seuil par-item est `>=90%`. À 9/10 cotes stables, on classe
    bien par-item (et non melange)."""
    lignes = ["Cote;Titre"]
    # 9 cotes avec 1 seule valeur, 1 cote avec 2 valeurs distinctes.
    for i in range(1, 10):
        lignes.append(f"HK-{i};Numero {i}")
        lignes.append(f"HK-{i};Numero {i}")
    lignes.append("HK-10;Numero 10")
    lignes.append("HK-10;Variante 10")
    csv = tmp_path / "t.csv"
    csv.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    assert stats["Titre"]["classif"] == "par-item"


def test_classif_fallback_cote_ignore_urls_nakala(tmp_path: Path) -> None:
    """Test d'usage PF (2026-05-23) — `data_url` est 100 % unique sur un
    export Nakala (1 URL par scan), placée APRÈS la vraie cote dans le
    tableur. Sans cette exclusion, le fallback prenait `data_url` pour
    cote (vraie cote dupliquée sur tous les scans, donc pas 100 % unique
    au global) → toutes les classifs faussement par-item → mode simple
    ne promouvait rien."""
    lignes = ["cote_item;titre;data_url;preview_url;thumb"]
    for i in range(1, 4):
        for s in range(1, 4):
            lignes.append(
                f"PF-{i};Num {i};"
                f"https://api.nakala.fr/data/x/{i}_{s};"
                f"https://api.nakala.fr/embed/x/{i}_{s};"
                f"https://api.nakala.fr/iiif/x/{i}_{s}"
            )
    csv = tmp_path / "t.csv"
    csv.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    stats = analyser_colonnes_tableur(csv)
    # `cote_item` matche le pattern strict — c'est lui la cote.
    assert stats["cote_item"]["classif"] == "cote"
    # Les URLs Nakala sont par-fichier (varient au sein de chaque cote).
    assert stats["data_url"]["classif"] == "par-fichier"
    assert stats["preview_url"]["classif"] == "par-fichier"
    assert stats["thumb"]["classif"] == "par-fichier"


def test_classif_fallback_cote_ignore_filename(tmp_path: Path) -> None:
    """Si `filename` (typiquement 100 % unique) précède la vraie cote
    et qu'aucune colonne ne porte un nom canonique de cote, le fallback
    doit sauter `filename` plutôt que de le prendre pour cote — sinon
    une mauvaise colonne cote casse toutes les classifs en aval."""
    csv = tmp_path / "t.csv"
    csv.write_text(
        "filename;identifiant;titre\n"
        "scan_001.tif;HK-1;Numero 1\n"
        "scan_002.tif;HK-2;Numero 2\n"
        "scan_003.tif;HK-3;Numero 3\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    # `identifiant` doit gagner comme cote (filename est exclu du fallback).
    assert stats["identifiant"]["classif"] == "cote"
    # `filename` reste classé, mais pas en tant que cote.
    assert stats["filename"]["classif"] != "cote"


def test_classif_sentinelles_ignorees_dans_groupby(tmp_path: Path) -> None:
    """Les sentinelles (`none`, `n/a`, NaN, ...) ne doivent pas compter
    comme valeurs distinctes au sein d'une cote : sinon une colonne
    par-item avec des trous serait classée par-fichier."""
    csv = tmp_path / "t.csv"
    csv.write_text(
        "Cote;Titre\n"
        "HK-1;Numero 1\n"
        "HK-1;none\n"
        "HK-1;Numero 1\n"
        "HK-2;Numero 2\n"
        "HK-2;n/a\n"
        "HK-2;Numero 2\n",
        encoding="utf-8",
    )
    stats = analyser_colonnes_tableur(csv)
    # Chaque cote a une seule valeur réelle ("Numero N"), les sentinelles
    # sont normalisées en null avant le groupby → classif par-item.
    assert stats["Titre"]["classif"] == "par-item"


# ---------------------------------------------------------------------------
# REF-2 : lecture sans pandas (csv + openpyxl)
# ---------------------------------------------------------------------------


def _profil_pour(tmp_path: Path, nom_tableur: str, extra: str = "") -> Path:
    yml = tmp_path / "p.yaml"
    yml.write_text(
        "version_profil: 2\n"
        'fonds:\n  cote: "X"\n  titre: "T"\n'
        f'tableur:\n  chemin: "{nom_tableur}"\n{extra}'
        'mapping:\n  cote: "Cote"\n',
        encoding="utf-8",
    )
    return yml


def test_xlsx_rendu_texte_des_cellules(tmp_path: Path) -> None:
    """Les cellules xlsx sont rendues en texte comme le faisait pandas :
    entier stocké en flottant sans `.0`, date en `AAAA-MM-JJ HH:MM:SS`,
    booléen `True`, cellule d'erreur et « NA » nuls, en-tête vide
    `Unnamed: N`, en-tête répété suffixé `.1`. La ligne vide du milieu
    reste (numérotation du rapport), la ligne vide finale part."""
    import datetime as dt

    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Cote", "N", "Date", "Bool", "Texte", None, "Cote"])
    ws.append(["X1", 1.0, dt.datetime(1923, 5, 1), True, "NA", "z", "d"])
    ws.append([None] * 7)
    ws.append(["X2", 1.5, "vers 1924", False, "#N/A", None, None])
    ws["A6"] = ""
    wb.save(tmp_path / "t.xlsx")

    yml = _profil_pour(tmp_path, "t.xlsx")
    lignes = lire_tableur(charger_profil(yml), yml)
    assert len(lignes) == 3
    assert lignes[0] == {
        "Cote": "X1",
        "N": "1",
        "Date": "1923-05-01 00:00:00",
        "Bool": "True",
        "Texte": None,
        "Unnamed: 5": "z",
        "Cote.1": "d",
    }
    assert all(v is None for v in lignes[1].values())
    assert lignes[2]["N"] == "1.5"
    assert lignes[2]["Date"] == "vers 1924"
    assert lignes[2]["Texte"] is None  # cellule d'erreur #N/A


def test_xlsx_feuille_et_ligne_entete(tmp_path: Path) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.append(["autre feuille"])
    ws = wb.create_sheet("Inventaire")
    ws.append(["Inventaire du fonds"])
    ws.append(["Cote", "Titre"])
    ws.append(["(aide)", "(aide)"])
    ws.append(["X1", "Premier"])
    wb.save(tmp_path / "t.xlsx")

    yml = _profil_pour(
        tmp_path,
        "t.xlsx",
        '  feuille: "Inventaire"\n  ligne_entete: 2\n  lignes_ignorer_apres_entete: 1\n',
    )
    assert lire_tableur(charger_profil(yml), yml) == [
        {"Cote": "X1", "Titre": "Premier"}
    ]


def test_xlsx_feuille_absente(tmp_path: Path) -> None:
    import openpyxl

    openpyxl.Workbook().save(tmp_path / "t.xlsx")
    yml = _profil_pour(tmp_path, "t.xlsx", '  feuille: "Nope"\n')
    with pytest.raises(LectureTableurErreur, match="Feuille 'Nope' absente"):
        lire_tableur(charger_profil(yml), yml)


FIXTURES_TABLEURS = Path(__file__).parent / "fixtures" / "tableurs"


@pytest.mark.parametrize("ext", [".xls", ".ods"])
def test_xls_et_ods_se_lisent_comme_le_xlsx(tmp_path: Path, ext: str) -> None:
    """Classeurs produits par LibreOffice depuis le même CSV (TRA-1) : mêmes
    en-têtes, nombres sans `.0`, cellule vide nulle, accents en NFC."""
    import shutil

    shutil.copy(FIXTURES_TABLEURS / f"index_dessins{ext}", tmp_path / f"t{ext}")
    assert lire_entetes_tableur(tmp_path / f"t{ext}") == [
        "Código",
        "Página",
        "Gráficos",
    ]
    yml = tmp_path / "p.yaml"
    yml.write_text(
        "version_profil: 2\n"
        'fonds:\n  cote: "X"\n  titre: "T"\n'
        f'tableur:\n  chemin: "t{ext}"\n'
        'mapping:\n  cote: "Código"\n',
        encoding="utf-8",
    )
    lignes = lire_tableur(charger_profil(yml), yml)
    assert [(lg["Código"], lg["Página"], lg["Gráficos"]) for lg in lignes] == [
        ("num-2_06", "6", "Perich"),
        ("num-2_07", "7", "Máximo"),
        ("num-2_09", "9", None),
        ("num-2_12", "12", "Cesc | Forges"),
    ]


def _ods(chemin: Path, lignes_xml: str) -> Path:
    """Un .ods minimal écrit à la main (zip + content.xml)."""
    import zipfile

    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<office:document-content "
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:spreadsheet><table:table table:name="F1">'
        f"{lignes_xml}"
        "</table:table></office:spreadsheet></office:body></office:document-content>"
    )
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", contenu)
    return chemin


def test_ods_repetitions_espaces_et_valeurs_typees(tmp_path: Path) -> None:
    """Cellules et lignes répétées dépliées sans exploser (les vides de fin
    de feuille, 16 384 colonnes et un million de lignes, ne le sont pas) ;
    `text:s` rend ses espaces ; un nombre se lit par sa valeur, pas son
    affichage (« 13,00 »)."""
    c = "<table:table-cell><text:p>{}</text:p></table:table-cell>"
    vide = '<table:table-cell table:number-columns-repeated="16384"/>'
    xml = (
        f"<table:table-row>{c.format('Cote')}{c.format('Nom')}{c.format('N')}{vide}</table:table-row>"
        '<table:table-row table:number-rows-repeated="2">'
        f"{c.format('A')}"
        '<table:table-cell><text:p>Juan<text:s text:c="2"/>Marsé</text:p></table:table-cell>'
        '<table:table-cell office:value-type="float" office:value="13">'
        "<text:p>13,00</text:p></table:table-cell>"
        f"{vide}</table:table-row>"
        f'<table:table-row table:number-rows-repeated="1048570">{vide}</table:table-row>'
    )
    _ods(tmp_path / "t.ods", xml)
    from archives_tool.importers.lecteur_tableur import _lire_grille

    grille = _lire_grille(
        tmp_path / "t.ods",
        ".ods",
        feuille=None,
        encodages=("utf-8",),
        separateur=";",
        nb_lignes=None,
    )
    assert grille == [
        ["Cote", "Nom", "N"],
        ["A", "Juan  Marsé", "13"],
        ["A", "Juan  Marsé", "13"],
    ]


def test_xls_illisible_dit_pourquoi(tmp_path: Path) -> None:
    (tmp_path / "t.xls").write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(LectureTableurErreur, match=r"Classeur xls illisible"):
        lire_entetes_tableur(tmp_path / "t.xls")


def test_csv_separateur_final_ne_decale_pas_les_colonnes(tmp_path: Path) -> None:
    """Un `;` en fin de ligne de données (et pas d'en-tête) ne décale
    plus les colonnes — pandas prenait alors la cote pour un index."""
    (tmp_path / "t.csv").write_text("Cote;A\nX1;a;\nX2;b;\n", encoding="utf-8")
    yml = _profil_pour(tmp_path, "t.csv")
    assert lire_tableur(charger_profil(yml), yml) == [
        {"Cote": "X1", "A": "a"},
        {"Cote": "X2", "A": "b"},
    ]


def test_csv_champs_en_trop_leve(tmp_path: Path) -> None:
    (tmp_path / "t.csv").write_text("Cote;A\nX1;a;perdu\n", encoding="utf-8")
    yml = _profil_pour(tmp_path, "t.csv")
    with pytest.raises(LectureTableurErreur, match="3 champs pour 2 colonnes"):
        lire_tableur(charger_profil(yml), yml)


def test_csv_valeurs_na_heritees_et_bom(tmp_path: Path) -> None:
    """BOM UTF-8 retiré du premier en-tête ; « NA », « NULL », « #N/A »
    nuls (liste héritée de pandas), « NA » entouré d'espaces conservé ;
    lignes entièrement vides sautées, ligne de séparateurs gardée."""
    (tmp_path / "t.csv").write_text(
        "﻿Cote;A\nX1;NA\n\nX2;NULL\nX3;#N/A\nX4; NA \n;\n", encoding="utf-8"
    )
    yml = _profil_pour(tmp_path, "t.csv")
    lignes = lire_tableur(charger_profil(yml), yml)
    assert [ligne["A"] for ligne in lignes] == [None, None, None, "NA", None]
    assert lignes[-1] == {"Cote": None, "A": None}


def test_entetes_doubles_et_vides(tmp_path: Path) -> None:
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;A;A;;A.1\nX1;1;2;3;4\n", encoding="utf-8")
    assert lire_entetes_tableur(csv) == ["Cote", "A", "A.2", "Unnamed: 3", "A.1"]


def test_entete_vide_cede_son_nom_a_une_colonne_nommee_pareil(tmp_path: Path) -> None:
    """Un tableur réexporté par pandas peut porter, en toutes lettres,
    un en-tête `Unnamed: 1` : la colonne nommée garde ce nom, la colonne
    vide 1 devient `Unnamed: 1.1` (cas réel du tableur PF)."""
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;;Unnamed: 1\nX1;a;b\n", encoding="utf-8")
    assert lire_entetes_tableur(csv) == ["Cote", "Unnamed: 1.1", "Unnamed: 1"]


def test_csv_cellule_tres_longue(tmp_path: Path) -> None:
    """Une cellule de texte intégral dépasse la limite par défaut du
    module csv (131 072 caractères) : elle est lue entière."""
    csv = tmp_path / "t.csv"
    csv.write_text("Cote;Texte\nX1;" + "a" * 200_000 + "\n", encoding="utf-8")
    yml = _profil_pour(tmp_path, "t.csv")
    assert len(lire_tableur(charger_profil(yml), yml)[0]["Texte"]) == 200_000
