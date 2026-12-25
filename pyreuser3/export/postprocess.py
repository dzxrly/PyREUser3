"""Normalize class names, resolve enum labels, and round floats after raw parsing.

These transformations keep exported JSON readable while preserving enough structure for
later packing.
"""

from __future__ import annotations

from typing import Any

from .tree import has_readable_bitset
from ..enum_codec import (
    decode_flags,
    enum_member_for_value,
    normalize_integer_for_storage,
)
from ..field_codecs import enum_type_candidates, struct_class


class ExporterPostprocessMixin:
    """Clean parsed JSON trees by normalizing enum labels, class names, wrappers, and
    floats.
    """

    def _normalize_to_fixed_enum_type(self, type_name: str) -> str:
        """Normalize to fixed enum type.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            type_name (str): Schema or il2cpp type name being normalized or searched.

        Returns:
            str: Normalized or formatted text.
        """
        if not type_name or not self.enum_lookup:
            return type_name
        for candidate in enum_type_candidates(
            type_name=type_name,
            serializable_to_fixed=self.serializable_to_fixed,
        ):
            if candidate in self.enum_lookup:
                return candidate
        return type_name

    def _format_enum_value(
        self,
        fixed_enum_type: str,
        value: int,
    ) -> Any:
        """Format enum value.

        Exact declared members stay intact; flagged enums are decomposed only when the
        numeric value has no exact member.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            fixed_enum_type (str): Resolved enum type used to interpret a fixed-size numeric field.
            value (int): Value to parse, normalize, compare, or serialize.

        Returns:
            Any: Normalized value ready for the next parse, export, post-processing, or pack step.
        """
        if fixed_enum_type not in self.enum_lookup:
            return value
        underlying_types = getattr(self, "enum_underlying_types", {})
        matched = enum_member_for_value(
            enum_lookup=self.enum_lookup,
            enum_type=fixed_enum_type,
            value=value,
            enum_underlying_types=underlying_types,
        )
        if matched is not None:
            member_name, fixed_value = matched
            return self._id_formatter(
                key=member_name,
                value=fixed_value,
            )
        if fixed_enum_type in getattr(self, "enum_flags", set()):
            return decode_flags(
                enum_lookup=self.enum_lookup,
                enum_type=fixed_enum_type,
                value=value,
                enum_underlying_types=underlying_types,
            )
        if not fixed_enum_type.endswith("_Fixed"):
            return value
        return self._id_formatter(
            key="<unknown>",
            value=normalize_integer_for_storage(
                value=value,
                storage_type=underlying_types.get(fixed_enum_type),
            ),
        )

    @staticmethod
    def _looks_like_class_name(text: str) -> bool:
        """Return whether a type name appears to reference a managed class.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            text (str): Text to normalize or parse.

        Returns:
            bool: True when the inspected value matches the expected schema or metadata pattern; otherwise False.
        """
        return "." in text and not text.startswith("_")

    @staticmethod
    def _class_name_variants(class_name: str | None) -> list[str]:
        """Yield class-name lookup variants that account for namespaces and nested types.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            class_name (str | None): Fully qualified RE_RSZ class name.

        Returns:
            list[str]: Normalized string candidates or exclusion patterns.
        """
        if not class_name:
            return []
        variants = [class_name]
        if class_name.endswith(".cData"):
            variants.append(f"{class_name[:-6]}.cParam")
        elif class_name.endswith(".cParam"):
            variants.append(f"{class_name[:-7]}.cData")
        return variants

    def _resolve_field_enum_hint(
        self, current_class: str | None, field_name: str
    ) -> str | None:
        """Resolve field enum hint.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            current_class (str | None): Current class context used for enum hint resolution.
            field_name (str): Name of the current schema or JSON field.

        Returns:
            str | None: Resolved string when a match is available; otherwise None.
        """
        for class_variant in self._class_name_variants(current_class):
            class_fields = self.class_field_fixed_types.get(class_variant, {})
            fixed_field_type = class_fields.get(field_name)
            if fixed_field_type:
                return fixed_field_type
        return None

    def _resolve_class_default_enum(self, class_name: str | None) -> str | None:
        """Resolve class default enum.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            class_name (str | None): Fully qualified RE_RSZ class name.

        Returns:
            str | None: Resolved string when a match is available; otherwise None.
        """
        for class_variant in self._class_name_variants(class_name):
            enum_type = self.param_type_default_enum.get(class_variant)
            if enum_type is not None:
                return enum_type
        return None

    @staticmethod
    def _is_enum_value_field(field_name: str | None) -> bool:
        """Return whether the input is enum value field.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            field_name (str | None): Name of the current schema or JSON field.

        Returns:
            bool: True when the inspected value matches the expected schema or metadata pattern; otherwise False.
        """
        if not field_name:
            return False
        key = field_name.strip("_").lower()
        return key in {"value", "enumvalue", "fixedid"}

    def _postprocess_enum_nodes(
        self,
        value: Any,
        current_class: str | None = None,
        scalar_enum_hint: str | None = None,
        class_default_enum: str | None = None,
        container_param_rule: tuple[str, str] | None = None,
        field_name: str | None = None,
        output_mode: str = "readable",
    ) -> Any:
        """Walk an exported JSON tree and replace numeric enum fields with readable labels.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            value (Any): Value to parse, normalize, compare, or serialize.
            current_class (str | None): Current class context used for enum hint resolution.
            scalar_enum_hint (str | None): Optional enum hint inherited from the
            surrounding scalar field context.
            class_default_enum (str | None): Default enum type inferred from the
            current class or field context.
            container_param_rule (tuple[str, str] | None): Container
            generic-parameter rule used to infer enum context inside arrays or lists.
            field_name (str | None): Name of the current schema or JSON field.

        Returns:
            Any: Normalized value ready for the next parse, export, post-processing, or pack step.
        """
        if isinstance(value, dict):
            typedb = getattr(self, "typedb", None)
            owner = (
                typedb.class_by_name(name=current_class)
                if typedb is not None and current_class is not None
                else None
            )
            if class_default_enum is None and isinstance(current_class, str):
                class_default_enum = getattr(self, "generic_scalar_rules", {}).get(
                    current_class
                )
            out: dict[str, Any] = {}
            dict_level_enum_hint: str | None = None
            enum_name = value.get("_EnumName")
            fixed_id = value.get("_FixedID")
            if isinstance(enum_name, str) and type(fixed_id) is int:
                # Register enum values through the shared lookup tables so readable
                # labels and numeric packing stay reversible.
                dict_level_enum_hint = self._infer_enum_type_from_member_and_value(
                    member_name=enum_name,
                    value=fixed_id,
                )
            for k, v in value.items():
                field = owner.fields_by_key.get(k) if owner is not None else None
                # Inline structs have no class wrapper in either JSON format.
                # Enter the declared class once, before descending into arrays.
                if field is not None and field.field_type == "Struct":
                    nested = struct_class(
                        field=field,
                        typedb=typedb,
                    )
                    if nested is None:
                        out[k] = v
                        continue
                    class_name = nested.name
                elif (
                    field is None
                    and isinstance(k, str)
                    and (
                        self._looks_like_class_name(text=k)
                        or (typedb is not None and k in typedb.name_to_hash)
                    )
                ):
                    class_name = k
                else:
                    class_name = None
                if class_name is not None:
                    normalized_class = self._normalize_to_fixed_enum_type(
                        type_name=class_name,
                    )
                    key_out = k
                    if field is None and k.endswith("_Serializable"):
                        key_out = normalized_class
                    next_scalar_hint = (
                        normalized_class
                        if normalized_class in self.enum_lookup
                        else None
                    )
                    scalar_rule = getattr(self, "generic_scalar_rules", {}).get(
                        class_name
                    )
                    if scalar_rule is None:
                        scalar_rule = getattr(self, "generic_scalar_rules", {}).get(
                            normalized_class
                        )
                    if scalar_rule is not None:
                        next_scalar_hint = scalar_rule
                        if field is None and output_mode == "readable":
                            key_out = scalar_rule
                    next_container_rule = self.generic_container_rules.get(class_name)
                    if next_container_rule is None:
                        next_container_rule = self.generic_container_rules.get(
                            normalized_class
                        )
                    next_default_enum = self._resolve_class_default_enum(
                        class_name=normalized_class
                    )
                    if scalar_rule is not None:
                        next_default_enum = scalar_rule
                    if (
                        container_param_rule is not None
                        and normalized_class == container_param_rule[0]
                    ):
                        # Register enum values through the shared lookup tables so
                        # readable labels and numeric packing stay reversible.
                        next_default_enum = container_param_rule[1]

                    converted = self._postprocess_enum_nodes(
                        value=v,
                        current_class=(
                            class_name if field is not None else normalized_class
                        ),
                        scalar_enum_hint=next_scalar_hint,
                        class_default_enum=next_default_enum,
                        container_param_rule=next_container_rule,
                        field_name=None,
                        output_mode=output_mode,
                    )
                    if (
                        field is None
                        and output_mode == "readable"
                        and isinstance(converted, dict)
                        and converted.keys() == {"_Value"}
                        and not has_readable_bitset(value=converted["_Value"])
                    ):
                        converted = converted["_Value"]
                    out[key_out] = converted
                    continue

                field_hint = self._resolve_field_enum_hint(
                    current_class=current_class,
                    field_name=k,
                )
                original_name = field.name if field is not None else k
                if field_hint is None and self._is_enum_value_field(
                    field_name=original_name
                ):
                    field_hint = class_default_enum or scalar_enum_hint
                if (
                    field_hint is None
                    and dict_level_enum_hint is not None
                    and original_name.strip("_").lower() == "fixedid"
                ):
                    # Register enum values through the shared lookup tables so readable
                    # labels and numeric packing stay reversible.
                    field_hint = dict_level_enum_hint

                out[k] = self._postprocess_enum_nodes(
                    value=v,
                    current_class=None if field is not None else current_class,
                    scalar_enum_hint=field_hint,
                    class_default_enum=(
                        None if field is not None else class_default_enum
                    ),
                    container_param_rule=container_param_rule,
                    field_name=k if isinstance(k, str) else None,
                    output_mode=output_mode,
                )
            if output_mode == "readable":
                paths = getattr(self, "readable_struct_paths", {}).get(current_class)
                if paths and paths.keys() == out.keys():
                    grouped = {}
                    for key, path in paths.items():
                        target = grouped
                        for part in path[:-1]:
                            target = target.setdefault(part, {})
                        target[path[-1]] = out[key]
                    return grouped
            return out

        if isinstance(value, list):
            # Lists inherit the current enum context for each element because RE
            # Engine arrays share one declared field type.
            return [
                self._postprocess_enum_nodes(
                    value=item,
                    current_class=current_class,
                    scalar_enum_hint=scalar_enum_hint,
                    class_default_enum=class_default_enum,
                    container_param_rule=container_param_rule,
                    field_name=field_name,
                    output_mode=output_mode,
                )
                for item in value
            ]
        if type(value) is int and scalar_enum_hint is not None:
            # Register enum values through the shared lookup tables so readable labels
            # and numeric packing stay reversible.
            return self._format_enum_value(
                fixed_enum_type=scalar_enum_hint,
                value=value,
            )
        return value

    def _finalize_export_tree(self, value: Any) -> Any:
        """Unwrap single-value and enum nodes in the readable export tree.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            value (Any): Value to parse, normalize, compare, or serialize.

        Returns:
            Any: Normalized value ready for the next parse, export, post-processing, or pack step.
        """
        if isinstance(value, dict):
            # The compact tree already omits parser indexes. A field called
            # "index" here belongs to the schema.
            out = {k: self._finalize_export_tree(value=v) for k, v in value.items()}
            if len(out) == 1:
                only_key = next(iter(out))
                if only_key == "value" and not has_readable_bitset(value=out[only_key]):
                    return out[only_key]
                if isinstance(only_key, str) and only_key in self.enum_lookup:
                    return out[only_key]
            return out
        if isinstance(value, list):
            return [self._finalize_export_tree(item) for item in value]
        return value

    def _round_export_floats(self, value: Any) -> Any:
        """Round exported floating-point values for stable and readable JSON output.

        The method keeps parsing, metadata lookup, and JSON shaping explicit so incomplete
        templates can still produce inspectable output.

        Args:
            value (Any): Value to parse, normalize, compare, or serialize.

        Returns:
            Any: Normalized value ready for the next parse, export, post-processing, or pack step.
        """
        if isinstance(value, dict):
            return {k: self._round_export_floats(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._round_export_floats(item) for item in value]
        if isinstance(value, float):
            return round(value, 4)
        return value
