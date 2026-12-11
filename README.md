# Descargador de Música / Karaoke desde YouTube

Aplicación de escritorio para Windows (interfaz gráfica estilo **Catppuccin Mocha**) que descarga canciones o listas de reproducción completas desde YouTube en **MP3 (192 kbps)** o **FLAC (sin pérdida)**, en versión **normal** o en versión **karaoke (instrumental, sin voz)** usando IA (**Demucs `htdemucs`**).

Además incluye un **gestor de etiquetas** integrado para ver y editar Título, Artista y Álbum (ID3 para MP3 y Vorbis para FLAC) tanto al descargar como en archivos ya guardados.

---

## Características

- Descarga de **videos individuales** y **listas de reproducción completas** de YouTube.
- **Modo Normal**: descarga el audio original en MP3 o FLAC.
- **Modo Karaoke**: separa y elimina la voz automáticamente con el modelo de IA `htdemucs` de Demucs.
- **Etiquetas manuales y automáticas**: detecta Título/Artista/Álbum o permite sobrescribirlos manualmente.
- **Gestor de etiquetas por carpeta**: tabla interactiva para editar una canción o aplicar Artista/Álbum a todas a la vez.
- **Ejecutable portátil (`.exe`)**: no requiere instalar Python ni FFmpeg en la PC de tus amigos.

---

## Para usuarios (solo abrir el `.exe`)

1. Ve a la sección **Releases** de este repositorio y descarga `KaraokeDownloader.exe`.
2. Haz doble clic en `KaraokeDownloader.exe` (la ventana de carga aparece mientras se inicializa el motor de audio).
   - *Nota de Windows SmartScreen*: como el ejecutable no tiene firma comercial, Windows puede mostrar *"Windows protegió su PC"*. Haz clic en **Más información → Ejecutar de todas formas**.
3. Pega un enlace de YouTube, elige la carpeta de salida y el formato (**MP3** o **FLAC**), y pulsa **Descargar Normal** o **Descargar Karaoke**.

> **Primera vez usando Modo Karaoke:** Demucs descargará automáticamente el modelo de IA `htdemucs` (~80 MB) la primera vez que separes una canción. Después queda guardado en tu equipo y no vuelve a descargarse.

---

## Ejecutar desde código fuente (desarrollo)

### Requisitos
- Python 3.11 o 3.12
- [FFmpeg](https://ffmpeg.org/) en el `PATH` (`winget install yt-dlp.FFmpeg`)

### Con `uv` (recomendado)
```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
.\.venv\Scripts\python.exe karaoke_downloader.py
```

### Con `pip`
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python karaoke_downloader.py
```

---

## Compilar tu propio `.exe` (Windows)

El script `build_exe.py` empaqueta Python, `yt-dlp`, `demucs`, `torch`, `mutagen`, el ícono, la pantalla de carga y **FFmpeg/FFprobe** dentro de un solo `dist\KaraokeDownloader.exe`.

```powershell
# Opcional: si quieres un .exe mas ligero, coloca ffmpeg.exe, ffprobe.exe y sus DLLs
# de una compilacion "essentials_shared" dentro de la carpeta ./ffmpeg/
.\build.ps1
```

También puedes compilar en modo carpeta (arranque instantáneo) con:
```powershell
.\build.ps1 --onedir
```

### Publicar una nueva versión en GitHub Releases
```powershell
.\build.ps1
gh release create v1.0.1 dist\KaraokeDownloader.exe --title "Karaoke Downloader v1.0.1" --generate-notes
```

---

## Licencia

Distribuido bajo la licencia [MIT](LICENSE).
