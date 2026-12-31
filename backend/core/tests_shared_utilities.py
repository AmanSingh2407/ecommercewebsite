"""Focused unit tests for BCA-4A shared utilities (StrictDictInputSerializer & media_assets.http)."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

from django.test import SimpleTestCase
from rest_framework import serializers

from core.serializers import StrictDictInputSerializer
from media_assets.http import media_error_response, streaming_image_response
from media_assets.profile_store_media import MediaPipelineError


# Sample Strict Serializer
class _SampleStrictSerializer(StrictDictInputSerializer):
    name = serializers.CharField(max_length=50)
    count = serializers.IntegerField(min_value=1, required=False, default=1)


# Nested Strict Serializer
class _NestedStrictSerializer(StrictDictInputSerializer):
    item = _SampleStrictSerializer()


# Shared Utilities Tests
class SharedUtilitiesTests(SimpleTestCase):
    def test_strict_dict_input_serializer_accepts_valid_and_rejects_unknown_fields(self):
        ok = _SampleStrictSerializer(data={"name": "Widget"})
        self.assertTrue(ok.is_valid(), ok.errors)
        self.assertEqual(ok.validated_data, {"name": "Widget", "count": 1})

        bad = _SampleStrictSerializer(data={"name": "Widget", "vendor_id": "x", "is_admin": True})
        self.assertFalse(bad.is_valid())
        self.assertEqual(
            bad.errors,
            {"unexpected_fields": ["Field 'is_admin' is not allowed.", "Field 'vendor_id' is not allowed."]},
        )

        # Partial update still rejects unexpected fields
        part = _SampleStrictSerializer(data={"extra": 1}, partial=True)
        self.assertFalse(part.is_valid())
        self.assertIn("unexpected_fields", part.errors)

        # Nested serializer rejects unexpected fields inside nested dict
        nested = _NestedStrictSerializer(data={"item": {"name": "A", "hack": 1}})
        self.assertFalse(nested.is_valid())
        self.assertIn("item", nested.errors)

    def test_compatibility_aliases_inherit_shared_base(self):
        from cart.marketplace_serializers import _StrictCartInputSerializer
        from cart.serializers import StrictInputSerializer
        from catalog.offer_serializers import _StrictOfferInputSerializer
        from checkout.marketplace_serializers import _StrictCheckoutInputSerializer
        from inventory.offer_serializers import _StrictInventoryInputSerializer
        from orders.marketplace_serializers import _StrictOrderInputSerializer
        from payments.marketplace_serializers import _StrictPaymentInputSerializer
        from promotions.marketplace_serializers import _StrictPromoInputSerializer
        from shipping.fulfillment_serializers import _StrictShipmentInputSerializer
        from vendors.notification_preference_serializers import _StrictPrefInputSerializer
        from vendors.serializers import _StrictInputSerializer
        from vendors.store_profile_serializers import _StrictStoreInputSerializer

        for cls in (
            _StrictCartInputSerializer,
            _StrictOfferInputSerializer,
            _StrictCheckoutInputSerializer,
            _StrictInventoryInputSerializer,
            _StrictOrderInputSerializer,
            _StrictPaymentInputSerializer,
            _StrictPromoInputSerializer,
            _StrictShipmentInputSerializer,
            _StrictPrefInputSerializer,
            _StrictInputSerializer,
            _StrictStoreInputSerializer,
        ):
            self.assertTrue(issubclass(cls, StrictDictInputSerializer), cls)

        # Specialized cart.serializers.StrictInputSerializer intentionally stays separate!
        self.assertFalse(issubclass(StrictInputSerializer, StrictDictInputSerializer))

    def test_media_error_response_preserves_caller_envelopes(self):
        exc = MediaPipelineError(
            "Unavailable",
            code="MEDIA_STORAGE_UNAVAILABLE",
            http_status=503,
            blockers=["private_storage_unconfigured"],
        )
        r_seller = media_error_response(exc)
        self.assertEqual(r_seller.status_code, 503)
        self.assertEqual(
            r_seller.data,
            {
                "code": "MEDIA_STORAGE_UNAVAILABLE",
                "detail": "Unavailable",
                "blockers": ["private_storage_unconfigured"],
            },
        )
        r_mkt = media_error_response(exc, error_key="error_code", lowercase_code=True)
        self.assertEqual(r_mkt.status_code, 503)
        self.assertEqual(r_mkt.data["error_code"], "media_storage_unavailable")
        self.assertEqual(r_mkt.data["blockers"], ["private_storage_unconfigured"])

        exc_no_blockers = MediaPipelineError("Bad image", code="INVALID_IMAGE", http_status=400)
        self.assertNotIn("blockers", media_error_response(exc_no_blockers).data)

    def test_streaming_image_response_preserves_headers_and_content_length(self):
        payload = b"hello-sanitized-image"
        sr = SimpleNamespace(
            stream=iter([payload[:5], payload[5:]]),
            content_type="image/png",
            byte_size=len(payload),
            headers={
                "Content-Type": "image/png",
                "Content-Disposition": 'inline; filename="image.png"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'",
            },
        )
        resp = streaming_image_response(sr)
        self.assertEqual(b"".join(resp.streaming_content), payload)
        self.assertEqual(resp["Content-Type"], "image/png")
        self.assertEqual(resp["Content-Length"], str(len(payload)))
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp["Content-Security-Policy"], "default-src 'none'")
        self.assertEqual(resp["Content-Disposition"], 'inline; filename="image.png"')
