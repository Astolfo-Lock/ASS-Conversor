"""Bake an image or GIF and WAV for AstolfoSpraysSystem."""
import argparse
from ass_language import tr
from dataclasses import dataclass
import io
from itertools import islice
import math
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryFile
import wave

from PIL import Image, ImageDraw, ImageOps, ImageSequence


ROOT = Path(__file__).resolve().parent
TEXTURE_SIZES = (64, 128, 256, 512)
MAX_GAIN_DB = 24
WORLD_SPRAY_EDGE = 128
PLAYBACK_MODES = ("once", "keep", "loop")


@dataclass(frozen=True)
class ClipOptions:
    start: float = 0
    end: float | None = None
    cover: float | None = None
    silent: bool = False
    mode: str = "once"
    compress: bool = True

    def __post_init__(self):
        times = (value for value in (self.start, self.end, self.cover) if value is not None)
        if any(not math.isfinite(value) or value < 0 for value in times):
            raise ValueError(tr("Los tiempos deben ser positivos o cero.", "Times must be zero or positive."))
        if self.end is not None and self.end <= self.start:
            raise ValueError(tr("El fin debe quedar después del inicio.", "The end must be after the start."))
        if self.cover is not None and (self.cover < self.start or
                                       (self.end is not None and self.cover >= self.end)):
            raise ValueError(tr("La miniatura debe quedar dentro del tramo elegido.", "The thumbnail must be within the selected range."))
        if self.mode not in PLAYBACK_MODES:
            raise ValueError(tr("Modo de reproducción desconocido.", "Unknown playback mode."))


