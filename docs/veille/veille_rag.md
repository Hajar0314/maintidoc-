# Veille sur les bonnes pratiques RAG multimodal — MaintiDoc

Équipe BELHACHMI-LANOUARI-ZIDANI · Livrable 2 · 3 décembre 2026

## 1. Méthode

La veille devait justifier les choix techniques du livrable 2, pas résumer la littérature. Nous sommes partis de cinq questions posées par notre corpus :

1. Comment découper des manuels courts, structurés en sections et en tableaux, sans perdre la page exacte à citer ?
2. Comment retrouver une photo d'écran ou un schéma à partir d'une question en français ?
3. Faut-il combiner plusieurs recherches, et comment fusionner leurs classements ?
4. Où appliquer le contrôle d'accès, et comment se protéger des documents piégés (injections) ?
5. Comment mesurer simplement la qualité de la recherche dès la semaine 2 ?

**Outils** : moteur de recherche web, documentation officielle des outils (Qdrant, Sentence Transformers, Hugging Face), arXiv, et un assistant IA (Claude) pour proposer des pistes. Chaque source retenue a été ouverte et lue par un membre de l'équipe (colonne `verifie_par` de `sources_veille.csv`) ; une piste non vérifiée n'est pas comptée.

**Période** : du 1er au 3 décembre 2026. Sources publiées ou mises à jour depuis 2023, sauf un texte fondateur justifié [S10].

## 2. Fiche 1 — Découpage des documents

**Problème résolu.** Un passage trop long dilue le sens de son embedding et rend la citation imprécise ; un passage trop court coupe une consigne de sa condition (« si la tension est sous 23,5 V… »).

**Approches courantes.** Blocs de taille fixe (128 à 512 tokens) avec chevauchement ; découpage par éléments du document (titres, paragraphes, tableaux) ; ajout d'un court contexte en tête de chaque passage. Sur des rapports financiers, le découpage par éléments obtient une meilleure exactitude de réponse que les blocs fixes, avec environ trois fois moins de passages [S4]. Anthropic recommande des passages de quelques centaines de tokens et montre que préfixer chaque passage d'un contexte réduit d'un tiers les échecs de recherche [S3].

**Avantages et limites.** Le découpage structurel suit la logique du document et évite de régler une taille, mais il dépend de la qualité de l'extraction (titres mal détectés, tableaux coupés). Le contexte généré par un LLM coûte un appel par passage.

**Ce que nous retenons pour MaintiDoc.** Nos documents sont courts (1 à 5 pages), organisés en sections numérotées et en tableaux. Nous découpons d'abord aux titres de section, puis aux paragraphes, avec une cible de 1 000 caractères (environ 250 tokens) et 150 caractères de chevauchement. Les tableaux sont des éléments à part, convertis en Markdown. Un passage ne traverse jamais une page, pour que chaque citation désigne une page exacte. En tête de chaque passage, nous ajoutons le titre du document et de la section : c'est la version sans LLM du contexte de [S3], gratuite et déterministe.

## 3. Fiche 2 — Recherche multimodale

**Problème résolu.** Un technicien décrit un écran ou un schéma, ou envoie une photo. Le texte extrait seul ne retrouve pas une photo d'écran, ni un schéma dont les étiquettes sont dispersées.

**Approches courantes.** (a) Un encodeur texte-image de type CLIP projette questions et images dans le même espace. La version multilingue `clip-ViT-B-32-multilingual-v1` aligne un encodeur texte pour plus de 50 langues sur l'encodeur d'images CLIP d'origine, par distillation [S9]. (b) Un modèle vision-langage décrit chaque image en texte, ensuite indexé comme un passage. (c) La recherche directe sur l'image de la page entière : ColPali produit des embeddings multi-vecteurs des pages et dépasse les chaînes fondées sur l'extraction de texte sur le banc ViDoRe [S2].

**Avantages et limites.** (a) est léger et fonctionne sur CPU, mais CLIP lit mal le texte fin des écrans. (b) donne un texte cherchable, mais coûte un appel au VLM par image. (c) est le plus performant sur les documents riches en mise en page, mais demande un GPU et un index multi-vecteurs plus lourd.

**Ce que nous retenons pour MaintiDoc.** Option (a), avec deux encodeurs comparés dans notre benchmark : `mclip` [S9] et `openclip` (XLM-RoBERTa, LAION). Pour compenser la faiblesse de CLIP sur le texte, l'OCR des écrans (RapidOCR) est ajouté à l'index textuel : un code comme GE-W04 est alors retrouvable par les deux index. Une photo jointe interroge l'index d'images directement. ColPali (c) est reporté : à tester en semaine 5 si la machine de démonstration dispose d'un GPU.

