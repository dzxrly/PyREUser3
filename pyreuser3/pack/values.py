"""Normalize JSON field values into packable RSZ value specifications.

This module owns schema-shaped value preparation.  Instance-table planning stays in
``plan.py`` while scalar binary encoding stays in ``writer.py``.
"""

from __future__ import annotations

import struct
from dataclasses import replace
from typing import Any

from .models import (
    InstanceRef,
    NativeStructValue,
    PackError,
    RawArrayValue,
    StructValue,
)
from ..enum_codec import encode_flags
from ..field_codecs import (
    enum_type_candidates,
    raw_width,
    resolve_field_codec,
    struct_class,
    supports_raw_struct,
)
from ..native_structs import (
    NativeStructCodec,
    NativeStructValueError,
    encode_native_struct,
    is_curve_loop_count,
    registered_native_struct_codec,
    resolve_native_struct_codec,
)
from ..schema import ClassDef, FieldDef, is_bitset_class


def raw_payload(field: FieldDef, value: Any) -> bytes:
    """Only accept lossless hexadecimal payloads of the declared type and length."""
    label = f"{field.field_type} {field.name!r}"
    width = raw_width(field=field)
    if width is None:
        raise PackError(f"{label} has no reliable width")
    if not isinstance(value, dict) or not isinstance(value.get("raw"), str):
        raise PackError(f"{label} requires a raw hex payload")
    allowed = {"raw", "type"}
    if field.field_type == "Struct":
        allowed.update(("unknown_struct", "truncated"))
        if value.get("unknown_struct", field.original_type) != field.original_type:
            raise PackError(f"{label} raw structure type does not match")
        if value.get("truncated", True) is not True:
            raise PackError(f"{label} invalid truncated marker")
    if (
        value.get("type", field.field_type) != field.field_type
        or value.keys() - allowed
    ):
        raise PackError(f"{label} raw payload type or keys do not match")
    try:
        payload = bytes.fromhex(value["raw"])
    except ValueError as exc:
        raise PackError(f"{label} raw payload is not hexadecimal") from exc
    if len(payload) != width:
        raise PackError(f"{label} requires exactly {width} bytes of raw hex")
    return payload


