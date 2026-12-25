"""Load RE_RSZ schema JSON into dataclasses that the parser and writer can query by class hash or type name.

The module also implements the MurmurHash3 variant used by RE_RSZ type names when a
struct is referenced by name but not directly indexed.
"""

from __future__ import annotations

import json
from copy import copy
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

BTABLE_ORDER_LIST_CLASS_HASH = 0xD081F6C1
BTABLE_ORDER_LIST_NAME = "ace.btable.user_data.BTableOrderList"
BTABLE_ORDER_LIST_LEGACY_CRC = 0x6C85037C
BTABLE_ORDER_LIST_LEGACY_FIELDS = ("_OperatorFactories", "_CommandFactories")


def is_bitset_class(class_name: str) -> bool:
    """Identify the non-generic and closed generic ace.Bitset schema classes."""
    prefix = "ace.Bitset`1<"
    return class_name == "ace.Bitset" or (
        class_name.startswith(prefix)
        and class_name.endswith(">")
        and len(class_name) > len(prefix) + 1
    )


def murmur3_32(data: bytes, seed: int = 0xFFFFFFFF) -> int:
    """Compute the MurmurHash3 variant used by RE_RSZ type names.

    Args:
        data (bytes): JSON tree or binary payload consumed by this conversion step.
        seed (int): Initial hash seed used by the MurmurHash3-compatible schema hash.

    Returns:
        int: Integer decoded from input data, metadata, or the command-line option being parsed.
    """
    c1 = 0xCC9E2D51
    c2 = 0x1B873593
    h1 = seed & 0xFFFFFFFF
    length = len(data)
    # rounded_end marks the final complete four-byte block, matching the MurmurHash3 block layout.
    rounded_end = length & ~0x3

    # Keep the MurmurHash3 implementation byte-for-byte compatible with RE_RSZ schema
    # type hashes.
    for i in range(0, rounded_end, 4):
        k1 = int.from_bytes(data[i : i + 4], "little")
        k1 = (k1 * c1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * c2) & 0xFFFFFFFF
        h1 ^= k1
        h1 = ((h1 << 13) | (h1 >> 19)) & 0xFFFFFFFF
        h1 = (h1 * 5 + 0xE6546B64) & 0xFFFFFFFF

    # Mix the remaining one to three tail bytes in little-endian order before finalization.
    k1 = 0
    tail = data[rounded_end:]
    if len(tail) == 3:
        k1 ^= tail[2] << 16
    if len(tail) >= 2:
        k1 ^= tail[1] << 8
    if len(tail) >= 1:
        k1 ^= tail[0]
        k1 = (k1 * c1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * c2) & 0xFFFFFFFF
        h1 ^= k1

    # Finalize by folding the length and high/low bits into the 32-bit hash result.
    h1 ^= length
    h1 ^= h1 >> 16
    h1 = (h1 * 0x85EBCA6B) & 0xFFFFFFFF
    h1 ^= h1 >> 13
    h1 = (h1 * 0xC2B2AE35) & 0xFFFFFFFF
    h1 ^= h1 >> 16
    return h1 & 0xFFFFFFFF


@dataclass
class FieldDef:
    """Describe one schema field, including name, logical type, original type, size, alignment,
    and array status.

    Attributes:
        name (str): Symbolic schema, class, field, or enum name being stored or looked up.
        field_type (str): Normalized RE Engine field type used to choose binary read/write behavior.
        original_type (str): Original schema type text used to detect enum, class, and array semantics.
        size (int): Declared byte size of the field or serialized value.
        align (int): Required byte alignment for the value in the RSZ layout.
        is_array (bool): Whether the schema field represents a variable-length array.
    """

    name: str
    field_type: str
    original_type: str
    size: int
    align: int
    is_array: bool
    _json_key: str | None = field(
        default=None,
        init=False,
        repr=False,
    )

    @property
    def json_key(self) -> str:
        """Return this field's key in its owning class without altering its schema name."""
        return self._json_key or self.name or "unnamed"


