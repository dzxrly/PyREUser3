"""Shared binary layouts for RSZ fields, including length-prefixed text."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from struct import Struct
from types import MappingProxyType
from typing import Any, Callable

from .core import align, enum_storage_type_from_size
from .schema import ClassDef, FieldDef, TypeDB


@dataclass(frozen=True)
class FieldCodec:
    """A fixed value or a length prefix with an associated text encoding."""

    kind: str
    layout: Struct
    integer_type: str | None = None
    encoding: str | None = None

    def decode(self, payload: bytes, field_type: str) -> Any:
        """Decode a fixed value, keeping noncanonical bit patterns intact."""
        values = self.layout.unpack(payload)
        if self.kind == "bool":
            if values[0] > 1:
                return {"raw": payload.hex(), "type": field_type}
            return bool(values[0])
        if self.kind in {"float", "vector"} and not all(
            math.isfinite(component) for component in values
        ):
            return {"raw": payload.hex(), "type": field_type}
        if self.kind in {"vector", "color"}:
            return list(values)
        if self.kind == "guid":
            return str(uuid.UUID(bytes_le=values[0]))
        if self.kind == "reference":
            return {"ref_instance_id": values[0]}
        return values[0]

    def default_value(self) -> Any:
        """A fresh JSON value with the same shape as the decoded zero bytes."""
        if self.kind in {"reference", "text"}:
            return None
        return self.decode(
            payload=bytes(self.layout.size),
            field_type=self.kind,
        )


_S32 = FieldCodec(
    kind="integer",
    layout=Struct("<i"),
    integer_type="S32",
)
_GUID = FieldCodec(
    kind="guid",
    layout=Struct("<16s"),
)
_REFERENCE = FieldCodec(
    kind="reference",
    layout=_S32.layout,
)
_UTF16 = FieldCodec(
    kind="text",
    layout=Struct("<I"),
    encoding="utf-16-le",
)
_UTF8 = FieldCodec(
    kind="text",
    layout=_UTF16.layout,
    encoding="utf-8",
)
_PACKED_MAT3 = FieldCodec(
    kind="vector",
    layout=Struct("<9f"),
)

FIELD_CODECS = MappingProxyType(
    {
        **{
            name: FieldCodec(
                kind="integer",
                layout=Struct("<" + fmt),
                integer_type=name,
            )
            for name, fmt in (
                ("S8", "b"),
                ("U8", "B"),
                ("S16", "h"),
                ("U16", "H"),
                ("U32", "I"),
                ("S64", "q"),
                ("U64", "Q"),
            )
        },
        "S32": _S32,
        "Sfix": _S32,
        "Bool": FieldCodec(
            kind="bool",
            layout=Struct("<B"),
        ),
        "F32": FieldCodec(
            kind="float",
            layout=Struct("<f"),
        ),
        "F64": FieldCodec(
            kind="float",
            layout=Struct("<d"),
        ),
        "Color": FieldCodec(
            kind="color",
            layout=Struct("<4B"),
        ),
        **{
            name: FieldCodec(
                kind="vector",
                layout=Struct("<" + fmt),
            )
            for name, fmt in (
                ("Float2", "2f"),
                ("Float3", "3f"),
                ("Float4", "4f"),
                ("Vec2", "4f"),
                ("Vec3", "4f"),
                ("Vec4", "4f"),
                ("Quaternion", "4f"),
                ("AABB", "8f"),
                ("Capsule", "12f"),
                ("OBB", "20f"),
                ("Mat3", "12f"),
                ("Mat4", "16f"),
                ("Position", "3d"),
            )
        },
        "Guid": _GUID,
        "GameObjectRef": _GUID,
        "Uri": _GUID,
        "Object": _REFERENCE,
        "UserData": _REFERENCE,
        "String": _UTF16,
        "Resource": _UTF16,
        "RuntimeType": _UTF8,
    }
)


def enum_type_candidates(
    type_name: str, serializable_to_fixed: dict[str, str]
) -> list[str]:
    """Check declared and explicit enum names before naming conventions."""
    if not isinstance(type_name, str) or not type_name:
        return []
    candidates = [type_name]
    direct = serializable_to_fixed.get(type_name)
    if direct:
        candidates.append(direct)
    if type_name.endswith("_Serializable"):
        candidates.append(f"{type_name[:-13]}_Fixed")
    if "Serializable" in type_name:
        candidates.append(type_name.replace("Serializable", "Fixed"))
    return list(dict.fromkeys(candidates))


def resolve_field_codec(
    field: FieldDef,
    enum_resolver: Callable[[FieldDef], str | None] | None = None,
) -> FieldCodec | None:
    """Prefer confirmed enum storage. Unknown or mismatched layouts stay opaque."""
    name = field.field_type
    if name == "Enum":
        storage = (
            enum_resolver(field)
            if enum_resolver is not None
            else enum_storage_type_from_size(size=field.size)
        )
        codec = FIELD_CODECS.get(storage) if storage is not None else None
        return codec if codec is not None and codec.integer_type else None
    if name == "Mat3" and field.size == _PACKED_MAT3.layout.size:
        return _PACKED_MAT3
    codec = FIELD_CODECS.get(name)
    if codec and not codec.encoding and field.size != codec.layout.size:
        return None
    return codec


def struct_class(field: FieldDef, typedb: TypeDB) -> ClassDef | None:
    """Resolve an inline structure by its declared type, never by its size."""
    class_hash = typedb.resolve_struct_hash(original_type=field.original_type)
    nested = typedb.get_class(class_hash=class_hash) if class_hash is not None else None
    return nested if nested is not None and nested.fields else None


def struct_alignment(field: FieldDef, nested: ClassDef | None, typedb: TypeDB) -> int:
    """Exclude leading padding along the first-member chain from an explicit size."""
    if field.size <= 1:
        return 1
    alignment = 1
    seen = set()
    while nested is not None and nested.fields and nested.name not in seen:
        seen.add(nested.name)
        first = nested.fields[0]
        if first.is_array:
            return max(
                alignment,
                4,
            )
        alignment = max(
            alignment,
            first.align,
        )
        if first.field_type != "Struct":
            codec = resolve_field_codec(field=first)
            return max(
                alignment,
                4 if codec and codec.encoding else 1,
            )
        nested = struct_class(
            field=first,
            typedb=typedb,
        )
    return alignment


def supports_raw_struct(cls: ClassDef, typedb: TypeDB) -> bool:
    """Explicit raw JSON must not mask a real key or bypass numbered subfields."""
    if any(field.json_key == "raw" for field in cls.fields):
        return False
    pending = [cls]
    seen = set()
    while pending:
        current = pending.pop()
        if current.name in seen:
            continue
        seen.add(current.name)
        if current.numbered_fields:
            return False
        for member in current.fields:
            if member.field_type == "Struct":
                child = struct_class(
                    field=member,
                    typedb=typedb,
                )
                if child is not None:
                    pending.append(child)
    return True


def raw_width(field: FieldDef) -> int | None:
    """A one-byte Struct size is a schema placeholder, not a payload width."""
    if field.size <= 0 or (field.field_type == "Struct" and field.size == 1):
        return None
    return field.size


def array_payload_layout(
    field: FieldDef,
    codec: FieldCodec | None,
    payload_start: int,
    count: int,
    typedb: TypeDB | None,
) -> tuple[int, int] | None:
    """Split leading padding from the fixed data span, including inter-item gaps."""
    if codec and codec.encoding:
        return None
    if field.field_type == "Struct" and (
        typedb is None
        or struct_class(
            field=field,
            typedb=typedb,
        )
        is not None
    ):
        return None
    width = codec.layout.size if codec else raw_width(field=field)
    if width is None:
        return None
    if count == 0:
        return 0, 0
    alignment = max(field.align, 1)
    first = align(
        value=payload_start,
        alignment=alignment,
    )
    stride = align(
        value=width,
        alignment=alignment,
    )
    return first - payload_start, (count - 1) * stride + width
