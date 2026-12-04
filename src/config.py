"""Paramètres du projet, lus dans les variables d'environnement (fichier .env accepté).

Aucune valeur secrète n'a de défaut ici : les mots de passe PostgreSQL et MinIO
ne sont lus que depuis l'environnement (voir .env.example).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # python-dotenv est optionnel
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

RACINE = Path(__file__).resolve().parent.parent


def _env(nom: str, defaut: str | None = None) -> str | None:
    valeur = os.getenv(nom)
    return valeur if valeur not in (None, "") else defaut


def _bool(nom: str, defaut: bool) -> bool:
    valeur = _env(nom)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in {"1", "true", "oui", "yes", "on"}


@dataclass
class Parametres:
    # Chemins
    corpus_dir: Path = field(default_factory=lambda: Path(_env("MAINTIDOC_CORPUS", str(RACINE / "corpus"))))
    data_dir: Path = field(default_factory=lambda: Path(_env("MAINTIDOC_DATA", str(RACINE / "data"))))
    fichier_utilisateurs: Path = field(
        default_factory=lambda: Path(_env("MAINTIDOC_UTILISATEURS", str(RACINE / "config" / "utilisateurs.yaml")))
    )

    # Qdrant : URL du serveur (docker compose), ou "local:<dossier>" / ":memory:" sans serveur
    qdrant_url: str = field(default_factory=lambda: _env("QDRANT_URL", "http://localhost:6333"))
    collection_texte: str = field(default_factory=lambda: _env("QDRANT_COLLECTION_TEXTE", "maintidoc_texte"))
    collection_images: str = field(default_factory=lambda: _env("QDRANT_COLLECTION_IMAGES", "maintidoc_images"))

    # Modèles
    modele_texte: str = field(default_factory=lambda: _env("MODELE_TEXTE", "BAAI/bge-m3"))
    encodeur_images: str = field(default_factory=lambda: _env("ENCODEUR_IMAGES", "mclip"))  # mclip | openclip | factice
    encodeur_texte_backend: str = field(default_factory=lambda: _env("ENCODEUR_TEXTE", "bge-m3"))  # bge-m3 | factice
    device: str = field(default_factory=lambda: _env("DEVICE", "cpu"))

    # Ingestion
    moteur_ocr: str = field(default_factory=lambda: _env("MOTEUR_OCR", "tesseract"))  # tesseract | rapidocr
    moteur_ocr_photos: str = field(default_factory=lambda: _env("MOTEUR_OCR_PHOTOS", "rapidocr"))
    ocr_photos: bool = field(default_factory=lambda: _bool("OCR_PHOTOS", True))
    taille_passage: int = field(default_factory=lambda: int(_env("TAILLE_PASSAGE", "1000")))
    chevauchement: int = field(default_factory=lambda: int(_env("CHEVAUCHEMENT", "150")))
    dpi_pages: int = field(default_factory=lambda: int(_env("DPI_PAGES", "110")))
    dpi_ocr: int = field(default_factory=lambda: int(_env("DPI_OCR", "300")))

    # Recherche
    k_candidats: int = field(default_factory=lambda: int(_env("K_CANDIDATS", "20")))
    k_rrf: int = field(default_factory=lambda: int(_env("K_RRF", "60")))

    # Stockage optionnel (miroirs des métadonnées et des fichiers)
    database_url: str | None = field(default_factory=lambda: _env("DATABASE_URL"))
    minio_endpoint: str | None = field(default_factory=lambda: _env("MINIO_ENDPOINT"))
    minio_access_key: str | None = field(default_factory=lambda: _env("MINIO_ACCESS_KEY"))
    minio_secret_key: str | None = field(default_factory=lambda: _env("MINIO_SECRET_KEY"))
    minio_bucket: str = field(default_factory=lambda: _env("MINIO_BUCKET", "maintidoc"))
    minio_secure: bool = field(default_factory=lambda: _bool("MINIO_SECURE", False))

    @property
    def fichier_elements(self) -> Path:
        return self.data_dir / "elements.jsonl"

    @property
    def dossier_images(self) -> Path:
        return self.data_dir / "elements"


def parametres() -> Parametres:
    return Parametres()
