"""
信用卡帳單辨識系統 - Tkinter GUI 主應用程式
"""
import os
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Dict, List, Optional

from config import (
    ALL_EXTENSIONS,
    API_KEY_FILE,
    CATEGORIES,
    CURRENCIES,
    PDF_PASSWORD_ENV,
    PDF_PASSWORD_FILE,
    SUPPORTED_EXTENSIONS,
)
from data_manager import DataManager
from processor import FileProcessor

# ─────────────────────────────────────────────
# 色彩主題
# ─────────────────────────────────────────────
C = {
    "primary":       "#1565C0",
    "primary_dark":  "#0D47A1",
    "primary_light": "#E3F2FD",
    "accent":        "#E65100",
    "accent_hover":  "#BF360C",
    "success":       "#2E7D32",
    "bg":            "#F0F4F8",
    "surface":       "#FFFFFF",
    "text":          "#1A1A2E",
    "text_muted":    "#6B7280",
    "border":        "#D1D5DB",
    "row_even":      "#FFFFFF",
    "row_odd":       "#F7FAFD",
    "status_bg":     "#E8F5E9",
}

# 表格欄位定義：(欄位 key, 標題, 寬度)
COLUMNS = [
    ("date",      "消費日期", 100),
    ("amount",    "金額",      80),
    ("merchant",  "商家名稱", 160),
    ("category",  "類別",      80),
    ("currency",  "幣別",      60),
    ("card_last4","末四碼",    70),
    ("notes",     "備註",     200),
]

FONT_NORMAL = ("Microsoft JhengHei UI", 10)
FONT_BOLD   = ("Microsoft JhengHei UI", 10, "bold")
FONT_TITLE  = ("Microsoft JhengHei UI", 15, "bold")
FONT_SMALL  = ("Microsoft JhengHei UI",  9)


# ─────────────────────────────────────────────
# API Key 工具函式
# ─────────────────────────────────────────────

def _load_api_key() -> str:
    return API_KEY_FILE.read_text(encoding="utf-8").strip() if API_KEY_FILE.exists() else ""


def _load_pdf_password() -> str:
    env_value = os.getenv(PDF_PASSWORD_ENV, "").strip()
    if env_value:
        return env_value
    return PDF_PASSWORD_FILE.read_text(encoding="utf-8").strip() if PDF_PASSWORD_FILE.exists() else ""


def _save_api_key(key: str) -> None:
    API_KEY_FILE.write_text(key, encoding="utf-8")


def _save_pdf_password(password: str) -> None:
    PDF_PASSWORD_FILE.write_text(password, encoding="utf-8")


# ─────────────────────────────────────────────
# 設定對話框
# ─────────────────────────────────────────────

class SettingsDialog(tk.Toplevel):
    """輸入並儲存 Google Gemini API Key 的對話框。"""

    def __init__(self, parent: tk.Tk):
        super().__init__(parent)
        self.title("設定 API Key / PDF 密碼")
        self.geometry("480x260")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: Optional[str] = None
        self._build()
        self._center(parent)

    def _build(self) -> None:
        f = ttk.Frame(self, padding=20)
        f.pack(fill=tk.BOTH, expand=True)

        ttk.Label(f, text="Google Gemini API Key：", font=FONT_BOLD).pack(anchor=tk.W)

        self._key_var = tk.StringVar(value=_load_api_key())
        self._entry = ttk.Entry(f, textvariable=self._key_var, width=55, show="*")
        self._entry.pack(fill=tk.X, pady=(4, 0))

        # 顯示 / 隱藏切換
        self._show = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f, text="顯示 Key", variable=self._show,
            command=lambda: self._entry.config(show="" if self._show.get() else "*"),
        ).pack(anchor=tk.W, pady=(3, 0))

        ttk.Label(f, text="PDF 密碼（如檔案有加密）：", font=FONT_BOLD).pack(anchor=tk.W, pady=(10, 0))
        self._pdf_var = tk.StringVar(value=_load_pdf_password())
        self._pdf_entry = ttk.Entry(f, textvariable=self._pdf_var, width=55, show="*")
        self._pdf_entry.pack(fill=tk.X, pady=(4, 0))

        self._show_pdf = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f, text="顯示 PDF 密碼", variable=self._show_pdf,
            command=lambda: self._pdf_entry.config(show="" if self._show_pdf.get() else "*"),
        ).pack(anchor=tk.W, pady=(3, 0))

        # 連結
        link = ttk.Label(
            f, text="→ 前往 Google AI Studio 取得 API Key",
            foreground=C["primary"], cursor="hand2", font=FONT_SMALL,
        )
        link.pack(anchor=tk.W, pady=(2, 10))
        link.bind("<Button-1>", lambda _: webbrowser.open("https://aistudio.google.com/app/apikey"))

        btn_row = ttk.Frame(f)
        btn_row.pack(fill=tk.X)
        ttk.Button(btn_row, text="儲存", command=self._save).pack(side=tk.RIGHT)
        ttk.Button(btn_row, text="取消", command=self.destroy).pack(side=tk.RIGHT, padx=(0, 6))

    def _save(self) -> None:
        key = self._key_var.get().strip()
        if not key:
            messagebox.showwarning("提示", "請輸入 API Key", parent=self)
            return
        _save_api_key(key)
        _save_pdf_password(self._pdf_var.get().strip())
        self.result = key
        self.destroy()

    def _center(self, parent: tk.Tk) -> None:
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width()  - self.winfo_width())  // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{x}+{y}")


