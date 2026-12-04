"""Ingestion complète : inventaire -> éléments (data/elements.jsonl + images PNG)."""
from __future__ import annotations

import json
import logging
import time
from collections import defaultdict
from pathlib import Path

from ..config import Parametres
from .inventaire import Document, charger_inventaire
from .ocr import moteur_ocr
from .pdf import ElementBrut, extraire_image, extraire_pdf_scanne, extraire_pdf_texte

log = logging.getLogger(__name__)

ABREVIATIONS = {"passage": "txt", "tableau": "tab", "figure": "fig", "page": "page", "texte_ocr": "ocr", "photo": "photo"}
TYPES_INDEX_TEXTE = {"passage", "tableau", "texte_ocr", "figure", "photo"}
TYPES_INDEX_IMAGES = {"figure", "page", "photo"}
TAILLE_MAX_IMAGE = 1600  # px, côté le plus long, pour limiter le disque et le VLM


def nom_fichier(element_id: str) -> str:
    return element_id.replace("#", "__") + ".png"


def texte_pour_index(doc: Document, brut: ElementBrut) -> str:
    """En-tête contextuel (titre du document, section) + contenu."""
    entete = f"[{doc.titre}]"
    if brut.section and brut.section not in brut.texte:
        entete += f" {brut.section}"
    return f"{entete}\n{brut.texte}".strip()


def _elements_document(doc: Document, p: Parametres) -> list[ElementBrut]:
    chemin = p.corpus_dir / doc.fichier
    if doc.format == "pdf_texte":
        return extraire_pdf_texte(chemin, p.taille_passage, p.chevauchement, p.dpi_pages)
    if doc.format == "pdf_scanne":
        return extraire_pdf_scanne(chemin, moteur_ocr(p.moteur_ocr), p.taille_passage, p.chevauchement,
                                   p.dpi_ocr, p.dpi_pages)
    if doc.format == "image":
        return extraire_image(chemin, moteur_ocr(p.moteur_ocr_photos) if p.ocr_photos else None)
    raise ValueError(f"format non géré : {doc.format}")


def ingerer(p: Parametres, documents: list[str] | None = None, limite: int | None = None) -> list[dict]:
    """Ingère le corpus et écrit data/elements.jsonl. Retourne la liste des éléments."""
    inventaire = charger_inventaire(p.corpus_dir)
    if documents:
        inventaire = [d for d in inventaire if d.document_id in set(documents)]
    if limite:
        inventaire = inventaire[:limite]

    p.dossier_images.mkdir(parents=True, exist_ok=True)
    elements: list[dict] = []
    debut = time.perf_counter()
    for i, doc in enumerate(inventaire, start=1):
        t0 = time.perf_counter()
        bruts = _elements_document(doc, p)
        compteurs: dict[tuple[int, str], int] = defaultdict(int)
        dossier_doc = p.dossier_images / doc.document_id
        for brut in bruts:
            abr = ABREVIATIONS[brut.type_element]
            if brut.type_element in ("page", "photo"):
                element_id = f"{doc.document_id}#p{brut.page}#{abr}"
            else:
                compteurs[(brut.page, abr)] += 1
                element_id = f"{doc.document_id}#p{brut.page}#{abr}{compteurs[(brut.page, abr)]}"
            image_rel = None
            if brut.image is not None:
                dossier_doc.mkdir(parents=True, exist_ok=True)
                image = brut.image.copy()
                image.thumbnail((TAILLE_MAX_IMAGE, TAILLE_MAX_IMAGE))
                cible = dossier_doc / nom_fichier(element_id)
                image.save(cible, format="PNG", optimize=True)
                image_rel = str(cible.relative_to(p.data_dir)).replace("\\", "/")
            indexer_texte = brut.type_element in TYPES_INDEX_TEXTE and len(brut.texte.strip()) >= 10
            elements.append({
                "element_id": element_id,
                **doc.metadonnees(),
                "page": brut.page,
                "type_element": brut.type_element,
                "section": brut.section,
                "texte": brut.texte,
                "texte_index": texte_pour_index(doc, brut) if indexer_texte else "",
                "image": image_rel,
                "index_texte": indexer_texte,
                "index_images": brut.type_element in TYPES_INDEX_IMAGES and image_rel is not None,
                "bbox": brut.bbox,
                **brut.extra,
            })
        log.info("[%d/%d] %s : %d éléments (%.1f s)", i, len(inventaire), doc.document_id, len(bruts),
                 time.perf_counter() - t0)

    p.fichier_elements.parent.mkdir(parents=True, exist_ok=True)
    with p.fichier_elements.open("w", encoding="utf-8") as f:
        for e in elements:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    log.info("Ingestion terminée : %d documents, %d éléments en %.1f s -> %s",
             len(inventaire), len(elements), time.perf_counter() - debut, p.fichier_elements)
    return elements


def charger_elements(chemin: Path) -> list[dict]:
    with Path(chemin).open(encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
