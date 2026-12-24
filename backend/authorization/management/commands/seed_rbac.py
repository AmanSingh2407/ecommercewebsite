from django.core.management.base import BaseCommand
from django.db import transaction
from authorization.models import Role, Permission, RolePermission


SYSTEM_ROLES = [
    {
        "code": "store_owner",
        "name": "Store Owner",
        "description": "Full ownership of the e-commerce installation with absolute privileges.",
    },
    {
        "code": "store_admin",
        "name": "Store Admin",
        "description": "Administrative authority over store settings, staff, and operations.",
    },
    {
        "code": "store_manager",
        "name": "Store Manager",
        "description": "Day-to-day operational control over catalog, inventory, and orders.",
    },
    {
        "code": "product_manager",
        "name": "Product Manager",
        "description": "Management of product listings, categories, variants, and pricing.",
    },
    {
        "code": "order_manager",
        "name": "Order Manager",
        "description": "Order processing, cancellation, status updates, and returns.",
    },
    {
        "code": "inventory_manager",
        "name": "Inventory Manager",
        "description": "Stock tracking, stock movements, adjustments, and reorder levels.",
    },
    {
        "code": "marketing_manager",
        "name": "Marketing Manager",
        "description": "Discount coupons, marketing campaigns, promotions, and SEO content.",
    },
    {
        "code": "finance_manager",
        "name": "Finance Manager",
        "description": "Financial accounting, payouts, tax settings, and revenue analytics.",
    },
    {
        "code": "support_agent",
        "name": "Support Agent",
        "description": "Customer assistance, ticket handling, order viewing, and dispute resolution.",
    },
    {
        "code": "vendor",
        "name": "Vendor",
        "description": "Merchant seller in multi-vendor mode managing their own catalog and payouts.",
    },
    {
        "code": "vendor_staff",
        "name": "Vendor Staff",
        "description": "Staff member working under a specific merchant vendor.",
    },
    {
        "code": "delivery_manager",
        "name": "Delivery Manager",
        "description": "Logistics coordination, carrier allocation, and delivery routes.",
    },
    {
        "code": "delivery_partner",
        "name": "Delivery Partner",
        "description": "Courier or delivery driver with order fulfillment delivery updates.",
    },
    {
        "code": "warehouse_manager",
        "name": "Warehouse Manager",
        "description": "Physical warehouse storage location, zone, and bin management.",
    },
    {
        "code": "warehouse_staff",
        "name": "Warehouse Staff",
        "description": "Warehouse picking, packing, and dispatch handling.",
    },
    {
        "code": "customer",
        "name": "Customer",
        "description": "Default customer account for shopping, order placement, and profile management.",
    },
]

MODULE_PERMISSIONS = [
    # Store Configuration
    ("store", "profile.view", "View Store Profile", "view"),
    ("store", "profile.update", "Update Store Profile", "update"),
    ("store", "config.view", "View Store Configuration", "view"),
    ("store", "config.update", "Update Store Configuration", "update"),

    # Authorization & RBAC
    ("accounts", "staff.view", "View Staff", "view"),
    ("accounts", "staff.create", "Create Staff", "create"),
    ("accounts", "staff.update", "Update Staff", "update"),
    ("accounts", "staff.deactivate", "Deactivate Staff", "deactivate"),
    ("authorization", "role.view", "View Roles", "view"),
    ("authorization", "role.create", "Create Roles", "create"),
    ("authorization", "role.update", "Update Roles", "update"),
    ("authorization", "role.delete", "Delete Roles", "delete"),
    ("authorization", "role.manage_permissions", "Manage Role Permissions", "manage"),
    ("authorization", "permission.view", "View Permissions", "view"),
    ("authorization", "user_role.view", "View User Roles", "view"),
    ("authorization", "user_role.assign", "Assign User Roles", "assign"),
    ("authorization", "user_role.remove", "Revoke User Roles", "remove"),

    # Catalog
    ("catalog", "product.view", "View Products", "view"),
    ("catalog", "product.create", "Create Products", "create"),
    ("catalog", "product.update", "Update Products", "update"),
    ("catalog", "product.delete", "Delete Products", "delete"),
    ("catalog", "category.manage", "Manage Categories", "manage"),

    # Pricing
    ("pricing", "price_list.view", "View Price Lists", "view"),
    ("pricing", "price_list.manage", "Manage Price Lists", "manage"),

    # Inventory & Warehouses
    ("inventory", "stock.view", "View Stock Levels", "view"),
    ("inventory", "stock.update", "Update Stock Levels", "update"),
    ("warehouses", "warehouse.manage", "Manage Warehouses", "manage"),

    # Orders & Payments
    ("orders", "order.view", "View Orders", "view"),
    ("orders", "order.update", "Update Orders", "update"),
    ("orders", "order.cancel", "Cancel Orders", "cancel"),
    ("orders", "order.refund", "Process Refunds", "refund"),
    ("payments", "payment.view", "View Payments", "view"),
    ("payments", "transaction.view", "View Payment Transactions", "view"),
    ("payments", "transaction.reconcile", "Review Payment Reconciliation", "reconcile"),
    ("payments", "cod.view", "View COD Collections", "view"),
    ("payments", "cod.record", "Record COD Collections", "record"),
    ("payments", "cod.verify", "Verify or Reject COD Collections", "verify"),
    ("payments", "cod.reconcile", "Reconcile or Dispute COD Collections", "reconcile"),
    ("payments", "webhook.view", "View Payment Webhooks", "view"),
    ("payments", "refund.view", "View Refunds", "view"),
    ("payments", "refund.request", "Request Refunds", "request"),
    ("payments", "refund.approve", "Approve Refunds", "approve"),
    ("payments", "refund.reject", "Reject Refunds", "reject"),
    ("payments", "refund.execute", "Execute Refunds", "execute"),
    ("payments", "refund.reconcile", "Reconcile Refunds", "reconcile"),
    ("payments", "webhook.retry", "Retry Failed Payment Webhooks", "retry"),

    # Shipping
    ("shipping", "shipment.view", "View Shipments", "view"),
    ("shipping", "shipment.manage", "Manage Shipments", "manage"),
    ("shipping", "delivery.update", "Update Delivery Status", "update"),

    *[
        ("shipping", f"{resource}.{action}", f"{action.title()} Shipping {label}", action)
        for resource, label in (
            ("zone", "Zones"), ("zone_rule", "Zone Rules"),
            ("method", "Methods"), ("rate", "Rates"),
        )
        for action in ("view", "create", "update", "activate", "deactivate")
    ],

    # Customers
    ("customers", "customer.view", "View Customers", "view"),
    ("customers", "customer.manage", "Manage Customers", "manage"),

    # Marketing & Promotions
    ("promotions", "coupon.view", "View Coupons", "view"),
    ("promotions", "coupon.manage", "Manage Coupons", "manage"),

    # Reports
    ("reports", "sales.view", "View Sales Reports", "view"),
    ("reports", "export.run", "Run Analytics Exports", "export"),
]


