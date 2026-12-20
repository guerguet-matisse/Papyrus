"""Papyrus en ligne de commande : indexe docs/ puis répond aux questions.

    python cli.py                 # mode conversation
    python cli.py "ta question"   # une seule question
    python cli.py --sources-only "ta question"   # recherche seule, sans LLM
"""
import sys

import rag_core as rc


def ask(question, emb, chunks, history, cfg, sources_only=False):
    if sources_only:
        for c in rc.retrieve(question, emb, chunks):
            print(f"\n[{c['source']} p.{c['page']}] score={c['score']:.2f}\n{c['text'][:300]}…")
        return
    sources, gen = rc.answer_stream(question, emb, chunks, history, cfg)
    reply = ""
    for t in gen:
        reply += t
        print(t, end="", flush=True)
    print("\n\nSources : " + ", ".join(sorted({f"{c['source']} p.{c['page']}" for c in sources})))
    history += [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]


def main():
    args = sys.argv[1:]
    sources_only = "--sources-only" in args
    args = [a for a in args if a != "--sources-only"]

    cfg = rc.load_config()
    emb, chunks, warnings = rc.sync_index(lambda f, m: print(f"\r{m}", end="", flush=True))
    print()
    for w in warnings:
        print("⚠", w)
    if not chunks:
        sys.exit(f"Aucun document indexé. Place des PDF dans {rc.DOCS_DIR}")
    print(f"{len(chunks)} extraits indexés.")

    history = []
    if args:
        ask(" ".join(args), emb, chunks, history, cfg, sources_only)
        return
    while True:
        try:
            q = input("\nQuestion (vide pour quitter) > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        ask(q, emb, chunks, history, cfg, sources_only)


if __name__ == "__main__":
    main()
