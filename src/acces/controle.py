"""Contrôle d'accès : utilisateurs fictifs, groupes et filtres.

Principe : le filtre par groupe est passé à Qdrant AVANT la recherche
(voir filtre_qdrant). Les éléments interdits ne sont donc jamais candidats.
L'ouverture d'une page ou d'une image passe par verifier_acces(), qui lit
les groupes de l'élément dans le registre des métadonnées, pas dans la requête.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import yaml
from qdrant_client import models


class AccesRefuse(Exception):
    """L'utilisateur n'a pas le droit de consulter cet élément ou ce document."""


class UtilisateurInconnu(Exception):
    """L'identifiant ne correspond à aucun utilisateur configuré."""


@dataclass(frozen=True)
class Utilisateur:
    identifiant: str
    nom: str
    role: str
    groupes: tuple[str, ...]


class Annuaire:
    def __init__(self, utilisateurs: dict[str, Utilisateur]):
        self._utilisateurs = utilisateurs

    @classmethod
    def depuis_yaml(cls, chemin: Path) -> "Annuaire":
        donnees = yaml.safe_load(Path(chemin).read_text(encoding="utf-8")) or {}
        utilisateurs = {}
        for identifiant, info in (donnees.get("utilisateurs") or {}).items():
            groupes = tuple(g.strip() for g in (info.get("groupes") or []) if g and g.strip())
            utilisateurs[identifiant] = Utilisateur(
                identifiant=identifiant,
                nom=info.get("nom", identifiant),
                role=info.get("role", ""),
                groupes=groupes,
            )
        return cls(utilisateurs)

    def get(self, identifiant: str | None) -> Utilisateur:
        if not identifiant or identifiant not in self._utilisateurs:
            raise UtilisateurInconnu(identifiant or "")
        return self._utilisateurs[identifiant]

    def identifiants(self) -> list[str]:
        return sorted(self._utilisateurs)


def groupes_autorises(utilisateur: Utilisateur, groupes_element: Iterable[str]) -> bool:
    return bool(set(utilisateur.groupes) & set(groupes_element or []))


def filtre_qdrant(utilisateur: Utilisateur, filtre_supplementaire: models.Filter | None = None) -> models.Filter:
    """Filtre de métadonnées appliqué par Qdrant pendant la recherche.

    Un utilisateur sans groupe reçoit un filtre impossible à satisfaire
    (il ne voit rien) plutôt qu'aucun filtre (il verrait tout).
    """
    groupes = list(utilisateur.groupes) or ["__aucun_groupe__"]
    conditions: list[models.Condition] = [
        models.FieldCondition(key="groupes_acces", match=models.MatchAny(any=groupes))
    ]
    if filtre_supplementaire is not None:
        conditions.append(filtre_supplementaire)
    return models.Filter(must=conditions)


def verifier_acces(utilisateur: Utilisateur, element: dict) -> None:
    """Lève AccesRefuse si l'utilisateur ne peut pas ouvrir cet élément."""
    if not groupes_autorises(utilisateur, element.get("groupes_acces", [])):
        raise AccesRefuse(element.get("element_id") or element.get("document_id", "?"))
