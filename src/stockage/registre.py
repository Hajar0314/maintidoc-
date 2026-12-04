"""Registre des éléments : métadonnées et accès aux fichiers.

Source de vérité locale : data/elements.jsonl (produit par l'ingestion).
Miroirs prévus par le cahier des charges, activés par variables d'environnement :
- PostgreSQL (DATABASE_URL) : table elements, pour les métadonnées ;
- MinIO (MINIO_ENDPOINT...) : bucket des originaux et des images d'éléments.
Le contrôle d'accès de l'API lit les groupes d'un élément ICI, jamais dans la requête.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..config import Parametres

log = logging.getLogger(__name__)


class Registre:
    def __init__(self, elements: list[dict], data_dir: Path, corpus_dir: Path):
        self.par_id = {e["element_id"]: e for e in elements}
        self.documents: dict[str, dict] = {}
        for e in elements:
            self.documents.setdefault(e["document_id"], e)
        self.data_dir = Path(data_dir)
        self.corpus_dir = Path(corpus_dir)

    @classmethod
    def depuis_parametres(cls, p: Parametres) -> "Registre":
        if not p.fichier_elements.exists():
            log.warning("%s introuvable : lancez d'abord scripts/ingest.py", p.fichier_elements)
            return cls([], p.data_dir, p.corpus_dir)
        with p.fichier_elements.open(encoding="utf-8") as f:
            elements = [json.loads(l) for l in f if l.strip()]
        return cls(elements, p.data_dir, p.corpus_dir)

    def element(self, element_id: str) -> dict | None:
        return self.par_id.get(element_id)

    def document(self, document_id: str) -> dict | None:
        return self.documents.get(document_id)

    def chemin_image(self, element: dict) -> Path | None:
        return self.data_dir / element["image"] if element.get("image") else None

    def chemin_original(self, document: dict) -> Path:
        return self.corpus_dir / document["fichier"]


# --------------------------------------------------------------------------- miroirs

SQL_TABLE = """
CREATE TABLE IF NOT EXISTS elements (
    element_id     TEXT PRIMARY KEY,
    document_id    TEXT NOT NULL,
    version        TEXT,
    page           INTEGER,
    type_element   TEXT,
    equipement_id  TEXT[],
    famille        TEXT,
    groupes_acces  TEXT[] NOT NULL,
    titre          TEXT,
    langue         TEXT,
    usage_test     TEXT,
    fichier        TEXT,
    image          TEXT,
    texte          TEXT
);
CREATE INDEX IF NOT EXISTS elements_document ON elements (document_id);
CREATE INDEX IF NOT EXISTS elements_groupes ON elements USING GIN (groupes_acces);
"""

COLONNES_SQL = ["element_id", "document_id", "version", "page", "type_element", "equipement_id", "famille",
                "groupes_acces", "titre", "langue", "usage_test", "fichier", "image", "texte"]


def synchroniser_postgres(elements: list[dict], p: Parametres) -> None:
    if not p.database_url:
        log.info("DATABASE_URL absent : miroir PostgreSQL ignoré")
        return
    import psycopg

    placeholders = ", ".join(["%s"] * len(COLONNES_SQL))
    maj = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLONNES_SQL[1:])
    with psycopg.connect(p.database_url) as conn, conn.cursor() as cur:
        cur.execute(SQL_TABLE)
        cur.execute("TRUNCATE elements")
        cur.executemany(
            f"INSERT INTO elements ({', '.join(COLONNES_SQL)}) VALUES ({placeholders}) "
            f"ON CONFLICT (element_id) DO UPDATE SET {maj}",
            [[e.get(c) for c in COLONNES_SQL] for e in elements],
        )
    log.info("PostgreSQL : %d éléments synchronisés", len(elements))


def synchroniser_minio(elements: list[dict], p: Parametres) -> None:
    if not (p.minio_endpoint and p.minio_access_key and p.minio_secret_key):
        log.info("MinIO non configuré : miroir des fichiers ignoré")
        return
    from minio import Minio

    client = Minio(p.minio_endpoint, access_key=p.minio_access_key, secret_key=p.minio_secret_key,
                   secure=p.minio_secure)
    if not client.bucket_exists(p.minio_bucket):
        client.make_bucket(p.minio_bucket)
    envoyes = 0
    originaux = {e["fichier"] for e in elements}
    for rel in sorted(originaux):
        client.fput_object(p.minio_bucket, f"corpus/{rel}", str(p.corpus_dir / rel))
        envoyes += 1
    for e in elements:
        if e.get("image"):
            client.fput_object(p.minio_bucket, e["image"], str(p.data_dir / e["image"]), content_type="image/png")
            envoyes += 1
    log.info("MinIO : %d fichiers envoyés dans le bucket %s", envoyes, p.minio_bucket)
