#!/usr/bin/env python3
"""Benchmark des encodeurs texte-image (consigne 2 : au moins 2 modèles).

  python scripts/benchmark_clip.py                      # mclip et openclip
  python scripts/benchmark_clip.py --encodeurs mclip openclip

Prérequis : data/elements.jsonl (python scripts/ingest.py --sans-index suffit).
Mêmes images (tous les éléments visuels : figures, pages, photos), mêmes questions
(eval/questions_figures.csv), même machine, chaque encodeur dans un processus neuf.
Qualité : nombre de questions dont une image attendue est dans les 5 premières
(recherche texte -> image, sans filtre d'accès : on mesure le modèle, pas les droits).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from src.benchmark import ecrire_lignes, executer_isole, pic_memoire_mo  # noqa: E402


def _travail(nom: str, chemins: list[str], questions: list[str], device: str) -> dict:
    import numpy as np
    from PIL import Image

    from src.indexation.encodeurs import encodeur_images

    t0 = time.perf_counter()
    enc = encodeur_images(nom, device)
    chargement = time.perf_counter() - t0

    t0 = time.perf_counter()
    vecteurs = []
    for i in range(0, len(chemins), 32):
        vecteurs.append(enc.encoder_images([Image.open(c).convert("RGB") for c in chemins[i:i + 32]]))
    images = np.concatenate(vecteurs)
    temps_images = time.perf_counter() - t0

    t0 = time.perf_counter()
    textes = enc.encoder_textes(questions)
    temps_questions = time.perf_counter() - t0
    classements = np.argsort(-(textes @ images.T), axis=1)[:, :10].tolist()
    return {"classements": classements, "chargement_s": chargement, "images_s": temps_images,
            "questions_s": temps_questions, "memoire_mo": pic_memoire_mo(), "licence": enc.licence}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--encodeurs", nargs="+", default=["mclip", "openclip"])
    a.add_argument("--questions", type=Path, default=RACINE / "eval" / "questions_figures.csv")
    a.add_argument("--data", type=Path, default=RACINE / "data")
    a.add_argument("--device", default="cpu")
    a.add_argument("--sortie", type=Path, default=RACINE / "eval" / "benchmark_outils.csv")
    args = a.parse_args()

    from src.recherche.metriques import evaluer_classement, parser_attendus

    with (args.data / "elements.jsonl").open(encoding="utf-8") as f:
        elements = [e for e in map(json.loads, f) if e.get("index_images")]
    with args.questions.open(encoding="utf-8-sig", newline="") as f:
        questions = list(csv.DictReader(f))
    chemins = [str(args.data / e["image"]) for e in elements]
    print(f"{len(elements)} images, {len(questions)} questions")

    lignes, detail = [], {}
    for nom in args.encodeurs:
        print(f"-> {nom} ...", flush=True)
        r = executer_isole(_travail, nom, chemins, [q["question"] for q in questions], args.device)
        trouves = 0
        for q, classement in zip(questions, r["classements"]):
            resultats = [(elements[i]["document_id"], elements[i]["page"]) for i in classement]
            rang = evaluer_classement(resultats, parser_attendus(q["elements_attendus"]))
            detail.setdefault(q["question_id"], {})[nom] = rang
            trouves += rang is not None and rang <= 5
        lignes.append({
            "composant": "Encodeur texte-image",
            "option": nom,
            "qualite": f"{trouves} images attendues dans le top 5 sur {len(questions)} questions",
            "temps": f"{r['images_s']:.0f} s pour {len(chemins)} images ; "
                     f"{1000 * r['questions_s'] / max(len(questions), 1):.0f} ms par question ; "
                     f"chargement {r['chargement_s']:.0f} s",
            "memoire": f"{r['memoire_mo']:.0f} Mo (pic du processus)",
            "licence": r["licence"],
            "conditions": f"{len(chemins)} images du corpus, {len(questions)} questions FR, {args.device}",
            "decision": "à décider",
        })
        print(f"   {lignes[-1]['qualite']} | {lignes[-1]['temps']} | {lignes[-1]['memoire']}")

    ecrire_lignes(args.sortie, lignes)
    (args.sortie.parent / "benchmark_clip_detail.json").write_text(json.dumps(detail, indent=2), encoding="utf-8")
    print(f"Résultats ajoutés à {args.sortie}")


if __name__ == "__main__":
    main()
