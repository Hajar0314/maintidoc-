"""Lecture et validation de corpus/inventaire.csv (registre du corpus, livrable 1)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

COLONNES = [
    "document_id", "fichier", "titre", "famille_equipement", "equipement_id", "type_document",
    "version", "nb_pages", "langue", "format", "elements_visuels", "provenance", "licence",
    "genere_par_ia", "outil_ia", "verifie_par", "corrections", "groupe_acces", "usage_test", "remarques",
]
FORMATS = {"pdf_texte", "pdf_scanne", "image"}


class InventaireInvalide(Exception):
    pass


def liste(valeur: str) -> list[str]:
    """'a ; b;c' -> ['a', 'b', 'c']"""
    return [v.strip() for v in (valeur or "").split(";") if v.strip()]


@dataclass
class Document:
    document_id: str
    fichier: str
    titre: str
    famille: str
    equipement_id: list[str]
    type_document: str
    version: str
    nb_pages: int
    langue: str
    format: str
    groupes_acces: list[str]
    usage_test: str

    def metadonnees(self) -> dict:
        """Métadonnées recopiées dans chaque élément indexé."""
        return {
            "document_id": self.document_id,
            "titre": self.titre,
            "famille": self.famille,
            "equipement_id": self.equipement_id,
            "type_document": self.type_document,
            "version": self.version,
            "langue": self.langue,
            "format": self.format,
            "groupes_acces": self.groupes_acces,
            "usage_test": self.usage_test,
            "fichier": self.fichier,
        }


def charger_inventaire(corpus_dir: Path, verifier_fichiers: bool = True) -> list[Document]:
    corpus_dir = Path(corpus_dir)
    chemin = corpus_dir / "inventaire.csv"
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        lecteur = csv.DictReader(f)
        manquantes = [c for c in COLONNES if c not in (lecteur.fieldnames or [])]
        if manquantes:
            raise InventaireInvalide(f"Colonnes manquantes dans inventaire.csv : {manquantes}")
        lignes = list(lecteur)

    erreurs: list[str] = []
    documents: list[Document] = []
    vus: set[str] = set()
    for n, ligne in enumerate(lignes, start=2):
        did = (ligne["document_id"] or "").strip()
        if not did:
            erreurs.append(f"ligne {n} : document_id vide")
            continue
        if did in vus:
            erreurs.append(f"ligne {n} : document_id en double ({did})")
        vus.add(did)
        fmt = (ligne["format"] or "").strip()
        if fmt not in FORMATS:
            erreurs.append(f"{did} : format inconnu '{fmt}'")
        groupes = liste(ligne["groupe_acces"])
        if not groupes:
            erreurs.append(f"{did} : aucun groupe d'accès (le document serait inaccessible)")
        if verifier_fichiers and not (corpus_dir / ligne["fichier"]).is_file():
            erreurs.append(f"{did} : fichier introuvable {ligne['fichier']}")
        try:
            nb_pages = int(ligne["nb_pages"])
        except ValueError:
            nb_pages = 0
        documents.append(
            Document(
                document_id=did,
                fichier=ligne["fichier"].strip(),
                titre=ligne["titre"].strip(),
                famille=ligne["famille_equipement"].strip(),
                equipement_id=liste(ligne["equipement_id"]),
                type_document=ligne["type_document"].strip(),
                version=ligne["version"].strip(),
                nb_pages=nb_pages,
                langue=ligne["langue"].strip(),
                format=fmt,
                groupes_acces=groupes,
                usage_test=ligne["usage_test"].strip(),
            )
        )

    if verifier_fichiers:
        sur_disque = {
            str(p.relative_to(corpus_dir)).replace("\\", "/")
            for dossier in ("documents", "images")
            for p in (corpus_dir / dossier).rglob("*")
            if p.is_file() and not p.name.startswith(".")
        }
        inventories = {d.fichier for d in documents}
        for orphelin in sorted(sur_disque - inventories):
            erreurs.append(f"fichier absent de l'inventaire : {orphelin}")

    if erreurs:
        raise InventaireInvalide("Inventaire incohérent :\n  - " + "\n  - ".join(erreurs))
    return documents
