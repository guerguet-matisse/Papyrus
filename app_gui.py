"""Papyrus : interface moderne (CustomTkinter). Lance : python app_gui.py"""
import os
import queue
import shutil
import sys
import threading
import traceback
from tkinter import filedialog, messagebox

import customtkinter as ctk

import rag_core as rc

# ------------------------------- Palette ---------------------------------
# Chaque couleur = (mode clair, mode sombre)
ACCENT, ACCENT_HOVER = "#6366f1", "#4f46e5"
BG = ("#f4f5fa", "#0e1016")
SIDEBAR = ("#ffffff", "#151821")
CARD = ("#eceef6", "#1d2130")
BOT_BUBBLE = ("#ffffff", "#1d2130")
TEXT = ("#1c2030", "#e9ebf4")
MUTED = ("#6b7280", "#8b90a3")
BORDER = ("#dfe2ee", "#2a2f44")
DANGER = ("#fca5a5", "#7f1d1d")

FONT = "Segoe UI" if sys.platform == "win32" else None

SUGGESTIONS = [
    ("📝  Fais-moi un résumé de mes documents", "Fais-moi un résumé clair de mes documents."),
    ("🔑  Quels sont les points clés ?", "Quels sont les points clés à retenir ?"),
    ("❓  Quelles informations importantes y a-t-il ?", "Quelles sont les informations les plus importantes ?"),
]


