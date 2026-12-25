import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pyreuser3.core import (
    BinaryReader,
    ParseError,
    RSZ_MAGIC,
    USR_MAGIC,
    enum_storage_type_from_size,
    read_len_c8,
    read_len_utf16,
)
from pyreuser3.export.fields import ExporterFieldParserMixin
from pyreuser3.pack.container import RepackContainer
from pyreuser3.pack.models import BinaryWriter, InstanceSpec, PackError
from pyreuser3.pack.plan import PackerPlanMixin
from pyreuser3.pack.writer import PackerWriterMixin
from pyreuser3.schema import ClassDef, FieldDef, TypeDB
from pyreuser3.usr_layouts import (
    DEFAULT_RSZ_HEADER_LAYOUT_ID,
    DEFAULT_USR_LAYOUT_ID,
    get_rsz_header_layout,
    get_usr_layout,
)


class EnumFieldParser(ExporterFieldParserMixin):
    def __init__(self, storage_type: str | None = None):
        self.storage_type = storage_type

    def _resolve_enum_storage_type(self, field: FieldDef) -> str | None:
        return self.storage_type or enum_storage_type_from_size(field.size)


class EnumFieldWriter(PackerWriterMixin):
    def __init__(self):
        self.enum_underlying_types = {"via.motion.AxisDirection": "U8"}
        self.member_lookup = {"via.motion.AxisDirection": {"Right": 2}}

    @staticmethod
    def _to_s32(value: int) -> int:
        u32 = value & 0xFFFFFFFF
        return u32 if u32 < 0x80000000 else u32 - 0x100000000


class EmptyBinaryWriter(PackerWriterMixin):
    def __init__(self):
        usr_layout = get_usr_layout(DEFAULT_USR_LAYOUT_ID)
        rsz_layout = get_rsz_header_layout(DEFAULT_RSZ_HEADER_LAYOUT_ID)
        if usr_layout is None or rsz_layout is None:
            raise RuntimeError("default test layouts are not registered")
        self.instances = [None]
        self.user_magic = USR_MAGIC
        self.rsz_magic = RSZ_MAGIC
        self.container = RepackContainer(
            usr_layout=usr_layout,
            rsz_layout=rsz_layout,
            usr_header_padding=b"\x00" * usr_layout.header_padding_size,
            usr_resources=(),
            usr_userdata=(),
            rsz_version=16,
            rsz_reserved=0,
            rsz_userdata=(),
        )


class PlanDefaults(PackerPlanMixin):
    pass


