"""Read A.S.S. package metadata and previews from mounted VPKs."""
import io
from pathlib import Path
import re
import struct
import zlib

from PIL import Image, ImageOps, ImageStat


REGISTRATION = re.compile(
    r'^\s*local\s+spray\s*=\s*\{\s*version\s*=\s*1\s*,\s*'
    r'id\s*=\s*"([a-z0-9_.-]{1,64})"\s*,\s*label\s*=\s*"([^"\r\n]+)"',
    re.M,
)
MATERIAL = re.compile(r'\bmaterial\s*=\s*"([a-z0-9_./-]+)\.vmt"', re.I)


class Package:
    def __init__(self, path):
        self.path = path
        self.entries = {}
        with path.open("rb") as stream:
            magic, version, length = struct.unpack("<III", stream.read(12))
            if magic != 0x55AA1234 or version not in (1, 2) or length > 32 * 1024**2:
                raise ValueError("Unsupported VPK header")
            if version == 2:
                stream.read(16)
            tree = io.BytesIO(stream.read(length))
            self.data_start = stream.tell()

        def token():
            value = bytearray()
            while byte := tree.read(1):
                if byte == bytes(1):
                    return value.decode("utf-8", errors="surrogateescape")
                value.extend(byte)
            raise ValueError("Unterminated VPK directory")

        while ext := token():
            while folder := token():
                while name := token():
                    crc, preload, archive, offset, size, end = struct.unpack("<IHHIIH", tree.read(18))
                    if end != 0xFFFF:
                        raise ValueError("Invalid VPK entry")
                    prefix = "" if folder == " " else folder + "/"
                    self.entries[(prefix + name + "." + ext).lower()] = (
                        crc, tree.read(preload), archive, offset, size
                    )

    def read(self, key, limit):
        crc, preload, archive, offset, size = self.entries[key.lower()]
        if size + len(preload) > limit:
            raise ValueError(f"Resource exceeds size limit: {key}")
        data = self._read_entry(preload, archive, offset, size)
        if len(data) != size + len(preload) or zlib.crc32(data) != crc:
            raise ValueError(f"Invalid VPK resource: {key}")
        return data

    def read_prefix(self, key, length):
        _, preload, archive, offset, size = self.entries[key.lower()]
        return self._read_entry(preload[:length], archive, offset, min(size, max(0, length - len(preload))))

    def _read_entry(self, preload, archive, offset, size):
        if not size:
            return preload
        if archive == 0x7FFF:
            path = self.path
            offset += self.data_start
        elif self.path.stem.endswith("_dir"):
            path = self.path.with_name(f"{self.path.stem[:-4]}_{archive:03}.vpk")
        else:
            raise ValueError("Expected a directory VPK for split archives")
        with path.open("rb") as stream:
            stream.seek(offset)
            return preload + stream.read(size)


def sprite_edge(package, registration):
    material = MATERIAL.search(registration)
    if material:
        key = "materials/" + material[1] + ".vtf"
        if key.lower() in package.entries:
            header = package.read_prefix(key, 20)
            if len(header) == 20:
                magic, major, _, offset, width, height = struct.unpack("<4sIIIHH", header)
                if magic == b"VTF\0" and major == 7 and offset >= 20 and width and height:
                    return max(width, height)
    return None


def preview(package, registration):
    cover = None
    if "addonimage.jpg" in package.entries:
        with Image.open(io.BytesIO(package.read("addonimage.jpg", 8 * 1024**2))) as source:
            cover = source.convert("RGBA")
        if re.search(r'\bcover_selected\s*=\s*true\b', registration) or ImageStat.Stat(cover.convert("L")).mean[0] >= 8:
            return cover
    material = MATERIAL.search(registration)
    if material:
        # Exported VTF 7.2 sprites have no mipmaps or low-res image.
        data = package.read("materials/" + material[1] + ".vtf", 128 * 1024**2)
        magic, major, minor, offset, w, h = struct.unpack_from("<4sIIIHH", data)
        fmt, mipmaps, _, low_w, low_h = struct.unpack_from("<IBIBB", data, 52)
        if (magic, major, minor, mipmaps, low_w, low_h) == (b"VTF\0", 7, 2, 1, 0, 0) and fmt in (0, 13, 15):
            frame_size = (w * h * 4 if fmt == 0 else
                          ((w + 3) // 4) * ((h + 3) // 4) * (8 if fmt == 13 else 16))
            def decode_frame(frame):
                start = offset + frame * frame_size
                pixels = data[start:start + frame_size]
                if fmt == 0:
                    return Image.frombytes("RGBA", (w, h), pixels)
                codec = (1, "DXT1") if fmt == 13 else (3, "DXT5")
                return Image.frombytes("RGBA", (w, h), pixels, "bcn", codec)

            first = decode_frame(0)
            frame_count = struct.unpack_from("<H", data, 24)[0]
            if frame_count == 0:
                return cover if cover is not None else first
            # Sample beyond the fade first. Crop any black letterbox from the
            # fallback frame before fitting it to the square preview.
            step = max(1, frame_count // 16)
            sample = min(frame_count - 1, frame_count // 2 + step)
            for frame in (sample, *range(0, frame_count, step)):
                candidate = decode_frame(frame)
                luminance = candidate.convert("L")
                if ImageStat.Stat(luminance).mean[0] >= 32:
                    content = luminance.point(lambda value: 255 if value > 16 else 0).getbbox()
                    return ImageOps.fit(candidate.crop(content), (max(w, h), max(w, h)),
                                        Image.Resampling.LANCZOS)
            return cover if cover is not None else first
    return cover


def installed_catalog(game, extra, *, include_unlisted=False):
    content = game / "left4dead2"
    root = (content / "addons").resolve()
    paths = []
    listed = set()
    addon_list = content / "addonlist.txt"
    if addon_list.is_file():
        for rel, enabled in re.findall(r'"([^"\r\n]+\.vpk)"\s*"([01])"',
                                       addon_list.read_text(encoding="utf-8-sig"), re.I):
            path = (root / rel.replace(chr(92), "/")).resolve()
            if path.is_relative_to(root):
                listed.add(path)
                if enabled == "1":
                    paths.append(path)
    if include_unlisted:
        # Steam writes addonlist.txt on launch. Include newly copied local
        # A.S.S. packages when converting several sprays before that launch.
        paths.extend(path for path in sorted(root.glob("astolfo_*.vpk"))
                     if path.resolve() not in listed)
    paths.extend(path.resolve() for path in extra)
    return read_catalog(paths)


def read_catalog(paths):
    catalog = {}
    for path in dict.fromkeys(paths):
        try:
            package = Package(path)
            for item in package.entries:
                if not item.startswith("scripts/vscripts/astolfo_package_") or not item.endswith(".nut"):
                    continue
                registration = package.read(item, 128 * 1024).decode("utf-8-sig")
                match = REGISTRATION.search(registration)
                if not match:
                    continue
                spray_id, label = match.groups()
                if spray_id in catalog:
                    print(f"Duplicate A.S.S. ID {spray_id} in {path.name}; using first package")
                    continue
                try:
                    thumbnail = preview(package, registration)
                except (KeyError, OSError, ValueError, struct.error) as error:
                    print(f"Preview unavailable for {spray_id}: {error}")
                    thumbnail = None
                try:
                    edge = sprite_edge(package, registration)
                except (OSError, ValueError):
                    edge = None
                catalog[spray_id] = (label, thumbnail, edge)
        except (OSError, ValueError, struct.error) as error:
            print(f"Skipped {path.name}: {error}")
    return sorted(catalog.items(), key=lambda item: (item[1][0].casefold(), item[0]))
