import copy
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

from pyreuser3.core import BinaryReader
from pyreuser3.export.enums import ExporterEnumSourceMixin
from pyreuser3.export.fields import ExporterFieldParserMixin
from pyreuser3.native_structs import (
    NATIVE_STRUCT_CODECS,
    collect_validated_native_struct_layout,
    encode_native_struct,
    normalize_native_struct_layouts,
)
from pyreuser3.pack.models import BinaryWriter, NativeStructValue, PackError
from pyreuser3.pack.values import PackerValueMixin
from pyreuser3.pack.writer import PackerWriterMixin
from pyreuser3.schema import FieldDef


def make_il2cpp_entry(codec, *, include_flags=True):
    fields = {
        member.name: {
            "type": member.type_name,
            "offset_from_fieldptr": f"0x{member.offset:x}",
        }
        for member in codec.layout_members
    }
    fields["Zero"] = {
        "type": codec.il2cpp_type,
        "offset_from_fieldptr": "0x0",
    }
    entry = {
        "parent": "System.ValueType",
        "size": f"{codec.boxed_size:x}",
        "fields": fields,
    }
    if include_flags:
        entry["flags"] = "Public | SequentialLayout | Sealed"
        for name, field in fields.items():
            field["flags"] = "Public | Static" if name == "Zero" else "Public"
    return entry


def validated_layouts():
    result = {}
    for codec in NATIVE_STRUCT_CODECS:
        item = collect_validated_native_struct_layout(
            codec.il2cpp_type, make_il2cpp_entry(codec)
        )
        if item is None:
            raise AssertionError(f"test fixture did not validate: {codec.codec_id}")
        type_name, descriptor = item
        result[type_name] = descriptor
    return result


def make_field(codec, *, is_array=False):
    return FieldDef(
        name="value",
        field_type=codec.schema_types[0],
        original_type=codec.il2cpp_type,
        size=codec.payload_size,
        align=16 if codec.il2cpp_type in {"via.Sphere", "via.KeyFrame"} else 4,
        is_array=is_array,
    )


class NativeStructHarness(
    ExporterFieldParserMixin, PackerValueMixin, PackerWriterMixin
):
    def __init__(self, layouts=None):
        self.native_struct_layouts = layouts or {}
        self.enum_lookup = {}
        self.member_lookup = {}
        self.enum_flags = set()

    def pack_json_field(self, field, value):
        prepared = self._prepare_field_value(
            field_def=field,
            raw_value=json.loads(s=json.dumps(obj=value)),
        )
        writer = BinaryWriter()
        self._write_field(
            writer=writer,
            field_def=field,
            value=prepared,
        )
        return writer.data