class EnumBinaryTests(unittest.TestCase):
    def test_build_binary_requires_validated_container_metadata(self):
        writer_mixin = EmptyBinaryWriter()
        writer_mixin.container = None

        with self.assertRaisesRegex(PackError, "container metadata must be planned"):
            writer_mixin._build_binary([])

    def test_build_binary_uses_shared_alignment_helper(self):
        writer_mixin = EmptyBinaryWriter()

        data = writer_mixin._build_binary([])

        self.assertEqual(data[:4], USR_MAGIC.to_bytes(4, "little"))
        self.assertEqual(data[0x30:0x34], RSZ_MAGIC.to_bytes(4, "little"))

    def test_enum_reader_uses_schema_size_fallback(self):
        parser = EnumFieldParser()
        reader = BinaryReader(b"\x02abcdef")
        field = FieldDef(
            name="v2_LegDirection",
            field_type="Enum",
            original_type="via.motion.AxisDirection",
            size=1,
            align=1,
            is_array=False,
        )

        self.assertEqual(parser._parse_field_value(reader, field), 2)
        self.assertEqual(reader.tell(), 1)

    def test_enum_reader_uses_il2cpp_underlying_type(self):
        parser = EnumFieldParser("U8")
        reader = BinaryReader(b"\x02\x00\x00\x00")
        field = FieldDef(
            name="v2_LegDirection",
            field_type="Enum",
            original_type="via.motion.AxisDirection",
            size=4,
            align=4,
            is_array=False,
        )

        self.assertEqual(parser._parse_field_value(reader, field), 2)
        self.assertEqual(reader.tell(), 1)

    def test_enum_writer_uses_il2cpp_underlying_type_for_labels(self):
        writer_mixin = EnumFieldWriter()
        writer = BinaryWriter()
        field = FieldDef(
            name="v2_LegDirection",
            field_type="Enum",
            original_type="via.motion.AxisDirection",
            size=1,
            align=1,
            is_array=False,
        )

        writer_mixin._write_scalar(writer, field, "Right")
        self.assertEqual(bytes(writer.data), b"\x02")

    def test_erased_generic_enum_field_accepts_numeric_label(self):
        writer_mixin = EnumFieldWriter()
        writer = BinaryWriter()
        field = FieldDef(
            name="_Value",
            field_type="S32",
            original_type="System.Int32",
            size=4,
            align=4,
            is_array=False,
        )

        writer_mixin._write_scalar(writer, field, "[2] Right")

        self.assertEqual(bytes(writer.data), b"\x02\x00\x00\x00")

    def test_erased_fixed_field_accepts_unsigned_numeric_label(self):
        writer_mixin = EnumFieldWriter()
        writer = BinaryWriter()
        field = FieldDef(
            name="_StageID_Fixed",
            field_type="S32",
            original_type="System.Int32",
            size=4,
            align=4,
            is_array=False,
        )

        writer_mixin._write_scalar(writer, field, "[3068809728] ST101")

        self.assertEqual(bytes(writer.data), bytes.fromhex("00 52 ea b6"))

    def test_erased_fixed_field_accepts_signed_runtime_label(self):
        writer_mixin = EnumFieldWriter()
        writer = BinaryWriter()
        field = FieldDef(
            name="_StageID_Fixed",
            field_type="S32",
            original_type="System.Int32",
            size=4,
            align=4,
            is_array=False,
        )

        writer_mixin._write_scalar(writer, field, "[-1226157568] ST101")

        self.assertEqual(bytes(writer.data), bytes.fromhex("00 52 ea b6"))

    def test_erased_fixed_fields_accept_runtime_and_canonical_signed_widths(self):
        writer_mixin = EnumFieldWriter()
        cases = (
            ("S8", "System.SByte", 1, "[255] MinusOne"),
            ("S16", "System.Int16", 2, "[65535] MinusOne"),
            ("S32", "System.Int32", 4, "[4294967295] MinusOne"),
            (
                "S64",
                "System.Int64",
                8,
                "[18446744073709551615] MinusOne",
            ),
        )

        for field_type, original_type, size, unsigned_label in cases:
            with self.subTest(field_type=field_type):
                field = FieldDef(
                    name="_Value_Fixed",
                    field_type=field_type,
                    original_type=original_type,
                    size=size,
                    align=size,
                    is_array=False,
                )

                for label in ("[-1] MinusOne", unsigned_label):
                    writer = BinaryWriter()

                    writer_mixin._write_scalar(writer, field, label)

                    self.assertEqual(bytes(writer.data), b"\xff" * size)

    def test_signed_field_rejects_values_outside_both_numeric_domains(self):
        writer_mixin = EnumFieldWriter()
        field = FieldDef(
            name="_Value_Fixed",
            field_type="S8",
            original_type="System.SByte",
            size=1,
            align=1,
            is_array=False,
        )

        with self.assertRaisesRegex(PackError, "outside .* S8 range"):
            writer_mixin._write_scalar(BinaryWriter(), field, "[256] Invalid")

    def test_string_arrays_preserve_empty_encodings_and_text_through_json(self):
        text = "0123456789ABCDEF0123456789ABCDEF"
        for field_type in ("String", "Resource", "RuntimeType"):
            with self.subTest(field_type=field_type):
                encoding = (
                    "utf-16-le" if field_type in ("String", "Resource") else "utf-8"
                )
                # Null, empty, a string ending in NUL, then compact hexadecimal text.
                payload = bytes.fromhex(
                    "04000000 00000000 01000000 00000000 03000000"
                ) + "A\x00\x00".encode(encoding=encoding)
                payload += bytes(-len(payload) % 4) + bytes.fromhex("21000000")
                payload += (text + "\x00").encode(encoding=encoding)
                field = FieldDef(
                    name="paths",
                    field_type=field_type,
                    original_type="",
                    size=4,
                    align=4,
                    is_array=True,
                )
                parser = EnumFieldParser()
                readable = parser._parse_field_value(
                    reader=BinaryReader(data=payload),
                    field=field,
                )
                self.assertEqual(
                    first=readable,
                    second=["", "", "A\x00", text],
                )

                parser.json_format = "repack"
                values = parser._parse_field_value(
                    reader=BinaryReader(data=payload),
                    field=field,
                )
                self.assertEqual(
                    first=values,
                    second=[None, "", "A\x00", text],
                )
                prepared = PlanDefaults()._prepare_field_value(
                    field_def=field,
                    raw_value=json.loads(s=json.dumps(obj=values)),
                )
                writer = BinaryWriter()
                EnumFieldWriter()._write_field(
                    writer=writer,
                    field_def=field,
                    value=prepared,
                )
                self.assertEqual(
                    first=writer.data,
                    second=payload,
                )

    def test_raw_array_excludes_leading_padding_and_realigns_after_a_string_edit(self):
        label = FieldDef(
            name="label",
            field_type="String",
            original_type="",
            size=4,
            align=4,
            is_array=False,
        )
        values = FieldDef(
            name="values",
            field_type="F64",
            original_type="",
            size=8,
            align=8,
            is_array=True,
        )
        # Include the string and the array count. Only "A" needs a 4-byte gap.
        header_a = bytes.fromhex("02000000 41000000 03000000")
        header_abc = bytes.fromhex("04000000 41004200 43000000 03000000")
        items = bytes(range(24))
        parser = EnumFieldParser()
        packer = EnumFieldWriter()
        for before, after, expected in (
            (header_a + bytes(4) + items, "ABC", header_abc + items),
            (header_abc + items, "A", header_a + bytes(4) + items),
        ):
            reader = BinaryReader(data=before)
            parser._parse_field_value(
                reader=reader,
                field=label,
            )
            with patch(
                target="pyreuser3.export.fields.LARGE_ARRAY_RAW_THRESHOLD",
                new=2,
            ):
                raw = parser._parse_field_value(
                    reader=reader,
                    field=values,
                )
            self.assertEqual(
                first=raw,
                second={"_raw_array_count": 3, "_raw_array_hex": items.hex()},
            )
            writer = BinaryWriter()
            packer._write_field(
                writer=writer,
                field_def=label,
                value=after,
            )
            packer._write_field(
                writer=writer,
                field_def=values,
                value=PlanDefaults()._prepare_field_value(
                    field_def=values,
                    raw_value=raw,
                ),
            )
            self.assertEqual(
                first=writer.data,
                second=expected,
            )

    def test_string_readers_reject_truncation_and_invalid_encoding(self):
        for read, invalid in (
            (read_len_c8, b"\xff"),
            (read_len_utf16, b"\x00\xd8"),
        ):
            for payload in (b"", invalid, b"A" * len(invalid)):
                with (
                    self.subTest(reader=read, payload=payload),
                    self.assertRaises(
                        expected_exception=ParseError,
                    ),
                ):
                    read(reader=BinaryReader(data=b"\x01\x00\x00\x00" + payload))

    def test_opaque_layouts_and_noncanonical_bool_keep_exact_bytes(self):
        parser = EnumFieldParser()
        packer = EnumFieldWriter()
        for name, payload in (
            ("Bool", b"\xff"),
            ("C8", b"A"),
            ("C8", bytes.fromhex("04000000")),
            ("C16", b"A\x00"),
            ("Uri", b"abcd"),
            ("Vec3", b"abcde"),
            ("Enum", b"abc"),
            ("Data", b"abcd"),
            ("Unknown", b"abc"),
        ):
            with self.subTest(field_type=name):
                field = FieldDef(
                    name="value",
                    field_type=name,
                    original_type="",
                    size=len(payload),
                    align=4 if len(payload) == 4 else 1,
                    is_array=False,
                )
                reader = BinaryReader(data=payload + b"tail")
                value = parser._parse_scalar(
                    reader=reader,
                    field=field,
                )
                self.assertEqual(
                    first=reader.tell(),
                    second=len(payload),
                )
                self.assertEqual(
                    first=value,
                    second={"raw": payload.hex(), "type": name},
                )
                writer = BinaryWriter()
                packer._write_scalar(
                    writer=writer,
                    field_def=field,
                    value=value,
                )
                self.assertEqual(
                    first=writer.data,
                    second=payload,
                )
                with self.assertRaises(expected_exception=ParseError):
                    parser._parse_scalar(
                        reader=BinaryReader(data=payload[:-1]),
                        field=field,
                    )
                for invalid in ("false", {"raw": ""}, {"raw": payload.hex() + "00"}):
                    with self.assertRaises(expected_exception=PackError):
                        packer._write_scalar(
                            writer=BinaryWriter(),
                            field_def=field,
                            value=invalid,
                        )

    def test_nested_struct_starts_at_its_first_leaf_alignment(self):
        tag = FieldDef(
            name="tag",
            field_type="U8",
            original_type="",
            size=1,
            align=1,
            is_array=False,
        )
        outer = FieldDef(
            name="outer",
            field_type="Struct",
            original_type="Outer",
            size=8,
            align=1,
            is_array=False,
        )
        inner = FieldDef(
            name="inner",
            field_type="Struct",
            original_type="Inner",
            size=8,
            align=1,
            is_array=False,
        )
        value = FieldDef(
            name="value",
            field_type="U64",
            original_type="",
            size=8,
            align=8,
            is_array=False,
        )
        root = ClassDef(
            name="Root",
            crc=0,
            fields=[tag, outer],
        )
        typedb = TypeDB(
            classes={
                1: root,
                2: ClassDef(
                    name="Outer",
                    crc=0,
                    fields=[inner],
                ),
                3: ClassDef(
                    name="Inner",
                    crc=0,
                    fields=[value],
                ),
            }
        )
        parser = EnumFieldParser()
        plan = PlanDefaults()
        packer = EnumFieldWriter()
        parser.typedb = plan.typedb = packer.typedb = typedb
        payload = bytes.fromhex("01 00000000000000 0200000000000000")
        fields = parser._parse_instance(
            reader=BinaryReader(data=payload),
            class_hash=1,
        )["fields"]
        self.assertEqual(
            first=fields,
            second={"tag": 1, "outer": {"inner": {"value": 2}}},
        )
        self.assertEqual(
            first=parser._estimate_min_instance_size(cls=root),
            second=len(payload),
        )
        writer = BinaryWriter()
        packer._write_instance(
            writer=writer,
            spec=InstanceSpec(
                class_hash=1,
                class_def=root,
                fields=plan._prepare_fields(
                    class_def=root,
                    raw_fields=fields,
                ),
            ),
        )
        self.assertEqual(
            first=writer.data,
            second=payload,
        )

    def test_empty_struct_array_cannot_use_placeholder_as_a_width(self):
        typedb = TypeDB(
            classes={
                1: ClassDef(
                    name="Empty",
                    crc=0,
                    fields=[],
                )
            }
        )
        field = FieldDef(
            name="items",
            field_type="Struct",
            original_type="Empty",
            size=1,
            align=1,
            is_array=True,
        )
        parser = EnumFieldParser()
        parser.typedb = typedb
        plan = PlanDefaults()
        plan.typedb = typedb
        self.assertEqual(
            first=parser._parse_field_value(
                reader=BinaryReader(data=bytes(4)),
                field=field,
            ),
            second=[],
        )
        with self.assertRaises(expected_exception=ParseError):
            parser._parse_field_value(
                reader=BinaryReader(data=bytes.fromhex("01000000 ff")),
                field=field,
            )
        with self.assertRaises(expected_exception=PackError):
            plan._prepare_field_value(
                field_def=field,
                raw_value=[{"raw": "ff"}],
            )

    def test_runtime_type_reader_uses_length_prefixed_utf8(self):
        parser = EnumFieldParser()
        reader = BinaryReader(b"\x04\x00\x00\x00abc\x00tail")
        field = FieldDef(
            name="_OrderType",
            field_type="RuntimeType",
            original_type="System.Type",
            size=4,
            align=4,
            is_array=False,
        )

        self.assertEqual(parser._parse_field_value(reader, field), "abc")
        self.assertEqual(reader.tell(), 8)

    def test_runtime_type_writer_uses_length_prefixed_utf8(self):
        writer_mixin = EnumFieldWriter()
        writer = BinaryWriter()
        field = FieldDef(
            name="_OrderType",
            field_type="RuntimeType",
            original_type="System.Type",
            size=4,
            align=4,
            is_array=False,
        )

        writer_mixin._write_scalar(writer, field, "abc")

        self.assertEqual(bytes(writer.data), b"\x04\x00\x00\x00abc\x00")

    def test_runtime_type_default_is_null(self):
        field = FieldDef(
            name="_OrderType",
            field_type="RuntimeType",
            original_type="System.Type",
            size=4,
            align=4,
            is_array=False,
        )

        self.assertIsNone(PlanDefaults()._default_value(field_def=field))

    def test_typedb_selects_btable_order_list_crc_variant(self):
        schema = {
            "d081f6c1": {
                "crc": "15afce2d",
                "name": "ace.btable.user_data.BTableOrderList",
                "fields": [
                    {
                        "name": "_OperatorFactories",
                        "type": "Object",
                        "original_type": "ace.btable.cOperatorFactory",
                        "size": 4,
                        "align": 4,
                        "array": True,
                    },
                    {
                        "name": "_CommandFactories",
                        "type": "Object",
                        "original_type": "ace.btable.cCommandFactory",
                        "size": 4,
                        "align": 4,
                        "array": True,
                    },
                    {
                        "name": "_OperatorHashList",
                        "type": "U64",
                        "original_type": "System.UInt64",
                        "size": 8,
                        "align": 8,
                        "array": True,
                    },
                    {
                        "name": "_CommandHashList",
                        "type": "U64",
                        "original_type": "System.UInt64",
                        "size": 8,
                        "align": 8,
                        "array": True,
                    },
                ],
            }
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            schema_path = Path(tmpdir) / "schema.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")

            typedb = TypeDB.load(schema_path)

        current = typedb.get_class(0xD081F6C1, 0x15AFCE2D)
        legacy = typedb.get_class(0xD081F6C1, 0x6C85037C)
        resolved = typedb.get_class_for_fields(
            "ace.btable.user_data.BTableOrderList",
            field_names={"_OperatorFactories", "_CommandFactories"},
        )
        crc_alias = typedb.get_class_for_fields(
            "ace.btable.user_data.BTableOrderList",
            field_names={
                "_OperatorFactories",
                "_CommandFactories",
                "_OperatorHashList",
                "_CommandHashList",
            },
            crc=0x12345678,
        )

        self.assertIsNotNone(current)
        self.assertEqual(len(current.fields), 4)
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy.crc, 0x6C85037C)
        self.assertEqual([field.name for field in legacy.fields], [
            "_OperatorFactories",
            "_CommandFactories",
        ])
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved[1].crc, 0x6C85037C)
        self.assertIsNotNone(crc_alias)
        self.assertEqual(crc_alias[1].crc, 0x12345678)
        self.assertEqual(len(crc_alias[1].fields), 4)


if __name__ == "__main__":
    unittest.main()
