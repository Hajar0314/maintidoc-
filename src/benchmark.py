"""Outils communs aux benchmarks (mesure mémoire dans un processus séparé, CSV)."""
from __future__ import annotations

import csv
import multiprocessing as mp
import sys
from pathlib import Path

COLONNES = ["composant", "option", "qualite", "temps", "memoire", "licence", "conditions", "decision"]


def pic_memoire_mo() -> float:
    """Pic de mémoire résidente du processus courant, en Mo."""
    if sys.platform == "win32":  # le module resource n'existe pas sous Windows
        import psutil

        return round(psutil.Process().memory_info().peak_wset / (1024 * 1024), 1)
    import resource

    pic = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(pic / (1024 * 1024) if sys.platform == "darwin" else pic / 1024, 1)


def executer_isole(fonction, *args):
    """Exécute fonction(*args) dans un processus neuf : chaque option a la même mémoire de départ."""
    ctx = mp.get_context("spawn")
    with ctx.Pool(1) as pool:
        return pool.apply(fonction, args)


def ecrire_lignes(chemin: Path, lignes: list[dict]) -> None:
    """Met à jour benchmark_outils.csv : remplace les lignes de même (composant, option)."""
    existantes: list[dict] = []
    if chemin.exists():
        with chemin.open(encoding="utf-8", newline="") as f:
            existantes = list(csv.DictReader(f))
    cles = {(l["composant"], l["option"]) for l in lignes}
    conservees = [l for l in existantes if (l.get("composant"), l.get("option")) not in cles]
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES, extrasaction="ignore")
        w.writeheader()
        w.writerows(conservees + lignes)
