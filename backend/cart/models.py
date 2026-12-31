"""Database models for authenticated Customer Cart and Wishlist management.

Architectural & Service-Layer Contracts:
- One active cart per customer or guest. Wishlists are customer-only.
- Universal Catalog target support for both simple products (``variant=NULL``)
  and product variants, backed by PostgreSQL composite foreign keys referencing
  ``catalog_productvariant(product_id, id)`` (``cat_var_uniq_prod_id``).
- Never persist calculated prices, taxes, discounts, totals, or stock reserves
  on Cart/Wishlist models.
- Service layer enforces:
  1. Per-line quantity upper limits (``MAX_CART_ITEM_QUANTITY``).
  2. Deadlock-free canonical lock order across writes:
     ``Cart -> CartItem`` (cart mutations), ``Wishlist -> WishlistItem``
     (wishlist mutations), and ``Cart -> Wishlist -> WishlistItem -> CartItem``
     (wishlist-to-cart transfers; zero locks on Catalog or Inventory).
  3. Authoritative live calculation via ``catalog.pricing`` (Decimal 2-decimal
     ``ROUND_HALF_UP``) so ``subtotal + tax_total == final_total`` holds consistently.
  4. Strictly read-only ``GET`` endpoints (live recomputation without DB mutations
     or inventory holds).
  5. Idempotent wishlist additions, active out-of-stock wishlist allowance,
     stock-validated ``move-to-cart``, and safe transactional cart cleanup on Checkout.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import BaseModel


# Validate Product Variant Ownership
def _validate_product_variant_ownership(instance) -> None:
    """Validate that a non-null variant belongs to the specified product."""
    if not instance.product_id or not instance.variant_id:
        return

    variant_field = instance._meta.get_field("variant")
    if variant_field.is_cached(instance):
        variant_product_id = instance.variant.product_id
        variant_sku = instance.variant.sku
    else:
        variant_model = variant_field.related_model
        row = (
            variant_model.objects.filter(pk=instance.variant_id)
            .values_list("product_id", "sku")
            .first()
        )
        if row is not None:
            variant_product_id, variant_sku = row
        else:
            variant_product_id, variant_sku = None, str(instance.variant_id)

    if variant_product_id is not None and variant_product_id != instance.product_id:
        raise ValidationError(
            {
                "variant": (
                    f"Variant '{variant_sku}' belongs to product "
                    f"'{variant_product_id}', not '{instance.product_id}'."
                )
            }
        )


# Normalize Update Fields
def _normalize_update_fields(instance, update_fields) -> tuple[list[str] | None, set[str], bool]:
    """Normalize update_fields, preserving updated_at and accurate validation scope."""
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
    should_validate_unique = bool(fields_set & {"cart", "wishlist", "product", "variant"})
    return fields_list, exclude, should_validate_unique


# Customer & Guest Shopping Cart
class Cart(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        MERGED = "merged"
        CONVERTED = "converted"
        ABANDONED = "abandoned"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="carts", null=True, blank=True,
    )
    guest_token_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user"], condition=Q(status="active"),
                                    name="cart_active_customer"),
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, guest_token_digest__isnull=True, expires_at__isnull=True,
                      status__in=["active", "converted", "abandoned"])
                    | Q(user__isnull=True, guest_token_digest__isnull=False,
                        guest_token_digest__regex=r"^[0-9a-f]{64}$", expires_at__isnull=False,
                        status__in=["active", "merged", "abandoned"])
                ), name="cart_valid_owner_state",
            ),
        ]
        indexes = [models.Index(fields=["expires_at"], condition=Q(status="active", user__isnull=True),
                                name="cart_guest_expiry")]
        verbose_name = "Cart"
        verbose_name_plural = "Carts"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"Cart ({self.user_id})"


# Cart Line Item (Legacy or VendorOffer)
class CartItem(BaseModel):
    """Single product or variant line inside a customer's Cart.

    PostgreSQL composite FK ``cart_item_prod_var_fk`` on ``(product_id, variant_id)``
    referencing ``catalog_productvariant(product_id, id)`` is enforced via migration
    ``cart.0001_initial``.
    """

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="items",
        help_text="Parent persistent cart.",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="cart_items",
        help_text="Catalog product added to the cart.",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="cart_items",
        help_text="Optional product variant; NULL denotes a simple product line.",
    )
    quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Quantity requested for this cart line (>= 1).",
    )
    offer = models.ForeignKey(
        "catalog.VendorOffer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        db_index=False,
        related_name="cart_items",
        help_text="Optional marketplace VendorOffer. NULL denotes a legacy single-store cart line.",
    )
    added_unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Informational server-resolved final unit price captured on addition (never authoritative for checkout).",
    )
    added_currency = models.CharField(
        max_length=3,
        null=True,
        blank=True,
        help_text="ISO 4217 currency paired with added_unit_price.",
    )

    class Meta:
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="cart_item_qty_positive",
            ),
            models.CheckConstraint(
                condition=Q(added_unit_price__isnull=True, added_currency__isnull=True)
                | (
                    Q(added_unit_price__isnull=False, added_currency__isnull=False)
                    & Q(added_unit_price__gte=0)
                    & Q(added_currency__regex=r"^[A-Z]{3}$")
                ),
                name="cart_item_ref_price_pair",
            ),
            models.UniqueConstraint(
                fields=["cart", "product"],
                condition=Q(offer__isnull=True, variant__isnull=True),
                name="cart_item_uniq_product",
            ),
            models.UniqueConstraint(
                fields=["cart", "variant"],
                condition=Q(offer__isnull=True, variant__isnull=False),
                name="cart_item_uniq_variant",
            ),
            models.UniqueConstraint(
                fields=["cart", "offer"],
                condition=Q(offer__isnull=False),
                name="cart_item_uniq_offer",
            ),
        ]
        indexes = [
            models.Index(fields=["cart", "created_at"], name="cart_item_cart_created_idx"),
            models.Index(fields=["cart", "offer"], name="cart_item_offer_idx"),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValidationError({"quantity": "Cart item quantity must be an integer >= 1."})
        if (self.added_unit_price is None) != (self.added_currency is None):
            raise ValidationError("added_unit_price and added_currency must both be set or both be NULL.")
        _validate_product_variant_ownership(self)
        if not self._state.adding and self.pk:
            prior = CartItem.objects.filter(pk=self.pk).values(
                "cart_id", "product_id", "variant_id", "offer_id"
            ).first()
            if prior is not None and (
                prior["cart_id"] != self.cart_id
                or prior["product_id"] != self.product_id
                or prior["variant_id"] != self.variant_id
                or prior["offer_id"] != self.offer_id
            ):
                raise ValidationError("CartItem identity (cart, product, variant, offer) is permanent.")
        if self.offer_id:
            offer_model = self._meta.get_field("offer").related_model
            offer_row = offer_model.objects.filter(pk=self.offer_id).values_list("product_id", "variant_id").first()
            if offer_row is not None and offer_row != (self.product_id, self.variant_id):
                raise ValidationError({"offer": "CartItem product and variant must match the selected VendorOffer."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        fields_list, exclude, validate_unique = _normalize_update_fields(
            self, kwargs.get("update_fields")
        )
        if fields_list == [] and not self._state.adding:
            return super().save(*args, **kwargs)
        if fields_list is not None:
            kwargs["update_fields"] = fields_list
        self.full_clean(exclude=exclude, validate_unique=validate_unique)
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        target = self.variant_id or self.product_id
        return f"CartItem ({target} x{self.quantity})"


# Customer Wishlist
class Wishlist(BaseModel):
    """Persistent wishlist scoped 1:1 to an authenticated customer."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wishlist",
        help_text="Authenticated customer owning this wishlist.",
    )

    class Meta:
        verbose_name = "Wishlist"
        verbose_name_plural = "Wishlists"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"Wishlist ({self.user_id})"


