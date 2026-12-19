"""Desktop video converter for the A.S.S. spray library."""
import os
from ass_language import tr
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unicodedata
import winreg

from build_clip import ClipOptions, TEXTURE_SIZES, automatic_dimensions, build_video, dimensions, probe_aspect
from spray_catalog import Package


ROOT = Path(__file__).resolve().parent
FROZEN = getattr(sys, "frozen", False)
PORTABLE_DIR = Path(sys.executable).resolve().parent if FROZEN else ROOT
EXPORTS = PORTABLE_DIR / "Sprays exportados"
TOOLS = PORTABLE_DIR / ".ass-tools"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_game():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except OSError:
        steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    libraries = [steam]
    folders = steam / "steamapps/libraryfolders.vdf"
    try:
        config = folders.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        config = ""
    paths = re.findall(r'"path"\s*"([^"]+)"', config)
    libraries.extend(Path(path.replace("\\\\", "\\")) for path in paths)
    for library in libraries:
        game = library / "steamapps/common/Left 4 Dead 2"
        if (game / "left4dead2/gameinfo.txt").is_file():
            return game
    return None


def find_ffmpeg():
    bundled = ROOT / "tools/ffmpeg.exe"
    if FROZEN and bundled.is_file():
        return bundled
    system = shutil.which("ffmpeg")
    if system:
        return Path(system)
    for folder in (TOOLS, ROOT.parent / ".ass-tools"):
        paths = sorted((folder / "imageio_ffmpeg/binaries").glob("ffmpeg*.exe"))
        if paths:
            return paths[0]
    return None


def download_ffmpeg():
    if FROZEN:
        raise ValueError(tr("Extrae la carpeta completa del conversor o selecciona FFmpeg en Rutas.", "Extract the complete converter folder or select FFmpeg in Paths."))
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    subprocess.run(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
         "--only-binary=:all:", "--no-deps", "--index-url", "https://pypi.org/simple",
         "--target", str(TOOLS), "imageio-ffmpeg==0.6.0"],
        check=True, capture_output=True, creationflags=HIDDEN,
    )
    path = find_ffmpeg()
    if path is None:
        raise ValueError(tr("La descarga no dejó un ejecutable de FFmpeg para este equipo.", "The download did not provide an FFmpeg executable for this computer."))
    return path


def package_key(label, addons, exports):
    ascii_label = unicodedata.normalize("NFKD", label).encode("ascii", errors="ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_label.lower()).strip("_")[:38].rstrip("_") or "spray"
    key = slug
    suffix = 2
    while any((folder / f"astolfo_{key}.vpk").exists() for folder in (addons, exports)):
        key = f"{slug}_{suffix}"
        suffix += 1
    return key


def pack(vpk_tool, source):
    subprocess.run([str(vpk_tool), source.name], cwd=source.parent, check=True,
                   capture_output=True, creationflags=HIDDEN)
    archive = source.with_suffix(".vpk")
    try:
        Package(archive)
    except (ValueError, struct.error) as error:
        raise ValueError(tr(f"El VPK generado no se pudo verificar: {archive.name}", f"The generated VPK could not be verified: {archive.name}")) from error
    return archive


def check_game_closed():
    running = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "if (Get-Process -Name left4dead2 -ErrorAction SilentlyContinue) { 'running' }"],
        check=True, capture_output=True, creationflags=HIDDEN,
    ).stdout
    if running.strip() == b"running":
        raise ValueError(tr("Cierra Left 4 Dead 2 antes de elegir Crear e instalar.", "Close Left 4 Dead 2 before choosing Create and install."))


def install_spray(package, addons):
    target = addons / package.name
    with NamedTemporaryFile(dir=addons, prefix=".ass-spray-", delete=False) as stream:
        staged = Path(stream.name)
    try:
        shutil.copyfile(package, staged)
        check_game_closed()
        # Windows rename fails if a spray with this name is already installed.
        staged.rename(target)
    except FileExistsError as error:
        raise FileExistsError(tr("Ese nombre ya está instalado. Elige otro nombre para crear un spray nuevo.", "That name is already installed. Choose another name to create a new spray.")) from error
    finally:
        staged.unlink(missing_ok=True)


def create_spray(video, audio, label, size, fps, game, ffmpeg, install, progress, *,
                 automatic=False, crop=False, square_crop=None, gain_db=0, clip=ClipOptions(),
                 exports=EXPORTS):
    vpk = game / "bin/vpk.exe"
    addons = game / "left4dead2/addons"
    if not video.is_file() or (audio and not clip.silent and not audio.is_file()):
        raise ValueError(tr("Selecciona un video y, si lo usas, un archivo de audio existente.", "Select a video and an existing audio file if you use one."))
    if not vpk.is_file():
        raise ValueError(tr("Selecciona la carpeta de instalación de Left 4 Dead 2 que contiene bin/vpk.exe.", "Select the Left 4 Dead 2 installation folder containing bin/vpk.exe."))
    if not ffmpeg.is_file():
        raise ValueError(tr("Selecciona la ruta al ejecutable de FFmpeg.", "Select the FFmpeg executable."))
    if any(edge not in TEXTURE_SIZES for edge in dimensions(size)):
        raise ValueError(tr("El ancho y el alto deben ser 64, 128, 256 o 512 píxeles.", "Width and height must be 64, 128, 256 or 512 pixels."))
    if install:
        check_game_closed()
    label = " ".join(label.replace('"', "'").replace("\\", "/").split()).strip()[:70]
    if not label:
        raise ValueError(tr("Escribe un nombre para el spray.", "Enter a spray name."))
    exports.mkdir(parents=True, exist_ok=True)
    key = package_key(label, addons, exports)
    with TemporaryDirectory(prefix=".ass-build-", dir=exports) as temp:
        workspace = Path(temp)
        try:
            width, height = (automatic_dimensions(size, probe_aspect(video, ffmpeg))
                             if automatic and square_crop is None else dimensions(size))
            progress(tr(f"Convirtiendo video y audio a {width} × {height} y {fps} FPS…", f"Converting video and audio to {width} × {height} and {fps} FPS…"))
            source = build_video(video, ffmpeg, fps, (width, height), key=key, label=label,
                                 audio_path=audio, output_root=workspace, crop=crop,
                                 square_crop=square_crop, gain_db=gain_db, clip=clip)
        except subprocess.CalledProcessError as error:
            details = error.stderr.decode("utf-8", errors="replace").strip()
            if "0:a:0" in details and "matches no streams" in details:
                raise ValueError(tr("El video no tiene audio. Selecciona un archivo en Audio externo.", "The video has no audio. Select a file under External audio.")) from error
            raise ValueError(tr(f"FFmpeg no pudo convertir el archivo.\n{details}", f"FFmpeg could not convert the file.\n{details}")) from error
        progress(tr("Empaquetando el spray…", "Packing the spray…"))
        staged = pack(vpk, source)
        package = exports / staged.name
        staged.rename(package)
        if install:
            try:
                progress(tr("Instalando el spray…", "Installing the spray…"))
                install_spray(package, addons)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                raise ValueError(tr(f"El spray quedó exportado en {package}.\n"
                                 f"La instalación no se completó.\n{error}", f"The spray was exported to {package}.\n"
                                 f"Installation could not be completed.\n{error}")) from error
        return package


if __name__ == "__main__":
    from spray_converter_ui import main

    sys.exit(main())
