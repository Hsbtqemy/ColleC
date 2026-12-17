"""Export de l'index de personnes en tableur (TRA-1, lot Index ; principe 2).

Une ligne par participation et par emplacement (`lignes_export`), en CSV
(UTF-8 avec BOM, `;`, lisible par Excel) ou en xlsx.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from archives_tool.api.services.index_pieces import COLONNES_EXPORT


def ecrire_index(lignes: list[dict[str, Any]], chemin: Path) -> None:
    """Écrit les lignes dans `chemin` ; le format suit l'extension."""
    ext = chemin.suffix.lower()
    if ext == ".csv":
        with chemin.open("w", encoding="utf-8-sig", newline="") as f:
            ecrivain = csv.DictWriter(f, fieldnames=COLONNES_EXPORT, delimiter=";")
            ecrivain.writeheader()
            ecrivain.writerows(lignes)
        return
    if ext == ".xlsx":
        import openpyxl

        classeur = openpyxl.Workbook()
        feuille = classeur.active
        feuille.title = "Index"
        feuille.append(COLONNES_EXPORT)
        for ligne in lignes:
            feuille.append([ligne[c] for c in COLONNES_EXPORT])
        classeur.save(chemin)
        return
    raise ValueError(
        f"Format d'export inconnu : {ext or 'sans extension'} (csv ou xlsx)."
    )