class Command(BaseCommand):
    help = "Idempotently seeds MindManthan system roles, permissions, and role mappings."

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Seeding dynamic RBAC permissions and system roles..."))

        # 1. Seed Permissions
        permissions_dict = {}
        for module, action_key, name, action in MODULE_PERMISSIONS:
            code = f"{module}.{action_key}"
            # Never reactivate a deliberately disabled financial permission.
            sync = Permission.objects.get_or_create if module == "payments" else Permission.objects.update_or_create
            perm, created = sync(
                code=code,
                defaults={
                    "name": name,
                    "module": module,
                    "action": action,
                    "is_active": True,
                }
            )
            permissions_dict[code] = perm

        self.stdout.write(self.style.SUCCESS(f"Synchronized {len(permissions_dict)} system permissions."))

        # 2. Seed System Roles
        roles_dict = {}
        for role_data in SYSTEM_ROLES:
            code = role_data["code"]
            role, created = Role.objects.update_or_create(
                code=code,
                defaults={
                    "name": role_data["name"],
                    "description": role_data["description"],
                    "is_system_role": True,
                    "is_active": True,
                }
            )
            roles_dict[code] = role

        self.stdout.write(self.style.SUCCESS(f"Synchronized {len(roles_dict)} system roles."))

        # 3. Role-Permission Mappings (Idempotent)
        # Financial access is explicitly provisioned outside this seed. Keep existing grants.
        all_perm_codes = {code for code in permissions_dict if not code.startswith("payments.")}

        ROLE_MAPPINGS = {
            "store_owner": all_perm_codes,
            "store_admin": all_perm_codes,
            "store_manager": {
                c for c in all_perm_codes if not c.startswith(("authorization.role", "accounts.staff.")) and not c.startswith("store.config")
            },
            "product_manager": {
                c for c in all_perm_codes if c.startswith("catalog.") or c.startswith("pricing.") or c.startswith("inventory.")
            },
            "order_manager": {
                c for c in all_perm_codes if c.startswith(("orders.", "customers."))
            } | {
                "shipping.shipment.view", "shipping.shipment.manage", "shipping.delivery.update",
                "shipping.zone.view", "shipping.zone_rule.view", "shipping.method.view", "shipping.rate.view"
            },
            "inventory_manager": {
                c for c in all_perm_codes if c.startswith("inventory.") or c.startswith("warehouses.") or c.startswith("catalog.product.view")
            },
            "marketing_manager": {
                c for c in all_perm_codes if c.startswith("promotions.") or c.startswith("customers.customer.view")
            },
            "finance_manager": {
                c for c in all_perm_codes if c.startswith("reports.") or c.startswith("orders.order.view")
                or c == "shipping.rate.view"
            },
            "support_agent": {
                "orders.order.view", "shipping.shipment.view", "customers.customer.view", "catalog.product.view"
            },
            "delivery_partner": {
                "shipping.delivery.update", "shipping.shipment.view"
            },
            "customer": {
                "catalog.product.view"
            },
        }

        total_mappings = 0
        for role_code, codes in ROLE_MAPPINGS.items():
            role = roles_dict[role_code]
            for code in codes:
                perm = permissions_dict.get(code)
                if perm:
                    RolePermission.objects.get_or_create(role=role, permission=perm)
                    total_mappings += 1

        self.stdout.write(self.style.SUCCESS(f"Successfully mapped {total_mappings} role-permission grants."))
        self.stdout.write(self.style.SUCCESS("RBAC seed completed idempotently."))
