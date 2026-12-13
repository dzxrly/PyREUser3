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
  `via.RangeI`, and `via.Sphere`, with scalar/array round trips and raw fallback.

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

### Bitsets in 0.9.0 (breaking change, unreleased)

> `_BitIndices` lists absolute set-bit positions in ascending order, starting at
> the least significant bit of word zero. `_MaxElement` is the declared capacity.
> `_WordCount` counts stored words. `_Value` holds the original unsigned 32-bit words.

PyREUser3 no longer maps `ace.Bitset` or ``ace.Bitset`1<T>`` to enum names.
Read-only `readable` keeps the class wrapper, `_BitIndices`, `_MaxElement` and
`_WordCount`, including bits beyond capacity. The `repack` instance keeps the
original type and fields (`_Value` and `_MaxElement`), including trailing zero
words. Re-export legacy Bitset labels from the original `.user.3` files.
Ordinary enums, Fixed IDs and scalar flags are unchanged.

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
