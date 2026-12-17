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


def read_frame(path, *, formats=None):
    """Load only the declared JPEG for RAF. Never demosaic or export camera metadata."""
    raf = is_raf(path)
    try:
        with Image.open(_preview(path) if raf else path, formats=("JPEG",) if raf else formats) as source:
            if raf and (source.width*source.height > 26_000_000 or source.mode != "RGB"):
                raise ValueError("Unsupported X-H1 preview. Use a JPEG export instead.")
            image = ImageOps.exif_transpose(source)
    except Image.DecompressionBombError as error:
        raise ValueError("Image too large to review.") from error
    if raf:
        image.info.clear()
    return image
