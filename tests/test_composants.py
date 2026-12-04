"""Tests unitaires : fusion RRF, découpage, inventaire, métriques."""
from __future__ import annotations

from pathlib import Path

import pytest

from src.ingestion.decoupage import Bloc, decouper
from src.ingestion.inventaire import charger_inventaire
from src.recherche.fusion import rrf
from src.recherche.metriques import evaluer_classement, parser_attendus

CORPUS = Path(__file__).resolve().parent.parent / "corpus"


def test_rrf_favorise_les_elements_presents_dans_plusieurs_listes():
    fusion = rrf({"texte": ["a", "b", "c"], "images": ["c", "d"]}, k=60)
    assert fusion[0][0] == "c"
    assert fusion[0][2] == {"texte": 3, "images": 1}
    assert [f[0] for f in fusion] == ["c", "a", "b", "d"]


def test_rrf_ignore_les_doublons_dans_une_liste():
    fusion = dict((i, s) for i, s, _ in rrf({"t": ["a", "a", "b"]}, k=60))
    assert fusion["a"] == pytest.approx(1 / 61)


def test_decoupage_respecte_titres_et_taille():
    blocs = [Bloc("1. Démarrage", titre=True), Bloc("Phrase. " * 300), Bloc("2. Arrêt", titre=True), Bloc("Court texte d'arrêt du groupe.")]
    passages = decouper(blocs, taille=500, chevauchement=50)
    assert all(len(p.texte) <= 500 + len("1. Démarrage") + 60 for p in passages)
    assert passages[-1].section == "2. Arrêt"
    assert passages[0].texte.startswith("1. Démarrage")


def test_parser_attendus():
    assert parser_attendus("manuel_ge01 p.3 ; codes_alarme_ge01 p.1") == [("manuel_ge01", 3), ("codes_alarme_ge01", 1)]
    assert parser_attendus("photo_ge01_04_high_coolant_stop") == [("photo_ge01_04_high_coolant_stop", None)]
    assert parser_attendus("aucun (accès refusé)") == []


def test_metriques_rang():
    resultats = [("x", 1), ("manuel_ge01", 2), ("manuel_ge01", 3)]
    rang = evaluer_classement(resultats, [("manuel_ge01", 3)])
    assert rang == 3


@pytest.mark.skipif(not (CORPUS / "inventaire.csv").exists(), reason="corpus absent")
def test_inventaire_du_depot_coherent():
    documents = charger_inventaire(CORPUS)
    assert len(documents) >= 30
    assert all(d.groupes_acces for d in documents)