def log_error(text: str) -> None:
    try:
        with open(rc.BASE / "erreur.log", "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass


# ------------------------------ Paramètres -------------------------------
class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title("Paramètres")
        self.geometry("460x470")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.transient(app)
        self.after(150, self.grab_set)

        cfg = app.cfg
        self.provider = ctk.StringVar(value="Ollama" if cfg["provider"] == "ollama" else "Claude")
        self.ollama_model = ctk.StringVar(value=cfg["ollama_model"])
        self.claude_model = ctk.StringVar(value=cfg["claude_model"])
        self.api_key = ctk.StringVar(value=cfg["api_key"])

        ctk.CTkLabel(self, text="⚙️  Paramètres", font=ctk.CTkFont(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w", padx=28, pady=(26, 4))
        ctk.CTkLabel(self, text="Choisis le moteur qui rédige les réponses.", text_color=MUTED, font=ctk.CTkFont(FONT, 13)).pack(anchor="w", padx=28)

        ctk.CTkSegmentedButton(self, values=["Ollama", "Claude"], variable=self.provider, command=lambda _: self._toggle(),
                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER, height=36,
                               font=ctk.CTkFont(FONT, 14, "bold")).pack(fill="x", padx=28, pady=(18, 8))

        self.box = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        self.box.pack(fill="x", padx=28, pady=8)

        self.lbl_info = ctk.CTkLabel(self.box, text="", text_color=MUTED, wraplength=370, justify="left", font=ctk.CTkFont(FONT, 12))
        self.lbl_info.pack(anchor="w", padx=18, pady=(14, 4))

        self.lbl_model = ctk.CTkLabel(self.box, text="Modèle", text_color=TEXT, font=ctk.CTkFont(FONT, 13, "bold"))
        self.lbl_model.pack(anchor="w", padx=18)
        self.ent_model = ctk.CTkEntry(self.box, height=38, corner_radius=10, border_color=BORDER)
        self.ent_model.pack(fill="x", padx=18, pady=(2, 8))

        self.lbl_key = ctk.CTkLabel(self.box, text="Clé API Anthropic", text_color=TEXT, font=ctk.CTkFont(FONT, 13, "bold"))
        self.ent_key = ctk.CTkEntry(self.box, height=38, corner_radius=10, border_color=BORDER, show="•", textvariable=self.api_key)

        ctk.CTkButton(self, text="Enregistrer", height=42, corner_radius=12, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(FONT, 14, "bold"), command=self.save).pack(fill="x", padx=28, pady=(14, 20))
        self._toggle()

    def _toggle(self):
        if self.provider.get() == "Ollama":
            self.lbl_info.configure(text="IA locale et gratuite : tes documents ne quittent jamais ton PC. Nécessite Ollama (ollama.com).")
            self.ent_model.configure(textvariable=self.ollama_model)
            self.lbl_key.pack_forget()
            self.ent_key.pack_forget()
        else:
            self.lbl_info.configure(text="Réponses via l'API Claude (clé API requise, extraits envoyés à Anthropic).")
            self.ent_model.configure(textvariable=self.claude_model)
            self.lbl_key.pack(anchor="w", padx=18)
            self.ent_key.pack(fill="x", padx=18, pady=(2, 16))

    def save(self):
        cfg = self.app.cfg
        cfg.update(provider="ollama" if self.provider.get() == "Ollama" else "claude",
                   ollama_model=self.ollama_model.get().strip() or "mistral",
                   claude_model=self.claude_model.get().strip() or "claude-sonnet-5-5",
                   api_key=self.api_key.get().strip())
        rc.save_config(cfg)
        self.destroy()
        self.app.check_llm()


# ----------------------------- Application -------------------------------
class App(ctk.CTk):
    def __init__(self):
        self.cfg = rc.load_config()
        ctk.set_appearance_mode(self.cfg.get("theme", "dark"))
        ctk.set_default_color_theme("blue")
        super().__init__(fg_color=BG)

        self.title("Papyrus")
        self.geometry("1220x780")
        self.minsize(940, 620)

        self.f_body = ctk.CTkFont(FONT, 14)
        self.f_small = ctk.CTkFont(FONT, 12)
        self.f_bold = ctk.CTkFont(FONT, 14, "bold")

        self.q: queue.Queue = queue.Queue()
        self.emb, self.chunks = None, []
        self.history: list[dict] = []
        self.indexing = self.generating = False
        self.wrap = 620
        self.labels: list[ctk.CTkLabel] = []
        self.empty_frame = None
        self.cur_label = self.cur_container = None
        self.cur_text = ""
        self.typing = False
        self.typing_step = 0

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()
        self.report_callback_exception = self._on_tk_error

        self.refresh_file_list()
        self.show_empty()
        self.after(50, self._poll)
        self.reindex()                      # tout démarre automatiquement

    # ---------------------------- Barre latérale -----------------------
    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, width=300, corner_radius=0, fg_color=SIDEBAR)
        sb.grid(row=0, column=0, sticky="nsew")
        sb.grid_propagate(False)
        sb.grid_columnconfigure(0, weight=1)
        sb.grid_rowconfigure(3, weight=1)

        head = ctk.CTkFrame(sb, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(26, 4))
        ctk.CTkLabel(head, text="✦", width=42, height=42, corner_radius=14, fg_color=ACCENT, text_color="white",
                     font=ctk.CTkFont(FONT, 22, "bold")).pack(side="left")
        t = ctk.CTkFrame(head, fg_color="transparent")
        t.pack(side="left", padx=12)
        ctk.CTkLabel(t, text="Papyrus", font=ctk.CTkFont(FONT, 20, "bold"), text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(t, text="Discute avec tes documents", font=self.f_small, text_color=MUTED, anchor="w").pack(anchor="w")

        ctk.CTkButton(sb, text="＋  Ajouter des PDF", height=44, corner_radius=12, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=self.f_bold, command=self.add_pdfs).grid(row=1, column=0, sticky="ew", padx=20, pady=(20, 14))

        ctk.CTkLabel(sb, text="MES DOCUMENTS", font=ctk.CTkFont(FONT, 11, "bold"), text_color=MUTED, anchor="w").grid(
            row=2, column=0, sticky="w", padx=24, pady=(0, 4))

        self.doc_list = ctk.CTkScrollableFrame(sb, fg_color="transparent", corner_radius=0)
        self.doc_list.grid(row=3, column=0, sticky="nsew", padx=(14, 8))

        bottom = ctk.CTkFrame(sb, fg_color="transparent")
        bottom.grid(row=4, column=0, sticky="ew", padx=20, pady=(8, 20))
        bottom.grid_columnconfigure(0, weight=1)

        self.progress = ctk.CTkProgressBar(bottom, height=6, progress_color=ACCENT, fg_color=CARD)
        self.progress.set(0)
        self.progress.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.status = ctk.CTkLabel(bottom, text="Démarrage…", font=self.f_small, text_color=MUTED, wraplength=250, justify="left", anchor="w")
        self.status.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        row = ctk.CTkFrame(bottom, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew")
        row.grid_columnconfigure((0, 1, 2), weight=1)
        for i, (txt, cmd) in enumerate([("🔄", self.reindex), ("📂", self.open_folder), ("⚙️", lambda: SettingsDialog(self))]):
            ctk.CTkButton(row, text=txt, height=38, corner_radius=10, fg_color=CARD, hover_color=BORDER, text_color=TEXT,
                          command=cmd).grid(row=0, column=i, padx=3, sticky="ew")

        self.theme_switch = ctk.CTkSwitch(bottom, text="Mode sombre", progress_color=ACCENT, font=self.f_small, text_color=MUTED,
                                          command=self.toggle_theme)
        if ctk.get_appearance_mode() == "Dark":
            self.theme_switch.select()
        self.theme_switch.grid(row=3, column=0, sticky="w", pady=(14, 0))

    def _doc_row(self, name: str):
        row = ctk.CTkFrame(self.doc_list, corner_radius=12, fg_color=CARD)
        row.pack(fill="x", pady=3, padx=2)
        row.grid_columnconfigure(0, weight=1)
        short = name if len(name) <= 26 else name[:23] + "…"
        ctk.CTkLabel(row, text=f"📄  {short}", anchor="w", font=self.f_small, text_color=TEXT).grid(
            row=0, column=0, sticky="w", padx=(12, 0), pady=10)
        ctk.CTkButton(row, text="✕", width=26, height=26, corner_radius=8, fg_color="transparent", hover_color=DANGER,
                      text_color=MUTED, command=lambda n=name: self.remove_pdf(n)).grid(row=0, column=1, padx=6)

    def refresh_file_list(self):
        for w in self.doc_list.winfo_children():
            w.destroy()
        rc.DOCS_DIR.mkdir(exist_ok=True)
        pdfs = sorted(rc.DOCS_DIR.glob("*.pdf"))
        if not pdfs:
            ctk.CTkLabel(self.doc_list, text="Aucun document pour l'instant.\nClique sur « Ajouter des PDF ».",
                         text_color=MUTED, font=self.f_small, justify="center").pack(pady=40)
        for p in pdfs:
            self._doc_row(p.name)

    # ------------------------------ Zone de chat -----------------------
    def _build_main(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)
        main.bind("<Configure>", self._on_resize)

        top = ctk.CTkFrame(main, fg_color="transparent", height=64)
        top.grid(row=0, column=0, sticky="ew", padx=28, pady=(18, 0))
        ctk.CTkLabel(top, text="Conversation", font=ctk.CTkFont(FONT, 20, "bold"), text_color=TEXT).pack(side="left")
        ctk.CTkButton(top, text="🧹  Nouvelle conversation", height=34, corner_radius=10, fg_color=CARD, hover_color=BORDER,
                      text_color=TEXT, font=self.f_small, command=self.new_chat).pack(side="right")
        self.llm_pill = ctk.CTkLabel(top, text="", corner_radius=12, fg_color=CARD, text_color=MUTED, font=self.f_small, height=30)
        self.llm_pill.pack(side="right", padx=10)

        self.chat = ctk.CTkScrollableFrame(main, fg_color="transparent", corner_radius=0)
        self.chat.grid(row=1, column=0, sticky="nsew", padx=(10, 6), pady=(6, 0))

        bar = ctk.CTkFrame(main, fg_color=CARD, corner_radius=26, border_width=1, border_color=BORDER)
        bar.grid(row=2, column=0, sticky="ew", padx=28, pady=(10, 22))
        bar.grid_columnconfigure(0, weight=1)
        self.entry = ctk.CTkEntry(bar, placeholder_text="Pose ta question sur tes documents…", height=48, border_width=0,
                                  fg_color="transparent", font=ctk.CTkFont(FONT, 15), text_color=TEXT)
        self.entry.grid(row=0, column=0, sticky="ew", padx=(20, 6), pady=4)
        self.entry.bind("<Return>", lambda e: self.send())
        self.send_btn = ctk.CTkButton(bar, text="➤", width=44, height=44, corner_radius=22, fg_color=ACCENT,
                                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(FONT, 18, "bold"), command=self.send)
        self.send_btn.grid(row=0, column=1, padx=(0, 6), pady=4)
        self.entry.focus_set()

    def _on_resize(self, event):
        new = max(300, int((event.width - 170) * 0.74))
        if abs(new - self.wrap) > 24:
            self.wrap = new
            for lbl in self.labels:
                try:
                    lbl.configure(wraplength=self.wrap)
                except Exception:
                    pass

    def scroll_bottom(self):
        self.after_idle(lambda: self.chat._parent_canvas.yview_moveto(1.0))

    # ----------------------------- Écran d'accueil ---------------------
    def show_empty(self):
        f = ctk.CTkFrame(self.chat, fg_color="transparent")
        f.pack(fill="x", pady=(70, 0))
        ctk.CTkLabel(f, text="✦", width=76, height=76, corner_radius=26, fg_color=ACCENT, text_color="white",
                     font=ctk.CTkFont(FONT, 38, "bold")).pack()
        ctk.CTkLabel(f, text="Que veux-tu savoir ?", font=ctk.CTkFont(FONT, 28, "bold"), text_color=TEXT).pack(pady=(18, 4))
        ctk.CTkLabel(f, text="Pose une question : je réponds uniquement à partir de tes PDF, avec les sources.",
                     font=self.f_body, text_color=MUTED).pack()
        for label, prompt in SUGGESTIONS:
            ctk.CTkButton(f, text=label, height=46, width=430, corner_radius=14, fg_color=CARD, hover_color=BORDER,
                          text_color=TEXT, anchor="w", font=self.f_body, border_width=1, border_color=BORDER,
                          command=lambda p=prompt: self.send(p)).pack(pady=5)
        self.empty_frame = f

    def hide_empty(self):
        if self.empty_frame is not None:
            self.empty_frame.destroy()
            self.empty_frame = None

    # ----------------------------- Messages ----------------------------
    def add_user(self, text: str):
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=8)
        bubble = ctk.CTkFrame(row, corner_radius=20, fg_color=ACCENT)
        bubble.pack(side="right")
        lbl = ctk.CTkLabel(bubble, text=text, wraplength=self.wrap, justify="left", anchor="w", text_color="white", font=self.f_body)
        lbl.pack(padx=18, pady=12)
        self.labels.append(lbl)
        self.scroll_bottom()

    def add_bot(self):
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=8)
        ctk.CTkLabel(row, text="✦", width=34, height=34, corner_radius=12, fg_color=ACCENT, text_color="white",
                     font=ctk.CTkFont(FONT, 16, "bold")).pack(side="left", anchor="n", padx=(0, 12))
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", anchor="n")
        bubble = ctk.CTkFrame(col, corner_radius=20, fg_color=BOT_BUBBLE, border_width=1, border_color=BORDER)
        bubble.pack(anchor="w")
        lbl = ctk.CTkLabel(bubble, text="●", wraplength=self.wrap, justify="left", anchor="w", text_color=TEXT, font=self.f_body)
        lbl.pack(padx=18, pady=12)
        self.labels.append(lbl)
        self.scroll_bottom()
        return lbl, col

    def _animate_typing(self):
        if not self.typing:
            return
        self.typing_step = (self.typing_step + 1) % 4
        self.cur_label.configure(text="● " * self.typing_step + "○ " * (3 - self.typing_step))
        self.after(300, self._animate_typing)

    def new_chat(self):
        if self.generating:
            return
        self.history.clear()
        self.labels.clear()
        for w in self.chat.winfo_children():
            w.destroy()
        self.empty_frame = None
        self.show_empty()

    def send(self, text: str | None = None):
        question = (text or self.entry.get()).strip()
        if not question or self.generating:
            return
        if self.indexing:
            self.status.configure(text="⏳ Indexation en cours, patiente un instant…")
            return
        if not self.chunks:
            self.status.configure(text="⚠️ Aucun document indexé : ajoute des PDF avec du texte.")
            return
        self.entry.delete(0, "end")
        self.hide_empty()
        self.generating = True
        self.send_btn.configure(state="disabled", fg_color=BORDER)
        self.add_user(question)
        self.cur_label, self.cur_container = self.add_bot()
        self.cur_text = ""
        self.typing, self.typing_step = True, 0
        self._animate_typing()
        threading.Thread(target=self._answer_worker, args=(question,), daemon=True).start()

    def _answer_worker(self, question: str):
        try:
            sources, gen = rc.answer_stream(question, self.emb, self.chunks, list(self.history), self.cfg)
            answer = ""
            for token in gen:
                answer += token
                self.q.put(("token", token))
            self.q.put(("answer_done", question, answer, sources))
        except Exception:
            self.q.put(("error", traceback.format_exc()))

    def _finish_answer(self, question: str, answer: str, sources: list[dict]):
        self.typing = False
        self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]

        actions = ctk.CTkFrame(self.cur_container, fg_color="transparent")
        actions.pack(anchor="w", pady=(6, 0))
        copy_btn = ctk.CTkButton(actions, text="📋 Copier", width=80, height=26, corner_radius=8, fg_color="transparent",
                                 hover_color=CARD, text_color=MUTED, font=self.f_small)
        copy_btn.configure(command=lambda b=copy_btn, a=answer: self._copy(b, a))
        copy_btn.pack(side="left", padx=(0, 6))

        seen = set()
        for s in sources:
            key = (s["source"], s["page"])
            if key in seen:
                continue
            seen.add(key)
            name = s["source"] if len(s["source"]) <= 18 else s["source"][:15] + "…"
            ctk.CTkButton(actions, text=f"📄 {name} · p.{s['page']}", height=26, corner_radius=13, fg_color=CARD,
                          hover_color=BORDER, text_color=TEXT, font=self.f_small, border_width=1, border_color=BORDER,
                          command=lambda src=s: self.show_source(src)).pack(side="left", padx=3)

        self.generating = False
        self.send_btn.configure(state="normal", fg_color=ACCENT)
        self.scroll_bottom()

    def _copy(self, btn, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        btn.configure(text="✓ Copié")
        self.after(1500, lambda: btn.configure(text="📋 Copier"))

    def show_source(self, src: dict):
        win = ctk.CTkToplevel(self)
        win.title(f"{src['source']} : page {src['page']}")
        win.geometry("620x420")
        win.configure(fg_color=BG)
        win.after(150, win.lift)
        ctk.CTkLabel(win, text=f"📄 {src['source']}  ·  page {src['page']}  ·  pertinence {src['score']:.0%}",
                     font=self.f_bold, text_color=TEXT).pack(anchor="w", padx=22, pady=(20, 8))
        box = ctk.CTkTextbox(win, wrap="word", font=self.f_body, fg_color=CARD, corner_radius=14, text_color=TEXT)
        box.pack(fill="both", expand=True, padx=22, pady=(0, 22))
        box.insert("1.0", src["text"])
        box.configure(state="disabled")

    # ---------------------------- Indexation ---------------------------
    def reindex(self):
        if self.indexing:
            return
        self.indexing = True
        self.progress.set(0)
        threading.Thread(target=self._index_worker, daemon=True).start()

    def _index_worker(self):
        try:
            emb, chunks, warnings = rc.sync_index(lambda f, m: self.q.put(("progress", f, m)))
            self.q.put(("index_ready", emb, chunks, warnings))
            self._llm_worker()
        except Exception:
            self.q.put(("error", traceback.format_exc()))
            self.q.put(("index_failed",))

    def add_pdfs(self):
        paths = filedialog.askopenfilenames(title="Choisir des PDF", filetypes=[("PDF", "*.pdf")])
        if not paths:
            return
        rc.DOCS_DIR.mkdir(exist_ok=True)
        for p in paths:
            shutil.copy2(p, rc.DOCS_DIR / os.path.basename(p))
        self.refresh_file_list()
        self.reindex()

    def remove_pdf(self, name: str):
        if messagebox.askyesno("Retirer le document", f"Retirer « {name} » ?"):
            try:
                (rc.DOCS_DIR / name).unlink()
            except OSError:
                pass
            self.refresh_file_list()
            self.reindex()

    def open_folder(self):
        rc.DOCS_DIR.mkdir(exist_ok=True)
        if sys.platform == "win32":
            os.startfile(rc.DOCS_DIR)  # noqa
        else:
            messagebox.showinfo("Dossier des PDF", str(rc.DOCS_DIR))

    def toggle_theme(self):
        mode = "dark" if self.theme_switch.get() else "light"
        ctk.set_appearance_mode(mode)
        self.cfg["theme"] = mode
        rc.save_config(self.cfg)

    # -------------------------------- LLM ------------------------------
    def check_llm(self):
        threading.Thread(target=self._llm_worker, daemon=True).start()

    def _llm_worker(self):
        """Vérifie le LLM ; télécharge automatiquement le modèle Ollama si besoin."""
        if self.cfg["provider"] != "ollama":
            self.q.put(("llm", f"●  Claude · {self.cfg['claude_model']}"))
            return
        models = rc.ollama_models(self.cfg)
        if models is None:
            self.q.put(("llm", "⚠️  Ollama introuvable : ouvre ⚙️ pour choisir Claude ou installe ollama.com"))
        elif not rc.ollama_has_model(self.cfg, models):
            self.q.put(("llm", f"⬇️  Téléchargement de {self.cfg['ollama_model']}…"))
            try:
                rc.ollama_pull(self.cfg, lambda f, m: self.q.put(("progress", f, m)))
                self.q.put(("llm", f"●  Ollama · {self.cfg['ollama_model']}"))
            except Exception as e:
                self.q.put(("llm", f"⚠️  Échec du téléchargement : {e}"))
        else:
            self.q.put(("llm", f"●  Ollama · {self.cfg['ollama_model']}"))

    # --------------------- Messages venant des threads -----------------
    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "token":
                    if self.typing:
                        self.typing = False
                    self.cur_text += msg[1]
                    self.cur_label.configure(text=self.cur_text)
                    self.scroll_bottom()
                elif kind == "answer_done":
                    self._finish_answer(msg[1], msg[2], msg[3])
                elif kind == "progress":
                    self.progress.set(max(0.0, min(1.0, msg[1])))
                    self.status.configure(text=msg[2])
                elif kind == "llm":
                    self.llm_pill.configure(text=f"  {msg[1]}  ")
                elif kind == "index_ready":
                    _, self.emb, self.chunks, warnings = msg
                    self.indexing = False
                    self.progress.set(1.0)
                    n_docs = len({c["source"] for c in self.chunks})
                    txt = f"✅ {n_docs} document(s) · {len(self.chunks)} extraits"
                    if warnings:
                        txt += "\n⚠️ " + "\n⚠️ ".join(warnings)
                    self.status.configure(text=txt)
                elif kind == "index_failed":
                    self.indexing = False
                elif kind == "error":
                    log_error(msg[1])
                    last = msg[1].strip().splitlines()[-1]
                    if self.generating and self.cur_label is not None:
                        self.typing = False
                        self.cur_label.configure(text=f"❌ Erreur : {last}\n(détails dans erreur.log)")
                        self.generating = False
                        self.send_btn.configure(state="normal", fg_color=ACCENT)
                    else:
                        self.status.configure(text=f"❌ {last}")
        except queue.Empty:
            pass
        self.after(40, self._poll)

    def _on_tk_error(self, exc, val, tb):
        log_error("".join(traceback.format_exception(exc, val, tb)))
        messagebox.showerror("Erreur", f"{val}\n\nDétails dans erreur.log")


if __name__ == "__main__":
    App().mainloop()
