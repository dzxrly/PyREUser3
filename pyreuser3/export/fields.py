"""Read RSZ fields, preserving the exact bytes of unsupported layouts."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..core import BinaryReader, ParseError, align, read_len_c8, read_len_utf16
from ..field_codecs import (
    FieldCodec,
    array_payload_layout,
    raw_width,
    resolve_field_codec,
    struct_alignment,
    struct_class,
    supports_raw_struct,
)
from ..native_structs import (
    NativeStructValueError,
    decode_native_struct,
    is_curve_loop_count,
    resolve_native_struct_codec,
)
from ..schema import ClassDef, FieldDef, is_bitset_class

LARGE_ARRAY_RAW_THRESHOLD = 1_000_000


class UnknownFieldWidth(ParseError):
    """An opaque field has no reliable boundary for resuming instance parsing."""


def _opaque_width(field: FieldDef) -> int:
    width = raw_width(field=field)
    if width is None:
        raise UnknownFieldWidth(
            f"{field.field_type} {field.name!r} ({field.original_type!r}) "
            f"has no reliable width (declared size {field.size})"
        )
    return width


class ExporterFieldParserMixin:
    """Parse scalars, arrays, object references and inline structures."""

    def _read_codec(self, field: FieldDef) -> FieldCodec | None:
        return resolve_field_codec(
            field=field,
            enum_resolver=getattr(self, "_resolve_enum_storage_type", None),
        )

    def _parse_scalar(
        self, reader: BinaryReader, field: FieldDef, depth: int = 0
    ) -> Any:
        """Read a field without losing unrecognized or noncanonical bytes."""
        if field.field_type == "Struct":
            nested = struct_class(
                field=field,
                typedb=self.typedb,
            )
            if nested is not None and field.size > 1:
                reader.seek(
                    pos=align(
                        value=reader.tell(),
                        alignment=struct_alignment(
                            field=field,
                            nested=nested,
                            typedb=self.typedb,
                        ),
                    )
                )
            if nested is not None and depth < 4:
                start = reader.tell()
                fields = self._parse_fields(
                    reader=reader,
                    cls=nested,
                    depth=depth + 1,
                )
                if field.size > 1:
                    remaining = start + field.size - reader.tell()
                    if remaining < 0:
                        raise ParseError(
                            f"Struct {field.name!r} exceeds {field.size} bytes"
                        )
                    if any(reader.read(n=remaining)):
                        raise ParseError(
                            f"Struct {field.name!r} has nonzero trailing bytes"
                        )
                return fields
            width = _opaque_width(field=field)
            if nested is not None and not supports_raw_struct(
                cls=nested,
                typedb=self.typedb,
            ):
                raise ParseError(
                    f"cannot preserve {field.original_type!r} as raw Struct "
                    f"at depth {depth} (declared size {field.size})"
                )
            payload = reader.read(n=width)
            if nested is None:
                return {"raw": payload.hex(), "unknown_struct": field.original_type}
            return {"raw": payload.hex(), "truncated": True}

        codec = self._read_codec(field=field)
        if codec is not None:
            if codec.encoding:
                read_text = (
                    read_len_utf16 if codec.encoding == "utf-16-le" else read_len_c8
                )
                text = read_text(reader=reader)
                if (
                    text is None
                    and getattr(self, "json_format", "readable") == "readable"
                ):
                    return ""
                return text
            return codec.decode(
                payload=reader.read(n=codec.layout.size),
                field_type=field.field_type,
            )

        payload = reader.read(n=_opaque_width(field=field))
        native = resolve_native_struct_codec(
            field=field,
            validated_layouts=getattr(self, "native_struct_layouts", {}),
        )
        if native is not None:
            try:
                return decode_native_struct(
                    codec=native,
                    payload=payload,
                )
            except NativeStructValueError:
                # Non-finite components cannot be represented losslessly in JSON.
                pass
        return {"raw": payload.hex(), "type": field.field_type}

    def _parse_field_value(
        self,
        reader: BinaryReader,
        field: FieldDef,
        depth: int = 0,
        *,
        owner_class: ClassDef | None = None,
    ) -> Any:
        """Read arrays and context-sensitive curve slots before ordinary scalars."""
        if field.is_array:
            count = reader.read_u32()
            if count == 0:
                return []
            payload_start = reader.tell()
            codec = self._read_codec(field=field)
            layout = array_payload_layout(
                field=field,
                codec=codec,
                payload_start=payload_start,
                count=count,
                typedb=getattr(self, "typedb", None),
            )
            if layout is not None and sum(layout) > reader.size - payload_start:
                raise ParseError(
                    f"array {field.name!r} with {count} items exceeds the data section"
                )
            if (
                layout is None
                and codec is None
                and (
                    field.field_type != "Struct"
                    or depth >= 4
                    or struct_class(
                        field=field,
                        typedb=self.typedb,
                    )
                    is None
                )
            ):
                # Detect a missing width even when there are no bytes left for item 1.
                _opaque_width(field=field)
            if count > LARGE_ARRAY_RAW_THRESHOLD and not (
                field.name == "_Value"
                and owner_class is not None
                and is_bitset_class(class_name=owner_class.name)
            ):
                if layout is None:
                    raise UnknownFieldWidth(
                        f"variable-size array {field.name!r} is too large to parse safely: "
                        f"{count} items"
                    )
                padding, span = layout
                if any(reader.read(n=padding)):
                    raise ParseError(
                        f"raw array {field.name!r} has nonzero leading padding"
                    )
                payload = reader.read(n=span)
                return {
                    "_raw_array_count": count,
                    "_raw_array_hex": payload.hex(),
                }
            items = []
            non_array = replace(
                field,
                is_array=False,
            )
            for index in range(count):
                item_start = align(
                    value=reader.tell(),
                    alignment=max(field.align, 1),
                )
                if item_start >= reader.size:
                    raise ParseError(
                        f"array {field.name!r} ended before item {index + 1} of {count}"
                    )
                reader.seek(pos=item_start)
                items.append(
                    self._parse_scalar(
                        reader=reader,
                        field=non_array,
                        depth=depth,
                    )
                )
            return items
        if is_curve_loop_count(
            field=field,
            owner_class=owner_class,
            validated_layouts=getattr(self, "native_struct_layouts", {}),
        ):
            # The engine reads the low half of this slot. Preserve the entire slot.
            word = reader.read_u32()
            return {"Count": word & 0xFFFF, "High16": word >> 16}
        return self._parse_scalar(
            reader=reader,
            field=field,
            depth=depth,
        )

    def _estimate_min_instance_size(self, cls: ClassDef) -> int:
        """Account for child alignment, zero-length arrays and null string prefixes."""
        return max(
            self._minimum_end(
                cls=cls,
                pos=0,
                depth=0,
            ),
            1,
        )

    def _minimum_end(self, cls: ClassDef, pos: int, depth: int) -> int:
        for field in cls.fields:
            pos = align(
                value=pos,
                alignment=4 if field.is_array else max(field.align, 1),
            )
            if field.is_array:
                pos += 4
                continue
            if field.field_type == "Struct":
                nested = struct_class(
                    field=field,
                    typedb=self.typedb,
                )
                if nested is not None and field.size > 1:
                    pos = (
                        align(
                            value=pos,
                            alignment=struct_alignment(
                                field=field,
                                nested=nested,
                                typedb=self.typedb,
                            ),
                        )
                        + field.size
                    )
                    continue
                if nested is not None and depth < 4:
                    pos = self._minimum_end(
                        cls=nested,
                        pos=pos,
                        depth=depth + 1,
                    )
                    continue
            codec = self._read_codec(field=field)
            if codec and codec.encoding:
                pos = align(
                    value=pos,
                    alignment=4,
                )
            pos += codec.layout.size if codec else _opaque_width(field=field)
        return pos

    def _parse_fields(
        self, reader: BinaryReader, cls: ClassDef, depth: int
    ) -> dict[str, Any]:
        """Read top-level and nested fields with the same owner and key rules."""
        fields = {}
        for field in cls.fields:
            reader.seek(
                pos=align(
                    value=reader.tell(),
                    alignment=4 if field.is_array else max(field.align, 1),
                )
            )
            fields[field.json_key] = self._parse_field_value(
                reader=reader,
                field=field,
                depth=depth,
                owner_class=cls,
            )
        return fields

    def _parse_instance(
        self, reader: BinaryReader, class_hash: int, crc: int | None = None
    ) -> dict[str, Any]:
        cls = self.typedb.get_class(
            class_hash=class_hash,
            crc=crc,
        )
        if cls is None:
            raise ParseError(f"class hash 0x{class_hash:08x} not found in schema")
        return {
            "_class": cls.name,
            "fields": self._parse_fields(
                reader=reader,
                cls=cls,
                depth=0,
            ),
        }
