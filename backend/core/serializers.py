"""Shared DRF serializer primitives for MindManthan backend (BCA-4A).

Preserves exact existing validation behavior for all consolidated strict input
serializers (``isinstance(data, dict)``, ``unexpected_fields`` error envelope).

Note: ``cart.serializers.StrictInputSerializer`` intentionally uses
``isinstance(data, Mapping)`` and per-field ``{field: ["This field is not allowed."]}``
errors and is therefore retained independently for backward compatibility.
"""

from __future__ import annotations

from rest_framework import serializers


# Strict Dict Input Serializer
class StrictDictInputSerializer(serializers.Serializer):
    """Reject any client-supplied key outside the serializer's declared fields."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            allowed = set(self.fields.keys())
            unexpected = sorted(set(data.keys()) - allowed)
            if unexpected:
                raise serializers.ValidationError(
                    {"unexpected_fields": [f"Field '{name}' is not allowed." for name in unexpected]}
                )
        return super().to_internal_value(data)