def segment_capacity(bytes_per_frame):
    return min(240, (64 * 1024**2) // bytes_per_frame - 2)


def compressed_sprite(size, fps, compress):
    return compress and fps > 0 and max(dimensions(size)) >= 256


def estimated_package_bytes(size, fps, seconds, silent, mode, *, compress=True):
    width, height = dimensions(size)
    frame_bytes = width * height * 4
    if compressed_sprite(size, fps, compress):
        frame_bytes = width * height // 2
    frame_count = max(1, math.ceil(seconds * fps))
    segments = math.ceil(frame_count / segment_capacity(frame_bytes))
    textures = (frame_count + 2 * segments + 1) * frame_bytes
    audio = 0 if silent else math.ceil(frame_count / fps * 44100) * 2
    return textures + audio + segments * 384 + 32 * 1024


@dataclass(frozen=True)
class SquareCrop:
    fraction: float = 1.0
    x: float = 0.5
    y: float = 0.5

    def __post_init__(self):
        if not (0 < self.fraction <= 1 and 0 <= self.x <= 1 and 0 <= self.y <= 1):
            raise ValueError(tr("El recorte debe estar dentro del video.", "The crop must be within the video."))

    def bounds(self, width, height):
        edge = min(width, height) * self.fraction
        return (width - edge) * self.x, (height - edge) * self.y, edge, edge

    def video_filter(self, edge):
        # Work in source pixels. SAR translates the displayed square to its coded rectangle.
        sar = "if(gt(sar,0),sar,1)"
        width = f"max(1,round(min(iw,ih/({sar}))*{self.fraction:.9f}))"
        height = f"max(1,round(min(ih,iw*({sar}))*{self.fraction:.9f}))"
        return (f"format=rgba,crop=w='{width}':h='{height}':"
                f"x='round((iw-ow)*{self.x:.9f})':y='round((ih-oh)*{self.y:.9f})':exact=1,"
                f"scale={edge}:{edge},setsar=1")


def dimensions(size):
    return (size, size) if isinstance(size, int) else size


def source_aspect(log):
    # showinfo runs after FFmpeg applies the video's rotation metadata.
    match = re.search(rb"\bsar:(\d+)/(\d+)\s+s:(\d+)x(\d+)\b", log)
    if match:
        numerator, denominator, width, height = map(int, match.groups())
        return width / height * (numerator / denominator if numerator and denominator else 1)
    return None


def probe_aspect(path, ffmpeg):
    probe = subprocess.run(
        [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "info", "-i", str(path),
         "-map", "0:v:0", "-an", "-vf", "showinfo", "-frames:v", "1", "-f", "null", "-"],
        check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    aspect = source_aspect(probe.stderr)
    if aspect is None:
        raise ValueError(tr("No se pudo determinar la proporción del video.", "Could not determine the video aspect ratio."))
    return aspect


def automatic_dimensions(long_edge, aspect):
    target = max(aspect, 1 / aspect)
    short_edge = min((edge for edge in TEXTURE_SIZES if edge <= long_edge),
                     key=lambda edge: abs(math.log(long_edge / edge / target)))
    return (long_edge, short_edge) if aspect >= 1 else (short_edge, long_edge)


def scale_filter(width, height, *, fill=False, multiple=1):
    # dar includes sample aspect ratio, so the resulting pixels can be made square.
    comparison = "lte" if fill else "gte"
    w = f"max({multiple},round({height}*dar/{multiple})*{multiple})"
    h = f"max({multiple},round({width}/dar/{multiple})*{multiple})"
    return (f"scale=w='if({comparison}(dar,{width}/{height}),{width},{w})':"
            f"h='if({comparison}(dar,{width}/{height}),{h},{height})',setsar=1")


def volume_filter(gain_db):
    if not 0 <= gain_db <= MAX_GAIN_DB:
        raise ValueError(tr(f"El aumento de volumen debe estar entre 0 y {MAX_GAIN_DB} dB.", f"The volume boost must be between 0 and {MAX_GAIN_DB} dB."))
    filters = f"aformat=sample_rates=44100:channel_layouts=mono,volume={gain_db - 3}dB"
    if gain_db > 3:
        filters += ",alimiter=limit=0.891251:level=0:latency=1"
    return filters


def demo(frames, size):
    for index in range(frames):
        image = Image.new("RGBA", (size, size), "#171226")
        draw = ImageDraw.Draw(image)
        center = size / 2
        angle = 2 * math.pi * index / frames
        draw.rounded_rectangle((5, 5, size - 6, size - 6), radius=12,
                               outline="#e783df", width=2)
        draw.ellipse((center - 22, center - 26, center + 22, center + 18),
                     outline="#635b89", width=2)
        x, y = center + 22 * math.cos(angle), center - 4 + 22 * math.sin(angle)
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill="#f99eea")
        draw.text((center, size * 0.82), f"{index + 1:03d} / {frames}",
                  fill="white", anchor="mm")
        yield image.tobytes()


def demo_sound(seconds):
    rate = 44100
    data = bytearray()
    for index in range(round(seconds * rate)):
        t = index / rate
        beat = t * 4
        frequency = (440, 554, 659, 880)[int(beat) % 4]
        envelope = min(1, (beat % 1) * 40) * (1 - beat % 1) ** 3
        data.extend(struct.pack("<h", round(6300 * envelope * math.sin(math.tau * frequency * t))))
    result = io.BytesIO()
    with wave.open(result, "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(data)
    return result.getvalue()


def gif_frames(path, fps, size):
    frames = []
    elapsed = 0.0
    with Image.open(path) as image:
        for frame in ImageSequence.Iterator(image):
            elapsed += max(frame.info.get("duration", 100), 1) / 1000
            count = round(elapsed * fps) - len(frames)
            if count <= 0:
                continue
            resized = frame.convert("RGBA")
            resized.thumbnail((size, size), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (size, size), "#171226")
            canvas.paste(resized, ((size - resized.width) // 2, (size - resized.height) // 2), resized)
            frames.extend([canvas.tobytes()] * count)
    return frames


def write_vtf(path, frames, size, *, alpha=False, compression=None):
    # VTF 7.2, clamp S/T, no mipmaps or lower-resolution thumbnail.
    width, height = dimensions(size)
    image_format = {None: 0, "DXT1": 13, "DXT5": 15}[compression]
    flags = 0x30C | (0x2000 if alpha or compression == "DXT5" else 0)
    header = struct.pack("<4sIIIHHIHH4x3f4xfIBIBBH",
                         b"VTF\0", 7, 2, 80, width, height, flags, len(frames), 0,
                         0.5, 0.5, 0.5, 1.0, image_format, 1, 0xFFFFFFFF, 0, 0, 1)
    with path.open("wb") as output:
        output.write(header.ljust(80, b"\0"))
        if compression is None:
            output.writelines(frames)
            return
        bytes_per_frame = width * height // (2 if compression == "DXT1" else 1)
        for frame in frames:
            dds = io.BytesIO()
            Image.frombytes("RGBA", (width, height), frame).save(dds, "DDS", pixel_format=compression)
            data = dds.getbuffer()
            if data[84:88] != compression.encode("ascii") or len(data) != 128 + bytes_per_frame:
                raise ValueError(tr("Pillow 11.2.1 o posterior es necesario para comprimir las texturas.", "Pillow 11.2.1 or later is required for texture compression."))
            # A legacy DDS header is 128 bytes. The remaining bytes are the BC blocks.
            output.write(data[128:])


def pcm_wav(samples):
    result = io.BytesIO()
    with wave.open(result, "wb") as output:
        output.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        output.writeframes(samples)
    return result.getvalue()


def write_sound_cache(path, sound, audio):
    # Single-entry L4D2 cache using the PCM record layout from the original VPK.
    with wave.open(io.BytesIO(audio), "rb") as wav:
        samples = wav.getnframes()
    name = ("sound/" + sound).replace("/", chr(92)).encode("ascii") + bytes(1)
    data_size = samples * 2
    record = name + struct.pack("<II B IIII", len(audio), 0x2B1114C1,
                                0, len(audio) - data_size, data_size, 0xFFFFFFFF, samples)
    path.write_bytes(struct.pack("<IIIII", 2, 3, 0, 1, len(record)) + record)


def write_sprite(textures, asset, name, frames, size, compress):
    compression = None
    if compress:
        compression = "DXT5" if any(frame[3::4].count(255) != len(frame) // 4
                                    for frame in frames) else "DXT1"
    write_vtf(textures / f"{name}.vtf", frames, size, compression=compression)
    material = f"sprites/{asset}/{name}"
    (textures / f"{name}.vmt").write_text(
        f'"Sprite"\n{{\n    "$basetexture" "{material}"\n'
        '    "$spriteorientation" "oriented"\n    "$spriteorigin" "[0.5 0.5]"\n'
        '    "$spriteRenderMode" "0"\n}\n', encoding="ascii")
    return material + ".vmt"


def write_package(key, label, frames, size, fps, duration, audio, output_root=ROOT, *,
                  mode="once", cover_frame=None, compress=True):
    width, height = dimensions(size)
    scale = WORLD_SPRAY_EDGE / max(width, height)
    package = output_root / f"astolfo_{key}"
    asset = f"astolfo/{key}"
    textures = package / f"materials/sprites/{asset}"
    sounds = package / "sound/astolfo"
    scripts = package / "scripts/vscripts"
    for directory in (textures, scripts):
        directory.mkdir(parents=True, exist_ok=True)

    segments = []
    thumbnail = None
    last_frame = None
    frame_count = 0
    frames = iter(frames)
    compress = compressed_sprite(size, fps, compress)
    # Budget for DXT5 if a segment has alpha. At supported sizes both DXT formats
    # fit 240 animation frames plus two hold frames below 64 MiB.
    segment_size = segment_capacity(width * height * (1 if compress else 4))
    while batch := list(islice(frames, segment_size)):
        index = len(segments)
        name = f"segment_{index:03}"
        if thumbnail is None:
            thumbnail = batch[0]
        if cover_frame is not None and frame_count <= cover_frame < frame_count + len(batch):
            thumbnail = batch[cover_frame - frame_count]
        frame_count += len(batch)
        last_frame = batch[-1]
        # The sprite can wrap before a delayed Kill input runs. Hold the last image.
        padding = [batch[-1]] * 2 if fps else []
        material = write_sprite(textures, asset, name, batch + padding, size, compress)
        segments.append(f'        {{ material = "{material}", frames = {len(batch)} }}')
    if last_frame is None:
        raise ValueError("The spray has no frames")
    for old in textures.glob("segment_*.*"):
        if int(old.stem.split("_")[-1]) >= len(segments):
            old.unlink()

    final_material = write_sprite(textures, asset, "last", [last_frame], size, compress)
    sound = ""
    if audio is not None:
        sounds.mkdir(parents=True, exist_ok=True)
        sound = f"{asset}.wav"
        (package / "sound" / sound).write_bytes(audio)
        write_sound_cache(package / "sound/sound.cache", sound, audio)
    else:
        (sounds / f"{key}.wav").unlink(missing_ok=True)
        (package / "sound/sound.cache").unlink(missing_ok=True)
    cover = Image.frombytes("RGBA", (width, height), thumbnail).convert("RGB")
    edge = max(width, height)
    cover = ImageOps.pad(cover, (edge, edge))
    cover.save(package / "addonimage.jpg", quality=92)
    spray_id = f"astolfo.{key.replace('_', '-')}"
    preview_name = key.replace("_", "-")
    preview_dir = package / "materials/vgui/astolfo_previews"
    preview_dir.mkdir(parents=True, exist_ok=True)
    preview_image = cover.resize((128, 128), Image.Resampling.LANCZOS).convert("RGBA")
    write_vtf(preview_dir / f"{preview_name}.vtf", [preview_image.tobytes()], 128)
    (preview_dir / f"{preview_name}.vmt").write_text(
        f'"UnlitGeneric"\n{{\n    "$basetexture" "vgui/astolfo_previews/{preview_name}"\n'
        '    "$ignorez" "1"\n    "$vertexcolor" "1"\n    "$vertexalpha" "1"\n}\n',
        encoding="ascii",
    )
    (package / "addoninfo.txt").write_text(
        tr(f'"AddonInfo"\n{{\n    "addonSteamAppID" "550"\n'
        f'    "addontitle" "A.S.S. - {label}"\n    "addonversion" "1"\n'
        '    "addonDescription" "Paquete de spray. Requiere el sistema base A.S.S."\n}\n', f'"AddonInfo"\n{{\n    "addonSteamAppID" "550"\n'
        f'    "addontitle" "A.S.S. - {label}"\n    "addonversion" "1"\n'
        '    "addonDescription" "Spray package. Requires the A.S.S. base mod."\n}\n'),
        encoding="utf-8")

    script_name = f"astolfo_package_{key}"
    (scripts / "mapspawn_addon.nut").unlink(missing_ok=True)
    (scripts / "director_base_addon.nut").write_text(
        f'IncludeScript("{script_name}", {{}})\n', encoding="ascii")
    (scripts / f"{script_name}.nut").write_text(
        f'local spray = {{\n    version = 1, id = "{spray_id}",\n'
        f'    label = "{label}", sound = "{sound}", fps = {float(fps)},\n'
        f'    duration = {duration:.6f}, scale = {scale},\n'
        f'    mode = "{mode}", final_material = "{final_material}",\n'
        f'    cover_selected = {str(cover_frame is not None).lower()}, preview = true,\n'
        '    segments = [\n' + ',\n'.join(segments) + '\n    ]\n}\n\n'
        'if (!("AstolfoSprayPackages" in getroottable())) ::AstolfoSprayPackages <- {}\n'
        'if (spray.id in ::AstolfoSprayPackages) {\n'
        '    printl("[AstolfoSprays] Duplicate package: " + spray.id)\n'
        '} else {\n'
        '    foreach (segment in spray.segments) {\n'
        '        PrecacheEntityFromTable({ classname = "env_sprite_oriented", model = segment.material })\n'
        '    }\n'
        '    if (spray.final_material != "")\n'
        '        PrecacheEntityFromTable({ classname = "env_sprite_oriented", model = spray.final_material })\n'
        '    if (spray.sound != "")\n'
        '        PrecacheEntityFromTable({ classname = "ambient_generic", message = spray.sound, spawnflags = 48 })\n'
        '    ::AstolfoSprayPackages[spray.id] <- spray\n'
        '}\n', encoding="utf-8")
    print(f"{package.name}: {frame_count} frames, {fps} FPS, {duration:.3f} s")
    return package


def build_video(path, ffmpeg, fps, size, *, key="ola_ola", label="Ola ola pasa pasa funk",
                audio_path=None, output_root=ROOT, crop=False, square_crop=None, gain_db=0,
                clip=ClipOptions()):
    width, height = dimensions(size)
    if square_crop is not None:
        if width != height:
            raise ValueError(tr("El recorte cuadrado necesita una resolución cuadrada.", "Square cropping requires a square resolution."))
        filters = f"fps={fps},{square_crop.video_filter(width)}"
    else:
        if crop:
            framing = f"crop={width}:{height}:(iw-ow)/2:(ih-oh)/2"
        else:
            framing = f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        filters = f"fps={fps},{scale_filter(width, height, fill=crop)},format=rgba,{framing}"
    base = [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error"]
    seek = ["-ss", str(clip.start)] if clip.start else []
    limit = ["-t", str(clip.end - clip.start)] if clip.end is not None else []
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with TemporaryFile(dir=output_root) as video:
        subprocess.run(
            base + seek + ["-i", str(path), *limit, "-map", "0:v:0", "-an", "-vf", filters,
                    "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"],
            check=True, stdout=video, stderr=subprocess.PIPE, creationflags=flags,
        )
        stride = width * height * 4
        count, remainder = divmod(video.seek(0, 2), stride)
        if not count or remainder:
            raise ValueError(tr("El tramo no contiene un fotograma completo.", "The selected range contains no complete frame."))
        audio = None
        duration = count / fps
        if not clip.silent:
            result = subprocess.run(
                base + seek + ["-i", str(audio_path or path), "-t", str(duration), "-map", "0:a:0",
                               "-vn", "-af", volume_filter(gain_db), "-f", "s16le", "pipe:1"],
                check=True, capture_output=True, creationflags=flags,
            )
            audio_bytes = round(duration * 44100) * 2
            audio = pcm_wav(result.stdout[:audio_bytes].ljust(audio_bytes, b"\0"))
        video.seek(0)
        frames = iter(lambda: video.read(stride), b"")
        cover = min(count - 1, round((clip.cover - clip.start) * fps)) if clip.cover is not None else None
        return write_package(key, label, frames, size, fps, duration, audio, output_root,
                             mode=clip.mode, cover_frame=cover, compress=clip.compress)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    visual = parser.add_mutually_exclusive_group()
    visual.add_argument("--gif", type=Path)
    visual.add_argument("--image", type=Path)
    visual.add_argument("--video", type=Path, help="build a spray from the full MP4")
    parser.add_argument("--ffmpeg", type=Path, default=Path("ffmpeg"))
    parser.add_argument("--wav", type=Path)
    parser.add_argument("--normalize", action="store_true", help="set the WAV peak to -3 dBFS")
    parser.add_argument("--fps", type=int, choices=range(1, 61), metavar="1..60")
    parser.add_argument("--size", type=int, choices=TEXTURE_SIZES, default=128)
    parser.add_argument("--rgba", action="store_true", help="keep uncompressed RGBA8888 textures")
    args = parser.parse_args()
    if args.video:
        if args.wav:
            parser.error("the video spray uses the MP4 audio track")
        build_video(args.video, args.ffmpeg, args.fps or 30, args.size,
                    clip=ClipOptions(compress=not args.rgba))
        return
    args.fps = args.fps or 24
    if bool(args.gif or args.image) != bool(args.wav):
        parser.error("--gif or --image must be supplied with --wav")

    if args.wav:
        audio = args.wav.read_bytes()
        with wave.open(io.BytesIO(audio), "rb") as clip:
            channels = clip.getnchannels()
            if channels not in (1, 2) or (clip.getsampwidth(), clip.getframerate()) != (2, 44100):
                parser.error("WAV must be mono or stereo PCM 16-bit at 44100 Hz")
            audio_duration = clip.getnframes() / clip.getframerate()
            samples = clip.readframes(clip.getnframes())
        if channels == 2 or args.normalize:
            if channels == 2:
                mono_samples = [(left + right) // 2 for left, right in struct.iter_unpack("<hh", samples)]
            else:
                mono_samples = [sample for (sample,) in struct.iter_unpack("<h", samples)]
            if args.normalize:
                peak = max((abs(sample) for sample in mono_samples), default=0)
                if peak:
                    gain = (32767 * 10 ** (-3 / 20)) / peak
                    mono_samples = [round(sample * gain) for sample in mono_samples]
            mono = io.BytesIO()
            with wave.open(mono, "wb") as output:
                output.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
                output.writeframes(b"".join(struct.pack("<h", sample) for sample in mono_samples))
            audio = mono.getvalue()
        else:
            audio = pcm_wav(samples)
        if args.image:
            with Image.open(args.image) as image:
                image = image.convert("RGBA")
                image.thumbnail((args.size, args.size), Image.Resampling.LANCZOS)
                canvas = Image.new("RGBA", (args.size, args.size), "#171226")
                canvas.paste(image, ((args.size - image.width) // 2,
                                     (args.size - image.height) // 2), image)
                frames = [canvas.tobytes()]
        else:
            frames = gif_frames(args.gif, args.fps, args.size)
    else:
        frames = list(demo(args.fps * 3, args.size))
        audio = demo_sound(3)
        audio_duration = 3

    duration = audio_duration if args.image else len(frames) / args.fps
    minimum_frames = 1 if args.image else 2
    if not minimum_frames <= len(frames) <= 65535 or not 0 < duration <= 30:
        parser.error("the clip has an invalid frame count or duration")
    if abs(audio_duration - duration) > 1 / args.fps:
        parser.error("WAV duration must match the animation within one frame")

    key, label = ("imagen_fija", "Imagen fija") if args.image else ("animacion", "Animacion")
    write_package(key, label, frames, args.size, 0 if args.image else args.fps, duration, audio,
                  compress=not args.rgba)


if __name__ == "__main__":
    main()
