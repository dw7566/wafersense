"""WaferSense — 웨이퍼 계측 데이터 분석 프로그램 (데스크톱 GUI).

상용 계측 분석 소프트웨어의 표준 작업 흐름을 따른다.

    [1] 데이터 불러오기 → [2] 분석 설정 → [3] 분석 실행 → [4] 결과 확인 → [5] 내보내기

실행:
    python wafersense_app.py

PyInstaller 진입점이기도 하다 (WaferSense.spec 참조).
"""
from __future__ import annotations

import os
import queue
import shutil
import sys
import tempfile
import threading
import traceback
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("Agg")

APP_NAME = "WaferSense"
APP_VER = "1.9.0"
APP_SUB = "웨이퍼 계측 신뢰성 · 공정능력 분석"

# ------------------------------------------------------------------ theme
BG = "#f4f6f9"
PANEL = "#ffffff"
INK = "#1c2733"
MUTED = "#6b7a8c"
ACCENT = "#2563eb"
LINE = "#d8dfe8"
OK = "#1a7f37"
WARN = "#b58900"
BAD = "#c0392b"


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


@dataclass
class AnalysisResult:
    features: object = None
    capability: object = None
    n_meas: int = 0
    insight: str = ""
    insight_status: str = "rule"
    error: str = ""


