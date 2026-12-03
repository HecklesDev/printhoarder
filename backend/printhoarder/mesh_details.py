"""Measure the geometry used by the Library previews."""

from math import inf, isfinite
from typing import Literal

from pydantic import BaseModel

from .attribution import Attribution
from .model_files import model_triangles


class MeshDetails(BaseModel):
    attribution: Attribution
    triangle_count: int
    dimensions: tuple[float, float, float] | None
    unit: Literal["mm"] | None


def measure_mesh(data: bytes, model_format: str) -> MeshDetails:
    minimum = [inf] * 3
    maximum = [-inf] * 3
    count = 0
    attribution = Attribution()
    for a, b, c in model_triangles(data, model_format, attribution):
        count += 1
        for axis in range(3):
            minimum[axis] = min(minimum[axis], a[axis], b[axis], c[axis])
            maximum[axis] = max(maximum[axis], a[axis], b[axis], c[axis])

    dimensions = tuple(high - low for high, low in zip(maximum, minimum))
    return MeshDetails(
        attribution=attribution,
        triangle_count=count,
        dimensions=dimensions if count and all(map(isfinite, dimensions)) else None,
        unit="mm" if model_format == "3mf" else None,
    )
