from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from .return_models import (
    ReturnEvidence, ReturnInspection, ReturnItem, ReturnRequest, ReverseShipment,
)


# Return Validation Tests
class ReturnValidationTests(SimpleTestCase):
    def test_initial_request(self):
        ReturnRequest().clean()
        for invalid in (ReturnRequest(status="COMPLETED"), ReturnRequest(policy_snapshot=[])):
            with self.assertRaises(ValidationError):
                invalid.clean()

    def test_private_reference(self):
        field = ReturnEvidence._meta.get_field("object_ref")
        field.clean("opaque_123", None)
        for ref in ("https://example.invalid/image", "../image", "/media/proof"):
            with self.assertRaises(ValidationError):
                field.clean(ref, None)

    def test_pickup_snapshot(self):
        with self.assertRaises(ValidationError):
            ReverseShipment(pickup_address_snapshot={}).clean()

    def test_negative_quantities(self):
        for model, name in ((ReturnItem, "approved_quantity"), (ReturnInspection, "accepted_quantity")):
            with self.assertRaises(ValidationError):
                model._meta.get_field(name).clean(-1, None)