# Wishlist Entry
class WishlistItem(BaseModel):
    """Single saved product or variant entry inside a customer's Wishlist.

    PostgreSQL composite FK ``wishlist_item_prod_var_fk`` on ``(product_id, variant_id)``
    referencing ``catalog_productvariant(product_id, id)`` is enforced via migration
    ``cart.0001_initial``.
    """

    wishlist = models.ForeignKey(
        Wishlist,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="items",
        help_text="Parent customer wishlist.",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="wishlist_items",
        help_text="Saved catalog product.",
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="wishlist_items",
        help_text="Optional product variant; NULL allows product-level wishlist saves.",
    )
    preferred_offer = models.ForeignKey(
        "catalog.VendorOffer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="wishlist_preferences",
        help_text="Optional preferred VendorOffer matching this product/variant.",
    )

    class Meta:
        verbose_name = "Wishlist Item"
        verbose_name_plural = "Wishlist Items"
        ordering = ["-created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["wishlist", "product"],
                condition=Q(variant__isnull=True),
                name="wishlist_item_uniq_product",
            ),
            models.UniqueConstraint(
                fields=["wishlist", "variant"],
                condition=Q(variant__isnull=False),
                name="wishlist_item_uniq_variant",
            ),
        ]
        indexes = [
            models.Index(fields=["wishlist", "-created_at"], name="wish_item_list_created_idx"),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        _validate_product_variant_ownership(self)
        if self.preferred_offer_id:
            offer_model = self._meta.get_field("preferred_offer").related_model
            offer_row = offer_model.objects.filter(pk=self.preferred_offer_id).values_list(
                "product_id", "variant_id"
            ).first()
            if offer_row is not None and offer_row != (self.product_id, self.variant_id):
                raise ValidationError(
                    {"preferred_offer": "preferred_offer must match the wishlist item's product and variant."}
                )

    # Save Enforcement
    def save(self, *args, **kwargs):
        fields_list, exclude, validate_unique = _normalize_update_fields(
            self, kwargs.get("update_fields")
        )
        if fields_list == [] and not self._state.adding:
            return super().save(*args, **kwargs)
        if fields_list is not None:
            kwargs["update_fields"] = fields_list
        self.full_clean(exclude=exclude, validate_unique=validate_unique)
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        target = self.variant_id or self.product_id
        return f"WishlistItem ({target})"