# ─────────────────────────────────────────────
# 儲存格行內編輯彈出框
# ─────────────────────────────────────────────

class _CellEditor:
    """在 Treeview 儲存格上方浮現輸入框（Entry 或 Combobox）。"""

    def __init__(
        self,
        tree: ttk.Treeview,
        row_id: str,
        col_index: int,
        col_name: str,
        current: str,
        on_commit: Callable[[str, int, str], None],
    ):
        bbox = tree.bbox(row_id, f"#{col_index + 1}")
        if not bbox:
            return

        x, y, w, h = bbox
        abs_x = tree.winfo_rootx() + x
        abs_y = tree.winfo_rooty() + y

        self._committed = False
        self._on_commit = on_commit
        self._row_id = row_id
        self._col_index = col_index

        self._popup = tk.Toplevel(tree)
        self._popup.wm_overrideredirect(True)
        self._popup.lift()
        self._popup.geometry(f"{max(w, 160)}x{h}+{abs_x}+{abs_y}")

        if col_name == "category":
            self._var = tk.StringVar(value=current)
            widget = ttk.Combobox(
                self._popup, textvariable=self._var, values=CATEGORIES, state="readonly"
            )
            widget.bind("<<ComboboxSelected>>", lambda _: self._commit())
        elif col_name == "currency":
            self._var = tk.StringVar(value=current)
            widget = ttk.Combobox(
                self._popup, textvariable=self._var, values=CURRENCIES, state="readonly"
            )
            widget.bind("<<ComboboxSelected>>", lambda _: self._commit())
        else:
            self._var = tk.StringVar(value=current)
            widget = ttk.Entry(self._popup, textvariable=self._var)
            widget.select_range(0, tk.END)
            widget.bind("<Return>",  lambda _: self._commit())
            widget.bind("<Tab>",     lambda _: self._commit())
            widget.bind("<Escape>",  lambda _: self._close())
            widget.bind("<FocusOut>", lambda _: self._popup.after(80, self._commit_if_alive))

        widget.pack(fill=tk.BOTH, expand=True)
        widget.focus_force()
        widget.bind("<Escape>", lambda _: self._close())

    def _commit_if_alive(self) -> None:
        if self._popup.winfo_exists():
            self._commit()

    def _commit(self) -> None:
        if not self._committed:
            self._committed = True
            self._on_commit(self._row_id, self._col_index, self._var.get())
        self._close()

    def _close(self) -> None:
        if self._popup.winfo_exists():
            self._popup.destroy()


# ─────────────────────────────────────────────
# 歷史記錄視窗
# ─────────────────────────────────────────────

