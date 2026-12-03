"""Decode the polygon mesh in a single Wavefront OBJ file."""

from array import array
from collections.abc import Iterator
from math import isfinite
from re import compile

from .attribution import Attribution
from .stl import DECIMAL, Point, Triangle

MAX_LINE_BYTES = 32 * 1024
MAX_FACE_CORNERS = 128
MAX_VERTICES = 2_000_000
MAX_TRIANGLES = 2_000_000
MAX_CONCAVE_WORK = 30_000_000
INDEX = compile(rb"[+-]?[0-9]{1,10}")
INVALID_OBJ = "The file is not a supported polygonal OBJ."
UNSUPPORTED_GEOMETRY = {b"call", b"csh", b"curv", b"curv2", b"surf", b"bsp", b"bzp", b"cdc", b"cdp"}

type Point2 = tuple[float, float]


def _statements(data: bytes | bytearray, attribution: Attribution | None) -> Iterator[tuple[bytes, bytes]]:
    start = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    continued = bytearray()
    while start < len(data):
        end = data.find(b"\n", start)
        if end < 0:
            end = len(data)
        if len(continued) + end - start > MAX_LINE_BYTES:
            raise ValueError("An OBJ statement exceeds the 32 KiB line limit.")
        raw = bytes(data[start:end])
        start = end + 1
        if b"\0" in raw:
            raise ValueError(INVALID_OBJ)
        statement, _, comment = raw.partition(b"#")
        if attribution is not None and comment:
            attribution.labeled_text(comment)
        line = statement.strip()
        if line.endswith(b"\\"):
            continued.extend(line[:-1])
            continued.append(32)
            continue
        if continued:
            continued.extend(line)
            line = bytes(continued)
            continued.clear()
        parts = line.split(maxsplit=1)
        if parts:
            yield parts[0], parts[1] if len(parts) == 2 else b""
    if continued:
        raise ValueError("The OBJ ends in an unfinished continuation.")


def _coordinates(fields: bytes, lengths: tuple[int, ...]) -> list[float]:
    parts = fields.split(maxsplit=max(lengths))
    if len(parts) not in lengths or any(len(part) > 100 or not DECIMAL.fullmatch(part) for part in parts):
        raise ValueError("The OBJ contains invalid coordinates.")
    values = list(map(float, parts))
    if any(not isfinite(value) for value in values):
        raise ValueError("The OBJ contains invalid coordinates.")
    return values


def _index(value: bytes, count: int) -> int:
    if not INDEX.fullmatch(value):
        raise ValueError("An OBJ face contains an invalid index.")
    index = int(value)
    resolved = index - 1 if index >= 0 else count + index
    if not 0 <= resolved < count:
        raise ValueError("An OBJ face references an undefined vertex, texture coordinate, or normal.")
    return resolved


def _corner(token: bytes, vertex_count: int, texture_count: int, normal_count: int) -> int:
    parts = token.split(b"/", 3)
    if len(parts) > 3 or not parts[-1]:
        raise ValueError("An OBJ face contains an invalid vertex reference.")
    if len(parts) >= 2 and parts[1]:
        _index(parts[1], texture_count)
    if len(parts) == 3:
        _index(parts[2], normal_count)
    return _index(parts[0], vertex_count)


def _cross(a: Point, b: Point, c: Point) -> Point:
    x, y, z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    u, v, w = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return y * w - z * v, z * u - x * w, x * v - y * u


def _turn(a: Point2, b: Point2, c: Point2) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _triangulate(points: list[Point], remaining_work: int) -> tuple[list[Triangle], int]:
    if len(points) == 3:
        a, b, c = points
        return ([(a, b, c)] if any(_cross(a, b, c)) else []), 0

    # Project onto the face's dominant plane before triangulating a concave polygon.
    normals = [_cross(points[0], a, b) for a, b in zip(points[1:], points[2:])]
    area = tuple(map(sum, zip(*normals)))
    axis = max(range(3), key=lambda i: abs(area[i]))
    if area[axis] == 0:
        return [], 0
    u, v = (axis + 1) % 3, (axis + 2) % 3
    projected = [(point[u], point[v]) for point in points]
    direction = 1 if area[axis] > 0 else -1
    if all(
        direction * _turn(projected[i - 1], point, projected[(i + 1) % len(points)]) >= 0
        for i, point in enumerate(projected)
    ):
        return [(points[0], a, b) for a, b in zip(points[1:], points[2:]) if any(_cross(points[0], a, b))], 0

    work = len(points) ** 3
    if work > remaining_work:
        raise ValueError("The OBJ contains too many complex polygon faces. Export it with triangulated faces.")
    indices = list(range(len(points)))
    triangles = []
    while len(indices) > 3:
        for i, vertex in enumerate(indices):
            previous, following = indices[i - 1], indices[(i + 1) % len(indices)]
            a, b, c = projected[previous], projected[vertex], projected[following]
            if direction * _turn(a, b, c) <= 0:
                continue
            if any(
                direction * _turn(a, b, projected[j]) >= 0
                and direction * _turn(b, c, projected[j]) >= 0
                and direction * _turn(c, a, projected[j]) >= 0
                for j in indices if j not in (previous, vertex, following)
            ):
                continue
            triangles.append((points[previous], points[vertex], points[following]))
            indices.pop(i)
            break
        else:
            raise ValueError("An OBJ polygon could not be triangulated. Export it with triangulated faces.")
    a, b, c = (points[index] for index in indices)
    if any(_cross(a, b, c)):
        triangles.append((a, b, c))
    return triangles, work


def obj_triangles(data: bytes | bytearray, attribution: Attribution | None = None) -> Iterator[Triangle]:
    vertices = array("d")
    textures = normals = count = 0
    remaining_work = MAX_CONCAVE_WORK
    for keyword, fields in _statements(data, attribution):
        if keyword == b"v":
            if len(vertices) >= MAX_VERTICES * 3:
                raise ValueError("The OBJ exceeds 2,000,000 vertices.")
            position = _coordinates(fields, (3, 4, 6, 7))[:3]
            if any(abs(value) > 1e30 for value in position):
                raise ValueError("The OBJ coordinates exceed the supported range.")
            vertices.extend(position)
        elif keyword == b"vt":
            _coordinates(fields, (1, 2, 3))
            textures += 1
        elif keyword == b"vn":
            _coordinates(fields, (3,))
            normals += 1
        elif keyword == b"f":
            corners = fields.split(maxsplit=MAX_FACE_CORNERS)
            if not 3 <= len(corners) <= MAX_FACE_CORNERS:
                raise ValueError("An OBJ face must have 3 to 128 corners.")
            points = []
            for token in corners:
                start = _corner(token, len(vertices) // 3, textures, normals) * 3
                points.append((vertices[start], vertices[start + 1], vertices[start + 2]))
            triangles, work = _triangulate(points, remaining_work)
            remaining_work -= work
            count += len(triangles)
            if count > MAX_TRIANGLES:
                raise ValueError("The OBJ exceeds 2,000,000 triangles.")
            yield from triangles
        elif keyword in UNSUPPORTED_GEOMETRY:
            raise ValueError("This OBJ uses free-form geometry or script directives. Export it as a polygon mesh.")
        # Material libraries, textures, and other display metadata stay in the original text.
    if not count:
        raise ValueError("The OBJ contains no polygon mesh geometry.")
