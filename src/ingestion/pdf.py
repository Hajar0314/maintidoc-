"""Extraction des éléments d'un document avec PyMuPDF.

Types d'éléments produits (champ type_element) :
- passage    : texte d'une page, découpé (decoupage.py)
- tableau    : tableau détecté par PyMuPDF, converti en Markdown
- figure     : image matricielle ou schéma vectoriel, enregistré en PNG
- page       : image de la page entière (pages scannées et pages à figures)
- texte_ocr  : passage obtenu par OCR d'une page scannée
- photo      : photographie du corpus (format image), avec texte OCR éventuel
"""
from __future__ import annotations

import html
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image

from .decoupage import Bloc, decouper, nettoyer

_LEGENDE = re.compile(r"^\s*(figure|fig\.?|schéma|schema|photo|tableau)\s*[\dA-Z]", re.IGNORECASE)


@dataclass
class ElementBrut:
    type_element: str
    page: int  # numérotation 1..n, celle utilisée dans les citations
    texte: str = ""
    image: Image.Image | None = None
    section: str = ""
    bbox: list[float] | None = None
    extra: dict = field(default_factory=dict)


def _rect_dans(petit: pymupdf.Rect, grand: pymupdf.Rect, seuil: float = 0.6) -> bool:
    inter = pymupdf.Rect(petit) & grand
    return not inter.is_empty and inter.get_area() >= seuil * max(petit.get_area(), 1e-6)


def _fusionner(rects: list[pymupdf.Rect], marge: float = 8) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(r) for r in rects]
    change = True
    while change:
        change = False
        sortie: list[pymupdf.Rect] = []
        for r in rects:
            for s in sortie:
                if (pymupdf.Rect(s) + (-marge, -marge, marge, marge)).intersects(r):
                    s |= r
                    change = True
                    break
            else:
                sortie.append(pymupdf.Rect(r))
        rects = sortie
    return rects


