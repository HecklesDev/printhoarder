"""Triangle decoding for STL files."""

from collections.abc import Iterator
from io import BytesIO
from math import isfinite
import re
from struct import Struct

TRIANGLE_COUNT = Struct("<I")
TRIANGLE = Struct("<12fH")
DECIMAL = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
INVALID_STL = "The file is not a supported ASCII or binary STL."

type Point = tuple[float, float, float]
type Triangle = tuple[Point, Point, Point]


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
