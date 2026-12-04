"""Encodeurs d'embeddings.

Texte  : BGE-M3 (BAAI/bge-m3, MIT), vecteurs denses 1024, normalisés.
Images : deux encodeurs texte-image multilingues compatibles CLIP, comparés
         dans scripts/benchmark_clip.py :
  - mclip    : sentence-transformers/clip-ViT-B-32-multilingual-v1 (texte, Apache 2.0)
               + clip-ViT-B-32 (images, poids OpenAI CLIP, MIT) ; même espace 512
  - openclip : open_clip xlm-roberta-base-ViT-B-32 / laion5b_s13b_b90k (MIT), 512
Factice : encodeurs déterministes sans modèle (sac de mots haché), pour les tests
          automatiques et l'intégration continue uniquement. Jamais en production.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from functools import lru_cache
from typing import Sequence

import numpy as np
from PIL import Image


def _normaliser(v: np.ndarray) -> np.ndarray:
    norme = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.clip(norme, 1e-12, None)


class EncodeurTexte:
    nom: str
    dimension: int

    def encoder(self, textes: Sequence[str]) -> np.ndarray:
        raise NotImplementedError


class EncodeurImages:
    """Projette textes et images dans le même espace."""

    nom: str
    dimension: int
    licence: str = ""

    def encoder_textes(self, textes: Sequence[str]) -> np.ndarray:
        raise NotImplementedError

    def encoder_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        raise NotImplementedError


# --------------------------------------------------------------------------- BGE-M3

class BGEM3(EncodeurTexte):
    dimension = 1024

    def __init__(self, modele: str = "BAAI/bge-m3", device: str = "cpu", batch_size: int = 16):
        from sentence_transformers import SentenceTransformer

        self.nom = modele
        self.batch_size = batch_size
        self._modele = SentenceTransformer(modele, device=device, model_kwargs={"use_safetensors": False})
        # 512 tokens suffisent pour des passages de ~1 000 caractères et limitent la mémoire
        self._modele.max_seq_length = 512
        self.dimension = self._modele.get_sentence_embedding_dimension() or 1024

    def encoder(self, textes: Sequence[str]) -> np.ndarray:
        return np.asarray(self._modele.encode(list(textes), batch_size=self.batch_size,
                                              normalize_embeddings=True, show_progress_bar=False))


# --------------------------------------------------------------------------- CLIP

class MClip(EncodeurImages):
    nom = "mclip"
    dimension = 512
    licence = "Apache 2.0 (encodeur texte) ; MIT (CLIP ViT-B/32)"

    def __init__(self, device: str = "cpu"):
        from sentence_transformers import SentenceTransformer

        self._images = SentenceTransformer("clip-ViT-B-32", device=device)
        self._textes = SentenceTransformer("sentence-transformers/clip-ViT-B-32-multilingual-v1", device=device)

    def encoder_textes(self, textes):
        return _normaliser(np.asarray(self._textes.encode(list(textes), show_progress_bar=False)))

    def encoder_images(self, images):
        return _normaliser(np.asarray(self._images.encode([i.convert("RGB") for i in images], batch_size=16,
                                                          show_progress_bar=False)))


class OpenClipXLMR(EncodeurImages):
    nom = "openclip"
    dimension = 512
    licence = "MIT (open_clip, poids LAION)"

    def __init__(self, device: str = "cpu", architecture: str = "xlm-roberta-base-ViT-B-32",
                 poids: str = "laion5b_s13b_b90k"):
        import open_clip
        import torch

        self._torch = torch
        self.device = device
        self._modele, _, self._pretraitement = open_clip.create_model_and_transforms(architecture, pretrained=poids,
                                                                                     device=device)
        self._modele.eval()
        self._tokenizer = open_clip.get_tokenizer(architecture)

    def encoder_textes(self, textes):
        with self._torch.no_grad():
            v = self._modele.encode_text(self._tokenizer(list(textes)).to(self.device))
        return _normaliser(v.float().cpu().numpy())

    def encoder_images(self, images):
        sorties = []
        with self._torch.no_grad():
            for i in range(0, len(images), 16):
                lot = self._torch.stack([self._pretraitement(im.convert("RGB")) for im in images[i:i + 16]])
                sorties.append(self._modele.encode_image(lot.to(self.device)).float().cpu().numpy())
        return _normaliser(np.concatenate(sorties)) if sorties else np.zeros((0, self.dimension))


# --------------------------------------------------------------------------- factices (tests)

def _jetons(texte: str) -> list[str]:
    texte = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", texte)


def _hacher(jetons: list[str], dimension: int) -> np.ndarray:
    v = np.zeros(dimension, dtype=np.float32)
    for j in jetons:
        h = int(hashlib.md5(j.encode()).hexdigest(), 16)
        v[h % dimension] += 1.0 if (h >> 64) % 2 else -1.0
    if not v.any():
        v[0] = 1.0
    return v


class TexteFactice(EncodeurTexte):
    nom = "factice-texte"
    dimension = 256

    def encoder(self, textes):
        return _normaliser(np.stack([_hacher(_jetons(t), self.dimension) for t in textes]))


class ImagesFactice(EncodeurImages):
    """Image -> histogramme de couleurs ; texte -> vecteur haché. Sert seulement aux tests."""

    nom = "factice-images"
    dimension = 64
    licence = "-"

    def encoder_textes(self, textes):
        return _normaliser(np.stack([_hacher(_jetons(t), self.dimension) for t in textes]))

    def encoder_images(self, images):
        vecteurs = []
        for im in images:
            petit = np.asarray(im.convert("RGB").resize((16, 16)), dtype=np.float32) / 255.0
            hist, _ = np.histogramdd(petit.reshape(-1, 3), bins=(4, 4, 4), range=[(0, 1)] * 3)
            vecteurs.append(hist.ravel().astype(np.float32) + 1e-3)
        return _normaliser(np.stack(vecteurs))


@lru_cache(maxsize=None)
def encodeur_texte(backend: str = "bge-m3", modele: str = "BAAI/bge-m3", device: str = "cpu") -> EncodeurTexte:
    if backend == "factice":
        return TexteFactice()
    return BGEM3(modele, device)


@lru_cache(maxsize=None)
def encodeur_images(nom: str = "mclip", device: str = "cpu") -> EncodeurImages:
    if nom == "mclip":
        return MClip(device)
    if nom == "openclip":
        return OpenClipXLMR(device)
    if nom == "factice":
        return ImagesFactice()
    raise ValueError(f"Encodeur d'images inconnu : {nom} (choix : mclip, openclip, factice)")
