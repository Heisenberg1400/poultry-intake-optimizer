"""Klasik Windows görünümlü çevrimdışı planlama arayüzü."""

from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .win_drop import enable_drop
from .workflow import create_plan


class PlannerWindow:
    def __init__(self, root):
        self.root = root
        self.source = None
        self.busy = False
        self.events = Queue()
        self.root.title("Poultry Intake Optimizer | Canlı Kabul Planlaması")
        self.root.minsize(500, 220)
        self.root.columnconfigure(0, weight=1)
        style = ttk.Style(root)
        style.theme_use("winnative" if "winnative" in style.theme_names() else "classic")
        body = ttk.Frame(root, padding=16)
        body.grid(sticky="nsew")
        body.columnconfigure(0, weight=1)
        group = ttk.LabelFrame(body, text=" Girdi Excel dosyası ", padding=10)
        group.grid(sticky="ew")
        group.columnconfigure(0, weight=1)
        self.path_text = tk.StringVar()
        self.path_entry = ttk.Entry(group, textvariable=self.path_text,
                                    state="readonly", width=48)
        self.path_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.browse = ttk.Button(group, text="Dosya seç…", command=self.choose)
        self.browse.grid(row=0, column=1)
        self.hint = ttk.Label(group, text="Bir .xlsx dosyası seçin.")
        self.hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.submit = ttk.Button(body, text="Planı oluştur…", command=self.start,
                                 state="disabled")
        self.submit.grid(row=1, column=0, sticky="e", pady=12)
        self.status = tk.StringVar(value="Hazır")
        ttk.Label(body, textvariable=self.status, anchor="w", relief="sunken",
                  padding=5).grid(row=2, column=0, sticky="ew")
        self.detach_drop = enable_drop(root, self.dropped)
        if self.detach_drop:
            self.hint.configure(text="Excel dosyasını bu pencereye de bırakabilirsiniz.")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def choose(self):
        filename = filedialog.askopenfilename(parent=self.root, title="Girdi Excel dosyasını seçin",
                                              filetypes=[("Excel çalışma kitabı", "*.xlsx")])
        if filename:
            self.dropped([filename])

    def dropped(self, paths):
        if self.busy:
            return
        if len(paths) != 1 or Path(paths[0]).suffix.lower() != ".xlsx" or not Path(paths[0]).is_file():
            messagebox.showwarning("Dosya seçimi", "Tek bir .xlsx dosyası seçin.", parent=self.root)
            return
        self.source = Path(paths[0])
        self.path_text.set(str(self.source))
        self.path_entry.xview_moveto(1)
        self.submit.configure(state="normal")
        self.status.set("Dosya seçildi.")

    def start(self):
        if self.busy or self.source is None:
            return
        target = filedialog.asksaveasfilename(parent=self.root, title="Operasyon planını kaydet",
                                              initialdir=str(self.source.parent),
                                              initialfile=self.source.stem + "_Plan.xlsx",
                                              defaultextension=".xlsx",
                                              filetypes=[("Excel çalışma kitabı", "*.xlsx")])
        if not target:
            return
        self.busy = True
        self.submit.configure(state="disabled")
        self.browse.configure(state="disabled")
        self.status.set("Planlama başlatıldı…")
        Thread(target=self.work, args=(self.source, target), daemon=True).start()
        self.root.after(80, self.poll)

    def work(self, source, target):
        try:
            result = create_plan(source, target, lambda msg: self.events.put(("status", msg)))
            detail = ("En iyi plan kanıtlandı." if result["status"] == "OPTIMAL"
                      else "Uygun plan bulundu. En iyi olduğu kanıtlanmadı.")
            self.events.put(("done", f"{detail}\n\n{target}"))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def poll(self):
        try:
            while True:
                event, message = self.events.get_nowait()
                if event == "status":
                    self.status.set(message)
                    continue
                self.busy = False
                self.browse.configure(state="normal")
                self.submit.configure(state="normal")
                if event == "done":
                    self.status.set("Plan kaydedildi.")
                    messagebox.showinfo("Plan hazır", message, parent=self.root)
                else:
                    self.status.set("Plan oluşturulamadı.")
                    messagebox.showerror("Planlama", message, parent=self.root)
                return
        except Empty:
            self.root.after(80, self.poll)

    def close(self):
        if self.busy:
            self.status.set("Planlama sürüyor. İşlem tamamlandığında pencereyi kapatabilirsiniz.")
            return
        if self.detach_drop:
            self.detach_drop()
        self.root.destroy()


def run():
    root = tk.Tk()
    PlannerWindow(root)
    root.mainloop()