class HistoryWindow(tk.Toplevel):
    """顯示所有已儲存記錄的視窗，支援搜尋、匯出 CSV、清空。"""

    _HIST_COLS = [col for col in COLUMNS] + [("saved_at", "儲存時間", 135)]

    def __init__(self, parent: tk.Tk, dm: DataManager):
        super().__init__(parent)
        self.title("歷史記帳記錄")
        self.geometry("960x520")
        self.transient(parent)
        self._dm = dm
        self._all: List[Dict] = []
        self._build()
        self._reload()
        self._center(parent)

    def _build(self) -> None:
        # 工具列
        bar = ttk.Frame(self, padding=(10, 6))
        bar.pack(fill=tk.X)

        ttk.Button(bar, text="匯出 CSV",      command=self._export).pack(side=tk.LEFT)
        ttk.Button(bar, text="清空所有記錄", command=self._clear).pack(side=tk.LEFT, padx=6)
        ttk.Button(bar, text="重新整理",      command=self._reload).pack(side=tk.LEFT)

        ttk.Label(bar, text="搜尋：").pack(side=tk.RIGHT, padx=(0, 4))
        self._search = tk.StringVar()
        self._search.trace_add("write", lambda *_: self._filter())
        ttk.Entry(bar, textvariable=self._search, width=22).pack(side=tk.RIGHT)

        # 表格
        frm = ttk.Frame(self, padding=(10, 0, 10, 8))
        frm.pack(fill=tk.BOTH, expand=True)

        cols = [c[0] for c in self._HIST_COLS]
        self._tree = ttk.Treeview(frm, columns=cols, show="headings")
        for key, label, width in self._HIST_COLS:
            self._tree.heading(key, text=label)
            self._tree.column(key, width=width, minwidth=40)

        vsb = ttk.Scrollbar(frm, orient=tk.VERTICAL,   command=self._tree.yview)
        hsb = ttk.Scrollbar(frm, orient=tk.HORIZONTAL, command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        frm.grid_rowconfigure(0, weight=1)
        frm.grid_columnconfigure(0, weight=1)

        self._tree.tag_configure("even", background=C["row_even"])
        self._tree.tag_configure("odd",  background=C["row_odd"])

        # 統計列
        self._stats = ttk.Label(self, text="", font=FONT_SMALL, foreground=C["text_muted"])
        self._stats.pack(pady=(0, 6))

    def _reload(self) -> None:
        self._all = self._dm.load_records()
        self._render(self._all)

    def _filter(self) -> None:
        kw = self._search.get().lower()
        if not kw:
            self._render(self._all)
            return
        filtered = [r for r in self._all if any(kw in str(v).lower() for v in r.values())]
        self._render(filtered)

    def _render(self, records: List[Dict]) -> None:
        for item in self._tree.get_children():
            self._tree.delete(item)
        for i, r in enumerate(records):
            values = [r.get(c[0], "") for c in self._HIST_COLS]
            self._tree.insert("", tk.END, values=values, tags=("even" if i % 2 == 0 else "odd",))
        total = len(records)
        twd   = sum(r.get("amount", 0) for r in records if r.get("currency") == "TWD")
        self._stats.config(text=f"共 {total} 筆記錄 | TWD 合計：{twd:,.0f} 元")

    def _export(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv",
            filetypes=[("CSV 檔案", "*.csv")], title="匯出為 CSV",
        )
        if path:
            n = self._dm.export_csv(path)
            messagebox.showinfo("完成", f"已匯出 {n} 筆記錄至：\n{path}", parent=self)

    def _clear(self) -> None:
        if messagebox.askyesno(
            "確認清空", "確定要刪除所有歷史記錄嗎？\n此操作無法復原！", parent=self
        ):
            self._dm.save_records([])
            self._all = []
            self._render([])

    def _center(self, parent: tk.Tk) -> None:
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width()  - self.winfo_width())  // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{x}+{y}")


# ─────────────────────────────────────────────
# 主應用程式
# ─────────────────────────────────────────────

