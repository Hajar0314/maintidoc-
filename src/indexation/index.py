"""Création des deux index Qdrant (texte et images) avec métadonnées en charge utile."""
from __future__ import annotations

import logging
import time
import uuid
import warnings
from pathlib import Path

from PIL import Image
from qdrant_client import QdrantClient, models

from ..config import Parametres
from .encodeurs import EncodeurImages, EncodeurTexte

log = logging.getLogger(__name__)

NAMESPACE = uuid.UUID("6f1c2b8e-4d7a-4f5e-9a51-6d2a7c3e9b10")
CHAMPS_FILTRABLES = {
    "groupes_acces": models.PayloadSchemaType.KEYWORD,
    "document_id": models.PayloadSchemaType.KEYWORD,
    "equipement_id": models.PayloadSchemaType.KEYWORD,
    "famille": models.PayloadSchemaType.KEYWORD,
    "type_element": models.PayloadSchemaType.KEYWORD,
}
# Charge utile : tout ce qu'il faut pour citer et filtrer, sans le texte complet des pages
CHAMPS_PAYLOAD = ["element_id", "document_id", "titre", "version", "page", "type_element", "section",
                  "equipement_id", "famille", "groupes_acces", "langue", "usage_test", "fichier", "image", "texte"]


def client_qdrant(url: str) -> QdrantClient:
    if url == ":memory:":
        return QdrantClient(location=":memory:")
    if url.startswith("local:"):
        return QdrantClient(path=url[len("local:"):])
    return QdrantClient(url=url)


def point_id(element_id: str) -> str:
    return str(uuid.uuid5(NAMESPACE, element_id))


def _creer_collection(client: QdrantClient, nom: str, dimension: int) -> None:
    if client.collection_exists(nom):
        client.delete_collection(nom)
    client.create_collection(nom, vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE))
    for champ, schema in CHAMPS_FILTRABLES.items():
        with warnings.catch_warnings():  # le mode local de qdrant-client ignore ces index
            warnings.simplefilter("ignore")
            client.create_payload_index(nom, field_name=champ, field_schema=schema)


def _payload(e: dict) -> dict:
    p = {k: e.get(k) for k in CHAMPS_PAYLOAD}
    p["texte"] = (p.get("texte") or "")[:1500]
    return p


def indexer(client: QdrantClient, elements: list[dict], p: Parametres, enc_texte: EncodeurTexte,
            enc_images: EncodeurImages, lot: int = 32) -> dict:
    """(Re)crée les collections et indexe les éléments. Retourne les temps mesurés."""
    mesures = {}

    textes = [e for e in elements if e.get("index_texte")]
    t0 = time.perf_counter()
    _creer_collection(client, p.collection_texte, enc_texte.dimension)
    for i in range(0, len(textes), lot):
        paquet = textes[i:i + lot]
        vecteurs = enc_texte.encoder([e["texte_index"] for e in paquet])
        client.upsert(p.collection_texte, points=[
            models.PointStruct(id=point_id(e["element_id"]), vector=v.tolist(), payload=_payload(e))
            for e, v in zip(paquet, vecteurs)
        ])
    mesures["index_texte_s"] = round(time.perf_counter() - t0, 1)
    mesures["index_texte_points"] = len(textes)
    log.info("Index texte : %d éléments en %.1f s (%s)", len(textes), mesures["index_texte_s"], enc_texte.nom)

    visuels = [e for e in elements if e.get("index_images")]
    t0 = time.perf_counter()
    _creer_collection(client, p.collection_images, enc_images.dimension)
    for i in range(0, len(visuels), lot):
        paquet = visuels[i:i + lot]
        images = [Image.open(Path(p.data_dir) / e["image"]).convert("RGB") for e in paquet]
        vecteurs = enc_images.encoder_images(images)
        client.upsert(p.collection_images, points=[
            models.PointStruct(id=point_id(e["element_id"]), vector=v.tolist(), payload=_payload(e))
            for e, v in zip(paquet, vecteurs)
        ])
    mesures["index_images_s"] = round(time.perf_counter() - t0, 1)
    mesures["index_images_points"] = len(visuels)
    log.info("Index images : %d éléments en %.1f s (%s)", len(visuels), mesures["index_images_s"], enc_images.nom)
    return mesures
