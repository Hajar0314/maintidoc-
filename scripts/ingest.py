#!/usr/bin/env python3
"""Relance toute l'ingestion et l'indexation depuis le dossier du corpus.

Exemples :
  python scripts/ingest.py --corpus corpus/
  python scripts/ingest.py --corpus corpus/ --limite 5            # commencer petit
  python scripts/ingest.py --corpus corpus/ --sans-index          # extraction seule
  python scripts/ingest.py --corpus corpus/ --qdrant local:data/qdrant   # sans serveur Qdrant
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import parametres  # noqa: E402
from src.indexation.encodeurs import encodeur_images, encodeur_texte  # noqa: E402
from src.indexation.index import client_qdrant, indexer  # noqa: E402
from src.ingestion.pipeline import charger_elements, ingerer  # noqa: E402
from src.stockage.registre import synchroniser_minio, synchroniser_postgres  # noqa: E402


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--corpus", type=Path, help="dossier contenant inventaire.csv, documents/ et images/")
    a.add_argument("--data", type=Path, help="dossier de sortie (défaut : data/)")
    a.add_argument("--documents", nargs="*", help="ne traiter que ces document_id")
    a.add_argument("--limite", type=int, help="ne traiter que les N premiers documents de l'inventaire")
    a.add_argument("--sans-index", action="store_true", help="extraction seule, sans Qdrant")
    a.add_argument("--index-seul", action="store_true", help="réindexer data/elements.jsonl sans réextraire")
    a.add_argument("--qdrant", help="URL Qdrant, 'local:<dossier>' ou ':memory:'")
    a.add_argument("--encodeur-images", choices=["mclip", "openclip", "factice"])
    a.add_argument("--encodeur-texte", choices=["bge-m3", "factice"])
    a.add_argument("--moteur-ocr", choices=["tesseract", "rapidocr", "easyocr"])
    args = a.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    p = parametres()
    if args.corpus:
        p.corpus_dir = args.corpus.resolve()
    if args.data:
        p.data_dir = args.data.resolve()
    if args.qdrant:
        p.qdrant_url = args.qdrant
    if args.encodeur_images:
        p.encodeur_images = args.encodeur_images
    if args.encodeur_texte:
        p.encodeur_texte_backend = args.encodeur_texte
    if args.moteur_ocr:
        p.moteur_ocr = args.moteur_ocr

    mesures: dict = {"corpus": str(p.corpus_dir), "moteur_ocr": p.moteur_ocr,
                     "taille_passage": p.taille_passage, "chevauchement": p.chevauchement}
    t0 = time.perf_counter()
    if args.index_seul:
        elements = charger_elements(p.fichier_elements)
    else:
        elements = ingerer(p, args.documents, args.limite)
        mesures["ingestion_s"] = round(time.perf_counter() - t0, 1)
    mesures["elements"] = len(elements)
    mesures["par_type"] = {t: sum(e["type_element"] == t for e in elements)
                           for t in sorted({e["type_element"] for e in elements})}

    synchroniser_postgres(elements, p)
    synchroniser_minio(elements, p)

    if not args.sans_index:
        enc_t = encodeur_texte(p.encodeur_texte_backend, p.modele_texte, p.device)
        enc_i = encodeur_images(p.encodeur_images, p.device)
        mesures["modele_texte"] = enc_t.nom
        mesures["encodeur_images"] = enc_i.nom
        mesures.update(indexer(client_qdrant(p.qdrant_url), elements, p, enc_t, enc_i))

    p.data_dir.mkdir(parents=True, exist_ok=True)
    (p.data_dir / "mesures_ingestion.json").write_text(json.dumps(mesures, indent=2, ensure_ascii=False),
                                                       encoding="utf-8")
    print(json.dumps(mesures, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
