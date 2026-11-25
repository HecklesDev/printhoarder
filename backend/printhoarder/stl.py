"""Filename and structural validation for the single-file STL import."""

from io import BytesIO
from math import isfinite
import re
from struct import Struct
from unicodedata import normalize

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
TRIANGLE_COUNT = Struct("<I")
TRIANGLE = Struct("<12fH")
DECIMAL = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"{prefix}{digit}" for prefix in ("com", "lpt") for digit in "0123456789¹²³"),
}


def filename_key(filename: str) -> str:
    return normalize("NFC", normalize("NFC", filename).casefold())


def validate_filename(filename: str) -> None:
    if not filename.casefold().endswith(".stl") or not filename[:-4].strip():
        raise ValueError("Enter a filename ending in .stl.")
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


def validate_stl(data: bytearray) -> None:
    if len(data) >= 84:
        count = TRIANGLE_COUNT.unpack_from(data, 80)[0]
        if count and len(data) == 84 + count * TRIANGLE.size:
            triangles = TRIANGLE.iter_unpack(memoryview(data)[84:])
            if all(all(isfinite(value) for value in triangle[:12]) for triangle in triangles):
                return
    if data.isascii() and _valid_ascii(data):
        return
    raise ValueError("The file is not a supported ASCII or binary STL.")


def _vector(line: bytes, prefix: list[bytes]) -> bool:
    fields = line.split(maxsplit=len(prefix) + 3)
    return (
        len(fields) == len(prefix) + 3
        and fields[:len(prefix)] == prefix
        and all(len(value) <= 100 and DECIMAL.fullmatch(value) and isfinite(float(value))
                for value in fields[len(prefix):])
    )


def _valid_ascii(data: bytearray) -> bool:
    lines = (line for raw in BytesIO(data) if (line := raw.strip()))
    if next(lines, b"").split(maxsplit=1)[:1] != [b"solid"]:
        return False
    has_facet = False
    for line in lines:
        if line.split(maxsplit=1)[:1] == [b"endsolid"]:
            return has_facet and next(lines, None) is None
        if (
            not _vector(line, [b"facet", b"normal"])
            or next(lines, b"").split(maxsplit=2) != [b"outer", b"loop"]
            or not all(_vector(next(lines, b""), [b"vertex"]) for _ in range(3))
            or next(lines, b"") != b"endloop"
            or next(lines, b"") != b"endfacet"
        ):
            return False
        has_facet = True
    return False
