"""Fusion de listes classées par Reciprocal Rank Fusion (Cormack et al., 2009).

score(e) = somme sur les listes de 1 / (k + rang(e)), rang commençant à 1.
La RRF n'utilise que les rangs : elle évite de comparer des scores cosinus
issus de modèles différents (BGE-M3 et CLIP), qui ne sont pas sur la même échelle.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Sequence


def rrf(listes: dict[str, Sequence[str]], k: int = 60) -> list[tuple[str, float, dict[str, int]]]:
    """Fusionne des listes d'identifiants.

    listes : {nom_de_liste: [id1, id2, ...]} déjà triées par pertinence décroissante.
    Retourne [(id, score, {nom_de_liste: rang})] trié par score décroissant,
    puis par meilleur rang, puis par identifiant (ordre déterministe).
    """
    scores: dict[str, float] = defaultdict(float)
    rangs: dict[str, dict[str, int]] = defaultdict(dict)
    for nom, ids in listes.items():
        vus: set[str] = set()
        for rang, identifiant in enumerate(ids, start=1):
            if identifiant in vus:
                continue
            vus.add(identifiant)
            scores[identifiant] += 1.0 / (k + rang)
            rangs[identifiant][nom] = rang
    return sorted(
        ((i, scores[i], rangs[i]) for i in scores),
        key=lambda t: (-t[1], min(t[2].values()), t[0]),
    )
