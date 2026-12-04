"""Assemblage des composants (utilisé par l'API, l'interface et les scripts)."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .acces.controle import Annuaire
from .config import Parametres, parametres
from .indexation.encodeurs import encodeur_images, encodeur_texte
from .indexation.index import client_qdrant
from .recherche.moteur import MoteurRecherche
from .stockage.registre import Registre


@dataclass
class Services:
    p: Parametres
    annuaire: Annuaire
    registre: Registre
    moteur: MoteurRecherche


def construire(p: Parametres, client=None, enc_texte=None, enc_images=None) -> Services:
    client = client or client_qdrant(p.qdrant_url)
    enc_texte = enc_texte or encodeur_texte(p.encodeur_texte_backend, p.modele_texte, p.device)
    enc_images = enc_images or encodeur_images(p.encodeur_images, p.device)
    return Services(
        p=p,
        annuaire=Annuaire.depuis_yaml(p.fichier_utilisateurs),
        registre=Registre.depuis_parametres(p),
        moteur=MoteurRecherche(client, p, enc_texte, enc_images),
    )


@lru_cache(maxsize=1)
def services_par_defaut() -> Services:
    return construire(parametres())
