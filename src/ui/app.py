"""Page de test Streamlit : recherche multimodale et ouverture de pages.

Lancement : streamlit run src/ui/app.py   (l'API doit tourner sur MAINTIDOC_API)
"""
from __future__ import annotations

import os
from urllib.parse import quote

import httpx
import streamlit as st

API = os.getenv("MAINTIDOC_API", "http://localhost:8000")

st.set_page_config(page_title="MaintiDoc · recherche", layout="wide")
st.title("MaintiDoc · recherche multimodale")
st.caption("Livrable 2 : recherche sourcée filtrée par groupe d'accès. La réponse rédigée par le VLM arrive en semaine 3.")


@st.cache_data(ttl=60)
def utilisateurs():
    return httpx.get(f"{API}/utilisateurs", timeout=10).json()


try:
    liste = utilisateurs()
except httpx.HTTPError as exc:
    st.error(f"API injoignable sur {API} : {exc}")
    st.stop()

with st.sidebar:
    choix = st.selectbox("Utilisateur fictif", [u["identifiant"] for u in liste],
                         format_func=lambda i: f"{i} ({', '.join(next(u['groupes'] for u in liste if u['identifiant'] == i))})")
    configuration = st.radio("Configuration", ["multimodal", "texte"],
                             help="texte : index BGE-M3 seul ; multimodal : texte + images fusionnés (RRF)")
    k = st.slider("Nombre de résultats", 1, 10, 5)

entetes = {"X-Utilisateur": choix}
onglet_recherche, onglet_page = st.tabs(["Recherche", "Ouvrir une page"])

with onglet_recherche:
    question = st.text_input("Question", placeholder="Que signifie le voyant orange sur le panneau du groupe ?")
    photo = st.file_uploader("Photo (facultative)", type=["jpg", "jpeg", "png"])
    if st.button("Rechercher", type="primary"):
        fichiers = {"photo": (photo.name, photo.getvalue(), photo.type)} if photo else None
        r = httpx.post(f"{API}/search", data={"question": question, "configuration": configuration, "k": k},
                       files=fichiers, headers=entetes, timeout=120)
        if r.status_code != 200:
            st.error(f"{r.status_code} : {r.json().get('detail')}")
        else:
            resultats = r.json()["resultats"]
            if photo:
                st.image(photo, caption="Photo de la question", width=260)
            if not resultats:
                st.info("Aucun résultat parmi les documents autorisés pour cet utilisateur.")
            for res in resultats:
                with st.container(border=True):
                    col_img, col_txt = st.columns([1, 3])
                    if res["image"]:
                        img = httpx.get(f"{API}/elements/{quote(res['element_id'], safe='')}/image",
                                        headers=entetes, timeout=30)
                        if img.status_code == 200:
                            col_img.image(img.content)
                    col_txt.markdown(f"**#{res['rang']} · {res['titre']}**  \n"
                                     f"`{res['document_id']}` · page {res['page']} · {res['type_element']} · "
                                     f"score RRF {res['score']:.4f}  \n"
                                     f"Listes : {', '.join(f'{n} (rang {r_})' for n, r_ in res['sources'].items())}")
                    if res["extrait"]:
                        col_txt.text(res["extrait"])

with onglet_page:
    st.write("Ouvre une page d'un document : l'API vérifie les droits de l'utilisateur sélectionné.")
    document_id = st.text_input("document_id", value="bulletin_technique_ge01")
    page = st.number_input("Page", min_value=1, value=1)
    if st.button("Ouvrir"):
        r = httpx.get(f"{API}/documents/{quote(document_id, safe='')}/pages/{int(page)}", headers=entetes, timeout=30)
        if r.status_code == 200:
            st.image(r.content, caption=f"{document_id}, page {int(page)}")
        else:
            st.error(f"{r.status_code} : {r.json().get('detail')}")
