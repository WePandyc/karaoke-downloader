"""
Descargador de Musica / Karaoke desde YouTube
==============================================
Descarga una cancion (o lista de reproduccion) de YouTube en formato normal
o en version karaoke (instrumental, sin voz, usando Demucs). Soporta MP3 y FLAC.
Permite ingresar etiquetas de Artista y Album manualmente, tanto para
nuevas descargas como para archivos que ya estan en la carpeta de salida.

Requisitos (desde codigo fuente):
    pip install -r requirements.txt
    + ffmpeg instalado en el sistema (el .exe ya lo incluye empaquetado)

Uso:
    python karaoke_downloader.py
"""

import io
import multiprocessing
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext


# ---------- Compatibilidad con ejecutable PyInstaller (--windowed) ----------
class _NullWriter(io.TextIOBase):
    """Evita errores cuando sys.stdout o sys.stderr son None en modo --windowed."""

    def write(self, s):
        return len(s) if s else 0

    def flush(self):
        pass

    def isatty(self):
        return False


def _ensure_std_streams():
    if sys.stdout is None:
        sys.stdout = _NullWriter()
    if sys.stderr is None:
        sys.stderr = _NullWriter()


def _hide_windows_subprocesses():
    """Evita que aparezcan ventanas negras de consola al ejecutar ffmpeg/ffprobe
    desde el ejecutable en Windows."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return

    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    orig_popen = subprocess.Popen

    class _NoWindowPopen(orig_popen):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("creationflags", 0)
            kwargs["creationflags"] |= create_no_window
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoWindowPopen


def _get_base_dir() -> Path:
    """Devuelve la carpeta base de recursos (PyInstaller _MEIPASS o carpeta del script)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def _configure_ffmpeg() -> str | None:
    """Busca ffmpeg/ffprobe empaquetados o en el sistema y los antepone a PATH."""
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    candidates = [
        _get_base_dir() / "ffmpeg",
        _get_base_dir(),
    ]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([exe_dir / "ffmpeg", exe_dir])

    for folder in candidates:
        if (folder / exe_name).is_file():
            folder_str = str(folder)
            current_path = os.environ.get("PATH", "")
            if folder_str not in current_path.split(os.pathsep):
                os.environ["PATH"] = folder_str + os.pathsep + current_path
            return folder_str

    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return str(Path(system_ffmpeg).parent)
    return None


_ensure_std_streams()
_hide_windows_subprocesses()
FFMPEG_DIR = _configure_ffmpeg()

try:
    import yt_dlp
except ImportError:
    print("Falta yt-dlp. Instala con: pip install yt-dlp")
    sys.exit(1)

try:
    import demucs.separate
except ImportError:
    print("Falta demucs. Instala con: pip install demucs")
    sys.exit(1)

try:
    from mutagen.id3 import ID3NoHeaderError
    from mutagen.easyid3 import EasyID3
    from mutagen.mp3 import MP3
    from mutagen.flac import FLAC
except ImportError:
    print("Falta mutagen. Instala con: pip install mutagen")
    sys.exit(1)


# ---------- Paleta de colores (estilo "Catppuccin Mocha") ----------
BG = "#1e1e2e"
SURFACE = "#313244"
SURFACE_DARK = "#181825"
TEXT = "#cdd6f4"
SUBTEXT = "#a6adc8"
ACCENT = "#cba6f7"      # morado (karaoke)
ACCENT_2 = "#89b4fa"    # azul (normal)
SUCCESS = "#a6e3a1"     # verde
ERROR = "#f38ba8"       # rojo
WARNING = "#fab387"     # naranja / durazno


class KaraokeDownloaderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Descargador de Musica / Karaoke")
        self.root.geometry("740x720")
        self.root.configure(bg=BG)
        self.root.minsize(650, 600)

        self._set_window_icon()

        self.url_var = tk.StringVar()
        self.output_dir = tk.StringVar(value=str(Path.home() / "Karaoke"))
        self.format_var = tk.StringVar(value="mp3")
        self.delay_var = tk.StringVar(value="2")
        self.artist_var = tk.StringVar()
        self.album_var = tk.StringVar()
        self.is_processing = False

        self._build_ui()

    def _set_window_icon(self):
        icon_path = _get_base_dir() / "assets" / "icon.ico"
        if icon_path.is_file():
            try:
                self.root.iconbitmap(str(icon_path))
            except Exception:
                pass

    # ---------------- UI ----------------
    def _build_ui(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", pady=(20, 10), padx=30)

        tk.Label(
            header, text="Descargador de Musica / Karaoke",
            font=("Helvetica", 20, "bold"), bg=BG, fg=ACCENT
        ).pack(anchor="w")

        tk.Label(
            header,
            text="Pega un enlace de YouTube, elige formato y modo de descarga",
            font=("Helvetica", 10), bg=BG, fg=SUBTEXT
        ).pack(anchor="w")

        # Entrada de URL
        self._labeled_section("Enlace de YouTube:")
        url_entry = tk.Entry(
            self.root, textvariable=self.url_var,
            font=("Helvetica", 11),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief="flat", bd=10
        )
        url_entry.pack(fill="x", padx=30, pady=(0, 10))

        # Carpeta de salida
        self._labeled_section("Carpeta de salida:")
        path_frame = tk.Frame(self.root, bg=BG)
        path_frame.pack(fill="x", padx=30, pady=(0, 10))

        path_entry = tk.Entry(
            path_frame, textvariable=self.output_dir,
            font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief="flat", bd=10
        )
        path_entry.pack(side="left", fill="x", expand=True)

        tk.Button(
            path_frame, text="Examinar",
            command=self._browse_folder,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_DARK,
            relief="flat", padx=15, pady=6, cursor="hand2",
            font=("Helvetica", 10)
        ).pack(side="right", padx=(8, 0))

        # Selector de formato
        self._labeled_section("Formato de audio:")
        format_frame = tk.Frame(self.root, bg=BG)
        format_frame.pack(fill="x", padx=30, pady=(0, 10))

        for value, label in (("mp3", "MP3 (192 kbps)"), ("flac", "FLAC (sin perdida)")):
            tk.Radiobutton(
                format_frame, text=label, variable=self.format_var, value=value,
                bg=BG, fg=TEXT, selectcolor=SURFACE_DARK,
                activebackground=BG, activeforeground=TEXT,
                font=("Helvetica", 10), cursor="hand2"
            ).pack(side="left", padx=(0, 20))

        # Etiquetas manuales (Artista y Álbum)
        self._labeled_section("Etiquetas manuales (Artista y Álbum):")
        tags_container = tk.Frame(self.root, bg=BG)
        tags_container.pack(fill="x", padx=30, pady=(0, 10))

        fields_frame = tk.Frame(tags_container, bg=BG)
        fields_frame.pack(fill="x")

        # Artista
        artist_col = tk.Frame(fields_frame, bg=BG)
        artist_col.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(
            artist_col, text="Artista (opcional):",
            font=("Helvetica", 9), bg=BG, fg=SUBTEXT
        ).pack(anchor="w")
        artist_entry = tk.Entry(
            artist_col, textvariable=self.artist_var,
            font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief="flat", bd=8
        )
        artist_entry.pack(fill="x", pady=(2, 0))

        # Álbum
        album_col = tk.Frame(fields_frame, bg=BG)
        album_col.pack(side="left", fill="x", expand=True, padx=(10, 0))
        tk.Label(
            album_col, text="Álbum (opcional):",
            font=("Helvetica", 9), bg=BG, fg=SUBTEXT
        ).pack(anchor="w")
        album_entry = tk.Entry(
            album_col, textvariable=self.album_var,
            font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief="flat", bd=8
        )
        album_entry.pack(fill="x", pady=(2, 0))

        # Acciones para archivos en la carpeta de salida
        actions_frame = tk.Frame(tags_container, bg=BG)
        actions_frame.pack(fill="x", pady=(10, 0))

        tk.Button(
            actions_frame, text="🏷️ Aplicar Artista/Álbum a carpeta",
            command=self._apply_tags_to_folder,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_DARK,
            relief="flat", padx=12, pady=6, cursor="hand2",
            font=("Helvetica", 9, "bold")
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            actions_frame, text="📋 Ver / Editar canciones de la carpeta",
            command=self._open_folder_tag_manager,
            bg=SURFACE, fg=ACCENT, activebackground=SURFACE_DARK,
            relief="flat", padx=12, pady=6, cursor="hand2",
            font=("Helvetica", 9, "bold")
        ).pack(side="left")

        tk.Label(
            tags_container,
            text="* Al descargar se usan estos valores si los llenas. También puedes aplicarlos a los archivos ya descargados en la carpeta.",
            font=("Helvetica", 8, "italic"), bg=BG, fg=SUBTEXT
        ).pack(anchor="w", pady=(6, 0))

        # Espera entre descargas
        self._labeled_section("Espera entre canciones en listas (segundos):")
        delay_frame = tk.Frame(self.root, bg=BG)
        delay_frame.pack(fill="x", padx=30, pady=(0, 10))

        tk.Spinbox(
            delay_frame, from_=0, to=60, textvariable=self.delay_var,
            width=5, font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT,
            relief="flat", buttonbackground=SURFACE
        ).pack(side="left")

        tk.Label(
            delay_frame,
            text="  Ayuda a evitar bloqueos de YouTube por exceso de solicitudes",
            font=("Helvetica", 9), bg=BG, fg=SUBTEXT
        ).pack(side="left")

        # Botones de descarga (separados)
        btn_frame = tk.Frame(self.root, bg=BG)
        btn_frame.pack(pady=15)

        self.normal_btn = tk.Button(
            btn_frame, text="Descargar Normal",
            command=lambda: self._start_download(mode="normal"),
            bg=ACCENT_2, fg=BG, activebackground="#74a8f5",
            font=("Helvetica", 12, "bold"),
            relief="flat", padx=20, pady=12, cursor="hand2"
        )
        self.normal_btn.pack(side="left", padx=10)

        self.karaoke_btn = tk.Button(
            btn_frame, text="Descargar Karaoke",
            command=lambda: self._start_download(mode="karaoke"),
            bg=ACCENT, fg=BG, activebackground="#b492f0",
            font=("Helvetica", 12, "bold"),
            relief="flat", padx=20, pady=12, cursor="hand2"
        )
        self.karaoke_btn.pack(side="left", padx=10)

        # Barra de progreso y estilos
        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Karaoke.Horizontal.TProgressbar",
            troughcolor=SURFACE_DARK, background=ACCENT,
            bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT
        )
        style.configure(
            "TagManager.Treeview",
            background=SURFACE_DARK,
            foreground=TEXT,
            fieldbackground=SURFACE_DARK,
            font=("Helvetica", 9),
            rowheight=24
        )
        style.configure(
            "TagManager.Treeview.Heading",
            background=SURFACE,
            foreground=ACCENT,
            font=("Helvetica", 9, "bold")
        )
        style.map(
            "TagManager.Treeview",
            background=[("selected", ACCENT)],
            foreground=[("selected", BG)]
        )

        self.progress = ttk.Progressbar(
            self.root, mode="indeterminate", length=400,
            style="Karaoke.Horizontal.TProgressbar"
        )
        self.progress.pack(pady=(0, 10))

        # Log de estado
        self._labeled_section("Estado:")
        log_frame = tk.Frame(self.root, bg=BG)
        log_frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))

        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=8,
            bg=SURFACE_DARK, fg=SUCCESS,
            font=("Courier New", 10),
            relief="flat", bd=8, wrap="word"
        )
        self.log_text.pack(fill="both", expand=True)
        self.log_text.config(state="disabled")

        self._log("Listo. Pega un enlace y elige 'Normal' o 'Karaoke'.")
        if not FFMPEG_DIR:
            self._log("AVISO: No se detecto FFmpeg en el sistema. Algunas conversiones pueden fallar.")

    def _labeled_section(self, text: str):
        tk.Label(
            self.root, text=text, font=("Helvetica", 10, "bold"),
            bg=BG, fg=TEXT
        ).pack(anchor="w", padx=30, pady=(6, 4))

    def _append_log(self, message: str):
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"{message}\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")
        self.root.update_idletasks()

    def _log(self, message: str):
        if threading.current_thread() is threading.main_thread():
            self._append_log(message)
        else:
            self.root.after(0, self._append_log, message)

    def _browse_folder(self):
        folder = filedialog.askdirectory(initialdir=self.output_dir.get())
        if folder:
            self.output_dir.set(folder)

    # ---------------- Gestión de etiquetas en carpeta ----------------
    def _apply_tags_to_folder(self):
        folder = Path(self.output_dir.get().strip())
        if not folder.exists() or not folder.is_dir():
            messagebox.showwarning("Atencion", f"La carpeta no existe:\n{folder}")
            return

        artista = self.artist_var.get().strip()
        album = self.album_var.get().strip()

        if not artista and not album:
            messagebox.showwarning(
                "Campos vacios",
                "Ingresa un Artista o Album en los campos manuales para aplicarlo a las canciones de la carpeta."
            )
            return

        archivos = [
            f for f in folder.iterdir()
            if f.is_file() and f.suffix.lower() in (".mp3", ".flac")
        ]

        if not archivos:
            messagebox.showinfo(
                "Sin archivos",
                f"No se encontraron archivos MP3 o FLAC en:\n{folder}"
            )
            return

        detalles = []
        if artista:
            detalles.append(f"• Artista: '{artista}'")
        if album:
            detalles.append(f"• Album: '{album}'")
        detalles_str = "\n".join(detalles)

        if not messagebox.askyesno(
            "Confirmar aplicacion",
            f"Se aplicaran las siguientes etiquetas a {len(archivos)} cancion(es) en:\n{folder}\n\n"
            f"{detalles_str}\n\n"
            f"¿Deseas continuar?"
        ):
            return

        self._log(f"\nAplicando etiquetas manuales a canciones en: {folder}...")
        modificados = 0
        for f in sorted(archivos):
            try:
                self._write_tags(
                    f,
                    titulo=None,
                    artista=artista if artista else None,
                    album=album if album else None
                )
                self._log(f"   ✓ Actualizado: {f.name}")
                modificados += 1
            except Exception as e:
                self._log(f"   ✗ Error en {f.name}: {e}")

        self._log(f"Listo. Se actualizaron las etiquetas de {modificados} archivo(s).\n")
        messagebox.showinfo(
            "Etiquetas actualizadas",
            f"Se actualizaron exitosamente {modificados} cancion(es) en:\n{folder}"
        )

    def _open_folder_tag_manager(self):
        folder = Path(self.output_dir.get().strip())
        if not folder.exists() or not folder.is_dir():
            messagebox.showwarning("Atencion", f"La carpeta de salida no existe:\n{folder}")
            return

        win = tk.Toplevel(self.root)
        win.title(f"Gestor de Etiquetas - {folder.name}")
        win.geometry("840x580")
        win.configure(bg=BG)
        win.minsize(700, 480)
        win.transient(self.root)

        header_frame = tk.Frame(win, bg=BG)
        header_frame.pack(fill="x", padx=20, pady=(15, 10))

        tk.Label(
            header_frame, text=f"Canciones en: {folder}",
            font=("Helvetica", 11, "bold"), bg=BG, fg=ACCENT_2,
            anchor="w"
        ).pack(side="left", fill="x", expand=True)

        table_frame = tk.Frame(win, bg=BG)
        table_frame.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        columns = ("filename", "title", "artist", "album")
        tree = ttk.Treeview(
            table_frame, columns=columns, show="headings",
            selectmode="browse", style="TagManager.Treeview"
        )
        tree.heading("filename", text="Archivo")
        tree.heading("title", text="Titulo")
        tree.heading("artist", text="Artista")
        tree.heading("album", text="Album")

        tree.column("filename", width=250, anchor="w")
        tree.column("title", width=200, anchor="w")
        tree.column("artist", width=160, anchor="w")
        tree.column("album", width=160, anchor="w")

        v_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=v_scroll.set)

        tree.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")

        sel_file_var = tk.StringVar(value="(Selecciona una cancion de la tabla)")
        sel_title_var = tk.StringVar()
        sel_artist_var = tk.StringVar()
        sel_album_var = tk.StringVar()
        sel_path = [None]

        def cargar_canciones():
            tree.delete(*tree.get_children())
            archivos = [
                f for f in folder.iterdir()
                if f.is_file() and f.suffix.lower() in (".mp3", ".flac")
            ]
            for f in sorted(archivos):
                t = self._read_tags(f)
                tree.insert(
                    "", "end", iid=str(f),
                    values=(f.name, t["title"], t["artist"], t["album"])
                )
            sel_file_var.set("(Selecciona una cancion de la tabla)")
            sel_title_var.set("")
            sel_artist_var.set("")
            sel_album_var.set("")
            sel_path[0] = None

        tk.Button(
            header_frame, text="🔄 Recargar",
            command=cargar_canciones,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_DARK,
            relief="flat", padx=10, pady=4, cursor="hand2",
            font=("Helvetica", 9)
        ).pack(side="right")

        edit_panel = tk.LabelFrame(
            win, text=" Editar etiquetas de cancion ",
            font=("Helvetica", 10, "bold"), bg=BG, fg=TEXT,
            bd=1, relief="groove"
        )
        edit_panel.pack(fill="x", padx=20, pady=(0, 15))

        file_info_frame = tk.Frame(edit_panel, bg=BG)
        file_info_frame.pack(fill="x", padx=10, pady=(6, 4))
        tk.Label(
            file_info_frame, text="Archivo: ",
            font=("Helvetica", 9, "bold"), bg=BG, fg=SUBTEXT
        ).pack(side="left")
        tk.Label(
            file_info_frame, textvariable=sel_file_var,
            font=("Helvetica", 9), bg=BG, fg=TEXT, wraplength=700, justify="left"
        ).pack(side="left")

        inputs_frame = tk.Frame(edit_panel, bg=BG)
        inputs_frame.pack(fill="x", padx=10, pady=(4, 8))

        t_col = tk.Frame(inputs_frame, bg=BG)
        t_col.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tk.Label(t_col, text="Titulo:", font=("Helvetica", 9), bg=BG, fg=SUBTEXT).pack(anchor="w")
        tk.Entry(
            t_col, textvariable=sel_title_var, font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat", bd=6
        ).pack(fill="x", pady=(2, 0))

        a_col = tk.Frame(inputs_frame, bg=BG)
        a_col.pack(side="left", fill="x", expand=True, padx=6)
        tk.Label(a_col, text="Artista:", font=("Helvetica", 9), bg=BG, fg=SUBTEXT).pack(anchor="w")
        tk.Entry(
            a_col, textvariable=sel_artist_var, font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat", bd=6
        ).pack(fill="x", pady=(2, 0))

        al_col = tk.Frame(inputs_frame, bg=BG)
        al_col.pack(side="left", fill="x", expand=True, padx=(6, 0))
        tk.Label(al_col, text="Album:", font=("Helvetica", 9), bg=BG, fg=SUBTEXT).pack(anchor="w")
        tk.Entry(
            al_col, textvariable=sel_album_var, font=("Helvetica", 10),
            bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat", bd=6
        ).pack(fill="x", pady=(2, 0))

        def on_select(event):
            selected = tree.selection()
            if not selected:
                return
            item_id = selected[0]
            item = tree.item(item_id)
            values = item["values"]
            if values:
                sel_path[0] = Path(item_id)
                sel_file_var.set(str(values[0]))
                sel_title_var.set(str(values[1]))
                sel_artist_var.set(str(values[2]))
                sel_album_var.set(str(values[3]))

        tree.bind("<<TreeviewSelect>>", on_select)

        btns_frame = tk.Frame(edit_panel, bg=BG)
        btns_frame.pack(fill="x", padx=10, pady=(4, 10))

        def guardar_seleccionado():
            if not sel_path[0] or not sel_path[0].exists():
                messagebox.showwarning("Atencion", "Selecciona primero una cancion de la lista.")
                return
            nuevo_titulo = sel_title_var.get().strip()
            nuevo_artista = sel_artist_var.get().strip()
            nuevo_album = sel_album_var.get().strip()

            try:
                self._write_tags(
                    sel_path[0],
                    titulo=nuevo_titulo,
                    artista=nuevo_artista,
                    album=nuevo_album
                )
                tree.item(
                    str(sel_path[0]),
                    values=(sel_path[0].name, nuevo_titulo, nuevo_artista, nuevo_album)
                )
                self._log(f"Etiquetas guardadas en: {sel_path[0].name}")
                messagebox.showinfo("Guardado", f"Etiquetas guardadas para:\n{sel_path[0].name}")
            except Exception as e:
                messagebox.showerror("Error", f"No se pudieron guardar las etiquetas:\n{e}")

        def aplicar_a_todos():
            art = sel_artist_var.get().strip()
            alb = sel_album_var.get().strip()
            if not art and not alb:
                messagebox.showwarning(
                    "Atencion",
                    "Ingresa un Artista o Album en los campos de edicion para aplicar a todas las canciones."
                )
                return

            archivos = [
                f for f in folder.iterdir()
                if f.is_file() and f.suffix.lower() in (".mp3", ".flac")
            ]
            if not archivos:
                messagebox.showinfo("Sin archivos", "No hay archivos en la carpeta.")
                return

            if not messagebox.askyesno(
                "Confirmar",
                f"¿Deseas aplicar:\nArtista: '{art or '(sin cambios)'}'\nAlbum: '{alb or '(sin cambios)'}'\n"
                f"a las {len(archivos)} canciones de la carpeta?"
            ):
                return

            for f in archivos:
                try:
                    self._write_tags(
                        f,
                        titulo=None,
                        artista=art if art else None,
                        album=alb if alb else None
                    )
                except Exception:
                    pass
            cargar_canciones()
            self._log(f"Se actualizaron etiquetas en {len(archivos)} canciones de la carpeta.")
            messagebox.showinfo("Listo", f"Se actualizaron las canciones en:\n{folder}")

        tk.Button(
            btns_frame, text="💾 Guardar en seleccionada",
            command=guardar_seleccionado,
            bg=ACCENT, fg=BG, activebackground="#b492f0",
            font=("Helvetica", 9, "bold"),
            relief="flat", padx=12, pady=6, cursor="hand2"
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            btns_frame, text="🏷️ Aplicar Artista y Album a TODAS",
            command=aplicar_a_todos,
            bg=ACCENT_2, fg=BG, activebackground="#74a8f5",
            font=("Helvetica", 9, "bold"),
            relief="flat", padx=12, pady=6, cursor="hand2"
        ).pack(side="left")

        tk.Button(
            btns_frame, text="Cerrar",
            command=win.destroy,
            bg=SURFACE, fg=TEXT, activebackground=SURFACE_DARK,
            font=("Helvetica", 9),
            relief="flat", padx=15, pady=6, cursor="hand2"
        ).pack(side="right")

        cargar_canciones()

    # ---------------- Lógica principal de descarga ----------------
    def _start_download(self, mode: str):
        if self.is_processing:
            return

        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Atencion", "Ingresa un enlace de YouTube.")
            return
        if "youtube.com" not in url and "youtu.be" not in url:
            messagebox.showwarning("Atencion", "El enlace debe ser de YouTube.")
            return

        Path(self.output_dir.get()).mkdir(parents=True, exist_ok=True)

        self.is_processing = True
        self.normal_btn.config(state="disabled")
        self.karaoke_btn.config(state="disabled")
        busy_label = "Descargando..." if mode == "normal" else "Procesando..."
        (self.normal_btn if mode == "normal" else self.karaoke_btn).config(text=busy_label)
        self.progress.start(10)

        threading.Thread(target=self._process, args=(url, mode), daemon=True).start()

    def _process(self, url: str, mode: str):
        fmt = self.format_var.get()  # "mp3" o "flac"
        try:
            delay = max(0.0, float(self.delay_var.get()))
        except ValueError:
            delay = 2.0
        output_path = Path(self.output_dir.get())
        temp_dir = output_path / "_temp_karaoke"
        temp_dir.mkdir(exist_ok=True)

        manual_artist = self.artist_var.get().strip() or None
        manual_album = self.album_var.get().strip() or None

        if manual_artist or manual_album:
            self._log(
                f"\nEtiquetas manuales configuradas: "
                f"Artista='{manual_artist or '(auto)'}' | Album='{manual_album or '(auto)'}'"
            )

        try:
            urls, playlist_title = self._resolve_urls(url)
            total = len(urls)
            if total > 1:
                self._log(f"\nLista de reproduccion detectada: {total} videos.")
                if playlist_title and not manual_album:
                    self._log(f"Album a usar en las etiquetas: {playlist_title}")

            ok_count = 0
            failed_items = []

            for i, (video_url, titulo) in enumerate(urls, start=1):
                if i > 1 and delay > 0:
                    time.sleep(delay)

                prefix = f"[{i}/{total}] " if total > 1 else ""
                etiqueta = titulo if titulo else video_url
                try:
                    self._log(f"\n{prefix}Descargando audio ({fmt.upper()})"
                               f"{f' - {titulo}' if titulo else ''}...")
                    audio_file = self._download_audio(
                        video_url, temp_dir, fmt,
                        album=playlist_title,
                        manual_artist=manual_artist,
                        manual_album=manual_album
                    )
                    self._log(f"   OK: {audio_file.name}")

                    if mode == "normal":
                        final_path = output_path / audio_file.name
                        shutil.move(str(audio_file), str(final_path))
                        self._log(f"   Guardado en: {final_path}")

                    else:
                        self._log(f"   {prefix}Separando voz con Demucs (la primera vez descarga el modelo ~80 MB)...")
                        instrumental = self._remove_vocals(audio_file, temp_dir, fmt)
                        final_name = f"{audio_file.stem} (Karaoke).{fmt}"
                        final_path = output_path / final_name
                        shutil.move(str(instrumental), str(final_path))

                        titulo_tag, artista_tag = self._parse_title_artist(
                            {"title": audio_file.stem}
                        )
                        artista_final = manual_artist if manual_artist else artista_tag
                        album_final = manual_album if manual_album else playlist_title

                        self._write_tags(
                            final_path, f"{titulo_tag} (Karaoke)", artista_final,
                            album_final, fmt
                        )
                        self._log(f"   Guardado en: {final_path}")

                    ok_count += 1

                except Exception as item_error:
                    failed_items.append((etiqueta, str(item_error)))
                    self._log(f"   Error con '{etiqueta}': {item_error}")
                    continue

            shutil.rmtree(temp_dir, ignore_errors=True)

            if total > 1:
                fail_count = len(failed_items)
                self._log(f"\nListo. {ok_count} de {total} descargados correctamente"
                           f"{f' ({fail_count} con error)' if fail_count else ''}.\n")
                if failed_items:
                    self._log("Videos con error:")
                    for etiqueta, _ in failed_items:
                        self._log(f"   - {etiqueta}")
                self.root.after(
                    0, lambda ok=ok_count, tot=total, out=output_path: messagebox.showinfo(
                        "Proceso terminado",
                        f"{ok} de {tot} canciones descargadas.\n"
                        f"Carpeta: {out}"
                    )
                )
            else:
                self._log("\nListo. Descarga completada.\n")
                self.root.after(
                    0, lambda out=output_path: messagebox.showinfo(
                        "Exito", f"Archivo creado en:\n{out}"
                    )
                )

        except Exception as e:
            err_msg = str(e)
            self._log(f"\nError: {err_msg}")
            self.root.after(0, lambda msg=err_msg: messagebox.showerror("Error", msg))
            shutil.rmtree(temp_dir, ignore_errors=True)

        finally:
            self.root.after(0, self._reset_ui)

    def _resolve_urls(self, url: str):
        """Si la URL es una playlist, devuelve (lista_de_(url,titulo), titulo_playlist).
        Si es un solo video, devuelve ([(url, None)], None)."""
        if "list=" not in url:
            return [(url, None)], None

        self._log("Analizando enlace (verificando si es una lista)...")
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        playlist_title = info.get("title") if info.get("_type") == "playlist" else None

        if "entries" in info and info["entries"]:
            entries = [e for e in info["entries"] if e]
            result = []
            for e in entries:
                video_url = e.get("url") or f"https://www.youtube.com/watch?v={e['id']}"
                titulo = e.get("title") or "(sin titulo disponible)"
                result.append((video_url, titulo))
            return result, playlist_title

        return [(url, None)], None

    def _download_audio(self, url: str, temp_dir: Path, fmt: str, album: str = None,
                        manual_artist: str = None, manual_album: str = None) -> Path:
        """Descarga el mejor audio del video, lo convierte al formato elegido
        y le escribe las etiquetas de titulo/artista/album. Si el usuario indico
        artista o album manualmente, se aplican esos valores."""
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": str(temp_dir / "%(title)s.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": "192" if fmt == "mp3" else None,
            }],
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
        }
        if FFMPEG_DIR:
            ydl_opts["ffmpeg_location"] = FFMPEG_DIR

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            out_file = Path(filename).with_suffix(f".{fmt}")
            if not out_file.exists():
                raise FileNotFoundError(f"No se encontro el archivo: {out_file}")

        titulo_auto, artista_auto = self._parse_title_artist(info)
        titulo = titulo_auto
        artista = manual_artist if manual_artist else artista_auto
        album_final = manual_album if manual_album else album

        self._write_tags(out_file, titulo, artista, album_final, fmt)
        return out_file

    def _parse_title_artist(self, info: dict):
        """Intenta obtener titulo y artista limpios de la metadata de YouTube."""
        raw_title = info.get("title") or ""
        artista = info.get("artist") or info.get("creator") or info.get("uploader") or ""

        if not info.get("artist") and not info.get("creator") and " - " in raw_title:
            partes = raw_title.split(" - ", 1)
            if len(partes) == 2 and partes[0].strip() and partes[1].strip():
                artista = partes[0].strip()
                raw_title = partes[1].strip()

        return raw_title, artista

    def _read_tags(self, file_path: Path) -> dict:
        """Lee las etiquetas ID3 (mp3) o Vorbis (flac)."""
        fmt = file_path.suffix.lower().lstrip(".")
        res = {"title": "", "artist": "", "album": ""}
        try:
            if fmt == "mp3":
                try:
                    tags = EasyID3(file_path)
                    res["title"] = (tags.get("title") or [""])[0]
                    res["artist"] = (tags.get("artist") or [""])[0]
                    res["album"] = (tags.get("album") or [""])[0]
                except ID3NoHeaderError:
                    pass
            elif fmt == "flac":
                tags = FLAC(file_path)
                res["title"] = (tags.get("title") or [""])[0]
                res["artist"] = (tags.get("artist") or [""])[0]
                res["album"] = (tags.get("album") or [""])[0]
        except Exception:
            pass
        return res

    def _write_tags(self, file_path: Path, titulo: str = None, artista: str = None,
                    album: str = None, fmt: str = None):
        """Escribe etiquetas ID3 (mp3) o Vorbis (flac). Solo modifica campos no None."""
        if not fmt:
            fmt = file_path.suffix.lower().lstrip(".")
        try:
            if fmt == "mp3":
                try:
                    tags = EasyID3(file_path)
                except ID3NoHeaderError:
                    audio = MP3(file_path)
                    audio.add_tags()
                    audio.save()
                    tags = EasyID3(file_path)

                if titulo is not None:
                    tags["title"] = titulo
                if artista is not None:
                    tags["artist"] = artista
                if album is not None:
                    tags["album"] = album
                tags.save()

            elif fmt == "flac":
                tags = FLAC(file_path)
                if titulo is not None:
                    tags["title"] = titulo
                if artista is not None:
                    tags["artist"] = artista
                if album is not None:
                    tags["album"] = album
                tags.save()

        except Exception as e:
            self._log(f"   Aviso: no se pudieron escribir etiquetas en '{file_path.name}' ({e})")

    def _remove_vocals(self, audio_file: Path, temp_dir: Path, fmt: str) -> Path:
        """Usa Demucs (htdemucs) para extraer pista sin voz, en mp3 o flac."""
        args = [
            "--two-stems", "vocals",
            "-n", "htdemucs",
            "-o", str(temp_dir),
        ]
        args.append("--flac" if fmt == "flac" else "--mp3")
        args.append(str(audio_file))

        demucs.separate.main(args)

        ext = "flac" if fmt == "flac" else "mp3"
        result = temp_dir / "htdemucs" / audio_file.stem / f"no_vocals.{ext}"
        if not result.exists():
            raise FileNotFoundError(
                f"Demucs no genero el archivo esperado: {result}"
            )
        return result

    def _reset_ui(self):
        self.is_processing = False
        self.normal_btn.config(state="normal", text="Descargar Normal")
        self.karaoke_btn.config(state="normal", text="Descargar Karaoke")
        self.progress.stop()


def _close_pyinstaller_splash():
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


def main():
    root = tk.Tk()
    KaraokeDownloaderApp(root)
    _close_pyinstaller_splash()
    root.mainloop()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
