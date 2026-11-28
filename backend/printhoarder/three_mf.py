"""Read bounded mesh geometry from core and production 3MF packages."""

from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from stat import S_ISLNK
from struct import Struct
from urllib.parse import unquote
from xml.etree.ElementTree import Element, ParseError
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo
from zlib import error as DeflateError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse

from .stl import Point, Triangle

CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
MATERIAL = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
RELATIONSHIPS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MODEL_RELATIONSHIP = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
UNITS = {
    "micron": 0.001, "millimeter": 1.0, "centimeter": 10.0,
    "inch": 25.4, "foot": 304.8, "meter": 1000.0,
}
ZIP_END = Struct("<4s4H2IH")
MAX_ENTRIES = 512
MAX_EXPANDED_BYTES = 96 * 1024 * 1024
MAX_XML_BYTES = 24 * 1024 * 1024
MAX_XML_ELEMENTS = 650_000
MAX_TRIANGLES = 200_000
MAX_INSTANCES = 20_000
MAX_COMPONENT_DEPTH = 32
INVALID_ARCHIVE = "The file is not a supported, safe 3MF archive."

type Transform = tuple[float, ...]
IDENTITY: Transform = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)


@dataclass
class _Mesh:
    vertices: list[Point]
    faces: list[tuple[int, int, int]]


@dataclass
class _Instance:
    part: str
    object_id: int
    transform: Transform


@dataclass
class _Model:
    objects: dict[int, _Mesh | list[_Instance]]
    build: list[_Instance]


def _check_directory(data: bytes | bytearray) -> None:
    # Bound ZipInfo allocation before ZipFile loads the central directory.
    offset = data.rfind(b"PK\x05\x06", max(0, len(data) - ZIP_END.size - 65535))
    if offset < 0 or offset + ZIP_END.size > len(data):
        raise ValueError(INVALID_ARCHIVE)
    _, disk, directory_disk, disk_count, count, size, start, comment = ZIP_END.unpack_from(data, offset)
    if disk or directory_disk or disk_count != count or start + size != offset:
        raise ValueError(INVALID_ARCHIVE)
    if offset + ZIP_END.size + comment != len(data) or count > MAX_ENTRIES or size > 1024 * 1024:
        raise ValueError("The 3MF archive exceeds the package entry limit or has an invalid directory.")


def _part_name(value: str, *, target: bool = False) -> str:
    decoded = unquote(value, errors="strict")
    if target:
        decoded = decoded.removeprefix("/")
    if (
        not decoded
        or any(char in decoded for char in ("\\", ":", "\0", "?", "#"))
        or any(component in ("", ".", "..") for component in decoded.split("/"))
    ):
        raise ValueError("The 3MF archive contains an unsafe part path.")
    return decoded.casefold()


