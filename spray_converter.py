"""Desktop video converter for the A.S.S. spray library."""
from codecs import BOM_UTF16_BE, BOM_UTF16_LE
from contextlib import ExitStack, contextmanager
import msvcrt
import os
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
from build_library import build_library
from spray_catalog import Package


ROOT = Path(__file__).resolve().parent
FROZEN = getattr(sys, "frozen", False)
PORTABLE_DIR = Path(sys.executable).resolve().parent if FROZEN else ROOT
EXPORTS = PORTABLE_DIR / "Sprays exportados"
TOOLS = PORTABLE_DIR / ".ass-tools"
BASE_VPK = "astolfosprayssystem.vpk"
INIT_CFG = "astolfo_preview_init.cfg"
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
        raise ValueError("Extrae la carpeta completa del conversor o selecciona FFmpeg en Rutas.")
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
        raise ValueError("La descarga no dejó un ejecutable de FFmpeg para este equipo.")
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
        raise ValueError(f"El VPK generado no se pudo verificar: {archive.name}") from error
    return archive


def check_game_closed():
    running = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "if (Get-Process -Name left4dead2 -ErrorAction SilentlyContinue) { 'running' }"],
        check=True, capture_output=True, creationflags=HIDDEN,
    ).stdout
    if running.strip() == b"running":
        raise ValueError("Cierra Left 4 Dead 2 antes de elegir Crear e instalar.")


def add_startup_command(data):
    encoding = "utf-8"
    if data.startswith(BOM_UTF16_LE):
        encoding = "utf-16-le"
    elif data.startswith(BOM_UTF16_BE):
        encoding = "utf-16-be"
    contents = data.decode(encoding, errors="replace").lstrip("\ufeff")
    if re.search(r'^\s*exec\s+"?astolfo_preview_init(?:\.cfg)?"?\s*(?://[^\r\n]*)?$',
                 contents, re.M | re.I):
        return data
    separator = "\r\n" if contents and not contents.endswith(("\r", "\n")) else ""
    return data + f"{separator}exec {INIT_CFG}\r\n".encode(encoding)


