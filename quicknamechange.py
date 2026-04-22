import os
import tkinter as tk
from tkinter import filedialog, ttk
from collections import defaultdict


def rename_files_in_folder(folder):
    date_groups = defaultdict(list)
    for filename in sorted(os.listdir(folder)):
        name, ext = os.path.splitext(filename)
        if name.isdigit() and len(name) >= 8:
            date_key = name[:8]
            date_groups[date_key].append(filename)

    if not date_groups:
        return []

    rename_map = {}
    for date_key, files in date_groups.items():
        yyyy, mm, dd = date_key[0:4], date_key[4:6], date_key[6:8]
        friendly_date = f"{mm}-{dd}-{yyyy}"
        if len(files) == 1:
            ext = os.path.splitext(files[0])[1]
            rename_map[files[0]] = f"{friendly_date}{ext}"
        else:
            for i, original in enumerate(files, start=1):
                ext = os.path.splitext(original)[1]
                rename_map[original] = f"{friendly_date} pt {i}{ext}"

    results = []
    for old, new in rename_map.items():
        os.rename(os.path.join(folder, old), os.path.join(folder, new))
        results.append((old, new))
    return results


# ── GUI ───────────────────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Quick Name Change")
        self.resizable(True, True)
        self.configure(bg="#f5f5f5")
        self.minsize(700, 460)
        self._build_ui()
        self._center()

    def _center(self):
        self.update_idletasks()
        w, h = 760, 520
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")

    def _build_ui(self):
        ACCENT   = "#2196F3"
        BTN_FG   = "white"
        CARD_BG  = "white"
        LABEL_FG = "#333333"

        # ── Header ──────────────────────────────────────────────────────────
        header = tk.Frame(self, bg=ACCENT, pady=18)
        header.pack(fill="x")
        tk.Label(header, text="Quick Name Change", font=("Segoe UI", 18, "bold"),
                 bg=ACCENT, fg="white").pack()
        tk.Label(header, text="Renames YYYYMMDD… files to MM-DD-YYYY format",
                 font=("Segoe UI", 10), bg=ACCENT, fg="#BBDEFB").pack()

        # ── Folder picker ────────────────────────────────────────────────────
        card = tk.Frame(self, bg=CARD_BG, padx=20, pady=18,
                        relief="flat", bd=0, highlightthickness=1,
                        highlightbackground="#e0e0e0")
        card.pack(fill="x", padx=20, pady=(18, 0))

        tk.Label(card, text="Folder", font=("Segoe UI", 9, "bold"),
                 bg=CARD_BG, fg="#777").pack(anchor="w")

        row = tk.Frame(card, bg=CARD_BG)
        row.pack(fill="x", pady=(4, 0))

        self.folder_var = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.folder_var,
                         font=("Segoe UI", 10), relief="solid", bd=1,
                         bg="#fafafa", fg=LABEL_FG)
        entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

        tk.Button(row, text="Browse…", command=self._browse,
                  bg=ACCENT, fg=BTN_FG, font=("Segoe UI", 10, "bold"),
                  relief="flat", padx=14, pady=6, cursor="hand2",
                  activebackground="#1976D2", activeforeground="white"
                  ).pack(side="left")

        tk.Button(row, text="▶  Rename Files", command=self._run,
                  bg="#4CAF50", fg=BTN_FG, font=("Segoe UI", 10, "bold"),
                  relief="flat", padx=14, pady=6, cursor="hand2",
                  activebackground="#388E3C", activeforeground="white"
                  ).pack(side="left", padx=(8, 0))

        # ── Results table ────────────────────────────────────────────────────
        table_frame = tk.Frame(self, bg=CARD_BG, padx=20, pady=14,
                               relief="flat", bd=0, highlightthickness=1,
                               highlightbackground="#e0e0e0")
        table_frame.pack(fill="both", expand=True, padx=20, pady=12)

        tk.Label(table_frame, text="Results", font=("Segoe UI", 9, "bold"),
                 bg=CARD_BG, fg="#777").pack(anchor="w", pady=(0, 6))

        cols = ("original", "renamed")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings",
                                 selectmode="browse")
        self.tree.heading("original", text="Original File Name")
        self.tree.heading("renamed",  text="Renamed To")
        self.tree.column("original", width=330, anchor="w")
        self.tree.column("renamed",  width=330, anchor="w")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview",          font=("Segoe UI", 10), rowheight=28, background="white")
        style.configure("Treeview.Heading",  font=("Segoe UI", 10, "bold"), background="#e3f2fd", foreground="#1565C0")
        style.map("Treeview",                background=[("selected", "#BBDEFB")], foreground=[("selected", "#000")])

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # ── Status bar ───────────────────────────────────────────────────────
        self.status_var = tk.StringVar(value="Select a folder and click Rename Files.")
        status_bar = tk.Label(self, textvariable=self.status_var,
                              font=("Segoe UI", 9), bg="#eeeeee", fg="#555",
                              anchor="w", padx=12, pady=6)
        status_bar.pack(fill="x", side="bottom")

    def _browse(self):
        folder = filedialog.askdirectory(title="Select Folder to Rename")
        if folder:
            self.folder_var.set(folder)

    def _run(self):
        folder = self.folder_var.get().strip()
        if not folder:
            self.status_var.set("⚠  Please select a folder first.")
            return
        if not os.path.isdir(folder):
            self.status_var.set("⚠  Folder not found.")
            return

        # Clear previous results
        for row in self.tree.get_children():
            self.tree.delete(row)

        results = rename_files_in_folder(folder)

        if not results:
            self.status_var.set("No matching files found (expected names starting with YYYYMMDD).")
            return

        for i, (old, new) in enumerate(results):
            tag = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", values=(old, new), tags=(tag,))

        self.tree.tag_configure("even", background="#ffffff")
        self.tree.tag_configure("odd",  background="#f5f9ff")

        self.status_var.set(f"✔  Done — {len(results)} file(s) renamed in: {folder}")


if __name__ == "__main__":
    App().mainloop()