class BillRecognitionApp(tk.Tk):
    """信用卡帳單辨識系統主視窗。"""

    def __init__(self):
        super().__init__()
        self.title("💳 信用卡帳單辨識系統")
        self.geometry("950x680")
        self.minsize(750, 520)
        self.configure(bg=C["bg"])

        self._dm = DataManager()
        self._selected_file: Optional[str] = None

        self._setup_styles()
        self._build_ui()
        self._status("就緒。請選擇帳單檔案並確認已設定 API Key。")

    # ── 樣式設定 ──────────────────────────────

    def _setup_styles(self) -> None:
        s = ttk.Style()
        s.theme_use("clam")

        s.configure("TFrame",  background=C["bg"])
        s.configure("TLabel",  background=C["bg"], font=FONT_NORMAL, foreground=C["text"])
        s.configure("TButton", font=FONT_NORMAL, padding=(10, 5))

        s.configure(
            "Primary.TButton",
            background=C["primary"], foreground="white",
            font=FONT_BOLD, padding=(12, 6),
        )
        s.map("Primary.TButton",
              background=[("active", C["primary_dark"]), ("pressed", C["primary_dark"])])

        s.configure(
            "Accent.TButton",
            background=C["accent"], foreground="white",
            font=FONT_BOLD, padding=(12, 6),
        )
        s.map("Accent.TButton",
              background=[("active", C["accent_hover"]), ("pressed", C["accent_hover"])])

        s.configure(
            "Success.TButton",
            background=C["success"], foreground="white",
            font=FONT_BOLD, padding=(12, 6),
        )

        s.configure(
            "Treeview",
            background=C["surface"], foreground=C["text"],
            fieldbackground=C["surface"], rowheight=28, font=FONT_SMALL,
        )
        s.configure(
            "Treeview.Heading",
            background=C["primary"], foreground="white",
            font=FONT_BOLD, padding=(4, 4),
        )
        s.map("Treeview.Heading", background=[("active", C["primary_dark"])])

        s.configure("TLabelframe",       background=C["bg"])
        s.configure("TLabelframe.Label", background=C["bg"], font=FONT_BOLD, foreground=C["primary"])

    # ── UI 建構 ───────────────────────────────

    def _build_ui(self) -> None:
        self._build_header()
        self._build_file_panel()
        self._build_table_panel()
        self._build_action_bar()
        self._build_status_bar()

    def _build_header(self) -> None:
        hdr = tk.Frame(self, bg=C["primary"], pady=10)
        hdr.pack(fill=tk.X)

        tk.Label(
            hdr, text="💳  信用卡帳單辨識系統",
            bg=C["primary"], fg="white", font=FONT_TITLE, padx=16,
        ).pack(side=tk.LEFT)

        tk.Button(
            hdr, text="⚙  設定 API Key",
            bg=C["primary_dark"], fg="white", relief=tk.FLAT,
            activebackground=C["primary"], activeforeground="white",
            font=FONT_SMALL, padx=10, pady=4, cursor="hand2",
            command=self._open_settings,
        ).pack(side=tk.RIGHT, padx=14)

    def _build_file_panel(self) -> None:
        outer = ttk.Frame(self, padding=(14, 10, 14, 0))
        outer.pack(fill=tk.X)

        lf = ttk.LabelFrame(outer, text="選擇帳單檔案", padding=(10, 6))
        lf.pack(fill=tk.X)

        row = ttk.Frame(lf)
        row.pack(fill=tk.X)

        self._file_var = tk.StringVar(value="尚未選擇檔案")
        ttk.Label(row, textvariable=self._file_var, foreground=C["text_muted"]).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        ttk.Button(row, text="瀏覽…", command=self._browse).pack(side=tk.RIGHT)

        ttk.Label(
            lf, text="支援格式：JPG、PNG、BMP、GIF、TIFF、WEBP、PDF、DOCX、XLSX、XLSM",
            foreground=C["text_muted"], font=FONT_SMALL,
        ).pack(anchor=tk.W, pady=(4, 0))

        # 辨識列
        ctrl = ttk.Frame(outer, padding=(0, 8, 0, 0))
        ctrl.pack(fill=tk.X)

        self._rec_btn = ttk.Button(
            ctrl, text="🔍  開始辨識",
            style="Accent.TButton", command=self._start_recognition,
        )
        self._rec_btn.pack(side=tk.LEFT)

        self._progress = ttk.Progressbar(ctrl, mode="indeterminate", length=220)
        self._progress.pack(side=tk.LEFT, padx=(12, 0))

    def _build_table_panel(self) -> None:
        lf = ttk.LabelFrame(
            self, text="辨識結果（雙擊儲存格可編輯）", padding=(10, 6)
        )
        lf.pack(fill=tk.BOTH, expand=True, padx=14, pady=(8, 0))

        # 表格工具列
        bar = ttk.Frame(lf)
        bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(bar, text="＋ 新增列",  command=self._add_row).pack(side=tk.LEFT)
        ttk.Button(bar, text="－ 刪除選中", command=self._delete_row).pack(side=tk.LEFT, padx=6)

        self._stats_label = ttk.Label(bar, text="", foreground=C["text_muted"], font=FONT_SMALL)
        self._stats_label.pack(side=tk.RIGHT)

        # Treeview
        frm = ttk.Frame(lf)
        frm.pack(fill=tk.BOTH, expand=True)

        cols = [c[0] for c in COLUMNS]
        self._tree = ttk.Treeview(frm, columns=cols, show="headings", selectmode="browse")
        for col_id, label, width in COLUMNS:
            self._tree.heading(col_id, text=label)
            self._tree.column(col_id, width=width, minwidth=40)

        vsb = ttk.Scrollbar(frm, orient=tk.VERTICAL,   command=self._tree.yview)
        hsb = ttk.Scrollbar(frm, orient=tk.HORIZONTAL, command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        frm.grid_rowconfigure(0, weight=1)
        frm.grid_columnconfigure(0, weight=1)

        self._tree.tag_configure("even", background=C["row_even"])
        self._tree.tag_configure("odd",  background=C["row_odd"])

        self._tree.bind("<Double-1>", self._on_double_click)
        self._tree.bind("<Delete>",   lambda _: self._delete_row())

    def _build_action_bar(self) -> None:
        bar = ttk.Frame(self, padding=(14, 8))
        bar.pack(fill=tk.X)

        ttk.Button(
            bar, text="💾  儲存記錄",
            style="Primary.TButton", command=self._save_records,
        ).pack(side=tk.LEFT)

        ttk.Button(
            bar, text="📋  歷史記錄",
            command=self._view_history,
        ).pack(side=tk.LEFT, padx=8)

        ttk.Button(
            bar, text="🗑  清空目前結果",
            command=self._clear_current,
        ).pack(side=tk.LEFT)

    def _build_status_bar(self) -> None:
        self._status_var = tk.StringVar()
        tk.Label(
            self, textvariable=self._status_var,
            bg=C["status_bg"], fg=C["text"], font=FONT_SMALL,
            anchor=tk.W, padx=10, pady=4,
        ).pack(fill=tk.X, side=tk.BOTTOM)

    # ── 狀態 / 統計 ───────────────────────────

    def _status(self, msg: str) -> None:
        self._status_var.set(f"  {msg}")

    def _refresh_stats(self) -> None:
        records = self._collect_records()
        if not records:
            self._stats_label.config(text="無記錄")
            return
        twd = sum(r["amount"] for r in records if r.get("currency") == "TWD")
        self._stats_label.config(
            text=f"共 {len(records)} 筆 | TWD 合計：{twd:,.0f} 元"
        )

    # ── 設定 ──────────────────────────────────

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self)
        self.wait_window(dlg)

    # ── 檔案選擇 ──────────────────────────────

    def _browse(self) -> None:
        ext_str = " ".join(f"*{e}" for e in ALL_EXTENSIONS)
        filetypes = [
            ("所有支援格式", ext_str),
            ("圖片",          " ".join(f"*{e}" for e in SUPPORTED_EXTENSIONS["images"])),
            ("PDF",            "*.pdf"),
            ("Word 文件",      "*.docx"),
            ("Excel",          "*.xlsx *.xlsm"),
            ("所有檔案",       "*.*"),
        ]
        path = filedialog.askopenfilename(filetypes=filetypes, title="選擇帳單檔案")
        if path:
            self._selected_file = path
            self._file_var.set(Path(path).name)
            self._status(f"已選擇：{Path(path).name}")

    # ── 辨識流程 ──────────────────────────────

    def _start_recognition(self) -> None:
        if not self._selected_file:
            messagebox.showwarning("提示", "請先選擇帳單檔案")
            return

        api_key = _load_api_key()
        if not api_key:
            if messagebox.askyesno("提示", "尚未設定 API Key，是否立即前往設定？"):
                self._open_settings()
            return

        pdf_password = _load_pdf_password()

        self._rec_btn.config(state="disabled")
        self._progress.start(12)
        self._status("辨識中，請稍候…")

        def _worker():
            try:
                proc = FileProcessor(api_key, pdf_password)
                records = proc.process_file(self._selected_file)
                self.after(0, lambda: self._on_done(records))
            except Exception as exc:
                self.after(0, lambda msg=str(exc): self._on_error(msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_done(self, records: List[Dict[str, Any]]) -> None:
        self._progress.stop()
        self._rec_btn.config(state="normal")

        if not records:
            messagebox.showwarning("提示", "未能從檔案中辨識出消費記錄，請確認檔案內容是否為帳單。")
            self._status("辨識完成，但未找到任何記錄。")
            return

        for r in records:
            self._insert_row(r)

        self._refresh_stats()
        self._status(f"辨識完成！共提取 {len(records)} 筆記錄。確認後請點擊「儲存記錄」。")

    def _on_error(self, msg: str) -> None:
        self._progress.stop()
        self._rec_btn.config(state="normal")

        if "PDF" in msg and "密碼" in msg:
            if messagebox.askyesno("需要 PDF 密碼", f"{msg}\n\n是否前往設定並重試？"):
                self._open_settings()
                self._start_recognition()
                return

        messagebox.showerror(
            "辨識失敗",
            f"發生錯誤：{msg}\n\n請確認：\n1. API Key 是否正確\n2. 網路連線是否正常\n3. 檔案是否損毀",
        )
        self._status(f"辨識失敗：{msg[:60]}…")

    # ── 表格操作 ──────────────────────────────

    def _insert_row(self, record: Dict[str, Any]) -> None:
        idx = len(self._tree.get_children())
        tag = "even" if idx % 2 == 0 else "odd"
        values = [
            record.get("date",      ""),
            record.get("amount",    ""),
            record.get("merchant",  ""),
            record.get("category",  ""),
            record.get("currency",  "TWD"),
            record.get("card_last4",""),
            record.get("notes",     ""),
        ]
        self._tree.insert("", tk.END, values=values, tags=(tag,))

    def _add_row(self) -> None:
        idx = len(self._tree.get_children())
        tag = "even" if idx % 2 == 0 else "odd"
        item = self._tree.insert(
            "", tk.END,
            values=("", "", "", "其他", "TWD", "", ""),
            tags=(tag,),
        )
        self._tree.selection_set(item)
        self._tree.see(item)
        self._refresh_stats()

    def _delete_row(self) -> None:
        for item in self._tree.selection():
            self._tree.delete(item)
        self._refresh_stats()

    def _on_double_click(self, event: tk.Event) -> None:
        region = self._tree.identify_region(event.x, event.y)
        if region != "cell":
            return

        row_id  = self._tree.identify_row(event.y)
        col_tag = self._tree.identify_column(event.x)   # "#1", "#2", …
        if not row_id or not col_tag:
            return

        col_index = int(col_tag[1:]) - 1  # 0-based
        if col_index < 0 or col_index >= len(COLUMNS):
            return

        col_name    = COLUMNS[col_index][0]
        curr_values = self._tree.item(row_id, "values")
        current     = str(curr_values[col_index]) if col_index < len(curr_values) else ""

        def on_commit(rid: str, cidx: int, value: str) -> None:
            vals = list(self._tree.item(rid, "values"))
            vals[cidx] = value
            self._tree.item(rid, values=vals)
            self._refresh_stats()

        _CellEditor(self._tree, row_id, col_index, col_name, current, on_commit)

    # ── 資料動作 ──────────────────────────────

    def _collect_records(self) -> List[Dict[str, Any]]:
        """從 Treeview 讀取目前所有列，轉為字典列表。"""
        records = []
        col_keys = [c[0] for c in COLUMNS]
        for item in self._tree.get_children():
            vals = self._tree.item(item, "values")
            rec: Dict[str, Any] = {}
            for i, key in enumerate(col_keys):
                v = vals[i] if i < len(vals) else ""
                if key == "amount":
                    try:
                        rec[key] = float(str(v).replace(",", ""))
                    except (ValueError, TypeError):
                        rec[key] = 0.0
                else:
                    rec[key] = v
            records.append(rec)
        return records

    def _save_records(self) -> None:
        records = self._collect_records()
        if not records:
            messagebox.showwarning("提示", "目前沒有任何記錄可儲存。")
            return
        n = self._dm.append_records(records)
        messagebox.showinfo("成功", f"已儲存 {n} 筆記錄至 records.json")
        self._status(f"已成功儲存 {n} 筆記錄。")

    def _view_history(self) -> None:
        HistoryWindow(self, self._dm)

    def _clear_current(self) -> None:
        if not self._tree.get_children():
            return
        if messagebox.askyesno("確認", "確定要清空目前辨識結果嗎？"):
            for item in self._tree.get_children():
                self._tree.delete(item)
            self._refresh_stats()
            self._status("已清空目前辨識結果。")
