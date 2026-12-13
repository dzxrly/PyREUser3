"""Shared enum and flag conversion helpers.

The exporter and packer deliberately share these operations so readable labels remain
lossless across signed/unsigned storage widths and generic container wrappers.
"""

from __future__ import annotations

import re
from typing import Any


ENUM_LABEL_RE = re.compile(r"^\[(-?\d+)\]\s*(.*)$")


def normalize_integer_for_storage(value: int, storage_type: str | None) -> int:
    """Normalize an integer according to an enum's declared storage width/sign."""
    storage = storage_type or "S32"
    widths = {
        "S8": (8, True),
        "U8": (8, False),
        "S16": (16, True),
        "U16": (16, False),
        "S32": (32, True),
        "U32": (32, False),
        "S64": (64, True),
        "U64": (64, False),
    }
    bits, signed = widths.get(storage, (32, True))
    mask = (1 << bits) - 1
    normalized = int(value) & mask
    if signed and normalized >= 1 << (bits - 1):
        normalized -= 1 << bits
    return normalized


def parse_enum_label(value: Any) -> int | None:
    """Return the authoritative numeric prefix from ``[N] Name`` labels."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        return None
    match = ENUM_LABEL_RE.match(value.strip())
    if match:
        return int(match.group(1))
    return None


def enum_member_for_value(
    enum_lookup: dict[str, dict[int, tuple[str, int]]],
    enum_type: str,
    value: int,
    enum_underlying_types: dict[str, str] | None = None,
) -> tuple[str, int] | None:
    """Resolve a value without inventing 32-bit aliases for wider enum types."""
    value_map = enum_lookup.get(enum_type)
    if not value_map:
        return None
    storage = (enum_underlying_types or {}).get(enum_type, "S32")
    target = normalize_integer_for_storage(value, storage)
    direct = value_map.get(value)
    if direct is not None and normalize_integer_for_storage(direct[1], storage) == target:
        return direct
    for member_name, raw_value in value_map.values():
        if normalize_integer_for_storage(raw_value, storage) == target:
            return member_name, raw_value
    return None


def is_probable_flags_enum(
    enum_type: str,
    value_map: dict[int, tuple[str, int]],
    storage_type: str | None = None,
) -> bool:
    """Conservatively identify bit-mask enums from their name and member values."""
    upper = enum_type.upper()
    markers = ("BIT", "BITS", "FLAG", "FLAGS", "MASK", "ATTR")
    if not any(marker in upper for marker in markers):
        return False
    storage = storage_type or "S32"
    width = int(storage[1:])
    mask = (1 << width) - 1
    values = {
        normalize_integer_for_storage(raw, storage) & mask
        for _name, raw in value_map.values()
        if raw != 0
    }
    basis = {value for value in values if value and value & (value - 1) == 0}
    if len(basis) < 2:
        return False
    known_mask = 0
    for value in basis:
        known_mask |= value
    return all(value & ~known_mask == 0 for value in values)


def decode_flags(
    enum_lookup: dict[str, dict[int, tuple[str, int]]],
    enum_type: str,
    value: int,
    enum_underlying_types: dict[str, str] | None = None,
) -> list[str]:
    """Expand a scalar mask to stable labels, preserving unknown bits explicitly."""
    storage = (enum_underlying_types or {}).get(enum_type, "S32")
    normalized = normalize_integer_for_storage(value, storage)
    bits = normalized if normalized >= 0 else normalized & ((1 << int(storage[1:])) - 1)
    value_map = enum_lookup.get(enum_type, {})
    if bits == 0:
        zero = enum_member_for_value(enum_lookup, enum_type, 0, enum_underlying_types)
        return [f"[0] {zero[0]}"] if zero else []
    labels: list[str] = []
    remaining = bits
    width_mask = (1 << int(storage[1:])) - 1
    members: list[tuple[int, str, int]] = []
    for name, raw in value_map.values():
        normalized_raw = normalize_integer_for_storage(raw, storage)
        mask_value = normalized_raw & width_mask
        if mask_value and mask_value & (mask_value - 1) == 0:
            members.append((mask_value, name, raw))
    for mask_value, name, raw in sorted(members):
        if remaining & mask_value:
            labels.append(f"[{raw}] {name}")
            remaining &= ~mask_value
    bit_index = 0
    while remaining:
        if remaining & 1:
            unknown_value = 1 << bit_index
            labels.append(f"[{unknown_value}] <unknown>")
        remaining >>= 1
        bit_index += 1
    return labels


def encode_flags(
    values: list[Any], enum_type: str, member_lookup: dict[str, dict[str, int]]
) -> int:
    """Combine readable scalar flag labels back into one integer mask."""
    result = 0
    members = member_lookup.get(enum_type, {})
    for item in values:
        numeric = parse_enum_label(item)
        if numeric is None and isinstance(item, str):
            numeric = members.get(item.strip())
        if numeric is None:
            raise ValueError(f"invalid {enum_type} flag member: {item!r}")
        result |= numeric
    return result
