"""Локальная проверка текстовой выписки без импорта в базу."""

import logging
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException
from PIL import ImageTk

from finlab.statement import (
    Sheet,
    diagnostics,
    lines_from_page,
    minor,
    parse_lines,
    totals,
)

logging.disable(logging.CRITICAL)
BG = "#f3f6f9"
INK = "#143049"
TEAL = "#006c60"


def money(n):
    whole, cents = divmod(abs(n), 100)
    number = f"{whole:,}".replace(",", " ")
    return ("−" if n < 0 else "") + f"{number},{cents:02} ₽"


class Inspector(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("FinLab   /   Проверка PDF")
        self.geometry(
            f"{min(1440, self.winfo_screenwidth() - 60)}x{min(890, self.winfo_screenheight() - 90)}"
        )
        self.minsize(890, 600)
        self.configure(bg=BG)
        self.report_callback_exception = self.failure
        self.pdf = self.image = self.job = None
        self.sheets, self.rows = [], []
        self.page = 0
        self.sign = tk.BooleanVar()
        self.only_issues = tk.BooleanVar()
        self.zoom = tk.IntVar(value=100)
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
        style.configure("TButton", background="#e0e9ef", padding=(9, 6), borderwidth=0)
        style.configure("Open.TButton", background=TEAL, foreground="white")
        style.map("Open.TButton", background=[("active", "#00564e")])
        style.configure(
            "Treeview", rowheight=31, background="white", fieldbackground="white"
        )
        style.map(
            "Treeview",
            background=[("selected", TEAL)],
            foreground=[("selected", "white")],
        )
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), padding=5)
        bar = ttk.Frame(self, padding=(16, 12))
        bar.pack(fill="x")
        ttk.Label(
            bar, text="FinLab   /   Проверка выписки", font=("Segoe UI", 15, "bold")
        ).pack(side="left")
        for label, fn in [
            ("Открыть PDF", self.choose),
            ("Закрыть файл", self.clear),
            ("Сводка без реквизитов", self.summary),
        ]:
            ttk.Button(
                bar,
                text=label,
                command=fn,
                style="Open.TButton" if label == "Открыть PDF" else "TButton",
            ).pack(side="right", padx=4)
        self.status = ttk.Label(
            self, foreground=TEAL, font=("Segoe UI", 11, "bold"), padding=(16, 3)
        )
        self.status.pack(fill="x")
        self.stats = ttk.Label(self, padding=(16, 4))
        self.stats.pack(fill="x")
        options = ttk.Frame(self, padding=(14, 4))
        options.pack(fill="x")
        ttk.Checkbutton(
            options,
            text="В моей выписке суммы без знака — списания",
            variable=self.sign,
            command=self.refresh,
        ).pack(side="left")
        ttk.Checkbutton(
            options,
            text="Только строки для проверки",
            variable=self.only_issues,
            command=self.refresh,
        ).pack(side="left", padx=16)
        ttk.Button(options, text="Сверить итоги", command=self.compare).pack(
            side="right"
        )
        ttk.Label(
            self,
            text="Выберите строку для подсветки в PDF. Итоги включают только полные строки с известным знаком.",
            padding=(16, 4),
        ).pack(fill="x")
        split = ttk.Panedwindow(self, orient="horizontal")
        split.pack(fill="both", expand=True, padx=14, pady=8)
        a = ttk.Frame(split, width=590)
        b = ttk.Frame(split, width=500)
        a.pack_propagate(False)
        b.pack_propagate(False)
        split.add(a, weight=1)
        split.add(b, weight=1)
        self.details = tk.Text(
            a,
            height=5,
            wrap="word",
            font=("Segoe UI", 10),
            padx=10,
            pady=8,
            relief="flat",
            fg=INK,
        )
        self.details.pack(side="bottom", fill="x", pady=(6, 0))
        grid = ttk.Frame(a)
        grid.pack(fill="both", expand=True)
        grid.rowconfigure(0, weight=1)
        grid.columnconfigure(0, weight=1)
        columns = [
            "Стр.",
            "Дата",
            "Сумма",
            "Категория",
            "Статус",
            "Остаток",
            "Время",
            "Вторая дата",
            "Код",
            "Описание",
        ]
        self.tree = ttk.Treeview(
            grid, columns=columns, show="headings", selectmode="browse"
        )
        for col, width in zip(columns, [50, 94, 110, 146, 170, 115, 75, 110, 80, 450]):
            self.tree.heading(col, text=col)
            self.tree.column(
                col,
                width=width,
                stretch=False,
                anchor="e" if col in ("Сумма", "Остаток") else "w",
            )
        self.tree.tag_configure("review", background="#fff1d2")
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.scrollable(grid, self.tree)
        nav = ttk.Frame(b)
        nav.pack(fill="x", pady=(0, 5))
        ttk.Button(nav, text="‹", width=3, command=lambda: self.move(-1)).pack(
            side="left"
        )
        self.page_label = ttk.Label(nav, text="Страница —", padding=(6, 0))
        self.page_label.pack(side="left")
        ttk.Button(nav, text="›", width=3, command=lambda: self.move(1)).pack(
            side="left"
        )
        zoom = ttk.Combobox(
            nav,
            textvariable=self.zoom,
            values=(100, 150, 200),
            width=4,
            state="readonly",
        )
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.render())
        ttk.Label(nav, text="Масштаб, %  ").pack(side="right")
        self.tabs = ttk.Notebook(b)
        self.tabs.pack(fill="both", expand=True)
        pane = ttk.Frame(self.tabs)
        self.tabs.add(pane, text="  Оригинал  ")
        pane.rowconfigure(0, weight=1)
        pane.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            pane, bg="#dfe7ed", width=350, height=300, highlightthickness=0
        )
        self.scrollable(pane, self.canvas)
        self.canvas.bind(
            "<MouseWheel>",
            lambda e: self.canvas.yview_scroll(-int(e.delta / 120) * 3, "units"),
        )
        self.resize_job = None
        self.canvas.bind("<Configure>", self.resize_preview)
        self.raw = tk.Text(
            self.tabs,
            wrap="word",
            width=42,
            height=12,
            font=("Consolas", 10),
            padx=10,
            pady=10,
        )
        self.tabs.add(self.raw, text="  Извлечённый текст  ")
        ttk.Label(
            self,
            text="Только на этом компьютере   ·   Файл не копируется   ·   База и ИИ не используются   ·   Распознавание сканов отключено",
            padding=(14, 8),
        ).pack(fill="x")
        self.clear()

    @staticmethod
    def scrollable(frame, widget):
        widget.grid(row=0, column=0, sticky="nsew")
        for axis, orient in [("x", "horizontal"), ("y", "vertical")]:
            scroll = ttk.Scrollbar(
                frame, orient=orient, command=getattr(widget, axis + "view")
            )
            scroll.grid(
                row=int(axis == "x"),
                column=int(axis == "y"),
                sticky="ew" if axis == "x" else "ns",
            )
            widget.configure(**{axis + "scrollcommand": scroll.set})

    @staticmethod
    def write(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")

    def clear(self):
        if self.job:
            self.after_cancel(self.job)
        if self.pdf:
            self.pdf.close()
        self.pdf = self.image = self.job = None
        self.sheets, self.rows = [], []
        self.page = 0
        self.sign.set(False)
        self.only_issues.set(False)
        self.tree.delete(*self.tree.get_children())
        self.canvas.delete("all")
        self.write(self.details, "")
        self.write(self.raw, "")
        self.status.configure(
            text="Откройте текстовый PDF выписки по одному рублёвому счёту."
        )
        self.stats.configure(
            text="Для проверки знака сравните известную покупку и зачисление с оригиналом."
        )
        self.page_label.configure(text="Страница —")

    def quit_app(self):
        self.clear()
        self.destroy()

    def failure(self, *_):
        messagebox.showerror(
            "Проверка PDF",
            "Не удалось выполнить действие. Проверьте формат документа.",
            parent=self,
        )

    def resize_preview(self, event):
        if self.resize_job:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(250, self.render)

    def choose(self):
        path = filedialog.askopenfilename(
            parent=self, title="Выберите выписку", filetypes=[("PDF", "*.pdf")]
        )
        if not path:
            return
        self.clear()
        password = ""
        while True:
            try:
                self.pdf = pdfplumber.open(path, password=password)
                if not self.pdf.pages:
                    raise ValueError()
                break
            except (PDFPasswordIncorrect, PdfminerException) as exc:
                if not isinstance(exc, PDFPasswordIncorrect) and not isinstance(
                    exc.__context__, PDFPasswordIncorrect
                ):
                    self.clear()
                    self.failure()
                    return
                password = simpledialog.askstring(
                    "Защищённый PDF",
                    "Введите пароль к документу",
                    show="*",
                    parent=self,
                )
                if password is None:
                    return
            except Exception:  # noqa: BLE001 — ошибки парсера могут содержать данные документа
                self.clear()
                self.failure()
                return
        self.next_page()

    def next_page(self):
        self.job = None
        index = len(self.sheets)
        if index < len(self.pdf.pages):
            page = self.pdf.pages[index]
            self.status.configure(
                text=f"Чтение страницы {index + 1} из {len(self.pdf.pages)}…"
            )
            try:
                sheet = parse_lines(lines_from_page(page), index + 1)
            except Exception:  # noqa: BLE001 — отмечаем сбой одной страницы и продолжаем
                sheet = Sheet([], 0, [], "Ошибка чтения")
            finally:
                page.close()
            self.sheets.append(sheet)
            self.rows.extend(sheet.rows)
            self.job = self.after(1, self.next_page)
            return
        self.refresh()
        self.move(0)

    def refresh(self):
        if not self.sheets or self.job:
            return
        self.tree.delete(*self.tree.get_children())
        self.write(self.details, "")
        self.canvas.delete("highlight")
        debit, credit, count = totals(self.rows, self.sign.get())
        starts = sum(bool(r.date) for r in self.rows)
        failed = sum(bool(s.error) for s in self.sheets)
        self.status.configure(
            text=f"Страниц: {len(self.sheets)}   ·   Начал операций: {starts}   ·   Учтено: {count}   ·   Проверить строк: {len(self.rows) - count}   ·   Страниц без разбора: {failed}"
        )
        self.stats.configure(
            text=f"Предварительно     Списания: {money(debit)}      Поступления: {money(credit)}      Изменение остатка: {money(credit - debit)}"
        )
        for i, r in enumerate(self.rows):
            check = r.status(self.sign.get())
            review = check != "Разобрано"
            if self.only_issues.get() and not review:
                continue
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    r.page,
                    r.date,
                    r.amount,
                    r.category,
                    check,
                    r.balance,
                    r.time,
                    r.second_date,
                    r.code,
                    r.description,
                ),
                tags=("review",) if review else (),
            )

    def move(self, delta):
        if self.job or not 0 <= self.page + delta < len(self.sheets):
            return
        self.tree.selection_remove(*self.tree.selection())
        self.page += delta
        self.write(self.details, "")
        self.render()

    def select(self, event=None):
        if not self.tree.selection():
            return
        r = self.rows[int(self.tree.selection()[0])]
        self.page = r.page - 1
        self.write(
            self.details,
            f"{r.date} {r.time}   ·   {r.category}   ·   {r.status(self.sign.get())}\n"
            f"Сумма {r.amount or '—'}     Остаток {r.balance or '—'}\n"
            f"Вторая дата {r.second_date or '—'}     Код {r.code or '—'}\n{r.description}",
        )
        self.render()

    def render(self):
        if self.job or not self.sheets:
            return
        sheet = self.sheets[self.page]
        self.page_label.configure(
            text=f"{self.page + 1} / {len(self.sheets)}   {sheet.error or f'Заголовки {sheet.headers}/4'}"
        )
        self.write(self.raw, "\n".join(line.text for line in sheet.lines))
        self.canvas.delete("all")
        page = self.pdf.pages[self.page]
        width = max(460, self.canvas.winfo_width()) * self.zoom.get() // 100
        try:
            if width * width * page.height / page.width > 16000000:
                raise ValueError()
            img = page.to_image(
                width=width, antialias=True, force_mediabox=True
            ).original
            self.image = ImageTk.PhotoImage(img)
        except Exception:  # noqa: BLE001 — сохраняем доступ к тексту при сбое рендера
            self.canvas.configure(scrollregion=(0, 0, 400, 120))
            self.canvas.create_text(
                15,
                35,
                text="Просмотр недоступен. Откройте вкладку с текстом.",
                anchor="w",
            )
            return
        self.canvas.create_image(0, 0, anchor="nw", image=self.image)
        self.canvas.configure(scrollregion=(0, 0, img.width, img.height))
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        if self.tree.selection():
            r = self.rows[int(self.tree.selection()[0])]
            scale = img.height / page.height
            top = (r.top - page.bbox[1]) * scale
            self.canvas.create_rectangle(
                2,
                top - 3,
                img.width - 2,
                (r.bottom - page.bbox[1]) * scale + 3,
                outline="#eb721e",
                width=2,
                tags="highlight",
            )
            self.canvas.yview_moveto(max(0, top - 90) / img.height)
            for i, line in enumerate(sheet.lines, 1):
                if r.top <= line.top <= r.bottom:
                    self.raw.tag_add("match", f"{i}.0", f"{i}.end")
                    self.raw.see(f"{i}.0")
            self.raw.tag_configure("match", background="#ffdd99")

    def summary(self):
        if not self.sheets or self.job:
            return
        text = diagnostics(self.sheets)
        if messagebox.askyesno(
            "Сводка без реквизитов",
            text + "\n\nСкопировать только эти счётчики в буфер обмена?",
            parent=self,
        ):
            self.clipboard_clear()
            self.clipboard_append(text)

    def compare(self):
        if not self.sheets or self.job:
            return
        debit, credit, n = totals(self.rows, self.sign.get())
        result = []
        for name, actual in [("Списания", debit), ("Поступления", credit)]:
            answer = simpledialog.askstring(
                "Контрольные итоги",
                f"{name} за весь период из PDF, без знака (например 1 200,50)",
                parent=self,
            )
            if answer is None:
                return
            try:
                value = minor(answer)
                if value < 0:
                    raise ValueError()
            except ValueError:
                messagebox.showwarning(
                    "Формат суммы",
                    "Введите неотрицательную сумму с двумя знаками после запятой.",
                    parent=self,
                )
                return
            result.append(
                f"{name}: {money(actual)}   ·   разница с PDF: {money(actual - value)}"
            )
        result.append(
            f"Учтено строк: {n} из {len(self.rows)}. Совпадение итогов не гарантирует полноту."
        )
        messagebox.showinfo(
            "Сумма разобранных строк минус итог из PDF", "\n".join(result), parent=self
        )


if __name__ == "__main__":
    Inspector().mainloop()
