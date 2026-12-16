"""Fabrique de PDF à couche texte pour les tests du texte des pages (TRA-1).

Écrit à la main un PDF minimal et valide (police standard Helvetica,
encodage WinAnsi) : une page par entrée, chaque ligne de texte posée par
l'opérateur `Tj`. `None` donne une page sans texte (une page de dessin).
Aucune dépendance : pypdfium2 le relit comme un PDF océrisé.
"""

from __future__ import annotations

from pathlib import Path


def _chaine_pdf(ligne: str) -> bytes:
    brut = ligne.encode("cp1252")
    return (
        b"("
        + brut.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        + b")"
    )


def _contenu(texte: str | None, hauteur: float) -> bytes:
    if not texte:
        return b""
    morceaux = [b"BT /F1 12 Tf 14 TL 72 %d Td" % int(hauteur - 72)]
    for i, ligne in enumerate(texte.split("\n")):
        morceaux.append((b"" if i == 0 else b"T* ") + _chaine_pdf(ligne) + b" Tj")
    morceaux.append(b"ET")
    return b"\n".join(morceaux)


def octets_pdf(
    pages: list[str | None], *, largeur: float = 612, hauteur: float = 792
) -> bytes:
    """Octets d'un PDF d'une page par entrée de `pages`."""
    n = len(pages)
    objets: list[bytes] = []
    ids_pages = [4 + 2 * i for i in range(n)]
    objets.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = b" ".join(b"%d 0 R" % i for i in ids_pages)
    objets.append(b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % n)
    objets.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>"
    )
    for i, texte in enumerate(pages):
        contenu = _contenu(texte, hauteur)
        objets.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>"
            % (int(largeur), int(hauteur), ids_pages[i] + 1)
        )
        objets.append(
            b"<< /Length %d >>\nstream\n" % len(contenu) + contenu + b"\nendstream"
        )
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, corps in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += b"%d 0 obj\n" % numero + corps + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1)
    for pos in positions:
        sortie += b"%010d 00000 n \n" % pos
    sortie += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objets) + 1,
        debut_xref,
    )
    return bytes(sortie)


def ecrire_pdf(chemin: Path, pages: list[str | None], **taille: float) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(octets_pdf(pages, **taille))
    return chemin