@dataclass
class ClassDef:
    """Describe one schema class, including its name, CRC, and ordered field definitions.

    Attributes:
        name (str): Symbolic schema, class, field, or enum name being stored or looked up.
        crc (int): Schema CRC/hash value that identifies a class definition.
        fields (list[FieldDef]): Ordered or named field definitions associated with a class or instance.
        parent (str | None): Direct base type for templates with expanded inherited fields.
    """

    name: str
    crc: int
    fields: list[FieldDef]
    parent: str | None = None
    numbered_fields: tuple[str, ...] = field(
        default=(),
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        """Give colliding JSON keys distinct names without changing shared fields."""
        if not self.fields:
            return
        reserved = set()
        counters = {}
        for item in self.fields:
            name = item.name or "unnamed"
            if name in reserved:
                counters[name] = 0
            reserved.add(name)
        if not counters:
            return

        numbered = []
        self.fields = self.fields.copy()
        for index, item in enumerate(self.fields):
            name = item.name or "unnamed"
            if name in counters:
                counters[name] += 1
                while f"{name}#{counters[name]}" in reserved:
                    counters[name] += 1
                name = f"{name}#{counters[name]}"
                numbered.append(name)
                self.fields[index] = copy(item)
                self.fields[index]._json_key = name
        self.numbered_fields = tuple(numbered)

    @cached_property
    def fields_by_key(self) -> dict[str, FieldDef]:
        """Index a parsed field mapping in the order defined by its class."""
        return {item.json_key: item for item in self.fields}


class TypeDB:
    """Index RE_RSZ class definitions by hash, CRC, and name for parser and packer lookups."""

    def __init__(self, classes: dict[int, ClassDef]):
        """Initialize TypeDB with validated configuration and state.

        Args:
            classes (dict[int, ClassDef]): Mapping from class CRC/hash values to parsed class definitions.

        Returns:
            None. The method performs its documented side effect in place and raises on invalid input.
        """
        self.classes = classes
        self.class_variants: dict[tuple[int, int], ClassDef] = {
            (class_hash, class_def.crc & 0xFFFFFFFF): class_def
            for class_hash, class_def in classes.items()
        }
        self._add_builtin_class_variants()
        # Preserve the exported JSON structure so external scripts and hand-edited files
        # remain compatible across workflows.
        self.name_to_hash = {c.name: h for h, c in classes.items()}

    @classmethod
    def load(cls, json_path: Path) -> "TypeDB":
        """Load the schema JSON file into an indexed type database.

        Args:
            json_path (Path): Path to the JSON document read from or written by this workflow.

        Returns:
            'TypeDB': Configured object or normalized value returned for the caller to use directly.
        """
        with json_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        classes: dict[int, ClassDef] = {}
        for key, value in raw.items():
            try:
                # Keep the MurmurHash3 implementation byte-for-byte compatible with
                # RE_RSZ schema type hashes.
                class_hash = int(key, 16)
            except ValueError:
                # Follow schema field layout exactly so alignment, padding, and unknown
                # data remain binary-compatible.
                continue
            fields: list[FieldDef] = []
            for field in value.get("fields", []):
                # Follow schema field layout exactly so alignment, padding, and unknown
                # data remain binary-compatible.
                fields.append(
                    FieldDef(
                        name=field.get("name", ""),
                        field_type=field.get("type", "Data"),
                        original_type=field.get("original_type", ""),
                        size=int(field.get("size", 0)),
                        align=int(field.get("align", 1)),
                        is_array=bool(field.get("array", False)),
                    )
                )
            crc_raw = value.get("crc", "0")
            # Decode strings and GUID-like values conservatively so invalid data does
            # not corrupt subsequent parsing.
            crc = int(crc_raw, 16) if isinstance(crc_raw, str) else int(crc_raw)
            classes[class_hash] = ClassDef(
                name=value.get("name", ""),
                crc=crc,
                fields=fields,
                parent=value.get("parent"),
            )
        return cls(classes)

    def _add_builtin_class_variants(self) -> None:
        """Register known CRC-specific layouts omitted by some public schema dumps."""
        base_class = self.classes.get(BTABLE_ORDER_LIST_CLASS_HASH)
        if base_class is None or base_class.name != BTABLE_ORDER_LIST_NAME:
            return

        fields_by_name = base_class.fields_by_key
        legacy_fields = [
            fields_by_name[name]
            for name in BTABLE_ORDER_LIST_LEGACY_FIELDS
            if name in fields_by_name
        ]
        if len(legacy_fields) != len(BTABLE_ORDER_LIST_LEGACY_FIELDS):
            return

        self.class_variants.setdefault(
            (BTABLE_ORDER_LIST_CLASS_HASH, BTABLE_ORDER_LIST_LEGACY_CRC),
            ClassDef(
                name=base_class.name,
                crc=BTABLE_ORDER_LIST_LEGACY_CRC,
                fields=legacy_fields,
                parent=base_class.parent,
            ),
        )

    def get_class(self, class_hash: int, crc: int | None = None) -> ClassDef | None:
        """Get class.

        Args:
            class_hash (int): RE_RSZ type hash for a class.
            crc (int | None): Optional CRC used to choose among same-hash layout variants.

        Returns:
            ClassDef | None: Matching class definition when the schema contains the requested identifier.
        """
        if crc is not None:
            class_def = self.class_variants.get((class_hash, crc & 0xFFFFFFFF))
            if class_def is not None:
                return class_def
        return self.classes.get(class_hash)

    def class_by_name(self, name: str) -> ClassDef | None:
        """Look up a named schema class without searching CRC variants."""
        class_hash = self.name_to_hash.get(name)
        return self.classes.get(class_hash) if class_hash is not None else None

    def get_class_for_fields(
        self,
        class_name: str,
        field_names: set[str] | None = None,
        crc: int | None = None,
    ) -> tuple[int, ClassDef] | None:
        """Resolve a class by name, optionally preferring a CRC or exact field layout."""
        class_hash = self.name_to_hash.get(class_name)
        if class_hash is None:
            return None
        if crc is not None:
            class_def = self.class_variants.get((class_hash, crc & 0xFFFFFFFF))
            if class_def is not None:
                return class_hash, class_def
        if field_names is not None:
            exact_matches: list[ClassDef] = []
            for (variant_hash, _variant_crc), class_def in self.class_variants.items():
                if variant_hash != class_hash or class_def.name != class_name:
                    continue
                if class_def.fields_by_key.keys() == field_names:
                    exact_matches.append(class_def)
            if len(exact_matches) == 1:
                class_def = exact_matches[0]
                if crc is not None and (class_def.crc & 0xFFFFFFFF) != (
                    crc & 0xFFFFFFFF
                ):
                    # Keep the original collision metadata on this CRC alias.
                    class_def = copy(class_def)
                    class_def.crc = crc & 0xFFFFFFFF
                return class_hash, class_def
        class_def = self.get_class(class_hash)
        if class_def is None:
            return None
        return class_hash, class_def

    def iter_classes(self) -> list[ClassDef]:
        """Return base classes and CRC-specific variants without duplicate objects."""
        out: list[ClassDef] = []
        seen: set[int] = set()
        for class_def in list(self.classes.values()) + list(
            self.class_variants.values()
        ):
            marker = id(class_def)
            if marker in seen:
                continue
            seen.add(marker)
            out.append(class_def)
        return out

    def resolve_struct_hash(self, original_type: str) -> int | None:
        """Resolve struct hash.

        Args:
            original_type (str): Original schema type text used to detect enum, class, and array semantics.

        Returns:
            int | None: Resolved numeric value, or None when the source cannot be mapped.
        """
        if not original_type:
            return None
        known = self.name_to_hash.get(original_type)
        if known is not None:
            return known
        # Follow schema field layout exactly so alignment, padding, and unknown data
        # remain binary-compatible.
        # Keep the MurmurHash3 implementation byte-for-byte compatible with RE_RSZ
        # schema type hashes.
        maybe = murmur3_32(original_type.encode("utf-8"), seed=0xFFFFFFFF)
        if maybe in self.classes:
            return maybe
        return None
