"""Recherche multimodale filtrée par groupe d'accès.

Chaîne : utilisateur -> filtre de groupes -> recherches (texte BGE-M3, texte->images
CLIP, photo->images CLIP) dans Qdrant, filtre appliqué PENDANT la recherche ->
fusion RRF -> 5 meilleurs résultats sourcés (document, page, élément, score).
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field

from PIL import Image
from qdrant_client import QdrantClient

from ..acces.controle import Utilisateur, filtre_qdrant, groupes_autorises
from ..config import Parametres
from ..indexation.encodeurs import EncodeurImages, EncodeurTexte
from .fusion import rrf

log = logging.getLogger(__name__)

CONFIGURATIONS = ("texte", "multimodal")


@dataclass
class Resultat:
    rang: int
    element_id: str
    document_id: str
    titre: str
    page: int
    type_element: str
    score: float
    extrait: str
    image: str | None
    version: str
    equipement_id: list[str]
    sources: dict[str, int] = field(default_factory=dict)  # liste -> rang dans cette liste

    def citation(self) -> str:
        return f"{self.document_id}, p.{self.page}, {self.element_id}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["citation"] = self.citation()
        return d


class MoteurRecherche:
    def __init__(self, client: QdrantClient, p: Parametres, enc_texte: EncodeurTexte,
                 enc_images: EncodeurImages | None):
        self.client = client
        self.p = p
        self.enc_texte = enc_texte
        self.enc_images = enc_images

    def _interroger(self, collection: str, vecteur, utilisateur: Utilisateur, limite: int) -> list[dict]:
        reponse = self.client.query_points(
            collection_name=collection,
            query=list(map(float, vecteur)),
            query_filter=filtre_qdrant(utilisateur),  # contrôle d'accès AVANT le classement
            limit=limite,
            with_payload=True,
        )
        return [dict(pt.payload or {}, _score=pt.score) for pt in reponse.points]

    def listes(self, question: str, utilisateur: Utilisateur, photo: Image.Image | None = None,
               configuration: str = "multimodal", limite: int | None = None) -> dict[str, list[dict]]:
        """Listes classées brutes, avant fusion (utile pour l'analyse des échecs)."""
        if configuration not in CONFIGURATIONS:
            raise ValueError(f"configuration inconnue : {configuration}")
        limite = limite or self.p.k_candidats
        listes: dict[str, list[dict]] = {}
        if question.strip():
            listes["texte"] = self._interroger(self.p.collection_texte, self.enc_texte.encoder([question])[0],
                                               utilisateur, limite)
        if configuration == "multimodal" and self.enc_images is not None:
            if question.strip():
                listes["texte_vers_images"] = self._interroger(
                    self.p.collection_images, self.enc_images.encoder_textes([question])[0], utilisateur, limite)
            if photo is not None:
                listes["photo_vers_images"] = self._interroger(
                    self.p.collection_images, self.enc_images.encoder_images([photo])[0], utilisateur, limite)
        return listes

    def rechercher(self, question: str, utilisateur: Utilisateur, photo: Image.Image | None = None,
                   configuration: str = "multimodal", k: int = 5) -> list[Resultat]:
        listes = self.listes(question, utilisateur, photo, configuration, limite=max(self.p.k_candidats, k))
        payloads: dict[str, dict] = {}
        for resultats in listes.values():
            for r in resultats:
                payloads.setdefault(r["element_id"], r)
        fusion = rrf({nom: [r["element_id"] for r in res] for nom, res in listes.items()}, k=self.p.k_rrf)

        sortie: list[Resultat] = []
        for element_id, score, rangs in fusion:
            pl = payloads[element_id]
            # Défense en profondeur : ne doit jamais se produire, le filtre est déjà dans Qdrant
            if not groupes_autorises(utilisateur, pl.get("groupes_acces", [])):
                log.error("Élément interdit renvoyé par l'index (%s) : écarté", element_id)
                continue
            sortie.append(Resultat(
                rang=len(sortie) + 1, element_id=element_id, document_id=pl["document_id"],
                titre=pl.get("titre", ""), page=int(pl.get("page") or 1), type_element=pl.get("type_element", ""),
                score=round(score, 5), extrait=(pl.get("texte") or "")[:300], image=pl.get("image"),
                version=pl.get("version", ""), equipement_id=pl.get("equipement_id") or [], sources=rangs,
            ))
            if len(sortie) == k:
                break
        return sortie
