#!/usr/bin/env python3
"""Première évaluation de la recherche : texte seul contre texte + images fusionnés.

  python scripts/evaluer_recherche.py
  python scripts/evaluer_recherche.py --questions eval/questions_test.csv --sortie eval/resultats_evaluation.csv

Pour chaque question et chaque configuration : rang du premier élément attendu,
présence dans le top 5, top 5 obtenu, fuite éventuelle (document non autorisé).
Calcule Recall@5 et MRR@10 par configuration et par type de question.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from src.acces.controle import groupes_autorises  # noqa: E402
from src.config import parametres  # noqa: E402
from src.recherche.metriques import evaluer_classement, mrr_at, parser_attendus, recall_at  # noqa: E402
from src.services import construire  # noqa: E402

COLONNES_QUESTIONS = ["question_id", "question", "photo", "utilisateur", "elements_attendus", "type_question"]


def resoudre_photo(chemin: str, base: Path) -> Path:
    for candidat in (base / chemin, RACINE / chemin, RACINE / "corpus" / chemin):
        if candidat.is_file():
            return candidat
    raise FileNotFoundError(f"photo introuvable : {chemin}")


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--questions", type=Path, default=RACINE / "eval" / "questions_test.csv")
    a.add_argument("--sortie", type=Path, default=RACINE / "eval" / "resultats_evaluation.csv")
    a.add_argument("--configurations", nargs="+", default=["texte", "multimodal"])
    a.add_argument("--qdrant", help="URL Qdrant ou 'local:<dossier>'")
    a.add_argument("--encodeur-images", choices=["mclip", "openclip", "factice"])
    a.add_argument("--encodeur-texte", choices=["bge-m3", "factice"])
    args = a.parse_args()

    p = parametres()
    if args.qdrant:
        p.qdrant_url = args.qdrant
    if args.encodeur_images:
        p.encodeur_images = args.encodeur_images
    if args.encodeur_texte:
        p.encodeur_texte_backend = args.encodeur_texte
    s = construire(p)

    with args.questions.open(encoding="utf-8-sig", newline="") as f:
        lecteur = csv.DictReader(f)
        manquantes = [c for c in COLONNES_QUESTIONS if c not in (lecteur.fieldnames or [])]
        if manquantes:
            sys.exit(f"Colonnes manquantes dans {args.questions} : {manquantes}")
        questions = list(lecteur)

    lignes, rangs = [], defaultdict(list)  # rangs[(configuration, type)] -> liste
    fuites = defaultdict(int)
    for q in questions:
        utilisateur = s.annuaire.get(q["utilisateur"].strip())
        attendus = parser_attendus(q["elements_attendus"])
        photo = Image.open(resoudre_photo(q["photo"].strip(), args.questions.parent)).convert("RGB") \
            if q["photo"].strip() else None
        for configuration in args.configurations:
            resultats = s.moteur.rechercher(q["question"], utilisateur, photo, configuration, k=10)
            fuite = [r.document_id for r in resultats
                     if not groupes_autorises(utilisateur, (s.registre.document(r.document_id) or {}).get("groupes_acces", []))]
            fuites[configuration] += bool(fuite)
            rang = evaluer_classement([(r.document_id, r.page) for r in resultats], attendus) if attendus else None
            if attendus:
                rangs[(configuration, "toutes")].append(rang)
                rangs[(configuration, q["type_question"])].append(rang)
            lignes.append({
                "question_id": q["question_id"],
                "configuration": configuration,
                "type_question": q["type_question"],
                "utilisateur": utilisateur.identifiant,
                "photo": "oui" if photo is not None else "non",
                "elements_attendus": q["elements_attendus"],
                "rang_premier_attendu": rang if rang is not None else "",
                "dans_top5": ("oui" if rang is not None and rang <= 5 else "non") if attendus else "sans objet",
                "reciprocal_rank@10": round(1 / rang, 4) if rang is not None and rang <= 10 else (0 if attendus else ""),
                "fuite": ";".join(fuite) if fuite else "non",
                "top5": " | ".join(f"{r.document_id} p.{r.page} [{r.type_element}]" for r in resultats[:5]),
            })

    args.sortie.parent.mkdir(parents=True, exist_ok=True)
    with args.sortie.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)

    metriques = {}
    for (configuration, type_q), liste in sorted(rangs.items()):
        metriques.setdefault(configuration, {})[type_q] = {
            "questions": len(liste),
            "recall@5": round(recall_at(liste, 5), 3),
            "mrr@10": round(mrr_at(liste, 10), 3),
        }
    for configuration in args.configurations:
        metriques.setdefault(configuration, {})["fuites"] = fuites[configuration]
    chemin_metriques = args.sortie.with_name("metriques_recherche.json")
    chemin_metriques.write_text(json.dumps(metriques, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{'configuration':<12} {'type':<16} {'n':>3} {'Recall@5':>9} {'MRR@10':>7}")
    for configuration, par_type in metriques.items():
        for type_q, m in par_type.items():
            if type_q != "fuites":
                print(f"{configuration:<12} {type_q:<16} {m['questions']:>3} {m['recall@5']:>9.3f} {m['mrr@10']:>7.3f}")
        print(f"{configuration:<12} fuites : {par_type['fuites']}")
    print(f"\nDétail : {args.sortie}\nMétriques : {chemin_metriques}")


if __name__ == "__main__":
    main()
