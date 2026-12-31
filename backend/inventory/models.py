"""
MindManthan Universal E-Commerce Backend — Inventory Management Models
Module: inventory.models

Implements decoupled, single-installation inventory tracking models:
1. Inventory         — Product-level (variant=NULL) & variant-level on-hand/reserved stock.
2. StockMovement     — Append-only immutable audit log for physical stock changes.
3. StockReservation  — Time-bounded reservation holds preventing concurrent overselling.

Architectural Rules:
- Zero stock fields added to catalog.Product or catalog.ProductVariant.
- Zero pricing fields duplicated inside Inventory.
- Zero multi-tenancy or tenant_id coupling.
- All primary keys use UUIDs and timestamps via core.models.BaseModel / UUIDModel.
"""

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import BaseModel, UUIDModel


# Validate Strict Int
def _validate_strict_int(value, field_name: str, *, min_value: int = 0) -> int:
    """Validates integer quantities strictly, rejecting booleans and below-minimum values."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError({field_name: f"'{field_name}' must be an integer."})
    if value < min_value:
        raise ValidationError({field_name: f"'{field_name}' must be >= {min_value}."})
    return value


# Get Field Values
def _get_field_values(instance, attnames: tuple[str, ...]) -> dict:
    """
    Returns concrete field values from instance.__dict__ when loaded, fetching only
    missing deferred columns in a single lightweight query if needed.
    """
    result = {}
    missing = []
    for attr in attnames:
        if attr in instance.__dict__:
            result[attr] = instance.__dict__[attr]
        else:
            missing.append(attr)

    if missing and instance.pk and not instance._state.adding:
        row = instance.__class__.objects.filter(pk=instance.pk).values(*missing).first()
        if row is not None:
            result.update(row)

    return result


# Prepare Update Fields
def _prepare_update_fields(instance, update_fields):
    """
    Normalizes update_fields lists, automatically includes 'updated_at' when using
    BaseModel/TimeStampedModel, and returns (fields_list, exclude_set, validate_unique).
    """
    deferred_attnames = instance.get_deferred_fields()
    deferred_names = {
        f.name
        for f in instance._meta.concrete_fields
        if f.attname in deferred_attnames
    }

    if update_fields is None:
        return None, deferred_names, True

    fields_list = list(dict.fromkeys(update_fields))
    if not fields_list:
        return [], deferred_names, False

    fields_set = set(fields_list)
    if hasattr(instance, "updated_at") and "updated_at" not in fields_set:
        fields_list.append("updated_at")
        fields_set.add("updated_at")

    all_concrete = {f.name for f in instance._meta.concrete_fields}
    exclude = deferred_names | (all_concrete - fields_set)
    unique_fields = {f.name for f in instance._meta.concrete_fields if f.unique}
    should_validate_unique = bool(fields_set & unique_fields)
    return fields_list, exclude, should_validate_unique


# 1. INVENTORY MODEL

# Stock Balance Entity (Legacy or Offer+Warehouse Scoped)
class Inventory(BaseModel):
    """
    Maintains on-hand and reserved physical stock for either a simple product
    (variant=NULL) or a specific product variant (variant=<ProductVariant>).

    Available quantity (`quantity - reserved_quantity`) is computed dynamically
    and never stored as a separate database column.
    """

    class StockStatus(models.TextChoices):
        IN_STOCK = "IN_STOCK", "In Stock"
        LOW_STOCK = "LOW_STOCK", "Low Stock"
        OUT_OF_STOCK = "OUT_OF_STOCK", "Out of Stock"
        UNTRACKED = "UNTRACKED", "Untracked"
        INACTIVE = "INACTIVE", "Inactive"

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.RESTRICT,
        related_name="inventories",
        help_text="Parent catalog Product. Restricted from deletion while inventory exists.",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.RESTRICT,
        related_name="inventories",
        null=True,
        blank=True,
        help_text="Optional catalog ProductVariant. NULL indicates product-level inventory.",
    )
    offer = models.ForeignKey(
        "catalog.VendorOffer",
        on_delete=models.PROTECT,
        related_name="inventories",
        null=True,
        blank=True,
        db_index=False,
        help_text="Optional marketplace VendorOffer. NULL indicates legacy single-vendor inventory.",
    )
    warehouse = models.ForeignKey(
        "warehouses.Warehouse",
        on_delete=models.PROTECT,
        related_name="inventories",
        null=True,
        blank=True,
        db_index=False,
        help_text="Optional seller Warehouse. Must be set iff offer is set.",
    )
    quantity = models.PositiveIntegerField(
        default=0,
        help_text="Current physical on-hand stock quantity (>= 0).",
    )
    reserved_quantity = models.PositiveIntegerField(
        default=0,
        help_text="Currently reserved stock quantity held by active reservations (0 <= reserved <= quantity).",
    )
    low_stock_threshold = models.PositiveIntegerField(
        default=0,
        help_text="Non-negative threshold below or at which tracked available stock is reported as LOW_STOCK.",
    )
    track_inventory = models.BooleanField(
        default=True,
        db_index=True,
        help_text="If False, quantity-based purchase limits are bypassed while active status still applies.",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Whether this inventory record is active for storefront availability.",
    )

    class Meta:
        verbose_name = "Inventory"
        verbose_name_plural = "Inventories"
        ordering = ["-created_at"]
        # PostgreSQL composite FK 'inv_prod_variant_fk' on (product_id, variant_id) ->
        # catalog_productvariant(product_id, id) is enforced via migration inventory.0002.
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="inv_quantity_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(reserved_quantity__gte=0),
                name="inv_reserved_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(reserved_quantity__lte=F("quantity")),
                name="inv_reserved_lte_quantity",
            ),
            models.CheckConstraint(
                condition=Q(low_stock_threshold__gte=0),
                name="inv_threshold_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(offer__isnull=True, warehouse__isnull=True)
                | Q(offer__isnull=False, warehouse__isnull=False),
                name="inv_offer_warehouse_pair",
            ),
            # Enforces PostgreSQL uniqueness safely when variant is NULL (legacy product-level inventory)
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(offer__isnull=True, variant__isnull=True),
                name="inv_unique_product_level",
            ),
            models.UniqueConstraint(
                fields=["variant"],
                condition=Q(offer__isnull=True, variant__isnull=False),
                name="inv_unique_variant_level",
            ),
            models.UniqueConstraint(
                fields=["offer", "warehouse"],
                condition=Q(offer__isnull=False),
                name="inv_unique_offer_warehouse",
            ),
        ]
        indexes = [
            models.Index(fields=["product", "variant"], name="inv_product_variant_idx"),
            models.Index(fields=["is_active", "track_inventory"], name="inv_active_track_idx"),
            models.Index(fields=["offer", "warehouse", "is_active"], name="inv_offer_wh_active_idx"),
        ]

    @property
    def available_quantity(self) -> int:
        """Dynamically computes sellable stock (`quantity - reserved_quantity`)."""
        return max(0, int(self.quantity) - int(self.reserved_quantity))

    @property
    def is_out_of_stock(self) -> bool:
        """True when inventory is active, tracked, and available quantity is <= 0."""
        return bool(self.is_active and self.track_inventory and self.available_quantity <= 0)

    @property
    def is_low_stock(self) -> bool:
        """True when active, tracked, > 0 available, and <= positive low_stock_threshold."""
        avail = self.available_quantity
        return bool(
            self.is_active
            and self.track_inventory
            and avail > 0
            and self.low_stock_threshold > 0
            and avail <= self.low_stock_threshold
        )

    @property
    def is_in_stock(self) -> bool:
        """True when inventory is active and either untracked or has available quantity > 0."""
        return bool(self.is_active and (not self.track_inventory or self.available_quantity > 0))

    @property
    def stock_status(self) -> str:
        """Computes normalized availability status string."""
        if not self.is_active:
            return self.StockStatus.INACTIVE
        if not self.track_inventory:
            return self.StockStatus.UNTRACKED
        avail = self.available_quantity
        if avail <= 0:
            return self.StockStatus.OUT_OF_STOCK
        if self.low_stock_threshold > 0 and avail <= self.low_stock_threshold:
            return self.StockStatus.LOW_STOCK
        return self.StockStatus.IN_STOCK

    def can_fulfill(self, requested_quantity: int) -> bool:
        """Checks whether this inventory record can fulfill requested_quantity."""
        if requested_quantity < 1:
            return False
        if not self.is_active:
            return False
        if not self.track_inventory:
            return True
        return self.available_quantity >= requested_quantity

    # Model Validation
    def clean(self):
        super().clean()
        updating = getattr(self, "_updating_fields", None)
        deferred = self.get_deferred_fields()

        needed_attrs = {
            "product_id",
            "variant_id",
            "offer_id",
            "warehouse_id",
            "quantity",
            "reserved_quantity",
            "low_stock_threshold",
            "track_inventory",
            "is_active",
        }
        vals = _get_field_values(self, tuple(sorted(needed_attrs)))

        qty = vals.get("quantity")
        reserved = vals.get("reserved_quantity")
        threshold = vals.get("low_stock_threshold")
        p_id = vals.get("product_id")
        v_id = vals.get("variant_id")
        o_id = vals.get("offer_id")
        w_id = vals.get("warehouse_id")
        track_val = vals.get("track_inventory")
        active_val = vals.get("is_active")

        # Enforce all-or-nothing marketplace scope: both offer and warehouse must be
        # set for vendor-offer stock, or both NULL for legacy catalog stock.
        if (o_id is None) != (w_id is None):
            raise ValidationError(
                {"offer": "offer and warehouse must both be set for marketplace inventory, or both be NULL for legacy inventory."}
            )

        if "quantity" not in deferred and (updating is None or "quantity" in updating):
            _validate_strict_int(qty, "quantity", min_value=0)
        if "reserved_quantity" not in deferred and (updating is None or "reserved_quantity" in updating):
            _validate_strict_int(reserved, "reserved_quantity", min_value=0)
        if "low_stock_threshold" not in deferred and (updating is None or "low_stock_threshold" in updating):
            _validate_strict_int(threshold, "low_stock_threshold", min_value=0)

        if (
            isinstance(qty, int)
            and not isinstance(qty, bool)
            and isinstance(reserved, int)
            and not isinstance(reserved, bool)
            and reserved > qty
        ):
            raise ValidationError(
                {"reserved_quantity": "Reserved quantity cannot exceed total stock quantity."}
            )

        # Validate variant ownership without lazy-loading full Product/Variant when uncached
        if updating is None or "variant" in updating or "product" in updating:
            if p_id and v_id:
                if Inventory.variant.is_cached(self) and "variant_id" not in deferred:
                    var_product_id = self.variant.product_id
                    var_sku = self.variant.sku
                else:
                    variant_model = self._meta.get_field("variant").related_model
                    row = variant_model.objects.filter(pk=v_id).values_list("product_id", "sku").first()
                    if row is not None:
                        var_product_id, var_sku = row
                    else:
                        var_product_id, var_sku = None, str(v_id)

                if var_product_id is not None and var_product_id != p_id:
                    raise ValidationError(
                        {
                            "variant": (
                                f"Selected variant '{var_sku}' belongs to product "
                                f"'{var_product_id}', not '{p_id}'."
                            )
                        }
                    )

            # Immutability check on existing rows: block reassignment and legacy <-> marketplace conversion.
            if not self._state.adding and self.pk:
                prior = Inventory.objects.filter(pk=self.pk).values(
                    "product_id", "variant_id", "offer_id", "warehouse_id"
                ).first()
                if prior is not None and (
                    prior["product_id"] != p_id
                    or prior["variant_id"] != v_id
                    or prior["offer_id"] != o_id
                    or prior["warehouse_id"] != w_id
                ):
                    raise ValidationError("Inventory identity (product, variant, offer, warehouse) is permanent.")

            # Validate offer/warehouse target and ownership parity for marketplace rows.
            if o_id and w_id:
                offer_model = self._meta.get_field("offer").related_model
                wh_model = self._meta.get_field("warehouse").related_model
                offer_row = offer_model.objects.filter(pk=o_id).values_list(
                    "vendor_id", "product_id", "variant_id"
                ).first()
                wh_vendor_id = wh_model.objects.filter(pk=w_id).values_list("vendor_id", flat=True).first()
                if offer_row is not None:
                    o_vendor_id, o_product_id, o_variant_id = offer_row
                    if o_product_id != p_id or o_variant_id != v_id:
                        raise ValidationError(
                            {"offer": "Inventory product and variant must match the selected VendorOffer."}
                        )
                    if wh_vendor_id is not None and o_vendor_id != wh_vendor_id:
                        raise ValidationError(
                            {"warehouse": "Warehouse and VendorOffer must belong to the same vendor."}
                        )

            # Application-level duplicate inventory guard (authoritatively backed by DB UniqueConstraints)
            if o_id and w_id:
                dup_qs = Inventory.objects.filter(offer_id=o_id, warehouse_id=w_id)
                if self.pk:
                    dup_qs = dup_qs.exclude(pk=self.pk)
                if dup_qs.exists():
                    raise ValidationError(
                        {"warehouse": "An inventory record already exists for this offer and warehouse."}
                    )
            elif p_id:
                if v_id is None:
                    dup_qs = Inventory.objects.filter(offer__isnull=True, product_id=p_id, variant__isnull=True)
                else:
                    dup_qs = Inventory.objects.filter(offer__isnull=True, variant_id=v_id)
                if self.pk:
                    dup_qs = dup_qs.exclude(pk=self.pk)
                if dup_qs.exists():
                    target_msg = "this product variant" if v_id else "this product"
                    raise ValidationError(
                        {"product": f"An inventory record already exists for {target_msg}."}
                    )

        # Prevent disabling inventory tracking or deactivating while unresolved reservations exist
        if not self._state.adding and (
            (updating is None or "track_inventory" in updating or "is_active" in updating)
        ):
            disabling_tracking = track_val is False
            deactivating = active_val is False
            if disabling_tracking or deactivating:
                has_active_res = (reserved is not None and reserved > 0) or (
                    self.pk
                    and StockReservation.objects.filter(
                        inventory_id=self.pk,
                        status=StockReservation.Status.ACTIVE,
                    ).exists()
                )
                if has_active_res:
                    err_field = "is_active" if deactivating else "track_inventory"
                    raise ValidationError(
                        {
                            err_field: (
                                "Cannot disable inventory tracking or deactivate inventory "
                                "while unresolved active reservations exist."
                            )
                        }
                    )

    # Save Enforcement
    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        fields_list, exclude, validate_unique = _prepare_update_fields(self, update_fields)
        if fields_list == [] and not self._state.adding:
            return super().save(*args, **kwargs)
        if fields_list is not None:
            kwargs["update_fields"] = fields_list

        self._updating_fields = set(fields_list) if fields_list is not None else None
        try:
            self.full_clean(exclude=exclude, validate_unique=validate_unique)
        finally:
            self._updating_fields = None

        super().save(*args, **kwargs)

    def __str__(self):
        label = "Unassigned"
        if self.variant_id:
            if Inventory.variant.is_cached(self):
                label = self.variant.sku
            else:
                try:
                    label = self.variant.sku
                except ObjectDoesNotExist:
                    label = f"Variant({self.variant_id})"
        elif self.product_id:
            if Inventory.product.is_cached(self):
                label = self.product.sku
            else:
                try:
                    label = self.product.sku
                except ObjectDoesNotExist:
                    label = f"Product({self.product_id})"
        return f"{label} [qty={self.quantity}, reserved={self.reserved_quantity}, avail={self.available_quantity}]"


# 2. STOCK MOVEMENT MODEL (APPEND-ONLY AUDIT TRAIL)

# Stock Movement Query Set
class StockMovementQuerySet(models.QuerySet):
    """Enforces append-only immutability for StockMovement at the QuerySet layer."""

    def _validate_bulk_create_objs(self, objs, update_conflicts=False, update_fields=None):
        if update_conflicts or update_fields is not None:
            raise ValidationError(
                "StockMovement records are immutable and cannot use update_conflicts or update_fields."
            )
        objs = list(objs)
        for obj in objs:
            if not obj._state.adding:
                raise ValidationError("StockMovement records are immutable and cannot be modified once created.")
            obj.full_clean()
        return objs

    def bulk_create(
        self,
        objs,
        batch_size=None,
        ignore_conflicts=False,
        update_conflicts=False,
        update_fields=None,
        unique_fields=None,
    ):
        if ignore_conflicts:
            raise ValidationError("StockMovement records cannot bypass validation with ignore_conflicts=True.")
        validated = self._validate_bulk_create_objs(
            objs,
            update_conflicts=update_conflicts,
            update_fields=update_fields,
        )
        return super().bulk_create(
            validated,
            batch_size=batch_size,
            ignore_conflicts=False,
            update_conflicts=False,
            update_fields=None,
            unique_fields=unique_fields,
        )

    # Update Operation
    def update(self, **kwargs):
        raise ValidationError("StockMovement records are immutable and cannot be modified via QuerySet.update().")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("StockMovement records are immutable and cannot be modified via bulk_update().")

    # Delete Enforcement
    def delete(self, allow_admin_purge: bool = False):
        if not allow_admin_purge:
            raise ValidationError(
                "StockMovement records are protected and cannot be deleted without explicit administrative policy."
            )
        return super().delete()


# Stock Movement Manager
class StockMovementManager(models.Manager):
    """Manager wiring StockMovementQuerySet for immutability protection."""

    # Filter Queryset
    def get_queryset(self):
        return StockMovementQuerySet(self.model, using=self._db)

    def bulk_create(
        self,
        objs,
        batch_size=None,
        ignore_conflicts=False,
        update_conflicts=False,
        update_fields=None,
        unique_fields=None,
    ):
        return self.get_queryset().bulk_create(
            objs,
            batch_size=batch_size,
            ignore_conflicts=ignore_conflicts,
            update_conflicts=update_conflicts,
            update_fields=update_fields,
            unique_fields=unique_fields,
        )

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("StockMovement records are immutable and cannot be modified via bulk_update().")


# Append-Only Physical Stock Movement Ledger
class StockMovement(UUIDModel):
    """
    Append-only audit trail recording every physical stock balance change.
    Created atomically inside the same transaction as Inventory updates.
    """

    class MovementType(models.TextChoices):
        INITIAL_STOCK = "INITIAL_STOCK", "Initial Stock"
        STOCK_IN = "STOCK_IN", "Stock In"
        STOCK_OUT = "STOCK_OUT", "Stock Out"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        DAMAGE = "DAMAGE", "Damaged Stock"
        RETURN = "RETURN", "Return Restock"
        ORDER_FULFILLMENT = "ORDER_FULFILLMENT", "Order Fulfillment"

    INCREASING_TYPES = frozenset({
        MovementType.INITIAL_STOCK,
        MovementType.STOCK_IN,
        MovementType.RETURN,
    })
    DECREASING_TYPES = frozenset({
        MovementType.STOCK_OUT,
        MovementType.DAMAGE,
        MovementType.ORDER_FULFILLMENT,
    })
    REASON_REQUIRED_TYPES = frozenset({
        MovementType.ADJUSTMENT,
        MovementType.DAMAGE,
    })

    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name="movements",
        help_text="Inventory record whose physical quantity changed.",
    )
    movement_type = models.CharField(
        max_length=24,
        choices=MovementType.choices,
        db_index=True,
        help_text="Stock movement classification.",
    )
    quantity = models.PositiveIntegerField(
        help_text="Positive magnitude of units moved (> 0).",
    )
    previous_quantity = models.PositiveIntegerField(
        help_text="Physical quantity before this movement (>= 0).",
    )
    new_quantity = models.PositiveIntegerField(
        help_text="Physical quantity after this movement (>= 0).",
    )
    reference_type = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="Optional external source classification (e.g. 'order', 'return', 'manual').",
    )
    reference_id = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Optional external source identifier (string/UUID).",
    )
    reason = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Human-readable reason for the stock change (required for ADJUSTMENT and DAMAGE).",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
        help_text="Staff user who initiated the movement (NULL if system-initiated or user removed).",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        help_text="Timestamp when the movement was recorded.",
    )

    objects = StockMovementManager()

    class Meta:
        verbose_name = "Stock Movement"
        verbose_name_plural = "Stock Movements"
        base_manager_name = "objects"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="stock_mov_qty_positive",
            ),
            models.CheckConstraint(
                condition=Q(previous_quantity__gte=0),
                name="stock_mov_prev_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(new_quantity__gte=0),
                name="stock_mov_new_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(
                    movement_type__in=[
                        "INITIAL_STOCK",
                        "STOCK_IN",
                        "STOCK_OUT",
                        "ADJUSTMENT",
                        "DAMAGE",
                        "RETURN",
                        "ORDER_FULFILLMENT",
                    ]
                ),
                name="stock_mov_valid_type",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(movement_type__in=["INITIAL_STOCK", "STOCK_IN", "RETURN"])
                        & Q(new_quantity=F("previous_quantity") + F("quantity"))
                    )
                    | (
                        Q(movement_type__in=["STOCK_OUT", "DAMAGE", "ORDER_FULFILLMENT"])
                        & Q(new_quantity=F("previous_quantity") - F("quantity"))
                    )
                    | (
                        Q(movement_type="ADJUSTMENT")
                        & (
                            Q(new_quantity=F("previous_quantity") + F("quantity"))
                            | Q(new_quantity=F("previous_quantity") - F("quantity"))
                        )
                    )
                ),
                name="stock_mov_balance_consistent",
            ),
        ]
        indexes = [
            models.Index(fields=["inventory", "-created_at"], name="mov_inv_created_idx"),
            models.Index(fields=["reference_type", "reference_id"], name="mov_reference_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if not self._state.adding:
            raise ValidationError("StockMovement records are immutable and cannot be modified once created.")

        qty = _validate_strict_int(self.quantity, "quantity", min_value=1)
        prev_qty = _validate_strict_int(self.previous_quantity, "previous_quantity", min_value=0)
        new_qty = _validate_strict_int(self.new_quantity, "new_quantity", min_value=0)

        self.reference_type = (self.reference_type or "").strip()
        self.reference_id = (self.reference_id or "").strip()
        self.reason = (self.reason or "").strip()

        if self.movement_type in self.REASON_REQUIRED_TYPES and not self.reason:
            raise ValidationError(
                {"reason": f"A meaningful reason is required for '{self.movement_type}' movements."}
            )

        if self.movement_type == self.MovementType.INITIAL_STOCK and prev_qty != 0:
            raise ValidationError(
                {"previous_quantity": "INITIAL_STOCK movement must have previous_quantity equal to 0."}
            )

        if self.movement_type in self.INCREASING_TYPES:
            if new_qty != prev_qty + qty:
                raise ValidationError(
                    {
                        "new_quantity": (
                            f"For '{self.movement_type}', new_quantity must equal "
                            f"previous_quantity + quantity ({prev_qty} + {qty} = {prev_qty + qty})."
                        )
                    }
                )
        elif self.movement_type in self.DECREASING_TYPES:
            if new_qty != prev_qty - qty:
                raise ValidationError(
                    {
                        "new_quantity": (
                            f"For '{self.movement_type}', new_quantity must equal "
                            f"previous_quantity - quantity ({prev_qty} - {qty} = {prev_qty - qty})."
                        )
                    }
                )
        elif self.movement_type == self.MovementType.ADJUSTMENT:
            if new_qty not in (prev_qty + qty, prev_qty - qty):
                raise ValidationError(
                    {
                        "new_quantity": (
                            f"For ADJUSTMENT, |new_quantity - previous_quantity| must equal quantity ({qty})."
                        )
                    }
                )
        else:
            raise ValidationError({"movement_type": f"Unsupported movement_type '{self.movement_type}'."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields") is not None:
            raise ValidationError("StockMovement records are immutable and cannot be modified once created.")
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, allow_admin_purge: bool = False, *args, **kwargs):
        if not allow_admin_purge:
            raise ValidationError(
                "StockMovement records are protected and cannot be deleted without explicit administrative policy."
            )
        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.movement_type} ({self.quantity}) on {self.inventory_id}: "
            f"{self.previous_quantity} -> {self.new_quantity}"
        )


# 3. STOCK RESERVATION MODEL

# Temporary Checkout Stock Hold Record
class StockReservation(BaseModel):
    """
    Temporarily reserves available inventory units during checkout / pending order flows.
    Supports strict one-way transitions from ACTIVE -> CONSUMED | RELEASED | EXPIRED.
    """

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CONSUMED = "CONSUMED", "Consumed"
        RELEASED = "RELEASED", "Released"
        EXPIRED = "EXPIRED", "Expired"

    TERMINAL_STATUSES = frozenset({
        Status.CONSUMED,
        Status.RELEASED,
        Status.EXPIRED,
    })

    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name="reservations",
        help_text="Target Inventory record on which stock is reserved.",
    )
    quantity = models.PositiveIntegerField(
        help_text="Number of reserved units (> 0).",
    )
    reference_type = models.CharField(
        max_length=50,
        help_text="External workflow classification (e.g. 'checkout', 'order').",
    )
    reference_id = models.CharField(
        max_length=100,
        help_text="External workflow identifier (e.g. checkout session UUID or order ID).",
    )
    idempotency_key = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        help_text="Optional unique idempotency token preventing duplicate reservations on retries.",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
        help_text="Current lifecycle status of the reservation.",
    )
    expires_at = models.DateTimeField(
        help_text="Expiration timestamp after which an ACTIVE reservation releases its hold.",
    )

    class Meta:
        verbose_name = "Stock Reservation"
        verbose_name_plural = "Stock Reservations"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="stock_res_qty_positive",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["ACTIVE", "CONSUMED", "RELEASED", "EXPIRED"]),
                name="stock_res_valid_status",
            ),
            models.CheckConstraint(
                condition=~Q(reference_type="") & ~Q(reference_id=""),
                name="stock_res_ref_non_empty",
            ),
        ]
        indexes = [
            models.Index(fields=["inventory", "status"], name="res_inv_status_idx"),
            models.Index(fields=["status", "expires_at"], name="res_status_expiry_idx"),
            models.Index(fields=["reference_type", "reference_id"], name="res_reference_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        updating = getattr(self, "_updating_fields", None)
        deferred = self.get_deferred_fields()

        if "quantity" not in deferred and (updating is None or "quantity" in updating):
            _validate_strict_int(self.quantity, "quantity", min_value=1)

        if "reference_type" not in deferred and (updating is None or "reference_type" in updating):
            self.reference_type = (self.reference_type or "").strip()
            if not self.reference_type:
                raise ValidationError({"reference_type": "reference_type cannot be blank."})

        if "reference_id" not in deferred and (updating is None or "reference_id" in updating):
            self.reference_id = (self.reference_id or "").strip()
            if not self.reference_id:
                raise ValidationError({"reference_id": "reference_id cannot be blank."})

        if "idempotency_key" not in deferred and self.idempotency_key is not None:
            cleaned_key = self.idempotency_key.strip()
            self.idempotency_key = cleaned_key or None

        if self.status not in self.Status.values:
            raise ValidationError({"status": f"Invalid reservation status '{self.status}'."})

        if self._state.adding:
            if self.status != self.Status.ACTIVE:
                raise ValidationError({"status": "New reservations must be created with status ACTIVE."})
            if not self.expires_at or self.expires_at <= timezone.now():
                raise ValidationError({"expires_at": "Reservation expires_at must be in the future."})
        elif self.pk:
            # Enforce immutable core fields and strict one-way status transitions on update
            existing = (
                StockReservation.objects.filter(pk=self.pk)
                .values("inventory_id", "quantity", "reference_type", "reference_id", "status")
                .first()
            )
            if existing is not None:
                vals = _get_field_values(
                    self,
                    ("inventory_id", "quantity", "reference_type", "reference_id", "status"),
                )
                for immutable_attr, field_label in (
                    ("inventory_id", "inventory"),
                    ("quantity", "quantity"),
                    ("reference_type", "reference_type"),
                    ("reference_id", "reference_id"),
                ):
                    if vals.get(immutable_attr) != existing[immutable_attr]:
                        raise ValidationError(
                            {field_label: f"'{field_label}' cannot be changed once a reservation is created."}
                        )

                old_status = existing["status"]
                new_status = vals.get("status")
                if old_status != new_status and old_status in self.TERMINAL_STATUSES:
                    raise ValidationError(
                        {"status": f"Terminal reservation status '{old_status}' cannot transition to '{new_status}'."}
                    )

    # Save Enforcement
    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        fields_list, exclude, validate_unique = _prepare_update_fields(self, update_fields)
        if fields_list == [] and not self._state.adding:
            return super().save(*args, **kwargs)
        if fields_list is not None:
            kwargs["update_fields"] = fields_list

        self._updating_fields = set(fields_list) if fields_list is not None else None
        try:
            self.full_clean(exclude=exclude, validate_unique=validate_unique)
        finally:
            self._updating_fields = None

        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError(
            "StockReservation records are audit-protected and cannot be deleted; release or expire them instead."
        )

    def __str__(self):
        return (
            f"Reservation {self.id} [{self.status}] qty={self.quantity} "
            f"({self.reference_type}:{self.reference_id})"
        )