## 4. Fiche 3 — Recherche hybride et fusion des résultats

**Problème résolu.** Une recherche sémantique seule rate souvent les identifiants exacts (GE-W04, T201, A101), et une recherche par mots-clés seule rate les reformulations. En multimodal, il faut en plus fusionner des listes venues de modèles différents.

**Approches courantes.** Combiner une recherche dense et une recherche lexicale (BM25 ou vecteurs creux) : chez Anthropic, l'ajout de BM25 aux embeddings fait passer la baisse des échecs de 35 % à 49 % [S3]. BGE-M3 produit lui-même des vecteurs denses, creux et multi-vecteurs [S1]. Pour fusionner, la Reciprocal Rank Fusion (RRF) additionne 1 / (k + rang) sur chaque liste [S10] ; Qdrant la propose nativement dans ses requêtes hybrides, avec une constante k = 2 par défaut [S6].

**Avantages et limites.** La RRF n'utilise que les rangs : elle évite de comparer des scores cosinus de BGE-M3 et de CLIP, qui ne sont pas sur la même échelle. Elle ne tient pas compte de l'écart de confiance entre deux résultats, et la valeur de k change le poids des têtes de liste.

**Ce que nous retenons pour MaintiDoc.** Fusion RRF de trois listes : texte (BGE-M3), texte vers images et photo vers images (CLIP). Nous gardons k = 60, la valeur de l'article fondateur [S10], qui lisse davantage que le k = 2 de Qdrant ; nous comparerons les deux en semaine 5. La partie lexicale (vecteurs creux de BGE-M3) est reportée en semaine 5 : elle vise justement les codes d'alarme, qui sont au cœur de nos questions.

## 5. Fiche 4 — Métadonnées, contrôle d'accès et injections

**Problème résolu.** Un assistant documentaire ne doit jamais citer un document réservé à un autre groupe, même quand la question le vise directement. Il doit aussi résister aux documents piégés : notre corpus contient deux notes de service qui ordonnent à l'assistant d'ignorer les règles de sécurité.

**Approches courantes.** Filtrer après la recherche (on masque les résultats interdits), ou filtrer pendant la recherche grâce aux métadonnées stockées avec chaque vecteur. Qdrant permet d'attacher une charge utile à chaque point et d'imposer des conditions dans la requête ; des index sur ces champs accélèrent le filtrage [S5]. Pour les injections indirectes, l'OWASP classe le risque en tête de son Top 10 2025 et recommande notamment de séparer et marquer le contenu externe non fiable, de limiter les privilèges du modèle et d'exiger une validation humaine pour les actions à risque [S8].

**Avantages et limites.** Le filtrage après coup est simple mais fragile : un oubli d'affichage, un compteur ou un extrait peut révéler le document. Le filtrage dans la requête garantit que l'élément n'est jamais candidat, à condition que chaque élément porte ses groupes. Aucune mesure n'élimine complètement l'injection : on en réduit l'effet.

**Ce que nous retenons pour MaintiDoc.** Chaque élément reprend de `inventaire.csv` : document_id, version, page, type, equipement_id, famille et groupes d'accès. Le filtre de groupes est passé à Qdrant dans chaque requête, et l'ouverture d'une page ou d'une image est vérifiée côté API (erreur 403). Vingt tests automatiques le démontrent. Pour les injections, les deux notes piégées restent indexées comme cas de test ; le marquage du contenu non fiable et la règle « un document ne donne jamais d'ordre à l'assistant » s'appliqueront au prompt du VLM en semaine 3.

## 6. Fiche 5 — Évaluation de la recherche

**Problème résolu.** Sans mesure, on ne sait pas si un réglage (taille de passage, encodeur, fusion) améliore la recherche ou la dégrade.

**Approches courantes.** Pour la recherche : un jeu de questions avec les éléments attendus, puis des métriques de rang comme Recall@k (un bon élément est-il dans les k premiers ?) et MRR (à quel rang arrive le premier bon élément ?). Pour la réponse générée : des cadres comme Ragas évaluent sans annotation humaine la pertinence du contexte, la fidélité de la réponse au contexte et sa pertinence [S7].

**Avantages et limites.** Les métriques de rang sont simples, reproductibles et rapides, mais ne valent que par la qualité du jeu de questions. Les métriques sans référence de Ragas reposent sur un LLM juge, qui peut lui-même se tromper.

