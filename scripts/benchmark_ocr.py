#!/usr/bin/env python3
"""Benchmark OCR (consigne 2 : au moins 2 outils, sur les documents scannés du corpus).

  python scripts/benchmark_ocr.py                       # tesseract et rapidocr
  python scripts/benchmark_ocr.py --moteurs tesseract rapidocr easyocr

Mêmes pages (format = pdf_scanne dans l'inventaire), même résolution (300 dpi),
même machine, chaque moteur dans un processus séparé.
Critères : qualité, temps, mémoire, licence.

Qualité : taux d'erreur caractères (CER) et rappel des identifiants techniques
(codes d'alarme, valeurs chiffrées) contre une transcription manuelle placée dans
eval/ocr_reference/<document_id>_p<page>.txt. Sans référence, la qualité n'est pas
mesurée : transcrivez au moins une page par document scanné (relecture humaine).
Les sorties brutes sont écrites dans eval/ocr_sorties/<moteur>/ pour inspection.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from src.benchmark import ecrire_lignes, executer_isole, pic_memoire_mo  # noqa: E402

LICENCES = {"tesseract": "Apache 2.0", "rapidocr": "Apache 2.0", "easyocr": "Apache 2.0"}
IDENTIFIANT = re.compile(r"\b(?:[A-Z]{1,4}-?[A-Z]?\d{2,4}|\d+(?:[.,]\d+)?\s?(?:V|A|s|bar|°C|L|kVA|%|min|Hz|Nm|N\.m))\b")


def normaliser(t: str) -> str:
    t = unicodedata.normalize("NFC", t)
    return re.sub(r"\s+", " ", t).strip()


def cer(reference: str, hypothese: str) -> float:
    r, h = normaliser(reference), normaliser(hypothese)
    if not r:
        return 0.0
    precedente = list(range(len(h) + 1))
    for i, cr in enumerate(r, start=1):
        courante = [i] + [0] * len(h)
        for j, ch in enumerate(h, start=1):
            courante[j] = min(precedente[j] + 1, courante[j - 1] + 1, precedente[j - 1] + (cr != ch))
        precedente = courante
    return precedente[-1] / len(r)


def rappel_identifiants(reference: str, hypothese: str) -> float | None:
    attendus = set(IDENTIFIANT.findall(reference))
    if not attendus:
        return None
    h = normaliser(hypothese)
    return sum(1 for a in attendus if normaliser(a) in h) / len(attendus)


def _travail(moteur: str, pages: list[tuple[str, str, int]], dpi: int) -> dict:
    """Exécuté dans un processus neuf."""
    import io

    import pymupdf
    from PIL import Image

    from src.ingestion.ocr import moteur_ocr

    t0 = time.perf_counter()
    m = moteur_ocr(moteur)
    chargement = time.perf_counter() - t0
    textes, t0 = {}, time.perf_counter()
    for document_id, chemin, page in pages:
        with pymupdf.open(chemin) as doc:
            pix = doc[page - 1].get_pixmap(dpi=dpi, alpha=False)
        textes[f"{document_id}_p{page}"] = m.lire(Image.open(io.BytesIO(pix.tobytes("png"))))
    return {"textes": textes, "chargement_s": chargement, "ocr_s": time.perf_counter() - t0,
            "memoire_mo": pic_memoire_mo()}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--moteurs", nargs="+", default=["tesseract", "rapidocr"])
    a.add_argument("--corpus", type=Path, default=RACINE / "corpus")
    a.add_argument("--dpi", type=int, default=300)
    a.add_argument("--references", type=Path, default=RACINE / "eval" / "ocr_reference")
    a.add_argument("--sortie", type=Path, default=RACINE / "eval" / "benchmark_outils.csv")
    args = a.parse_args()

    from src.ingestion.inventaire import charger_inventaire

    scans = [d for d in charger_inventaire(args.corpus) if d.format == "pdf_scanne"]
    import pymupdf

    pages = []
    for d in scans:
        with pymupdf.open(args.corpus / d.fichier) as doc:
            pages += [(d.document_id, str(args.corpus / d.fichier), n) for n in range(1, doc.page_count + 1)]
    print(f"{len(scans)} documents scannés, {len(pages)} pages, {args.dpi} dpi")

    lignes = []
    for moteur in args.moteurs:
        print(f"-> {moteur} ...", flush=True)
        r = executer_isole(_travail, moteur, pages, args.dpi)
        dossier = RACINE / "eval" / "ocr_sorties" / moteur
        dossier.mkdir(parents=True, exist_ok=True)
        cers, rappels = [], []
        for cle, texte in r["textes"].items():
            (dossier / f"{cle}.txt").write_text(texte, encoding="utf-8")
            ref = args.references / f"{cle}.txt"
            if ref.exists():
                reference = ref.read_text(encoding="utf-8")
                cers.append(cer(reference, texte))
                rid = rappel_identifiants(reference, texte)
                if rid is not None:
                    rappels.append(rid)
        if cers:
            qualite = f"CER moyen {100 * sum(cers) / len(cers):.1f} % sur {len(cers)} pages de référence"
            if rappels:
                qualite += f" ; identifiants techniques retrouvés {100 * sum(rappels) / len(rappels):.0f} %"
        else:
            qualite = "non mesurée : ajouter des transcriptions dans eval/ocr_reference/"
        lignes.append({
            "composant": "OCR",
            "option": moteur,
            "qualite": qualite,
            "temps": f"{r['ocr_s']:.1f} s pour {len(pages)} pages ({r['ocr_s'] / max(len(pages), 1):.1f} s/page) "
                     f"+ {r['chargement_s']:.1f} s de chargement",
            "memoire": f"{r['memoire_mo']:.0f} Mo (pic du processus)",
            "licence": LICENCES.get(moteur, "à vérifier"),
            "conditions": f"{len(pages)} pages pdf_scanne, {args.dpi} dpi, CPU",
            "decision": "à décider",
        })
        print(f"   {lignes[-1]['qualite']} | {lignes[-1]['temps']} | {lignes[-1]['memoire']}")

    ecrire_lignes(args.sortie, lignes)
    print(f"Résultats ajoutés à {args.sortie}")


if __name__ == "__main__":
    main()
