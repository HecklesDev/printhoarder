"""Filename validation and triangle decoding for STL files."""

from collections.abc import Iterator
from io import BytesIO
from math import isfinite
import re
from struct import Struct
from unicodedata import normalize

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
TRIANGLE_COUNT = Struct("<I")
TRIANGLE = Struct("<12fH")
DECIMAL = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
INVALID_STL = "The file is not a supported ASCII or binary STL."
RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"{prefix}{digit}" for prefix in ("com", "lpt") for digit in "0123456789¹²³"),
}

type Point = tuple[float, float, float]
type Triangle = tuple[Point, Point, Point]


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
    for _ in stl_triangles(data):
        pass


def stl_triangles(data: bytes | bytearray) -> Iterator[Triangle]:
    if len(data) >= 84:
        count = TRIANGLE_COUNT.unpack_from(data, 80)[0]
        if count and len(data) == 84 + count * TRIANGLE.size:
            triangles = TRIANGLE.iter_unpack(memoryview(data)[84:])
            for triangle in triangles:
                if not all(isfinite(value) for value in triangle[:12]):
                    raise ValueError(INVALID_STL)
                yield triangle[3:6], triangle[6:9], triangle[9:12]
            return
    if not data.isascii():
        raise ValueError(INVALID_STL)
    yield from _ascii_triangles(data)


def _vector(line: bytes, prefix: list[bytes]) -> Point:
    fields = line.split(maxsplit=len(prefix) + 3)
    values = fields[len(prefix):]
    if (
        fields[:len(prefix)] != prefix
        or len(values) != 3
        or not all(len(value) <= 100 and DECIMAL.fullmatch(value) for value in values)
    ):
        raise ValueError(INVALID_STL)
    x, y, z = map(float, values)
    if not all(map(isfinite, (x, y, z))):
        raise ValueError(INVALID_STL)
    return x, y, z


def _ascii_triangles(data: bytes | bytearray) -> Iterator[Triangle]:
    lines = (line for raw in BytesIO(data) if (line := raw.strip()))
    if next(lines, b"").split(maxsplit=1)[:1] != [b"solid"]:
        raise ValueError(INVALID_STL)
    has_facet = False
    for line in lines:
        if line.split(maxsplit=1)[:1] == [b"endsolid"]:
            if has_facet and next(lines, None) is None:
                return
            raise ValueError(INVALID_STL)
        _vector(line, [b"facet", b"normal"])
        if next(lines, b"").split(maxsplit=2) != [b"outer", b"loop"]:
            raise ValueError(INVALID_STL)
        first, second, third = (_vector(next(lines, b""), [b"vertex"]) for _ in range(3))
        if next(lines, b"") != b"endloop" or next(lines, b"") != b"endfacet":
            raise ValueError(INVALID_STL)
        yield first, second, third
        has_facet = True
    raise ValueError(INVALID_STL)