def _parts(archive: ZipFile) -> dict[str, ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise ValueError("The 3MF archive contains too many entries.")
    if sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
        raise ValueError("The expanded 3MF archive exceeds 96 MiB.")
    parts: dict[str, ZipInfo] = {}
    for entry in entries:
        name = _part_name(entry.orig_filename.removesuffix("/") if entry.is_dir() else entry.orig_filename)
        if entry.flag_bits & 1 or S_ISLNK(entry.external_attr >> 16):
            raise ValueError("Encrypted or linked parts cannot be imported.")
        if entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise ValueError("The 3MF uses an unsupported compression method.")
        if entry.is_dir():
            continue
        if name in parts:
            raise ValueError("The 3MF archive contains duplicate part names.")
        parts[name] = entry
    return parts


def _index(value: str | None) -> int:
    if value is None or len(value) > 10 or not value.isascii() or not value.isdecimal():
        raise ValueError("The 3MF contains an invalid object ID or vertex index.")
    return int(value)


def _number(value: str | None) -> float:
    if value is None or len(value) > 100 or "_" in value:
        raise ValueError("The 3MF contains invalid coordinates or transforms.")
    try:
        number = float(value)
    except ValueError:
        raise ValueError("The 3MF contains invalid coordinates or transforms.") from None
    if not isfinite(number):
        raise ValueError("The 3MF contains invalid coordinates or transforms.")
    return number


def _compose(local: Transform, parent: Transform) -> Transform:
    if local == IDENTITY:
        return parent
    if parent == IDENTITY:
        return local
    return tuple(
        sum(local[row * 3 + k] * parent[k * 3 + column] for k in range(3))
        + (parent[9 + column] if row == 3 else 0)
        for row in range(4)
        for column in range(3)
    )


def _point(point: Point, transform: Transform, unit: float) -> Point:
    x, y, z = point
    a, b, c, d, e, f, g, h, i, tx, ty, tz = transform
    transformed = (
        (x * a + y * d + z * g + tx) * unit,
        (x * b + y * e + z * h + ty) * unit,
        (x * c + y * f + z * i + tz) * unit,
    )
    if not all(isfinite(value) and abs(value) <= 1e30 for value in transformed):
        raise ValueError("The 3MF build coordinates exceed the supported range.")
    return transformed


class _Package:
    def __init__(self, archive: ZipFile) -> None:
        self.archive = archive
        self.parts = _parts(archive)
        self.models: dict[str, _Model] = {}
        self.xml_bytes = 0
        self.xml_elements = 0
        self.instances = 0
        self.triangles = 0
        self.root_part = ""
        self.unit_name = "millimeter"

    def _xml(self, path: str) -> tuple[Element, dict[str, str]]:
        part = self.parts.get(path)
        if part is None:
            raise ValueError("A referenced 3MF package part is missing.")
        self.xml_bytes += part.file_size
        if self.xml_bytes > MAX_XML_BYTES:
            raise ValueError("The expanded 3MF model XML exceeds 24 MiB.")

        namespaces: dict[str, str] = {}
        root = None
        with self.archive.open(part) as source:
            for event, element in iterparse(source, events=("start", "start-ns"), forbid_dtd=True):
                if event == "start-ns":
                    if root is None:
                        prefix, namespace = element
                        namespaces[prefix] = namespace
                    continue
                self.xml_elements += 1
                if self.xml_elements > MAX_XML_ELEMENTS:
                    raise ValueError("The 3MF contains too many XML elements.")
                if root is None:
                    root = element
        if root is None:
            raise ValueError("A referenced 3MF package part is empty.")
        return root, namespaces

    def _instance(self, element: Element, part: str) -> _Instance:
        object_id = _index(element.get("objectid"))
        target = element.get(f"{{{PRODUCTION}}}path")
        if target is not None:
            if part != self.root_part or not target.startswith("/"):
                raise ValueError("The 3MF has an unsupported external model reference.")
            part = _part_name(target, target=True)
        raw = element.get("transform")
        transform = IDENTITY
        if raw is not None:
            values = raw.split(maxsplit=12)
            if len(values) != 12:
                raise ValueError("The 3MF contains an invalid transform.")
            transform = tuple(_number(value) for value in values)
        return _Instance(part, object_id, transform)

    def _mesh(self, element: Element) -> _Mesh:
        vertices = [
            (_number(vertex.get("x")), _number(vertex.get("y")), _number(vertex.get("z")))
            for vertex in element.findall(f"{CORE}vertices/{CORE}vertex")
        ]
        faces = []
        for triangle in element.findall(f"{CORE}triangles/{CORE}triangle"):
            a, b, c = (_index(triangle.get(key)) for key in ("v1", "v2", "v3"))
            if max(a, b, c) >= len(vertices):
                raise ValueError("A 3MF triangle references a missing vertex.")
            faces.append((a, b, c))
        if not faces:
            raise ValueError("A 3MF mesh contains no triangles.")
        return _Mesh(vertices, faces)

    def _load_model(self, part: str) -> _Model:
        if part in self.models:
            return self.models[part]
        if not part.endswith(".model"):
            raise ValueError("A 3MF model reference must point to a model part.")
        model, namespaces = self._xml(part)
        if model.tag != f"{CORE}model":
            raise ValueError("The 3MF model uses an unsupported namespace.")
        for prefix in model.get("requiredextensions", "").split():
            if namespaces.get(prefix) not in (PRODUCTION, MATERIAL):
                raise ValueError(f"The 3MF requires an unsupported extension ({prefix[:50]}).")
        if part == self.root_part:
            self.unit_name = model.get("unit", "millimeter")
            if self.unit_name not in UNITS:
                raise ValueError("The 3MF uses an unsupported unit.")
        elif model.get("unit", self.unit_name) != self.unit_name:
            raise ValueError("3MF component parts must use the root model's unit.")

        objects: dict[int, _Mesh | list[_Instance]] = {}
        for obj in model.findall(f"{CORE}resources/{CORE}object"):
            object_id = _index(obj.get("id"))
            if object_id == 0 or object_id in objects:
                raise ValueError("The 3MF contains a duplicate or invalid object ID.")
            mesh = obj.find(f"{CORE}mesh")
            components = obj.findall(f"{CORE}components/{CORE}component")
            if mesh is not None and not components:
                objects[object_id] = self._mesh(mesh)
            elif mesh is None and components:
                objects[object_id] = [self._instance(component, part) for component in components]
            else:
                raise ValueError("A 3MF object must contain a mesh or components.")
        build = []
        if part == self.root_part:
            build = [self._instance(item, part) for item in model.findall(f"{CORE}build/{CORE}item")]
        parsed = _Model(objects, build)
        self.models[part] = parsed
        return parsed

    def _walk(
        self, instance: _Instance, parent: Transform, stack: tuple[tuple[str, int], ...]
    ) -> Iterator[Triangle]:
        key = (instance.part, instance.object_id)
        self.instances += 1
        if key in stack or len(stack) >= MAX_COMPONENT_DEPTH or self.instances > MAX_INSTANCES:
            raise ValueError("The 3MF build contains a cycle or exceeds the assembly limit.")
        obj = self._load_model(instance.part).objects.get(instance.object_id)
        if obj is None:
            raise ValueError("A 3MF build item or component references a missing object.")
        transform = _compose(instance.transform, parent)
        if isinstance(obj, _Mesh):
            self.triangles += len(obj.faces)
            if self.triangles > MAX_TRIANGLES:
                raise ValueError("The 3MF build exceeds 200,000 triangles.")
            unit = UNITS[self.unit_name]
            for a, b, c in obj.faces:
                yield (
                    _point(obj.vertices[a], transform, unit),
                    _point(obj.vertices[b], transform, unit),
                    _point(obj.vertices[c], transform, unit),
                )
        else:
            for component in obj:
                yield from self._walk(component, transform, (*stack, key))

    def build_triangles(self) -> Iterator[Triangle]:
        relationships, _ = self._xml("_rels/.rels")
        if relationships.tag != f"{RELATIONSHIPS}Relationships":
            raise ValueError("The 3MF package relationships are invalid.")
        start_parts = [
            rel for rel in relationships.findall(f"{RELATIONSHIPS}Relationship")
            if rel.get("Type") == MODEL_RELATIONSHIP
        ]
        if len(start_parts) != 1 or start_parts[0].get("TargetMode", "Internal") != "Internal":
            raise ValueError("The 3MF must reference one internal root model.")
        self.root_part = _part_name(start_parts[0].get("Target", ""), target=True)
        for item in self._load_model(self.root_part).build:
            yield from self._walk(item, IDENTITY, ())
        if self.triangles == 0:
            raise ValueError("The 3MF build contains no mesh geometry.")


def three_mf_triangles(data: bytes | bytearray) -> Iterator[Triangle]:
    _check_directory(data)
    try:
        with ZipFile(BytesIO(data)) as archive:
            yield from _Package(archive).build_triangles()
    except (
        BadZipFile, EOFError, ParseError, DefusedXmlException,
        DeflateError, NotImplementedError, LookupError, UnicodeError,
    ):
        raise ValueError(INVALID_ARCHIVE) from None
