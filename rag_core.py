"""
Moteur RAG (sans interface). Léger : fastembed (ONNX) au lieu de PyTorch,
ce qui permet de produire un .exe de taille raisonnable.

Tout est stocké À CÔTÉ de l'exécutable :
  docs/    -> tes PDF
  data/    -> index (embeddings + chunks)
  models/  -> modèle d'embeddings (téléchargé une seule fois)
  config.json
"""
import json
import os
import sys
import threading
from pathlib import Path

import numpy as np
import requests
from pypdf import PdfReader


def app_dir() -> Path:
    if getattr(sys, "frozen", False):          # lancé depuis l'.exe
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE = app_dir()
DOCS_DIR = BASE / "docs"
DATA_DIR = BASE / "data"
MODELS_DIR = BASE / "models"
CONFIG_FILE = BASE / "config.json"

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"  # multilingue (FR ok)
CHUNK_SIZE, CHUNK_OVERLAP, TOP_K = 800, 150, 4

DEFAULT_CONFIG = {
    "provider": "ollama",              # "ollama" (local, gratuit) ou "claude" (API)
    "ollama_url": "http://localhost:11434",
    "ollama_model": "mistral",
    "claude_model": "claude-sonnet-5-5",
    "api_key": "",
}

SYSTEM_PROMPT = (
    "Tu es un assistant qui répond UNIQUEMENT à partir des extraits de documents fournis. "
    "Réponds en français, de façon claire et concise. "
    "Cite tes sources sous la forme [nom_du_fichier p.X]. "
    "Si la réponse n'est pas dans les extraits, dis-le franchement : "
    "« Je ne trouve pas la réponse dans les documents. » N'invente rien."
)


# ------------------------------- Config ----------------------------------
def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except ValueError:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


# ------------------------------ Embeddings -------------------------------
_embedder = None
_lock = threading.Lock()


def get_embedder():
    global _embedder
    with _lock:
        if _embedder is None:
            from fastembed import TextEmbedding
            MODELS_DIR.mkdir(exist_ok=True)
            _embedder = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(MODELS_DIR))
        return _embedder


def embed(texts: list[str]) -> np.ndarray:
    vecs = np.array(list(get_embedder().embed(texts, batch_size=32)), dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.maximum(norms, 1e-9)       # normalisé -> produit scalaire = cosinus


# ------------------------------ Indexation -------------------------------
def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = " ".join(text.split())
    if len(text) <= size:
        return [text] if text else []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind(" ", start, end))
            if cut > start + size // 2:
                end = cut + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def chunks_from_pdf(path: Path) -> list[dict]:
    out = []
    reader = PdfReader(str(path))
    for i, page in enumerate(reader.pages, start=1):
        for c in chunk_text(page.extract_text() or ""):
            out.append({"source": path.name, "page": i, "text": c})
    return out


def _sig(p: Path) -> str:
    s = p.stat()
    return f"{s.st_size}-{int(s.st_mtime)}"


def sync_index(progress=lambda frac, msg: None):
    """
    Synchronise l'index avec le dossier docs/ (incrémental) :
    nouveaux/modifiés -> indexés, supprimés -> retirés, inchangés -> conservés.
    Retourne (embeddings, chunks, avertissements).
    """
    DOCS_DIR.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    meta_f, chunks_f, emb_f = DATA_DIR / "meta.json", DATA_DIR / "chunks.json", DATA_DIR / "embeddings.npy"

    meta, chunks = {"files": {}}, []
    emb = np.zeros((0, 384), dtype=np.float32)
    try:
        if meta_f.exists() and chunks_f.exists() and emb_f.exists():
            meta = json.loads(meta_f.read_text(encoding="utf-8"))
            chunks = json.loads(chunks_f.read_text(encoding="utf-8"))
            emb = np.load(emb_f)
    except Exception:
        meta, chunks, emb = {"files": {}}, [], np.zeros((0, 384), dtype=np.float32)

    pdfs = {p.name: p for p in DOCS_DIR.glob("*.pdf")}
    keep = {n for n, sig in meta["files"].items() if n in pdfs and _sig(pdfs[n]) == sig}
    changed = len(keep) != len(meta["files"])

    mask = np.array([c["source"] in keep for c in chunks], dtype=bool)
    chunks = [c for c, m in zip(chunks, mask) if m]
    emb = emb[mask] if len(mask) else emb
    files_meta = {n: meta["files"][n] for n in keep}

    warnings = []
    todo = [n for n in pdfs if n not in keep]
    for i, name in enumerate(todo):
        progress(i / len(todo), f"Indexation de {name}… (1er lancement : téléchargement du modèle)")
        try:
            new = chunks_from_pdf(pdfs[name])
            if new:
                emb = np.vstack([emb, embed([c["text"] for c in new])])
                chunks += new
            else:
                warnings.append(f"« {name} » ne contient pas de texte (PDF scanné ?)")
            files_meta[name] = _sig(pdfs[name])
            changed = True
        except Exception as e:  # PDF corrompu, protégé, etc.
            warnings.append(f"« {name} » : {e}")

    if changed:
        chunks_f.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
        np.save(emb_f, emb)
        meta_f.write_text(json.dumps({"files": files_meta}), encoding="utf-8")
    progress(1.0, "Index à jour")
    return emb, chunks, warnings


