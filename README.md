# MaintiDoc : assistant documentaire multimodal pour la maintenance

**Livrable 2 : RAG multimodal (ingestion, recherche et contrôle d'accès)** · tag `v0.2-L2`
Équipe BELHACHMI-LANOUARI-ZIDANI · Module IA générative multimodale, EMSI 2026

Le livrable 2 découpe et indexe le corpus en texte et en images. Pour une question,
avec ou sans photo, la recherche renvoie les passages, tableaux, figures et photos les
plus pertinents. Elle cherche **uniquement parmi les documents autorisés pour
l'utilisateur**. La génération de la réponse par le modèle vision-langage arrive en
semaine 3. Le cadrage du livrable 1 est dans [`docs/livrable1_README.md`](docs/livrable1_README.md).

## Installation

Prérequis : Python 3.11 à 3.13, Docker, et Tesseract 5 avec les langues `fra` et `eng`.
Pour installer Tesseract : `apt install tesseract-ocr tesseract-ocr-fra` (Linux),
`brew install tesseract tesseract-lang` (macOS), ou le programme d'installation UB Mannheim (Windows).

```bash
git clone <url-du-depot> maintidoc && cd maintidoc
python -m venv .venv && source .venv/bin/activate     # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # compléter si besoin, ne jamais committer .env
docker compose up -d qdrant                            # Qdrant sur http://localhost:6333
```

Au premier lancement, les modèles sont téléchargés depuis Hugging Face : environ 2,3 Go
pour BGE-M3 et 1 Go par encodeur CLIP.

Pour lancer aussi les miroirs PostgreSQL (métadonnées) et MinIO (fichiers) :
renseigner leurs variables dans `.env`, puis lancer `docker compose --profile stockage up -d`.

## Commandes

| Étape | Commande |
|---|---|
| Ingestion et indexation complètes | `python scripts/ingest.py --corpus corpus/` |
| Commencer petit (5 documents) | `python scripts/ingest.py --corpus corpus/ --limite 5` |
| Extraction seule, sans Qdrant | `python scripts/ingest.py --corpus corpus/ --sans-index` |
| Réindexer sans réextraire | `python scripts/ingest.py --index-seul` |
| Sans serveur Qdrant | ajouter `--qdrant local:data/qdrant` à chaque commande |
| API | `uvicorn src.api.main:app --port 8000` |
| Page de test | `streamlit run src/ui/app.py` |
| Tests du contrôle d'accès | `pytest tests/` |
| Évaluation (2 configurations, Recall@5, MRR@10) | `python scripts/evaluer_recherche.py` |
| Benchmark OCR | `python scripts/benchmark_ocr.py` |
| Benchmark encodeurs texte-image | `python scripts/benchmark_clip.py` |

Exemple d'appel à l'API :

```bash
curl -X POST http://localhost:8000/search -H "X-Utilisateur: tech_01" \
     -F "question=Que signifie ce voyant orange ?" -F "configuration=multimodal" \
     -F "photo=@corpus/images/famille_1/photo_ge01_05_low_battery_angle.jpg"
```

## Modèles et outils

| Composant | Outil retenu | Licence | Remarque |
|---|---|---|---|
| Extraction PDF | PyMuPDF 2.2 | AGPL-3.0 | imposé ; licence à mentionner dans le rapport |
| OCR (documents scannés) | Tesseract 5 (`fra+eng`) | Apache 2.0 | comparé à RapidOCR, voir `eval/benchmark_outils.csv` |
| OCR (écrans des photos) | RapidOCR (ONNX) | Apache 2.0 | nettement meilleur sur les écrans photographiés |
| Embeddings texte | `BAAI/bge-m3` (dense, 1 024 dim.) | MIT | imposé |
| Encodeur texte-image | `mclip` : `clip-ViT-B-32-multilingual-v1` + `clip-ViT-B-32` (512 dim.) | Apache 2.0 / MIT | comparé à `openclip` (`xlm-roberta-base-ViT-B-32`, LAION) |
| Base vectorielle | Qdrant 1.20 (serveur), qdrant-client 1.20 | Apache 2.0 | 2 collections : `maintidoc_texte`, `maintidoc_images` |
| API / interface | FastAPI / Streamlit | MIT / Apache 2.0 | |

**Temps d'indexation du corpus** (149 fichiers, 2 098 éléments), mesuré sur l'ordinateur portable de l'équipe, en CPU seul : extraction et OCR 930 s, index texte BGE-M3 3 246 s (1 524 points), index images `mclip` 122 s (810 points), soit environ 72 minutes au total. Valeurs issues de `data/mesures_ingestion.json`.
`data/mesures_ingestion.json`, écrit à chaque exécution de `ingest.py`, sur la machine
de l'équipe (*préciser CPU/GPU*). Sur une machine de test à 2 cœurs CPU, l'extraction
et l'OCR seuls ont pris environ 7 minutes, sans les embeddings.

## Fonctionnement

**Ingestion** (`src/ingestion/`). Les métadonnées de chaque élément viennent de
`corpus/inventaire.csv`. L'inventaire est validé au démarrage : un fichier manquant ou
non inventorié arrête l'ingestion.

| Format | Traitement | Éléments produits |
|---|---|---|
| `pdf_texte` | texte par blocs (en-têtes et pieds répétés retirés), tableaux PyMuPDF en Markdown, figures matricielles et schémas vectoriels détourés en PNG | `passage`, `tableau`, `figure`, `page` |
| `pdf_scanne` | rendu à 300 dpi puis OCR | `texte_ocr`, `page` |
| `image` | photo conservée, OCR des écrans et des plaques | `photo` |

Découpage des passages :
- un passage ne traverse jamais une page, donc toute citation désigne une page exacte ;
- coupe d'abord aux titres de section, puis aux paragraphes, puis aux phrases ;
- environ 1 000 caractères par passage, avec un chevauchement de 150 caractères ;
- chaque passage indexé est précédé du titre du document et de sa section.

Identifiant d'élément : `<document_id>#p<page>#<type><n>`, par exemple `manuel_ge01#p3#fig2`.
Il est repris tel quel dans les citations.

**Recherche** (`src/recherche/`). Trois listes sont interrogées :
- texte → index texte (BGE-M3) ;
- texte → index images (CLIP) ;
- photo → index images (CLIP), si une photo est fournie.

Les listes sont fusionnées par Reciprocal Rank Fusion (k = 60), puis les 5 meilleurs
résultats sont renvoyés avec le document, la page, l'élément, un extrait ou une
miniature, et le score. La configuration `texte` n'utilise que la première liste.

**Contrôle d'accès** (`src/acces/`, `config/utilisateurs.yaml`) :
- le filtre `groupes_acces` est passé à Qdrant **dans la requête**, donc un élément interdit n'est jamais candidat ;
- l'ouverture d'une image (`/elements/{id}/image`), d'une page (`/documents/{id}/pages/{n}`) ou d'un fichier est vérifiée par le registre des métadonnées, et renvoie 403 si elle est interdite ;
- tout refus est journalisé, sans contenu.

| Utilisateur | Groupe | Documents |
|---|---|---|
| `tech_01`, `tech_02` | `techniciens_energie` | tous sauf `bulletin_technique_ge01` |
| `resp_01` | `responsables` | tous |

## Évaluation

- `eval/questions_test.csv` : 20 questions au format de la consigne. Les photos des questions doivent de préférence être **différentes** des photos indexées (autre cadrage, recadrage), sinon la recherche par photo se retrouve elle-même.
- `eval/questions_figures.csv` : questions en français pour le benchmark des encodeurs texte-image.
- `eval/ocr_reference/<document_id>_p<page>.txt` : transcriptions manuelles des pages scannées, qui servent au calcul du CER du benchmark OCR.
- Sorties : `eval/resultats_evaluation.csv`, `eval/metriques_recherche.json` et `eval/benchmark_outils.csv`.

## Structure

```
config/utilisateurs.yaml     utilisateurs fictifs et groupes
src/ingestion/               inventaire, extraction PyMuPDF, OCR, découpage
src/indexation/              encodeurs (BGE-M3, CLIP) et collections Qdrant
src/recherche/               moteur, fusion RRF, métriques
src/acces/                   annuaire, filtre Qdrant, vérification d'accès
src/stockage/                registre des éléments, miroirs PostgreSQL et MinIO
src/api/ · src/ui/           FastAPI (POST /search) et page Streamlit
scripts/                     ingest.py, evaluer_recherche.py, benchmark_ocr.py, benchmark_clip.py
tests/                       test_acces.py (contrôle d'accès), test_composants.py
eval/                        questions, résultats, benchmarks
docs/diagrammes/ · docs/veille/
corpus/                      documents, images, inventaire.csv, prompts_corpus.md
```

`data/` (éléments extraits, images, index local) est régénéré par `ingest.py` et n'est pas versionné.
Aucun secret n'est versionné : voir `.env.example`.
