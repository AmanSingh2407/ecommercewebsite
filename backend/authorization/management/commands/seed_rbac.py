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
    # Vendor Offer Moderation & Pricing (explicitly provisioned; excluded from prefix auto-grants)
    ("catalog", "offer.view", "View Vendor Offers (Admin)", "view"),
    ("catalog", "offer.view_history", "View Vendor Offer History (Admin)", "view"),
    ("catalog", "offer.review", "Review Vendor Offers (Legacy Combined)", "manage"),
    ("catalog", "offer.approve", "Approve Vendor Offers", "approve"),
    ("catalog", "offer.reject", "Reject Vendor Offers", "reject"),
    ("catalog", "offer.suspend", "Suspend Vendor Offers", "suspend"),
    ("catalog", "offer.unsuspend", "Unsuspend Vendor Offers", "unsuspend"),
    ("catalog", "offer.pricing.view", "View Vendor Offer Pricing (Admin)", "view"),
    ("catalog", "offer.pricing.manage", "Manage Vendor Offer Pricing (Admin)", "manage"),

    # Vendor Offer Inventory (explicitly provisioned; excluded from prefix auto-grants)
    ("inventory", "offer.view", "View Vendor Offer Inventory (Admin)", "view"),
    ("inventory", "offer.manage", "Manage Vendor Offer Inventory (Admin)", "manage"),
    ("inventory", "offer.reserve", "Reserve Vendor Offer Stock (Internal)", "reserve"),

    # Pricing
    ("pricing", "price_list.view", "View Price Lists", "view"),
    ("pricing", "price_list.manage", "Manage Price Lists", "manage"),

    # Inventory & Warehouses
    ("inventory", "stock.view", "View Stock Levels", "view"),
    ("inventory", "stock.update", "Update Stock Levels", "update"),
    ("warehouses", "warehouse.manage", "Manage Warehouses", "manage"),
    # Vendor & Warehouse Administration (explicitly provisioned; excluded from prefix auto-grants)
    ("vendors", "view", "View Vendors (Admin)", "view"),
    ("vendors", "activate", "Activate or Reactivate Vendors (Admin)", "activate"),
    ("vendors", "suspend", "Suspend Vendors (Admin)", "suspend"),
    ("vendors", "close", "Close Vendors (Admin)", "close"),
    ("vendors", "review_kyc", "Review Vendor KYC (Admin)", "review"),
    ("vendors", "verify_document", "Verify or Reject Vendor Documents (Admin)", "verify"),
    ("vendors", "verify_bank", "Verify or Reject Vendor Bank Accounts (Admin)", "verify"),
    ("vendors", "reveal_kyc", "Reveal Masked Vendor KYC (Admin)", "reveal"),
    ("vendors", "reveal_bank", "Reveal Masked Vendor Bank Details (Admin)", "reveal"),
    ("vendors", "dispose_evidence", "Dispose Vendor Evidence (Admin)", "dispose"),
    ("warehouses", "approve", "Approve or Reject Vendor Warehouses (Admin)", "approve"),
    ("warehouses", "reveal_contact", "Reveal Masked Warehouse Contact (Admin)", "reveal"),
    ("warehouses", "reveal_address", "Reveal Masked Warehouse Address (Admin)", "reveal"),

    # Shared Secure Media Infrastructure (SPA-12B; excluded from prefix auto-grants)
    ("media", "asset.view", "View Media Asset Metadata (Admin)", "view"),
    ("media", "asset.manage", "Manage Media Asset Lifecycle (Admin)", "manage"),
    ("media", "private.view", "Authorize Private Media Access (Admin)", "view"),
    ("media", "cleanup.run", "Execute Orphan Media Cleanup (Admin)", "manage"),

    # Orders & Payments
    ("orders", "return.view", "View Marketplace Returns", "view"),
    ("orders", "return.review", "Start Return Review", "review"),
    ("orders", "return.approve", "Approve Return Quantities", "approve"),
    ("orders", "return.reject", "Reject Returns", "reject"),
    ("orders", "return.pickup", "Manage Reverse Pickups", "pickup"),
    ("orders", "return.inspect", "Inspect Returned Items", "inspect"),
    ("orders", "return.evidence.view", "View Private Return Evidence", "view"),
    ("support", "ticket.view", "Read Support Tickets", "view"),
    ("support", "ticket.reply", "Reply to Support Tickets", "manage"),
    ("support", "ticket.manage", "Change Support Ticket Status", "manage"),
    ("support", "attachment.view", "Read Support Ticket Attachments", "view"),

    # Contact Us Inquiries (FE-1D)
    ("content", "contact.view", "View Contact Inquiries", "view"),
    ("content", "contact.manage", "Manage Contact Inquiry Status", "manage"),

    # Gift Cards Administration (FE-1F Phase 3)
    ("gift_cards", "card.view", "View Gift Cards and Purchases (Admin)", "view"),
    ("gift_cards", "card.manage", "Suspend or Reactivate Gift Cards (Admin)", "manage"),
    ("gift_cards", "reconciliation.view", "View Gift Card Reconciliation and Stats (Admin)", "view"),
    ("finance", "journal.read", "View Own Seller Journal", "view"),
    ("finance", "ledger.view", "View Seller Finance Ledger", "view"),
    ("finance", "balance.read", "Read Own Recorded Ledger Balances", "view"),
    ("finance", "balance.view", "Read Seller Recorded Ledger Balances", "view"),
    ("finance", "balance.classify", "Record Approved Ledger Account Classifications", "manage"),
    ("finance", "settlement.read", "Read Own Settlement Evidence", "view"),
    ("finance", "settlement.view", "Read Seller Settlement Evidence", "view"),
    ("finance", "settlement.prepare", "Prepare Seller Settlement Drafts", "manage"),
    ("finance", "settlement.review", "Review or Cancel Seller Settlement Drafts", "manage"),
    ("finance", "payout.read", "Read Own Payout Evidence", "view"),
    ("finance", "payout.view", "Read Seller Payout Evidence", "view"),
    ("finance", "payout.prepare", "Prepare Seller Payout Evidence", "manage"),
    ("finance", "payout.evidence.record", "Record Payout Trace Evidence", "manage"),
    ("finance", "statement.read", "Read Own Ledger Statements", "view"),
    ("finance", "statement.view", "Read Seller Ledger Statements", "view"),
    ("finance", "statement.download", "Download Own Ledger Statements", "view"),
    ("finance", "statement.export", "Export Seller Ledger Statements", "view"),
    ("finance", "rule.manage", "Record Draft Commission Terms", "manage"),
    ("orders", "return.financial.view", "View Historical Return Finances", "view"),
    ("orders", "invoice.view", "View Marketplace Invoices", "view"),
    ("orders", "invoice.manage", "Prepare Marketplace Invoice Drafts", "manage"),
    ("orders", "order.view", "View Orders", "view"),
    ("orders", "order.update", "Update Orders", "update"),
    ("orders", "order.cancel", "Cancel Orders", "cancel"),
    ("orders", "order.refund", "Process Refunds", "refund"),
    ("orders", "marketplace.view", "View Marketplace Parent Orders (Admin)", "view"),
    ("orders", "marketplace.cancel", "Cancel Marketplace Parent Orders (Admin)", "cancel"),
    ("orders", "suborder.view", "View Marketplace Vendor Suborders", "view"),
    ("orders", "suborder.manage", "Manage Marketplace Vendor Suborders", "manage"),
    ("orders", "suborder.cancel", "Cancel Marketplace Vendor Suborders", "cancel"),
    ("payments", "payment.view", "View Payments", "view"),
    ("payments", "marketplace.view", "View Marketplace Payments (Admin)", "view"),
    ("payments", "marketplace.reconcile", "Reconcile Marketplace Payments (Admin)", "reconcile"),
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
    ("shipping", "shipment.track", "Update Marketplace Shipment Tracking", "track"),
    ("shipping", "shipment.cancel", "Cancel Marketplace Shipments", "cancel"),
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
    ("promotions", "marketplace.view", "View Marketplace Promotions (Admin)", "view"),
    ("promotions", "marketplace.manage", "Manage Marketplace Promotions (Admin)", "manage"),

    # Reports
    ("reviews", "admin.view", "View Marketplace Product Reviews", "view"),
    ("reviews", "admin.moderate", "Moderate Marketplace Product Reviews", "moderate"),
    ("reports", "sales.view", "View Sales Reports", "view"),
    ("reports", "export.run", "Run Analytics Exports", "export"),
]