# ==================================================================== app
class WaferSenseApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} {APP_VER} — {APP_SUB}")
        self.geometry("1180x780")
        self.minsize(1020, 680)
        self.configure(bg=BG)

        self.files: list[Path] = []
        self.workdir: Path | None = None
        self.result = AnalysisResult()
        self.cfg: dict = {}
        self.msgq: queue.Queue = queue.Queue()

        self._init_style()
        self._build_header()
        self._build_body()
        self._build_statusbar()
        self.show_page("import")
        self.after(120, self._pump)

    # ------------------------------------------------------------ style
    def _init_style(self) -> None:
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=INK, font=("Malgun Gothic", 10))
        st.configure("TFrame", background=BG)
        st.configure("Panel.TFrame", background=PANEL, relief="flat")
        st.configure("TLabel", background=BG, foreground=INK)
        st.configure("Panel.TLabel", background=PANEL)
        st.configure("H1.TLabel", background=PANEL, font=("Malgun Gothic", 17, "bold"))
        st.configure("H2.TLabel", background=PANEL, font=("Malgun Gothic", 11, "bold"))
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED,
                     font=("Malgun Gothic", 9))
        st.configure("TButton", padding=(14, 7))
        st.configure("Accent.TButton", padding=(20, 9),
                     font=("Malgun Gothic", 10, "bold"))
        st.map("Accent.TButton",
               background=[("!disabled", ACCENT), ("disabled", "#a9bcd8")],
               foreground=[("!disabled", "#ffffff"), ("disabled", "#eef2f7")])
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, rowheight=25)
        st.configure("Treeview.Heading", font=("Malgun Gothic", 9, "bold"))
        st.configure("TNotebook", background=BG)
        st.configure("TNotebook.Tab", padding=(18, 8))

    # ----------------------------------------------------------- header
    def _build_header(self) -> None:
        head = tk.Frame(self, bg="#101820", height=72)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text=f"◎ {APP_NAME}", bg="#101820", fg="white",
                 font=("Malgun Gothic", 17, "bold")).pack(side="left", padx=(22, 10))
        tk.Label(head, text=APP_SUB, bg="#101820", fg="#9fb3c8",
                 font=("Malgun Gothic", 10)).pack(side="left")
        tk.Label(head, text=f"v{APP_VER}", bg="#101820", fg="#6d8299",
                 font=("Malgun Gothic", 9)).pack(side="right", padx=20)

        # step indicator
        self.stepbar = tk.Frame(self, bg=PANEL, height=42)
        self.stepbar.pack(fill="x")
        self.stepbar.pack_propagate(False)
        self.step_labels: dict[str, tk.Label] = {}
        steps = [("import", "1. 데이터 불러오기"), ("config", "2. 분석 설정"),
                 ("run", "3. 분석 실행"), ("result", "4. 결과 확인")]
        holder = tk.Frame(self.stepbar, bg=PANEL)
        holder.pack(pady=9)
        for i, (key, text) in enumerate(steps):
            if i:
                tk.Label(holder, text="›", bg=PANEL, fg="#b9c4d1",
                         font=("Malgun Gothic", 12)).pack(side="left", padx=10)
            lb = tk.Label(holder, text=text, bg=PANEL, fg=MUTED,
                          font=("Malgun Gothic", 10))
            lb.pack(side="left")
            self.step_labels[key] = lb
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")

    def _set_step(self, key: str) -> None:
        order = ["import", "config", "run", "result"]
        idx = order.index(key) if key in order else 0
        for i, k in enumerate(order):
            lb = self.step_labels[k]
            if i < idx:
                lb.configure(fg=OK, font=("Malgun Gothic", 10))
            elif i == idx:
                lb.configure(fg=ACCENT, font=("Malgun Gothic", 10, "bold"))
            else:
                lb.configure(fg=MUTED, font=("Malgun Gothic", 10))

    # ------------------------------------------------------------- body
    def _build_body(self) -> None:
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=18, pady=14)
        self.pages: dict[str, tk.Frame] = {}
        for name, builder in (("import", self._page_import),
                              ("config", self._page_config),
                              ("run", self._page_run),
                              ("result", self._page_result)):
            frame = tk.Frame(self.body, bg=BG)
            self.pages[name] = frame
            builder(frame)

    def show_page(self, name: str) -> None:
        for f in self.pages.values():
            f.pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        self._set_step(name)

    def _build_statusbar(self) -> None:
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")
        bar = tk.Frame(self, bg=PANEL, height=30)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        self.status = tk.Label(bar, text="준비됨", bg=PANEL, fg=MUTED, anchor="w",
                               font=("Malgun Gothic", 9))
        self.status.pack(side="left", padx=14)
        self.status_right = tk.Label(bar, text="", bg=PANEL, fg=MUTED,
                                     font=("Malgun Gothic", 9))
        self.status_right.pack(side="right", padx=14)

    def set_status(self, text: str, right: str = "") -> None:
        self.status.configure(text=text)
        if right:
            self.status_right.configure(text=right)

    # =============================================== page 1 — 데이터 불러오기
    def _page_import(self, parent: tk.Frame) -> None:
        card = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="both", expand=True)

        top = tk.Frame(card, bg=PANEL)
        top.pack(fill="x", padx=26, pady=(22, 8))
        ttk.Label(top, text="계측 데이터 불러오기", style="H1.TLabel").pack(anchor="w")
        ttk.Label(top, style="Muted.TLabel",
                  text="OIO 형식 계측 XML 파일을 선택하거나, 파일이 들어있는 폴더를 지정하세요."
                  ).pack(anchor="w", pady=(4, 0))

        # drop zone
        drop = tk.Frame(card, bg="#f8fafc", highlightbackground="#c3d0e0",
                        highlightthickness=2, height=140)
        drop.pack(fill="x", padx=26, pady=(14, 10))
        drop.pack_propagate(False)
        inner = tk.Frame(drop, bg="#f8fafc")
        inner.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(inner, text="XML 계측 파일", bg="#f8fafc", fg=INK,
                 font=("Malgun Gothic", 12, "bold")).pack()
        tk.Label(inner, text="파일 또는 폴더를 선택해 주세요", bg="#f8fafc", fg=MUTED,
                 font=("Malgun Gothic", 9)).pack(pady=(3, 10))
        btns = tk.Frame(inner, bg="#f8fafc")
        btns.pack()
        ttk.Button(btns, text="파일 선택...", command=self.pick_files).pack(side="left", padx=5)
        ttk.Button(btns, text="폴더 선택...", command=self.pick_folder).pack(side="left", padx=5)

        # file list
        listwrap = tk.Frame(card, bg=PANEL)
        listwrap.pack(fill="both", expand=True, padx=26, pady=(0, 6))
        header = tk.Frame(listwrap, bg=PANEL)
        header.pack(fill="x")
        self.file_count = ttk.Label(header, text="선택된 파일 0개", style="H2.TLabel")
        self.file_count.pack(side="left")
        ttk.Button(header, text="목록 비우기", command=self.clear_files).pack(side="right")

        cols = ("name", "wafer", "size")
        self.tree_files = ttk.Treeview(listwrap, columns=cols, show="headings", height=9)
        for c, t, w in (("name", "파일명", 520), ("wafer", "웨이퍼", 120), ("size", "크기", 100)):
            self.tree_files.heading(c, text=t)
            self.tree_files.column(c, width=w, anchor="w" if c == "name" else "center")
        vs = ttk.Scrollbar(listwrap, orient="vertical", command=self.tree_files.yview)
        self.tree_files.configure(yscrollcommand=vs.set)
        self.tree_files.pack(side="left", fill="both", expand=True, pady=(8, 0))
        vs.pack(side="right", fill="y", pady=(8, 0))

        nav = tk.Frame(card, bg=PANEL)
        nav.pack(fill="x", padx=26, pady=(6, 20))
        self.btn_to_config = ttk.Button(nav, text="다음 — 분석 설정  ›",
                                        style="Accent.TButton", state="disabled",
                                        command=lambda: self.show_page("config"))
        self.btn_to_config.pack(side="right")
        ttk.Button(nav, text="샘플 데이터 사용",
                   command=self.use_sample).pack(side="right", padx=8)

    def pick_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="계측 XML 파일 선택",
            filetypes=[("계측 XML 파일", "*.xml"), ("모든 파일", "*.*")])
        if paths:
            self.add_files([Path(p) for p in paths])

    def pick_folder(self) -> None:
        folder = filedialog.askdirectory(title="계측 데이터 폴더 선택")
        if folder:
            found = sorted(Path(folder).rglob("*.xml"))
            if not found:
                messagebox.showwarning("파일 없음",
                                       "선택한 폴더에서 XML 파일을 찾지 못했습니다.")
                return
            self.add_files(found)

    def use_sample(self) -> None:
        for cand in (resource_dir() / "data", Path("data")):
            if cand.exists():
                found = sorted(cand.rglob("*.xml"))
                if found:
                    self.add_files(found)
                    return
        messagebox.showinfo(
            "샘플 없음",
            "샘플 데이터(data 폴더)를 찾지 못했습니다.\n"
            "실행 파일과 같은 위치에 data 폴더를 두거나 직접 파일을 선택해 주세요.")

    def add_files(self, paths: list[Path]) -> None:
        known = {p.resolve() for p in self.files}
        added = 0
        for p in paths:
            if p.suffix.lower() != ".xml" or p.resolve() in known:
                continue
            self.files.append(p)
            known.add(p.resolve())
            added += 1
        self.refresh_file_list()
        self.set_status(f"{added}개 파일 추가됨", f"총 {len(self.files)}개")

    def clear_files(self) -> None:
        self.files.clear()
        self.refresh_file_list()
        self.set_status("목록을 비웠습니다", "총 0개")

    def refresh_file_list(self) -> None:
        self.tree_files.delete(*self.tree_files.get_children())
        for p in self.files[:800]:
            wafer = "-"
            for part in p.parts[::-1]:
                if len(part) in (3, 4) and part[0].isalpha() and part[1:].isdigit():
                    wafer = part
                    break
            try:
                kb = f"{p.stat().st_size / 1024:.0f} KB"
            except OSError:
                kb = "-"
            self.tree_files.insert("", "end", values=(p.name, wafer, kb))
        n = len(self.files)
        mzm = sum(1 for p in self.files if "LMZ" in p.name.upper())
        self.file_count.configure(
            text=f"선택된 파일 {n}개   (MZM 계측 파일 {mzm}개)")
        self.btn_to_config.configure(state=("normal" if n else "disabled"))

    # ==================================================== page 2 — 분석 설정
    def _page_config(self, parent: tk.Frame) -> None:
        card = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="both", expand=True)
        top = tk.Frame(card, bg=PANEL)
        top.pack(fill="x", padx=26, pady=(22, 6))
        ttk.Label(top, text="분석 설정", style="H1.TLabel").pack(anchor="w")
        ttk.Label(top, style="Muted.TLabel",
                  text="판별 임계값과 규격 한계를 지정합니다. 기본값은 시연용이며 "
                       "실제 운용 시 제품 스펙 시트 값으로 교체하세요."
                  ).pack(anchor="w", pady=(4, 0))

        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="both", expand=True, padx=26, pady=10)

        # --- 판별 임계값
        g1 = tk.LabelFrame(body, text=" 신뢰성 판별 임계값 ", bg=PANEL, fg=INK,
                           font=("Malgun Gothic", 10, "bold"), bd=1, relief="solid",
                           labelanchor="nw", padx=16, pady=12)
        g1.pack(fill="x", pady=(4, 12))
        self.var_slope = tk.DoubleVar(value=30.0)
        self.var_leak = tk.DoubleVar(value=1000.0)
        self._slider(g1, "튜닝 슬로프 하한 (pm/V)", self.var_slope, 0, 100, 0,
                     "이 값 미만이면서 누설도 낮으면 접촉 실패로 판정합니다")
        self._slider(g1, "누설전류 하한 (pA)", self.var_leak, 0, 5000, 1,
                     "두 조건이 동시에 성립할 때만 무효(DEAD) 처리합니다")

        # --- 규격 한계
        g2 = tk.LabelFrame(body, text=" 규격 한계 (Spec) ", bg=PANEL, fg=INK,
                           font=("Malgun Gothic", 10, "bold"), bd=1, relief="solid",
                           labelanchor="nw", padx=16, pady=12)
        g2.pack(fill="x")
        self.var_il = tk.DoubleVar(value=-13.0)
        self.var_slope_lsl = tk.DoubleVar(value=100.0)
        self.var_vpi = tk.DoubleVar(value=40.0)
        for i, (lab, var, hint) in enumerate((
                ("Peak IL 하한 (dB)", self.var_il, "이보다 낮으면 손실 과다"),
                ("Tuning Slope 하한 (pm/V)", self.var_slope_lsl, "이보다 낮으면 변조 효율 부족"),
                ("Vπ 상한 (V)", self.var_vpi, "이보다 높으면 구동 전압 과다"))):
            tk.Label(g2, text=lab, bg=PANEL, fg=INK, width=26, anchor="w",
                     font=("Malgun Gothic", 9)).grid(row=i, column=0, sticky="w", pady=5)
            ttk.Spinbox(g2, textvariable=var, from_=-100, to=1000, increment=1,
                        width=12).grid(row=i, column=1, sticky="w", padx=8)
            tk.Label(g2, text=hint, bg=PANEL, fg=MUTED,
                     font=("Malgun Gothic", 9)).grid(row=i, column=2, sticky="w", padx=10)

        # --- AI
        g3 = tk.LabelFrame(body, text=" AI 분석 리포트 (선택) ", bg=PANEL, fg=INK,
                           font=("Malgun Gothic", 10, "bold"), bd=1, relief="solid",
                           labelanchor="nw", padx=16, pady=12)
        g3.pack(fill="x", pady=(12, 0))
        tk.Label(g3, text="API 키", bg=PANEL, fg=INK, width=26, anchor="w",
                 font=("Malgun Gothic", 9)).grid(row=0, column=0, sticky="w")
        self.var_key = tk.StringVar(value=os.environ.get("ANTHROPIC_API_KEY", ""))
        entry = ttk.Entry(g3, textvariable=self.var_key, show="•", width=44)
        entry.grid(row=0, column=1, sticky="w", padx=8)
        self.lb_provider = tk.Label(g3, text="비워두면 규칙 기반 리포트로 동작합니다",
                                    bg=PANEL, fg=MUTED, font=("Malgun Gothic", 9))
        self.lb_provider.grid(row=0, column=2, sticky="w", padx=10)
        self.var_key.trace_add("write", lambda *_: self._update_provider_label())
        tk.Label(g3, text="Anthropic · Gemini · OpenAI · OpenRouter 키를 넣으면 자동으로 인식합니다"
                          " (그 외는 OpenAI 호환으로 시도)",
                 bg=PANEL, fg=MUTED, font=("Malgun Gothic", 9)
                 ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        tk.Label(g3, text="※ 집계된 지표 표만 전송되며 원시 측정 데이터는 전송되지 않습니다",
                 bg=PANEL, fg=MUTED, font=("Malgun Gothic", 9)
                 ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))

        nav = tk.Frame(card, bg=PANEL)
        nav.pack(fill="x", padx=26, pady=(10, 20))
        ttk.Button(nav, text="‹  이전", command=lambda: self.show_page("import")
                   ).pack(side="left")
        ttk.Button(nav, text="분석 시작  ▶", style="Accent.TButton",
                   command=self.start_analysis).pack(side="right")

    def _update_provider_label(self) -> None:
        """키를 입력하는 즉시 어떤 제공자로 인식됐는지 보여준다."""
        key = self.var_key.get().strip()
        if not key:
            self.lb_provider.configure(text="비워두면 규칙 기반 리포트로 동작합니다", fg=MUTED)
            return
        try:
            from picqa.report.llm_client import detect_provider
            p = detect_provider(key)
            self.lb_provider.configure(text=f"인식됨: {p.name} · {p.default_model}", fg=OK)
        except Exception:  # noqa: BLE001
            self.lb_provider.configure(text="", fg=MUTED)

    def _slider(self, parent, label, var, lo, hi, row, hint) -> None:
        tk.Label(parent, text=label, bg=PANEL, fg=INK, width=26, anchor="w",
                 font=("Malgun Gothic", 9)).grid(row=row, column=0, sticky="w", pady=6)
        val = tk.Label(parent, text=f"{var.get():.0f}", bg=PANEL, fg=ACCENT, width=7,
                       font=("Malgun Gothic", 10, "bold"))
        scale = ttk.Scale(parent, from_=lo, to=hi, variable=var, length=290,
                          command=lambda v: val.configure(text=f"{float(v):.0f}"))
        scale.grid(row=row, column=1, sticky="w", padx=8)
        val.grid(row=row, column=2, sticky="w")
        tk.Label(parent, text=hint, bg=PANEL, fg=MUTED, font=("Malgun Gothic", 9)
                 ).grid(row=row, column=3, sticky="w", padx=10)

    # ==================================================== page 3 — 분석 실행
    def _page_run(self, parent: tk.Frame) -> None:
        card = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="both", expand=True)
        wrap = tk.Frame(card, bg=PANEL)
        wrap.place(relx=0.5, rely=0.42, anchor="center")
        ttk.Label(wrap, text="분석을 수행하고 있습니다", style="H1.TLabel").pack()
        self.run_note = ttk.Label(wrap, text="계측 파일을 읽는 중...", style="Muted.TLabel")
        self.run_note.pack(pady=(8, 18))
        self.pbar = ttk.Progressbar(wrap, length=460, mode="determinate", maximum=100)
        self.pbar.pack()
        self.log = tk.Text(card, height=11, bg="#0f172a", fg="#d7e3f4", bd=0,
                           font=("Consolas", 9), padx=14, pady=10)
        self.log.pack(fill="x", side="bottom", padx=26, pady=26)
        self.log.configure(state="disabled")

    def _log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def start_analysis(self) -> None:
        if not self.files:
            messagebox.showwarning("데이터 없음", "먼저 계측 파일을 선택해 주세요.")
            return
        # Tk 변수는 메인 스레드에서만 접근 가능하므로 여기서 스냅숏을 뜬다
        self.cfg = {
            "slope": float(self.var_slope.get()),
            "leak": float(self.var_leak.get()),
            "il_lsl": float(self.var_il.get()),
            "slope_lsl": float(self.var_slope_lsl.get()),
            "vpi_usl": float(self.var_vpi.get()),
            "api_key": self.var_key.get().strip(),
        }
        self.result = AnalysisResult()
        self.show_page("run")
        self.pbar["value"] = 0
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        put = self.msgq.put
        try:
            put(("log", f"[1/5] 계측 파일 {len(self.files)}건 준비"))
            put(("prog", 5, "파일 정리 중..."))

            # 선택한 파일들을 임시 폴더에 원본 계층 그대로 모아 파서에 넘긴다
            self.workdir = Path(tempfile.mkdtemp(prefix="wafersense_"))
            root = Path(os.path.commonpath([str(p.parent) for p in self.files])) \
                if len(self.files) > 1 else self.files[0].parent
            for p in self.files:
                try:
                    rel = p.relative_to(root)
                except ValueError:
                    rel = Path(p.name)
                dst = self.workdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)

            put(("prog", 12, "계측 XML 파싱 중..."))
            from picqa.io.xml_parser import parse_directory
            measurements = parse_directory(str(self.workdir))
            put(("log", f"[2/5] 파싱 완료 — 측정 {len(measurements)}건"))
            if not measurements:
                raise RuntimeError(
                    "유효한 계측 데이터를 찾지 못했습니다.\n"
                    "OIO 형식 계측 XML인지 확인해 주세요.")

            put(("prog", 42, "MZM 특징 추출 중..."))
            from picqa.extract.mzm import extract_mzm_features
            from picqa.analysis.capability import (
                SPEC_BOOK, Spec, add_derived_metrics, capability_summary)
            features = add_derived_metrics(extract_mzm_features(measurements))
            put(("log", f"[3/5] 특징 추출 완료 — 레코드 {len(features)}건"))
            if len(features) == 0:
                raise RuntimeError(
                    "MZM 측정 레코드가 없습니다.\n"
                    "파일명에 LMZ가 포함된 변조기 계측 파일이 필요합니다.")

            put(("prog", 66, "신뢰성 판별 중..."))
            from picqa.quality import apply_quality, usable_only
            features = apply_quality(
                measurements, features,
                slope_threshold_pm_per_v=self.cfg["slope"],
                leakage_threshold_pa=self.cfg["leak"])
            counts = features["Quality"].value_counts().to_dict()
            put(("log", f"[4/5] 판별 완료 — {counts}"))

            put(("prog", 82, "공정능력 지표 산출 중..."))
            book = dict(SPEC_BOOK)
            book["PeakIL_dB"] = Spec(lsl=self.cfg["il_lsl"], unit="dB",
                                     label="Peak IL")
            book["TuningSlope_pm_per_V"] = Spec(lsl=self.cfg["slope_lsl"],
                                                unit="pm/V", label="Tuning Slope |dλ/dV|")
            book["Vpi_V"] = Spec(usl=self.cfg["vpi_usl"], unit="V", label="Vπ")
            capability = capability_summary(usable_only(features), spec_book=book)

            put(("prog", 92, "분석 리포트 생성 중..."))
            from picqa.report.insight import generate_insight
            insight, status = generate_insight(
                features, capability, api_key=self.cfg["api_key"] or None)
            if status.startswith("llm:"):
                put(("log", f"[5/5] AI 리포트 생성 완료 ({status[4:]})"))
            elif status == "rule":
                put(("log", "[5/5] 리포트 생성 완료 (규칙 기반 — API 키 미입력)"))
            else:
                put(("log", f"[5/5] AI 리포트 실패 → 규칙 기반으로 대체: {status}"))

            put(("prog", 100, "완료"))
            put(("done", AnalysisResult(features=features, capability=capability,
                                        n_meas=len(measurements), insight=insight,
                                        insight_status=status)))
        except Exception as exc:  # noqa: BLE001
            put(("log", f"오류: {exc}"))
            put(("fail", f"{exc}\n\n{traceback.format_exc(limit=2)}"))

    def _pump(self) -> None:
        try:
            while True:
                msg = self.msgq.get_nowait()
                kind = msg[0]
                if kind == "prog":
                    self.pbar["value"] = msg[1]
                    self.run_note.configure(text=msg[2])
                    self.set_status(msg[2])
                elif kind == "log":
                    self._log(msg[1])
                elif kind == "done":
                    self.result = msg[1]
                    self._render_results()
                    self.show_page("result")
                    self.set_status("분석 완료",
                                    f"레코드 {len(self.result.features)}건")
                elif kind == "fail":
                    messagebox.showerror("분석 실패", msg[1])
                    self.show_page("config")
                    self.set_status("분석에 실패했습니다")
        except queue.Empty:
            pass
        self.after(120, self._pump)

    # ==================================================== page 4 — 결과 확인
    def _page_result(self, parent: tk.Frame) -> None:
        top = tk.Frame(parent, bg=BG)
        top.pack(fill="x")
        self.cards: dict[str, tk.Label] = {}
        for key, title, color in (("meas", "파싱 측정", INK), ("rec", "MZM 레코드", INK),
                                  ("pass", "PASS", OK), ("suspect", "SUSPECT", WARN),
                                  ("dead", "DEAD", BAD)):
            box = tk.Frame(top, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
            box.pack(side="left", fill="x", expand=True, padx=(0, 10))
            val = tk.Label(box, text="-", bg=PANEL, fg=color,
                           font=("Malgun Gothic", 22, "bold"))
            val.pack(anchor="w", padx=16, pady=(10, 0))
            tk.Label(box, text=title, bg=PANEL, fg=MUTED,
                     font=("Malgun Gothic", 9)).pack(anchor="w", padx=16, pady=(0, 10))
            self.cards[key] = val

        nb = ttk.Notebook(parent)
        nb.pack(fill="both", expand=True, pady=(12, 8))
        self.tab_cap = tk.Frame(nb, bg=PANEL)
        self.tab_map = tk.Frame(nb, bg=PANEL)
        self.tab_flag = tk.Frame(nb, bg=PANEL)
        self.tab_ai = tk.Frame(nb, bg=PANEL)
        nb.add(self.tab_cap, text="공정능력")
        nb.add(self.tab_map, text="웨이퍼맵")
        nb.add(self.tab_flag, text="품질 플래그")
        nb.add(self.tab_ai, text="AI 리포트")

        # 공정능력
        cols = ("wafer", "band", "metric", "n", "mean", "nu", "cv", "cpk", "grade")
        heads = (("wafer", "웨이퍼", 80), ("band", "밴드", 60), ("metric", "지표", 190),
                 ("n", "n", 50), ("mean", "평균", 90), ("nu", "NU", 80),
                 ("cv", "CV", 80), ("cpk", "Cpk", 80), ("grade", "판정", 90))
        self.tv_cap = ttk.Treeview(self.tab_cap, columns=cols, show="headings")
        for c, t, w in heads:
            self.tv_cap.heading(c, text=t)
            self.tv_cap.column(c, width=w, anchor="center" if c != "metric" else "w")
        self.tv_cap.tag_configure("stable", foreground=OK)
        self.tv_cap.tag_configure("marginal", foreground=WARN)
        self.tv_cap.tag_configure("incapable", foreground=BAD)
        self.tv_cap.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        self.lb_worst = tk.Label(self.tab_cap, text="", bg="#fdecea", fg=BAD, anchor="w",
                                 font=("Malgun Gothic", 10, "bold"), padx=12, pady=8)
        self.lb_worst.pack(fill="x", padx=12, pady=(0, 12))

        # 웨이퍼맵
        sel = tk.Frame(self.tab_map, bg=PANEL)
        sel.pack(fill="x", padx=12, pady=10)
        tk.Label(sel, text="그룹", bg=PANEL, fg=INK,
                 font=("Malgun Gothic", 9)).pack(side="left")
        self.cb_group = ttk.Combobox(sel, state="readonly", width=18)
        self.cb_group.pack(side="left", padx=(6, 16))
        tk.Label(sel, text="지표", bg=PANEL, fg=INK,
                 font=("Malgun Gothic", 9)).pack(side="left")
        self.cb_metric = ttk.Combobox(
            sel, state="readonly", width=24,
            values=["PeakIL_dB", "TuningSlope_pm_per_V", "Vpi_V", "FSR_nm"])
        self.cb_metric.set("Vpi_V")
        self.cb_metric.pack(side="left", padx=6)
        ttk.Button(sel, text="지도 그리기", command=self.draw_map).pack(side="left", padx=10)
        self.map_canvas = tk.Label(self.tab_map, bg=PANEL, text="그룹과 지표를 선택하세요",
                                   fg=MUTED, font=("Malgun Gothic", 10))
        self.map_canvas.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # 품질 플래그
        self.txt_flag_sum = tk.Text(self.tab_flag, height=5, bg="#fff8e6", fg=INK, bd=0,
                                    font=("Malgun Gothic", 9), padx=12, pady=8, wrap="word")
        self.txt_flag_sum.pack(fill="x", padx=12, pady=(12, 6))
        fcols = ("wafer", "session", "die", "band", "status", "reason")
        self.tv_flag = ttk.Treeview(self.tab_flag, columns=fcols, show="headings")
        for c, t, w in (("wafer", "웨이퍼", 80), ("session", "측정 세션", 190),
                        ("die", "다이", 90), ("band", "밴드", 60),
                        ("status", "판정", 90), ("reason", "사유", 260)):
            self.tv_flag.heading(c, text=t)
            self.tv_flag.column(c, width=w, anchor="center" if c != "reason" else "w")
        self.tv_flag.tag_configure("DEAD", foreground=BAD)
        self.tv_flag.tag_configure("SUSPECT", foreground=WARN)
        self.tv_flag.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # AI 리포트
        self.lb_ai_status = tk.Label(self.tab_ai, text="", anchor="w", justify="left",
                                     font=("Malgun Gothic", 9), padx=12, pady=7,
                                     bg="#eef2f7", fg=MUTED)
        self.lb_ai_status.pack(fill="x", padx=12, pady=(12, 0))
        ai_wrap = tk.Frame(self.tab_ai, bg=PANEL)
        ai_wrap.pack(fill="both", expand=True, padx=12, pady=12)
        self.txt_ai = tk.Text(ai_wrap, bg="#0f172a", fg="#d7e3f4", bd=0,
                              font=("Malgun Gothic", 10), padx=18, pady=14,
                              wrap="word", spacing1=2, spacing3=4)
        ai_scroll = ttk.Scrollbar(ai_wrap, orient="vertical",
                                  command=self.txt_ai.yview)
        self.txt_ai.configure(yscrollcommand=ai_scroll.set)
        self.txt_ai.pack(side="left", fill="both", expand=True)
        ai_scroll.pack(side="right", fill="y")
        # 마크다운 제목(## ...)을 강조 표시
        self.txt_ai.tag_configure("head", foreground="#7cc4ff",
                                  font=("Malgun Gothic", 11, "bold"),
                                  spacing1=10, spacing3=4)

        # 내보내기
        nav = tk.Frame(parent, bg=BG)
        nav.pack(fill="x")
        ttk.Button(nav, text="‹  설정으로 돌아가기",
                   command=lambda: self.show_page("config")).pack(side="left")
        ttk.Button(nav, text="새 분석", command=lambda: self.show_page("import")
                   ).pack(side="left", padx=8)
        ttk.Button(nav, text="HTML 대시보드 저장", style="Accent.TButton",
                   command=self.export_html).pack(side="right")
        ttk.Button(nav, text="CSV 내보내기", command=self.export_csv
                   ).pack(side="right", padx=8)

    def _render_results(self) -> None:
        from picqa.quality import DEAD, PASS, SUSPECT
        f = self.result.features
        c = self.result.capability
        n_dead = int((f["Quality"] == DEAD).sum())
        n_susp = int((f["Quality"] == SUSPECT).sum())
        self.cards["meas"].configure(text=f"{self.result.n_meas:,}")
        self.cards["rec"].configure(text=f"{len(f)}")
        self.cards["pass"].configure(text=f"{len(f) - n_dead - n_susp}")
        self.cards["suspect"].configure(text=f"{n_susp}")
        self.cards["dead"].configure(text=f"{n_dead}")

        self.tv_cap.delete(*self.tv_cap.get_children())
        for _, r in c.iterrows():
            cpk = f"{r['Cpk']:.2f}" if r["Cpk"] == r["Cpk"] else "-"
            self.tv_cap.insert("", "end", tags=(r["Grade"],), values=(
                r.get("Wafer", "-"), r.get("Band", "-"), r["Label"], int(r["n"]),
                f"{r['Mean']:.3g}", f"{r['NU_pct']:.1f}%", f"{r['CV_pct']:.1f}%",
                cpk, r["Grade"]))
        if len(c):
            w = c.loc[c["Cpk"].idxmin()]
            self.lb_worst.configure(
                text=f"최우선 점검 대상 — {w.get('Wafer','')} {w.get('Band','')}밴드의 "
                     f"{w['Label']}  (Cpk {w['Cpk']:.2f}, {w['Grade']}) · "
                     f"NU {w['NU_pct']:.1f}% / CV {w['CV_pct']:.1f}%")

        groups = sorted({f"{a} · {b}" for a, b in zip(f["Wafer"], f["Band"])})
        self.cb_group["values"] = groups
        if groups:
            self.cb_group.set(groups[0])

        flagged = f[f["Quality"] != PASS]
        self.tv_flag.delete(*self.tv_flag.get_children())
        for _, r in flagged.iterrows():
            self.tv_flag.insert("", "end", tags=(r["Quality"],), values=(
                r.get("Wafer", ""), r.get("Session", ""), r.get("Die", ""),
                r.get("Band", ""), r["Quality"], r["QualityReason"]))

        self.txt_flag_sum.configure(state="normal")
        self.txt_flag_sum.delete("1.0", "end")
        if len(flagged):
            lines = []
            for (waf, ses), g in flagged.groupby(["Wafer", "Session"]):
                total = int(((f["Wafer"] == waf) & (f["Session"] == ses)).sum())
                mark = "  ← 세션 전량 무효 (장비·프로브 문제로 추정)" if len(g) == total else ""
                lines.append(f"· {waf} / {ses} — {len(g)}건 / 전체 {total}건{mark}")
            self.txt_flag_sum.insert("1.0", "세션 단위 집계\n" + "\n".join(lines))
        else:
            self.txt_flag_sum.insert("1.0", "플래그된 측정이 없습니다.")
        self.txt_flag_sum.configure(state="disabled")

        status = self.result.insight_status
        if status.startswith("llm:"):
            self.lb_ai_status.configure(
                bg="#e8f5ec", fg=OK,
                text=f"{status[4:]} 로 생성된 리포트입니다.  "
                     "(집계된 공정능력 표만 전송되며 원시 측정 데이터는 전송되지 않습니다)")
        elif status == "rule":
            self.lb_ai_status.configure(
                bg="#eef2f7", fg=MUTED,
                text="규칙 기반 리포트입니다.  "
                     "2단계 설정 화면에서 API 키를 입력하면 심화 리포트가 생성됩니다.")
        else:
            self.lb_ai_status.configure(
                bg="#fdecea", fg=BAD,
                text=f"AI 리포트 생성에 실패하여 규칙 기반으로 대체했습니다 — {status[12:]}")
        self.txt_ai.configure(state="normal")
        self.txt_ai.delete("1.0", "end")
        for line in self.result.insight.splitlines():
            if line.lstrip().startswith("#"):
                self.txt_ai.insert("end", line.lstrip("# ").strip() + "\n", "head")
            else:
                self.txt_ai.insert("end", line + "\n")
        self.txt_ai.configure(state="disabled")

    def draw_map(self) -> None:
        if self.result.features is None or not self.cb_group.get():
            return
        from picqa.quality import usable_only
        from picqa.viz.wafer_map import plot_wafermap
        wafer, band = [s.strip() for s in self.cb_group.get().split("·")]
        metric = self.cb_metric.get()
        df = usable_only(self.result.features)
        sub = df[(df["Wafer"] == wafer) & (df["Band"] == band)]
        if sub.empty or sub[metric].notna().sum() == 0:
            messagebox.showinfo("데이터 없음", "선택한 조합에 표시할 데이터가 없습니다.")
            return
        out = Path(tempfile.gettempdir()) / f"ws_map_{wafer}_{band}_{metric}.png"
        plot_wafermap(sub, metric, out, title=f"{wafer} {band}밴드 — {metric}")
        img = tk.PhotoImage(file=str(out))
        # 화면에 맞게 축소 (PhotoImage는 정수 배율만 지원)
        if img.width() > 900:
            img = img.subsample(max(1, img.width() // 780))
        self.map_canvas.configure(image=img, text="")
        self.map_canvas.image = img  # 참조 유지
        self.set_status(f"{wafer} {band}밴드 {metric} 지도 생성됨")

    # -------------------------------------------------------- 내보내기
    def export_csv(self) -> None:
        if self.result.features is None:
            return
        folder = filedialog.askdirectory(title="CSV를 저장할 폴더 선택")
        if not folder:
            return
        out = Path(folder)
        self.result.features.to_csv(out / "features_quality.csv",
                                    index=False, encoding="utf-8-sig")
        self.result.capability.to_csv(out / "capability_summary.csv",
                                      index=False, encoding="utf-8-sig")
        messagebox.showinfo("저장 완료", f"CSV 2개를 저장했습니다.\n{out}")
        self.set_status(f"CSV 저장 완료 — {out}")

    def export_html(self) -> None:
        if self.result.features is None:
            return
        path = filedialog.asksaveasfilename(
            title="HTML 대시보드 저장", defaultextension=".html",
            initialfile="wafersense_report.html",
            filetypes=[("HTML 파일", "*.html")])
        if not path:
            return
        from picqa.report.dashboard import build_dashboard
        build_dashboard(self.result.features, self.result.capability,
                        self.result.insight, Path(path))
        self.set_status(f"대시보드 저장 완료 — {path}")
        if messagebox.askyesno("저장 완료", "브라우저에서 지금 열어볼까요?"):
            webbrowser.open(Path(path).resolve().as_uri())

    def destroy(self) -> None:  # noqa: D102
        if self.workdir and self.workdir.exists():
            shutil.rmtree(self.workdir, ignore_errors=True)
        super().destroy()


def main() -> int:
    app = WaferSenseApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