# ------------------------------- Recherche -------------------------------
def retrieve(question: str, emb: np.ndarray, chunks: list[dict], k: int = TOP_K) -> list[dict]:
    if len(chunks) == 0:
        return []
    scores = emb @ embed([question])[0]
    top = np.argsort(scores)[::-1][:k]
    return [{**chunks[i], "score": float(scores[i])} for i in top]


# ------------------------------ Génération -------------------------------
def build_messages(question: str, ctx: list[dict], history: list[dict]) -> list[dict]:
    context = "\n\n".join(f"[{c['source']} p.{c['page']}]\n{c['text']}" for c in ctx)
    return history[-6:] + [{"role": "user", "content": f"Extraits de documents :\n{context}\n\nQuestion : {question}"}]


def ollama_models(cfg: dict) -> list[str] | None:
    """Liste des modèles Ollama installés, ou None si Ollama est injoignable."""
    try:
        r = requests.get(cfg["ollama_url"] + "/api/tags", timeout=3)
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return None


def ollama_has_model(cfg: dict, models: list[str]) -> bool:
    m = cfg["ollama_model"]
    return any(n == m or n.startswith(m + ":") for n in models)


def ollama_pull(cfg: dict, progress=lambda frac, msg: None) -> None:
    """Télécharge automatiquement le modèle Ollama configuré."""
    r = requests.post(cfg["ollama_url"] + "/api/pull",
                      json={"model": cfg["ollama_model"], "stream": True}, stream=True, timeout=None)
    for line in r.iter_lines():
        if not line:
            continue
        d = json.loads(line)
        total, done = d.get("total"), d.get("completed")
        frac = (done / total) if total and done is not None else 0
        progress(frac, f"Téléchargement du modèle {cfg['ollama_model']} : {d.get('status', '')}")


def _stream_ollama(messages: list[dict], cfg: dict):
    payload = {"model": cfg["ollama_model"], "stream": True,
               "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages}
    try:
        r = requests.post(cfg["ollama_url"] + "/api/chat", json=payload, stream=True, timeout=300)
    except requests.exceptions.ConnectionError:
        yield "⚠️ Ollama n'est pas lancé / pas installé. Installe-le (https://ollama.com) ou passe sur Claude dans les Paramètres."
        return
    if r.status_code != 200:
        yield f"⚠️ Erreur Ollama ({r.status_code}) : {r.text[:200]}"
        return
    for line in r.iter_lines():
        if line:
            d = json.loads(line)
            if "message" in d:
                yield d["message"]["content"]
            if d.get("done"):
                break


def _stream_claude(messages: list[dict], cfg: dict):
    key = cfg.get("api_key") or os.getenv("ANTHROPIC_API_KEY", "")
    if not key:
        yield "⚠️ Clé API manquante : ajoute-la dans Paramètres."
        return
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": cfg["claude_model"], "max_tokens": 1000, "system": SYSTEM_PROMPT,
                  "messages": messages, "stream": True},
            stream=True, timeout=120)
    except requests.exceptions.RequestException as e:
        yield f"⚠️ Connexion impossible : {e}"
        return
    if r.status_code != 200:
        yield f"⚠️ Erreur API ({r.status_code}) : {r.text[:200]}"
        return
    r.encoding = "utf-8"
    for line in r.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            try:
                d = json.loads(line[6:])
            except ValueError:
                continue
            if d.get("type") == "content_block_delta":
                t = d.get("delta", {}).get("text")
                if t:
                    yield t


def answer_stream(question: str, emb, chunks, history: list[dict], cfg: dict):
    """Retourne (sources, générateur de texte)."""
    sources = retrieve(question, emb, chunks)
    messages = build_messages(question, sources, history)
    gen = _stream_claude(messages, cfg) if cfg["provider"] == "claude" else _stream_ollama(messages, cfg)
    return sources, gen
