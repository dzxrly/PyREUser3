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

The `-p/--il2cpp-dump-path` option is required for export and optional for pack.
Pass it during pack when enum names or validated native structures need to be
resolved back to binary values. Fields saved as `{"raw": "...", "type": "..."}`
pack without it. Both `export` and `pack` accept `-s` or `--schema-path` as
the sole schema option.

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
integer is passed through to readable reference-tree expansion. The compatibility
option `--root-dir` has been removed from `pyreuser3-web`.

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

`REUser3Converter`, `User3Exporter`, and `User3Packer` accept `schema_path` as
the sole schema parameter, and `REUser3Converter` takes `user_magic` and
`rsz_magic` as keyword-only arguments. `REUser3Converter` loads schema and
il2cpp metadata lazily and caches it for the lifetime of that converter.
Repeated readable, repack, pack, and patch calls reuse cached metadata without
rescanning large files. Cache entries are invalidated automatically when the
source path, size, or nanosecond modification time changes. Callers that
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

> `repack` is packable and `readable` is read-only. `raw` holds hex bytes. `RGBA` means red, green, blue, and alpha. `NaN` means not a number.

Re-export JSON from original `.user.3` files with a matching schema, refresh `Enums_Internal.json` from the matching `il2cpp_dump.json`, and reapply edits.

| Area | Change |
| --- | --- |
| Format | Use `"_format": "re_user3_pack_v5"` and `"_version": 5`, keeping `_layout.usr` and `_layout.rsz_header`. Do not just edit the version markers. |
| Options | Use `schema_path` in Python (`user_magic` and `rsz_magic` keyword-only on `REUser3Converter`), `-s`/`--schema-path` in the command line, and no `--root-dir` in `pyreuser3-web`. |
| Strings | `String`, `Resource`, and `RuntimeType` export zero length as `""` (`readable`) or `null` (`repack`), and one terminator as `""`. `C8` stays `raw`. Register new `Resource` paths in `_usr.resources`. |
| Numerics | `Color` uses four `RGBA` ints, `Position` three doubles, and `Vec2`/`Vec3` four floats. Non-finite values stay `raw`. Numeric `NaN` and infinity fail on pack. |
| Keys | `repack` uses the active schema's field keys (`#1`, `#2`, ... for colliding names, or full nested prefixes when supplied; re-export affected JSON if switching to a schema with changed field names). `readable` restores nested paths for structs that collide under legacy flattening when dump metadata validates, otherwise keeps flat keys. Real `index` stays. |
| Enums | Declared width and signedness apply throughout. Undeclared enums keep raw integers. |
| Curves | Validated `via.KeyFrame` exports an object (`raw` otherwise). Validated `LoopCount` uses `Count` and `High16` (`raw` without validated metadata). |
| `Bitset` | Output uses raw indices (`readable`) or words (`repack`), rejecting enum labels. |

### Repack layout

Repack exports use `re_user3_pack_v5` (`"_version": 5`), which records the
independently detected USR outer layout, RSZ header family, and numeric RSZ
version while preserving resource and userdata dependency tables. Layout
candidates and their read/repack capability status are declared in
`pyreuser3/usr_layouts.py`, and RSZ field definitions come from the supplied
REFramework-compatible schema. The `repack` JSON version `5` is separate from
the physical game-file versions below. The verified modern header family accepts
structurally valid RSZ v4+ files and preserves their original version instead of
forcing MHWS version 16. For this family, offset values remain relative to the RSZ
section, while the userdata and data targets are aligned to absolute 16-byte
file positions. Readable export accepts alignment-only deviations, and the probe
API reports them as structured warnings. Repack export records the same
diagnostics in `_warnings` and blocks packing through `_unsupported` until the
layout is verified. Experimental physical H28 and legacy RSZ v3 candidates are
read-only until real fixtures validate byte-for-byte repacking.

Fixed-width RE Engine value types use a game-agnostic, declarative codec
registry with no game allowlist. Supported codecs currently include `via.Int2`,
`via.Uint2`, `via.Int3`, `via.Uint3`, `via.Int4`, `via.Uint4`, `via.Range`,
`via.RangeI`, `via.Sphere`, and `via.KeyFrame` (scalar and array fields),
alongside native `LoopCount` handling on matching `via.AnimationCurve` and
`via.AnimationCurve3D` types. Integer vectors use JSON keys `x` and `y` for 2D
values, adding `z` for 3D and `w` for 4D, such as `{"x": 10, "y": 20}`. Matching
values export as named JSON objects, for example
`{"pos": [1.0, 2.0, 3.0], "r": 4.0}` for `via.Sphere`. A codec is enabled only
when the active `il2cpp_dump.json` exactly validates the value type's parent,
layout flags (when present), runtime boxed size, member names, member types, and
member offsets, and the schema independently agrees on the field type, original
type, file payload size, and required alignment (`4` for 3D and 4D integer
vectors, `16` for `via.KeyFrame`). File payload size and runtime boxed size are
checked separately. For example, `via.Int3` (and `via.Uint3`) requires a
12-byte file payload, while its runtime boxed size in the dump may be 28 bytes
or 8-byte-aligned 32 bytes. Unknown types, mismatched layouts, or fields without
validated metadata preserve equal-length `raw` bytes (`{"raw": "...", "type": "..."}`)
that pack without validated metadata once length matches. For `Struct` fields
with `size=1`, the 1-byte size acts as a schema placeholder, so missing, empty,
or nesting-limit (4 levels) elements have no confirmed byte width and fail.
Empty `Struct` arrays remain supported.

Modern files may use signed `-1` as an explicit null `Object` reference.
`readable` exports null references `0` and `-1` as JSON `null`, while `repack`
preserves the original reference ID and continues to reject every other invalid
or missing instance ID. Fixed-width arrays above one million elements are kept
compactly as `_raw_array_count` plus `_raw_array_hex`. `_raw_array_hex` contains
only the actual span from the first item through the last item, including
inter-item padding, while initial alignment padding after the 4-byte count is
recomputed during reading and writing and validated before packing.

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
