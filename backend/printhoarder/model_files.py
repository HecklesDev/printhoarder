"""Shared filename, decoder, and preview handling for supported model formats."""

from collections.abc import Iterator
from unicodedata import normalize

from .attribution import Attribution
from .obj import obj_triangles
from .stl import TRIANGLE, TRIANGLE_COUNT, Triangle, stl_triangles
from .three_mf import three_mf_triangles

SUPPORTED_FORMATS = {"stl", "3mf", "obj"}
RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"{prefix}{digit}" for prefix in ("com", "lpt") for digit in "0123456789¹²³"),
}


def filename_key(filename: str) -> str:
    return normalize("NFC", normalize("NFC", filename).casefold())


def validate_filename(filename: str, expected_format: str | None = None) -> str:
    stem, _, extension = filename.rpartition(".")
    model_format = extension.casefold()
    if expected_format is not None and (model_format != expected_format or not stem.strip()):
        raise ValueError(f"Enter a filename ending in .{expected_format}.")
    if model_format not in SUPPORTED_FORMATS or not stem.strip():
        raise ValueError("Choose a filename ending in .stl, .3mf, or .obj.")
    try:
        encoded = filename.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Enter a valid Unicode filename.") from None
    if (
        len(encoded) > 255
        or filename != filename.strip()
        or any(char in '<>:"/\\|?*' or ord(char) < 32 or ord(char) == 127 for char in filename)
        or filename.split(".", 1)[0].rstrip().casefold() in RESERVED_NAMES
    ):
        raise ValueError("Use a portable filename with no path, reserved characters, or device name.")
    return model_format


def model_triangles(data: bytes | bytearray, model_format: str, attribution: Attribution | None = None) -> Iterator[Triangle]:
    if model_format == "stl":
        if attribution is not None:
            binary = len(data) >= 84 and len(data) == 84 + TRIANGLE_COUNT.unpack_from(data, 80)[0] * TRIANGLE.size
            header = data[:80].rstrip(b"\0 ") if binary else data[:4096].split(b"\n", 1)[0].strip().removeprefix(b"solid ")
            attribution.labeled_text(bytes(header))
        return stl_triangles(data)
    if model_format == "3mf":
        return three_mf_triangles(data, attribution)
    if model_format == "obj":
        return obj_triangles(data, attribution)
    raise ValueError("Previews are available for STL, 3MF, and OBJ files.")


def preview_mesh(data: bytes, model_format: str) -> bytes:
    if model_format == "stl":
        return data

    # Use the existing STL viewer for derived geometry and keep the original in storage.
    mesh = bytearray(84)
    count = 0
    for a, b, c in model_triangles(data, model_format):
        mesh.extend(TRIANGLE.pack(0, 0, 0, *a, *b, *c, 0))
        count += 1
    TRIANGLE_COUNT.pack_into(mesh, 80, count)
    return bytes(mesh)
