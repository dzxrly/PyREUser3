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
- Automatic separation of the USR outer layout from the embedded `RSZ` header
  family, preserving the real numeric `RSZ` version on modern `RSZ` v4+ files
  (distinct from `repack` JSON version `5`).
- il2cpp-validated, game-agnostic readable codecs with no game allowlist for
  `via.Int2`, `via.Uint2`, `via.Int3`, `via.Uint3`, `via.Int4`, `via.Uint4`
  (JSON keys `x` and `y` for 2D, adding `z` for 3D and `w` for 4D), `via.Range`,
  `via.RangeI`, `via.Sphere`, and `via.KeyFrame` (scalar and array), plus native
  `LoopCount` on matching `via.AnimationCurve` and `via.AnimationCurve3D`.
  Validation checks file payload size separately from runtime boxed size (for
  example, `via.Int3` and `via.Uint3` require 12-byte file payloads while dumps
  may record 28-byte or 8-byte-aligned 32-byte boxed sizes) and requires exact
  alignment where declared (`4` for 3D and 4D integer vectors, `16` for
  `via.KeyFrame`). Unknown types, mismatched layouts, or fields without
  validated metadata preserve equal-length `raw` bytes that pack without
  validated metadata. For `Struct` fields with `size=1`, the 1-byte size acts
  as a schema placeholder, so missing, empty, or nesting-limit (4 levels)
  elements have no confirmed byte width and fail. Empty `Struct` arrays remain
  supported.

The published package intentionally does not include game resources, dumped game data, RE_RSZ templates,
`il2cpp_dump.json`, or repository-specific helper scripts. You need to provide data files that match the target game and
version.

Verified H30/modern layouts support repacking. Experimental physical H28 and legacy
RSZ v3 layouts are readable for analysis but intentionally blocked from repacking
until real fixtures provide byte-for-byte validation.

Repeated operations on one `REUser3Converter` reuse schema and il2cpp metadata,
with automatic file-signature invalidation and an explicit
`clear_metadata_cache()` escape hatch. Batch patching reuses one exporter and
packer. For null `Object` references (`0` and signed `-1`), `readable` outputs
JSON `null` while `repack` preserves the original reference ID and rejects
other invalid references. Fixed-width arrays above one million elements use
compact `_raw_array_count` plus `_raw_array_hex` storing only the actual span
from the first item through the last item (including inter-item padding), while
initial alignment padding after the 4-byte count is recomputed during reading
and writing. Bitset words always remain explicit.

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
