"""Métriques de recherche : Recall@5 et MRR@10 (bonus du livrable 2).

Un résultat est « attendu » s'il appartient au bon document et, quand la page
est précisée, à la bonne page. Les questions sans élément attendu (accès refusé)
ne comptent pas dans les moyennes : elles sont contrôlées par le taux de fuite.
"""
from __future__ import annotations

import re
from statistics import mean

_ATTENDU = re.compile(r"^\s*([a-z0-9_]+)(?:\s+p\.?\s*(\d+))?\s*$")


def parser_attendus(texte: str) -> list[tuple[str, int | None]]:
    """'manuel_ge01 p.3 ; photo_x' -> [('manuel_ge01', 3), ('photo_x', None)] ; 'aucun ...' -> []"""
    attendus = []
    for morceau in (texte or "").split(";"):
        morceau = morceau.strip()
        if not morceau or morceau.lower().startswith("aucun"):
            continue
        m = _ATTENDU.match(morceau)
        if not m:
            raise ValueError(f"élément attendu illisible : '{morceau}' (format : document_id p.N)")
        attendus.append((m.group(1), int(m.group(2)) if m.group(2) else None))
    return attendus


def evaluer_classement(resultats: list[tuple[str, int]], attendus: list[tuple[str, int | None]]) -> int | None:
    """Rang (à partir de 1) du premier résultat attendu, ou None."""
    for rang, (document_id, page) in enumerate(resultats, start=1):
        for doc_attendu, page_attendue in attendus:
            if document_id == doc_attendu and (page_attendue is None or page == page_attendue):
                return rang
    return None


def recall_at(rangs: list[int | None], k: int = 5) -> float:
    return mean(1.0 if r is not None and r <= k else 0.0 for r in rangs) if rangs else 0.0


def mrr_at(rangs: list[int | None], k: int = 10) -> float:
    return mean(1.0 / r if r is not None and r <= k else 0.0 for r in rangs) if rangs else 0.0
