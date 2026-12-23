<h1 align="center">PyREUser3</h1>

<p align="center">
  English | <a href="https://github.com/dzxrly/PyREUser3/blob/main/docs/README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://pypi.org/project/PyREUser3/"><img alt="PyPI Project" src="https://img.shields.io/badge/PyPI-PyREUser3-blue"></a>
  <a href="https://pypi.org/project/PyREUser3/"><img alt="PyPI Version" src="https://img.shields.io/pypi/v/PyREUser3"></a>
  <a href="https://pepy.tech/project/PyREUser3"><img alt="Downloads" src="https://static.pepy.tech/badge/PyREUser3"></a>
  <a href="https://github.com/dzxrly/PyREUser3/blob/main/LICENSE"><img alt="License" src="https://img.shields.io/pypi/l/PyREUser3"></a>
</p>

PyREUser3 is a pure Python package for converting RE Engine `.user.3` database files to JSON and packing compatible JSON back to `.user.3`.

Install it with:

```bash
pip install pyreuser3
```

Import it with the same normalized package name:

```python
from pyreuser3 import REUser3Converter
```

## What Is Included

- `.user.3` and decorated `.user.3.*` (for example `.user.3.X64`) export.
- `JSON -> .user.3` packing.
- A reusable Python API through `REUser3Converter`.
- CLI commands through `pyreuser3`.
- Schema-free layout probing for individual files and whole corpora.
- A local `.user.3` export Web UI through `pyreuser3-web`.

This PyPI package intentionally does not include game resources, dumped game data, RE_RSZ templates, `il2cpp_dump.json`,
or repository-specific helper scripts.

## Requirements

- Python 3.9 or newer.
- A RE_RSZ schema JSON file for the target game/version.
- An `il2cpp_dump.json` file when exporting readable enum labels and validated native structures.
- One or more unpacked `.user.3` or `.user.3.*` files.

Layout probing is the exception: `pyreuser3 probe` only inspects the USR/RSZ
container and does not require a schema or `il2cpp_dump.json`.

## Command Line

Export `.user.3` files to JSON:

```bash
pyreuser3 export \
  -i <input-user3-file-or-directory> \
  -s <RE_RSZ-schema.json> \
  -o <json-output-directory> \
  -p <il2cpp_dump.json>
```

Export full repack JSON, then pack it back to `.user.3`:

```bash
pyreuser3 export \
  -i <input-user3-file-or-directory> \
  -s <RE_RSZ-schema.json> \
  -o <repack-json-output-directory> \
  -p <il2cpp_dump.json> \
  --json-format repack
```

```bash
pyreuser3 pack \
  -j <input-repack-json-file-or-directory> \
  -s <RE_RSZ-schema.json> \
  -o <user3-output-directory> \
  -p <il2cpp_dump.json>
```

The `-p/--il2cpp-dump-path` option is required for export and optional for pack. Pass it
during pack when enum names or readable native structures need to be resolved back to
binary values. Raw structure values such as `{"raw": "..."}` can be packed without it.

Probe a file or directory without loading game metadata:

```bash
pyreuser3 probe -i <input-user3-file-or-directory>
pyreuser3 probe -i <input-user3-file-or-directory> --strict -o layout-report.json
```

The default probe uses the same safety policy as readable export: structural
corruption remains fatal, while non-canonical alignment is reported as a warning.
`--strict` rejects every layout deviation and is intended for corpus validation.
The optional JSON report contains totals grouped by detected layout, RSZ version,
and diagnostic code.

Start the local `.user.3` export Web UI:

```bash
pyreuser3-web --port 8765
```

The Web UI handles `.user.3` and `.user.3.*` export. It does not pack files.
Its **Tree Depth** field accepts `auto` or a non-negative integer; an explicit
integer is passed through to readable reference-tree expansion.

## Python API

```python
from pyreuser3 import REUser3Converter

converter = REUser3Converter(
    schema_path="D:/schema/rsz_game.json",
    il2cpp_dump_path="D:/game/il2cpp_dump.json",
)

converter.export_file(
    "input/OtomonData.user.3",
    "json/OtomonData.user.3.json",
)

# Packing only accepts the full repack document. Readable exports are read-only.
converter.export_file(
    "input/OtomonData.user.3",
    "json/OtomonData.user.3.pack.json",
    json_format="repack",
)
converter.pack_file(
    "json/OtomonData.user.3.pack.json",
    "mod/OtomonData.user.3",
)
```

`REUser3Converter` loads schema and il2cpp metadata lazily and caches it for the
lifetime of that converter. Repeated readable, repack, pack, and patch calls no
longer rescan large metadata files. Cache entries are invalidated automatically
when the source path, size, or nanosecond modification time changes; callers that
replace metadata in an unusual way can force a reload with:

```python
converter.clear_metadata_cache()
```

`patch_directory()` also reuses one prepared exporter and packer for the complete
batch instead of constructing them once per file.

Container layout probing is also available without constructing a converter or
loading a schema:

```python
from pyreuser3 import probe_usr_file, probe_usr_path

one_file = probe_usr_file("input/example.user.3")
whole_tree = probe_usr_path("input/natives", policy="strict_probe")
```

Convert a `.user.3` file to an in-memory JSON-compatible Python object without writing a JSON file:

```python
readable_data = converter.user3_to_json(
    "input/OtomonData.user.3",
    json_format="readable",
)

repack_data = converter.user3_to_json(
    "input/OtomonData.user.3",
    json_format="repack",
)
```

Use `json_format="readable"` for the same shape produced by `export_file()`. This
shape is read-only. Use `json_format="repack"` for the full document accepted by
`pack()`; the packer rejects readable JSON.

Enum fields use `[numeric] Name` labels. Scalar flags can expand to arrays of labels.

### Breaking changes from 0.8.1 to 0.10.x

Use an updated RSZ_Generator schema for the target game version with canonical
field names such as `Keys`, `LoopCount`, and `RequestSetIndex`. Re-export
`Enums_Internal.json` and the affected JSON files from the original game data.
Use the same schema for export and packing.

#### Repack format and empty strings

> `_format` identifies the repack JSON format and `_version` is its numeric
> version. For `String` and `Resource`, the binary length counts 16-bit Unicode
> (UTF-16) code units, including any trailing terminator.

The packer requires `"_format": "re_user3_pack_v4"` and `"_version": 4`.
Keep both layout identifiers, `_layout.usr` and `_layout.rsz_header`, as exported.
Earlier exports collapsed both empty encodings into `""`. Re-export each original
`.user.3` file to recover the distinction, then reapply your edits.

| Stored value | `readable` | `repack` |
| --- | --- | --- |
| Zero code units | `""` | `null` |
| One terminator | `""` | `""` |
| Text followed by a terminator | `"abc"` | `"abc"` |

This applies to each scalar and array element. In Python, `read_len_utf16()`
returns `None` for zero length, which becomes JSON `null` in `repack`.
Replace either empty value with a string to enter text. Register new
`Resource` paths in `_usr.resources`.

#### Enum values and fixed IDs

`Enums_Internal.json`, `readable` and `repack` now use each enum's declared width
and signedness, including `_Fixed` IDs. For example, `0xB6EA5200` is `-1226157568`
for a signed 32-bit enum and `3068809728` for an unsigned 32-bit enum. If the
underlying type is missing or unrecognized, the original integer is preserved.

Update scripts that match IDs by number. Packing preserves the original bit pattern.

#### KeyFrame and LoopCount

> `via.KeyFrame` is the RE Engine keyframe value type, and `LoopCount` is the
> 4-byte loop-count field on `via.AnimationCurve` and `via.AnimationCurve3D`.
> `Value` is the curve value (32-bit float). `CurveType` is the interpolation
> mode, stored as a signed 16-bit integer even for unknown enum values.
> `Time` and the incoming (`InNormalY`, `InNormalX`) and outgoing
> (`OutNormalY`, `OutNormalX`) tangent components are 16-bit floats.
> The binary layout is little-endian, with Y before X in each tangent.
> `Count` and `High16` hold the low and high 16 bits of `LoopCount`,
> respectively. Each accepts integers from 0 to 65535.

In both `readable` and `repack`, each scalar keyframe or array element now
exports as the object shown below. The schema must specify `type=KeyFrame`,
`original_type=via.KeyFrame`, `size=16`, and `align=16`. PyREUser3 checks
the layout against the matching `il2cpp_dump.json`. A layout mismatch or a
non-finite float leaves the entire frame in `raw` form to preserve every bit.

```json
{
  "Value": 1.5,
  "CurveType": 2,
  "Time": 0.25,
  "InNormalY": 0.0,
  "InNormalX": -1.0,
  "OutNormalY": 0.0,
  "OutNormalX": 1.0
}
```

`readable` is read-only and rounds floats to four decimal places by default.
Pass `round_floats=False` to `user3_to_json()` for full precision.
To change a curve, edit the unrounded fields in `repack`
and pass the complete document to `pack()`.

On `via.AnimationCurve`, `via.AnimationCurve3D`, and their direct subclasses
with matching layouts, `LoopCount` still occupies 4 bytes. A value such as
`{"Count": 3, "High16": 0}` requires both fields when packing.
When changing the loop count, modify only `Count` and preserve `High16`.