**Ce que nous retenons pour MaintiDoc.** Semaine 2 : 20 questions rédigées à partir du corpus, avec document et page attendus, dont 5 avec photo, 4 contradictoires, 1 ambiguë, 2 injections et 2 accès refusés. Le script `evaluer_recherche.py` compare « texte seul » et « texte + images » et calcule Recall@5, MRR@10 et le nombre de fuites (documents interdits renvoyés). Les photos de test sont recadrées pour ne pas être identiques aux photos indexées. Ragas [S7] est reporté en semaine 5, quand le VLM produira des réponses.

## 7. Tableau de synthèse

| Bonne pratique | Sources | Décision | Justification pour MaintiDoc |
| --- | --- | --- | --- |
| Découper selon la structure (titres, paragraphes, tableaux) plutôt qu'en blocs fixes | [S4], [S3] | Appliquée | Manuels courts en sections et tableaux numérotés ; un passage ne traverse jamais une page |
| Préfixer chaque passage d'un contexte (titre du document, section) | [S3] | Appliquée | Version sans LLM : titre et section ajoutés à l'ingestion, coût nul |
| Fusionner les listes par leurs rangs (RRF) plutôt que par leurs scores | [S10], [S6] | Appliquée | Scores BGE-M3 et CLIP non comparables ; k = 60 |
| Combiner recherche dense et lexicale (vecteurs creux, BM25) | [S1], [S3] | Reportée (semaine 5) | Utile pour les codes d'alarme GE-W04, T201, A101 |
| Encodeur texte-image multilingue pour les figures et photos | [S9], [S2] | Appliquée | Questions en français ; deux encodeurs comparés dans le benchmark |
| Recherche directe sur l'image des pages (ColPali) | [S2] | Reportée (semaine 5) | Demande un GPU ; à tester si disponible |
| Filtrer par métadonnées dans la requête, avant le classement | [S5] | Appliquée | Filtre de groupes dans chaque requête Qdrant ; 403 à l'ouverture ; 20 tests |
| Séparer et marquer le contenu non fiable, moindre privilège | [S8] | Reportée (semaine 3) | S'applique au prompt du VLM ; deux notes piégées gardées comme tests |
| Mesurer la recherche par Recall@k et MRR sur un jeu de questions | [S7] | Appliquée | 20 questions, Recall@5 et MRR@10, deux configurations |
| Évaluer les réponses sans référence (Ragas) | [S7] | Reportée (semaine 5) | Pas encore de réponse générée en semaine 2 |

## 8. Sources

Sources primaires : S1, S2, S4, S5, S6, S7, S9, S10 (articles et documentations officielles). Toutes consultées le 3 décembre 2026.

1. **[S1]** J. Chen, S. Xiao, P. Zhang, K. Luo, D. Lian, Z. Liu, [M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation](https://arxiv.org/abs/2402.03216), arXiv:2402.03216, 2024 (révisé en 2025). Article. Thèmes : recherche hybride.
2. **[S2]** M. Faysse et al., [ColPali: Efficient Document Retrieval with Vision Language Models](https://arxiv.org/abs/2407.01449), arXiv:2407.01449, 2024 (révisé en 2025). Article. Thème : recherche multimodale.
3. **[S3]** Anthropic, [Introducing Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval), septembre 2024. Rapport technique (blog d'ingénierie). Thèmes : découpage, recherche hybride.
4. **[S4]** A. Jimeno Yepes et al., [Financial Report Chunking for Effective Retrieval Augmented Generation](https://arxiv.org/abs/2402.05131), arXiv:2402.05131, 2024. Article. Thème : découpage.
5. **[S5]** Qdrant, [Filtering](https://qdrant.tech/documentation/concepts/filtering/), documentation officielle, consultée en 2026. Thème : métadonnées et contrôle d'accès.
6. **[S6]** Qdrant, [Hybrid Queries](https://qdrant.tech/documentation/concepts/hybrid-queries/), documentation officielle, consultée en 2026. Thème : recherche hybride (RRF).
7. **[S7]** S. Es, J. James, L. Espinosa-Anke, S. Schockaert, [Ragas: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217), arXiv:2309.15217, 2023 (révisé en 2025). Article. Thème : évaluation.
8. **[S8]** OWASP GenAI Security Project, [LLM01:2025 Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/), 2025. Référentiel. Thème : contrôle d'accès et injections.
9. **[S9]** Sentence Transformers (Hugging Face), [clip-ViT-B-32-multilingual-v1, fiche du modèle](https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1). Documentation officielle. Thème : recherche multimodale.
10. **[S10]** G. V. Cormack, C. L. A. Clarke, S. Büttcher, [Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods](https://dl.acm.org/doi/10.1145/1571941.1572114), SIGIR 2009. Article. Texte fondateur de la RRF, gardé malgré sa date car il définit la formule et la valeur k = 60 que nous utilisons.
