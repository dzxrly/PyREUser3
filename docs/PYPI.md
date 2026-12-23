# PyREUser3

PyREUser3 is a pure Python package for converting RE Engine `.user.3` database files to JSON and packing compatible JSON back to `.user.3`.

## Installation

```bash
pip install pyreuser3
```

## What Is Included

- `.user.3` and decorated `.user.3.*` export.
- `JSON -> .user.3` packing.
- A reusable Python API through `REUser3Converter`.
- CLI commands through `pyreuser3`.
- Schema-free layout probing through `pyreuser3 probe` and the public probe API.
- A local `.user.3` export Web UI through `pyreuser3-web`.
- Automatic separation of the USR outer layout from the embedded RSZ header family;
  modern RSZ v4+ files preserve their original numeric version during repack.
- il2cpp-validated readable codecs for `via.Int2`, `via.Uint2`, `via.Range`,
  `via.RangeI`, `via.Sphere`, and `via.KeyFrame` (scalar and array), plus native
  `LoopCount` on matching `via.AnimationCurve` and `via.AnimationCurve3D`, with
  round trips and raw fallback.

The published package intentionally does not include game resources, dumped game data, RE_RSZ templates,
`il2cpp_dump.json`, or repository-specific helper scripts. You need to provide data files that match the target game and
version.

Verified H30/modern layouts support repacking. Experimental physical H28 and legacy
RSZ v3 layouts are readable for analysis but intentionally blocked from repacking
until real fixtures provide byte-for-byte validation.

Repeated operations on one `REUser3Converter` reuse schema and il2cpp metadata,
with automatic file-signature invalidation and an explicit
`clear_metadata_cache()` escape hatch. Batch patching reuses one exporter and
packer. Signed `-1` null object references are preserved. Very large fixed-width
arrays normally use a compact raw payload. Bitset words always remain explicit.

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

> `Value` is a 32-bit float. `CurveType` is a signed 16-bit interpolation code
> that preserves unknown values. `Time` and the incoming and outgoing tangent
> components are 16-bit floats, stored Y before X. All values are little-endian.
> `Count` and `High16` are the low and high halves of the 4-byte `LoopCount`
> field. Each accepts integers from 0 to 65535.

Each `via.KeyFrame` scalar or array element now exports as a JSON object.
This requires `type=KeyFrame`, `original_type=via.KeyFrame`, `size=16`,
`align=16`, and layout validation against the matching `il2cpp_dump.json`.
Mismatched layouts and frames containing non-finite floats retain their raw bytes.

```json
{"Value": 1.5, "CurveType": 2, "Time": 0.25, "InNormalY": 0.0, "InNormalX": -1.0, "OutNormalY": 0.0, "OutNormalX": 1.0}
```

The read-only `readable` view rounds floats to four decimal places by default.
Use `round_floats=False` with `user3_to_json()` for full precision. Edit the
unrounded `repack` fields and pass the complete document to `pack()`.
On matching `via.AnimationCurve` and `via.AnimationCurve3D` layouts, a loop
count of three might appear as `{"Count": 3, "High16": 0}`. Edit only `Count`
and preserve `High16`.

Native loop-count handling requires the exact field name `LoopCount`. JSON keys
follow the selected schema, including unresolved placeholders such as `v2`.

#### Bitset output

> `_BitIndices` lists absolute set-bit positions in ascending order, starting at
> the least significant bit of word zero. `_MaxElement` is the declared capacity.
> `_WordCount` counts stored words. `_Value` holds the original unsigned 32-bit words.

PyREUser3 no longer maps `ace.Bitset` or ``ace.Bitset`1<T>`` to enum names.
Read-only `readable` keeps the class wrapper, `_BitIndices`, `_MaxElement` and
`_WordCount`, including bits beyond capacity. The `repack` instance keeps the
original type and fields (`_Value` and `_MaxElement`), including trailing zero
words. The packer no longer accepts Bitset labels.

The enum context no longer contains `bitset_rules`. Scripts that imported
`generic_arguments`, `bitset_enum_type`, `decode_bitset`, or `encode_bitset`
from `pyreuser3.enum_codec` must now interpret the bit positions themselves.

## Requirements

- Python 3.9 or newer.
- A RE_RSZ schema JSON file for the target game/version.
- An `il2cpp_dump.json` file when exporting readable enum labels and validated native structures.
- One or more unpacked `.user.3` or `.user.3.*` files.

`pyreuser3 probe` does not require a schema or `il2cpp_dump.json`.

## Usage

Usage details may change as the package evolves. For the latest command-line and Python API examples, read the GitHub README:

https://github.com/dzxrly/PyREUser3#readme

## Links

- Homepage: https://github.com/dzxrly/PyREUser3
- Issues: https://github.com/dzxrly/PyREUser3/issues
- License: MIT License
