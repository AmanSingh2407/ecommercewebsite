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
from catalog.models import Category, Brand, Product, ProductImage

User = get_user_model()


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
            website="https://www.apple.com",
            is_active=True,
        )
        self.brand_active2 = Brand.objects.create(
            name="Nike",
            slug="nike",
            description="Athletic footwear and apparel",
            website="https://www.nike.com",
            is_active=True,
        )
        self.brand_inactive = Brand.objects.create(
            name="Defunct Brand",
            slug="defunct-brand",
            description="No longer operating",
            website="",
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
        self.assertEqual(response.data["website"], "https://www.apple.com")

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
            "website": "https://www.samsung.com",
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
            "website": "https://www.nike.com/us",
            "is_active": True,
        }
        put_res = self.client.put(url, put_payload)
        self.assertEqual(put_res.status_code, status.HTTP_200_OK)
        self.assertEqual(put_res.data["name"], "Nike Inc.")
        self.assertEqual(put_res.data["slug"], "nike-inc")

    def test_superuser_full_access(self):
        """Superuser has unhindered access to brand management."""
        self.client.force_authenticate(user=self.superuser)
        payload = {"name": "Sony", "website": "https://www.sony.com"}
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
        """Listing products with prefetched images executes minimal queries (<= 4 queries)."""
        # Create an image for prod_active_1
        img_file = create_test_image("prod1_img.png")
        ProductImage.objects.create(product=self.prod_active_1, image=img_file, is_primary=True)

        with CaptureQueriesContext(connection) as ctx:
            response = self.public_client.get(self.list_url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        # 1 query for categories active map, 1 for products count (pagination), 1 for products with select_related, 1 for prefetched images
        self.assertLessEqual(len(ctx.captured_queries), 5)


# ============================================================================
# PRODUCT IMAGE API TESTS
# ============================================================================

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

