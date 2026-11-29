"""Generate a small, local orthographic render of a verified model."""

from array import array
from collections.abc import Iterator
from hashlib import sha256
from io import BytesIO
import logging
from math import hypot, isfinite, sqrt
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageDraw

from .model_files import model_triangles
from .stl import Point, Triangle

WIDTH, HEIGHT = 192, 144
PADDING = 12
CACHE_VERSION = "v1"
MAX_PNG_BYTES = WIDTH * HEIGHT * 4 + 4096
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_THUMBNAIL_FACES = 225_000
SIDE = 1 / sqrt(2)
UP = 1 / sqrt(6)
DEPTH = 1 / sqrt(3)
logger = logging.getLogger("uvicorn.error")


def _project(point: Point) -> Point:
    x, y, z = point
    return (
        x * SIDE + y * SIDE,
        -x * UP + y * UP + z * (2 * UP),
        x * DEPTH - y * DEPTH + z * DEPTH,
    )


def _shade(a: Point, b: Point, c: Point) -> int | None:
    ab = tuple(end - start for start, end in zip(a, b))
    ac = tuple(end - start for start, end in zip(a, c))
    scale = max(map(abs, (*ab, *ac)))
    if not isfinite(scale):
        raise ValueError("The model coordinates exceed the thumbnail renderer's range.")
    if scale == 0:
        return None
    ux, uy, uz = (value / scale for value in ab)
    vx, vy, vz = (value / scale for value in ac)
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    length = hypot(nx, ny, nz)
    if length == 0:
        return None
    facing = 1 if nz >= 0 else -1
    light = max(0, facing * (-0.32 * nx + 0.42 * ny + 0.85 * nz) / length)
    return round(255 * min(1, light))


def _thumbnail_triangles(data: bytes, model_format: str) -> Iterator[Triangle]:
    triangles = model_triangles(data, model_format)
    # Keep the existing renderer's memory and draw time bounded on large meshes.
    sample = array("d")
    stride = 1
    for index, triangle in enumerate(triangles):
        if index >= MAX_THUMBNAIL_FACES * stride:
            sample = array("d", (
                sample[offset + value]
                for offset in range(0, len(sample), 18)
                for value in range(9)
            ))
            stride *= 2
        if index % stride == 0:
            a, b, c = triangle
            sample.extend((*a, *b, *c))
    for start in range(0, len(sample), 9):
        a, b, c, d, e, f, g, h, i = sample[start:start + 9]
        yield (a, b, c), (d, e, f), (g, h, i)


def render_thumbnail(data: bytes, model_format: str) -> bytes:
    # Keep projected faces in compact arrays.
    coordinates = array("d")
    depths = array("d")
    shades = bytearray()
    left, bottom = float("inf"), float("inf")
    right, top = -left, -bottom
    for triangle in _thumbnail_triangles(data, model_format):
        a, b, c = (_project(point) for point in triangle)
        if not all(map(isfinite, (*a, *b, *c))):
            raise ValueError("The model coordinates exceed the thumbnail renderer's range.")
        shade = _shade(a, b, c)
        if shade is None:
            continue
        ax, ay, az = a
        bx, by, bz = b
        cx, cy, cz = c
        left, right = min(left, ax, bx, cx), max(right, ax, bx, cx)
        bottom, top = min(bottom, ay, by, cy), max(top, ay, by, cy)
        coordinates.extend((ax, ay, bx, by, cx, cy))
        depths.append(az / 3 + bz / 3 + cz / 3)
        shades.append(shade)

    span_x, span_y = right - left, top - bottom
    span = max(span_x, span_y)
    if not depths or not isfinite(span) or span <= 0:
        raise ValueError("This model has no geometry that can be displayed in a thumbnail.")

    fraction_x, fraction_y = span_x / span, span_y / span
    size = 1 / max(fraction_x / (WIDTH - 2 * PADDING), fraction_y / (HEIGHT - 2 * PADDING))
    offset_x = (WIDTH - size * fraction_x) / 2
    offset_y = (HEIGHT - size * fraction_y) / 2

    with Image.new("RGBA", (WIDTH, HEIGHT)) as image:
        draw = ImageDraw.Draw(image)
        # Paint back-to-front by face depth for a shaded thumbnail.
        for face in sorted(range(len(depths)), key=depths.__getitem__):
            start = face * 6
            points = [
                (
                    round(offset_x + (coordinates[i] - left) / span * size),
                    round(offset_y + (top - coordinates[i + 1]) / span * size),
                )
                for i in range(start, start + 6, 2)
            ]
            light = shades[face] / 255
            draw.polygon(points, fill=(
                round(135 + 105 * light),
                round(66 + 93 * light),
                round(24 + 58 * light),
                255,
            ))
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def get_thumbnail(data: bytes, cache_dir: Path, model_format: str) -> bytes:
    path = cache_dir / CACHE_VERSION / f"{sha256(data).hexdigest()}.png"
    try:
        with path.open("rb") as cached:
            png = cached.read(MAX_PNG_BYTES + 1)
        if len(png) <= MAX_PNG_BYTES and png.startswith(PNG_SIGNATURE):
            return png
    except OSError:
        pass

    png = render_thumbnail(data, model_format)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
                temporary = Path(output.name)
                output.write(png)
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not cache a model thumbnail.")
    return png
