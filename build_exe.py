"""
Script de compilacion para generar KaraokeDownloader.exe (Windows).
Empaqueta Python, dependencias (yt-dlp, demucs, torch, mutagen),
icono, pantalla de carga (splash) y FFmpeg/FFprobe en un solo .exe.

Uso:
    python build_exe.py
    python build_exe.py --onedir    # genera carpeta en lugar de un solo .exe
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
ICON_PATH = ASSETS_DIR / "icon.ico"
SPLASH_PATH = ASSETS_DIR / "splash.png"


def generate_assets():
    """Genera icon.ico y splash.png con estetica Catppuccin Mocha si no existen."""
    ASSETS_DIR.mkdir(exist_ok=True)
    if ICON_PATH.is_file() and SPLASH_PATH.is_file():
        return

    from PIL import Image, ImageDraw, ImageFont

    # 1. Icono 256x256 (microfono estilizado en Catppuccin Mocha)
    if not ICON_PATH.is_file():
        size = 256
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        # Fondo redondeado
        d.rounded_rectangle([12, 12, 244, 244], radius=56, fill="#1e1e2e", outline="#cba6f7", width=8)

        # Cabeza del microfono
        d.rounded_rectangle([94, 48, 162, 144], radius=34, fill="#cba6f7")
        # Rejilla sutil
        for y in (76, 94, 112):
            d.line([106, y, 150, y], fill="#1e1e2e", width=4)

        # Soporte en U
        d.arc([72, 92, 184, 178], start=0, end=180, fill="#89b4fa", width=10)
        # Base y pie
        d.line([128, 178, 128, 208], fill="#89b4fa", width=10)
        d.rounded_rectangle([92, 204, 164, 216], radius=6, fill="#a6e3a1")

        img.save(
            ICON_PATH,
            format="ICO",
            sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        print(f"Icono generado: {ICON_PATH}")

    # 2. Splash screen 480x200
    if not SPLASH_PATH.is_file():
        w, h = 480, 200
        splash = Image.new("RGB", (w, h), "#1e1e2e")
        d = ImageDraw.Draw(splash)
        d.rounded_rectangle([4, 4, w - 5, h - 5], radius=18, fill="#1e1e2e", outline="#cba6f7", width=3)

        # Icono pequeno a la izquierda
        d.rounded_rectangle([32, 54, 88, 132], radius=28, fill="#cba6f7")
        for y in (76, 92, 108):
            d.line([42, y, 78, y], fill="#1e1e2e", width=3)
        d.arc([20, 88, 100, 152], start=0, end=180, fill="#89b4fa", width=6)
        d.line([60, 152, 60, 168], fill="#89b4fa", width=6)
        d.rounded_rectangle([40, 166, 80, 173], radius=3, fill="#a6e3a1")

        # Fuentes del sistema (fallback a default)
        def load_font(size_px: int, bold: bool = False):
            candidates = [
                "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            ]
            for fp in candidates:
                if Path(fp).is_file():
                    return ImageFont.truetype(fp, size_px)
            return ImageFont.load_default()

        font_title = load_font(22, bold=True)
        font_sub = load_font(14, bold=False)
        font_note = load_font(12, bold=False)

        d.text((124, 52), "Karaoke Downloader", fill="#cba6f7", font=font_title)
        d.text((124, 90), "Cargando motor de audio e IA...", fill="#cdd6f4", font=font_sub)
        d.text((124, 120), "Por favor espera unos segundos", fill="#a6adc8", font=font_note)

        # Barra decorativa
        d.rounded_rectangle([124, 152, 444, 162], radius=5, fill="#313244")
        d.rounded_rectangle([124, 152, 280, 162], radius=5, fill="#89b4fa")

        splash.save(SPLASH_PATH, format="PNG")
        print(f"Splash generado: {SPLASH_PATH}")


def find_ffmpeg_binaries() -> list[Path]:
    """Localiza ffmpeg.exe, ffprobe.exe (y DLLs si es build shared)."""
    local_dir = ROOT / "ffmpeg"
    if (local_dir / "ffmpeg.exe").is_file() and (local_dir / "ffprobe.exe").is_file():
        files = [local_dir / "ffmpeg.exe", local_dir / "ffprobe.exe"]
        files.extend(local_dir.glob("*.dll"))
        return files

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    if ffmpeg_path and ffprobe_path:
        ffmpeg_p = Path(ffmpeg_path).resolve()
        ffprobe_p = Path(ffprobe_path).resolve()
        files = [ffmpeg_p, ffprobe_p]
        # Si es una compilacion shared, tambien incluir sus DLLs hermanas
        for dll in ffmpeg_p.parent.glob("*.dll"):
            if dll not in files:
                files.append(dll)
        return files

    raise FileNotFoundError(
        "No se encontro ffmpeg.exe y ffprobe.exe.\n"
        "Instalalos con: winget install yt-dlp.FFmpeg\n"
        "O coloca ffmpeg.exe y ffprobe.exe dentro de la carpeta ./ffmpeg/"
    )


def build(onedir: bool = False):
    generate_assets()
    ffmpeg_files = find_ffmpeg_binaries()

    print("Binarios FFmpeg que se empaquetaran:")
    for f in ffmpeg_files:
        size_mb = f.stat().st_size / (1024 * 1024)
        print(f"  - {f} ({size_mb:.1f} MB)")

    sep = ";" if os.name == "nt" else ":"

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name", "KaraokeDownloader",
        "--onefile" if not onedir else "--onedir",
        "--icon", str(ICON_PATH),
        "--add-data", f"{ICON_PATH}{sep}assets",
        "--collect-data", "demucs",
        "--collect-submodules", "demucs",
        "--collect-data", "yt_dlp",
        "--collect-submodules", "yt_dlp",
        "--collect-data", "truststore",
        "--collect-all", "sphn",
        "--collect-all", "lameenc",
        "--collect-all", "safetensors",
        "--collect-all", "hf_xet",
        "--hidden-import", "huggingface_hub",
        "--hidden-import", "julius",
        "--hidden-import", "einops",
        "--hidden-import", "mutagen.easyid3",
        "--hidden-import", "mutagen.id3",
        "--hidden-import", "mutagen.mp3",
        "--hidden-import", "mutagen.flac",
    ]

    if not onedir and SPLASH_PATH.is_file():
        cmd.extend(["--splash", str(SPLASH_PATH)])

    for bin_file in ffmpeg_files:
        cmd.extend(["--add-binary", f"{bin_file}{sep}ffmpeg"])

    cmd.append(str(ROOT / "karaoke_downloader.py"))

    print("\nEjecutando PyInstaller...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    output = (
        ROOT / "dist" / "KaraokeDownloader" / "KaraokeDownloader.exe"
        if onedir
        else ROOT / "dist" / "KaraokeDownloader.exe"
    )
    if output.is_file():
        size_mb = output.stat().st_size / (1024 * 1024)
        print(f"\nCompilacion exitosa: {output} ({size_mb:.1f} MB)")
    else:
        raise RuntimeError(f"No se encontro el ejecutable esperado en {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compila KaraokeDownloader.exe")
    parser.add_argument(
        "--onedir",
        action="store_true",
        help="Compila en modo carpeta (arranque instantaneo) en lugar de un solo .exe",
    )
    args = parser.parse_args()
    build(onedir=args.onedir)
