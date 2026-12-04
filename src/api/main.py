"""API FastAPI de MaintiDoc (livrable 2 : recherche et accès aux pages et images).

Lancement : uvicorn src.api.main:app --port 8000

Authentification du prototype : en-tête X-Utilisateur portant l'identifiant d'un
utilisateur fictif de config/utilisateurs.yaml. Elle sera remplacée par un jeton
signé en semaine 4 ; le contrôle des groupes, lui, est déjà celui du système final.
"""
from __future__ import annotations

import io
import logging

import pymupdf
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image, UnidentifiedImageError

from ..acces.controle import AccesRefuse, Utilisateur, UtilisateurInconnu, verifier_acces
from ..recherche.moteur import CONFIGURATIONS
from ..services import Services, services_par_defaut

log = logging.getLogger("maintidoc.api")
TAILLE_MAX_PHOTO = 10 * 1024 * 1024  # 10 Mo


def creer_app(services: Services | None = None) -> FastAPI:
    app = FastAPI(title="MaintiDoc API", version="0.2-L2")
    app.state.services = services

    def svc(request: Request) -> Services:
        if request.app.state.services is None:
            request.app.state.services = services_par_defaut()
        return request.app.state.services

    def utilisateur_courant(x_utilisateur: str | None = Header(default=None),
                            s: Services = Depends(svc)) -> Utilisateur:
        try:
            return s.annuaire.get(x_utilisateur)
        except UtilisateurInconnu:
            raise HTTPException(status_code=401, detail="Utilisateur inconnu ou absent (en-tête X-Utilisateur)")

    def controler(utilisateur: Utilisateur, objet: dict, nature: str, identifiant: str) -> None:
        try:
            verifier_acces(utilisateur, objet)
        except AccesRefuse:
            # Journal : métadonnées seulement, aucun contenu (cahier des charges, section 9)
            log.warning("ACCES_REFUSE utilisateur=%s %s=%s", utilisateur.identifiant, nature, identifiant)
            raise HTTPException(status_code=403, detail="Accès refusé : ce document n'est pas autorisé pour vos groupes")

    @app.get("/sante")
    def sante():
        return {"statut": "ok"}

    @app.get("/utilisateurs")
    def utilisateurs(s: Services = Depends(svc)):
        return [{"identifiant": i, "groupes": list(s.annuaire.get(i).groupes)} for i in s.annuaire.identifiants()]

    @app.post("/search")
    async def search(
        question: str = Form(""),
        configuration: str = Form("multimodal"),
        k: int = Form(5),
        photo: UploadFile | None = File(None),
        utilisateur: Utilisateur = Depends(utilisateur_courant),
        s: Services = Depends(svc),
    ):
        if configuration not in CONFIGURATIONS:
            raise HTTPException(422, f"configuration doit valoir {CONFIGURATIONS}")
        if not 1 <= k <= 20:
            raise HTTPException(422, "k doit être compris entre 1 et 20")
        image = None
        if photo is not None and photo.filename:
            contenu = await photo.read(TAILLE_MAX_PHOTO + 1)
            if len(contenu) > TAILLE_MAX_PHOTO:
                raise HTTPException(413, "Photo trop volumineuse (10 Mo maximum)")
            try:
                image = Image.open(io.BytesIO(contenu)).convert("RGB")
            except UnidentifiedImageError:
                raise HTTPException(422, "Fichier photo illisible")
        if not question.strip() and image is None:
            raise HTTPException(422, "Une question ou une photo est nécessaire")
        resultats = s.moteur.rechercher(question, utilisateur, image, configuration, k)
        log.info("RECHERCHE utilisateur=%s configuration=%s photo=%s resultats=%d",
                 utilisateur.identifiant, configuration, image is not None, len(resultats))
        return {"utilisateur": utilisateur.identifiant, "configuration": configuration,
                "resultats": [r.to_dict() for r in resultats]}

    @app.get("/elements/{element_id}/image")
    def image_element(element_id: str, utilisateur: Utilisateur = Depends(utilisateur_courant),
                      s: Services = Depends(svc)):
        element = s.registre.element(element_id)
        if element is None:
            raise HTTPException(404, "Élément inconnu")
        controler(utilisateur, element, "element", element_id)
        chemin = s.registre.chemin_image(element)
        if chemin is None or not chemin.exists():
            raise HTTPException(404, "Cet élément n'a pas d'image")
        return FileResponse(chemin, media_type="image/png")

    @app.get("/documents/{document_id}/pages/{page}")
    def page_document(document_id: str, page: int, utilisateur: Utilisateur = Depends(utilisateur_courant),
                      s: Services = Depends(svc)):
        document = s.registre.document(document_id)
        if document is None:
            raise HTTPException(404, "Document inconnu")
        controler(utilisateur, document, "document", document_id)
        chemin = s.registre.chemin_original(document)
        if document.get("format") == "image":
            if page != 1:
                raise HTTPException(404, "Page inexistante")
            return FileResponse(chemin)
        with pymupdf.open(chemin) as doc:
            if not 1 <= page <= doc.page_count:
                raise HTTPException(404, "Page inexistante")
            png = doc[page - 1].get_pixmap(dpi=110).tobytes("png")
        return Response(content=png, media_type="image/png")

    @app.get("/documents/{document_id}/fichier")
    def fichier_document(document_id: str, utilisateur: Utilisateur = Depends(utilisateur_courant),
                         s: Services = Depends(svc)):
        document = s.registre.document(document_id)
        if document is None:
            raise HTTPException(404, "Document inconnu")
        controler(utilisateur, document, "document", document_id)
        return FileResponse(s.registre.chemin_original(document))

    return app


app = creer_app()
