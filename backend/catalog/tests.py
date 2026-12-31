import uuid
from io import BytesIO
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from catalog.models import (
    Category,
    Brand,
    Product,
    ProductImage,
    AttributeDefinition,
    AttributeOption,
    CategoryAttribute,
    ProductVariant,
)
from catalog.services import DynamicAttributeValidationService

User = get_user_model()


# Category API Test Case
class CategoryAPITestCase(APITestCase):
    """
    Comprehensive test suite for Category CRUD APIs:
    - Public visibility (active only)
    - Authorization & permissions enforcement
    - Hierarchy, circular reference, and self-parenting prevention
    - Safe RESTRICT deletion handling (409 Conflict)
    - Search, filtering, and pagination
    """

    def setUp(self):
        # 1. Setup Users
        self.public_client = self.client_class()

        # Regular customer / unauthorized user
        self.regular_user = User.objects.create_user(
            email="customer@example.com",
            password="StrongPassword123!",
            is_active=True,
        )

        # Staff user with catalog.category.manage permission
        self.staff_user = User.objects.create_user(
            email="catalog_admin@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )

        # Setup dynamic permission & role
        self.category_perm, _ = Permission.objects.get_or_create(
            code="catalog.category.manage",
            defaults={"name": "Manage Categories"},
        )
        self.catalog_role, _ = Role.objects.get_or_create(
            code="catalog_manager",
            defaults={"name": "Catalog Manager"},
        )
        RolePermission.objects.get_or_create(
            role=self.catalog_role,
            permission=self.category_perm,
        )
        UserRoleAssignment.objects.get_or_create(
            user=self.staff_user,
            role=self.catalog_role,
            is_active=True,
        )

        # Superuser
        self.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            password="SuperPassword123!",
        )

        # 2. Setup Seed Categories
        self.root_active = Category.objects.create(
            name="Electronics",
            slug="electronics",
            is_active=True,
            display_order=1,
        )
        self.sub_active = Category.objects.create(
            name="Laptops",
            slug="laptops",
            parent=self.root_active,
            is_active=True,
            display_order=1,
        )
        self.inactive_category = Category.objects.create(
            name="Seasonal Clearance",
            slug="seasonal-clearance",
            is_active=False,
            display_order=99,
        )

        self.list_url = reverse("category-list")

    # ------------------------------------------------------------------------
    # PUBLIC ACCESS TESTS
    # ------------------------------------------------------------------------

    def test_public_category_list_returns_active_only(self):
        """Unauthenticated clients only receive active categories."""
        response = self.public_client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data.get("results", response.data)
        returned_slugs = [item["slug"] for item in data]

        self.assertIn("electronics", returned_slugs)
        self.assertIn("laptops", returned_slugs)
        self.assertNotIn("seasonal-clearance", returned_slugs)

    def test_public_category_detail_active_success(self):
        """Unauthenticated clients can view active category details."""
        url = reverse("category-detail", kwargs={"pk": self.root_active.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Electronics")
        self.assertEqual(response.data["slug"], "electronics")

    def test_public_category_detail_inactive_returns_404(self):
        """Unauthenticated clients receive 404 for inactive categories."""
        url = reverse("category-detail", kwargs={"pk": self.inactive_category.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # ------------------------------------------------------------------------
    # AUTHORIZATION & PERMISSION TESTS
    # ------------------------------------------------------------------------

    def test_unauthenticated_post_rejected(self):
        """Unauthenticated POST returns 401 Unauthorized."""
        payload = {"name": "Smartphones"}
        response = self.public_client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthorized_user_post_rejected(self):
        """Authenticated user without 'catalog.category.manage' returns 403 Forbidden."""
        self.client.force_authenticate(user=self.regular_user)
        payload = {"name": "Smartphones"}
        response = self.client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_authorized_staff_create_category(self):
        """Staff with 'catalog.category.manage' can create root and child categories."""
        self.client.force_authenticate(user=self.staff_user)
        payload = {
            "name": "Smartphones",
            "description": "Latest mobile devices",
            "parent": str(self.root_active.id),
            "display_order": 2,
        }
        response = self.client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Smartphones")
        self.assertEqual(response.data["slug"], "smartphones")
        self.assertEqual(response.data["parent"], self.root_active.id)
        self.assertEqual(response.data["parent_name"], "Electronics")

    def test_authorized_staff_can_view_and_filter_inactive_categories(self):
        """Authorized staff can view inactive categories and filter by is_active."""
        self.client.force_authenticate(user=self.staff_user)
        response = self.client.get(f"{self.list_url}?is_active=false")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data.get("results", response.data)
        slugs = [item["slug"] for item in data]
        self.assertIn("seasonal-clearance", slugs)
        self.assertNotIn("electronics", slugs)

    # ------------------------------------------------------------------------
    # HIERARCHY VALIDATION TESTS
    # ------------------------------------------------------------------------

    def test_self_parenting_rejected(self):
        """Attempting to assign a category as its own parent returns 400 Bad Request."""
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("category-detail", kwargs={"pk": self.root_active.id})
        payload = {"parent": str(self.root_active.id)}
        response = self.client.patch(url, payload)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("parent", response.data)

    def test_circular_hierarchy_rejected(self):
        """Attempting to set a descendant as parent returns 400 Bad Request."""
        self.client.force_authenticate(user=self.staff_user)
        # Attempt to set Laptops (child) as parent of Electronics (parent)
        url = reverse("category-detail", kwargs={"pk": self.root_active.id})
        payload = {"parent": str(self.sub_active.id)}
        response = self.client.patch(url, payload)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("parent", response.data)
        self.assertIn("Circular hierarchy detected", str(response.data["parent"]))

    # ------------------------------------------------------------------------
    # DELETION & RESTRICT CONSTRAINT TESTS
    # ------------------------------------------------------------------------

    def test_delete_leaf_category_success(self):
        """Deleting a category with no dependent records returns 204 No Content."""
        self.client.force_authenticate(user=self.staff_user)
        leaf = Category.objects.create(name="Accessories", is_active=True)
        url = reverse("category-detail", kwargs={"pk": leaf.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Category.objects.filter(id=leaf.id).exists())

    def test_delete_category_with_children_returns_409_conflict(self):
        """Deleting a category that has subcategories returns 409 Conflict with guidance."""
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("category-detail", kwargs={"pk": self.root_active.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["error"], "restricted_deletion")
        self.assertIn("subcategories", response.data["message"])

    # ------------------------------------------------------------------------
    # SEARCH & FILTERING TESTS
    # ------------------------------------------------------------------------

    def test_search_by_name_and_slug(self):
        """Search filters categories matching name or slug."""
        response = self.public_client.get(f"{self.list_url}?search=laptop")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["slug"], "laptops")

    def test_filter_by_parent_null_returns_root_categories(self):
        """?parent=null or ?is_root=true returns root categories only."""
        response = self.public_client.get(f"{self.list_url}?parent=null")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        slugs = [c["slug"] for c in data]
        self.assertIn("electronics", slugs)
        self.assertNotIn("laptops", slugs)

    def test_filter_by_parent_id(self):
        """?parent=<id> returns direct children."""
        response = self.public_client.get(f"{self.list_url}?parent={self.root_active.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["slug"], "laptops")


# ============================================================================
# BRAND API TESTS
# ============================================================================

def create_test_image(filename="test.png", format="PNG"):
    file_io = BytesIO()
    image = Image.new("RGB", (10, 10), color="red")
    image.save(file_io, format=format)
    file_io.seek(0)
    return SimpleUploadedFile(filename, file_io.read(), content_type=f"image/{format.lower()}")


# Brand API Test Case
class BrandAPITestCase(APITestCase):
    """
    Comprehensive test suite for Brand CRUD APIs:
    - Public visibility (active only)
    - Authorization & permissions enforcement (catalog.category.manage)
    - Superuser access
    - Safe RESTRICT deletion handling (409 Conflict when products linked)
    - products_count accuracy & query efficiency
    - Search, filtering, ordering, pagination
    - Logo validation (formats & sizes)
    """

    def setUp(self):
        # 1. Setup Clients & Users
        self.public_client = self.client_class()

        self.regular_user = User.objects.create_user(
            email="shopper@example.com",
            password="StrongPassword123!",
            is_active=True,
        )

        self.staff_user = User.objects.create_user(
            email="brand_manager@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )

        # Setup RBAC permission
        self.category_perm, _ = Permission.objects.get_or_create(
            code="catalog.category.manage",
            defaults={"name": "Manage Categories and Brands"},
        )
        self.catalog_role, _ = Role.objects.get_or_create(
            code="catalog_manager",
            defaults={"name": "Catalog Manager"},
        )
        RolePermission.objects.get_or_create(
            role=self.catalog_role,
            permission=self.category_perm,
        )
        UserRoleAssignment.objects.get_or_create(
            user=self.staff_user,
            role=self.catalog_role,
            is_active=True,
        )

        self.superuser = User.objects.create_superuser(
            email="brand_super@example.com",
            password="SuperPassword123!",
        )

        # 2. Setup Seed Data
        self.brand_active1 = Brand.objects.create(
            name="Apple",
            slug="apple",
            description="Innovative electronics",
            is_active=True,
        )
        self.brand_active2 = Brand.objects.create(
            name="Nike",
            slug="nike",
            description="Athletic footwear and apparel",
            is_active=True,
        )
        self.brand_inactive = Brand.objects.create(
            name="Defunct Brand",
            slug="defunct-brand",
            description="No longer operating",
            is_active=False,
        )

        # Link a product to brand_active1
        self.test_cat = Category.objects.create(name="Smartphones", is_active=True)
        self.test_prod = Product.objects.create(
            name="iPhone 15",
            sku="IPH-15-128",
            category=self.test_cat,
            brand=self.brand_active1,
            is_active=True,
        )

        self.list_url = reverse("brand-list")

    # ------------------------------------------------------------------------
    # PUBLIC ACCESS TESTS
    # ------------------------------------------------------------------------

    def test_public_brand_list_active_only(self):
        """Public clients only receive active brands."""
        response = self.public_client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data.get("results", response.data)
        slugs = [item["slug"] for item in data]
        self.assertIn("apple", slugs)
        self.assertIn("nike", slugs)
        self.assertNotIn("defunct-brand", slugs)

    def test_public_brand_detail_active_success(self):
        """Public clients can retrieve active brand details."""
        url = reverse("brand-detail", kwargs={"pk": self.brand_active1.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Apple")
        self.assertEqual(response.data["slug"], "apple")
        self.assertNotIn("website", response.data)

    def test_public_brand_detail_inactive_returns_404(self):
        """Public clients receive 404 for inactive brands."""
        url = reverse("brand-detail", kwargs={"pk": self.brand_inactive.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # ------------------------------------------------------------------------
    # AUTHORIZATION & PERMISSION TESTS
    # ------------------------------------------------------------------------

    def test_unauthenticated_crud_rejected(self):
        """Unauthenticated mutations return 401 Unauthorized."""
        payload = {"name": "Samsung"}
        response = self.public_client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        url = reverse("brand-detail", kwargs={"pk": self.brand_active2.id})
        self.assertEqual(self.public_client.put(url, payload).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.public_client.patch(url, payload).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.public_client.delete(url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthorized_user_crud_rejected(self):
        """Authenticated user without permission returns 403 Forbidden."""
        self.client.force_authenticate(user=self.regular_user)
        payload = {"name": "Samsung"}
        response = self.client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        url = reverse("brand-detail", kwargs={"pk": self.brand_active2.id})
        self.assertEqual(self.client.put(url, payload).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(url, payload).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_authorized_staff_create_brand(self):
        """Staff with 'catalog.category.manage' can create brands."""
        self.client.force_authenticate(user=self.staff_user)
        payload = {
            "name": "Samsung",
            "description": "Global electronics brand",
            "is_active": True,
        }
        response = self.client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Samsung")
        self.assertEqual(response.data["slug"], "samsung")
        self.assertEqual(response.data["products_count"], 0)

    def test_authorized_staff_update_brand(self):
        """Staff can update brand details via PUT and PATCH."""
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("brand-detail", kwargs={"pk": self.brand_active2.id})

        # PATCH partial update
        patch_res = self.client.patch(url, {"description": "Updated sports description"})
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["description"], "Updated sports description")

        # PUT full update
        put_payload = {
            "name": "Nike Inc.",
            "slug": "nike-inc",
            "description": "Just Do It",
            "is_active": True,
        }
        put_res = self.client.put(url, put_payload)
        self.assertEqual(put_res.status_code, status.HTTP_200_OK)
        self.assertEqual(put_res.data["name"], "Nike Inc.")
        self.assertEqual(put_res.data["slug"], "nike-inc")

    def test_superuser_full_access(self):
        """Superuser has unhindered access to brand management."""
        self.client.force_authenticate(user=self.superuser)
        payload = {"name": "Sony"}
        response = self.client.post(self.list_url, payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Sony")

    def test_authorized_staff_view_and_filter_inactive_brands(self):
        """Staff can view inactive brands and filter with ?is_active=false."""
        self.client.force_authenticate(user=self.staff_user)
        response = self.client.get(f"{self.list_url}?is_active=false")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data.get("results", response.data)
        slugs = [b["slug"] for b in data]
        self.assertIn("defunct-brand", slugs)
        self.assertNotIn("apple", slugs)

    # ------------------------------------------------------------------------
    # RESTRICT DELETION & INTEGRITY TESTS
    # ------------------------------------------------------------------------

    def test_delete_brand_with_linked_products_returns_409(self):
        """Deleting a brand with linked products returns 409 Conflict with explanation."""
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("brand-detail", kwargs={"pk": self.brand_active1.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["error"], "restricted_deletion")
        self.assertIn("1 products", response.data["message"])

    def test_delete_brand_without_products_success(self):
        """Deleting a brand with no linked products returns 204 No Content."""
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("brand-detail", kwargs={"pk": self.brand_active2.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Brand.objects.filter(id=self.brand_active2.id).exists())

    # ------------------------------------------------------------------------
    # PRODUCTS_COUNT & QUERY OPTIMIZATION TESTS
    # ------------------------------------------------------------------------

    def test_products_count_accuracy(self):
        """products_count accurately reflects number of linked products."""
        url1 = reverse("brand-detail", kwargs={"pk": self.brand_active1.id})
        res1 = self.public_client.get(url1)
        self.assertEqual(res1.data["products_count"], 1)

        url2 = reverse("brand-detail", kwargs={"pk": self.brand_active2.id})
        res2 = self.public_client.get(url2)
        self.assertEqual(res2.data["products_count"], 0)

    # ------------------------------------------------------------------------
    # SEARCH, FILTERING, ORDERING & PAGINATION
    # ------------------------------------------------------------------------

    def test_search_by_name_and_slug(self):
        """Search filters brands by name or slug substring."""
        response = self.public_client.get(f"{self.list_url}?search=appl")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["slug"], "apple")

    def test_filter_by_exact_slug(self):
        """?slug=<slug> performs exact slug lookup."""
        response = self.public_client.get(f"{self.list_url}?slug=nike")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "Nike")

    def test_ordering_by_name_and_created_at(self):
        """Results order properly by name ascending and created_at descending."""
        res_asc = self.public_client.get(f"{self.list_url}?ordering=name")
        data_asc = res_asc.data.get("results", res_asc.data)
        names_asc = [b["name"] for b in data_asc]
        self.assertEqual(names_asc, sorted(names_asc))

    # ------------------------------------------------------------------------
    # LOGO VALIDATION TESTS
    # ------------------------------------------------------------------------

    def test_logo_validation_invalid_format_rejected(self):
        """Uploading unsupported logo format (e.g. .exe) returns 400 Bad Request."""
        self.client.force_authenticate(user=self.staff_user)
        bad_file = SimpleUploadedFile("logo.exe", b"binary content", content_type="application/octet-stream")
        payload = {"name": "BadBrand", "logo": bad_file}
        response = self.client.post(self.list_url, payload, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("logo", response.data)

    def test_logo_validation_valid_format_accepted(self):
        """Uploading valid image logo (.png) returns 201 Created."""
        self.client.force_authenticate(user=self.staff_user)
        good_logo = create_test_image("brand_logo.png")
        payload = {"name": "GoodBrand", "logo": good_logo}
        response = self.client.post(self.list_url, payload, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "GoodBrand")
        self.assertTrue(bool(response.data["logo"]))


# ============================================================================
# PRODUCT API TESTS
# ============================================================================

# Product API Test Case
class ProductAPITestCase(APITestCase):
    """
    Comprehensive test suite for Product CRUD APIs:
    - Public visibility: active products only, active category & ancestor chain, active brand
    - Granular permissions: catalog.product.view, .create, .update, .delete
    - Inactive products returning 404 to public users
    - SKU normalization & duplicate rejection
    - JSON attributes validation
    - Filtering, searching, ordering, and pagination
    - N+1 query optimization verification
    - Superuser full access bypass
    """

    def setUp(self):
        # 1. Setup Clients & Users
        self.public_client = self.client_class()

        self.regular_user = User.objects.create_user(
            email="shopper_prod@example.com",
            password="StrongPassword123!",
            is_active=True,
        )

        # Permissions
        self.perm_view, _ = Permission.objects.get_or_create(
            code="catalog.product.view", defaults={"name": "View Products"}
        )
        self.perm_create, _ = Permission.objects.get_or_create(
            code="catalog.product.create", defaults={"name": "Create Products"}
        )
        self.perm_update, _ = Permission.objects.get_or_create(
            code="catalog.product.update", defaults={"name": "Update Products"}
        )
        self.perm_delete, _ = Permission.objects.get_or_create(
            code="catalog.product.delete", defaults={"name": "Delete Products"}
        )

        # Staff Viewer
        self.staff_viewer = User.objects.create_user(
            email="staff_viewer@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        role_viewer, _ = Role.objects.get_or_create(code="prod_viewer", defaults={"name": "Product Viewer"})
        RolePermission.objects.get_or_create(role=role_viewer, permission=self.perm_view)
        UserRoleAssignment.objects.get_or_create(user=self.staff_viewer, role=role_viewer, is_active=True)

        # Staff Creator
        self.staff_creator = User.objects.create_user(
            email="staff_creator@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        role_creator, _ = Role.objects.get_or_create(code="prod_creator", defaults={"name": "Product Creator"})
        RolePermission.objects.get_or_create(role=role_creator, permission=self.perm_create)
        UserRoleAssignment.objects.get_or_create(user=self.staff_creator, role=role_creator, is_active=True)

        # Staff Editor
        self.staff_editor = User.objects.create_user(
            email="staff_editor@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        role_editor, _ = Role.objects.get_or_create(code="prod_editor", defaults={"name": "Product Editor"})
        RolePermission.objects.get_or_create(role=role_editor, permission=self.perm_update)
        UserRoleAssignment.objects.get_or_create(user=self.staff_editor, role=role_editor, is_active=True)

        # Staff Admin (all permissions)
        self.staff_admin = User.objects.create_user(
            email="staff_admin@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        role_admin, _ = Role.objects.get_or_create(code="prod_admin", defaults={"name": "Product Admin"})
        for p in [self.perm_view, self.perm_create, self.perm_update, self.perm_delete]:
            RolePermission.objects.get_or_create(role=role_admin, permission=p)
        UserRoleAssignment.objects.get_or_create(user=self.staff_admin, role=role_admin, is_active=True)

        # Superuser
        self.superuser = User.objects.create_superuser(
            email="prod_super@example.com",
            password="SuperPassword123!",
        )

        # 2. Setup Category Hierarchy & Brands
        self.root_active = Category.objects.create(name="Electronics", slug="electronics", is_active=True)
        self.child_active = Category.objects.create(name="Phones", slug="phones", parent=self.root_active, is_active=True)

        self.root_inactive = Category.objects.create(name="Fashion", slug="fashion", is_active=False)
        self.child_under_inactive = Category.objects.create(name="Shoes", slug="shoes", parent=self.root_inactive, is_active=True)

        self.brand_active = Brand.objects.create(name="Apple", slug="apple", is_active=True)
        self.brand_inactive = Brand.objects.create(name="OldBrand", slug="oldbrand", is_active=False)

        # 3. Setup Seed Products
        self.prod_active_1 = Product.objects.create(
            name="iPhone 15 Pro",
            slug="iphone-15-pro",
            sku="IPHONE-15-PRO",
            category=self.child_active,
            brand=self.brand_active,
            attributes={"color": "Titanium", "storage": "256GB"},
            is_active=True,
            is_featured=True,
        )
        self.prod_active_2 = Product.objects.create(
            name="Generic Power Bank",
            slug="generic-power-bank",
            sku="POWER-BANK-10K",
            category=self.root_active,
            brand=None,
            is_active=True,
            is_featured=False,
        )
        self.prod_inactive = Product.objects.create(
            name="Prototype Phone",
            slug="prototype-phone",
            sku="PROTO-001",
            category=self.child_active,
            brand=self.brand_active,
            is_active=False,
            is_featured=False,
        )
        self.prod_under_inactive_cat = Product.objects.create(
            name="Running Shoes",
            slug="running-shoes",
            sku="RUN-SHOES-01",
            category=self.child_under_inactive,
            brand=None,
            is_active=True,
            is_featured=False,
        )
        self.prod_with_inactive_brand = Product.objects.create(
            name="Vintage Gadget",
            slug="vintage-gadget",
            sku="VINTAGE-001",
            category=self.child_active,
            brand=self.brand_inactive,
            is_active=True,
            is_featured=False,
        )

        self.list_url = reverse("product-list")

    # ------------------------------------------------------------------------
    # PUBLIC VISIBILITY TESTS
    # ------------------------------------------------------------------------

    def test_public_list_active_products_only(self):
        """Public list endpoint returns only active products under fully active category hierarchy and active brand."""
        response = self.public_client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        skus = [p["sku"] for p in data]

        self.assertIn("IPHONE-15-PRO", skus)
        self.assertIn("POWER-BANK-10K", skus)
        self.assertNotIn("PROTO-001", skus, "Inactive products must not appear in public listing")
        self.assertNotIn("RUN-SHOES-01", skus, "Products under inactive ancestor categories must not appear")
        self.assertNotIn("VINTAGE-001", skus, "Products with inactive brands must not appear")

    def test_public_retrieve_active_product(self):
        """Public client can retrieve an active product detail."""
        url = reverse("product-detail", kwargs={"pk": self.prod_active_1.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["sku"], "IPHONE-15-PRO")
        self.assertEqual(response.data["category_name"], "Phones")
        self.assertEqual(response.data["brand_name"], "Apple")

    def test_public_retrieve_inactive_product_returns_404(self):
        """Public client accessing an inactive product receives 404 Not Found."""
        url = reverse("product-detail", kwargs={"pk": self.prod_inactive.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_retrieve_product_under_inactive_ancestor_category_returns_404(self):
        """Product whose parent category is inactive returns 404 to public users."""
        url = reverse("product-detail", kwargs={"pk": self.prod_under_inactive_cat.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_retrieve_product_with_inactive_brand_returns_404(self):
        """Product associated with an inactive brand returns 404 to public users."""
        url = reverse("product-detail", kwargs={"pk": self.prod_with_inactive_brand.id})
        response = self.public_client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # ------------------------------------------------------------------------
    # STAFF VISIBILITY & FILTERING
    # ------------------------------------------------------------------------

    def test_staff_with_view_permission_sees_all_products(self):
        """Staff with catalog.product.view can list and retrieve all products including inactive."""
        self.client.force_authenticate(user=self.staff_viewer)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        skus = [p["sku"] for p in data]

        self.assertIn("IPHONE-15-PRO", skus)
        self.assertIn("PROTO-001", skus)
        self.assertIn("RUN-SHOES-01", skus)
        self.assertIn("VINTAGE-001", skus)

    def test_staff_with_view_permission_can_filter_is_active_false(self):
        """Staff with catalog.product.view can filter with ?is_active=false."""
        self.client.force_authenticate(user=self.staff_viewer)
        response = self.client.get(f"{self.list_url}?is_active=false")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        skus = [p["sku"] for p in data]
        self.assertIn("PROTO-001", skus)
        self.assertNotIn("IPHONE-15-PRO", skus)

    def test_staff_with_view_permission_can_retrieve_inactive_product(self):
        """Staff with catalog.product.view can retrieve detail of an inactive product."""
        self.client.force_authenticate(user=self.staff_viewer)
        url = reverse("product-detail", kwargs={"pk": self.prod_inactive.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["sku"], "PROTO-001")

    # ------------------------------------------------------------------------
    # AUTHORIZATION & PERMISSIONS TESTS
    # ------------------------------------------------------------------------

    def test_unauthenticated_mutations_return_401(self):
        """Unauthenticated write requests return HTTP 401 Unauthorized."""
        payload = {"name": "New Prod", "sku": "NEW-001", "category": str(self.root_active.id)}
        res_post = self.public_client.post(self.list_url, payload, format="json")
        self.assertEqual(res_post.status_code, status.HTTP_401_UNAUTHORIZED)

        detail_url = reverse("product-detail", kwargs={"pk": self.prod_active_1.id})
        res_patch = self.public_client.patch(detail_url, {"name": "Updated"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_401_UNAUTHORIZED)

        res_delete = self.public_client.delete(detail_url)
        self.assertEqual(res_delete.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthorized_user_mutations_return_403(self):
        """Authenticated users lacking required permissions return HTTP 403 Forbidden."""
        self.client.force_authenticate(user=self.regular_user)
        payload = {"name": "New Prod", "sku": "NEW-001", "category": str(self.root_active.id)}
        res_post = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)

        detail_url = reverse("product-detail", kwargs={"pk": self.prod_active_1.id})
        res_patch = self.client.patch(detail_url, {"name": "Updated"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)

        res_delete = self.client.delete(detail_url)
        self.assertEqual(res_delete.status_code, status.HTTP_403_FORBIDDEN)

    def test_product_creation_by_authorized_staff(self):
        """Staff with catalog.product.create can create a product."""
        self.client.force_authenticate(user=self.staff_creator)
        payload = {
            "name": "MacBook Pro 16",
            "sku": "mbp-16-m3",
            "category": str(self.root_active.id),
            "brand": str(self.brand_active.id),
            "attributes": {"chip": "M3 Max", "ram": "64GB"},
            "is_active": True,
            "is_featured": True,
        }
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "MacBook Pro 16")
        self.assertEqual(response.data["sku"], "MBP-16-M3", "SKU must be normalized to uppercase")
        self.assertEqual(response.data["slug"], "macbook-pro-16", "Slug auto-generated from name")
        self.assertEqual(response.data["attributes"]["chip"], "M3 Max")

    def test_product_creation_duplicate_sku_rejected(self):
        """Creating a product with an existing SKU returns 400 Bad Request."""
        self.client.force_authenticate(user=self.staff_creator)
        payload = {
            "name": "Duplicate Phone",
            "sku": "iphone-15-pro",  # already exists as uppercase
            "category": str(self.root_active.id),
        }
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sku", response.data)

    def test_product_creation_invalid_attributes_rejected(self):
        """Attributes must be a valid JSON dictionary."""
        self.client.force_authenticate(user=self.staff_creator)
        payload = {
            "name": "Bad Attr Prod",
            "sku": "BAD-ATTR-01",
            "category": str(self.root_active.id),
            "attributes": "not-a-dict",
        }
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("attributes", response.data)

    def test_product_update_by_authorized_staff(self):
        """Staff with catalog.product.update can update product fields."""
        self.client.force_authenticate(user=self.staff_editor)
        url = reverse("product-detail", kwargs={"pk": self.prod_active_1.id})
        response = self.client.patch(url, {"short_description": "Flagship iPhone"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["short_description"], "Flagship iPhone")

    def test_product_delete_by_authorized_staff(self):
        """Staff with catalog.product.delete can delete a product."""
        self.client.force_authenticate(user=self.staff_admin)
        url = reverse("product-detail", kwargs={"pk": self.prod_active_2.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Product.objects.filter(id=self.prod_active_2.id).exists())

    def test_superuser_can_perform_all_operations(self):
        """Superuser can perform create, update, and delete without specific role."""
        self.client.force_authenticate(user=self.superuser)
        # Create
        payload = {
            "name": "Super Product",
            "sku": "SUPER-001",
            "category": str(self.root_active.id),
        }
        res_create = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        prod_id = res_create.data["id"]

        # Update
        detail_url = reverse("product-detail", kwargs={"pk": prod_id})
        res_update = self.client.patch(detail_url, {"name": "Super Product Updated"}, format="json")
        self.assertEqual(res_update.status_code, status.HTTP_200_OK)

        # Delete
        res_delete = self.client.delete(detail_url)
        self.assertEqual(res_delete.status_code, status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------------
    # SEARCH, FILTERING, ORDERING & QUERY OPTIMIZATION
    # ------------------------------------------------------------------------

    def test_search_by_sku_and_name(self):
        """Search filters products by SKU or name."""
        response = self.public_client.get(f"{self.list_url}?search=IPHONE")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["sku"], "IPHONE-15-PRO")

    def test_filter_by_category_and_featured(self):
        """Filtering by category UUID and is_featured works accurately."""
        response = self.public_client.get(f"{self.list_url}?category={self.child_active.id}&is_featured=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["sku"], "IPHONE-15-PRO")

    def test_filter_by_exact_slug(self):
        """?slug=<slug> performs exact slug lookup."""
        response = self.public_client.get(f"{self.list_url}?slug=iphone-15-pro")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "iPhone 15 Pro")

    def test_ordering_by_name(self):
        """Ordering by name ascending sorts results alphabetically."""
        response = self.public_client.get(f"{self.list_url}?ordering=name")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("results", response.data)
        names = [p["name"] for p in data]
        self.assertEqual(names, sorted(names))

    def test_query_count_optimization_n_plus_one_prevention(self):
        """Listing products with integrated pricing and variants executes constant O(1) queries."""
        # Create an image for prod_active_1 (products without variants)
        img_file = create_test_image("prod1_img.png")
        ProductImage.objects.create(product=self.prod_active_1, image=img_file, is_primary=True)

        with CaptureQueriesContext(connection) as ctx_base:
            response = self.public_client.get(self.list_url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Bounded O(1) queries: StoreConfig, active category tree, pagination count,
        # product SELECT, images prefetch, catalog_prices prefetch, variants prefetch.
        self.assertLessEqual(len(ctx_base.captured_queries), 7)

        # Add variant + variant image + additional products with variants and verify zero N+1 growth
        ProductVariant.objects.create(
            product=self.prod_active_1,
            sku="IPHONE-15-PRO-256",
            attributes={"storage": "256gb"},
            is_active=True,
        )
        with CaptureQueriesContext(connection) as ctx_one_var:
            resp_one_var = self.public_client.get(self.list_url)
            self.assertEqual(resp_one_var.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(ctx_one_var.captured_queries), 9)

        for idx in range(4):
            extra_prod = Product.objects.create(
                name=f"Scale Phone {idx}",
                sku=f"SCALE-PHONE-{idx}",
                category=self.child_active,
                brand=self.brand_active,
                is_active=True,
            )
            ProductVariant.objects.create(
                product=extra_prod,
                sku=f"SCALE-PHONE-{idx}-V1",
                attributes={"storage": "128gb"},
                is_active=True,
            )

        with CaptureQueriesContext(connection) as ctx_many_vars:
            resp_many_vars = self.public_client.get(self.list_url)
            self.assertEqual(resp_many_vars.status_code, status.HTTP_200_OK)

        self.assertEqual(len(ctx_many_vars.captured_queries), len(ctx_one_var.captured_queries))


# ============================================================================
# PRODUCT IMAGE API TESTS
# ============================================================================

# Product Image API Test Case
class ProductImageAPITestCase(APITestCase):
    """
    Comprehensive test suite for Product Image management APIs:
    - GET /products/{id}/images/
    - POST /products/{id}/images/
    - PATCH /products/{id}/images/{image_id}/
    - DELETE /products/{id}/images/{image_id}/
    - POST /products/{id}/images/{image_id}/set-primary/
    - Permissions: catalog.product.update for mutations
    - Image format & size validation
    - Storage cleanup on deletion
    - Atomic primary image switching
    - Cross-product isolation protection
    """

    def setUp(self):
        self.public_client = self.client_class()

        self.regular_user = User.objects.create_user(
            email="shopper_img@example.com",
            password="StrongPassword123!",
            is_active=True,
        )

        self.perm_update, _ = Permission.objects.get_or_create(
            code="catalog.product.update", defaults={"name": "Update Products"}
        )
        self.staff_editor = User.objects.create_user(
            email="staff_editor_img@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        role_editor, _ = Role.objects.get_or_create(code="img_editor", defaults={"name": "Image Editor"})
        RolePermission.objects.get_or_create(role=role_editor, permission=self.perm_update)
        UserRoleAssignment.objects.get_or_create(user=self.staff_editor, role=role_editor, is_active=True)

        self.category = Category.objects.create(name="Gadgets", slug="gadgets", is_active=True)
        self.product = Product.objects.create(
            name="Smart Watch",
            slug="smart-watch",
            sku="WATCH-001",
            category=self.category,
            is_active=True,
        )
        self.other_product = Product.objects.create(
            name="Fitness Band",
            slug="fitness-band",
            sku="BAND-001",
            category=self.category,
            is_active=True,
        )

        self.images_url = reverse("product-images", kwargs={"pk": self.product.id})

    def test_public_can_list_images_for_active_product(self):
        """Public users can view images belonging to an active product."""
        img = create_test_image("watch1.png")
        ProductImage.objects.create(product=self.product, image=img, is_primary=True, alt_text="Watch front")

        response = self.public_client.get(self.images_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["alt_text"], "Watch front")
        self.assertTrue(response.data[0]["is_primary"])

    def test_public_cannot_list_images_for_inactive_product(self):
        """Public users receive 404 when requesting images for an inactive product."""
        self.product.is_active = False
        self.product.save()

        response = self.public_client.get(self.images_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_cannot_upload_image(self):
        """Unauthenticated image upload returns 401 Unauthorized."""
        img = create_test_image("test_upload.png")
        response = self.public_client.post(self.images_url, {"image": img}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthorized_user_cannot_upload_image(self):
        """User without catalog.product.update returns 403 Forbidden."""
        self.client.force_authenticate(user=self.regular_user)
        img = create_test_image("test_upload.png")
        response = self.client.post(self.images_url, {"image": img}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_authorized_staff_can_upload_image(self):
        """Staff with catalog.product.update can upload a product image."""
        self.client.force_authenticate(user=self.staff_editor)
        img = create_test_image("smartwatch.png")
        payload = {
            "image": img,
            "alt_text": "Smart Watch Front View",
            "is_primary": True,
            "display_order": 1,
        }
        response = self.client.post(self.images_url, payload, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["alt_text"], "Smart Watch Front View")
        self.assertTrue(response.data["is_primary"])
        self.assertEqual(response.data["display_order"], 1)
        self.assertTrue(bool(response.data["image"]))

    def test_upload_invalid_image_format_rejected(self):
        """Uploading unsupported format (.txt) returns 400 Bad Request."""
        self.client.force_authenticate(user=self.staff_editor)
        bad_file = SimpleUploadedFile("bad.txt", b"plain text", content_type="text/plain")
        response = self.client.post(self.images_url, {"image": bad_file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("image", response.data)

    def test_patch_image_metadata(self):
        """Staff can update image metadata (alt_text, display_order)."""
        self.client.force_authenticate(user=self.staff_editor)
        img = create_test_image("watch_side.png")
        db_img = ProductImage.objects.create(product=self.product, image=img, alt_text="Side")

        url = reverse("product-image-detail", kwargs={"pk": self.product.id, "image_id": db_img.id})
        response = self.client.patch(url, {"alt_text": "Updated Side View", "display_order": 3}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["alt_text"], "Updated Side View")
        self.assertEqual(response.data["display_order"], 3)

    def test_atomic_set_primary_image(self):
        """Setting an image as primary atomically unsets the previous primary image."""
        self.client.force_authenticate(user=self.staff_editor)
        img1 = create_test_image("img1.png")
        img2 = create_test_image("img2.png")

        db_img1 = ProductImage.objects.create(product=self.product, image=img1, is_primary=True)
        db_img2 = ProductImage.objects.create(product=self.product, image=img2, is_primary=False)

        set_primary_url = reverse(
            "product-set-primary-image", kwargs={"pk": self.product.id, "image_id": db_img2.id}
        )
        response = self.client.post(set_primary_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_primary"])

        db_img1.refresh_from_db()
        db_img2.refresh_from_db()
        self.assertFalse(db_img1.is_primary, "Previous primary image must be unmarked")
        self.assertTrue(db_img2.is_primary, "Target image must be marked primary")

    def test_delete_image_and_file_cleanup(self):
        """Deleting an image deletes the database record and cleans up the physical media file."""
        self.client.force_authenticate(user=self.staff_editor)
        img = create_test_image("delete_me.png")
        db_img = ProductImage.objects.create(product=self.product, image=img)
        file_path = db_img.image.name
        self.assertTrue(default_storage.exists(file_path))

        url = reverse("product-image-detail", kwargs={"pk": self.product.id, "image_id": db_img.id})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.assertFalse(ProductImage.objects.filter(id=db_img.id).exists())
        self.assertFalse(default_storage.exists(file_path), "Physical image file must be deleted from storage")

    def test_cross_product_image_isolation_returns_404(self):
        """Attempting to mutate an image belonging to another product returns 404 Not Found."""
        self.client.force_authenticate(user=self.staff_editor)
        img = create_test_image("other_band.png")
        other_img = ProductImage.objects.create(product=self.other_product, image=img)

        # Attempt to access other_product's image through self.product's endpoint
        url = reverse("product-image-detail", kwargs={"pk": self.product.id, "image_id": other_img.id})
        res_patch = self.client.patch(url, {"alt_text": "Hacked"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_404_NOT_FOUND)

        res_delete = self.client.delete(url)
        self.assertEqual(res_delete.status_code, status.HTTP_404_NOT_FOUND)


# Dynamic Catalog And Variant API Test Case
class DynamicCatalogAndVariantAPITestCase(APITestCase):
    """
    Comprehensive test suite for Phase 2-9: Dynamic Attributes, Categories,
    Validation Service, Product Variants, Configuration API, and Dynamic Filtering.
    """

    def setUp(self):
        # 1. Setup Users
        self.superuser = User.objects.create_superuser(
            email="superadmin@mindmanthan.com",
            password="SuperPassword123!",
        )
        self.staff_user = User.objects.create_user(
            email="catalog_staff@mindmanthan.com",
            password="StaffPassword123!",
            is_active=True,
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            email="shopper@mindmanthan.com",
            password="CustomerPassword123!",
            is_active=True,
        )

        # Permissions
        cat_perm, _ = Permission.objects.get_or_create(code="catalog.category.manage", defaults={"name": "Manage Cat"})
        prod_create_perm, _ = Permission.objects.get_or_create(code="catalog.product.create", defaults={"name": "Create Prod"})
        prod_update_perm, _ = Permission.objects.get_or_create(code="catalog.product.update", defaults={"name": "Update Prod"})
        prod_view_perm, _ = Permission.objects.get_or_create(code="catalog.product.view", defaults={"name": "View Prod"})

        role, _ = Role.objects.get_or_create(code="full_catalog_manager", defaults={"name": "Full Manager"})
        for p in [cat_perm, prod_create_perm, prod_update_perm, prod_view_perm]:
            RolePermission.objects.get_or_create(role=role, permission=p)

        UserRoleAssignment.objects.get_or_create(user=self.staff_user, role=role, is_active=True)

        # 2. Setup Category & Brand
        self.category = Category.objects.create(name="Smartphones", slug="smartphones", is_active=True)
        self.brand = Brand.objects.create(name="TechCorp", slug="techcorp", is_active=True)

        # 3. Setup Attribute Definitions
        self.attr_color = AttributeDefinition.objects.create(
            name="Color",
            code="color",
            data_type=AttributeDefinition.DataType.SELECT,
        )
        self.opt_black = AttributeOption.objects.create(
            attribute=self.attr_color,
            label="Black",
            value="black",
            display_order=1,
            is_active=True,
        )
        self.opt_silver = AttributeOption.objects.create(
            attribute=self.attr_color,
            label="Silver",
            value="silver",
            display_order=2,
            is_active=True,
        )
        self.opt_inactive = AttributeOption.objects.create(
            attribute=self.attr_color,
            label="Discontinued Red",
            value="red",
            display_order=3,
            is_active=False,
        )

        self.attr_ram = AttributeDefinition.objects.create(
            name="RAM",
            code="ram",
            data_type=AttributeDefinition.DataType.SELECT,
            unit="GB",
        )
        self.opt_ram_8 = AttributeOption.objects.create(
            attribute=self.attr_ram,
            label="8GB",
            value="8gb",
            display_order=1,
        )
        self.opt_ram_16 = AttributeOption.objects.create(
            attribute=self.attr_ram,
            label="16GB",
            value="16gb",
            display_order=2,
        )

        self.attr_warranty = AttributeDefinition.objects.create(
            name="Warranty Years",
            code="warranty_years",
            data_type=AttributeDefinition.DataType.INTEGER,
            unit="Years",
        )

        self.attr_is_5g = AttributeDefinition.objects.create(
            name="Supports 5G",
            code="is_5g",
            data_type=AttributeDefinition.DataType.BOOLEAN,
        )

        # 4. Map Category Attributes
        # color: variant attribute, required
        self.ca_color = CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_color,
            is_required=True,
            is_filterable=True,
            is_variant_attribute=True,
            display_order=1,
        )
        # ram: variant attribute, optional
        self.ca_ram = CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_ram,
            is_required=False,
            is_filterable=True,
            is_variant_attribute=True,
            display_order=2,
        )
        # warranty_years: specification, optional
        self.ca_warranty = CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_warranty,
            is_required=False,
            is_filterable=True,
            is_variant_attribute=False,
            display_order=3,
        )
        # is_5g: specification, required
        self.ca_5g = CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_is_5g,
            is_required=True,
            is_filterable=True,
            is_variant_attribute=False,
            display_order=4,
        )

    # ------------------------------------------------------------------------
    # 1. ATTRIBUTE DEFINITION & OPTIONS CRUD
    # ------------------------------------------------------------------------

    def test_attribute_definition_crud(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("attribute-list")

        # Create
        res = self.client.post(
            url,
            {
                "name": "Screen Size",
                "code": "screen_size",
                "data_type": "decimal",
                "unit": "inches",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        attr_id = res.data["id"]

        # Duplicate code rejected
        res_dup = self.client.post(
            url,
            {"name": "Screen Again", "code": "screen_size", "data_type": "decimal"},
            format="json",
        )
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Retrieve
        detail_url = reverse("attribute-detail", kwargs={"pk": attr_id})
        res_detail = self.client.get(detail_url)
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data["code"], "screen_size")

    def test_attribute_option_unique_per_attribute(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("attribute-option-list")

        # Duplicate value for same attribute rejected
        res = self.client.post(
            url,
            {"attribute": self.attr_color.id, "label": "Another Black", "value": "black"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # ------------------------------------------------------------------------
    # 2. DYNAMIC CATEGORY CONFIGURATION API
    # ------------------------------------------------------------------------

    def test_category_configuration_api(self):
        """Dynamic configuration API returns complete schema for frontend form generation."""
        url = reverse("category-configuration", kwargs={"pk": self.category.id})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.data
        self.assertEqual(data["category_slug"], "smartphones")
        attr_codes = [a["code"] for a in data["attributes"]]
        self.assertIn("color", attr_codes)
        self.assertIn("ram", attr_codes)
        self.assertIn("warranty_years", attr_codes)
        self.assertIn("is_5g", attr_codes)

        # Color options should contain only active options (black, silver), not inactive (red)
        color_spec = next(a for a in data["attributes"] if a["code"] == "color")
        self.assertTrue(color_spec["is_variant_attribute"])
        self.assertTrue(color_spec["is_required"])
        option_values = [opt["value"] for opt in color_spec["options"]]
        self.assertIn("black", option_values)
        self.assertIn("silver", option_values)
        self.assertNotIn("red", option_values, "Inactive option must not appear in dynamic form options")

    # ------------------------------------------------------------------------
    # 3. DYNAMIC ATTRIBUTE VALIDATION (PRODUCT LEVEL)
    # ------------------------------------------------------------------------

    def test_product_creation_dynamic_validation_success(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("product-list")

        # Valid payload with required attributes (color, is_5g) and optional (warranty_years=0)
        payload = {
            "name": "Pro Phone X",
            "sku": "PHONE-PRO-X",
            "category": str(self.category.id),
            "brand": str(self.brand.id),
            "attributes": {
                "color": "black",
                "is_5g": True,
                "warranty_years": 0,  # Valid zero value must be preserved
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["attributes"]["warranty_years"], 0)
        self.assertIs(res.data["attributes"]["is_5g"], True)

    def test_product_creation_missing_required_attribute_fails(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("product-list")

        # Missing 'is_5g' which is required
        payload = {
            "name": "Phone Missing 5G",
            "sku": "PHONE-NO-5G",
            "category": str(self.category.id),
            "attributes": {
                "color": "black",
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("attributes", res.data)

    def test_product_creation_inactive_option_rejected(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("product-list")

        payload = {
            "name": "Phone With Inactive Color",
            "sku": "PHONE-INACTIVE-CLR",
            "category": str(self.category.id),
            "attributes": {
                "color": "red",  # red is inactive!
                "is_5g": False,
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_product_creation_unknown_attribute_rejected(self):
        self.client.force_authenticate(user=self.staff_user)
        url = reverse("product-list")

        payload = {
            "name": "Phone With Unknown Attr",
            "sku": "PHONE-UNKNOWN",
            "category": str(self.category.id),
            "attributes": {
                "color": "black",
                "is_5g": True,
                "fabric_type": "Cotton",  # Not mapped to Smartphones!
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_attribute_omission_preserves_existing(self):
        self.client.force_authenticate(user=self.staff_user)
        product = Product.objects.create(
            name="Base Phone",
            sku="BASE-PHONE",
            category=self.category,
            attributes={"color": "black", "is_5g": True, "warranty_years": 2},
        )

        url = reverse("product-detail", kwargs={"pk": product.id})
        # PATCH name only -> attributes must remain intact
        res = self.client.patch(url, {"name": "Updated Base Phone"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["attributes"]["warranty_years"], 2)

    # ------------------------------------------------------------------------
    # 4. PRODUCT VARIANT MANAGEMENT
    # ------------------------------------------------------------------------

    def test_product_variant_creation_success(self):
        self.client.force_authenticate(user=self.staff_user)
        product = Product.objects.create(
            name="Galaxy One",
            sku="GALAXY-ONE",
            category=self.category,
            attributes={"color": "black", "is_5g": True},
        )

        url = reverse("variant-list")
        payload = {
            "product": str(product.id),
            "sku": "GALAXY-ONE-BLK-8GB",
            "attributes": {
                "color": "black",
                "ram": "8gb",
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["sku"], "GALAXY-ONE-BLK-8GB")
        self.assertEqual(res.data["combination_key"], "color:black|ram:8gb")

    def test_duplicate_variant_combination_rejected(self):
        self.client.force_authenticate(user=self.staff_user)
        product = Product.objects.create(
            name="Galaxy Two",
            sku="GALAXY-TWO",
            category=self.category,
            attributes={"color": "black", "is_5g": True},
        )
        ProductVariant.objects.create(
            product=product,
            sku="GALAXY-TWO-BLK-8",
            attributes={"color": "black", "ram": "8gb"},
        )

        url = reverse("variant-list")
        payload = {
            "product": str(product.id),
            "sku": "GALAXY-TWO-BLK-8-DUP",
            "attributes": {
                "color": "black",
                "ram": "8gb",
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_variant_attribute_in_variant_rejected(self):
        """Attributes not flagged as is_variant_attribute cannot be used for variants."""
        self.client.force_authenticate(user=self.staff_user)
        product = Product.objects.create(
            name="Galaxy Three",
            sku="GALAXY-THREE",
            category=self.category,
            attributes={"color": "black", "is_5g": True},
        )

        url = reverse("variant-list")
        payload = {
            "product": str(product.id),
            "sku": "GALAXY-THREE-VAR",
            "attributes": {
                "color": "black",
                "warranty_years": 2,  # Not a variant attribute!
            },
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # ------------------------------------------------------------------------
    # 5. DYNAMIC ATTRIBUTE FILTERING
    # ------------------------------------------------------------------------

    def test_dynamic_attribute_filtering(self):
        Product.objects.create(
            name="5G Phone",
            sku="P-5G",
            category=self.category,
            is_active=True,
            attributes={"color": "silver", "is_5g": True},
        )
        Product.objects.create(
            name="4G Phone",
            sku="P-4G",
            category=self.category,
            is_active=True,
            attributes={"color": "black", "is_5g": False},
        )

        # Filter by color=silver
        res_silver = self.client.get(reverse("product-list"), {"attr__color": "silver"})
        self.assertEqual(res_silver.status_code, status.HTTP_200_OK)
        self.assertEqual(res_silver.data["count"], 1)
        self.assertEqual(res_silver.data["results"][0]["sku"], "P-5G")

        # Filter by is_5g=false
        res_4g = self.client.get(reverse("product-list"), {"attr__is_5g": "false"})
        self.assertEqual(res_4g.status_code, status.HTTP_200_OK)
        self.assertEqual(res_4g.data["count"], 1)
        self.assertEqual(res_4g.data["results"][0]["sku"], "P-4G")


# Brand Optional Fields And Product Creation Flow Test Case
class BrandOptionalFieldsAndProductCreationFlowTestCase(APITestCase):
    """
    Tests verifying minimal Brand creation, removed SEO/website fields absence,
    and universal product creation across categories, attributes, and variants.
    """

    def setUp(self):
        self.staff_user = User.objects.create_user(
            email="catalog_flow_staff@mindmanthan.com",
            password="StaffPassword123!",
            is_active=True,
            is_staff=True,
        )
        cat_perm, _ = Permission.objects.get_or_create(
            code="catalog.category.manage", defaults={"name": "Manage Categories & Brands"}
        )
        prod_create_perm, _ = Permission.objects.get_or_create(
            code="catalog.product.create", defaults={"name": "Create Products"}
        )
        prod_update_perm, _ = Permission.objects.get_or_create(
            code="catalog.product.update", defaults={"name": "Update Products"}
        )
        prod_view_perm, _ = Permission.objects.get_or_create(
            code="catalog.product.view", defaults={"name": "View Products"}
        )

        role, _ = Role.objects.get_or_create(code="universal_catalog_admin", defaults={"name": "Universal Admin"})
        for p in [cat_perm, prod_create_perm, prod_update_perm, prod_view_perm]:
            RolePermission.objects.get_or_create(role=role, permission=p)
        UserRoleAssignment.objects.get_or_create(user=self.staff_user, role=role, is_active=True)

        self.brand_url = reverse("brand-list")
        self.category_url = reverse("category-list")
        self.product_url = reverse("product-list")
        self.variant_url = reverse("variant-list")

        # Hierarchical Category: Electronics -> Mobiles & Smartphones
        self.electronics = Category.objects.create(name="Electronics", slug="electronics-root", is_active=True)
        self.mobiles = Category.objects.create(
            name="Mobiles & Smartphones",
            slug="mobiles-smartphones",
            parent=self.electronics,
            is_active=True,
        )
        # Fashion category
        self.fashion = Category.objects.create(name="Fashion", slug="fashion-root", is_active=True)

    # 1. Minimal brand creation & update without removed website field
    def test_brand_creation_and_update_with_optional_fields(self):
        self.client.force_authenticate(user=self.staff_user)

        # Minimal creation
        res_minimal = self.client.post(self.brand_url, {"name": "Apple"}, format="json")
        self.assertEqual(res_minimal.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("website", res_minimal.data)
        brand_id = res_minimal.data["id"]

        # Null description normalized to empty string
        res_null = self.client.post(
            self.brand_url,
            {"name": "Nike", "description": None},
            format="json",
        )
        self.assertEqual(res_null.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("website", res_null.data)
        self.assertEqual(res_null.data["description"], "")

        # Partial update
        detail_url = reverse("brand-detail", kwargs={"pk": brand_id})
        res_patch = self.client.patch(detail_url, {"description": "Consumer electronics"}, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["description"], "Consumer electronics")
        self.assertNotIn("website", res_patch.data)

    # 2. Category and Product serializers omit removed SEO fields
    def test_category_and_product_omit_removed_seo_fields(self):
        self.client.force_authenticate(user=self.staff_user)

        cat_res = self.client.get(reverse("category-detail", kwargs={"pk": self.electronics.id}))
        self.assertEqual(cat_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("seo_title", cat_res.data)
        self.assertNotIn("seo_description", cat_res.data)

        apple = Brand.objects.create(name="Apple", slug="apple-seo-check", is_active=True)
        prod_res = self.client.post(
            self.product_url,
            {
                "name": "MacBook Pro",
                "category": str(self.electronics.id),
                "brand": str(apple.id),
                "sku": "APP-MBP-001",
            },
            format="json",
        )
        self.assertEqual(prod_res.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("seo_title", prod_res.data)
        self.assertNotIn("seo_description", prod_res.data)

    # 3. Product creation with selected brand
    def test_product_creation_with_brand(self):
        self.client.force_authenticate(user=self.staff_user)
        apple = Brand.objects.create(name="Apple", slug="apple-no-site", is_active=True)

        payload = {
            "name": "iPhone 17 Pro",
            "category": str(self.mobiles.id),
            "brand": str(apple.id),
            "sku": "APP-IP17P-001",
            "short_description": "Flagship smartphone",
            "is_active": True,
        }
        res = self.client.post(self.product_url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["name"], "iPhone 17 Pro")
        self.assertEqual(str(res.data["brand"]), str(apple.id))
        self.assertEqual(res.data["brand_name"], "Apple")
        self.assertEqual(res.data["category_name"], "Mobiles & Smartphones")
        self.assertEqual(res.data["sku"], "APP-IP17P-001")

    # 5. Product creation without a brand (omitted, null, and empty string)
    def test_product_creation_without_brand(self):
        self.client.force_authenticate(user=self.staff_user)

        # Omitted brand
        res1 = self.client.post(
            self.product_url,
            {"name": "Fresh Apples 1kg", "category": str(self.fashion.id), "sku": "UNBRAND-001"},
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res1.data["brand"])

        # Null brand
        res2 = self.client.post(
            self.product_url,
            {"name": "Organic Honey", "category": str(self.fashion.id), "sku": "UNBRAND-002", "brand": None},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res2.data["brand"])

        # Empty string brand
        res3 = self.client.post(
            self.product_url,
            {"name": "Handcrafted Vase", "category": str(self.fashion.id), "sku": "UNBRAND-003", "brand": ""},
            format="json",
        )
        self.assertEqual(res3.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res3.data["brand"])

    # 6 & 7. Product creation with dynamic category attributes & variants
    def test_product_creation_with_dynamic_attributes_and_variants(self):
        self.client.force_authenticate(user=self.staff_user)
        apple = Brand.objects.create(name="Apple", slug="apple-dyn", is_active=True)

        # Configure dynamic attributes for Mobiles & Smartphones
        attr_storage = AttributeDefinition.objects.create(
            name="Storage", code="storage", data_type=AttributeDefinition.DataType.SELECT
        )
        AttributeOption.objects.create(attribute=attr_storage, label="256GB", value="256gb", display_order=1)
        AttributeOption.objects.create(attribute=attr_storage, label="512GB", value="512gb", display_order=2)

        attr_color = AttributeDefinition.objects.create(
            name="Color", code="color_dyn", data_type=AttributeDefinition.DataType.SELECT
        )
        AttributeOption.objects.create(attribute=attr_color, label="Natural Titanium", value="natural_titanium", display_order=1)

        CategoryAttribute.objects.create(
            category=self.mobiles,
            attribute=attr_storage,
            is_required=True,
            is_variant_attribute=True,
            display_order=1,
        )
        CategoryAttribute.objects.create(
            category=self.mobiles,
            attribute=attr_color,
            is_required=True,
            is_variant_attribute=True,
            display_order=2,
        )

        # Create product selecting brand without website + dynamic attributes
        prod_payload = {
            "name": "iPhone 17 Pro Max",
            "category": str(self.mobiles.id),
            "brand": str(apple.id),
            "sku": "APP-IP17PM-001",
            "attributes": {"storage": "256gb", "color_dyn": "natural_titanium"},
        }
        res_prod = self.client.post(self.product_url, prod_payload, format="json")
        self.assertEqual(res_prod.status_code, status.HTTP_201_CREATED)
        product_id = res_prod.data["id"]

        # Create applicable variants
        var_payload_1 = {
            "product": product_id,
            "sku": "APP-IP17PM-256-TIT",
            "attributes": {"storage": "256gb", "color_dyn": "natural_titanium"},
        }
        var_payload_2 = {
            "product": product_id,
            "sku": "APP-IP17PM-512-TIT",
            "attributes": {"storage": "512gb", "color_dyn": "natural_titanium"},
        }
        res_v1 = self.client.post(self.variant_url, var_payload_1, format="json")
        res_v2 = self.client.post(self.variant_url, var_payload_2, format="json")
        self.assertEqual(res_v1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_v2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_v1.data["combination_key"], "color_dyn:natural_titanium|storage:256gb")
        self.assertEqual(res_v2.data["combination_key"], "color_dyn:natural_titanium|storage:512gb")


# Catalog Pricing Integration Test Case
class CatalogPricingIntegrationTestCase(APITestCase):
    """Comprehensive tests for TaxRate, ProductPrice, calculations, unified APIs, RBAC, filters, and performance."""

    def setUp(self):
        from decimal import Decimal
        from django.contrib import admin as django_admin
        from django.core.exceptions import ValidationError
        from django.db import IntegrityError
        from store.models import StoreConfig
        from catalog.models import ProductPrice, TaxRate
        from catalog.pricing import calculate_price_breakdown, upsert_product_price

        self.Decimal = Decimal
        self.django_admin = django_admin
        self.ValidationError = ValidationError
        self.IntegrityError = IntegrityError
        self.StoreConfig = StoreConfig
        self.ProductPrice = ProductPrice
        self.TaxRate = TaxRate
        self.calculate_price_breakdown = calculate_price_breakdown
        self.upsert_product_price = upsert_product_price

        self.store_config = StoreConfig.objects.create(
            currency="INR",
            timezone="Asia/Kolkata",
            tax_configuration={"prices_include_tax": True, "default_rate": "0.00"},
        )

        self.regular_user = User.objects.create_user(
            email="pricing_customer@example.com",
            password="StrongPassword123!",
            is_active=True,
        )
        self.staff_user = User.objects.create_user(
            email="catalog_pricing_mgr@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        self.superuser = User.objects.create_superuser(
            email="catalog_pricing_super@example.com",
            password="SuperPassword123!",
        )

        for code, name, action_name in (
            ("catalog.category.manage", "Manage Categories", "manage"),
            ("catalog.product.view", "View Products", "view"),
            ("catalog.product.create", "Create Products", "create"),
            ("catalog.product.update", "Update Products", "update"),
        ):
            perm, _ = Permission.objects.get_or_create(
                code=code, defaults={"name": name, "module": "catalog", "action": action_name}
            )
            role, _ = Role.objects.get_or_create(
                code="catalog_pricing_manager", defaults={"name": "Catalog Pricing Manager"}
            )
            RolePermission.objects.get_or_create(role=role, permission=perm)
            UserRoleAssignment.objects.get_or_create(
                user=self.staff_user, role=role, is_active=True
            )

        self.category = Category.objects.create(
            name="Beauty & Cosmetics", slug="beauty-cosmetics", is_active=True
        )
        self.brand = Brand.objects.create(
            name="GlowBotanics", slug="glowbotanics", is_active=True
        )
        self.tax_gst_18 = TaxRate.objects.create(
            name="GST 18%",
            code="gst_18",
            rate_percentage=Decimal("18.00"),
            hsn_sac_code="3304",
            is_active=True,
        )
        self.tax_zero = TaxRate.objects.create(
            name="Zero Rated",
            code="zero_rated",
            rate_percentage=Decimal("0.00"),
            is_active=True,
        )
        self.tax_inactive = TaxRate.objects.create(
            name="Deprecated Tax",
            code="old_tax",
            rate_percentage=Decimal("12.00"),
            is_active=False,
        )

        # Configure optional variant attributes for Beauty category
        attr_vol = AttributeDefinition.objects.create(
            name="Volume", code="volume", data_type=AttributeDefinition.DataType.TEXT
        )
        CategoryAttribute.objects.create(
            category=self.category,
            attribute=attr_vol,
            is_required=False,
            is_variant_attribute=True,
            display_order=1,
        )

    def test_pricing_calculations_inclusive_exclusive_and_zero_mrp(self):
        # Tax-inclusive example: MRP 999, selling 799, tax 18%
        inc = self.calculate_price_breakdown(
            mrp=self.Decimal("999.00"),
            selling_price=self.Decimal("799.00"),
            tax_percentage=self.Decimal("18.00"),
            is_tax_inclusive=True,
            currency="INR",
        )
        self.assertEqual(inc["base_price"], self.Decimal("677.12"))
        self.assertEqual(inc["tax_amount"], self.Decimal("121.88"))
        self.assertEqual(inc["final_price"], self.Decimal("799.00"))
        self.assertEqual(inc["discount_amount"], self.Decimal("200.00"))
        self.assertEqual(inc["discount_percentage"], self.Decimal("20.02"))

        # Tax-exclusive example: MRP 1500, selling 1000, tax 18%
        exc = self.calculate_price_breakdown(
            mrp=self.Decimal("1500.00"),
            selling_price=self.Decimal("1000.00"),
            tax_percentage=self.Decimal("18.00"),
            is_tax_inclusive=False,
            currency="INR",
        )
        self.assertEqual(exc["base_price"], self.Decimal("1000.00"))
        self.assertEqual(exc["tax_amount"], self.Decimal("180.00"))
        self.assertEqual(exc["final_price"], self.Decimal("1180.00"))
        self.assertEqual(exc["discount_amount"], self.Decimal("320.00"))
        self.assertEqual(exc["discount_percentage"], self.Decimal("21.33"))

        # Zero MRP safety (no division by zero)
        zero_res = self.calculate_price_breakdown(
            mrp=self.Decimal("0.00"),
            selling_price=self.Decimal("0.00"),
            tax_percentage=self.Decimal("18.00"),
            is_tax_inclusive=True,
            currency="INR",
        )
        self.assertEqual(zero_res["discount_amount"], self.Decimal("0.00"))
        self.assertEqual(zero_res["discount_percentage"], self.Decimal("0.00"))

    def test_model_constraints_and_validations(self):
        simple = Product.objects.create(
            name="Vitamin C Serum",
            sku="VITC-001",
            category=self.category,
            brand=self.brand,
        )
        other_product = Product.objects.create(
            name="Night Cream",
            sku="NGT-001",
            category=self.category,
        )
        other_variant = ProductVariant.objects.create(
            product=other_product,
            sku="NGT-50ML",
            attributes={"volume": "50ml"},
        )

        # Invalid currency, 0-decimal currency (JPY), and NaN/negative/excess MRP rejected
        for bad_kwargs in (
            {"currency": "XYZ", "mrp": self.Decimal("100.00"), "selling_price": self.Decimal("90.00")},
            {"currency": "JPY", "mrp": self.Decimal("1000.00"), "selling_price": self.Decimal("900.00")},
            {"currency": "KWD", "mrp": self.Decimal("100.00"), "selling_price": self.Decimal("90.00")},
            {"currency": "INR", "mrp": self.Decimal("-10.00"), "selling_price": self.Decimal("0.00")},
            {"currency": "INR", "mrp": self.Decimal("100.00"), "selling_price": self.Decimal("120.00")},
            {"currency": "INR", "mrp": self.Decimal("NaN"), "selling_price": self.Decimal("50.00")},
            {"currency": "INR", "mrp": self.Decimal("100.00"), "selling_price": self.Decimal("Infinity")},
        ):
            with self.assertRaises(self.ValidationError):
                self.ProductPrice(product=simple, **bad_kwargs).full_clean()

        # Tax-exclusive final price > MRP rejected
        with self.assertRaises(self.ValidationError):
            self.ProductPrice(
                product=simple,
                currency="INR",
                mrp=self.Decimal("1000.00"),
                selling_price=self.Decimal("900.00"),
                tax_rate=self.tax_gst_18,
                is_tax_inclusive=False,
            ).full_clean()

        # Mismatched variant ownership rejected
        with self.assertRaises(self.ValidationError):
            self.ProductPrice(
                product=simple,
                variant=other_variant,
                currency="INR",
                mrp=self.Decimal("500.00"),
                selling_price=self.Decimal("400.00"),
            ).full_clean()

        # Inactive TaxRate blocked on new assignment
        with self.assertRaises(self.ValidationError):
            self.ProductPrice(
                product=simple,
                currency="INR",
                mrp=self.Decimal("500.00"),
                selling_price=self.Decimal("400.00"),
                tax_rate=self.tax_inactive,
            ).full_clean()

        # Duplicate product-level and variant-level pricing blocked
        price_obj = self.ProductPrice.objects.create(
            product=simple,
            currency="usd",
            mrp=self.Decimal("20.00"),
            selling_price=self.Decimal("15.00"),
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
        )
        self.assertEqual(price_obj.currency, "USD")
        with self.assertRaises(self.ValidationError):
            self.ProductPrice.objects.create(
                product=simple,
                currency="USD",
                mrp=self.Decimal("25.00"),
                selling_price=self.Decimal("20.00"),
            )

        # Deactivating tax_rate handles existing assignment safely
        self.tax_gst_18.is_active = False
        self.tax_gst_18.save()
        price_obj.selling_price = self.Decimal("14.00")
        price_obj.save()

    def test_store_currency_default_and_allowed_currencies_policy(self):
        self.store_config.currency = "USD"
        self.store_config.tax_configuration = {
            "prices_include_tax": True,
            "allowed_currencies": ["USD", "EUR"],
        }
        self.store_config.save()

        self.client.force_authenticate(user=self.staff_user)
        prod_url = reverse("product-list")
        resp_ok = self.client.post(
            prod_url,
            {
                "name": "Face Cleanser USD",
                "sku": "CLN-USD-1",
                "category": str(self.category.pk),
                "pricing": {
                    "mrp": "50.00",
                    "selling_price": "40.00",
                },
            },
            format="json",
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_ok.data["pricing"]["currency"], "USD")
        self.assertTrue(resp_ok.data["is_purchasable"])

        # Disallowed currency rejected
        prod_id = resp_ok.data["id"]
        pricing_url = reverse("product-pricing", kwargs={"pk": prod_id})
        resp_disallowed = self.client.put(
            pricing_url,
            {"currency": "INR", "mrp": "999.00", "selling_price": "799.00"},
            format="json",
        )
        self.assertEqual(resp_disallowed.status_code, status.HTTP_400_BAD_REQUEST)

    def test_combined_product_creation_and_atomic_rollback(self):
        self.client.force_authenticate(user=self.staff_user)
        prod_url = reverse("product-list")

        # Invalid nested pricing rolls back product creation completely
        initial_count = Product.objects.count()
        bad_payload = {
            "name": "Rollback Cream",
            "sku": "RB-CRM-001",
            "category": str(self.category.pk),
            "pricing": {
                "currency": "INR",
                "mrp": "500.00",
                "selling_price": "650.00",
                "tax_rate": str(self.tax_gst_18.pk),
                "is_tax_inclusive": True,
            },
        }
        resp_fail = self.client.post(prod_url, bad_payload, format="json")
        self.assertEqual(resp_fail.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Product.objects.count(), initial_count)

        # Valid combined creation
        good_payload = {
            "name": "Premium Face Cream",
            "sku": "CRM-001",
            "category": str(self.category.pk),
            "brand": str(self.brand.pk),
            "attributes": {},
            "pricing": {
                "currency": "INR",
                "mrp": "999.00",
                "selling_price": "799.00",
                "tax_rate": str(self.tax_gst_18.pk),
                "is_tax_inclusive": True,
            },
        }
        resp_ok = self.client.post(prod_url, good_payload, format="json")
        self.assertEqual(resp_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_ok.data["pricing"]["base_price"], "677.12")
        self.assertEqual(resp_ok.data["pricing"]["tax_amount"], "121.88")
        self.assertEqual(resp_ok.data["pricing"]["discount_percentage"], "20.02")

        # Product without pricing -> not purchasable
        unpriced = self.client.post(
            prod_url,
            {
                "name": "Draft Serum",
                "sku": "DRAFT-SERUM-1",
                "category": str(self.category.pk),
            },
            format="json",
        )
        self.assertEqual(unpriced.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(unpriced.data["pricing"])
        self.assertFalse(unpriced.data["is_purchasable"])

    def test_variant_pricing_and_no_parent_fallback(self):
        self.client.force_authenticate(user=self.staff_user)
        prod = Product.objects.create(
            name="Hydrating Toner",
            sku="TONER-001",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.upsert_product_price(
            product=prod,
            mrp=self.Decimal("999.00"),
            selling_price=self.Decimal("899.00"),
            currency="INR",
            is_tax_inclusive=True,
        )
        var_url = reverse("product-variants", kwargs={"pk": prod.pk})
        v1 = self.client.post(
            var_url,
            {
                "sku": "TONER-50ML",
                "attributes": {"volume": "50ml"},
                "pricing": {
                    "currency": "INR",
                    "mrp": "499.00",
                    "selling_price": "399.00",
                    "tax_rate": str(self.tax_gst_18.pk),
                    "is_tax_inclusive": True,
                },
            },
            format="json",
        )
        self.assertEqual(v1.status_code, status.HTTP_201_CREATED)
        v2 = self.client.post(
            var_url,
            {
                "sku": "TONER-200ML",
                "attributes": {"volume": "200ml"},
            },
            format="json",
        )
        self.assertEqual(v2.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(v2.data["pricing"])
        self.assertFalse(v2.data["is_purchasable"])

        # Public variant pricing lookup for unpriced v2 returns 404 (no fallback to parent)
        self.client.force_authenticate(user=None)
        v2_pricing_url = reverse(
            "product-variant-pricing",
            kwargs={"pk": prod.pk, "variant_id": v2.data["id"]},
        )
        self.assertEqual(self.client.get(v2_pricing_url).status_code, status.HTTP_404_NOT_FOUND)

        # Price range across active priced variants only
        detail_url = reverse("product-detail", kwargs={"pk": prod.pk})
        detail = self.client.get(detail_url)
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["price_range"]["min_price"], "399.00")
        self.assertEqual(detail.data["price_range"]["max_price"], "399.00")

    def test_nested_and_standalone_variant_creation_guards(self):
        """Verify nested URL product binding, conflict rejection, duplicate blocking, and standalone creation."""
        self.client.force_authenticate(user=self.staff_user)
        prod_a = Product.objects.create(
            name="Mist A",
            sku="MIST-A-001",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        prod_b = Product.objects.create(
            name="Mist B",
            sku="MIST-B-001",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        nested_url = reverse("product-variants", kwargs={"pk": prod_a.pk})
        standalone_url = reverse("variant-list")

        # 1. Nested creation without product in body resolves parent from URL cleanly
        ok_nested = self.client.post(
            nested_url,
            {
                "sku": "MIST-A-100ML",
                "attributes": {"volume": "100ml"},
                "pricing": {
                    "currency": "INR",
                    "mrp": "699.00",
                    "selling_price": "599.00",
                    "tax_rate": str(self.tax_gst_18.pk),
                    "is_tax_inclusive": True,
                },
            },
            format="json",
        )
        self.assertEqual(ok_nested.status_code, status.HTTP_201_CREATED)
        self.assertEqual(str(ok_nested.data["product"]), str(prod_a.pk))
        self.assertTrue(ok_nested.data["is_purchasable"])
        self.assertEqual(ok_nested.data["pricing"]["final_price"], "599.00")

        # 2. Nested creation with conflicting parent product ID in payload rejected (400)
        conflict_nested = self.client.post(
            nested_url,
            {
                "product": str(prod_b.pk),
                "sku": "MIST-A-CONFLICT",
                "attributes": {"volume": "150ml"},
            },
            format="json",
        )
        self.assertEqual(conflict_nested.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product", conflict_nested.data)

        # 3. Duplicate attribute combination for same product rejected (400)
        dup_nested = self.client.post(
            nested_url,
            {
                "sku": "MIST-A-100ML-DUP",
                "attributes": {"volume": "100ml"},
            },
            format="json",
        )
        self.assertEqual(dup_nested.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Standalone creation without product rejected (400), with product + pricing succeeds (201)
        missing_prod_standalone = self.client.post(
            standalone_url,
            {
                "sku": "MIST-B-NO-PROD",
                "attributes": {"volume": "50ml"},
            },
            format="json",
        )
        self.assertEqual(missing_prod_standalone.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product", missing_prod_standalone.data)

        ok_standalone = self.client.post(
            standalone_url,
            {
                "product": str(prod_b.pk),
                "sku": "MIST-B-50ML",
                "attributes": {"volume": "50ml"},
                "pricing": {
                    "currency": "INR",
                    "mrp": "350.00",
                    "selling_price": "299.00",
                    "tax_rate": str(self.tax_gst_18.pk),
                    "is_tax_inclusive": True,
                },
            },
            format="json",
        )
        self.assertEqual(ok_standalone.status_code, status.HTTP_201_CREATED)
        self.assertEqual(str(ok_standalone.data["product"]), str(prod_b.pk))
        self.assertTrue(ok_standalone.data["is_purchasable"])
        self.assertEqual(ok_standalone.data["pricing"]["final_price"], "299.00")

    def test_tax_rate_and_product_pricing_rbac_and_public_visibility(self):
        tax_list_url = reverse("tax-rate-list")
        tax_detail_url = reverse("tax-rate-detail", kwargs={"pk": self.tax_gst_18.pk})

        # Unauthenticated & regular customer cannot read or mutate TaxRates
        self.assertEqual(self.client.get(tax_list_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(user=self.regular_user)
        self.assertEqual(self.client.get(tax_list_url).status_code, status.HTTP_403_FORBIDDEN)

        # Staff can manage TaxRates and DELETE blocked with 409 when referenced
        self.client.force_authenticate(user=self.staff_user)
        prod = Product.objects.create(
            name="Protected Tax Cream",
            sku="PROT-TAX-1",
            category=self.category,
        )
        self.upsert_product_price(
            product=prod,
            mrp=self.Decimal("100.00"),
            selling_price=self.Decimal("80.00"),
            currency="INR",
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
        )
        self.assertEqual(self.client.delete(tax_detail_url).status_code, status.HTTP_409_CONFLICT)

        # Inactive price hidden from public, visible with include_inactive=true to staff
        self.upsert_product_price(
            product=prod,
            mrp=self.Decimal("100.00"),
            selling_price=self.Decimal("80.00"),
            currency="INR",
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
            is_active=False,
        )
        pricing_url = reverse("product-pricing", kwargs={"pk": prod.pk})
        self.assertEqual(
            self.client.get(pricing_url, {"include_inactive": "true"}).status_code,
            status.HTTP_200_OK,
        )
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(pricing_url).status_code, status.HTTP_404_NOT_FOUND)
        prod_detail = self.client.get(reverse("product-detail", kwargs={"pk": prod.pk}))
        self.assertIsNone(prod_detail.data["pricing"])
        self.assertFalse(prod_detail.data["is_purchasable"])

    def test_price_filtering_same_variant_and_ordering_and_query_count(self):
        # Product A: simple product final price 500
        p_low = Product.objects.create(name="Budget Lip Balm", sku="LIP-500", category=self.category)
        self.upsert_product_price(
            product=p_low,
            mrp=self.Decimal("600.00"),
            selling_price=self.Decimal("500.00"),
            currency="INR",
            is_tax_inclusive=True,
        )

        # Product B: variant product with variant1 = 200 and variant2 = 1500
        # Filter min_price=400&max_price=1000 MUST NOT match Product B (neither variant is in [400, 1000])
        p_split = Product.objects.create(name="Split Range Kit", sku="KIT-SPLIT", category=self.category)
        v_cheap = ProductVariant.objects.create(
            product=p_split, sku="KIT-MINI", attributes={"volume": "10ml"}, is_active=True
        )
        v_expensive = ProductVariant.objects.create(
            product=p_split, sku="KIT-JUMBO", attributes={"volume": "500ml"}, is_active=True
        )
        self.upsert_product_price(
            product=p_split,
            variant=v_cheap,
            mrp=self.Decimal("250.00"),
            selling_price=self.Decimal("200.00"),
            currency="INR",
            is_tax_inclusive=True,
        )
        self.upsert_product_price(
            product=p_split,
            variant=v_expensive,
            mrp=self.Decimal("1800.00"),
            selling_price=self.Decimal("1500.00"),
            currency="INR",
            is_tax_inclusive=True,
        )

        list_url = reverse("product-list")
        filtered = self.client.get(
            list_url, {"currency": "INR", "min_price": "400", "max_price": "1000"}
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        returned_skus = [item["sku"] for item in filtered.data["results"]]
        self.assertEqual(returned_skus, ["LIP-500"])

        # Ordering low to high & high to low
        asc = self.client.get(list_url, {"currency": "INR", "ordering": "price"})
        self.assertEqual([item["sku"] for item in asc.data["results"]], ["KIT-SPLIT", "LIP-500"])
        desc = self.client.get(list_url, {"currency": "INR", "ordering": "-price"})
        self.assertEqual([item["sku"] for item in desc.data["results"]], ["KIT-SPLIT", "LIP-500"])

        # Constant query count regardless of number of products (zero N+1)
        for i in range(6):
            p = Product.objects.create(name=f"Batch {i}", sku=f"BATCH-{i}", category=self.category)
            self.upsert_product_price(
                product=p,
                mrp=self.Decimal("100.00"),
                selling_price=self.Decimal("90.00"),
                currency="INR",
                is_tax_inclusive=True,
            )

        with CaptureQueriesContext(connection) as queries:
            resp_list = self.client.get(list_url, {"currency": "INR"})
        self.assertEqual(resp_list.status_code, status.HTTP_200_OK)
        self.assertLessEqual(len(queries), 12)

    def test_admin_registration_for_taxrate_and_productprice(self):
        self.assertIn(self.TaxRate, self.django_admin.site._registry)
        self.assertIn(self.ProductPrice, self.django_admin.site._registry)

    def test_tax_rate_and_store_config_updates_protect_mrp_and_currency_invariants(self):
        self.client.force_authenticate(user=self.staff_user)

        # 1. Exact MRP boundary (final_price == MRP) succeeds; exclusive over-MRP rejected
        border_prod = Product.objects.create(
            name="Boundary Cream", sku="BND-CRM-1", category=self.category, is_active=True
        )
        ok_price = self.upsert_product_price(
            product=border_prod,
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("1000.00"),
            currency="INR",
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
        )
        self.assertEqual(ok_price.selling_price, self.Decimal("1000.00"))

        with self.assertRaises(self.ValidationError):
            self.upsert_product_price(
                product=border_prod,
                mrp=self.Decimal("1000.00"),
                selling_price=self.Decimal("950.00"),
                currency="INR",
                tax_rate=self.tax_gst_18,
                is_tax_inclusive=False,
            )

        # 2. Zero-rated tax & ROUND_HALF_UP rounding edge cases
        zero_calc = self.calculate_price_breakdown(
            mrp=self.Decimal("500.00"),
            selling_price=self.Decimal("500.00"),
            tax_percentage=self.tax_zero.rate_percentage,
            is_tax_inclusive=False,
            currency="INR",
        )
        self.assertEqual(zero_calc["tax_amount"], self.Decimal("0.00"))
        self.assertEqual(zero_calc["final_price"], self.Decimal("500.00"))

        half_down = self.calculate_price_breakdown(
            mrp=self.Decimal("200.00"),
            selling_price=self.Decimal("100.01"),
            tax_percentage=self.Decimal("18.00"),
            is_tax_inclusive=False,
            currency="INR",
        )
        self.assertEqual(half_down["tax_amount"], self.Decimal("18.00"))

        half_up = self.calculate_price_breakdown(
            mrp=self.Decimal("200.00"),
            selling_price=self.Decimal("100.03"),
            tax_percentage=self.Decimal("18.00"),
            is_tax_inclusive=False,
            currency="INR",
        )
        self.assertEqual(half_up["tax_amount"], self.Decimal("18.01"))

        # 3. Updating TaxRate percentage cannot push an active ProductPrice above MRP
        dynamic_tax = self.TaxRate.objects.create(
            name="Dynamic 5%", code="dyn_5", rate_percentage=self.Decimal("5.00"), is_active=True
        )
        self.upsert_product_price(
            product=border_prod,
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("950.00"),
            currency="INR",
            tax_rate=dynamic_tax,
            is_tax_inclusive=False,
        )
        tax_url = reverse("tax-rate-detail", kwargs={"pk": dynamic_tax.pk})
        bad_tax_patch = self.client.patch(
            tax_url, {"rate_percentage": "18.00"}, format="json"
        )
        self.assertEqual(bad_tax_patch.status_code, status.HTTP_400_BAD_REQUEST)
        dynamic_tax.refresh_from_db()
        self.assertEqual(dynamic_tax.rate_percentage, self.Decimal("5.00"))

        with self.assertRaises(self.ValidationError):
            dynamic_tax.rate_percentage = self.Decimal("18.00")
            dynamic_tax.save()
        dynamic_tax.refresh_from_db()

        # 4. Updating StoreConfig tax defaults or allowed_currencies cannot break active ProductPrice rows
        inherit_prod = Product.objects.create(
            name="Inherit Serum", sku="INH-SER-1", category=self.category, is_active=True
        )
        self.upsert_product_price(
            product=inherit_prod,
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("950.00"),
            currency="INR",
            tax_rate=None,
            is_tax_inclusive=None,
        )
        self.store_config.refresh_from_db()
        with self.assertRaises(self.ValidationError):
            self.store_config.tax_configuration = {
                "prices_include_tax": False,
                "default_rate": "18.00",
            }
            self.store_config.save()

        self.store_config.refresh_from_db()
        self.store_config.tax_configuration = {
            "prices_include_tax": True,
            "default_rate": "0.00",
            "allowed_currencies": ["INR", "USD"],
        }
        self.store_config.save()
        with self.assertRaises(self.ValidationError):
            self.store_config.currency = "USD"
            self.store_config.tax_configuration = {
                "prices_include_tax": True,
                "default_rate": "0.00",
                "allowed_currencies": ["USD"],
            }
            self.store_config.save()

        # StoreConfig API endpoint also rejects conflicting tax_configuration cleanly with 400
        self.store_config.refresh_from_db()
        store_cfg_url = reverse("store:store-config")
        self.client.force_authenticate(user=self.superuser)
        api_cfg_bad = self.client.patch(
            store_cfg_url,
            {"tax_configuration": {"prices_include_tax": False, "default_rate": "18.00"}},
            format="json",
        )
        self.assertEqual(api_cfg_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Variant deletion with existing pricing returns 409 Conflict (not 500)
        var_prod = Product.objects.create(
            name="Protected Var Prod", sku="PROT-VAR-P1", category=self.category, is_active=True
        )
        var_item = ProductVariant.objects.create(
            product=var_prod, sku="PROT-VAR-V1", attributes={"volume": "30ml"}, is_active=True
        )
        self.upsert_product_price(
            product=var_prod,
            variant=var_item,
            mrp=self.Decimal("500.00"),
            selling_price=self.Decimal("400.00"),
            currency="INR",
            is_tax_inclusive=True,
        )
        var_detail_url = reverse("variant-detail", kwargs={"pk": var_item.pk})
        self.assertEqual(self.client.delete(var_detail_url).status_code, status.HTTP_409_CONFLICT)

        # 6. Inventory integration remains unaffected for priced variant products
        from inventory import services as inv_services

        inv = inv_services.create_inventory(
            product=var_prod, variant=var_item, initial_quantity=5
        )
        res = inv_services.reserve_stock(
            inventory=inv.pk,
            quantity=2,
            reference_type="CART",
            reference_id="CART-PRICING-01",
        )
        self.assertEqual(res.quantity, 2)
        inv.refresh_from_db()
        self.assertEqual(inv.available_quantity, 3)

    def test_missing_and_inactive_pricing_return_404_for_public_and_200_for_staff(self):
        simple_prod = Product.objects.create(
            name="Unpriced Cleanser",
            slug="unpriced-cleanser",
            sku="CLN-UNP-01",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        var_prod = Product.objects.create(
            name="Unpriced Serum",
            slug="unpriced-serum",
            sku="SRM-UNP-01",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        variant = ProductVariant.objects.create(
            product=var_prod,
            sku="SRM-UNP-30ML",
            attributes={"volume": "30ml"},
            is_active=True,
        )

        # Missing prices must return HTTP 404 (never HTTP 200 with null)
        self.client.force_authenticate(user=None)
        prod_url = reverse("product-pricing", kwargs={"pk": simple_prod.pk})
        var_url = reverse(
            "product-variant-pricing",
            kwargs={"pk": var_prod.pk, "variant_id": variant.pk},
        )
        self.assertEqual(self.client.get(prod_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(var_url).status_code, status.HTTP_404_NOT_FOUND)

        # Inactive price returns 404 to public (even if ?include_inactive=true is passed),
        # and returns 200 to authorized staff with ?include_inactive=true.
        self.upsert_product_price(
            product=simple_prod,
            mrp=self.Decimal("500.00"),
            selling_price=self.Decimal("450.00"),
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
            is_active=False,
        )
        self.upsert_product_price(
            product=var_prod,
            variant=variant,
            mrp=self.Decimal("800.00"),
            selling_price=self.Decimal("700.00"),
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=True,
            is_active=False,
        )

        self.assertEqual(self.client.get(prod_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.get(f"{prod_url}?include_inactive=true").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(self.client.get(var_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.get(f"{var_url}?include_inactive=true").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.client.force_authenticate(user=self.staff_user)
        # Without include_inactive=true, staff GET on /pricing/ also sees 404
        self.assertEqual(self.client.get(prod_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(var_url).status_code, status.HTTP_404_NOT_FOUND)

        staff_prod = self.client.get(f"{prod_url}?include_inactive=true")
        staff_var = self.client.get(f"{var_url}?include_inactive=true")
        self.assertEqual(staff_prod.status_code, status.HTTP_200_OK)
        self.assertEqual(staff_var.status_code, status.HTTP_200_OK)
        self.assertFalse(staff_prod.data["is_active"])
        self.assertFalse(staff_var.data["is_active"])

    def test_zero_store_config_initial_creation_and_update_validation(self):
        from catalog.pricing import get_store_pricing_settings, serialize_product_price
        from store.serializers import StoreConfigSerializer

        prod = Product.objects.create(
            name="Night Cream",
            slug="night-cream-zero-sc",
            sku="NCRM-01",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.StoreConfig.objects.all().delete()
        self.assertEqual(self.StoreConfig.objects.count(), 0)

        # Default behavior when zero StoreConfig rows exist: INR, exclusive 0.00%
        defaults = get_store_pricing_settings()
        self.assertEqual(defaults["currency"], "INR")
        self.assertFalse(defaults["prices_include_tax"])
        self.assertEqual(defaults["default_rate"], self.Decimal("0.00"))

        price = self.upsert_product_price(
            product=prod,
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("950.00"),
            currency="INR",
            tax_rate=None,
            is_tax_inclusive=None,
            is_active=True,
        )
        self.assertEqual(
            serialize_product_price(price, include_inactive=False)["final_price"],
            self.Decimal("950.00"),
        )

        # Conflicting initial StoreConfig creation must be rejected & rolled back
        with self.assertRaises(self.ValidationError):
            self.StoreConfig.objects.create(
                currency="INR",
                timezone="Asia/Kolkata",
                tax_configuration={"prices_include_tax": False, "default_rate": "18.00"},
            )
        self.assertEqual(self.StoreConfig.objects.count(), 0)

        # Conflicting initial StoreConfig currency restriction via serializer raises DRF ValidationError (400)
        from rest_framework.exceptions import ValidationError as DRFValidationError

        serializer = StoreConfigSerializer(
            data={
                "currency": "USD",
                "timezone": "UTC",
                "tax_configuration": {
                    "prices_include_tax": False,
                    "default_rate": "0.00",
                    "allowed_currencies": ["USD"],
                },
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with self.assertRaises(DRFValidationError):
            serializer.save()
        self.assertEqual(self.StoreConfig.objects.count(), 0)

        # Valid initial StoreConfig creation succeeds
        valid_serializer = StoreConfigSerializer(
            data={
                "currency": "INR",
                "timezone": "Asia/Kolkata",
                "tax_configuration": {
                    "prices_include_tax": True,
                    "default_rate": "18.00",
                    "allowed_currencies": ["INR"],
                },
            }
        )
        self.assertTrue(valid_serializer.is_valid(), valid_serializer.errors)
        cfg = valid_serializer.save()
        self.assertEqual(self.StoreConfig.objects.count(), 1)
        price.refresh_from_db()
        self.assertEqual(price.selling_price, self.Decimal("950.00"))

        # Subsequent StoreConfig API PATCH causing over-MRP returns HTTP 400 and preserves cfg
        self.client.force_authenticate(user=self.superuser)
        res_bad = self.client.patch(
            reverse("store:store-config"),
            data={
                "tax_configuration": {
                    "prices_include_tax": False,
                    "default_rate": "18.00",
                    "allowed_currencies": ["INR"],
                }
            },
            format="json",
        )
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)
        cfg.refresh_from_db()
        self.assertTrue(cfg.tax_configuration.get("prices_include_tax"))

    def test_direct_product_price_save_and_django_admin_pricing_write_paths(self):
        from django.contrib import messages
        from django.contrib.messages.middleware import MessageMiddleware
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory
        from catalog.admin import ProductPriceAdmin, TaxRateAdmin

        prod = Product.objects.create(
            name="Sunscreen Gel",
            slug="sunscreen-gel-admin",
            sku="SUN-ADM-01",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )

        # Direct ProductPrice.save() enforces validation and does not persist invalid price
        bad_price = self.ProductPrice(
            product=prod,
            variant=None,
            currency="INR",
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("950.00"),
            tax_rate=self.tax_gst_18,
            is_tax_inclusive=False,
            is_active=True,
        )
        with self.assertRaises(self.ValidationError):
            bad_price.save()
        self.assertFalse(self.ProductPrice.objects.filter(product=prod).exists())

        # Admin save_model creation path creates active price cleanly
        factory = RequestFactory()
        request = factory.post("/admin/catalog/productprice/add/")
        request.user = self.superuser
        SessionMiddleware(lambda r: None).process_request(request)
        MessageMiddleware(lambda r: None).process_request(request)

        price_admin = self.django_admin.site._registry[self.ProductPrice]
        self.assertIsInstance(price_admin, ProductPriceAdmin)
        price_obj = self.ProductPrice(
            product=prod,
            variant=None,
            currency="INR",
            mrp=self.Decimal("1000.00"),
            selling_price=self.Decimal("950.00"),
            tax_rate=self.tax_zero,
            is_tax_inclusive=False,
            is_active=True,
        )
        price_admin.save_model(request, price_obj, form=None, change=False)
        self.assertEqual(self.ProductPrice.objects.filter(product=prod, is_active=True).count(), 1)

        # Saving new TaxRate via Admin updates cleanly, and concurrent/domain ValidationError
        # during changeform_view turns into an admin ERROR banner instead of HTTP 500.
        tax_admin = self.django_admin.site._registry[self.TaxRate]
        self.assertIsInstance(tax_admin, TaxRateAdmin)

        bad_tax = self.TaxRate.objects.create(
            name="Admin Borderline Tax",
            code="adm-border",
            rate_percentage=self.Decimal("5.00"),
            is_active=True,
        )
        price_obj.tax_rate = bad_tax
        price_obj.save()

        tax_post_req = factory.post(
            f"/admin/catalog/taxrate/{bad_tax.pk}/change/",
            data={
                "name": bad_tax.name,
                "code": bad_tax.code,
                "rate_percentage": "18.00",
                "hsn_sac_code": "",
                "description": "",
                "is_active": "on",
            },
        )
        tax_post_req.user = self.superuser
        tax_post_req._dont_enforce_csrf_checks = True
        SessionMiddleware(lambda r: None).process_request(tax_post_req)
        MessageMiddleware(lambda r: None).process_request(tax_post_req)

        # Form validation or model save ValidationError must never raise unhandled 500
        resp = tax_admin.changeform_view(tax_post_req, object_id=str(bad_tax.pk))
        self.assertIn(resp.status_code, (200, 302))
        bad_tax.refresh_from_db()
        self.assertEqual(bad_tax.rate_percentage, self.Decimal("5.00"))
        # Verify rollback when save() fails directly
        with self.assertRaises(self.ValidationError):
            bad_tax.rate_percentage = self.Decimal("18.00")
            bad_tax.save()
        bad_tax.refresh_from_db()
        self.assertEqual(bad_tax.rate_percentage, self.Decimal("5.00"))

        # Verify PricingValidationAdminMixin catches ValidationError raised inside save_model (302 + ERROR message)
        from unittest.mock import patch

        mixin_req = factory.post(
            f"/admin/catalog/taxrate/{bad_tax.pk}/change/",
            data={
                "name": bad_tax.name,
                "code": bad_tax.code,
                "rate_percentage": "5.00",
                "hsn_sac_code": "",
                "description": "",
                "is_active": "on",
            },
        )
        mixin_req.user = self.superuser
        mixin_req._dont_enforce_csrf_checks = True
        SessionMiddleware(lambda r: None).process_request(mixin_req)
        MessageMiddleware(lambda r: None).process_request(mixin_req)
        with patch.object(
            TaxRateAdmin,
            "save_model",
            side_effect=self.ValidationError("Concurrent pricing violation during save"),
        ):
            mixin_resp = tax_admin.changeform_view(mixin_req, object_id=str(bad_tax.pk))
        self.assertEqual(mixin_resp.status_code, 302)
        msgs = [str(m) for m in messages.get_messages(mixin_req)]
        self.assertTrue(any("Concurrent pricing violation" in m for m in msgs))


# Catalog Hardening Integration Test Case
class CatalogHardeningIntegrationTestCase(APITestCase):
    """Regression suite for Phases 1-7: Image scopes, composite ownership, attributes, media lengths, search, and RBAC."""

    def setUp(self):
        from catalog.models import TaxRate

        self.public_client = self.client_class()
        self.regular_user = User.objects.create_user(
            email="hardening_customer@example.com",
            password="StrongPassword123!",
            is_active=True,
        )
        self.staff_user = User.objects.create_user(
            email="hardening_staff@example.com",
            password="StrongPassword123!",
            is_active=True,
            is_staff=True,
        )
        self.superuser = User.objects.create_superuser(
            email="hardening_admin@example.com",
            password="SuperPassword123!",
        )
        role, _ = Role.objects.get_or_create(
            code="hardening_catalog_mgr",
            defaults={"name": "Hardening Catalog Manager"},
        )
        for code, name, action_name in (
            ("catalog.category.manage", "Manage Categories", "manage"),
            ("catalog.product.view", "View Products", "view"),
            ("catalog.product.create", "Create Products", "create"),
            ("catalog.product.update", "Update Products", "update"),
            ("catalog.product.delete", "Delete Products", "delete"),
        ):
            perm, _ = Permission.objects.get_or_create(
                code=code, defaults={"name": name, "module": "catalog", "action": action_name}
            )
            RolePermission.objects.get_or_create(role=role, permission=perm)
        UserRoleAssignment.objects.get_or_create(user=self.staff_user, role=role, is_active=True)

        self.category = Category.objects.create(
            name="Fashion Apparel", slug="fashion-apparel", is_active=True
        )
        self.brand = Brand.objects.create(name="UrbanLoom", slug="urbanloom", is_active=True)
        self.product = Product.objects.create(
            name="Cotton T-Shirt",
            slug="cotton-t-shirt",
            sku="TEE-001",
            description="Breathable organic combed cotton tee",
            short_description="Organic cotton",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.other_product = Product.objects.create(
            name="Linen Trousers",
            slug="linen-trousers",
            sku="LIN-001",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )

        # Configure variant and dynamic attributes
        self.attr_color = AttributeDefinition.objects.create(
            name="Color", code="color", data_type=AttributeDefinition.DataType.SELECT
        )
        AttributeOption.objects.create(attribute=self.attr_color, label="Red", value="red")
        AttributeOption.objects.create(attribute=self.attr_color, label="Blue", value="blue")
        CategoryAttribute.objects.create(
            category=self.category, attribute=self.attr_color, is_variant_attribute=True, is_filterable=True
        )
        self.attr_tags = AttributeDefinition.objects.create(
            name="Tags", code="tags", data_type=AttributeDefinition.DataType.MULTISELECT
        )
        AttributeOption.objects.create(attribute=self.attr_tags, label="Cotton", value="cotton")
        AttributeOption.objects.create(attribute=self.attr_tags, label="Summer", value="summer")
        CategoryAttribute.objects.create(
            category=self.category, attribute=self.attr_tags, is_filterable=True
        )
        self.attr_weight = AttributeDefinition.objects.create(
            name="Weight", code="weight", data_type=AttributeDefinition.DataType.DECIMAL, unit="kg"
        )
        CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_weight,
            is_filterable=True,
            validation_config={"min": 0.05, "max": 50.0},
        )
        self.attr_notes = AttributeDefinition.objects.create(
            name="Care Code", code="care_code", data_type=AttributeDefinition.DataType.TEXT
        )
        CategoryAttribute.objects.create(
            category=self.category,
            attribute=self.attr_notes,
            validation_config={"regex": r"^CARE-[0-9]{2}$"},
        )

        self.var_red = ProductVariant.objects.create(
            product=self.product, sku="TEE-RED", attributes={"color": "red"}, is_active=True
        )
        self.var_blue = ProductVariant.objects.create(
            product=self.product, sku="TEE-BLU", attributes={"color": "blue"}, is_active=True
        )
        self.var_other = ProductVariant.objects.create(
            product=self.other_product, sku="LIN-BLU", attributes={"color": "blue"}, is_active=True
        )
        self.TaxRate = TaxRate

    def test_independent_product_and_variant_primary_images_api_and_mismatch_400(self):
        self.client.force_authenticate(user=self.staff_user)
        images_url = reverse("product-images", kwargs={"pk": self.product.pk})

        # 1. Create product-level primary image + gallery image
        r_p1 = self.client.post(
            images_url,
            {"image": create_test_image("prod_main.png"), "is_primary": True, "display_order": 0},
            format="multipart",
        )
        self.assertEqual(r_p1.status_code, status.HTTP_201_CREATED)
        p1_id = r_p1.data["id"]

        # 2. Create primary + non-primary images for Red and Blue variants independently
        r_red1 = self.client.post(
            images_url,
            {
                "variant": str(self.var_red.pk),
                "image": create_test_image("red1.png"),
                "is_primary": True,
                "display_order": 1,
            },
            format="multipart",
        )
        r_red2 = self.client.post(
            images_url,
            {
                "variant": str(self.var_red.pk),
                "image": create_test_image("red2.png"),
                "is_primary": False,
                "display_order": 2,
            },
            format="multipart",
        )
        r_blue1 = self.client.post(
            images_url,
            {
                "variant": str(self.var_blue.pk),
                "image": create_test_image("blue1.png"),
                "is_primary": True,
                "display_order": 1,
            },
            format="multipart",
        )
        self.assertEqual(r_red1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r_red2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r_blue1.status_code, status.HTTP_201_CREATED)

        # Product-level primary AND both variant primaries remain active concurrently
        self.assertTrue(ProductImage.objects.get(pk=p1_id).is_primary)
        self.assertTrue(ProductImage.objects.get(pk=r_red1.data["id"]).is_primary)
        self.assertTrue(ProductImage.objects.get(pk=r_blue1.data["id"]).is_primary)

        # 3. Promote red2 via set-primary -> ONLY unmarks red1; product primary & blue1 stay intact
        promote_url = reverse(
            "product-set-primary-image",
            kwargs={"pk": self.product.pk, "image_id": r_red2.data["id"]},
        )
        r_prom = self.client.post(promote_url)
        self.assertEqual(r_prom.status_code, status.HTTP_200_OK)
        self.assertFalse(ProductImage.objects.get(pk=r_red1.data["id"]).is_primary)
        self.assertTrue(ProductImage.objects.get(pk=r_red2.data["id"]).is_primary)
        self.assertTrue(ProductImage.objects.get(pk=p1_id).is_primary)
        self.assertTrue(ProductImage.objects.get(pk=r_blue1.data["id"]).is_primary)

        # 4. Product detail primary_image strictly selects product-level primary image
        prod_detail = self.public_client.get(reverse("product-detail", kwargs={"pk": self.product.pk}))
        self.assertEqual(prod_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(prod_detail.data["primary_image"]["id"], p1_id)

        # 5. Filter product images by ?variant= and ?variant=null
        red_only = self.public_client.get(f"{images_url}?variant={self.var_red.pk}")
        self.assertEqual(red_only.status_code, status.HTTP_200_OK)
        self.assertEqual(len(red_only.data), 2)
        prod_only = self.public_client.get(f"{images_url}?variant=null")
        self.assertEqual(prod_only.status_code, status.HTTP_200_OK)
        self.assertEqual(len(prod_only.data), 1)
        self.assertEqual(prod_only.data[0]["id"], p1_id)

        # 6. Reject cross-product mismatched variant on POST and PATCH with HTTP 400
        r_bad_create = self.client.post(
            images_url,
            {"variant": str(self.var_other.pk), "image": create_test_image("bad.png")},
            format="multipart",
        )
        self.assertEqual(r_bad_create.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("variant", r_bad_create.data)

        patch_url = reverse(
            "product-image-detail",
            kwargs={"pk": self.product.pk, "image_id": r_red2.data["id"]},
        )
        r_bad_patch = self.client.patch(
            patch_url, {"variant": str(self.var_other.pk)}, format="json"
        )
        self.assertEqual(r_bad_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("variant", r_bad_patch.data)

        # 7. Deleting unreferenced variant cascades its variant images, keeping product primary
        del_var = self.client.delete(reverse("variant-detail", kwargs={"pk": self.var_red.pk}))
        self.assertEqual(del_var.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(ProductImage.objects.filter(pk=r_red1.data["id"]).exists())
        self.assertFalse(ProductImage.objects.filter(pk=r_red2.data["id"]).exists())
        self.assertTrue(ProductImage.objects.filter(pk=p1_id).exists())

    def test_category_cycle_invalid_attribute_type_media_length_and_jsonb_search(self):
        # 1. Category self-parent & indirect cycle blocked via API (400) and model clean()
        self.client.force_authenticate(user=self.staff_user)
        child_cat = Category.objects.create(
            name="Topwear", slug="topwear", parent=self.category, is_active=True
        )
        grandchild = Category.objects.create(
            name="Tees", slug="tees", parent=child_cat, is_active=True
        )
        r_self = self.client.patch(
            reverse("category-detail", kwargs={"pk": self.category.pk}),
            {"parent": str(self.category.pk)},
            format="json",
        )
        self.assertEqual(r_self.status_code, status.HTTP_400_BAD_REQUEST)
        r_cycle = self.client.patch(
            reverse("category-detail", kwargs={"pk": self.category.pk}),
            {"parent": str(grandchild.pk)},
            format="json",
        )
        self.assertEqual(r_cycle.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Invalid AttributeDefinition.data_type returns 400
        self.client.force_authenticate(user=self.superuser)
        r_bad_attr = self.client.post(
            reverse("attribute-list"),
            {"name": "Video", "code": "video", "data_type": "video"},
            format="json",
        )
        self.assertEqual(r_bad_attr.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Dynamic attribute validation_config & non-finite decimal rejection + JSONB @> filtering
        self.client.force_authenticate(user=self.staff_user)
        prod_url = reverse("product-list")
        r_bad_min = self.client.post(
            prod_url,
            {
                "name": "Feather Tee",
                "sku": "FTH-01",
                "category": str(self.category.pk),
                "attributes": {"weight": 0.01, "care_code": "CARE-10"},
            },
            format="json",
        )
        self.assertEqual(r_bad_min.status_code, status.HTTP_400_BAD_REQUEST)

        r_bad_regex = self.client.post(
            prod_url,
            {
                "name": "Bad Care Tee",
                "sku": "BDC-01",
                "category": str(self.category.pk),
                "attributes": {"weight": 0.5, "care_code": "INVALID"},
            },
            format="json",
        )
        self.assertEqual(r_bad_regex.status_code, status.HTTP_400_BAD_REQUEST)

        r_bad_nan = self.client.post(
            prod_url,
            {
                "name": "NaN Tee",
                "sku": "NAN-01",
                "category": str(self.category.pk),
                "attributes": {"weight": "NaN", "care_code": "CARE-10"},
            },
            format="json",
        )
        self.assertEqual(r_bad_nan.status_code, status.HTTP_400_BAD_REQUEST)

        r_good = self.client.post(
            prod_url,
            {
                "name": "Organic Summer Tee",
                "sku": "org-sum-01",
                "slug": "Organic-Summer-Tee",
                "category": str(self.category.pk),
                "brand": str(self.brand.pk),
                "attributes": {
                    "weight": "0.35",
                    "care_code": "CARE-12",
                    "tags": ["cotton", "summer"],
                },
            },
            format="json",
        )
        self.assertEqual(r_good.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r_good.data["sku"], "ORG-SUM-01")
        self.assertEqual(r_good.data["slug"], "organic-summer-tee")

        # JSONB @> containment filter works for scalar, decimal, and multiselect arrays
        if connection.vendor == "postgresql":
            res_tag = self.public_client.get(prod_url, {"attr__tags": "cotton"})
            self.assertEqual(res_tag.status_code, status.HTTP_200_OK)
            self.assertEqual(res_tag.data["count"], 1)
            self.assertEqual(res_tag.data["results"][0]["sku"], "ORG-SUM-01")

        res_wt = self.public_client.get(prod_url, {"attr__weight": "0.35"})
        self.assertEqual(res_wt.status_code, status.HTTP_200_OK)
        self.assertEqual(res_wt.data["count"], 1)

        # Case-insensitive substring search across Product description/name/sku, Category, Brand
        self.assertEqual(
            self.public_client.get(f"{prod_url}?search=combed").data["count"],
            1,
        )
        self.assertEqual(
            self.public_client.get(f"{reverse('category-list')}?search=apparel").data["count"],
            1,
        )
        self.assertEqual(
            self.public_client.get(f"{reverse('brand-list')}?search=urban").data["count"],
            1,
        )

        # 4. Long cloud-storage media path (> 100 chars, <= 500 chars) works cleanly
        long_path = "products/images/" + ("cdn-folder/" * 25) + "hero-banner.webp"
        self.assertGreater(len(long_path), 100)
        self.assertLessEqual(len(long_path), 500)
        long_cat = Category.objects.create(
            name="Long Media Cat", slug="long-media-cat", image=long_path, is_active=True
        )
        long_brand = Brand.objects.create(
            name="Long Media Brand", slug="long-media-brand", logo=long_path, is_active=True
        )
        long_img = ProductImage.objects.create(
            product=self.product, image=long_path, is_primary=False
        )
        long_cat.refresh_from_db()
        long_brand.refresh_from_db()
        long_img.refresh_from_db()
        self.assertEqual(long_cat.image.name, long_path)
        self.assertEqual(long_brand.logo.name, long_path)
        self.assertEqual(long_img.image.name, long_path)

        # 5. Slug normalization preserved directly at model save()
        mixed_cat = Category.objects.create(name="Mixed Case", slug="  Mixed-CASE-Slug  ")
        self.assertEqual(mixed_cat.slug, "mixed-case-slug")

        # 6. Regular authenticated customer cannot mutate images or categories (403)
        self.client.force_authenticate(user=self.regular_user)
        self.assertEqual(
            self.client.post(
                reverse("product-images", kwargs={"pk": self.product.pk}),
                {"image": create_test_image("unauth.png")},
                format="multipart",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )


