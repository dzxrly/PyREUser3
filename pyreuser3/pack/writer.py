"""Serialize planned RSZ instances into the binary .user.3 format.

The writer handles USR and RSZ headers, object and instance tables, field alignment,
strings, arrays, structs, enum values, and raw byte preservation.
"""

from __future__ import annotations

import math
import struct
import uuid
from dataclasses import replace
from typing import Any

from .container import RepackContainer
from .models import (
    BinaryWriter,
    ExternalUserdataSpec,
    InstanceRef,
    InstanceSpec,
    NativeStructValue,
    PackError,
    RawArrayValue,
    StructValue,
)
from .values import raw_payload
from ..core import align, enum_storage_type_from_size
from ..enum_codec import ENUM_LABEL_RE, normalize_integer_for_storage
from ..field_codecs import (
    FieldCodec,
    array_payload_layout,
    enum_type_candidates,
    raw_width,
    resolve_field_codec,
    struct_alignment,
    struct_class,
)
from ..native_structs import registered_native_struct_codec
from ..schema import FieldDef


class PackerWriterMixin:
    """Serialize planned instances, tables, headers, and field values into the binary .user.3
    layout.
    """

    def _build_binary(self, root_ids: list[int]) -> bytes:
        """Build binary.

        The method preserves RE Engine alignment, table offsets, and scalar encodings while
        writing the binary layout.

        Args:
            root_ids (list[int]): Collection of identifiers used for validation.

        Returns:
            bytes: Encoded binary data ready to write to disk.
        """
        container = getattr(self, "container", None)
        if not isinstance(container, RepackContainer):
            raise PackError("container metadata must be planned before binary writing")
        layout = container.usr_layout
        rsz_layout = container.rsz_layout
        if not layout.repack_supported:
            raise PackError(f"USR layout {layout.identifier} is read-only")
        if not rsz_layout.repack_supported:
            raise PackError(f"RSZ header layout {rsz_layout.identifier} is read-only")
        usr_resources = container.usr_resources
        usr_userdata = container.usr_userdata
        rsz_userdata = container.rsz_userdata
        rsz_version = container.rsz_version
        if not rsz_layout.supports_version(rsz_version):
            raise PackError(
                f"RSZ version {rsz_version} is not supported by header layout "
                f"{rsz_layout.identifier}"
            )
        rsz_reserved = container.rsz_reserved
        header_padding = container.usr_header_padding
        if len(header_padding) != layout.header_padding_size:
            raise PackError(
                f"layout {layout.identifier} requires {layout.header_padding_size} "
                f"header padding bytes, got {len(header_padding)}"
            )

        data_writer = BinaryWriter()
        for spec in self.instances[1:]:
            if spec is None:
                raise PackError("instance table contains an unexpected empty slot")
            if isinstance(spec, ExternalUserdataSpec):
                continue
            # Preserve instance numbering and reference identity; RSZ object links
            # depend on these indexes remaining stable.
            self._write_instance(data_writer, spec)

        writer = BinaryWriter()
        writer.write(b"\x00" * layout.semantic_header_size)
        writer.write(header_padding)
        writer.pad_to(layout.header_size)

        writer.align(layout.table_alignment)
        resource_info_tbl = writer.tell()
        resource_entry_offsets: list[int] = []
        for _item in usr_resources:
            resource_entry_offsets.append(writer.tell())
            writer.write(b"\x00" * layout.resource_entry_size)

        writer.align(layout.table_alignment)
        userdata_info_tbl = writer.tell()
        usr_userdata_entry_offsets: list[int] = []
        for _item in usr_userdata:
            usr_userdata_entry_offsets.append(writer.tell())
            writer.write(b"\x00" * layout.userdata_entry_size)

        resource_path_offsets: list[int] = []
        for item in usr_resources:
            resource_path_offsets.append(writer.tell())
            self._write_usr_path(writer, item.path, layout.path_encoding)
        usr_userdata_path_offsets: list[int] = []
        for item in usr_userdata:
            usr_userdata_path_offsets.append(writer.tell())
            self._write_usr_path(writer, item.path, layout.path_encoding)

        for entry_offset, item, path_offset in zip(
            resource_entry_offsets, usr_resources, resource_path_offsets
        ):
            self._patch_named_struct(
                writer,
                entry_offset,
                layout.resource_entry_struct,
                layout.resource_entry_fields,
                {"path_offset": path_offset, "reserved": item.reserved},
            )
        for entry_offset, item, path_offset in zip(
            usr_userdata_entry_offsets, usr_userdata, usr_userdata_path_offsets
        ):
            self._patch_named_struct(
                writer,
                entry_offset,
                layout.userdata_entry_struct,
                layout.userdata_entry_fields,
                {
                    "class_hash": item.class_hash,
                    "crc": item.crc,
                    "path_offset": path_offset,
                },
            )

        rsz_start = writer.tell()
        rsz_header_offset = writer.tell()
        writer.write(b"\x00" * rsz_layout.header_size)
        for root_id in root_ids:
            writer.write_struct("<i", root_id)
        instance_offset = writer.tell() - rsz_start

        null_entry_offset = writer.tell()
        writer.write(b"\x00" * rsz_layout.instance_entry_size)
        self._patch_named_struct(
            writer,
            null_entry_offset,
            rsz_layout.instance_entry_struct,
            rsz_layout.instance_entry_fields,
            {"type_hash": 0, "crc": 0, "reserved": 0},
        )
        for spec in self.instances[1:]:
            if spec is None:
                raise PackError("instance table contains an unexpected empty slot")
            crc = spec.crc if isinstance(spec, ExternalUserdataSpec) else spec.class_def.crc
            entry_offset = writer.tell()
            writer.write(b"\x00" * rsz_layout.instance_entry_size)
            self._patch_named_struct(
                writer,
                entry_offset,
                rsz_layout.instance_entry_struct,
                rsz_layout.instance_entry_fields,
                {"type_hash": spec.class_hash, "crc": crc, "reserved": 0},
            )

        if rsz_userdata:
            userdata_alignment = rsz_layout.userdata_alignment_rule
            self._align_from_base(
                writer,
                userdata_alignment.alignment,
                userdata_alignment.origin,
                rsz_start,
            )
            userdata_offset = writer.tell() - rsz_start
            if not userdata_alignment.is_aligned(userdata_offset, rsz_start):
                raise PackError(
                    "writer produced an RSZ userdata table that violates layout alignment"
                )
            rsz_userdata_entry_offsets: list[int] = []
            for _item in rsz_userdata:
                rsz_userdata_entry_offsets.append(writer.tell())
                writer.write(b"\x00" * rsz_layout.rsz_userdata_entry_size)
            rsz_userdata_path_offsets: list[int] = []
            for item in rsz_userdata:
                rsz_userdata_path_offsets.append(writer.tell() - rsz_start)
                self._write_usr_path(writer, item.path, layout.path_encoding)
            for entry_offset, item, path_offset in zip(
                rsz_userdata_entry_offsets,
                rsz_userdata,
                rsz_userdata_path_offsets,
            ):
                self._patch_named_struct(
                    writer,
                    entry_offset,
                    rsz_layout.rsz_userdata_entry_struct,
                    rsz_layout.rsz_userdata_entry_fields,
                    {
                        "instance_id": item.instance_id,
                        "type_hash": item.type_hash,
                        "path_offset": path_offset,
                    },
                )
        else:
            userdata_offset = -1

        data_alignment = rsz_layout.data_alignment_rule
        self._align_from_base(
            writer,
            data_alignment.alignment,
            data_alignment.origin,
            rsz_start,
        )
        data_offset = writer.tell() - rsz_start
        if not data_alignment.is_aligned(data_offset, rsz_start):
            raise PackError(
                "writer produced an RSZ data block that violates layout alignment"
            )
        if userdata_offset < 0:
            userdata_offset = data_offset
        writer.write(bytes(data_writer.data))

        self._patch_named_struct(
            writer,
            rsz_header_offset,
            rsz_layout.header_struct,
            rsz_layout.header_fields,
            {
                "magic": self.rsz_magic,
                "version": rsz_version,
                "object_count": len(root_ids),
                "instance_count": len(self.instances),
                "userdata_count": len(rsz_userdata),
                "reserved": rsz_reserved,
                "instance_offset": instance_offset,
                "data_offset": data_offset,
                "userdata_offset": userdata_offset,
            },
        )
        self._patch_named_struct(
            writer,
            0,
            layout.header_struct,
            layout.header_fields,
            {
                "signature": self.user_magic,
                "resource_count": len(usr_resources),
                "userdata_count": len(usr_userdata),
                "info_count": 0,
                "resource_info_tbl": resource_info_tbl,
                "userdata_info_tbl": userdata_info_tbl,
                "data_offset": rsz_start,
            },
        )
        return bytes(writer.data)

    @staticmethod
    def _patch_named_struct(
        writer: BinaryWriter,
        offset: int,
        fmt: str,
        fields: tuple[str, ...],
        values: dict[str, int],
    ) -> None:
        """Patch a declarative layout structure from its named values."""

        try:
            ordered = [values[field] for field in fields]
        except KeyError as exc:
            raise PackError(f"missing layout field value: {exc.args[0]}") from exc
        writer.patch_struct(offset, fmt, *ordered)

    @staticmethod
    def _write_usr_path(writer: BinaryWriter, path: str, encoding: str) -> None:
        if encoding != "utf-16-le-z":
            raise PackError(f"unsupported USR path encoding: {encoding}")
        writer.write(f"{path}\x00".encode("utf-16-le"))

    @staticmethod
    def _align_from_base(
        writer: BinaryWriter,
        alignment: int,
        base_kind: str,
        rsz_start: int,
    ) -> None:
        if base_kind == "file":
            writer.align(alignment)
            return
        if base_kind == "rsz":
            relative = writer.tell() - rsz_start
            writer.pad_to(rsz_start + align(relative, alignment))
            return
        raise PackError(f"unsupported alignment base: {base_kind}")

    def _write_instance(
        self, writer: BinaryWriter, spec: InstanceSpec | StructValue
    ) -> None:
        """Use the same alignment and JSON keys for top-level and nested fields."""
        for field_def in spec.class_def.fields:
            writer.align(alignment=4 if field_def.is_array else max(field_def.align, 1))
            self._write_field(
                writer=writer,
                field_def=field_def,
                value=spec.fields[field_def.json_key],
            )

    def _write_field(
        self, writer: BinaryWriter, field_def: FieldDef, value: Any
    ) -> None:
        """Write a scalar or an array with an aligned, bounded payload."""
        if not field_def.is_array:
            self._write_scalar(
                writer=writer,
                field_def=field_def,
                value=value,
            )
            return
        if isinstance(value, RawArrayValue):
            layout = array_payload_layout(
                field=field_def,
                codec=resolve_field_codec(
                    field=field_def,
                    enum_resolver=self._enum_storage_type_for_field,
                ),
                payload_start=writer.tell() + 4,
                count=value.count,
                typedb=getattr(self, "typedb", None),
            )
            if layout is None:
                raise PackError(f"raw array {field_def.name!r} is not fixed-width")
            padding, span = layout
            if len(value.payload) != span:
                raise PackError(
                    f"raw array {field_def.name!r} payload has "
                    f"{len(value.payload)} bytes, expected {span}"
                )
            writer.write_struct(
                "<I",
                value.count,
            )
            writer.write(raw=bytes(padding))
            writer.write(raw=value.payload)
            return
        if not isinstance(value, list):
            raise PackError(f"array {field_def.name!r} must be a list")
        writer.write_struct(
            "<I",
            len(value),
        )
        non_array = replace(
            field_def,
            is_array=False,
        )
        for item in value:
            writer.align(alignment=max(field_def.align, 1))
            self._write_scalar(
                writer=writer,
                field_def=non_array,
                value=item,
            )

    def _write_scalar(
        self, writer: BinaryWriter, field_def: FieldDef, value: Any
    ) -> None:
        """Write the resolved layout, or require an exact opaque payload."""
        if isinstance(value, NativeStructValue):
            native = registered_native_struct_codec(field=field_def)
            if native is None or value.type_name != native.il2cpp_type:
                raise PackError(
                    f"native structure payload type does not match field {field_def.name!r}"
                )
            if len(value.payload) != native.payload_size:
                raise PackError(
                    f"native structure {field_def.name!r} payload has "
                    f"{len(value.payload)} bytes, expected {native.payload_size}"
                )
            writer.write(raw=value.payload)
            return

        t = field_def.field_type
        label = f"{t} {field_def.name!r}"
        if t == "Struct":
            if not isinstance(value, StructValue) and not (
                isinstance(value, bytes) and len(value) == raw_width(field=field_def)
            ):
                raise PackError(
                    f"{label} requires a prepared structure or exact raw bytes"
                )
            if field_def.size > 1:
                nested = (
                    value.class_def
                    if isinstance(value, StructValue)
                    else struct_class(
                        field=field_def,
                        typedb=self.typedb,
                    )
                )
                writer.align(
                    alignment=struct_alignment(
                        field=field_def,
                        nested=nested,
                        typedb=self.typedb,
                    )
                )
            if isinstance(value, StructValue):
                start = writer.tell()
                self._write_instance(
                    writer=writer,
                    spec=value,
                )
                if value.declared_size:
                    if writer.tell() > start + value.declared_size:
                        raise PackError(f"{label} exceeds {value.declared_size} bytes")
                    writer.pad_to(target=start + value.declared_size)
            else:
                # Raw inline structures have already passed schema checks during planning.
                writer.write(raw=value)
            return

        codec = resolve_field_codec(
            field=field_def,
            enum_resolver=self._enum_storage_type_for_field,
        )
        if codec is None or (
            codec.kind in {"bool", "float", "vector"} and isinstance(value, dict)
        ):
            payload = raw_payload(
                field=field_def,
                value=value,
            )
            if (
                codec
                and codec.kind in {"float", "vector"}
                and all(math.isfinite(part) for part in codec.layout.unpack(payload))
            ):
                raise PackError(f"{label} raw bytes require a non-finite component")
            writer.write(raw=payload)
            return
        layout = codec.layout
        if codec.integer_type:
            number = self._coerce_integer_storage(
                value=value,
                field_def=field_def,
                storage_type=codec.integer_type,
            )
            writer.write(raw=layout.pack(number))
        elif codec.kind == "bool":
            if type(value) not in (bool, int) or value not in (0, 1):
                raise PackError(f"{label} expects a boolean, 0, 1, or exact raw bytes")
            writer.write(raw=layout.pack(value))
        elif codec.kind == "reference":
            if not isinstance(value, InstanceRef):
                raise PackError(f"{label} requires a prepared instance reference")
            try:
                writer.write(raw=layout.pack(value.index))
            except (OverflowError, struct.error) as exc:
                raise PackError(
                    f"{label} reference must fit a signed 32-bit integer"
                ) from exc
        elif codec.encoding:
            writer.align(alignment=4)
            if value is None:
                writer.write(raw=layout.pack(0))
                return
            if not isinstance(value, str):
                raise PackError(f"{label} expects a string or null")
            try:
                raw = (value + "\x00").encode(encoding=codec.encoding)
            except UnicodeEncodeError as exc:
                raise PackError(
                    f"{label} cannot be encoded as {codec.encoding}: {exc.reason}"
                ) from exc
            units = len(raw) // 2 if codec.encoding == "utf-16-le" else len(raw)
            writer.write(raw=layout.pack(units))
            writer.write(raw=raw)
        elif codec.kind == "guid":
            try:
                guid = uuid.UUID(hex=str(value))
            except ValueError as exc:
                raise PackError(f"{label} expects a GUID") from exc
            writer.write(raw=layout.pack(guid.bytes_le))
        elif codec.kind == "color":
            if (
                not isinstance(value, list)
                or len(value) != layout.size
                or not all(
                    type(channel) is int and 0 <= channel <= 255 for channel in value
                )
            ):
                raise PackError(f"{label} requires four RGBA integers in 0..255")
            writer.write(raw=layout.pack(*value))
        elif codec.kind in {"float", "vector"}:
            writer.write(
                raw=self._encode_float_field(
                    codec=codec,
                    field_def=field_def,
                    value=value,
                )
            )
        else:
            raise PackError(f"unsupported codec for {label}")

    @staticmethod
    def _encode_float_field(
        codec: FieldCodec, field_def: FieldDef, value: Any
    ) -> bytes:
        """Encode the full, finite component list declared by the binary layout."""
        layout = codec.layout
        count = layout.size // (8 if layout.format.endswith("d") else 4)
        label = f"{field_def.field_type} {field_def.name!r}"
        values = [value] if codec.kind == "float" else value
        if not isinstance(values, list) or len(values) != count:
            raise PackError(f"{label} requires {count} components")
        if any(type(component) not in (int, float) for component in values):
            raise PackError(f"{label} requires numeric components")
        if any(
            type(component) is float and not math.isfinite(component)
            for component in values
        ):
            raise PackError(f"{label} requires raw bytes for non-finite components")
        try:
            return layout.pack(*values)
        except (OverflowError, struct.error) as exc:
            raise PackError(f"{label} exceeds the storage range") from exc

    def _enum_type_candidates_for_field(self, field_def: FieldDef) -> list[str]:
        """Yield enum metadata candidates for one schema field."""
        return enum_type_candidates(
            type_name=field_def.original_type,
            serializable_to_fixed=getattr(self, "serializable_to_fixed", {}),
        )

    def _enum_storage_type_for_field(self, field_def: FieldDef) -> str | None:
        """Resolve enum storage type from il2cpp metadata or schema size."""
        for candidate in self._enum_type_candidates_for_field(field_def=field_def):
            storage_type = getattr(self, "enum_underlying_types", {}).get(candidate)
            if storage_type is not None:
                return storage_type
        return enum_storage_type_from_size(size=field_def.size)

    def _coerce_integer_storage(
        self, value: Any, field_def: FieldDef, storage_type: str
    ) -> int:
        """Accept canonical unsigned bits and, for signed storage, runtime values."""
        number = self._coerce_int(
            value=value,
            field_def=field_def,
        )
        bits = int(storage_type[1:])
        if storage_type.startswith("U"):
            if not 0 <= number < 1 << bits:
                raise PackError(
                    f"value {number} is outside the {storage_type} range for field {field_def.name}"
                )
            return number
        signed_minimum = -(1 << (bits - 1))
        unsigned_maximum = (1 << bits) - 1
        if number < signed_minimum or number > unsigned_maximum:
            raise PackError(
                f"value {number} is outside the signed or canonical unsigned "
                f"{storage_type} range for field {field_def.name}"
            )
        return normalize_integer_for_storage(
            value=number,
            storage_type=storage_type,
        )

    def _coerce_int(self, value: Any, field_def: FieldDef) -> int:
        """Coerce int.

        The method preserves RE Engine alignment, table offsets, and scalar encodings while
        writing the binary layout.

        Args:
            value (Any): Value to parse, normalize, compare, or serialize.
            field_def (FieldDef): Schema field definition for the value being parsed or written.

        Returns:
            int: Integer decoded from input data, metadata, or the command-line option being parsed.

        Raises:
            PackError: JSON input could not be represented safely as .user.3 binary data.
        """
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            text = value.strip()
            match = ENUM_LABEL_RE.match(text)
            if match:
                # Prefer the numeric value inside "[123] Name" labels when present
                # so enum text can round-trip to binary.
                return int(match.group(1))
            try:
                return int(text, 0)
            except ValueError:
                # Register enum values through the shared lookup tables so readable
                # labels and numeric packing stay reversible.
                enum_value = self._resolve_enum_member(text, field_def)
                if enum_value is not None:
                    return enum_value
        raise PackError(f"cannot convert {value!r} to int for field {field_def.name}")

    def _resolve_enum_member(self, text: str, field_def: FieldDef) -> int | None:
        """Resolve enum member.

        The method preserves RE Engine alignment, table offsets, and scalar encodings while
        writing the binary layout.

        Args:
            text (str): Text to normalize or parse.
            field_def (FieldDef): Schema field definition for the value being parsed or written.

        Returns:
            int | None: Resolved numeric value, or None when the source cannot be mapped.
        """
        for enum_type in self._enum_type_candidates_for_field(field_def):
            member_map = self.member_lookup.get(enum_type)
            if member_map and text in member_map:
                return member_map[text]
        return None
