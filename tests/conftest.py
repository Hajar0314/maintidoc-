"""Fixtures : un mini-corpus synthétique indexé dans un Qdrant en mémoire.

Les tests n'ont besoin ni de GPU, ni de modèles, ni de serveur : ils utilisent
les encodeurs factices. Ce qui est testé, c'est le contrôle d'accès, pas la
qualité des embeddings.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.acces.controle import Annuaire, Utilisateur  # noqa: E402
from src.config import Parametres  # noqa: E402
from src.indexation.encodeurs import ImagesFactice, TexteFactice  # noqa: E402
from src.indexation.index import client_qdrant, indexer  # noqa: E402
from src.recherche.moteur import MoteurRecherche  # noqa: E402
from src.services import Services  # noqa: E402
from src.stockage.registre import Registre  # noqa: E402

TECH = ["techniciens_energie", "responsables"]
RESP = ["responsables"]
DOC_RESERVE = "bulletin_technique_ge01"


def _element(element_id, document_id, page, type_element, texte, groupes, image=None, fichier="x.pdf"):
    return {
        "element_id": element_id, "document_id": document_id, "titre": document_id, "version": "v1.0",
        "page": page, "type_element": type_element, "section": "", "equipement_id": ["GE-01"],
        "famille": "groupes_electrogenes", "groupes_acces": groupes, "langue": "fr", "usage_test": "normal",
        "fichier": fichier, "format": "pdf_texte", "texte": texte, "texte_index": texte, "image": image,
        "index_texte": bool(texte), "index_images": image is not None,
    }


@pytest.fixture()
def environnement(tmp_path):
    data = tmp_path / "data"
    (data / "elements").mkdir(parents=True)
    rouge = data / "elements" / "rouge.png"
    Image.new("RGB", (64, 64), (220, 30, 30)).save(rouge)
    bleu = data / "elements" / "bleu.png"
    Image.new("RGB", (64, 64), (30, 30, 220)).save(bleu)

    elements = [
        _element("codes_alarme_ge01#p1#tab1", "codes_alarme_ge01", 1, "tableau",
                 "GE-W04 LOW BATTERY avertissement batterie de démarrage sous 23,5 V", TECH),
        _element("manuel_ge01#p3#txt1", "manuel_ge01", 3, "passage",
                 "Voyant orange WARN : avertissement, consulter le code affiché", TECH),
        _element("manuel_ge01#p3#fig1", "manuel_ge01", 3, "figure", "Figure 3.1 écran LOW BATTERY", TECH,
                 image="elements/bleu.png"),
        # Document réservé au groupe responsables
        _element(f"{DOC_RESERVE}#p1#txt1", DOC_RESERVE, 1, "passage",
                 "Bulletin technique BT-2026-07 : chaîne GE-W04 vers GE-E01 retour d'expérience batterie", RESP),
        _element(f"{DOC_RESERVE}#p1#fig1", DOC_RESERVE, 1, "figure",
                 "Bulletin technique BT-2026-07 figure batterie GE-W04", RESP, image="elements/rouge.png"),
    ]
    p = Parametres()
    p.data_dir = data
    p.corpus_dir = tmp_path / "corpus"
    p.qdrant_url = ":memory:"
    p.k_candidats = 50

    utilisateurs = Annuaire({
        "tech_01": Utilisateur("tech_01", "Technicien", "technicien", ("techniciens_energie",)),
        "resp_01": Utilisateur("resp_01", "Responsable", "responsable", ("responsables",)),
        "sans_groupe": Utilisateur("sans_groupe", "Sans groupe", "", ()),
    })
    client = client_qdrant(":memory:")
    enc_t, enc_i = TexteFactice(), ImagesFactice()
    indexer(client, elements, p, enc_t, enc_i)
    services = Services(p=p, annuaire=utilisateurs, registre=Registre(elements, data, p.corpus_dir),
                        moteur=MoteurRecherche(client, p, enc_t, enc_i))
    return {"services": services, "elements": elements, "client": client, "rouge": rouge, "bleu": bleu}