def _lignes_repetees(doc: pymupdf.Document) -> set[str]:
    """En-têtes et pieds de page : lignes présentes sur au moins la moitié des pages."""
    if doc.page_count < 2:
        return set()
    compte: Counter[str] = Counter()
    for page in doc:
        lignes = {l.strip() for l in page.get_text().splitlines() if l.strip()}
        # les numéros de page varient : on les neutralise
        compte.update(re.sub(r"\d+", "#", l) for l in lignes)
    return {l for l, n in compte.items() if n >= max(2, (doc.page_count + 1) // 2)}


def _blocs_texte(page: pymupdf.Page, exclus: list[pymupdf.Rect], repetees: set[str]) -> list[Bloc]:
    donnees = page.get_text("dict", sort=True)
    tailles = [
        s["size"] for b in donnees["blocks"] if b.get("type") == 0
        for l in b["lines"] for s in l["spans"] if s["text"].strip()
    ]
    if not tailles:
        return []
    tailles.sort()
    mediane = tailles[len(tailles) // 2]
    blocs: list[Bloc] = []
    for b in donnees["blocks"]:
        if b.get("type") != 0:
            continue
        rect = pymupdf.Rect(b["bbox"])
        if any(_rect_dans(rect, e) for e in exclus):
            continue
        lignes = []
        for l in b["lines"]:
            texte = "".join(s["text"] for s in l["spans"]).strip()
            if texte and re.sub(r"\d+", "#", texte) not in repetees:
                lignes.append(texte)
        if not lignes:
            continue
        spans = [s for l in b["lines"] for s in l["spans"] if s["text"].strip()]
        taille = max(s["size"] for s in spans)
        gras = all(s["flags"] & 16 for s in spans)
        texte = "\n".join(lignes)
        titre = (taille >= mediane + 1.5 or (gras and taille >= mediane)) and len(texte) <= 150
        blocs.append(Bloc(texte=texte, titre=titre))
    return blocs


def _legende(page: pymupdf.Page, rect: pymupdf.Rect) -> str:
    """Légende la plus proche au-dessus ou au-dessous de la figure (60 pt max)."""
    meilleur, distance = "", 1e9
    for x0, y0, x1, y1, texte, *_ in page.get_text("blocks"):
        if not _LEGENDE.match(texte or ""):
            continue
        b = pymupdf.Rect(x0, y0, x1, y1)
        d = min(abs(b.y0 - rect.y1), abs(rect.y0 - b.y1))
        if d < 60 and d < distance and b.x1 > rect.x0 and b.x0 < rect.x1:
            meilleur, distance = nettoyer(texte).replace("\n", " "), d
    return meilleur


def _rendu(page: pymupdf.Page, dpi: int, clip: pymupdf.Rect | None = None) -> Image.Image:
    pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def extraire_pdf_texte(chemin: Path, taille: int, chevauchement: int, dpi: int) -> list[ElementBrut]:
    elements: list[ElementBrut] = []
    with pymupdf.open(chemin) as doc:
        repetees = _lignes_repetees(doc)
        for index, page in enumerate(doc):
            numero = index + 1
            aire_page = page.rect.get_area()

            # 1. Tableaux
            tableaux = []
            try:
                tableaux = page.find_tables().tables
            except Exception:  # certaines pages mal formées font échouer la détection
                tableaux = []
            rects_tableaux = [pymupdf.Rect(t.bbox) for t in tableaux]
            for t in tableaux:
                try:
                    md = html.unescape(t.to_markdown(clean=True)).replace("<br>", " ").strip()
                except Exception:
                    md = ""
                if md and len(md) > 20:
                    elements.append(ElementBrut("tableau", numero, texte=md, bbox=list(t.bbox)))

            # 2. Figures : images matricielles + groupes de tracés vectoriels
            candidats = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
            try:
                candidats += [pymupdf.Rect(r) for r in page.cluster_drawings()]
            except Exception:
                pass
            figures = []
            for r in _fusionner(candidats):
                r &= page.rect
                if r.is_empty or r.width < 60 or r.height < 40:
                    continue  # filets, puces, logos minuscules
                if r.get_area() > 0.92 * aire_page and not page.get_image_info():
                    continue  # cadre de page
                if any(_rect_dans(r, t, 0.7) for t in rects_tableaux):
                    continue  # traits de tableau
                figures.append(r)
            for n, r in enumerate(figures, start=1):
                legende = _legende(page, r)
                texte_interne = nettoyer(page.get_textbox(r))
                texte = "\n".join(t for t in (legende, texte_interne) if t)
                elements.append(
                    ElementBrut("figure", numero, texte=texte, image=_rendu(page, max(dpi, 150), r),
                                section=legende, bbox=list(r), extra={"rang": n})
                )

            # 3. Texte courant, hors tableaux et hors figures
            blocs = _blocs_texte(page, rects_tableaux + figures, repetees)
            for p in decouper(blocs, taille, chevauchement):
                elements.append(ElementBrut("passage", numero, texte=p.texte, section=p.section))

            # 4. Image de la page entière quand elle contient une figure (utile au VLM)
            if figures:
                elements.append(ElementBrut("page", numero, texte="", image=_rendu(page, dpi)))
    return elements


def extraire_pdf_scanne(chemin: Path, moteur, taille: int, chevauchement: int, dpi_ocr: int, dpi: int) -> list[ElementBrut]:
    elements: list[ElementBrut] = []
    with pymupdf.open(chemin) as doc:
        for index, page in enumerate(doc):
            numero = index + 1
            image_ocr = _rendu(page, dpi_ocr)
            texte = moteur.lire(image_ocr)
            paragraphes = [Bloc(t) for t in re.split(r"\n\s*\n", texte) if t.strip()]
            for p in decouper(paragraphes, taille, chevauchement):
                elements.append(ElementBrut("texte_ocr", numero, texte=p.texte, section=p.section,
                                            extra={"moteur_ocr": moteur.nom}))
            elements.append(ElementBrut("page", numero, texte=nettoyer(texte)[:500], image=_rendu(page, dpi)))
    return elements


def extraire_image(chemin: Path, moteur=None) -> list[ElementBrut]:
    image = Image.open(chemin).convert("RGB")
    texte = nettoyer(moteur.lire(image)) if moteur is not None else ""
    return [ElementBrut("photo", 1, texte=texte, image=image,
                        extra={"moteur_ocr": moteur.nom} if moteur else {})]