Native loop-count handling requires the exact field name `LoopCount`. JSON keys
follow the selected schema, including unresolved placeholders such as `v2`.

#### Bitset output

PyREUser3 now leaves the interpretation of `ace.Bitset` and ``ace.Bitset`1<T>`` to
the caller, even when `T` is a known enum. The packer no longer accepts Bitset labels.

The enum context no longer contains `bitset_rules`. Scripts that imported
`generic_arguments`, `bitset_enum_type`, `decode_bitset`, or `encode_bitset`
from `pyreuser3.enum_codec` must now interpret the bit positions themselves.

> `_BitIndices` lists set bits in ascending order, starting at zero. Bit 0 is the
> least significant bit of the first 32-bit word. Bit 32 starts the second word.
> `_MaxElement` is the declared capacity. Bits beyond it are retained.
> `_WordCount` is the number of stored words, so `[]` and `[0]` remain distinct.

For the word `0x6A` (106), the read-only `readable` tree keeps the class name
inside the original field.

```json
{
  "_StageBit": {
    "ace.Bitset`1<app.FieldDef.STAGE>": {
      "_BitIndices": [1, 3, 5, 6],
      "_MaxElement": 7,
      "_WordCount": 1
    }
  }
}
```

> In a `repack` instance, `_class` identifies the original type and `fields` holds
> its data. `_Value` contains the raw unsigned 32-bit words, including trailing zeros.

The same Bitset appears in the `repack` instance table as follows (excerpt).
Only the full `repack` document can be packed.

```json
{
  "_class": "ace.Bitset`1<app.FieldDef.STAGE>",
  "fields": {
    "_Value": [106],
    "_MaxElement": 7
  }
}
```

### Repack layout

Repack exports use
`re_user3_pack_v4`, which records the independently detected USR outer layout, RSZ
header family, and numeric RSZ version while preserving resource and userdata
dependency tables. Layout candidates and their read/repack capability status are
declared in `pyreuser3/usr_layouts.py`; RSZ field definitions still come from the
supplied REFramework-compatible schema. The verified modern header family accepts
structurally valid RSZ v4+ files and preserves their original version instead of
forcing MHWS version 16. For this family, offset values remain relative to the RSZ
section, but the userdata and data targets are aligned to absolute 16-byte file
positions. Readable export accepts alignment-only deviations, and the probe API
reports them as structured warnings. Repack export records the same diagnostics in
`_warnings` and blocks packing through `_unsupported` until the layout is verified.
Experimental physical H28 and legacy RSZ v3 candidates are read-only until real
fixtures validate byte-for-byte repacking.

Fixed-width RE Engine value types use a game-independent, declarative codec registry.
Supported codecs currently include `via.Int2`, `via.Uint2`, `via.Range`, `via.RangeI`,
`via.Sphere`, and `via.KeyFrame` (including scalar and array fields), alongside
native `LoopCount` handling on matching `via.AnimationCurve` and
`via.AnimationCurve3D` types. A codec is enabled only when the
active il2cpp dump exactly validates the value type's parent, boxed size, member types,
and member offsets, and the schema independently agrees on the original type and payload
size. Matching values are exported as named JSON objects, for example
`{"x": 10, "y": 20}` or `{"pos": [1.0, 2.0, 3.0], "r": 4.0}`.
Missing or mismatched signatures leave scalars and array elements in `raw`
form for lossless repacking.

Modern files may use signed `-1` as an explicit null `Object` reference; repack
preserves that sentinel while continuing to reject every other missing instance
ID. Fixed-width arrays above one million elements are kept compactly as
`_raw_array_count` plus `_raw_array_hex`. This representation is intentionally
opaque but lossless, avoids expanding millions of Python integers, and validates
the count/payload length before packing.

For stable patch-and-repack workflows, use `patch_file()` or `parse_pack_file()`:

```python
from pyreuser3 import REUser3Converter

converter = REUser3Converter(
    schema_path="D:/schema/rsz_game.json",
    il2cpp_dump_path="D:/game/il2cpp_dump.json",
)

def patch(data, source_path):
    # Modify the full instance-table JSON in place.
    return None

converter.patch_file(
    "input/example.user.3",
    "output/example.user.3",
    patch,
)
```

## Build From Source

```bash
python -m pip install -U build twine
python -m build
python -m twine check dist/*
```

Upload to TestPyPI first:

```bash
python -m twine upload -r testpypi dist/*
```

Then upload the same checked distribution files to PyPI:

```bash
python -m twine upload dist/*
```

## License

MIT License.
