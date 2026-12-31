from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from accounts.models import Address, User
from authorization.models import Role, RolePermission, UserRoleAssignment
from cart.models import Cart, CartItem
from catalog.models import Brand, Category, Product, ProductPrice, TaxRate
from inventory.models import Inventory
from store.models import StoreConfig
from .models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from .services import InvalidDestinationError, normalize_destination

ROOT = "/api/v1/shipping/"


# Destination Tests
class DestinationTests(SimpleTestCase):
    def test_postal_normalization_and_validation(self):
        dest = normalize_destination(country=" India ", postal_code=" 001a  b ")
        self.assertEqual(dest["postal_code"], "001A B")
        for value in (12345, True, "x" * 21, "x\x00y"):
            with self.subTest(value=value), self.assertRaises(InvalidDestinationError):
                normalize_destination(country="India", postal_code=value)


# Management Tests
class ManagementTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # Exercise the real role mappings only within the isolated test database.
        call_command("seed_rbac", stdout=StringIO())
        cls.staff = User.objects.create(email="staff@example.com", is_staff=True)
        cls.assignment = UserRoleAssignment.objects.create(
            user=cls.staff, role=Role.objects.get(code="store_manager")
        )
        StoreConfig.objects.create(currency="USD")

    def setUp(self):
        self.client.force_authenticate(self.staff)

    def create(self, resource, **payload):
        response = self.client.post(ROOT + resource + "/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_manage_all_resources(self):
        zone = self.create("zones", name="Domestic")
        rule = self.create("zone-rules", zone=zone["id"], country="India", match_type="COUNTRY_STATE")
        method = self.create("methods", name="Ground")
        rate = self.create("rates", zone=zone["id"], shipping_method=method["id"], base_charge="12.00")
        self.assertEqual(rate["currency"], "USD")
        for resource, row, changes in (
            ("zones", zone, {"priority": 5}),
            ("zone-rules", rule, {"cod_allowed": False}),
            ("methods", method, {"display_order": 7}),
            ("rates", rate, {"base_charge": "18.00"}),
        ):
            with self.subTest(resource=resource):
                url = ROOT + resource + "/" + row["id"] + "/"
                self.assertEqual(self.client.get(url).status_code, 200)
                response = self.client.patch(url, changes, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                for key, value in changes.items():
                    self.assertEqual(response.data[key], value)
                for action, expected in (("deactivate", False), ("activate", True)):
                    response = self.client.post(url + action + "/")
                    self.assertEqual(response.status_code, 200, response.data)
                    self.assertEqual(response.data["is_active"], expected)
        result = self.client.get(ROOT + "rates/?currency=usd&search=Ground&ordering=base_charge&page_size=1")
        self.assertEqual(result.data["count"], 1)
        self.assertEqual(self.client.get(ROOT + "rates/?zone=bad").status_code, 400)
        duplicate = self.client.post(ROOT + "rates/", {
            "zone": zone["id"], "shipping_method": method["id"], "base_charge": "5.00",
        }, format="json")
        self.assertEqual(duplicate.status_code, 400)

    def test_order_manager_read_only_and_unassigned_staff_denied(self):
        self.assignment.role = Role.objects.get(code="order_manager")
        self.assignment.save()
        zone = ShippingZone.objects.create(name="Test", code="test")
        for resource in ("zones", "zone-rules", "methods", "rates"):
            url = ROOT + resource + "/"
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.post(url, {}).status_code, 403)
            self.assertEqual(self.client.patch(f"{url}{zone.pk}/", {}).status_code, 403)
            self.assertEqual(self.client.post(f"{url}{zone.pk}/deactivate/").status_code, 403)
        self.assignment.delete()
        self.assertEqual(self.client.get(ROOT + "zones/").status_code, 403)

    def test_create_and_update_cannot_bypass_activation(self):
        RolePermission.objects.filter(
            role=self.assignment.role, permission__code="shipping.zone.activate"
        ).delete()
        zone = self.create("zones", name="Draft")
        self.assertFalse(zone["is_active"])
        url = ROOT + "zones/" + zone["id"] + "/"
        self.assertEqual(self.client.patch(url, {"is_active": True}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url + "activate/").status_code, 403)
        self.assertEqual(self.client.post(ROOT + "zones/", {
            "name": "Live", "is_active": True,
        }, format="json").status_code, 403)


# Customer Shipping Tests
class CustomerShippingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create(email="buyer@example.com")
        cls.address = Address.objects.create(
            user=cls.user, country="India", state="Goa", city="Panaji", postal_code="00123",
        )
        cls.store = StoreConfig.objects.create(
            currency="USD", delivery_configuration={"free_shipping_threshold": "110.00"}
        )
        tax = TaxRate.objects.create(name="Tax", code="tax", rate_percentage=Decimal("18"))
        product = Product.objects.create(
            name="Bag", sku="BAG", category=Category.objects.create(name="Bags"),
            brand=Brand.objects.create(name="Brand"),
        )
        ProductPrice.objects.create(
            product=product, currency="USD", mrp=Decimal("70"), selling_price=Decimal("50"),
            tax_rate=tax, is_tax_inclusive=False,
        )
        cls.stock = Inventory.objects.create(product=product, quantity=10, track_inventory=True)
        cls.line = CartItem.objects.create(
            cart=Cart.objects.create(user=cls.user), product=product, quantity=2,
        )
        zone = ShippingZone.objects.create(name="India", code="india")
        ShippingZoneRule.objects.create(
            zone=zone, country="India", match_type="EXACT_POSTAL", postal_code="00123",
            cod_allowed=True, estimated_min_days_override=1, estimated_max_days_override=3,
        )
        method = ShippingMethod.objects.create(
            name="Ground", code="ground", is_taxable=True, tax_rate=tax,
            is_tax_inclusive=False, supports_cod=True,
        )
        cls.rate = ShippingRate.objects.create(
            zone=zone, shipping_method=method, currency="USD", base_charge=Decimal("10"),
            cod_fee=Decimal("2"), is_cod_eligible=True,
        )

    def post(self, path, **data):
        return self.client.post(ROOT + path + "/", data, format="json")

    def test_public_coverage_and_invalid_destinations(self):
        destination = {"country": "India", "postal_code": "00123"}
        self.assertTrue(self.post("serviceability", destination=destination).data["is_serviceable"])
        self.assertFalse(self.post("serviceability", destination={"country": "France"}).data["is_serviceable"])
        for invalid in ({}, {"country": "India", "postal_code": 123}):
            self.assertEqual(self.post("serviceability", destination=invalid).status_code, 400)
        self.assertEqual(self.post("serviceability", address_id=self.address.pk).status_code, 401)
        for path in ("available-methods", "quote"):
            self.assertEqual(self.post(path, destination=destination).status_code, 401)

    def test_address_ownership_and_financial_inputs(self):
        other = User.objects.create(email="other@example.com")
        self.client.force_authenticate(other)
        for path in ("serviceability", "available-methods", "quote"):
            extra = {"shipping_method_code": "ground"} if path == "quote" else {}
            self.assertEqual(self.post(path, address_id=self.address.pk, **extra).status_code, 404)
        self.client.force_authenticate(self.user)
        for field in ("currency", "eligible_subtotal", "tax_rate", "shipping_charge", "cod_fee"):
            response = self.post("quote", address_id=self.address.pk, shipping_method_code="ground",
                                 **{field: "0"})
            self.assertEqual(response.status_code, 400)

    def test_live_subtotal_tax_cod_and_free_shipping(self):
        self.client.force_authenticate(self.user)
        data = {"address_id": self.address.pk, "is_cod": True}
        methods = self.post("available-methods", **data)
        self.assertEqual(methods.status_code, 200, methods.data)
        option = methods.data["methods"][0]
        data["shipping_method_id"] = option["shipping_method_id"]
        quote = self.post("quote", **data)
        self.assertEqual(quote.data, option)
        self.assertEqual(option["eligible_subtotal"], "100.00")
        self.assertEqual(option["currency"], "USD")
        self.assertEqual(option["shipping_tax_amount"], "1.80")
        self.assertEqual(option["total_shipping_cost"], "13.80")
        self.assertEqual((option["estimated_min_days"], option["estimated_max_days"]), (1, 3))
        self.line.quantity = 3
        self.line.save()
        free = self.post("quote", **data).data
        self.assertTrue(free["is_free_shipping"])
        self.assertEqual(free["total_shipping_cost"], "2.00")
        self.rate.is_cod_eligible = False
        self.rate.save()
        self.assertEqual(self.post("quote", **data).data["error_code"], "cod_unavailable")

    def test_unavailable_destination_stock_and_empty_cart(self):
        self.client.force_authenticate(self.user)
        response = self.post("quote", destination={"country": "France"}, shipping_method_code="ground")
        self.assertEqual(response.data["error_code"], "unserviceable_destination")
        self.stock.quantity = 0
        self.stock.save()
        data = {"address_id": self.address.pk, "shipping_method_code": "ground"}
        self.assertEqual(self.post("quote", **data).data["error_code"], "cart_unavailable_items")
        self.line.delete()
        self.assertEqual(self.post("quote", **data).data["error_code"], "empty_cart")
