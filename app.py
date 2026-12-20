"""Descargador de videos de YouTube (GUI) basado en yt-dlp.

Uso: python app.py
Requisitos: pip install -r requirements.txt  y tener ffmpeg instalado.
"""
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import yt_dlp

try:  # ffmpeg incluido: no hace falta instalarlo aparte
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:  # noqa: BLE001
    FFMPEG = None

BEST = "Mejor calidad disponible"
AUDIO = "Solo audio (MP3)"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Descargador de YouTube")
        self.geometry("560x330")
        self.resizable(False, False)

        self.q = queue.Queue()
        self.url = tk.StringVar()
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.quality = tk.StringVar(value=BEST)
        self.status = tk.StringVar(value="Pegá un link y tocá «Analizar».")
        self.title_var = tk.StringVar(value="")

        pad = {"padx": 12, "pady": 6}
        frm = ttk.Frame(self)
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        ttk.Label(frm, text="Link del video:").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.url, width=48).grid(row=1, column=0, columnspan=2, sticky="we", **pad)
        self.btn_scan = ttk.Button(frm, text="Analizar", command=self.scan)
        self.btn_scan.grid(row=1, column=2, **pad)

        ttk.Label(frm, textvariable=self.title_var, wraplength=520, foreground="#555").grid(
            row=2, column=0, columnspan=3, sticky="w", **pad)

        ttk.Label(frm, text="Calidad:").grid(row=3, column=0, sticky="w", **pad)
        self.combo = ttk.Combobox(frm, textvariable=self.quality, state="readonly",
                                  values=[BEST, AUDIO], width=30)
        self.combo.grid(row=3, column=1, sticky="w", **pad)

        ttk.Label(frm, text="Guardar en:").grid(row=4, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.folder, width=36).grid(row=4, column=1, sticky="we", **pad)
        ttk.Button(frm, text="Elegir…", command=self.pick_folder).grid(row=4, column=2, **pad)

        self.btn_dl = ttk.Button(frm, text="Descargar", command=self.download)
        self.btn_dl.grid(row=5, column=0, columnspan=3, **pad)

        self.bar = ttk.Progressbar(frm, maximum=100)
        self.bar.grid(row=6, column=0, columnspan=3, sticky="we", **pad)
        ttk.Label(frm, textvariable=self.status).grid(row=7, column=0, columnspan=3, sticky="w", **pad)

        self.after(100, self.poll)

    # ---------- utilidades de UI ----------
    def pick_folder(self):
        d = filedialog.askdirectory(initialdir=self.folder.get())
        if d:
            self.folder.set(d)

    def poll(self):
        """Procesa mensajes del hilo de trabajo (seguro para tkinter)."""
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "status":
                    self.status.set(data)
                elif kind == "progress":
                    self.bar["value"] = data
                elif kind == "formats":
                    title, heights = data
                    self.title_var.set(title)
                    values = [BEST] + [f"{h}p" for h in heights] + [AUDIO]
                    self.combo["values"] = values
                    self.quality.set(BEST)
                    self.btn_scan.config(state="normal")
                elif kind == "done":
                    self.btn_dl.config(state="normal")
                    self.btn_scan.config(state="normal")
                elif kind == "error":
                    self.btn_dl.config(state="normal")
                    self.btn_scan.config(state="normal")
                    self.status.set("Error.")
                    messagebox.showerror("Error", data)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    # ---------- acciones ----------
    def scan(self):
        url = self.url.get().strip()
        if not url:
            messagebox.showwarning("Falta el link", "Pegá el link del video.")
            return
        self.btn_scan.config(state="disabled")
        self.status.set("Analizando…")
        threading.Thread(target=self._scan, args=(url,), daemon=True).start()

    def _scan(self):
        url = self.url.get().strip()
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
                info = ydl.extract_info(url, download=False)
            heights = sorted(
                {f["height"] for f in info.get("formats", [])
                 if f.get("height") and f.get("vcodec") != "none"},
                reverse=True,
            )
            self.q.put(("formats", (info.get("title", ""), heights)))
            self.q.put(("status", f"Listo. {len(heights)} calidades encontradas."))
        except Exception as e:  # noqa: BLE001
            self.q.put(("error", str(e)))

    def download(self):
        url = self.url.get().strip()
        if not url:
            messagebox.showwarning("Falta el link", "Pegá el link del video.")
            return
        self.btn_dl.config(state="disabled")
        self.btn_scan.config(state="disabled")
        self.bar["value"] = 0
        threading.Thread(
            target=self._download,
            args=(url, self.quality.get(), self.folder.get()),
            daemon=True,
        ).start()

    def _hook(self, d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                self.q.put(("progress", d["downloaded_bytes"] / total * 100))
            speed = d.get("_speed_str", "").strip()
            eta = d.get("_eta_str", "").strip()
            self.q.put(("status", f"Descargando… {speed}  ETA {eta}"))
        elif d["status"] == "finished":
            self.q.put(("progress", 100))
            self.q.put(("status", "Procesando (unir audio y video)…"))

    def _download(self, url, quality, folder):
        opts = {
            "outtmpl": str(Path(folder) / "%(title)s.%(ext)s"),
            "noplaylist": True,
            "progress_hooks": [self._hook],
            "quiet": True,
        }
        if FFMPEG:
            opts["ffmpeg_location"] = FFMPEG
        if quality == AUDIO:
            opts["format"] = "bestaudio/best"
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "320",
            }]
        else:
            if quality == BEST:
                fmt = "bestvideo+bestaudio/best"
            else:
                h = int(quality.rstrip("p"))
                fmt = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]"
            opts["format"] = fmt
            opts["merge_output_format"] = "mp4"
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            self.q.put(("status", f"¡Listo! Guardado en {folder}"))
            self.q.put(("done", None))
        except Exception as e:  # noqa: BLE001
            self.q.put(("error", str(e)))


if __name__ == "__main__":
    App().mainloop()