@contextmanager
def catalog_install_lock():
    TOOLS.mkdir(parents=True, exist_ok=True)
    with (TOOLS / "catalog.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        except OSError as error:
            raise OSError("Otro conversor está actualizando la Biblioteca. Vuelve a intentarlo al terminar.") from error
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def install_build(game, workspace, package, base):
    check_game_closed()
    addons = game / "left4dead2/addons"
    cfg = game / "left4dead2/cfg"
    autoexec = cfg / "autoexec.cfg"
    package_target = addons / package.name if package else None
    if package_target and package_target.exists():
        raise FileExistsError("Ese nombre ya está instalado. Elige otro nombre para crear un spray nuevo.")
    current = autoexec.read_bytes() if autoexec.exists() else b""
    updated = add_startup_command(current)
    copies = [(base, addons / BASE_VPK), (workspace / INIT_CFG, cfg / INIT_CFG)]
    if package_target:
        copies.insert(0, (package, package_target))
    if updated != current:
        startup = workspace / "autoexec.cfg"
        startup.write_bytes(updated)
        copies.append((startup, autoexec))

    # Prepare all replacements on the destination volume. Restore originals
    # if a later replacement fails, so the VPK and its CFG stay in sync.
    staged = []
    applied = []
    preserved = set()

    def discard_backup(path):
        if path not in preserved:
            path.unlink(missing_ok=True)

    with ExitStack() as cleanup:
        try:
            for source, target in copies:
                with NamedTemporaryFile(dir=target.parent, prefix=".ass-", delete=False) as stream:
                    pending = Path(stream.name)
                    cleanup.callback(pending.unlink, missing_ok=True)
                    with source.open("rb") as incoming:
                        shutil.copyfileobj(incoming, stream)
                original = None
                if target.exists():
                    with NamedTemporaryFile(dir=target.parent, prefix=".ass-backup-", delete=False) as stream:
                        original = Path(stream.name)
                        cleanup.callback(discard_backup, original)
                        with target.open("rb") as existing:
                            shutil.copyfileobj(existing, stream)
                staged.append((pending, target, original))

            check_game_closed()
            for pending, target, original in staged:
                if target == package_target:
                    # On Windows, rename refuses to replace a concurrent package.
                    pending.rename(target)
                else:
                    pending.replace(target)
                applied.append((target, original))
        except OSError as error:
            recovery = []
            for target, original in reversed(applied):
                try:
                    if original is None:
                        target.unlink(missing_ok=True)
                    else:
                        original.replace(target)
                except OSError:
                    if original:
                        preserved.add(original)
                        recovery.append(f"{target.name}: {original}")
                    else:
                        recovery.append(str(target))
            if recovery:
                details = "\n".join(recovery)
                raise OSError(f"{error}\nLa restauración incompleta dejó estos archivos:\n{details}") from error
            raise


def refresh_library(game, package=None):
    vpk = game / "bin/vpk.exe"
    if not vpk.is_file() or not (game / "left4dead2/gameinfo.txt").is_file():
        raise ValueError("Selecciona la carpeta de instalación de Left 4 Dead 2 que contiene bin/vpk.exe.")
    check_game_closed()
    with catalog_install_lock(), TemporaryDirectory(prefix=".ass-catalog-", dir=TOOLS) as temp:
        workspace = Path(temp)
        shutil.copytree(ROOT / "AstolfoSpraysSystem", workspace / "AstolfoSpraysSystem")
        build_library(game, (package,) if package else (), root=workspace, include_unlisted=True)
        base = pack(vpk, workspace / "AstolfoSpraysSystem")
        install_build(game, workspace, package, base)


def create_spray(video, audio, label, size, fps, game, ffmpeg, install, progress, *,
                 automatic=False, crop=False, square_crop=None, gain_db=0, clip=ClipOptions(),
                 exports=EXPORTS):
    vpk = game / "bin/vpk.exe"
    addons = game / "left4dead2/addons"
    if not video.is_file() or (audio and not clip.silent and not audio.is_file()):
        raise ValueError("Selecciona un video y, si lo usas, un archivo de audio existente.")
    if not vpk.is_file():
        raise ValueError("Selecciona la carpeta de instalación de Left 4 Dead 2 que contiene bin/vpk.exe.")
    if not ffmpeg.is_file():
        raise ValueError("Selecciona la ruta al ejecutable de FFmpeg.")
    if any(edge not in TEXTURE_SIZES for edge in dimensions(size)):
        raise ValueError("El ancho y el alto deben ser 64, 128, 256 o 512 píxeles.")
    if install:
        check_game_closed()
    label = " ".join(label.replace('"', "'").replace("\\", "/").split()).strip()[:70]
    if not label:
        raise ValueError("Escribe un nombre para el spray.")
    exports.mkdir(parents=True, exist_ok=True)
    key = package_key(label, addons, exports)
    with TemporaryDirectory(prefix=".ass-build-", dir=exports) as temp:
        workspace = Path(temp)
        try:
            width, height = (automatic_dimensions(size, probe_aspect(video, ffmpeg))
                             if automatic and square_crop is None else dimensions(size))
            progress(f"Convirtiendo video y audio a {width} × {height} y {fps} FPS…")
            source = build_video(video, ffmpeg, fps, (width, height), key=key, label=label,
                                 audio_path=audio, output_root=workspace, crop=crop,
                                 square_crop=square_crop, gain_db=gain_db, clip=clip)
        except subprocess.CalledProcessError as error:
            details = error.stderr.decode("utf-8", errors="replace").strip()
            if "0:a:0" in details and "matches no streams" in details:
                raise ValueError("El video no tiene audio. Selecciona un archivo en Audio externo.") from error
            raise ValueError(f"FFmpeg no pudo convertir el archivo.\n{details}") from error
        progress("Empaquetando el spray…")
        staged = pack(vpk, source)
        package = exports / staged.name
        staged.rename(package)
        if install:
            try:
                progress("Actualizando Biblioteca A.S.S.…")
                refresh_library(game, package)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                raise ValueError(f"El spray quedó exportado en {package}.\n"
                                 f"La instalación no se completó.\n{error}") from error
        return package


if __name__ == "__main__":
    from spray_converter_ui import main

    sys.exit(main())
