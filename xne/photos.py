"""Read oriented burst frames, including the camera's JPEG preview in an X-H1 RAF."""
from io import BytesIO
from pathlib import Path
import struct

from PIL import Image, ImageOps


def is_raf(path):
    return Path(path).suffix.lower() == ".raf"


def check_sources(paths):
    """Keep camera previews separate from exports and RAW+JPEG pairs."""
    if len({is_raf(path) for path in paths}) > 1:
        raise ValueError("Select only X-H1 RAF files or only exported images for one comparison.")


def _preview(path):
    # X-H1 RAF header, big-endian JPEG offset/length at 0x54 and 0x58.
    # Bounds are local resource limits, not a claim about all RAF versions.
    with Path(path).open("rb") as file:
        header = file.read(108)
        if (len(header) != 108 or header[:16] != b"FUJIFILMCCD-RAW "
                or header[28:60].rstrip(b"\0 ") != b"X-H1"):
            raise ValueError("Expected an X-H1 RAF with a camera JPEG preview.")
        offset, length = struct.unpack_from(">II", header, 84)
        if (offset < len(header) or not 4 <= length <= 16*1024*1024
                or offset+length > file.seek(0, 2)):
            raise ValueError("Missing or invalid X-H1 preview range.")
        file.seek(offset)
        data = file.read(length)
    if len(data) != length or not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        raise ValueError("Incomplete X-H1 JPEG preview. Use a JPEG export instead.")
    return BytesIO(data)


def _focus_pixel(source):
    """Read the inline FUJIFILM FocusPixel pair in this JPEG's coordinates."""
    exif = source.getexif()
    if exif.get(272) != "X-H1":
        return None
    fields = exif.get_ifd(0x8769)
    w, h = source.size
    if (fields.get(0xa002), fields.get(0xa003)) != (w, h):
        return None
    note = fields.get(0x927c)
    if not isinstance(note, bytes) or len(note) < 14 or note[:12] != b"FUJIFILM\x0c\0\0\0":
        return None
    count, = struct.unpack_from("<H", note, 12)
    if 14+12*count > len(note):
        return None
    point = None
    for tag, kind, n, x, y in struct.iter_unpack("<HHIHH", note[14:14+12*count]):
        if tag != 0x1023:
            continue
        if (point is not None or (kind, n) != (3, 2)
                or (x, y) == (0, 0) or x >= w or y >= h):
            return None
        point = x, y
    orientation = exif.get(274, 1)
    if point is None or type(orientation) is not int or not 1 <= orientation <= 8:
        return None
    # Mirror/rotate the same pixel as ImageOps.exif_transpose.
    x, y = point
    if orientation in (2, 3, 7, 8):
        x = w-1-x
    if orientation in (3, 4, 6, 7):
        y = h-1-y
    return (y, x) if orientation >= 5 else (x, y)


def _read(path, formats, *, review):
    raf = is_raf(path)
    point = None
    try:
        with Image.open(_preview(path) if raf else path, formats=("JPEG",) if raf else formats) as source:
            if raf and (source.width*source.height > 26_000_000 or source.mode != "RGB"):
                raise ValueError("Unsupported X-H1 preview. Use a JPEG export instead.")
            if review and source.format == "JPEG":
                try:
                    point = _focus_pixel(source)
                except (OSError, ValueError, TypeError, IndexError, KeyError, struct.error):
                    # Optional metadata must never prevent manual selection.
                    point = None
            image = ImageOps.exif_transpose(source)
    except Image.DecompressionBombError as error:
        raise ValueError("Image too large to review.") from error
    if raf or review:
        image.info.clear()
        # Transposed images can retain Pillow's parsed EXIF after info.clear().
        if image.getexif():
            image = image.copy()
    return image, point


def read_frame(path, *, formats=None):
    """Load only the declared JPEG for RAF. Never demosaic or export camera metadata."""
    return _read(path, formats, review=False)[0]


def review_frame(path):
    """Return oriented RGB and an optional X-H1 JPEG or RAF preview point."""
    image, point = _read(path, ("JPEG", "PNG"), review=True)
    return (image if image.mode == "RGB" else image.convert("RGB")), point