class PackerValueMixin:
    """Prepare fields, references, structs, enums, and default values for packing."""

    def _prepare_fields(
        self, class_def: ClassDef, raw_fields: Any, depth: int = 0
    ) -> dict[str, Any]:
        """Prepare one schema-defined field mapping for later binary writing."""

        if not isinstance(raw_fields, dict):
            raise PackError(f"class {class_def.name} expects object fields")
        bitset = is_bitset_class(class_name=class_def.name) and {
            (field.name, field.is_array) for field in class_def.fields
        } == {("_Value", True), ("_MaxElement", False)}
        if bitset and any(
            field.json_key not in raw_fields for field in class_def.fields
        ):
            raise PackError(f"{class_def.name} requires _Value and _MaxElement fields")

        for key in class_def.numbered_fields:
            if key not in raw_fields or key.rpartition("#")[0] in raw_fields:
                raise PackError(
                    f"{class_def.name} has duplicate field names and requires "
                    f"all numbered fields {class_def.numbered_fields} without "
                    "unnumbered aliases; re-export from the original .user.3 file"
                )

        prepared: dict[str, Any] = {}
        class_default_enum = getattr(self, "class_default_enums", {}).get(
            class_def.name
        )
        field_enums = getattr(self, "class_field_fixed_types", {}).get(
            class_def.name,
            {},
        )
        for field_def in class_def.fields:
            key = field_def.json_key
            if is_curve_loop_count(
                field=field_def,
                owner_class=class_def,
                validated_layouts=getattr(self, "native_struct_layouts", {}),
            ):
                loop_count = raw_fields.get(key)
                if (
                    not isinstance(loop_count, dict)
                    or set(loop_count) != {"Count", "High16"}
                    or any(
                        type(part) is not int or not 0 <= part <= 0xFFFF
                        for part in loop_count.values()
                    )
                ):
                    raise PackError(
                        f"{class_def.name} {key} requires Count and High16 "
                        "integers in [0, 65535]"
                    )
                payload = struct.pack(
                    "<HH",
                    loop_count["Count"],
                    loop_count["High16"],
                )
                prepared[key] = {"raw": payload.hex()}
                continue
            raw_value = (
                raw_fields[key]
                if key in raw_fields
                else self._default_value(field_def=field_def)
            )
            if bitset:
                if field_def.name == "_Value" and not isinstance(raw_value, list):
                    raise PackError(f"{class_def.name} _Value must be an integer array")
                values = raw_value if field_def.name == "_Value" else (raw_value,)
                bits = field_def.size * 8
                if field_def.field_type.startswith("S"):
                    limit = 1 << (bits - 1)
                    minimum, maximum = -limit, limit - 1
                else:
                    minimum, maximum = 0, (1 << bits) - 1
                if any(
                    type(item) is not int or not minimum <= item <= maximum
                    for item in values
                ):
                    raise PackError(
                        f"{class_def.name} {key} requires raw integers in "
                        f"[{minimum}, {maximum}]"
                    )
                prepared[key] = raw_value
                continue
            prepared[key] = self._prepare_field_value(
                field_def=field_def,
                raw_value=raw_value,
                depth=depth,
                field_enum=field_enums.get(key),
                class_default_enum=class_default_enum,
            )
        return prepared

    def _prepare_field_value(
        self,
        field_def: FieldDef,
        raw_value: Any,
        depth: int = 0,
        field_enum: str | None = None,
        class_default_enum: str | None = None,
    ) -> Any:
        """Convert one raw JSON value according to its schema field definition."""

        if field_def.is_array:
            if isinstance(raw_value, dict) and (
                "_raw_array_count" in raw_value or "_raw_array_hex" in raw_value
            ):
                return self._prepare_raw_array(
                    field_def=field_def,
                    raw_value=raw_value,
                )
            if not isinstance(
                raw_value,
                list,
            ):
                raise PackError(
                    f"{field_def.field_type} array {field_def.name!r} must be a list"
                )
            non_array = replace(
                field_def,
                is_array=False,
            )
            return [
                self._prepare_field_value(
                    field_def=non_array,
                    raw_value=item,
                    depth=depth,
                    field_enum=field_enum,
                    class_default_enum=class_default_enum,
                )
                for item in raw_value
            ]

        registered_codec = registered_native_struct_codec(field=field_def)
        if registered_codec is not None:
            return self._prepare_native_struct_value(
                field_def=field_def,
                raw_value=raw_value,
                registered_codec=registered_codec,
            )
        if field_def.field_type == "Struct":
            return self._prepare_struct_value(
                field_def=field_def,
                raw_value=raw_value,
                depth=depth,
            )
        codec = resolve_field_codec(
            field=field_def,
            enum_resolver=getattr(self, "_enum_storage_type_for_field", None),
        )
        if codec is not None and codec.kind == "reference":
            return self._prepare_object_ref(
                field_def=field_def,
                raw_value=raw_value,
            )
        if codec is not None and codec.integer_type and isinstance(raw_value, list):
            flags = getattr(self, "enum_flags", set())
            enum_type = field_enum or self._enum_type_for_field(field_def=field_def)
            if enum_type is None and field_def.name.strip("_").lower() in {
                "value",
                "enumvalue",
                "fixedid",
            }:
                enum_type = class_default_enum
            if enum_type is not None and enum_type in flags:
                try:
                    return encode_flags(
                        values=raw_value,
                        enum_type=enum_type,
                        member_lookup=self.member_lookup,
                    )
                except ValueError as exc:
                    raise PackError(str(exc)) from exc
        return raw_value

    def _prepare_native_struct_value(
        self,
        field_def: FieldDef,
        raw_value: Any,
        registered_codec: NativeStructCodec,
    ) -> NativeStructValue:
        """Preserve raw bytes or encode a validated native structure."""

        if isinstance(raw_value, dict) and "raw" in raw_value:
            return NativeStructValue(
                type_name=registered_codec.il2cpp_type,
                payload=raw_payload(
                    field=field_def,
                    value=raw_value,
                ),
            )

        codec = resolve_native_struct_codec(
            field=field_def,
            validated_layouts=getattr(self, "native_struct_layouts", {}),
        )
        if codec is None:
            raise PackError(
                f"structured value for {field_def.original_type!r} is disabled because "
                "the active il2cpp dump did not validate its exact layout"
            )
        try:
            payload = encode_native_struct(
                codec=codec,
                value=raw_value,
            )
        except NativeStructValueError as exc:
            raise PackError(str(exc)) from exc
        return NativeStructValue(
            type_name=codec.il2cpp_type,
            payload=payload,
        )

    @staticmethod
    def _prepare_raw_array(
        field_def: FieldDef, raw_value: dict[str, Any]
    ) -> RawArrayValue:
        """Validate and decode an explicitly preserved raw array payload."""

        expected_keys = {"_raw_array_count", "_raw_array_hex"}
        if set(raw_value) != expected_keys:
            raise PackError(
                f"raw array {field_def.name!r} must contain exactly "
                f"{sorted(expected_keys)}"
            )
        count = raw_value.get("_raw_array_count")
        payload_hex = raw_value.get("_raw_array_hex")
        if type(count) is not int or not 0 <= count <= 0xFFFFFFFF:
            raise PackError(f"raw array {field_def.name!r} count must be a uint32")
        if not isinstance(payload_hex, str):
            raise PackError(
                f"raw array {field_def.name!r} payload must be hexadecimal text"
            )
        try:
            payload = bytes.fromhex(payload_hex)
        except ValueError as exc:
            raise PackError(
                f"raw array {field_def.name!r} payload is not valid hexadecimal"
            ) from exc
        return RawArrayValue(
            count=count,
            payload=payload,
        )

    def _enum_type_for_field(self, field_def: FieldDef) -> str | None:
        for candidate in enum_type_candidates(
            type_name=field_def.original_type,
            serializable_to_fixed=getattr(self, "serializable_to_fixed", {}),
        ):
            if candidate in getattr(self, "enum_lookup", {}):
                return candidate
        return None

    @staticmethod
    def _prepare_object_ref(field_def: FieldDef, raw_value: Any) -> InstanceRef:
        """Require a null or a reference to an existing instance table slot."""

        if raw_value is None:
            return InstanceRef(index=0)
        if not isinstance(raw_value, dict) or raw_value.keys() != {"ref_instance_id"}:
            raise PackError(
                f"{field_def.name!r} requires null or a ref_instance_id object"
            )
        ref_id = raw_value["ref_instance_id"]
        if type(ref_id) is not int or not -(1 << 31) <= ref_id < 1 << 31:
            raise PackError(
                f"{field_def.name!r} ref_instance_id must be a signed 32-bit integer"
            )
        return InstanceRef(index=ref_id)

    def _prepare_struct_value(
        self, field_def: FieldDef, raw_value: Any, depth: int
    ) -> StructValue | bytes:
        """Prepare inline fields or an explicit raw value of a reliable size."""
        nested = struct_class(
            field=field_def,
            typedb=self.typedb,
        )
        if nested is None:
            return raw_payload(
                field=field_def,
                value=raw_value,
            )
        if not isinstance(raw_value, dict):
            raise PackError(f"Struct {field_def.name!r} expects object fields")
        keys = nested.fields_by_key.keys()
        if "raw" in raw_value and "raw" not in keys and not nested.numbered_fields:
            if not supports_raw_struct(
                cls=nested,
                typedb=self.typedb,
            ):
                raise PackError(
                    f"Struct {field_def.name!r} requires numbered subfields"
                )
            return raw_payload(
                field=field_def,
                value=raw_value,
            )
        if depth >= 4:
            raise PackError(f"Struct {field_def.name!r} exceeds the nesting limit")
        fields = self._prepare_fields(
            class_def=nested,
            raw_fields=raw_value,
            depth=depth + 1,
        )
        unknown = raw_value.keys() - keys
        if unknown:
            raise PackError(
                f"Struct {field_def.name!r} has unknown fields: {sorted(unknown)}"
            )
        return StructValue(
            class_def=nested,
            fields=fields,
            declared_size=raw_width(field=field_def) or 0,
        )

    def _default_value(self, field_def: FieldDef) -> Any:
        """Return a schema default only when the field has a known representation."""
        if field_def.is_array:
            return []
        if registered_native_struct_codec(field=field_def) is not None:
            return {"raw": "00" * field_def.size, "type": field_def.field_type}
        if field_def.field_type == "Struct":
            return {}
        codec = resolve_field_codec(
            field=field_def,
            enum_resolver=getattr(self, "_enum_storage_type_for_field", None),
        )
        if codec is None:
            raise PackError(
                f"{field_def.field_type} {field_def.name!r} requires a raw hex payload"
            )
        return codec.default_value()
