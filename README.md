# 📜 Papyrus

**Discute avec tes PDF.** Papyrus est une application de bureau (Windows) qui te permet de poser des questions à tes propres documents et d'obtenir des réponses **sourcées** (fichier + page), grâce à la technique du **RAG** (*Retrieval-Augmented Generation*).

> 🔒 Par défaut, tout tourne **en local** : tes documents ne quittent jamais ton ordinateur.

<!-- Ajoute une capture d'écran ici :
![Aperçu de Papyrus](docs-img/screenshot.png)
-->

## ✨ Fonctionnalités

- 💬 **Chat en streaming** avec mémoire de conversation
- 📎 **Sources cliquables** : chaque réponse indique les pages utilisées, avec l'extrait exact
- 📚 **Multi-documents** : ajoute ou retire des PDF depuis l'interface
- ⚡ **Indexation automatique et incrémentale** : seuls les PDF nouveaux ou modifiés sont retraités
- 🧠 **Deux moteurs au choix** : [Ollama](https://ollama.com) (local, gratuit) ou l'API Claude
- 🌍 **Multilingue** : modèle d'embeddings compatible français et anglais
- 🎨 **Interface moderne** : thème sombre / clair (CustomTkinter)
- 📦 **Un seul `.bat`** qui installe tout et génère un `.exe`

## 🚀 Installation rapide (Windows)

```bash
git clone https://github.com/guerguet-matisse/papyrus.git
cd papyrus
```

Double-clique sur **`build_exe.bat`**. Il s'occupe de tout :

1. installe Python 3.11 via `winget` s'il est absent ;
2. crée un environnement virtuel et installe les dépendances ;
3. génère `release\Papyrus.exe` avec PyInstaller ;
4. te propose d'installer Ollama (IA locale gratuite).

Lance ensuite `release\Papyrus.exe`.

> ⏳ **Au tout premier lancement**, Papyrus télécharge le modèle d'embeddings (~200 Mo) et, avec Ollama, le modèle de langage (`mistral`, ~4 Go). Une connexion Internet est nécessaire à ce moment-là seulement.

### Lancer depuis les sources (sans `.exe`)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app_gui.py
```

### Mode ligne de commande

```bash
python cli.py                                  # conversation
python cli.py "Quels sont les horaires ?"      # une question
python cli.py --sources-only "congés"          # recherche seule, sans IA
```

## 🎬 Démo rapide (2 minutes)

Copie `exemples/reglement-interieur-demo.pdf` dans `docs/`, puis :

```text
$ python cli.py --sources-only "Combien de temps à l'avance poser ses congés ?"
3 extraits indexés.

[reglement-interieur-demo.pdf p.2] score=0.64
Congés : toute demande de congés doit être déposée au moins 15 jours à l'avance
auprès du responsable. Les congés d'été sont validés avant le 31 mars.
```

Le bon passage arrive en tête, avec le fichier et la page. Avec Ollama ou Claude, Papyrus rédige ensuite la réponse en citant cette source.

## 💼 Cas d'usage en entreprise

- Assistant interne qui répond sur le règlement, les procédures ou les fiches techniques
- FAQ client alimentée par les documentations produit
- Recherche rapide dans des contrats, devis ou comptes rendus

## 🧭 Utilisation

1. Clique sur **＋ Ajouter des PDF** (ou dépose-les dans le dossier `docs/`).
2. Attends la fin de l'indexation (barre de progression à gauche).
3. Pose ta question ou clique sur une suggestion.
4. Clique sur une pastille de source (ex. `📄 cours.pdf · p.3`) pour voir l'extrait utilisé.

## ⚙️ Choisir le moteur de réponse

Ouvre **⚙️ Paramètres** :

| Moteur | Avantages | Prérequis |
|---|---|---|
| **Ollama** (défaut) | Gratuit, 100 % local, confidentiel | [Ollama](https://ollama.com) installé ; le modèle se télécharge automatiquement |
| **Claude** | Réponses de très haute qualité, rapide | Clé API Anthropic (les extraits utilisés sont envoyés à l'API) |

La configuration est enregistrée dans `config.json` (à côté de l'application).

## 🔍 Comment ça marche

```
PDF ──► texte par page ──► chunks (~800 car.) ──► embeddings ──► index (numpy)
                                                                     │
Question ──► embedding ──► top-4 chunks (similarité cosinus) ◄───────┘
                                   │
                                   ▼
               LLM (Ollama / Claude) + consigne « réponds uniquement
               à partir des extraits et cite tes sources »
                                   │
                                   ▼
                       Réponse en streaming + sources
```

- **Extraction** : `pypdf`
- **Embeddings** : `fastembed` (ONNX) avec `paraphrase-multilingual-MiniLM-L12-v2`
- **Recherche** : produit scalaire sur vecteurs normalisés (= similarité cosinus)
- **Génération** : Ollama ou API Claude, en streaming

## 🗂️ Structure du projet

```
papyrus/
├── app_gui.py         # Interface graphique (CustomTkinter)
├── rag_core.py        # Moteur RAG : indexation, recherche, génération
├── cli.py             # Mode ligne de commande
├── exemples/          # PDF de démonstration
├── build_exe.bat      # Installation + création de l'.exe
├── requirements.txt
└── (créés à l'exécution)
    ├── docs/          # tes PDF
    ├── data/          # index (embeddings + extraits)
    ├── models/        # modèle d'embeddings
    └── config.json    # paramètres
```

## 🛠️ Dépannage

| Problème | Solution |
|---|---|
| Message « Ollama introuvable » | Installe [Ollama](https://ollama.com) et relance, ou choisis Claude dans les paramètres |
| « Aucun document indexé » / « PDF scanné ? » | Le PDF n'a pas de texte sélectionnable (images). Il faudrait passer par de l'OCR |
| L'`.exe` ne démarre pas | Regarde `erreur.log` à côté de l'`.exe` |
| Le build PyInstaller échoue | Utilise Python 3.10 à 3.12 ; supprime `.venv`, `build/`, `dist/` et relance |
| Les réponses sont à côté de la plaque | Essaie un modèle plus gros (`llama3.1`, `qwen2.5`) ou Claude |

## 🗺️ Idées d'amélioration

- [ ] OCR pour les PDF scannés (Tesseract)
- [ ] Glisser-déposer de PDF dans la fenêtre
- [ ] Reranker pour affiner la recherche
- [ ] Base vectorielle (ChromaDB / FAISS) pour de très gros corpus
- [ ] Support d'autres formats (DOCX, TXT, Markdown)
- [ ] Export de la conversation

## 📄 Licence

Distribué sous licence MIT. Voir le fichier [`LICENSE`](LICENSE).