# Command
class Command(BaseCommand):
    help = "Idempotently seeds MindManthan system roles, permissions, and role mappings."

    # Command Execution
    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Seeding dynamic RBAC permissions and system roles..."))

        # 1. Seed Permissions
        permissions_dict = {}
        for module, action_key, name, action in MODULE_PERMISSIONS:
            code = f"{module}.{action_key}"
            # Never reactivate a deliberately disabled financial or sensitive vendor/warehouse permission.
            sensitive_perm = (
                module in ("payments", "reviews", "vendors", "media", "finance", "support", "gift_cards")
                or code.startswith(("orders.return.", "warehouses.approve", "warehouses.reveal_", "content.contact."))
            )
            sync = Permission.objects.get_or_create if sensitive_perm else Permission.objects.update_or_create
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
        # Financial, offer-moderation, offer-inventory, and marketplace-order permissions
        # are excluded from automatic role prefixes.
        all_perm_codes = {
            code for code in permissions_dict
            if not code.startswith((
                "payments.",
                "finance.",
                "support.",
                "reviews.",
                "catalog.offer.",
                "inventory.offer.",
                "orders.suborder.",
                "orders.invoice.",
                "orders.return.",
                "orders.marketplace.",
                "shipping.shipment.track",
                "shipping.shipment.cancel",
                "promotions.marketplace.",
                "vendors.",
                "warehouses.approve",
                "warehouses.reveal_",
                "content.contact.",
                "gift_cards.",
                "media.",
            ))
        }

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