class NativeStructTests(unittest.TestCase):
    def test_registry_validates_all_layouts_with_or_without_flags(self):
        for codec in NATIVE_STRUCT_CODECS:
            with self.subTest(codec=codec.codec_id, flags="present"):
                item = collect_validated_native_struct_layout(
                    codec.il2cpp_type, make_il2cpp_entry(codec)
                )
                self.assertEqual(item, (codec.il2cpp_type, codec.descriptor()))
            with self.subTest(codec=codec.codec_id, flags="omitted"):
                item = collect_validated_native_struct_layout(
                    codec.il2cpp_type,
                    make_il2cpp_entry(codec, include_flags=False),
                )
                self.assertEqual(item, (codec.il2cpp_type, codec.descriptor()))

    def test_layout_validation_fails_closed_on_every_binary_contract(self):
        codec = NATIVE_STRUCT_CODECS[0]
        mutations = {}

        wrong_parent = make_il2cpp_entry(codec)
        wrong_parent["parent"] = "System.Object"
        mutations["parent"] = wrong_parent

        wrong_flags = make_il2cpp_entry(codec)
        wrong_flags["flags"] = "Public | AutoLayout"
        mutations["layout flags"] = wrong_flags

        wrong_size = make_il2cpp_entry(codec)
        wrong_size["size"] = "20"
        mutations["boxed size"] = wrong_size

        wrong_type = make_il2cpp_entry(codec)
        wrong_type["fields"]["x"]["type"] = "System.UInt32"
        mutations["member type"] = wrong_type

        wrong_offset = make_il2cpp_entry(codec)
        wrong_offset["fields"]["y"]["offset_from_fieldptr"] = "0x8"
        mutations["member offset"] = wrong_offset

        unexpected_field = make_il2cpp_entry(codec)
        unexpected_field["fields"]["z"] = {
            "type": "System.Int32",
            "offset_from_fieldptr": "0x8",
            "flags": "Public",
        }
        mutations["unexpected instance member"] = unexpected_field

        for label, entry in mutations.items():
            with self.subTest(contract=label):
                self.assertIsNone(
                    collect_validated_native_struct_layout(codec.il2cpp_type, entry)
                )

    def test_int3_box_padding_never_changes_the_file_payload(self):
        codec = next(c for c in NATIVE_STRUCT_CODECS if c.il2cpp_type == "via.Int3")
        field = make_field(codec=codec)
        entry = make_il2cpp_entry(codec=codec)
        payload = bytes.fromhex("ffffffff 02000000 03000000")
        for size in (0x1C, 0x20):
            with self.subTest(size=size):
                entry["size"] = f"{size:x}"
                name, descriptor = collect_validated_native_struct_layout(
                    class_name=codec.il2cpp_type,
                    obj=entry,
                )
                layouts = normalize_native_struct_layouts(raw={name: descriptor})
                self.assertEqual(
                    first=layouts[name]["boxed_size"],
                    second=size,
                )
                harness = NativeStructHarness(layouts=layouts)
                value = harness._parse_scalar(
                    reader=BinaryReader(data=payload),
                    field=field,
                )
                self.assertEqual(
                    first=value,
                    second={"x": -1, "y": 2, "z": 3},
                )
                self.assertEqual(
                    first=harness.pack_json_field(
                        field=field,
                        value=value,
                    ),
                    second=payload,
                )

    def test_invalid_int3_box_size_falls_back_to_raw(self):
        codec = next(c for c in NATIVE_STRUCT_CODECS if c.il2cpp_type == "via.Int3")
        name = codec.il2cpp_type
        field = make_field(codec=codec)
        entry = make_il2cpp_entry(codec=codec)
        entry["size"] = "1e"
        self.assertIsNone(
            obj=collect_validated_native_struct_layout(
                class_name=codec.il2cpp_type,
                obj=entry,
            )
        )
        descriptor = codec.descriptor()
        descriptor["boxed_size"] = 0x1E
        self.assertFalse(expr=normalize_native_struct_layouts(raw={name: descriptor}))
        payload = bytes.fromhex("ffffffff 02000000 03000000")
        raw = NativeStructHarness(layouts={name: descriptor})._parse_scalar(
            reader=BinaryReader(data=payload),
            field=field,
        )
        self.assertEqual(
            first=raw,
            second={"raw": payload.hex(), "type": "Int3"},
        )
        self.assertEqual(
            first=NativeStructHarness().pack_json_field(
                field=field,
                value=raw,
            ),
            second=payload,
        )

    def test_normalizer_rejects_tampered_cached_descriptors(self):
        layouts = validated_layouts()
        tampered = copy.deepcopy(layouts)
        first_type = NATIVE_STRUCT_CODECS[0].il2cpp_type
        tampered[first_type]["payload_size"] = 16

        normalized = normalize_native_struct_layouts(tampered)

        self.assertNotIn(first_type, normalized)
        self.assertEqual(len(normalized), len(NATIVE_STRUCT_CODECS) - 1)

    def test_single_stream_metadata_pass_collects_native_layouts(self):
        codec = NATIVE_STRUCT_CODECS[0]
        dump = {codec.il2cpp_type: make_il2cpp_entry(codec)}
        with tempfile.TemporaryDirectory() as temp_dir:
            dump_path = Path(temp_dir) / "il2cpp_dump.json"
            dump_path.write_text(json.dumps(dump), encoding="utf-8")

            enums, context = ExporterEnumSourceMixin.export_il2cpp_metadata_from_path(
                dump_path
            )

        self.assertEqual(enums, {})
        self.assertEqual(
            context["native_struct_layouts"],
            {codec.il2cpp_type: codec.descriptor()},
        )

    def test_scalar_decode_and_encode_are_symmetric_for_every_codec(self):
        values = {
            "via.Int2": ({"x": -7, "y": 42}, struct.pack("<ii", -7, 42)),
            "via.Uint2": (
                {"x": 7, "y": 4_000_000_000},
                struct.pack("<II", 7, 4_000_000_000),
            ),
            "via.Int3": (
                {"x": -1, "y": 2, "z": -3},
                bytes.fromhex("ffffffff 02000000 fdffffff"),
            ),
            "via.Uint3": (
                {"x": 1, "y": 2, "z": 0xFFFFFFFF},
                bytes.fromhex("01000000 02000000 ffffffff"),
            ),
            "via.Int4": (
                {"x": 1, "y": -2, "z": 3, "w": -4},
                bytes.fromhex("01000000 feffffff 03000000 fcffffff"),
            ),
            "via.Uint4": (
                {"x": 1, "y": 2, "z": 3, "w": 0x80000000},
                bytes.fromhex("01000000 02000000 03000000 00000080"),
            ),
            "via.Range": (
                {"s": -1.5, "r": 3.25},
                struct.pack("<ff", -1.5, 3.25),
            ),
            "via.RangeI": ({"s": -10, "r": 20}, struct.pack("<ii", -10, 20)),
            "via.Sphere": (
                {"pos": [1.0, -2.0, 3.5], "r": 4.25},
                struct.pack("<ffff", 1.0, -2.0, 3.5, 4.25),
            ),
            "via.KeyFrame": (
                {
                    "Value": 1.25,
                    "CurveType": -9,
                    "Time": 0.5,
                    "InNormalY": 1.0,
                    "InNormalX": -2.0,
                    "OutNormalY": 3.0,
                    "OutNormalX": -4.0,
                },
                bytes.fromhex("0000a03f f7ff 0038 003c 00c0 0042 00c4"),
            ),
        }
        layouts = validated_layouts()
        harness = NativeStructHarness(layouts)

        for codec in NATIVE_STRUCT_CODECS:
            value, expected_payload = values[codec.il2cpp_type]
            field = make_field(codec)
            with self.subTest(codec=codec.codec_id, operation="decode"):
                decoded = harness._parse_scalar(BinaryReader(expected_payload), field)
                self.assertEqual(decoded, value)
            with self.subTest(codec=codec.codec_id, operation="encode"):
                prepared = harness._prepare_field_value(field, value)
                self.assertIsInstance(prepared, NativeStructValue)
                writer = BinaryWriter()
                harness._write_scalar(writer, field, prepared)
                self.assertEqual(bytes(writer.data), expected_payload)
                self.assertEqual(encode_native_struct(codec, decoded), expected_payload)

    def test_scalar_falls_back_to_raw_without_a_validated_layout(self):
        codec = NATIVE_STRUCT_CODECS[0]
        field = make_field(codec)
        payload = struct.pack("<ii", -1, 2)

        value = NativeStructHarness()._parse_scalar(BinaryReader(payload), field)

        self.assertEqual(value, {"raw": payload.hex(), "type": "Int2"})

    def test_schema_signature_mismatch_falls_back_to_raw(self):
        codec = NATIVE_STRUCT_CODECS[0]
        layouts = validated_layouts()
        cases = (
            FieldDef("value", "Data", codec.il2cpp_type, 8, 4, False),
            FieldDef("value", "Int2", "app.NotInt2", 8, 4, False),
            FieldDef("value", "Int2", codec.il2cpp_type, 4, 4, False),
            FieldDef(
                name="value",
                field_type="Int3",
                original_type="via.Int3",
                size=16,
                align=4,
                is_array=False,
            ),
            FieldDef(
                name="value",
                field_type="Uint4",
                original_type="via.Uint4",
                size=16,
                align=16,
                is_array=False,
            ),
        )
        for field in cases:
            payload = bytes(range(field.size))
            with self.subTest(field=field):
                value = NativeStructHarness(layouts)._parse_scalar(
                    BinaryReader(payload), field
                )
                self.assertEqual(
                    value, {"raw": payload.hex(), "type": field.field_type}
                )

    def test_non_finite_float_falls_back_to_lossless_raw(self):
        codec = next(c for c in NATIVE_STRUCT_CODECS if c.il2cpp_type == "via.Range")
        field = make_field(codec)
        payload = struct.pack("<ff", math.nan, 1.0)

        value = NativeStructHarness(validated_layouts())._parse_scalar(
            BinaryReader(payload), field
        )

        self.assertEqual(value, {"raw": payload.hex(), "type": "Range"})

    def test_raw_scalar_json_packs_without_validated_metadata(self):
        codec = NATIVE_STRUCT_CODECS[0]
        field = make_field(codec)
        payload = struct.pack("<ii", 12, -9)
        harness = NativeStructHarness()

        prepared = harness._prepare_field_value(
            field, {"raw": payload.hex(), "type": field.field_type}
        )
        writer = BinaryWriter()
        harness._write_scalar(writer, field, prepared)

        self.assertEqual(bytes(writer.data), payload)

    def test_structured_json_requires_a_validated_layout(self):
        codec = NATIVE_STRUCT_CODECS[0]
        field = make_field(codec)

        with self.assertRaisesRegex(PackError, "active il2cpp dump did not validate"):
            NativeStructHarness()._prepare_field_value(field, {"x": 1, "y": 2})

    def test_malformed_structured_or_raw_json_is_rejected(self):
        uint_codec = next(
            c for c in NATIVE_STRUCT_CODECS if c.il2cpp_type == "via.Uint2"
        )
        field = make_field(uint_codec)
        harness = NativeStructHarness(validated_layouts())

        invalid_values = (
            {"x": 1},
            {"x": 1, "y": -1},
            {"x": True, "y": 1},
            {"raw": "00"},
            {"raw": "not hex"},
        )
        for value in invalid_values:
            with self.subTest(value=value), self.assertRaises(PackError):
                harness._prepare_field_value(field, value)

    def test_position_array_preserves_double_precision_and_raw_items(self):
        field = FieldDef(
            name="_Positions",
            field_type="Position",
            original_type="via.Position",
            size=24,
            align=8,
            is_array=True,
        )
        harness = NativeStructHarness()
        finite = bytes.fromhex("010000000000f03f 0000000000000080 00000000000004c0")
        nonfinite = bytes.fromhex("010000000000f07f") + finite[8:]
        payload = bytes.fromhex("02000000 00000000") + finite + nonfinite
        positions = harness._parse_field_value(
            reader=BinaryReader(data=payload),
            field=field,
        )
        self.assertEqual(
            first=positions,
            second=[
                [1.0000000000000002, -0.0, -2.5],
                {"raw": nonfinite.hex(), "type": "Position"},
            ],
        )
        self.assertEqual(
            first=harness.pack_json_field(
                field=field,
                value=positions,
            ),
            second=payload,
        )

    def test_float_fields_require_complete_finite_components(self):
        harness = NativeStructHarness()
        for field_type, size, value in (
            ("Position", 24, [0.0] * 6),
            ("Position", 24, [1.0, math.inf, 2.0]),
            ("Vec2", 16, [1.0, 2.0]),
            ("Vec3", 16, [1.0, 2.0, 3.0]),
            ("F32", 4, math.nan),
            ("F64", 8, -math.inf),
        ):
            field = FieldDef(
                name="value",
                field_type=field_type,
                original_type="",
                size=size,
                align=8 if size == 24 else size,
                is_array=False,
            )
            with (
                self.subTest(
                    field_type=field_type,
                    value=value,
                ),
                self.assertRaises(expected_exception=PackError),
            ):
                harness.pack_json_field(
                    field=field,
                    value=value,
                )

    def test_float_scalars_and_vector_padding_preserve_original_bits(self):
        harness = NativeStructHarness()
        for field_type, raw, expected in (
            ("F32", "00000080", -0.0),
            ("F64", "0000000000000080", -0.0),
            ("F32", "0100807f", None),
            ("F64", "000000000000f0ff", None),
            ("Vec3", "0000803f 00000040 00004040 00008040", [1.0, 2.0, 3.0, 4.0]),
            ("Vec3", "0000803f 00000040 00004040 0100807f", None),
        ):
            with self.subTest(field_type=field_type, raw=raw):
                payload = bytes.fromhex(raw)
                field = FieldDef(
                    name="value",
                    field_type=field_type,
                    original_type="",
                    size=len(payload),
                    align=len(payload),
                    is_array=False,
                )
                value = harness._parse_scalar(
                    reader=BinaryReader(data=payload),
                    field=field,
                )
                self.assertEqual(
                    first=value,
                    second=(
                        {"raw": payload.hex(), "type": field_type}
                        if expected is None
                        else expected
                    ),
                )
                self.assertEqual(
                    first=harness.pack_json_field(
                        field=field,
                        value=value,
                    ),
                    second=payload,
                )

    def test_color_array_preserves_rgba_bytes_through_json(self):
        field = FieldDef(
            name="_ColorRGB",
            field_type="Color",
            original_type="via.Color",
            size=4,
            align=4,
            is_array=True,
        )
        harness = NativeStructHarness()
        payload = bytes.fromhex("03000000 ffd480ff 400000ff ffffffff")
        colors = harness._parse_field_value(
            reader=BinaryReader(data=payload),
            field=field,
        )
        self.assertEqual(
            first=colors,
            second=[[255, 212, 128, 255], [64, 0, 0, 255], [255, 255, 255, 255]],
        )
        self.assertEqual(
            first=harness.pack_json_field(
                field=field,
                value=colors,
            ),
            second=payload,
        )

    def test_color_requires_four_integer_channels(self):
        field = FieldDef(
            name="_BloodColor",
            field_type="Color",
            original_type="via.Color",
            size=4,
            align=4,
            is_array=False,
        )
        harness = NativeStructHarness()
        for value in ([1.0], [0.0, 0, 0, 0], [0, 0, 0, 256], [True, 0, 0, 0]):
            with (
                self.subTest(value=value),
                self.assertRaises(expected_exception=PackError),
            ):
                harness.pack_json_field(
                    field=field,
                    value=value,
                )

    def test_array_decode_encode_and_raw_items(self):
        codec = next(c for c in NATIVE_STRUCT_CODECS if c.il2cpp_type == "via.Range")
        field = make_field(codec, is_array=True)
        values = [{"s": 1.0, "r": 2.0}, {"s": -3.0, "r": 4.5}]
        expected = struct.pack("<Iffff", 2, 1.0, 2.0, -3.0, 4.5)
        harness = NativeStructHarness(validated_layouts())

        prepared = harness._prepare_field_value(field, values)
        writer = BinaryWriter()
        harness._write_field(writer, field, prepared)
        self.assertEqual(bytes(writer.data), expected)
        self.assertEqual(
            harness._parse_field_value(BinaryReader(expected), field), values
        )

        raw_items = [
            {"raw": struct.pack("<ff", 1.0, 2.0).hex(), "type": "Range"},
            {"raw": struct.pack("<ff", -3.0, 4.5).hex(), "type": "Range"},
        ]
        raw_harness = NativeStructHarness()
        raw_prepared = raw_harness._prepare_field_value(field, raw_items)
        raw_writer = BinaryWriter()
        raw_harness._write_field(raw_writer, field, raw_prepared)
        self.assertEqual(bytes(raw_writer.data), expected)

    def test_array_round_trip_covers_every_codec(self):
        values = {
            "via.Int2": [{"x": -1, "y": 2}, {"x": 3, "y": -4}],
            "via.Uint2": [{"x": 1, "y": 2}, {"x": 3, "y": 4_000_000_000}],
            "via.Int3": [{"x": -1, "y": 2, "z": 3}, {"x": 4, "y": 5, "z": -6}],
            "via.Uint3": [{"x": 1, "y": 2, "z": 3}, {"x": 4, "y": 5, "z": 6}],
            "via.Int4": [
                {"x": -1, "y": 2, "z": 3, "w": 4},
                {"x": 5, "y": 6, "z": 7, "w": -8},
            ],
            "via.Uint4": [
                {"x": 1, "y": 2, "z": 3, "w": 4},
                {"x": 5, "y": 6, "z": 7, "w": 0xFFFFFFFF},
            ],
            "via.Range": [{"s": 1.0, "r": 2.0}, {"s": -3.0, "r": 4.5}],
            "via.RangeI": [{"s": -10, "r": 20}, {"s": 30, "r": 40}],
            "via.Sphere": [
                {"pos": [1.0, 2.0, 3.0], "r": 4.0},
                {"pos": [-1.0, -2.0, -3.0], "r": 5.0},
            ],
            "via.KeyFrame": [
                {
                    "Value": 1.25,
                    "CurveType": 3,
                    "Time": 0.5,
                    "InNormalY": 1.0,
                    "InNormalX": -2.0,
                    "OutNormalY": 3.0,
                    "OutNormalX": -4.0,
                },
                {
                    "Value": -1.75,
                    "CurveType": 0,
                    "Time": 6.0,
                    "InNormalY": -0.5,
                    "InNormalX": 2.25,
                    "OutNormalY": -1.5,
                    "OutNormalX": 0.125,
                },
            ],
        }
        harness = NativeStructHarness(validated_layouts())

        for codec in NATIVE_STRUCT_CODECS:
            field = make_field(codec, is_array=True)
            items = values[codec.il2cpp_type]
            prepared = harness._prepare_field_value(field, items)
            writer = BinaryWriter()
            harness._write_field(writer, field, prepared)

            expected = bytearray(struct.pack("<I", len(items)))
            expected.extend(
                b"\x00" * ((-len(expected)) % max(field.align, 1))
            )
            for index, item in enumerate(items):
                if index:
                    expected.extend(
                        b"\x00" * ((-len(expected)) % max(field.align, 1))
                    )
                expected.extend(encode_native_struct(codec, item))

            with self.subTest(codec=codec.codec_id):
                self.assertEqual(bytes(writer.data), bytes(expected))
                self.assertEqual(
                    harness._parse_field_value(BinaryReader(bytes(expected)), field),
                    items,
                )


if __name__ == "__main__":
    unittest.main()
