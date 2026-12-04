"""Moteurs d'OCR locaux, interchangeables (benchmark : scripts/benchmark_ocr.py).

- tesseract : binaire Tesseract 5 + pytesseract, langues fra+eng (Apache 2.0)
- rapidocr  : RapidOCR (modèles PaddleOCR au format ONNX, Apache 2.0)
- easyocr   : EasyOCR (Apache 2.0), optionnel, télécharge ses modèles au 1er lancement
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image


class MoteurOCR:
    nom = "abstrait"

    def lire(self, image: Image.Image) -> str:
        raise NotImplementedError


class TesseractOCR(MoteurOCR):
    nom = "tesseract"

    def __init__(self, langues: str = "fra+eng"):
        import os

        import pytesseract

        # Windows : chemin du binaire si Tesseract n'est pas dans le PATH
        if os.getenv("TESSERACT_CMD"):
            pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]
        self._pt = pytesseract
        self.langues = langues

    def lire(self, image: Image.Image) -> str:
        # psm 3 : segmentation automatique de la page (paragraphes, colonnes)
        return self._pt.image_to_string(image.convert("RGB"), lang=self.langues, config="--psm 3")


class RapidOCR(MoteurOCR):
    nom = "rapidocr"

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR as _Rapid

        self._moteur = _Rapid()

    def lire(self, image: Image.Image) -> str:
        import numpy as np

        resultat, _ = self._moteur(np.array(image.convert("RGB")))
        if not resultat:
            return ""
        # resultat : [[boite, texte, confiance], ...] ; on regroupe par ligne (ordonnée)
        lignes: list[tuple[float, float, str]] = []
        for boite, texte, _conf in resultat:
            y = sum(p[1] for p in boite) / 4
            x = min(p[0] for p in boite)
            lignes.append((y, x, texte))
        lignes.sort()
        sortie, y_prec, ligne = [], None, []
        for y, x, texte in lignes:
            if y_prec is not None and abs(y - y_prec) > 12:
                sortie.append(" ".join(t for _, t in sorted(ligne)))
                ligne = []
            ligne.append((x, texte))
            y_prec = y
        if ligne:
            sortie.append(" ".join(t for _, t in sorted(ligne)))
        return "\n".join(sortie)


class EasyOCR(MoteurOCR):
    nom = "easyocr"

    def __init__(self):
        import easyocr

        self._lecteur = easyocr.Reader(["fr", "en"], gpu=False, verbose=False)

    def lire(self, image: Image.Image) -> str:
        import numpy as np

        return "\n".join(self._lecteur.readtext(np.array(image.convert("RGB")), detail=0, paragraph=True))


MOTEURS = {"tesseract": TesseractOCR, "rapidocr": RapidOCR, "easyocr": EasyOCR}


@lru_cache(maxsize=None)
def moteur_ocr(nom: str) -> MoteurOCR:
    if nom not in MOTEURS:
        raise ValueError(f"Moteur OCR inconnu : {nom} (choix : {', '.join(MOTEURS)})")
    return MOTEURS[nom]()
