"""Découpage du texte en passages recherchables.

Choix retenus (justifiés dans le rapport) :
- un passage ne traverse jamais une page : chaque citation désigne une page exacte ;
- on coupe d'abord selon la structure (titres de section détectés par la police),
  puis par paragraphes, et seulement en dernier recours par phrases ;
- taille cible ~1 000 caractères (~250 tokens BGE-M3) : assez pour contenir une
  consigne complète, assez court pour que l'embedding reste précis ;
- chevauchement de ~150 caractères entre deux passages d'une même section,
  pour ne pas couper une consigne de sa condition ;
- le titre de la section est répété en tête de chaque passage (contexte).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_FIN_PHRASE = re.compile(r"(?<=[.!?;:])\s+")


@dataclass
class Bloc:
    texte: str
    titre: bool = False


@dataclass
class Passage:
    texte: str
    section: str


def nettoyer(texte: str) -> str:
    texte = texte.replace("­", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    texte = re.sub(r"-\n(?=[a-zà-ÿ])", "", texte)  # césure en fin de ligne
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\s*\n\s*", "\n", texte)
    return texte.strip()


def _decouper_long(texte: str, taille: int) -> list[str]:
    """Coupe un paragraphe trop long par phrases, puis par mots si nécessaire."""
    morceaux, courant = [], ""
    for phrase in _FIN_PHRASE.split(texte):
        if len(phrase) > taille:
            mots, ligne = phrase.split(), ""
            for mot in mots:
                if len(ligne) + len(mot) + 1 > taille and ligne:
                    morceaux.append(ligne)
                    ligne = ""
                ligne = f"{ligne} {mot}".strip()
            phrase = ligne
        if len(courant) + len(phrase) + 1 > taille and courant:
            morceaux.append(courant)
            courant = ""
        courant = f"{courant} {phrase}".strip()
    if courant:
        morceaux.append(courant)
    return morceaux


def _queue(texte: str, n: int) -> str:
    """Fin du passage précédent (chevauchement), coupée sur un début de mot."""
    if n <= 0 or len(texte) <= n:
        return ""
    queue = texte[-n:]
    espace = queue.find(" ")
    return queue[espace + 1:] if espace >= 0 else queue


def decouper(blocs: list[Bloc], taille: int = 1000, chevauchement: int = 150, min_caracteres: int = 20) -> list[Passage]:
    passages: list[Passage] = []
    section = ""
    courant = ""

    def emettre() -> None:
        nonlocal courant
        texte = courant.strip()
        if len(texte) >= min_caracteres:
            prefixe = f"{section}\n" if section and not texte.startswith(section) else ""
            passages.append(Passage(texte=prefixe + texte, section=section))
        courant = ""

    for bloc in blocs:
        texte = nettoyer(bloc.texte)
        if not texte:
            continue
        if bloc.titre and len(texte) <= 150:
            emettre()
            section = texte.replace("\n", " ")
            continue
        for morceau in _decouper_long(texte, taille) if len(texte) > taille else [texte]:
            if courant and len(courant) + len(morceau) + 1 > taille:
                precedent = courant
                emettre()
                courant = _queue(precedent, chevauchement)
            courant = f"{courant}\n{morceau}".strip()
    emettre()
    return passages
